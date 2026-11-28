"""桥牌基础工具: 牌张编码、枚举、原子事件计算"""
from itertools import combinations
from math import comb
import math

SUITS = ['♠', '♥', '♦', '♣']
SUIT_COLORS = ['#000000', '#cc0000', '#cc0000', '#000000']
RANK_LABELS = ['A', 'K', 'Q', 'J', '10', '9', '8', '7', '6', '5', '4', '3', '2']
HCP_MAP = {0: 4, 1: 3, 2: 2, 3: 1, 4: 0}
HONOR_RANKS = [0, 1, 2, 3, 4]
NON_HONOR_RANKS = list(range(5, 13))
ACE_RANK = 0
TEN_RANK = 4
MAX_GROUPS = 8


def card_id(suit, rank):
    return suit * 13 + rank


def suit_of(cid):
    return cid // 13


def rank_of(cid):
    return cid % 13


def is_ace(cid):
    return rank_of(cid) == ACE_RANK


SUIT_CHARS = ['s', 'h', 'd', 'c']
RANK_CHARS = ['A', 'K', 'Q', 'J', 'T', '9', '8', '7', '6', '5', '4', '3', '2']
_RANK_CHAR_TO_IDX = {c: i for i, c in enumerate(RANK_CHARS)}
_SUIT_CHAR_TO_IDX = {c: i for i, c in enumerate(SUIT_CHARS)}


def card_text(cid):
    return SUIT_CHARS[suit_of(cid)] + RANK_CHARS[rank_of(cid)]


def format_suit_display(cards_fs, suit, total_in_suit, hit_union=frozenset()):
    honor_chars = []
    for r in HONOR_RANKS:
        cid = suit * 13 + r
        if cid in cards_fs:
            if r == TEN_RANK and cid not in hit_union:
                continue
            honor_chars.append(RANK_LABELS[r])
    small_n = max(0, total_in_suit - len(honor_chars))
    parts = honor_chars + ['x'] * small_n
    return ' '.join(parts) if parts else '—'


def card_from_text(txt):
    if len(txt) != 2:
        raise ValueError(f"无效牌张: {txt}")
    s = _SUIT_CHAR_TO_IDX[txt[0].lower()]
    r = _RANK_CHAR_TO_IDX[txt[1].upper()]
    return card_id(s, r)


def is_ten(cid):
    return rank_of(cid) == TEN_RANK


def hcp_of(cid):
    return HCP_MAP.get(rank_of(cid), 0)


def card_label(cid):
    return SUITS[suit_of(cid)] + RANK_LABELS[rank_of(cid)]


class SuitCandidate:
    __slots__ = ('honor_set', 'honor_hcp', 'ace_count', 'fill_weight')

    def __init__(self, honor_set, honor_hcp, ace_count, fill_weight):
        self.honor_set = honor_set
        self.honor_hcp = honor_hcp
        self.ace_count = ace_count
        self.fill_weight = fill_weight


def enumerate_suit_candidates(excluded_cards, suit, shape_suit):
    available_honors = []
    small_count = 0
    for rank in range(13):
        cid = card_id(suit, rank)
        if cid in excluded_cards:
            continue
        if rank in HONOR_RANKS:
            available_honors.append(cid)
        else:
            small_count += 1

    result = []
    k_max = min(len(available_honors), shape_suit)
    for k in range(k_max + 1):
        fill_count = shape_suit - k
        if fill_count < 0 or fill_count > small_count:
            continue
        fill_w = comb(small_count, fill_count)
        for subset in combinations(available_honors, k):
            h_set = frozenset(subset)
            h_hcp = sum(hcp_of(c) for c in subset)
            h_ace = sum(1 for c in subset if is_ace(c))
            result.append(SuitCandidate(h_set, h_hcp, h_ace, fill_w))
    return result


def enumerate_all(excluded_cards, shape, target_hcp, ace_min, ace_max):
    suit_candidates = [enumerate_suit_candidates(excluded_cards, s, shape[s]) for s in range(4)]
    results = []

    def dfs(s, cur_hcp, cur_ace, cur_w, cur_cards):
        if s == 4:
            if cur_hcp != target_hcp:
                return
            if cur_ace < ace_min or cur_ace > ace_max:
                return
            results.append((cur_cards, cur_w))
            return

        for cand in suit_candidates[s]:
            nh = cur_hcp + cand.honor_hcp
            if nh > target_hcp:
                continue
            na = cur_ace + cand.ace_count
            if na > ace_max:
                continue
            dfs(s + 1, nh, na, cur_w * cand.fill_weight, cur_cards | cand.honor_set)

    dfs(0, 0, 0, 1, frozenset())
    return results


def compute_masked_weights(results, groups):
    n = len(groups)
    mask_w = {}
    mask_samples = {}
    total_B = 0
    for cards_fs, w in results:
        mask = 0
        for i, g in enumerate(groups):
            must_have = g.get('must_have', frozenset())
            avoid = g.get('avoid', frozenset())
            hit = must_have.issubset(cards_fs) and (avoid & cards_fs) == frozenset()
            if hit:
                mask |= 1 << i
        mask_w[mask] = mask_w.get(mask, 0) + w
        mask_samples.setdefault(mask, []).append((cards_fs, w))
        total_B += w
    for m in range(1 << n):
        mask_w.setdefault(m, 0)
        mask_samples.setdefault(m, [])
    return mask_w, total_B, mask_samples


def compute_atomic_table(mask_w, total_B, else_rate, n_groups):
    atoms = []
    for mask in range(1 << n_groups):
        w = mask_w.get(mask, 0)
        prob = w / total_B if total_B > 0 else 0.0
        hit = [i for i in range(n_groups) if (mask >> i) & 1]
        hc = len(hit)
        if hc == 0:
            rate, rule = else_rate, "else"
        elif hc == 1:
            rate, rule = 100.0, f"自动=G{hit[0]+1}(默认100)"
        else:
            rate, rule = None, "手动★"
        atoms.append({'mask': mask, 'hit': hit, 'prob': prob, 'rate': rate, 'rule': rule, 'weight': w})
    return atoms

