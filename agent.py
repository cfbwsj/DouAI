"""Inference adapter for the best/ evaluation path, without a dealing environment."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import perf_counter
import os

import numpy as np
import torch
from game import L, UP, DOWN
from rules import RANKS, shape
from vendor.resnet import ResnetModel

MODELS = Path(__file__).resolve().parent / "models"
HASHES = {
    L: "df11501facc740b10bb5f8ea32e7476b4aa32af9eff4371ffb6c27aef85009ef",
    DOWN: "ab356cd313e871f2cc0ad33018e5aa3b2a8b5524e22c5731a6465152c7ff20b7",
    UP: "a4b502fa1a7a04b2cce34c404e7f6f5c5c6b54e7865c1129b136e1e5aa28e72c",
}
# Fixed evaluation constants from env_res._get_obs_resnet, not inferred bids.
LANDLORD_X = [1, .5, 1, 1, 1, 1, 1, 5, -4, 1, 1, 1, 1, 1, 1]
FARMER_X = [1, .2, 1, 1, 3.5, 1, 1, 5, 4, 1.035, 1, .15, 1, 2.5, 1.2]


def encode(row, cards):
    row.fill(0)
    for rank, n in Counter(cards).items():
        start = min(53, 4 * RANKS.index(rank))
        row[start:start+n] = 1


class DouZeroResNetAgent:
    def __init__(self, device="auto", directory=MODELS):
        self.directory = directory
        self.auto = device == "auto"
        self.device = ("cuda" if torch.cuda.is_available() else "cpu") if self.auto else device
        self.models = {}
        self.lock = Lock()
        self.error = self.warning = None

    def load_models(self):
        torch.set_num_threads(min(4, os.cpu_count() or 1))
        try:
            if self.device not in ("cpu", "cuda"):
                raise ValueError("DOUAI_DEVICE 仅支持 auto / cpu / cuda")
            for pos, expected in HASHES.items():
                file = self.directory / (pos + ".ckpt")
                with file.open("rb") as stream:
                    h = sha256()
                    for block in iter(lambda: stream.read(262144), b""):
                        h.update(block)
                    if h.hexdigest() != expected:
                        raise ValueError(file.name + " 权重校验失败")
                    stream.seek(0)
                    weights = torch.load(stream, map_location="cpu", weights_only=True)
                model = ResnetModel()
                model.load_state_dict(weights, strict=True)
                del weights
                self.models[pos] = model.eval().requires_grad_(False)
            try:
                for model in self.models.values():
                    model.to(self.device)
                with torch.inference_mode():
                    self.models[L](torch.zeros(1, 40, 54, device=self.device),
                                   torch.ones(1, 15, device=self.device))
            except Exception:
                if not self.auto or self.device != "cuda":
                    raise
                self._fallback()
            self.error = None
        except Exception as exc:
            self.models.clear()
            self.error = str(exc)

    def _fallback(self):
        self.device = "cpu"
        self.warning = "CUDA 不可用，已切换至 CPU"
        for model in self.models.values():
            model.cpu()
        torch.cuda.empty_cache()

    def get_model_status(self):
        return dict(name="DouZero ResNet 2.0", source="EdwardPooh/best@85afd77",
                    ready=len(self.models) == 3, device=self.device, error=self.error,
                    warning=self.warning, roles=list(self.models))

    @staticmethod
    def generate_legal_actions(game):
        return game.actions()

    @staticmethod
    def build_observation(game, actions):
        z = np.zeros((len(actions), 40, 54), dtype=np.float32)
        shared = z[0]
        for pos, offset in ((L, 0), (UP, 20), (DOWN, 37)):
            shared[1, offset + game.remaining_cards[pos] - 1] = 1
        for i, cards in enumerate([game.current_hand, game.unseen_cards, game.known_bottom,
                                    *(game.played_cards[p] for p in (L, UP, DOWN))], 2):
            encode(shared[i], cards)
        recent = game.action_history[-32:]
        shared[8:40-len(recent)] = -1
        for i, event in enumerate(reversed(recent), 40-len(recent)):
            encode(shared[i], event["cards"])
        z[:, 1:] = shared[1:]
        for row, cards in zip(z, actions):
            encode(row[0], cards)
        x = LANDLORD_X if game.my_position == L else FARMER_X
        return torch.from_numpy(z), torch.tensor(x, dtype=torch.float32).expand(len(actions), -1)

    def _scores(self, game, actions):
        model = self.models[game.my_position]
        values = []
        for offset in range(0, len(actions), 128):
            z, x = self.build_observation(game, actions[offset:offset+128])
            output = model(z.to(self.device), x.to(self.device))
            values.extend(output.flatten().cpu().tolist())
        if not np.isfinite(values).all():
            raise RuntimeError("模型返回非有限评分")
        return values

    @torch.inference_mode()
    def predict_top_k(self, game, k=3):
        with self.lock:
            if not self.models:
                raise RuntimeError(self.error or "模型未就绪")
            start = perf_counter()
            actions = self.generate_legal_actions(game)
            try:
                values = self._scores(game, actions)
            except RuntimeError:
                if self.device != "cuda" or not self.auto:
                    raise
                self._fallback()
                values = self._scores(game, actions)
            best = sorted(zip(values, actions), reverse=True)[:k]
            return dict(options=[dict(cards=a, kind=shape(a)[0], score=v) for v, a in best],
                        elapsed_ms=round((perf_counter()-start)*1000, 2),
                        count=len(actions), device=self.device)

    def predict(self, game):
        return self.predict_top_k(game, 1)["options"][0]["cards"]
