"""LAN matches. Only the server stores deals. The agent receives a GameState."""
import asyncio
import json
import secrets
from hashlib import sha256
from collections import Counter
import logging
from contextlib import suppress
from fastapi import Depends, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ConfigDict
from game import POSITIONS, L, GameState, now
from rules import DECK, parse

rng = secrets.SystemRandom()


class NewRoom(BaseModel):
    humans: int = Field(strict=True, ge=1, le=3)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int
    op: str
    bid: int = Field(default=0, ge=0, le=3)
    cards: str = Field(default="", max_length=120)


def create_tables(db):
    db.execute("CREATE TABLE IF NOT EXISTS rooms(code TEXT PRIMARY KEY, state TEXT, updated TEXT)")


def deal(room):
    cards = list(DECK.elements())
    rng.shuffle(cards)
    room.update(stage="bid", hands=[parse("".join(cards[i:i+17])) for i in range(0,51,17)],
                bottom=parse("".join(cards[51:])), turn=rng.randrange(3), bids=[],
                lord=None, events=[], winner=None, delta=[0]*3, error=None)


def seat_game(room, seat):
    # Reconstruct using only this seat's original 17 cards and public events.
    role = POSITIONS[(seat - room["lord"]) % 3]
    game = GameState(role, room["hands"][seat], room["bottom"])
    for cards, stamp in room["events"]:
        game.play(game.current_player, cards, stamp)
    return game


def bid(room, score):
    high = max((b[1] for b in room["bids"]), default=0)
    if score and score <= high:
        raise ValueError("叫分必须高于当前分数")
    room["bids"].append([room["turn"], score])
    if score == 3 or len(room["bids"]) == 3:
        seat, value = max(room["bids"], key=lambda b:b[1])
        if not value:
            deal(room)
            return
        room.update(stage="play", turn=seat, lord=seat, base=value)
    else:
        room["turn"] = (room["turn"]+1)%3


def play(room, cards):
    seat = room["turn"]
    game = seat_game(room, seat)
    game.play(game.my_position, cards)
    room["events"].append([game.action_history[-1]["cards"], now()])
    if not game.winner:
        room["turn"] = (seat+1)%3
        return
    lord = room["lord"]
    unit = room["base"] * 2**game.bomb_count * (1 if seat == lord else -1)
    delta = [unit*(2 if i==lord else -1) for i in range(3)]
    room.update(stage="finished", turn=None, winner=seat, delta=delta,
                points=[x+y for x,y in zip(room["points"],delta)])
    room["results"].append(dict(lord=lord, winner=seat, delta=delta, time=now()))


def robot_turn(room, agent):
    seat = room["turn"]
    if room["stage"] == "bid":
        # Transparent bidding policy. The three ResNet weights are for play only.
        counts = Counter(room["hands"][seat])
        power = 3*counts["D"] + 2*counts["X"] + counts["2"] + 3*sum(n==4 for n in counts.values())
        value = sum(power >= threshold for threshold in (2,4,6))
        if room["humans"] == 1 and len(room["bids"]) == 2:
            value = max(1, value)
        bid(room, value if value > max((v for _,v in room["bids"]),default=0) else 0)
    else:
        play(room, agent.predict(seat_game(room, seat)))


def is_bot(room):
    return room["turn"] is not None and room["turn"] >= room["humans"]


def visible(room, who):
    if who not in room["users"]:
        raise HTTPException(403, "请凭房间号加入，或使用原浏览器重连")
    seat = room["users"].index(who)
    out = {key:room[key] for key in ("code","version","stage","humans","turn","bids","lord",
                                      "points","delta","winner","results","error")}
    out.update(seat=seat, joined=len(room["users"]))
    if room["stage"] == "bid":
        out["hand"] = room["hands"][seat]
    elif room["stage"] in ("play", "finished"):
        game = seat_game(room, seat)
        out.update(hand=game.current_hand, bottom=room["bottom"], history=game.action_history,
                   target=game.target, counts=[game.remaining_cards[POSITIONS[(i-room["lord"])%3]]
                                              for i in range(3)], counter=game.counter(),
                   base=room["base"], bombs=game.bomb_count)
    return out


def install(app, database, owner, agent):
    # All state transitions run on the single server event loop. Inference is offloaded.
    watchers = {}
    workers = {}

    def read(code):
        with database() as db:
            row = db.execute("SELECT state FROM rooms WHERE code=?", (code,)).fetchone()
        if not row:
            raise HTTPException(404, "房间不存在，请核对房间号")
        return json.loads(row[0])

    def save(room):
        code = room["code"]
        room["version"] += 1
        with database() as db:
            db.execute("INSERT OR REPLACE INTO rooms VALUES(?,?,?)", (code, json.dumps(room), now()))
        for event in watchers.get(code, ()):
            event.set()

    async def drive(code):
        try:
            while True:
                room = read(code)
                if not is_bot(room) or room["error"]:
                    break
                version = room["version"]
                await asyncio.sleep(.55)
                try:
                    await run_in_threadpool(robot_turn, room, agent)
                except Exception:
                    logging.getLogger("uvicorn.error").exception("DouAI room inference failed")
                    room = read(code)
                    room["error"] = "AI 暂不可用，请检查模型并重试"
                if read(code)["version"] != version:
                    break
                save(room)
        finally:
            workers.pop(code,None)

    def wake(room):
        code = room["code"]
        if is_bot(room) and not room["error"] and code not in workers:
            workers[code] = asyncio.create_task(drive(code))

    @app.post("/api/rooms")
    async def create_room(body: NewRoom, who=Depends(owner)):
        if body.humans < 3 and not agent.get_model_status()["ready"]:
            raise HTTPException(503,"模型未就绪，可以创建三人真人局")
        with database() as db:
            while True:
                code = str(100000 + secrets.randbelow(900000))
                if not db.execute("SELECT 1 FROM rooms WHERE code=?",(code,)).fetchone():
                    break
        room = dict(code=code, version=0, humans=body.humans, users=[who], turn=None,
                    bids=[], lord=None, points=[0]*3, delta=[0]*3, stage="waiting",
                    winner=None, results=[], error=None)
        if body.humans == 1:
            deal(room)
        save(room)
        wake(room)
        return visible(room,who)

    @app.post("/api/rooms/{code}/join")
    async def join(code: str, who=Depends(owner)):
        room = read(code)
        if who not in room["users"]:
            if room["stage"] != "waiting":
                raise HTTPException(409,"房间已满")
            room["users"].append(who)
            if len(room["users"]) == room["humans"]:
                deal(room)
            save(room)
        wake(room)
        return visible(room,who)

    @app.get("/api/rooms/{code}")
    async def snapshot(code: str, who=Depends(owner)):
        room = read(code)
        view = visible(room,who)
        wake(room)
        return view

    @app.post("/api/rooms/{code}/act")
    async def act(code: str, body: Command, who=Depends(owner)):
        room = read(code)
        if who not in room["users"]:
            raise HTTPException(403,"未加入房间")
        if body.version != room["version"]:
            raise HTTPException(409,"牌局已更新")
        seat = room["users"].index(who)
        if body.op == "again" and seat == 0 and room["stage"] == "finished":
            deal(room)
        elif body.op == "retry" and room["error"]:
            room["error"] = None
        elif seat != room["turn"]:
            raise ValueError("当前未轮到你")
        elif room["stage"] == "bid" and body.op == "bid":
            bid(room,body.bid)
        elif room["stage"] == "play" and body.op in ("play","pass"):
            if body.op == "play" and not body.cards:
                raise ValueError("请选择手牌")
            play(room, "" if body.op == "pass" else body.cards)
        else:
            raise ValueError("不能在当前阶段执行该操作")
        save(room)
        wake(room)
        return visible(room,who)

    @app.websocket("/api/rooms/{code}/live")
    async def live(ws: WebSocket, code: str):
        await ws.accept()
        event = asyncio.Event()
        try:
            token = await asyncio.wait_for(ws.receive_text(), timeout=8)
            who = sha256(token.encode()).hexdigest()
            room = read(code)
            if who not in room["users"]:
                await ws.close(code=1008)
                return
            watchers.setdefault(code,set()).add(event)
            wake(room)
            event.set()
            while True:
                try:
                    await asyncio.wait_for(event.wait(), timeout=12)
                except asyncio.TimeoutError:
                    await ws.send_json({"ping":True})
                    continue
                event.clear()
                await ws.send_json(visible(read(code),who))
        except (WebSocketDisconnect,HTTPException,RuntimeError,asyncio.TimeoutError):
            with suppress(RuntimeError, WebSocketDisconnect):
                await ws.close()
        finally:
            if code in watchers:
                watchers[code].discard(event)
                if not watchers[code]:
                    del watchers[code]
