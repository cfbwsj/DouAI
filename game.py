"""Only the user's cards and public events exist in this state."""
from collections import Counter
from datetime import datetime, timezone
from rules import DECK, RANKS, parse, compact, shape, beats, legal

L, DOWN, UP = POSITIONS = ("landlord", "landlord_down", "landlord_up")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class GameState:
    def __init__(self, my_position, hand, bottom):
        if my_position not in POSITIONS:
            raise ValueError("身份无效")
        hand, bottom = parse(hand), parse(bottom)
        if len(bottom) != 3:
            raise ValueError("请录入 3 张底牌")
        if my_position == L and len(hand) == 20:
            if not Counter(bottom) <= Counter(hand):
                raise ValueError("20 张手牌必须包含所标记的底牌")
        elif len(hand) == 17:
            combined = parse(hand + bottom)
            if my_position == L:
                hand = combined
        else:
            raise ValueError("请录入 17 张初始手牌，地主也可录入含底牌的 20 张")
        self.my_position = my_position
        self.initial_hand = self.current_hand = hand
        self.landlord_cards = self.known_bottom = bottom
        self.played_cards = dict.fromkeys(POSITIONS, "")
        self.remaining_cards = {L: 20, DOWN: 17, UP: 17}
        self.unseen_cards = compact(DECK - Counter(hand))
        self.current_player = L
        self.last_valid_action = ""
        self.last_valid_player = None
        self.consecutive_passes = self.bomb_count = 0
        self.action_history = []
        self.winner = None

    @property
    def target(self):
        return "" if self.consecutive_passes == 2 else self.last_valid_action

    def actions(self):
        if self.current_player != self.my_position:
            raise ValueError("当前不是你的回合")
        return legal(self.current_hand, self.target)

    def play(self, player, cards, at=None):
        if self.winner:
            raise ValueError("牌局已结束")
        if self.current_player != player:
            raise ValueError("未轮到该玩家")
        move = parse(cards)
        if cards and not move:
            raise ValueError("请录入牌面或明确选择不出")
        kind, _ = shape(move)
        if not beats(move, self.target):
            raise ValueError("需要压过上手牌" if move else "首出不能不出")
        left = self.remaining_cards[player] - len(move)
        if left < 0:
            raise ValueError("超过玩家剩余张数")
        used = Counter(move)
        known = Counter(self.known_bottom)
        if player == L:
            known -= used
            if known.total() > left:
                raise ValueError("地主剩余张数不足以容纳已知底牌")
        if player == self.my_position:
            pool = Counter(self.current_hand)
            if not used <= pool:
                raise ValueError("手牌中没有这些牌")
            self.current_hand = compact(pool - used)
        else:
            pool = Counter(self.unseen_cards)
            if not used <= pool:
                raise ValueError("超出另外两家可用的牌")
            if self.my_position != L and not known <= pool - used:
                raise ValueError("与地主已知底牌冲突")
            self.unseen_cards = compact(pool - used)
        self.known_bottom = compact(known)
        self.remaining_cards[player] = left
        self.played_cards[player] += move
        if move:
            self.last_valid_action, self.last_valid_player = move, player
            self.consecutive_passes = 0
            self.bomb_count += int(kind in ("炸弹", "王炸"))
        else:
            self.consecutive_passes += 1
        self.action_history.append(dict(seq=len(self.action_history)+1, player=player,
                                        cards=move, kind=kind, remaining=left,
                                        passed=not move, time=at or now()))
        if not left:
            self.winner = player
            self.current_player = None
        else:
            self.current_player = POSITIONS[(POSITIONS.index(player) + 1) % 3]

    def counter(self):
        return [dict(rank=c, total=DECK[c], mine=self.current_hand.count(c),
                     played=sum(s.count(c) for s in self.played_cards.values()),
                     others=self.unseen_cards.count(c)) for c in reversed(RANKS)]

    def view(self):
        return dict(vars(self), target=self.target, counter=self.counter(), landlord_position=L,
                    game_status="finished" if self.winner else "playing",
                    winning_side=("地主" if self.winner == L else "农民") if self.winner else None)
