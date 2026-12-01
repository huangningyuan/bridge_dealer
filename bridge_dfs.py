from itertools import product
from functools import lru_cache


def _ensure_outcomes(pp):
    """Normalize a candidate dict into the canonical outcomes list form.

    Accepts either the old flat shape
        {'success_tricks', 'success_losers', 'fail_tricks', 'fail_losers', 'prob'}
    or the new general shape
        {'outcomes': [{'prob', 'tricks', 'losers'}, ...]}
    Returns the normalized outcomes list.
    """
    if 'outcomes' in pp:
        return pp['outcomes']
    sp = pp.get('prob', 1.0)
    sp = max(0.0, min(1.0, sp))
    fp = 1.0 - sp
    return [
        {'prob': sp, 'tricks': pp['success_tricks'], 'losers': pp['success_losers']},
        {'prob': fp, 'tricks': pp['fail_tricks'], 'losers': pp['fail_losers']},
    ]


def _precompute_remaining_frontiers(candidates_per_suit):
    n = len(candidates_per_suit)
    result = {}
    for done_mask in range(1 << n):
        remaining = []
        for s in range(n):
            if done_mask & (1 << s):
                continue
            pts = []
            for pp in candidates_per_suit[s]:
                outcomes = _ensure_outcomes(pp)
                for o in outcomes:
                    pts.append((o['tricks'], o['losers']))
            fr = _pareto_frontier(pts)
            if fr:
                remaining.append(fr)
        result[done_mask] = _minkowski_sum(remaining)
    return result


def _pareto_frontier(points):
    if not points:
        return []
    unique = list(set(points))
    frontier = []
    for p in unique:
        dominated = False
        for q in unique:
            if q == p:
                continue
            if q[0] >= p[0] and q[1] <= p[1] and (q[0] > p[0] or q[1] < p[1]):
                dominated = True
                break
        if not dominated:
            frontier.append(p)
    return sorted(frontier)


def _minkowski_sum(frontiers):
    if not frontiers:
        return [(0, 0)]
    result = frontiers[0]
    for fr in frontiers[1:]:
        new_pts = []
        for t1, l1 in result:
            for t2, l2 in fr:
                new_pts.append((t1 + t2, l1 + l2))
        result = _pareto_frontier(new_pts)
    return result


def build_optimal_decision_tree(candidates_per_suit, target_tricks, target_losers):
    """
    构建最优决策树结构，供 UI 展示。

    返回: dict — 根节点
        {
            'suit': int, 'cand_idx': int, 'pp': dict,
            'node_rate': float,       从这个节点开始的最优成功率
            'prob': float,            主 outcome 概率 (outcomes[0].prob 或 sum)
            'losers_left': int, 'tricks_left': int, 'done_mask': int,
            'children': [dict or None, ...],   泛化 outcome 分支列表
            'success_child': dict or None,      旧名兼容 (children[0])
            'fail_child': dict or None,         旧名兼容 (children[1] if len>=2 else None)
        }
        叶子节点: {'is_leaf': True, 'success': bool, 'node_rate': float,
                   'losers_left': int, 'tricks_left': int, 'done_mask': int}
    """
    n = len(candidates_per_suit)
    if n == 0:
        return None

    remaining_frontiers = _precompute_remaining_frontiers(candidates_per_suit)

    @lru_cache(maxsize=None)
    def dp(done_mask, losers_left, tricks_left):
        if losers_left < 0:
            return 0.0, None
        if done_mask == (1 << n) - 1:
            return (1.0 if tricks_left <= 0 else 0.0), None
        frontier = remaining_frontiers[done_mask]
        if frontier and not any(T >= tricks_left and L <= losers_left for (T, L) in frontier):
            return 0.0, None
        best = 0.0
        best_action = None
        for s in range(n):
            if done_mask & (1 << s):
                continue
            for ci, pp in enumerate(candidates_per_suit[s]):
                outcomes = _ensure_outcomes(pp)
                new_mask = done_mask | (1 << s)
                rate = 0.0
                for o in outcomes:
                    if o['prob'] <= 0:
                        continue
                    p_next, _ = dp(
                        new_mask,
                        losers_left - o['losers'],
                        tricks_left - o['tricks'],
                    )
                    rate += o['prob'] * p_next
                if rate > best:
                    best = rate
                    best_action = (s, ci)
        return best, best_action

    def build(done_mask, losers_left, tricks_left):
        if losers_left < 0:
            return {'is_leaf': True, 'success': False, 'node_rate': 0.0,
                    'losers_left': losers_left, 'tricks_left': tricks_left, 'done_mask': done_mask}
        if done_mask == (1 << n) - 1:
            ok = tricks_left <= 0
            return {'is_leaf': True, 'success': ok, 'node_rate': 1.0 if ok else 0.0,
                    'losers_left': losers_left, 'tricks_left': tricks_left, 'done_mask': done_mask}
        _, action = dp(done_mask, losers_left, tricks_left)
        if action is None:
            return {'is_leaf': True, 'success': False, 'node_rate': 0.0,
                    'losers_left': losers_left, 'tricks_left': tricks_left, 'done_mask': done_mask}
        s, ci = action
        pp = candidates_per_suit[s][ci]
        outcomes = _ensure_outcomes(pp)
        new_mask = done_mask | (1 << s)
        children = []
        main_prob = 0.0
        for o in outcomes:
            child = build(
                new_mask,
                losers_left - o['losers'],
                tricks_left - o['tricks'],
            )
            children.append(child)
            main_prob += o['prob']
        return {
            'suit': s, 'cand_idx': ci, 'pp': pp,
            'node_rate': dp(done_mask, losers_left, tricks_left)[0],
            'prob': main_prob,
            'losers_left': losers_left, 'tricks_left': tricks_left, 'done_mask': done_mask,
            'children': children,
            'success_child': children[0] if children else None,
            'fail_child': children[1] if len(children) >= 2 else None,
        }

    root = build(0, target_losers, target_tricks)
    return root


def dfs_success_probability(candidates_per_suit, target_tricks, target_losers):
    """
    用 DFS 构建打法决策树，返回最大成功率 + 最优策略。

    返回: (best_rate, strategy_path)
        strategy_path: List[dict] — 最优策略的每一步
    """
    n = len(candidates_per_suit)
    if n == 0:
        return 0.0, []

    remaining_frontiers = _precompute_remaining_frontiers(candidates_per_suit)

    root_frontier = remaining_frontiers[0]
    if not any(T >= target_tricks and L <= target_losers for (T, L) in root_frontier):
        return 0.0, []

    @lru_cache(maxsize=None)
    def dp(done_mask, losers_left, tricks_left):
        if losers_left < 0:
            return 0.0, None
        if done_mask == (1 << n) - 1:
            if tricks_left <= 0:
                return 1.0, None
            return 0.0, None

        frontier = remaining_frontiers[done_mask]
        if frontier and not any(T >= tricks_left and L <= losers_left for (T, L) in frontier):
            return 0.0, None

        best = 0.0
        best_action = None
        for s in range(n):
            if done_mask & (1 << s):
                continue
            for ci, pp in enumerate(candidates_per_suit[s]):
                outcomes = _ensure_outcomes(pp)
                new_mask = done_mask | (1 << s)
                rate = 0.0
                for o in outcomes:
                    if o['prob'] <= 0:
                        continue
                    p_next, _ = dp(
                        new_mask,
                        losers_left - o['losers'],
                        tricks_left - o['tricks'],
                    )
                    rate += o['prob'] * p_next
                if rate > best:
                    best = rate
                    best_action = (s, ci)

        return best, best_action

    best_rate, _ = dp(0, target_losers, target_tricks)

    path = []
    done_mask = 0
    losers_cur = target_losers
    tricks_cur = target_tricks
    while done_mask != (1 << n) - 1:
        _, action = dp(done_mask, losers_cur, tricks_cur)
        if action is None:
            break
        s, ci = action
        pp = candidates_per_suit[s][ci]
        outcomes = _ensure_outcomes(pp)
        main = outcomes[0] if outcomes else {'prob': 1.0, 'tricks': 0, 'losers': 0}
        tail = outcomes[1] if len(outcomes) >= 2 else main
        path.append({
            'suit': s,
            'cand_idx': ci,
            'pp': pp,
            'prob': main['prob'],
            'losers_before': losers_cur,
            'tricks_before': tricks_cur,
            'losers_after_succ': losers_cur - main['losers'],
            'losers_after_fail': losers_cur - tail['losers'],
            'tricks_after_succ': tricks_cur - main['tricks'],
            'tricks_after_fail': tricks_cur - tail['tricks'],
        })
        done_mask |= (1 << s)
        losers_cur -= main['losers']
        tricks_cur -= main['tricks']

    return best_rate, path


def enumerate_decision_tree(candidates_per_suit, target_tricks, target_losers):
    """
    枚举完整决策树，返回所有可能的打法顺序组合及其成功率。
    用于验证 DFS 结果是否正确。

    返回: List[tuple] — [(rate, order_tuple, choices_tuple), ...]
    """
    n = len(candidates_per_suit)
    results = []

    def recurse(done_mask, losers_left, tricks_left, current_rate, order_so_far, choices_so_far):
        if losers_left < 0:
            return
        if done_mask == (1 << n) - 1:
            if tricks_left <= 0 and current_rate > 0:
                results.append((current_rate, tuple(order_so_far), tuple(choices_so_far)))
            return

        for s in range(n):
            if done_mask & (1 << s):
                continue
            for ci, pp in enumerate(candidates_per_suit[s]):
                outcomes = _ensure_outcomes(pp)
                new_mask = done_mask | (1 << s)
                for o in outcomes:
                    if o['prob'] <= 0:
                        continue
                    recurse(
                        new_mask,
                        losers_left - o['losers'],
                        tricks_left - o['tricks'],
                        current_rate * o['prob'],
                        order_so_far + [s],
                        choices_so_far + [ci],
                    )

    recurse(0, target_losers, target_tricks, 1.0, [], [])
    return results


def expand_decision_tree(candidates_per_suit, target_tricks, target_losers):
    """
    展开决策树所有叶子节点（用于构造 Scenario 列表）。

    返回: List[dict] — 每个叶子一个:
        {
            'prob': float,                 该叶子的累计概率
            'total_tricks': int,          该叶子实际总赢墩
            'total_losers': int,          该叶子实际总输墩
            'success': bool,              是否成功
            'choices': dict[int, int],    每花色选的候选索引 {suit: cand_idx}
            'pps': tuple,                 每花色候选的 pp dict tuple (按花色排序)
            'outcome_indices': dict[int, int],  每花色走的是第几个 outcome
        }
    """
    n = len(candidates_per_suit)
    leaves = []

    def recurse(done_mask, losers_left, tricks_left, cur_prob,
                total_T, total_L, choices, outcome_indices):
        if cur_prob <= 0:
            return
        if done_mask == (1 << n) - 1:
            pp_by_suit = [None] * n
            for s, ci in choices.items():
                pp_by_suit[s] = candidates_per_suit[s][ci]['pp']
            leaves.append({
                'prob': cur_prob,
                'total_tricks': total_T,
                'total_losers': total_L,
                'success': (total_T >= target_tricks and total_L <= target_losers),
                'choices': dict(choices),
                'pps': tuple(pp_by_suit),
                'outcome_indices': dict(outcome_indices),
            })
            return

        for s in range(n):
            if done_mask & (1 << s):
                continue
            for ci, pp in enumerate(candidates_per_suit[s]):
                outcomes = _ensure_outcomes(pp)
                new_mask = done_mask | (1 << s)
                new_choices = dict(choices)
                new_choices[s] = ci
                for oi, o in enumerate(outcomes):
                    if o['prob'] <= 0:
                        continue
                    new_oi = dict(outcome_indices)
                    new_oi[s] = oi
                    recurse(
                        new_mask,
                        losers_left - o['losers'],
                        tricks_left - o['tricks'],
                        cur_prob * o['prob'],
                        total_T + o['tricks'],
                        total_L + o['losers'],
                        new_choices,
                        new_oi,
                    )

    recurse(0, target_losers, target_tricks, 1.0, 0, 0, {}, {})
    return leaves


def build_candidates_from_pps(hps, all_matched_pps_per_suit, default_pp_per_suit=None):
    """
    桥接函数: 从真实 PlayPattern + HonorPattern 构造 DFS candidates。

    hps: List[HonorPattern] — 四花色 HonorPattern
    all_matched_pps_per_suit: List[List[PlayPattern]] — 每花色所有匹配的 PlayPattern
    default_pp_per_suit: List[PlayPattern] — 匹配不到时的默认 (可选)

    返回: List[List[dict]] — 可直接传给 dfs_success_probability
        每个候选 dict 包含:
            'pp': PlayPattern 对象
            'outcomes': [{'prob': float, 'tricks': int, 'losers': int}, ...]
            以及向后兼容的 'success_tricks', 'success_losers', 'fail_tricks', 'fail_losers', 'prob'
    """
    candidates_per_suit = []
    for s in range(4):
        candidates = []
        matched = all_matched_pps_per_suit[s]
        if not matched and default_pp_per_suit and default_pp_per_suit[s] is not None:
            matched = [default_pp_per_suit[s]]

        for pp in matched:
            cond_w = pp.adjusted_weight_factor(hps[s], hps_all=hps)
            if cond_w < 0:
                cond_w = 0.0
            outcomes = pp._build_outcomes(cond_w)
            cand = {'pp': pp, 'outcomes': outcomes}
            if outcomes:
                cand['prob'] = outcomes[0]['prob']
                sorted_ot = sorted(outcomes, key=lambda o: (-o['tricks'], o['losers']))
                cand['success_tricks'] = sorted_ot[0]['tricks']
                cand['success_losers'] = sorted_ot[0]['losers']
                worst = sorted(outcomes, key=lambda o: (o['tricks'], o['losers']))
                cand['fail_tricks'] = worst[0]['tricks']
                cand['fail_losers'] = worst[0]['losers']
            else:
                cand['prob'] = 1.0
                cand['success_tricks'] = cand['fail_tricks'] = hps[s].suit_len_N
                cand['success_losers'] = cand['fail_losers'] = 0
            candidates.append(cand)

        if not candidates:
            outcomes = [
                {'prob': 1.0, 'tricks': hps[s].suit_len_N, 'losers': 0},
            ]
            candidates.append({
                'pp': None,
                'outcomes': outcomes,
                'prob': 1.0,
                'success_tricks': hps[s].suit_len_N,
                'success_losers': 0,
                'fail_tricks': hps[s].suit_len_N,
                'fail_losers': 0,
            })

        candidates_per_suit.append(candidates)

    return candidates_per_suit


def dfs_vs_old_rate(candidates_per_suit, target_tricks, target_losers):
    """
    对比 DFS 和旧 branch_mask 算法的结果。
    返回 (dfs_rate, old_rate)
    """
    from itertools import product

    n = len(candidates_per_suit)

    old_succ_w = 0.0
    old_tot_w = 0.0
    for combo in product(*[range(len(c)) for c in candidates_per_suit]):
        outcomes_per_suit = []
        for s in range(n):
            pp = candidates_per_suit[s][combo[s]]
            outcomes_per_suit.append(_ensure_outcomes(pp))

        ranges = [range(len(o)) for o in outcomes_per_suit]
        for mask_combo in product(*ranges):
            bw = 1.0; tt = 0; tl = 0
            for s in range(n):
                o = outcomes_per_suit[s][mask_combo[s]]
                bw *= o['prob']
                tt += o['tricks']
                tl += o['losers']
            if bw <= 0: continue
            old_tot_w += bw
            if tt >= target_tricks and tl <= target_losers:
                old_succ_w += bw

    old_rate = old_succ_w / old_tot_w if old_tot_w > 0 else 0.0

    dfs_rate, _ = dfs_success_probability(
        candidates_per_suit, target_tricks, target_losers
    )

    return dfs_rate, old_rate