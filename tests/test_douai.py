import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from statistics import median
from time import perf_counter

import torch
from fastapi.testclient import TestClient
import main
from agent import DouZeroResNetAgent
from game import GameState, L, UP, DOWN
from rules import parse, shape, legal, beats

HAND = "33445566778899JQK"
BOTTOM = "A2D"


class GameTests(TestCase):
    def test_roles_and_bottom(self):
        for p in (L, UP, DOWN):
            g = GameState(p, HAND, BOTTOM)
            self.assertEqual(g.current_player, L)
            self.assertEqual(g.current_hand, HAND + BOTTOM if p == L else HAND)
            self.assertEqual(len(g.unseen_cards), 54-len(g.current_hand))
        self.assertEqual(GameState(L, HAND+BOTTOM, BOTTOM).current_hand, HAND+BOTTOM)
        self.assertEqual(parse("10,T， j、q 小王 大王"), "TTJQXD")

    def test_invalid_setups(self):
        for hand, cards in [(HAND, "333"), (HAND, "XXD"), (HAND, "DDX"), (HAND, "34"),
                            (HAND[:-1], BOTTOM), (HAND+BOTTOM, "333"), (HAND, "xyz")]:
            with self.subTest(hand=hand, bottom=cards), self.assertRaises(ValueError):
                GameState(L, hand, cards)
        with self.assertRaises(ValueError):
            GameState(DOWN, HAND, "333")

    def test_patterns(self):
        for s, kind in zip("3 33 333 3334 33344 34567 334455 333444 33344455 3334445566 333345 33334455 3333 XD".split(),
                           "单张 对子 三张 三带一 三带二 顺子 连对 飞机 飞机带单 飞机带对 四带二单 四带二对 炸弹 王炸".split()):
            with self.subTest(cards=s):
                self.assertEqual(shape(s)[0], kind)
                self.assertIn(s, legal(s, ""))
        for s in ("34", "3344", "3456", "TJQKA2", "JQKAX", "333555", "33334444", "33345"):
            with self.subTest(cards=s), self.assertRaises(ValueError):
                shape(s)
        self.assertFalse(beats("345678", "34567"))
        self.assertFalse(beats("3333", "XD"))
        self.assertTrue(beats("XD", "2222"))
        self.assertTrue(beats("3333", "AAA"))
        self.assertFalse(beats("999", "88"))
        self.assertEqual(shape("")[0], "不出")

    def test_turns_and_atomicity(self):
        g = GameState(L, HAND, BOTTOM)
        for p, s in [(L, ""), (DOWN, "3"), (L, "T"), (L, "45")]:
            before = copy.deepcopy(g.view())
            with self.assertRaises(ValueError):
                g.play(p, s)
            self.assertEqual(before, g.view())
        g.play(L, "44")
        self.assertEqual(g.current_hand.count("4"), 0)
        self.assertEqual(g.counter()[-2]["played"], 2)
        self.assertEqual(g.remaining_cards[L], 18)
        with self.assertRaises(ValueError):
            g.play(DOWN, "33")
        g.play(DOWN, "")
        g.play(UP, "")
        self.assertFalse(g.target)
        self.assertEqual(g.current_player, L)
        with self.assertRaises(ValueError):
            g.play(L, "")

    def test_public_constraints(self):
        g = GameState(UP, HAND, "33D")
        g.play(L, "3")
        self.assertEqual(g.known_bottom, "3D")
        with self.assertRaises(ValueError):
            g.play(DOWN, "D")
        g.play(DOWN, "4")
        g.play(UP, "")
        g.play(L, "D")
        self.assertEqual(g.known_bottom, "3")
        self.assertEqual(len(g.unseen_cards), 34)
        for row in g.counter():
            self.assertEqual(row["total"], row["others"]+row["mine"]+row["played"])

    def test_winners(self):
        g = GameState(L, "33445566778899TTJ", "JQQ")
        g.play(L, g.current_hand)
        self.assertEqual(g.view()["winning_side"], "地主")
        with self.assertRaises(ValueError):
            g.play(DOWN, "")
        g = GameState(DOWN, "33445566778899TTJ", BOTTOM)
        g.play(L, "3")
        g.play(DOWN, "J")
        g.play(UP, "")
        g.play(L, "")
        g.play(DOWN, g.current_hand)
        self.assertEqual(g.view()["winning_side"], "农民")

    def test_bomb_count_and_capacity(self):
        g = GameState(L, "33334444555566667", "7XD")
        g.play(L, "3333")
        g.play(DOWN, "8888")
        g.play(UP, "")
        g.play(L, "XD")
        self.assertEqual(g.bomb_count, 3)
        self.assertEqual(g.known_bottom, "7")
        g = GameState(DOWN, HAND, "A2D")
        with self.assertRaisesRegex(ValueError, "地主剩余"):
            g.play(L, "33445566778899TTJJ")
        self.assertEqual(g.remaining_cards[L], 20)


class Integration(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.old = main.DB
        main.DB = str(Path(cls.tmp.name) / "db")
        cls.client = TestClient(main.app, headers={"X-Client": "a"*32})
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        main.DB = cls.old
        cls.tmp.cleanup()

    def test_models_and_devices(self):
        cpu = DouZeroResNetAgent("cpu")
        cpu.load_models()
        for agent in (main.agent, cpu):
            self.assertTrue(agent.get_model_status()["ready"], agent.error)
        for p in (L, DOWN, UP):
            g = GameState(p, HAND, BOTTOM)
            if p != L:
                g.play(L, "3")
            if p == UP:
                g.play(DOWN, "")
            for agent in (cpu, main.agent):
                pred = agent.predict_top_k(g)
                self.assertEqual(len(pred["options"]), 3)
                for option in pred["options"]:
                    self.assertIn(option["cards"], g.actions())
                self.assertFalse(agent.models[p].training)
            self.assertEqual(cpu.predict(g), main.agent.predict(g))
        game = GameState(DOWN, HAND, BOTTOM)
        game.play(L, "XD")
        self.assertEqual(main.agent.predict(game), "")
        moves = GameState(L, "33344455566677789", BOTTOM)
        self.assertIn(main.agent.predict(moves), moves.actions())
        self.assertEqual(main.agent.build_observation(game, [""])[0].shape, (1,40,54))

    def test_missing(self):
        a = DouZeroResNetAgent("cpu", Path(self.tmp.name))
        a.load_models()
        self.assertFalse(a.get_model_status()["ready"])
        with self.assertRaises(RuntimeError):
            a.predict(GameState(L, HAND, BOTTOM))

    def test_no_hidden_data(self):
        g = GameState(L, HAND, BOTTOM)
        self.assertNotIn("all_handcards", vars(g))
        actions = g.actions()
        observations = []
        for cards in (g.unseen_cards, g.unseen_cards[::-1]):
            # Two possible deals reconstructed only as the same aggregate.
            g.unseen_cards = parse(cards[:17]+cards[17:])
            observations.append((main.agent.build_observation(g, actions), main.agent.predict(g)))
        self.assertEqual(observations[0][1], observations[1][1])
        for x,y in zip(observations[0][0],observations[1][0]):
            self.assertTrue(torch.equal(x,y))

    def start(self, key):
        body = dict(game_id=key*32, my_position=L, hand=HAND, bottom=BOTTOM)
        response = self.client.post("/api/game/create", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.post("/api/game/create", json=body).json(), response.json())
        return "/api/game/"+key*32, response.json()

    def test_storage_and_version(self):
        base, initial = self.start("b")
        c = self.client
        self.assertEqual(c.get(base,headers={"X-Client":"b"*32}).status_code,404)
        body = dict(version=1, player=L, cards="3")
        self.assertEqual(c.post(base+"/action",json=dict(body,player=UP)).status_code,422)
        self.assertEqual(c.get(base).json(),initial)
        self.assertEqual(c.get(base+"/recommend?version=1").json()["state_version"],1)
        after = c.post(base+"/action",json=body).json()
        self.assertEqual(c.post(base+"/action",json=body).status_code,409)
        self.assertEqual(c.get(base+"/recommend?version=1").status_code,409)
        self.assertEqual(c.get(base).json(),after)
        c.post(base+"/action",json=dict(version=2,player=DOWN,cards="4")).raise_for_status()
        fix = dict(version=3, seq=1, player=L, cards="5")
        self.assertEqual(c.post(base+"/edit",json=fix).json()["detail"]["conflict"],2)
        self.assertEqual(len(c.get(base+"/history").json()),2)
        changed=c.post(base+"/edit",json=dict(fix,truncate=True)).json()
        self.assertEqual(changed["target"],"5")
        new=c.post(base+"/undo",json=dict(version=4)).json()
        for key in initial.keys()-{"updated_at","state_version"}:
            self.assertEqual(initial[key],new[key])
        self.assertEqual(c.post(base+"/reset",json=dict(version=5)).json()["state_version"],6)

    def test_stale_during_inference(self):
        base,_ = self.start("d")
        def intervene(game):
            self.client.post(base+"/action",json=dict(version=1,player=L,cards="3")).raise_for_status()
            return {}
        with patch.object(main.agent,"predict_top_k",side_effect=intervene):
            self.assertEqual(self.client.get(base+"/recommend?version=1").status_code,409)

    def test_speed_and_repeated_games(self):
        base,_ = self.start("c")
        timings, moves = [], []
        for i in range(10):
            v = 2*i+1
            result=self.client.get(base+"/recommend?version="+str(v)).json()
            timings.append(result["elapsed_ms"])
            t=perf_counter()
            self.client.post(base+"/action",json=dict(version=v,player=L,cards="33")).raise_for_status()
            moves.append(round((perf_counter()-t)*1000,2))
            self.client.post(base+"/undo",json=dict(version=v+1)).raise_for_status()
        print("Device",result["device"],"actions",result["count"],"median/max ms",
              median(timings),max(timings),"action median/max",median(moves),max(moves))
