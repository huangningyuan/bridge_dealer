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

    if not must_west and not must_east:
        return 1.0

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
                 'mask_set', 'all_honors')

    def __init__(self, suit, honor_set, honor_hcp, suit_len_N,
                 suit_out, lead_in_p, fill_weight, excluded_S=frozenset(),
                 hit_mask=0, west_hcp_target=None, mask_set=None, all_honors=None):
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
        self.all_honors = all_honors if all_honors is not None else honor_set
        self.label = self._make_label()

    def _make_label(self):
        honors = [card_text(c) for c in sorted(self.honor_set)]
        return f"{SUITS[self.suit]} [{self.suit_len_N}] {' '.join(honors)}"

    def is_in_west_pool(self, cid):
        return cid not in self.excluded_S and cid not in self.all_honors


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
                 'alt_suit_conds', 'cross_honor_conds',
                 'result_tricks', 'result_losers', 'result_name')

    def __init__(self, suit_len_min=0, suit_len_max=None,
                 must_have=frozenset(), avoid=frozenset(),
                 alt_suit_conds=None, cross_honor_conds=None,
                 result_tricks=None, result_losers=None, result_name=None):
        self.suit_len_min = suit_len_min
        self.suit_len_max = suit_len_max
        self.must_have = frozenset(must_have)
        self.avoid = frozenset(avoid)
        self.alt_suit_conds = alt_suit_conds or []
        self.cross_honor_conds = cross_honor_conds or []
        self.result_tricks = result_tricks
        self.result_losers = result_losers
        self.result_name = result_name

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
        'outcomes_spec',
        '_hp_key',
    )

    def __init__(self, pattern_id, play_type, lead_source=None,
                 suit_len_min=0, suit_len_max=None,
                 must_have=frozenset(), avoid=frozenset(),
                 alt_suit_conds=None, cross_honor_conds=None,
                 cond_groups=None,
                 group_expr=None,
                 success_tricks=0, success_losers=13,
                 fail_tricks=0, fail_losers=13,
                 outcomes_spec=None,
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
        if outcomes_spec is not None:
            self.outcomes_spec = list(outcomes_spec)
        else:
            self.outcomes_spec = [
                {'name': '好', 'tricks': success_tricks, 'losers': success_losers, 'prob_share': 1.0},
                {'name': '差', 'tricks': fail_tricks, 'losers': fail_losers, 'prob_share': 0.0},
            ]
        self._hp_key = _hp_key

    @property
    def is_multi_outcome(self):
        return any(cg.result_tricks is not None for cg in self.cond_groups)

    def _build_outcomes(self, hp, hps_all=None):
        if self.is_multi_outcome:
            return self._build_multi_outcomes(hp, hps_all)
        return self._build_legacy_outcomes(hp, hps_all)

    def _build_multi_outcomes(self, hp, hps_all):
        fallback_t = self.fail_tricks
        fallback_l = self.fail_losers
        weight_sum = 0.0
        outcomes = []
        for cg in self.cond_groups:
            if cg.result_tricks is None:
                continue
            if not cg.matches_self(hp):
                continue
            if hps_all is not None and not cg.cross_check(hps_all):
                continue
            w = cg.weight_factor(hp, hps_all)
            if w <= 0:
                continue
            weight_sum += w
            outcomes.append({
                'prob': w,
                'tricks': cg.result_tricks,
                'losers': cg.result_losers,
            })
        if weight_sum < 1.0:
            outcomes.append({
                'prob': max(0.0, 1.0 - weight_sum),
                'tricks': fallback_t,
                'losers': fallback_l,
            })
        elif weight_sum > 1.0:
            factor = 1.0 / weight_sum
            for o in outcomes:
                o['prob'] *= factor
        if not outcomes:
            outcomes.append({
                'prob': 1.0,
                'tricks': fallback_t,
                'losers': fallback_l,
            })
        return outcomes

    def _build_legacy_outcomes(self, hp, hps_all):
        cond_w = self.adjusted_weight_factor(hp, hps_all=hps_all)
        if cond_w < 0:
            cond_w = 0.0
        outcomes = []
        total_share = sum(o.get('prob_share', 1.0) for o in self.outcomes_spec)
        if total_share <= 0:
            total_share = 1.0
        for o in self.outcomes_spec:
            share = o.get('prob_share', 1.0) / total_share
            outcomes.append({
                'prob': cond_w * share,
                'tricks': o['tricks'],
                'losers': o['losers'],
            })
        if outcomes:
            outcomes[-1]['prob'] = max(0.0, 1.0 - sum(o['prob'] for o in outcomes[:-1]))
        return outcomes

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
        w = 0.0
        for g in self.cond_groups:
            if not g.matches_self(hp):
                continue
            if hps_all is not None and not g.cross_check(hps_all):
                continue
            w += g.weight_factor(hp, hps_all)
        return w


def _honor_labels(patterns):
    parts = []
    for hp in patterns:
        honors = ' '.join(card_text(c) for c in sorted(hp.honor_set))
        parts.append(f"{SUITS[hp.suit]}[{hp.suit_len_N}]{honors}")
    return '  '.join(parts)


class Scenario:
    __slots__ = ('patterns', 'play_patterns', 'dfs_prob', 'base_weight',
                 'label', 'success',
                 'total_tricks_s', 'total_losers_s',
                 'total_tricks_f', 'total_losers_f', 'hit_mask')

    def __init__(self, patterns, play_patterns, dfs_prob, base_weight=1.0):
        self.patterns = patterns
        self.play_patterns = play_patterns
        self.dfs_prob = dfs_prob
        self.base_weight = base_weight
        self.label = _honor_labels(patterns)
        self.success = False
        self.total_tricks_s = 0
        self.total_losers_s = 0
        self.total_tricks_f = 0
        self.total_losers_f = 0
        self.hit_mask = 0

    @property
    def weight(self):
        return self.dfs_prob * self.base_weight


def _make_default_play_pattern(hp):
    south_suit = [c for c in hp.excluded_S if suit_of(c) == hp.suit]
    south_len = len(south_suit)
    combined_ranks = set()
    for c in hp.all_honors:
        r = rank_of(c)
        if r < 5:
            combined_ranks.add(r)
    for c in south_suit:
        r = rank_of(c)
        if r < 5:
            combined_ranks.add(r)
    top_count = 0
    for rank in range(5):
        if rank in combined_ranks:
            top_count += 1
        else:
            break
    if 0 in combined_ranks:
        if top_count >= hp.suit_out:
            tricks = max(hp.suit_len_N, south_len)
        else:
            tricks = min(top_count, max(hp.suit_len_N, south_len))
        losers = 0
    else:
        ew_top_count = 0
        for rank in range(5):
            if rank not in combined_ranks:
                ew_top_count += 1
            else:
                break
        tricks = 0
        losers = min(ew_top_count, min(hp.suit_len_N, south_len))
    return PlayPattern(
        pattern_id=f"default-{SUITS[hp.suit]}",
        play_type="大牌顶张",
        success_tricks=tricks,
        success_losers=losers,
        fail_tricks=tricks,
        fail_losers=losers,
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
            return [], {}
        filtered = []
        for hp in hps:
            hs_tuple = tuple(sorted(hp.honor_set))
            key_matched = [pp for pp in pps if pp._hp_key is not None and pp._hp_key == hs_tuple]
            if key_matched:
                has_top = any(pp.play_type == '大牌顶张' for pp in key_matched)
                if not has_top:
                    key_matched.append(_make_default_play_pattern(hp))
                filtered.append((hp, key_matched))
                continue
            loose = []
            for pp in pps:
                if any(cg.matches_self(hp) for cg in pp.cond_groups):
                    loose.append(pp)
            if loose:
                has_top = any(pp.play_type == '大牌顶张' for pp in loose)
                if not has_top:
                    loose.append(_make_default_play_pattern(hp))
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

    return all_scenarios, {}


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
    honor_weight = defaultdict(lambda: {'w': 0, 'sample': None})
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
            fh = suit_focus_honors[s]
            if fh:
                hs = frozenset(
                    c for c in cards_fs
                    if suit_of(c) == s and rank_of(c) in HONOR_RANKS and c in fh
                )
            else:
                hs = frozenset()
            sl = sum(1 for c in cards_fs if suit_of(c) == s)
            hs_list.append(hs)
            sl_list.append(sl)
        key = (mask, tuple(hs_list), tuple(sl_list))
        honor_weight[key]['w'] += w
        if honor_weight[key]['sample'] is None:
            honor_weight[key]['sample'] = cards_fs

    all_scenarios = []
    mask_trees = defaultdict(list)
    for (mask, hs_tuple, sl_tuple), entry in honor_weight.items():
        tot_w = entry['w']
        sample_cards = entry['sample']
        hps = []
        for s in range(4):
            all_h = frozenset(
                c for c in sample_cards
                if suit_of(c) == s and rank_of(c) in HONOR_RANKS
            )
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
                all_honors=all_h,
            )
            hps.append(hp)

        filtered_pps = []
        for s in range(4):
            fh = suit_focus_honors[s]
            focus_hs = hps[s].honor_set & fh if fh else frozenset()
            hs_tuple_sorted = tuple(sorted(focus_hs))
            matched = [pp for pp in play_patterns_by_suit[s] if pp._hp_key is not None and pp._hp_key == hs_tuple_sorted]
            valid = [pp for pp in matched if pp.cross_check(hps)]
            if not valid:
                valid = [_make_default_play_pattern(hps[s])]
            else:
                has_top = any(pp.play_type == '大牌顶张' for pp in valid)
                if not has_top:
                    valid.append(_make_default_play_pattern(hps[s]))
            filtered_pps.append(valid)

        try:
            from bridge_dfs import build_candidates_from_pps, build_optimal_decision_tree
            cands = build_candidates_from_pps(hps, filtered_pps)
            mask_trees[mask].append((hps, cands, tot_w))
            root = build_optimal_decision_tree(cands, target_tricks, target_losers)
            pp_by_suit = [None] * 4
            if root is None:
                continue
            if root.get('is_leaf'):
                best_rate = 0.0
            else:
                best_rate = root['node_rate']
                node = root
                while node and not node.get('is_leaf'):
                    pp_by_suit[node['suit']] = node['pp']['pp']
                    node = node.get('success_child') or node.get('fail_child')
            if any(p is None for p in pp_by_suit):
                for s in range(4):
                    if pp_by_suit[s] is None and cands[s]:
                        pp_by_suit[s] = cands[s][0]['pp']
            sc = Scenario(hps, tuple(pp_by_suit), best_rate, base_weight=tot_w)
            sc.success = best_rate > 0
            sc.hit_mask = mask
            all_scenarios.append(sc)
        except Exception:
            pass

    return all_scenarios, dict(mask_trees)


def _build_scenarios(hps, active_pps, indices, base_weight,
                     target_tricks, target_losers):
    pps_per_suit = [active_pps[s][indices[s]] for s in range(4)]
    try:
        from bridge_dfs import build_candidates_from_pps, build_optimal_decision_tree
        cands = build_candidates_from_pps(hps, pps_per_suit)
        root = build_optimal_decision_tree(cands, target_tricks, target_losers)
        if root is None:
            return []
        pp_by_suit = [None] * 4
        if root.get('is_leaf'):
            best_rate = 0.0
        else:
            best_rate = root['node_rate']
            node = root
            while node and not node.get('is_leaf'):
                pp_by_suit[node['suit']] = node['pp']['pp']
                node = node.get('success_child') or node.get('fail_child')
        if any(p is None for p in pp_by_suit):
            for s in range(4):
                if pp_by_suit[s] is None and cands[s]:
                    pp_by_suit[s] = cands[s][0]['pp']
        sc = Scenario(hps, tuple(pp_by_suit), best_rate, base_weight=base_weight)
        sc.success = best_rate > 0
        return [sc]
    except Exception:
        return []


def serialize_tree(node):
    """把 build_optimal_decision_tree 返回的树压缩成紧凑 JSON 数组。"""
    if node is None:
        return None
    if node.get('is_leaf'):
        return ['L', bool(node.get('success', False))]
    pp = node.get('pp', {})
    outcomes = pp.get('outcomes', [])
    if not outcomes:
        st = pp.get('success_tricks', 0)
        sl = pp.get('success_losers', 0)
        ft = pp.get('fail_tricks', 0)
        fl = pp.get('fail_losers', 0)
        sp = pp.get('prob', 1.0)
        outcomes = [
            {'prob': sp, 'tricks': st, 'losers': sl},
            {'prob': max(0.0, 1.0 - sp), 'tricks': ft, 'losers': fl},
        ]
    children = node.get('children') or [
        node.get('success_child'), node.get('fail_child')
    ]
    children_arr = [serialize_tree(c) for c in children if c is not None]
    return ['N',
            node.get('suit', -1),
            node.get('cand_idx', -1),
            round(node.get('prob', 0.0), 6),
            round(node.get('node_rate', 0.0), 6),
            [round(o['prob'], 6) for o in outcomes],
            [o['tricks'] for o in outcomes],
            [o['losers'] for o in outcomes],
            node.get('tricks_left', 0),
            node.get('losers_left', 0),
            children_arr]


def deserialize_tree(arr):
    """反向还原成 build_optimal_decision_tree 的 dict 格式，自动兼容新旧两种数组格式。"""
    if arr is None:
        return None
    if arr[0] == 'L':
        return {'is_leaf': True, 'success': arr[1],
                'node_rate': 1.0 if arr[1] else 0.0}

    if len(arr) >= 11 and isinstance(arr[5], list):
        (_tag, suit, ci, prob, nr, op_arr, ot_arr, ol_arr, tl, ll, children_arr) = arr
        outcomes = []
        for i in range(len(op_arr)):
            outcomes.append({
                'prob': op_arr[i],
                'tricks': ot_arr[i],
                'losers': ol_arr[i],
            })
        pp_dict = {'outcomes': outcomes}
        if outcomes:
            pp_dict['prob'] = outcomes[0]['prob']
            pp_dict['success_tricks'] = outcomes[0]['tricks']
            pp_dict['success_losers'] = outcomes[0]['losers']
        if len(outcomes) >= 2:
            pp_dict['fail_tricks'] = outcomes[1]['tricks']
            pp_dict['fail_losers'] = outcomes[1]['losers']
        children = [deserialize_tree(c) for c in children_arr]
    else:
        (_tag, suit, ci, prob, nr, st, sl, ft, fl, tl, ll, succ_arr, fail_arr) = arr
        pp_dict = {
            'prob': prob,
            'success_tricks': st, 'success_losers': sl,
            'fail_tricks': ft, 'fail_losers': fl,
            'outcomes': [
                {'prob': prob, 'tricks': st, 'losers': sl},
                {'prob': max(0.0, 1.0 - prob), 'tricks': ft, 'losers': fl},
            ],
        }
        succ_node = deserialize_tree(succ_arr)
        fail_node = deserialize_tree(fail_arr)
        children = [c for c in (succ_node, fail_node) if c is not None]

    return {
        'suit': suit, 'cand_idx': ci,
        'pp': pp_dict,
        'prob': prob, 'node_rate': nr,
        'tricks_left': tl, 'losers_left': ll,
        'is_leaf': False,
        'children': children,
        'success_child': children[0] if children else None,
        'fail_child': children[1] if len(children) >= 2 else None,
    }


def build_tree_entries_for_json(mask_trees, target_tricks, target_losers):
    """从 mask_trees[(hps, cands, tot_w)] 构建可保存的树条目。"""
    from bridge_cards import card_text
    from bridge_dfs import build_optimal_decision_tree
    result = {}
    for mask, entries in mask_trees.items():
        mask_entries = []
        for hps, cands, tot_w in entries:
            root = build_optimal_decision_tree(cands, target_tricks, target_losers)
            hs_list = []
            for s in range(4):
                hs_list.append(sorted(hps[s].honor_set))
            mask_entries.append({
                'north_hs': hs_list,
                'weight': int(tot_w),
                'tree': serialize_tree(root) if root else None,
            })
        result[mask] = mask_entries
    return result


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
        cg_sigs.append((cg.suit_len_min, cg.suit_len_max, must_text, avoid_text,
                        cg.result_tricks, cg.result_losers))
    os_sig = tuple(
        tuple(o.get(k) for k in ('name', 'tricks', 'losers', 'prob_share'))
        for o in pp.outcomes_spec
    )
    return (pp.play_type,
            pp.success_tricks, pp.success_losers,
            pp.fail_tricks, pp.fail_losers,
            os_sig,
            tuple(cg_sigs))


def aggregate_scenarios_by_mask(scenarios):
    mask_w = {}
    mask_rate_num = {}
    mask_pp_groups = {}

    for sc in scenarios:
        m = sc.hit_mask
        bw = sc.base_weight
        mask_w[m] = mask_w.get(m, 0.0) + bw
        mask_rate_num[m] = mask_rate_num.get(m, 0.0) + sc.dfs_prob * bw

        pp_sigs = tuple(_pp_signature(pp) for pp in sc.play_patterns)
        g = mask_pp_groups.setdefault(m, {}).setdefault(pp_sigs, {
            'rate_num': 0.0, 'w_sum': 0.0, 'pps': sc.play_patterns,
        })
        g['rate_num'] += sc.dfs_prob * bw
        g['w_sum'] += bw

    result = []
    for m in mask_w:
        dfs_rate = (mask_rate_num[m] / mask_w[m] * 100.0) if mask_w[m] > 0 else 0.0

        best = None
        for pp_sigs, g in mask_pp_groups.get(m, {}).items():
            gr = g['rate_num'] / g['w_sum'] * 100.0 if g['w_sum'] > 0 else 0.0
            if best is None or gr > best['rate']:
                best = {'rate': gr, 'pp_sigs': pp_sigs, 'pps': g['pps']}

        result.append({
            'mask': m,
            'rate': dfs_rate,
            'best_rate': best['rate'] if best else dfs_rate,
            'best_pps': best['pps'] if best else None,
            'mask_w': mask_w[m],
        })
    result.sort(key=lambda x: x['mask'])
    return result