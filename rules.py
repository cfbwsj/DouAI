"""Canonical public codes, DouZero ranks and legal play."""
from collections import Counter
import re
from vendor.moves import MovesGener

RANKS = "3456789TJQKA2XD"
NUMBERS = dict(zip(RANKS, [*range(3, 15), 17, 20, 30]))
CODES = {v: k for k, v in NUMBERS.items()}
DECK = Counter(RANKS[:-2] * 4 + "XD")


def compact(counts):
    return "".join(c * counts[c] for c in RANKS)


def parse(raw):
    raw = re.sub(r"[\s,，、]", "", raw.upper())
    raw = raw.replace("10", "T").replace("小王", "X").replace("大王", "D")
    if any(c not in RANKS for c in raw):
        raise ValueError("未知牌面，请用 3–9、10/T、JQKA、2、X 小王或 D 大王")
    counts = Counter(raw)
    if not counts <= DECK:
        raise ValueError("普通牌最多 4 张，大小王各 1 张")
    return compact(counts)


def shape(cards):
    """Return category and main rank. Wings follow the upstream generator."""
    if not cards:
        return "不出", 0
    if cards == "XD":
        return "王炸", 31
    counts = Counter(NUMBERS[c] for c in cards)
    n = len(cards)
    if len(counts) == 1:
        return ("", "单张", "对子", "三张", "炸弹")[n], next(iter(counts))
    ranks = sorted(counts)
    if ranks[-1] - ranks[0] == len(ranks) - 1 and len(set(counts.values())) == 1:
        times = counts[ranks[0]]
        if times < 4 and len(ranks) >= (0, 5, 3, 2)[times]:
            return ("", "顺子", "连对", "飞机")[times], ranks[0]
    sizes = sorted(counts.values())
    main = max(counts, key=counts.get)
    if sizes == [1, 3]:
        return "三带一", main
    if sizes == [2, 3]:
        return "三带二", main
    if sizes in ([1, 1, 4], [2, 4]):
        return "四带二单", main
    if sizes == [2, 2, 4]:
        return "四带二对", main
    for width, name in ((4, "飞机带单"), (5, "飞机带对")):
        k, extra = divmod(n, width)
        if extra or k < 2:
            continue
        for start in range(15 - k, 2, -1):
            body = range(start, start + k)
            if all(counts[r] == 3 for r in body):
                if width == 4 or all(counts[r] == 2 for r in ranks if r not in body):
                    return name, start
    raise ValueError("牌型无效，请检查张数及连续点数")


def beats(move, target):
    if not move:
        return bool(target)
    kind, rank = shape(move)
    if not target:
        return True
    other, base = shape(target)
    if kind == other:
        return len(move) == len(target) and rank > base
    return kind == "王炸" or (kind == "炸弹" and other != "王炸")


def legal(hand, target):
    generated = MovesGener([NUMBERS[c] for c in hand]).gen_moves()
    distinct = {"".join(CODES[i] for i in sorted(m)) for m in generated}
    return [m for m in sorted(distinct) if beats(m, target)] + ([""] if target else [])
