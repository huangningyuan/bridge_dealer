"""半自动成功率计算核心: 打法数据模型 + 交叉组合算法"""
from itertools import product, combinations
from math import comb

from bridge_cards import (
    SUITS, HONOR_RANKS, NON_HONOR_RANKS,
    card_id, suit_of, rank_of,
    card_text, hcp_of, is_ace,
    enumerate_suit_candidates, SuitCandidate,
)
from bridge_dist import _OPP_SPLIT_TABLE, exact_dist


def parse_contract(name):
    level = int(name[0])
    denom = name[1:]
    denom_map = {'♠': 0, '♥': 1, '♦': 2, '♣': 3, 'NT': -1}
    trump_suit = denom_map.get(denom, -1)
    target_tricks = level + 6
    target_losers = 13 - target_tricks
    return {
        'level': level,
        'denom': denom,
        'trump_suit': trump_suit,
        'target_tricks': target_tricks,
        'target_losers': target_losers,
    }


def compute_lead_in_probability(excluded_S, suit, suit_len_N):
    s_in_S = sum(1 for c in excluded_S if suit_of(c) == suit)
    s_out = 13 - s_in_S - suit_len_N
    if s_out <= 0:
        return 0.0
    total_opp = 26
    total_w = 0.0
    for a in range(0, s_out + 1):
        total_w += exact_dist(s_out, a) * a
    pct_per_opp = total_w / total_opp
    return pct_per_opp


def compute_outside_hcp(excluded_S):
    outside_pool = frozenset(c for c in range(52) if c not in excluded_S)
    return sum(hcp_of(c) for c in outside_pool if rank_of(c) in HONOR_RANKS)


def card_in_west_prob(cid, west_hcp, outside_hcp):
    h = hcp_of(cid)
    if west_hcp is None:
        return 0.5
    if west_hcp < h:
        return 0.0
    denom = outside_hcp - h
    if denom <= 0:
        return 0.5
    return max(0.0, (west_hcp - h / 2) / denom)


def joint_hcp_probability(must_west, must_east, free_cards,
                          west_hcp, east_hcp, outside_hcp,
                          outside_honor_count=None,
                          west_total=13, east_total=13,
                          all_pool_hcp_cards=None):
    """
    条件概率: P(must_west 在 W 且 must_east 在 E | EW HCP 约束)

    分母 = 所有满足 HCP 约束的 E/W 分牌分布总数（枚举全部 EW 池有 HCP 的大牌）
    分子 = 同时满足 must/avoid 和 HCP 约束的分布总数

    free_cards 用于枚举 must 之外的自由大牌分配（分子）。
    all_pool_hcp_cards 用于枚举全部 EW 池有 HCP 大牌分配（分母）。
    """
    must_w_hcp = sum(hcp_of(c) for c in must_west)
    must_e_hcp = sum(hcp_of(c) for c in must_east)
    must_w_count = len(must_west)
    must_e_count = len(must_east)

    if west_hcp is not None and must_w_hcp > west_hcp:
        return 0.0
    if east_hcp is not None and must_e_hcp > east_hcp:
        return 0.0

    free_list = sorted(free_cards)
    F = len(free_list)

    if all_pool_hcp_cards is not None:
        den_pool_list = sorted(all_pool_hcp_cards)
    else:
        den_pool_list = sorted(free_cards | must_west | must_east)

    F_den = len(den_pool_list)

    if outside_honor_count is not None:
        s = 26 - outside_honor_count
    else:
        total_h = F_den
        s = 26 - total_h

    if west_hcp is None and east_hcp is None:
        num = comb(s, west_total - must_w_count) if 0 <= west_total - must_w_count <= s else 0
        den = comb(26, west_total)
        return num / den if den > 0 else 0.0

    if F > 7:
        return _joint_hcp_probability_approx(
            must_west, must_east, free_cards,
            west_hcp, east_hcp, outside_hcp,
            outside_honor_count, west_total, east_total,
        )

    num_weight = 0
    for mask in range(1 << F):
        w_hcp = must_w_hcp
        e_hcp = must_e_hcp
        w_count = must_w_count
        for i, cid in enumerate(free_list):
            h = hcp_of(cid)
            if mask & (1 << i):
                w_hcp += h
                w_count += 1
            else:
                e_hcp += h

        if west_hcp is not None and w_hcp > west_hcp:
            continue
        if east_hcp is not None and e_hcp > east_hcp:
            continue

        w_small = west_total - w_count
        if w_small < 0 or w_small > s:
            continue

        num_weight += comb(s, w_small)

    den_weight = 0
    for mask in range(1 << F_den):
        w_hcp = 0
        e_hcp = 0
        w_count = 0
        for i, cid in enumerate(den_pool_list):
            h = hcp_of(cid)
            if mask & (1 << i):
                w_hcp += h
                w_count += 1
            else:
                e_hcp += h

        if west_hcp is not None and w_hcp > west_hcp:
            continue
        if east_hcp is not None and e_hcp > east_hcp:
            continue

        w_small = west_total - w_count
        if w_small < 0 or w_small > s:
            continue

        den_weight += comb(s, w_small)

    return num_weight / den_weight if den_weight > 0 else 0.0


def _joint_hcp_probability_approx(must_west, must_east, free_cards,
                                  west_hcp, east_hcp, outside_hcp,
                                  outside_honor_count, west_total, east_total):
    """F > 15 时的近似退避：用独立 card_in_west_prob 乘积 + HCP 可行性检查。"""
    must_w_hcp = sum(hcp_of(c) for c in must_west)
    must_e_hcp = sum(hcp_of(c) for c in must_east)
    must_w_count = len(must_west)
    must_e_count = len(must_east)

    if west_hcp is not None and must_w_hcp > west_hcp:
        return 0.0
    if east_hcp is not None and must_e_hcp > east_hcp:
        return 0.0

    p_must_w = 1.0
    for c in must_west:
        p_must_w *= card_in_west_prob(c, west_hcp, outside_hcp) if west_hcp else 0.5

    p_must_e = 1.0
    for c in must_east:
        p_must_e *= (1.0 - card_in_west_prob(c, west_hcp, outside_hcp)) if west_hcp else 0.5

    free_list = sorted(free_cards)
    F = len(free_list)

    if F == 0:
        return p_must_w * p_must_e

    free_total = 0.0
    for mask in range(1 << F):
        w_here = 0
        e_here = 0
        alloc_p = 1.0
        for i, cid in enumerate(free_list):
            h = hcp_of(cid)
            if mask & (1 << i):
                if west_hcp is not None:
                    p = card_in_west_prob(cid, west_hcp, outside_hcp)
                else:
                    p = 0.5
                w_here += h
            else:
                if west_hcp is not None:
                    p = 1.0 - card_in_west_prob(cid, west_hcp, outside_hcp)
                else:
                    p = 0.5
                e_here += h
            alloc_p *= p

        w_ok = west_hcp is None or (must_w_hcp + w_here) <= west_hcp
        e_ok = east_hcp is None or (must_e_hcp + e_here) <= east_hcp

        if w_ok and e_ok:
            free_total += alloc_p

    return p_must_w * p_must_e * free_total


class HonorPattern:
    __slots__ = ('suit', 'honor_set', 'honor_hcp', 'suit_len_N',
                 'suit_out', 'lead_in_p', 'fill_weight', 'label',
                 'excluded_S', 'hit_mask', 'west_hcp_target', 'outside_hcp',
                 'mask_set')

    def __init__(self, suit, honor_set, honor_hcp, suit_len_N,
                 suit_out, lead_in_p, fill_weight, excluded_S=frozenset(),
                 hit_mask=0, west_hcp_target=None, mask_set=None):
        self.suit = suit
        self.honor_set = honor_set
        self.honor_hcp = honor_hcp
        self.suit_len_N = suit_len_N
        self.suit_out = suit_out
        self.lead_in_p = lead_in_p
        self.fill_weight = fill_weight
        self.excluded_S = excluded_S
        self.hit_mask = hit_mask
        self.west_hcp_target = west_hcp_target
        self.outside_hcp = compute_outside_hcp(excluded_S)
        self.mask_set = mask_set if mask_set is not None else frozenset({hit_mask})
        self.label = self._make_label()

    def _make_label(self):
        honors = [card_text(c) for c in sorted(self.honor_set)]
        return f"{SUITS[self.suit]} [{self.suit_len_N}] {' '.join(honors)}"

    def is_in_west_pool(self, cid):
        return cid not in self.excluded_S and cid not in self.honor_set


def enumerate_north_honor_patterns(excluded_S, suit, suit_len_N,
                                    must_have=frozenset(), avoid=frozenset(),
                                    focus_honors=frozenset()):
    if suit_len_N <= 0:
        return []

    if not focus_honors:
        focus_honors = frozenset(must_have) | frozenset(avoid)

    if not focus_honors:
        return []

    focused = []
    small_pool = []
    for rank in range(13):
        cid = card_id(suit, rank)
        if cid in excluded_S:
            continue
        if rank in HONOR_RANKS and cid in focus_honors:
            focused.append(cid)
        else:
            small_pool.append(cid)

    small_count = len(small_pool)
    mh = set(must_have)
    av = set(avoid)
    s_in_S = sum(1 for c in excluded_S if suit_of(c) == suit)
    suit_out = 13 - s_in_S - suit_len_N
    lead_in_p = compute_lead_in_probability(excluded_S, suit, suit_len_N)

    results = []
    for k in range(len(focused) + 1):
        fill_count = suit_len_N - k
        if fill_count < 0 or fill_count > small_count:
            continue
        fill_w = comb(small_count, fill_count)
        for subset in combinations(focused, k):
            hs = frozenset(subset)
            if mh and not mh.issubset(hs):
                continue
            if av and av & hs:
                continue
            hcp = sum(hcp_of(c) for c in hs)
            results.append(HonorPattern(
                suit=suit, honor_set=hs, honor_hcp=hcp,
                suit_len_N=suit_len_N, suit_out=suit_out,
                lead_in_p=lead_in_p, fill_weight=fill_w,
                excluded_S=excluded_S,
            ))
    return results


class CondGroup:
    __slots__ = ('suit_len_min', 'suit_len_max', 'must_have', 'avoid',
                 'alt_suit_conds', 'cross_honor_conds')

    def __init__(self, suit_len_min=0, suit_len_max=None,
                 must_have=frozenset(), avoid=frozenset(),
                 alt_suit_conds=None, cross_honor_conds=None):
        self.suit_len_min = suit_len_min
        self.suit_len_max = suit_len_max
        self.must_have = frozenset(must_have)
        self.avoid = frozenset(avoid)
        self.alt_suit_conds = alt_suit_conds or []
        self.cross_honor_conds = cross_honor_conds or []

    def matches_self(self, hp):
        for cid in self.avoid:
            if cid in hp.honor_set:
                return False
        return True

    def cross_check(self, hps_all):
        for cond in self.cross_honor_conds:
            s, mh, av = cond[0], frozenset(cond[1]), frozenset(cond[2])
            if mh and not mh.issubset(hps_all[s].honor_set):
                return False
            if av and av & hps_all[s].honor_set:
                return False
        return True

    def _west_len_weight(self, suit_out):
        lmin = self.suit_len_min if self.suit_len_min is not None else 0
        lmax = self.suit_len_max if self.suit_len_max is not None else suit_out
        if lmin <= 0 and lmax >= suit_out:
            return 1.0
        w = 0.0
        for a in range(lmin, min(lmax, suit_out) + 1):
            md = min(a, suit_out - a)
            sym = (a == suit_out - a)
            w += exact_dist(suit_out, md) if sym else exact_dist(suit_out, md) / 2
        return w

    def cross_alt_weight(self, hps_all):
        w = 1.0
        for cond in self.alt_suit_conds:
            s, lmin, lmax = cond[0], cond[1], cond[2]
            so = hps_all[s].suit_out
            sub = 0.0
            for a in range(lmin, min(lmax, so) + 1):
                md = min(a, so - a)
                sym = (a == so - a)
                sub += exact_dist(so, md) if sym else exact_dist(so, md) / 2
            w *= sub
        return w

    def weight_factor(self, hp, hps_all=None):
        f = self._west_len_weight(hp.suit_out)
        w_hcp = getattr(hp, 'west_hcp_target', None)

        must_west = frozenset(cid for cid in self.must_have if hp.is_in_west_pool(cid))
        must_east = frozenset(cid for cid in self.avoid if hp.is_in_west_pool(cid))

        if w_hcp is not None or hps_all is not None:
            north_held = set()
            if hps_all is not None:
                for s in range(4):
                    north_held.update(hps_all[s].honor_set)
            else:
                north_held = hp.honor_set

            all_pool_honors = set()
            for suit in range(4):
                for rank in HONOR_RANKS[:4]:
                    cid = card_id(suit, rank)
                    if cid not in hp.excluded_S and cid not in north_held:
                        all_pool_honors.add(cid)

            free_cards = all_pool_honors - must_west - must_east

            o_hcp = sum(hcp_of(c) for c in all_pool_honors)
            o_count = len(all_pool_honors)
            e_hcp = (o_hcp - w_hcp) if w_hcp is not None else None

            joint_p = joint_hcp_probability(must_west, must_east, free_cards,
                                            w_hcp, e_hcp, o_hcp,
                                            outside_honor_count=o_count,
                                            all_pool_hcp_cards=all_pool_honors)
            f *= joint_p
        else:
            for cid in must_west:
                f *= 0.5
            for cid in must_east:
                f *= 0.5

        if hps_all is not None:
            f *= self.cross_alt_weight(hps_all)
        return f


class PlayPattern:
    __slots__ = (
        'pattern_id', 'play_type', 'lead_source',
        'cond_groups', 'group_expr',
        'success_tricks', 'success_losers',
        'fail_tricks', 'fail_losers',
        '_hp_key',
    )

    def __init__(self, pattern_id, play_type, lead_source,
                 suit_len_min=0, suit_len_max=None,
                 must_have=frozenset(), avoid=frozenset(),
                 alt_suit_conds=None, cross_honor_conds=None,
                 cond_groups=None,
                 group_expr=None,
                 success_tricks=0, success_losers=13,
                 fail_tricks=0, fail_losers=13,
                 _hp_key=None):
        self.pattern_id = pattern_id
        self.play_type = play_type
        self.lead_source = lead_source
        if cond_groups is not None:
            self.cond_groups = list(cond_groups)
        else:
            self.cond_groups = [CondGroup(
                suit_len_min=suit_len_min, suit_len_max=suit_len_max,
                must_have=must_have, avoid=avoid,
                alt_suit_conds=alt_suit_conds,
                cross_honor_conds=cross_honor_conds,
            )]
        self.group_expr = group_expr
        self.success_tricks = success_tricks
        self.success_losers = success_losers
        self.fail_tricks = fail_tricks
        self.fail_losers = fail_losers
        self._hp_key = _hp_key

    def matches(self, hp, n_vars=None):
        if self.group_expr:
            try:
                from bridge_logic import eval_logic_expr
                actual_nvars = n_vars or max(hp.hit_mask.bit_length(), 1)
                covered_mask = eval_logic_expr(self.group_expr, actual_nvars)
                if not (covered_mask & (1 << hp.hit_mask)):
                    return False
            except Exception:
                return False
        return any(g.matches_self(hp) for g in self.cond_groups)

    def cross_check(self, hps_all):
        return any(g.cross_check(hps_all) for g in self.cond_groups)

    def adjusted_weight_factor(self, hp, hps_all=None):
        if self.lead_source == '被首攻':
            lead_f = hp.lead_in_p
        elif self.lead_source == '不被首攻':
            lead_f = max(0.0, 1.0 - hp.lead_in_p)
        else:
            lead_f = 1.0
        w = 0.0
        for g in self.cond_groups:
            if not g.matches_self(hp):
                continue
            if hps_all is not None and not g.cross_check(hps_all):
                continue
            w += g.weight_factor(hp, hps_all)
        return w * lead_f


def _honor_labels(patterns):
    parts = []
    for hp in patterns:
        honors = ' '.join(card_text(c) for c in sorted(hp.honor_set))
        parts.append(f"{SUITS[hp.suit]}[{hp.suit_len_N}]{honors}")
    return '  '.join(parts)


class Scenario:
    __slots__ = ('patterns', 'play_patterns', 'weight', 'label', 'success',
                 'total_tricks_s', 'total_losers_s',
                 'total_tricks_f', 'total_losers_f', 'hit_mask')

    def __init__(self, patterns, play_patterns, weight):
        self.patterns = patterns
        self.play_patterns = play_patterns
        self.weight = weight
        self.label = _honor_labels(patterns)
        self.success = False
        self.total_tricks_s = 0
        self.total_losers_s = 0
        self.total_tricks_f = 0
        self.total_losers_f = 0
        self.hit_mask = 0


def _make_default_play_pattern(hp):
    mine = frozenset(c for c in hp.excluded_S if suit_of(c) == hp.suit)
    combined = mine | hp.honor_set
    top_count = 0
    for rank in range(5):
        if card_id(hp.suit, rank) in combined:
            top_count += 1
        else:
            break
    if top_count >= hp.suit_out:
        tricks = hp.suit_len_N
    else:
        tricks = top_count
    return PlayPattern(
        pattern_id=f"default-{SUITS[hp.suit]}-{top_count}",
        play_type="大牌顶张" if top_count > 0 else "默认",
        lead_source="不限",
        success_tricks=tricks,
        success_losers=0,
        fail_tricks=tricks,
        fail_losers=0,
        _hp_key=tuple(sorted(hp.honor_set)),
    )


def cross_combine(four_suit_patterns, play_patterns_by_suit,
                  target_tricks, target_losers,
                  n_vars_by_suit=None,
                  all_results=None, step3_groups=None,
                  excluded_S=frozenset(), west_hcp_target=None):
    if all_results is not None:
        return _cross_combine_direct(
            all_results, play_patterns_by_suit,
            target_tricks, target_losers,
            step3_groups or [], excluded_S, west_hcp_target,
        )

    active_hps = []
    active_pps = []
    for s in range(4):
        hps = four_suit_patterns[s]
        pps = play_patterns_by_suit[s]
        if not hps:
            return []
        filtered = []
        for hp in hps:
            hs_tuple = tuple(sorted(hp.honor_set))
            key_matched = [pp for pp in pps if pp._hp_key is not None and pp._hp_key == hs_tuple]
            if key_matched:
                filtered.append((hp, key_matched))
                continue
            loose = []
            for pp in pps:
                if any(cg.matches_self(hp) for cg in pp.cond_groups):
                    loose.append(pp)
            if loose:
                filtered.append((hp, loose))
            else:
                fallback = _make_default_play_pattern(hp)
                filtered.append((hp, [fallback]))
        active_hps.append([f[0] for f in filtered])
        active_pps.append([f[1] for f in filtered])

    all_scenarios = []

    for p in product(range(len(active_hps[0])), range(len(active_hps[1])),
                     range(len(active_hps[2])), range(len(active_hps[3]))):
        hps = [active_hps[s][p[s]] for s in range(4)]

        all_honor_sets = [hp.honor_set for hp in hps]
        combined = set()
        dup = False
        for hs in all_honor_sets:
            if combined & hs:
                dup = True
                break
            combined |= hs
        if dup:
            continue

        common_masks = frozenset.intersection(*[hp.mask_set for hp in hps])
        if not common_masks:
            continue
        resolved_mask = next(iter(common_masks))
        if len(common_masks) > 1:
            resolved_mask = max(common_masks)

        hp_weights = [hp.fill_weight for hp in hps]
        w = 1
        for hww in hp_weights:
            w *= hww
        if w <= 0:
            continue

        scenarios_for_this = _build_scenarios(hps, active_pps, p, w,
                                              target_tricks, target_losers)
        for sc in scenarios_for_this:
            sc.hit_mask = resolved_mask
        all_scenarios.extend(scenarios_for_this)

    return all_scenarios


def _cross_combine_direct(all_results, play_patterns_by_suit,
                          target_tricks, target_losers,
                          step3_groups, excluded_S, west_hcp_target):
    suit_out_cache = {}
    for s in range(4):
        s_in_S = sum(1 for c in excluded_S if suit_of(c) == s)
        suit_out_cache[s] = 13 - s_in_S

    suit_focus_honors = [frozenset() for _ in range(4)]
    for g in step3_groups:
        for cid in g.get('must_have', frozenset()):
            s = suit_of(cid)
            suit_focus_honors[s] = suit_focus_honors[s] | frozenset({cid})
        for cid in g.get('avoid', frozenset()):
            s = suit_of(cid)
            suit_focus_honors[s] = suit_focus_honors[s] | frozenset({cid})

    from collections import defaultdict
    honor_weight = defaultdict(float)
    for cards_fs, w in all_results:
        if w <= 0: continue
        mask = 0
        for gi, g in enumerate(step3_groups):
            mh = g['must_have']; av = g['avoid']
            if mh.issubset(cards_fs) and av.isdisjoint(cards_fs):
                mask |= (1 << gi)
        hs_list = []
        sl_list = []
        for s in range(4):
            hs = frozenset(
                c for c in cards_fs
                if suit_of(c) == s and rank_of(c) in HONOR_RANKS
            )
            sl = sum(1 for c in cards_fs if suit_of(c) == s)
            hs_list.append(hs)
            sl_list.append(sl)
        key = (mask, tuple(hs_list), tuple(sl_list))
        honor_weight[key] += w

    all_scenarios = []
    for (mask, hs_tuple, sl_tuple), tot_w in honor_weight.items():
        hps = []
        for s in range(4):
            hp = HonorPattern(
                suit=s, honor_set=hs_tuple[s],
                honor_hcp=sum(hcp_of(c) for c in hs_tuple[s]),
                suit_len_N=sl_tuple[s],
                suit_out=suit_out_cache[s] - sl_tuple[s],
                lead_in_p=compute_lead_in_probability(
                    excluded_S, s, sl_tuple[s]),
                fill_weight=1, excluded_S=excluded_S,
                hit_mask=mask, mask_set=frozenset({mask}),
                west_hcp_target=west_hcp_target,
            )
            hps.append(hp)

        filtered_pps = []
        for s in range(4):
            fh = suit_focus_honors[s]
            focus_hs = hps[s].honor_set & fh if fh else frozenset()
            hs_tuple = tuple(sorted(focus_hs))
            matched = [pp for pp in play_patterns_by_suit[s] if pp._hp_key is not None and pp._hp_key == hs_tuple]
            if not matched:
                matched = [_make_default_play_pattern(hps[s])]
            filtered_pps.append(matched)

        pps_per_suit = filtered_pps
        best_branches = None
        best_rate = -1.0
        best_sp_prod = -1.0
        for combo in product(
            *[range(len(pps)) for pps in pps_per_suit]
        ):
            for s in range(4):
                pp = pps_per_suit[s][combo[s]]
                if not pp.cross_check(hps): break
            else:
                sp_list = []; fp_list = []
                tricks_s_list = []; losers_s_list = []
                tricks_f_list = []; losers_f_list = []
                for s in range(4):
                    pp = pps_per_suit[s][combo[s]]
                    hp = hps[s]
                    sp = pp.adjusted_weight_factor(hp, hps_all=hps)
                    fp = max(0.0, 1.0 - sp)
                    sp_list.append(sp); fp_list.append(fp)
                    tricks_s_list.append(pp.success_tricks)
                    losers_s_list.append(pp.success_losers)
                    tricks_f_list.append(pp.fail_tricks)
                    losers_f_list.append(pp.fail_losers)

                succ_w = 0.0; tot_branch_w = 0.0
                branches = []
                for branch_mask in range(1, 16):
                    bw = float(tot_w); tt = 0; tl = 0
                    for s in range(4):
                        is_success = bool(branch_mask & (1 << s))
                        if is_success:
                            bw *= sp_list[s]
                            tt += tricks_s_list[s]
                            tl += losers_s_list[s]
                        else:
                            bw *= fp_list[s]
                            tt += tricks_f_list[s]
                            tl += losers_f_list[s]
                    if bw <= 0: continue
                    success = (tt >= target_tricks and tl <= target_losers)
                    tot_branch_w += bw
                    if success: succ_w += bw
                    branches.append((
                        bw, success, tt, tl,
                        tuple(pps_per_suit[s][combo[s]] for s in range(4))
                    ))
                if tot_branch_w <= 0: continue
                rate = succ_w / tot_branch_w

                sp_prod = 1.0
                for sp in sp_list:
                    sp_prod *= sp
                if rate > best_rate or (rate == best_rate and sp_prod > best_sp_prod):
                    best_rate = rate
                    best_sp_prod = sp_prod
                    best_branches = branches

        if best_branches is not None:
            for bw, success, tt, tl, pps_used in best_branches:
                sc = Scenario(hps, pps_used, bw)
                sc.total_tricks_s = tt
                sc.total_losers_s = tl
                sc.success = success
                sc.hit_mask = mask
                all_scenarios.append(sc)

    return all_scenarios


def _build_scenarios(hps, active_pps, indices, base_weight,
                     target_tricks, target_losers):
    pps_per_suit = [active_pps[s][indices[s]] for s in range(4)]
    all_combos = list(product(*[range(len(pps)) for pps in pps_per_suit]))
    scenarios = []
    for combo in all_combos:
        for s in range(4):
            pp = pps_per_suit[s][combo[s]]
            if not pp.cross_check(hps): break
        else:
            sp_list = []
            fp_list = []
            tricks_s_list = []
            losers_s_list = []
            tricks_f_list = []
            losers_f_list = []
            for s in range(4):
                pp = pps_per_suit[s][combo[s]]
                hp = hps[s]
                sp = pp.adjusted_weight_factor(hp, hps_all=hps)
                fp = max(0.0, 1.0 - sp)
                sp_list.append(sp)
                fp_list.append(fp)
                tricks_s_list.append(pp.success_tricks)
                losers_s_list.append(pp.success_losers)
                tricks_f_list.append(pp.fail_tricks)
                losers_f_list.append(pp.fail_losers)
            for branch_mask in range(16):
                branch_w = base_weight
                total_tricks = 0
                total_losers = 0
                for s in range(4):
                    is_success = bool(branch_mask & (1 << s))
                    if is_success:
                        branch_w *= sp_list[s]
                        total_tricks += tricks_s_list[s]
                        total_losers += losers_s_list[s]
                    else:
                        branch_w *= fp_list[s]
                        total_tricks += tricks_f_list[s]
                        total_losers += losers_f_list[s]
                if branch_w <= 0:
                    continue
                pps_used = tuple(pps_per_suit[s][combo[s]] for s in range(4))
                sc = Scenario(hps, pps_used, branch_w)
                sc.total_tricks_s = total_tricks
                sc.total_losers_s = total_losers
                sc.total_tricks_f = 0
                sc.total_losers_f = 0
                sc.success = (total_tricks >= target_tricks and total_losers <= target_losers)
                scenarios.append(sc)
    return scenarios


def compute_total_success_probability(scenarios):
    if not scenarios:
        return 0.0, (0.0, 0.0)
    w_success = sum(sc.weight for sc in scenarios if sc.success)
    w_total = sum(sc.weight for sc in scenarios)
    return (w_success / w_total * 100.0), (w_success, w_total)


def scenarios_to_step4_groups(scenarios, target_tricks, target_losers):
    groups = []
    idx = 0
    for sc in scenarios:
        g_honors = set()
        for hp in sc.patterns:
            g_honors |= hp.honor_set
        groups.append({
            'idx': idx,
            'must_have': frozenset(g_honors),
            'avoid': frozenset(),
            'weight': sc.weight,
            'success': sc.success,
            'tricks_s': sc.total_tricks_s,
            'losers_s': sc.total_losers_s,
            'label': sc.label,
        })
        idx += 1
    return groups


def _pp_signature(pp):
    cg_sigs = []
    for cg in pp.cond_groups:
        must_text = tuple(sorted(card_text(c) for c in cg.must_have))
        avoid_text = tuple(sorted(card_text(c) for c in cg.avoid))
        cg_sigs.append((cg.suit_len_min, cg.suit_len_max, must_text, avoid_text))
    return (pp.play_type, pp.lead_source,
            pp.success_tricks, pp.success_losers,
            pp.fail_tricks, pp.fail_losers,
            tuple(cg_sigs))


def aggregate_scenarios_by_mask(scenarios):
    mask_data = {}
    for sc in scenarios:
        m = sc.hit_mask
        d = mask_data.setdefault(m, {})
        pp_sigs = tuple(_pp_signature(pp) for pp in sc.play_patterns)
        g = d.setdefault(pp_sigs, {'w_succ': 0.0, 'w_total': 0.0, 'pps': sc.play_patterns})
        g['w_total'] += sc.weight
        if sc.success:
            g['w_succ'] += sc.weight
    result = []
    for m, groups in mask_data.items():
        best = None
        for pp_sigs, g in groups.items():
            if g['w_total'] > 0:
                rate = g['w_succ'] / g['w_total'] * 100.0
            else:
                rate = 0.0
            if best is None or rate > best['rate']:
                best = {'rate': rate, 'pp_sigs': pp_sigs, 'pps': g['pps'],
                        'w_succ': g['w_succ'], 'w_total': g['w_total']}
        all_w_succ = sum(g['w_succ'] for g in groups.values())
        all_w_total = sum(g['w_total'] for g in groups.values())
        overall_rate = all_w_succ / all_w_total * 100.0 if all_w_total > 0 else 0.0
        result.append({
            'mask': m,
            'rate': overall_rate,
            'best_rate': best['rate'],
            'best_pp_sigs': best['pp_sigs'],
            'best_pps': best['pps'],
            'w_succ': all_w_succ,
            'w_total': all_w_total,
        })
    result.sort(key=lambda x: x['mask'])
    return result