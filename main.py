import json
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager, closing
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from agent import DouZeroResNetAgent
from game import GameState, now
import rooms
from vision import scan

ROOT = Path(__file__).resolve().parent
DB = os.getenv("DOUAI_DB", str(ROOT / "games.sqlite3"))
agent = DouZeroResNetAgent(os.getenv("DOUAI_DEVICE", "auto"))


@contextmanager
def database():
    with closing(sqlite3.connect(DB)) as db, db:
        db.row_factory = sqlite3.Row
        yield db


@asynccontextmanager
async def lifespan(app):
    with database() as db:
        rooms.create_tables(db)
        db.execute("""CREATE TABLE IF NOT EXISTS games (
            game_id TEXT PRIMARY KEY, owner TEXT, my_position TEXT, hand TEXT,
            bottom TEXT, events TEXT, state_version INTEGER, winner TEXT,
            created_at TEXT, updated_at TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS recent ON games(owner,updated_at DESC)")
    agent.load_models()
    yield
    agent.models.clear()


app = FastAPI(title="DouAI", version="3.0", lifespan=lifespan)


@app.exception_handler(ValueError)
async def invalid(request: Request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=422)


def owner(x_client: Annotated[str, Header(pattern="^[0-9a-f]{32}$")]):
    return sha256(x_client.encode()).hexdigest()


Owner = Annotated[str, Depends(owner)]
Cards = Annotated[str, Field(max_length=120)]
Position = Literal["landlord", "landlord_down", "landlord_up"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Start(Body):
    game_id: str = Field(pattern="^[0-9a-f]{32}$")
    my_position: Position
    hand: Cards
    bottom: Cards


class Version(Body):
    version: int = Field(ge=1)


class Turn(Version):
    player: Position


class Move(Turn):
    cards: Cards = Field(min_length=1)


class Correction(Turn):
    seq: int = Field(ge=1)
    cards: Cards
    truncate: bool = False


def fetch(game_id, who):
    with database() as db:
        row = db.execute("SELECT * FROM games WHERE game_id=? AND owner=?", (game_id, who)).fetchone()
    if row is None:
        raise HTTPException(404, "本浏览器找不到该牌局")
    return row


def restore(row, events=None, edit=None):
    g = GameState(row["my_position"], row["hand"], row["bottom"])
    for seq, (player, cards, time) in enumerate(
            json.loads(row["events"]) if events is None else events, 1):
        try:
            g.play(player, cards, time)
        except ValueError as exc:
            if edit and seq > edit:
                raise HTTPException(409, dict(conflict=seq, message=str(exc))) from exc
            raise
    return g


def check(row, version):
    if row["state_version"] != version:
        raise HTTPException(409, "牌局已变化，请按最新局面操作")


def result(row, g):
    return {**g.view(), **{k: row[k] for k in ("game_id", "created_at", "updated_at", "state_version")}}


def commit(row, g):
    events = [[e["player"], e["cards"], e["time"]] for e in g.action_history]
    updated = now()
    with database() as db:
        changed = db.execute("""UPDATE games SET events=?, updated_at=?, winner=?,
            state_version=state_version+1 WHERE game_id=? AND owner=? AND state_version=?""",
            (json.dumps(events), updated, g.winner, row["game_id"], row["owner"], row["state_version"]))
        if changed.rowcount != 1:
            raise HTTPException(409, "牌局已变化，请按最新局面操作")
    return result(dict(row, updated_at=updated, state_version=row["state_version"]+1), g)


@app.get("/api/health")
def health():
    return {"ok": True, "model_ready": agent.get_model_status()["ready"]}


@app.get("/api/model/status")
def status():
    return agent.get_model_status()


@app.get("/api/games")
def games(who: Owner, offset: int = 0):
    with database() as db:
        rows = db.execute("""SELECT game_id, my_position, winner, state_version, updated_at
            FROM games WHERE owner=? ORDER BY updated_at DESC LIMIT 30 OFFSET ?""", (who, offset))
        return [dict(row) for row in rows]


@app.post("/api/game/create")
def create(body: Start, who: Owner):
    g = GameState(body.my_position, body.hand, body.bottom)
    t = now()
    with database() as db:
        db.execute("INSERT OR IGNORE INTO games VALUES (?,?,?,?,?,'[]',1,NULL,?,?)",
                   (body.game_id, who, body.my_position, g.initial_hand, g.landlord_cards, t, t))
    row = fetch(body.game_id, who)
    if (row["my_position"], row["hand"], row["bottom"]) != (g.my_position, g.initial_hand, g.landlord_cards):
        raise HTTPException(409, "牌局编号已使用")
    return result(row, restore(row))


BASE = "/api/game/{game_id}"


@app.get(BASE)
def get_game(game_id: str, who: Owner):
    row = fetch(game_id, who)
    return result(row, restore(row))


@app.get(BASE + "/history")
def history(game_id: str, who: Owner):
    return restore(fetch(game_id, who)).action_history


@app.get(BASE + "/counter")
def counter(game_id: str, who: Owner):
    return restore(fetch(game_id, who)).counter()


@app.get(BASE + "/legal-actions")
def actions(game_id: str, who: Owner):
    row = fetch(game_id, who)
    return dict(state_version=row["state_version"], actions=restore(row).actions())


@app.get(BASE + "/recommend")
def recommend(game_id: str, version: int, who: Owner):
    row = fetch(game_id, who)
    check(row, version)
    try:
        prediction = agent.predict_top_k(restore(row))
    except RuntimeError as exc:
        raise HTTPException(503, "推理不可用，请检查模型状态或切换 CPU 后重试") from exc
    check(fetch(game_id, who), version)
    return dict(game_id=game_id, state_version=version, **prediction)


def turn(game_id, who, body, cards):
    row = fetch(game_id, who)
    check(row, body.version)
    g = restore(row)
    g.play(body.player, cards)
    return commit(row, g)


@app.post(BASE + "/action")
def action(game_id: str, body: Move, who: Owner):
    return turn(game_id, who, body, body.cards)


@app.post(BASE + "/pass")
def skip(game_id: str, body: Turn, who: Owner):
    return turn(game_id, who, body, "")


@app.post(BASE + "/undo")
def undo(game_id: str, body: Version, who: Owner):
    row = fetch(game_id, who)
    check(row, body.version)
    events = json.loads(row["events"])
    if not events:
        raise ValueError("尚无出牌记录")
    return commit(row, restore(row, events[:-1]))


@app.post(BASE + "/reset")
def reset(game_id: str, body: Version, who: Owner):
    row = fetch(game_id, who)
    check(row, body.version)
    return commit(row, restore(row, []))


@app.post(BASE + "/edit")
def edit(game_id: str, body: Correction, who: Owner):
    row = fetch(game_id, who)
    check(row, body.version)
    events = json.loads(row["events"])
    if body.seq > len(events):
        raise ValueError("该记录不存在")
    events[body.seq-1] = [body.player, body.cards, now()]
    if body.truncate:
        events = events[:body.seq]
    return commit(row, restore(row, events, body.seq))


rooms.install(app, database, owner, agent)
app.post("/api/vision/scan")(scan)
app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
