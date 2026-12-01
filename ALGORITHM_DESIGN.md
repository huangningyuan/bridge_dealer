# 成功率计算算法 — 重新设计

## 1. 问题诊断

现有算法（`bridge_auto.py:693-708`）的 branch_mask 枚举把四个花色的成功/失败当成**同时独立事件**，输墩直接加总。但输墩是**全局预算**——飞 A 失败消耗预算后，飞 B 就没机会了。

用户的例子：目标输墩 1，A 和 B 各自只有飞牌候选（成功输1，失败输2），C、D 输墩 0。现有算法枚举 2^4=16 种组合，所有组合的输墩都超 1 → 算出 0% 成功率。但正确做法是 A 和 B 只能飞一个，另一个放弃。

根因：

| 现有假设 | 实际情况 |
|---|---|
| 输墩独立加总 | 输墩是全局预算，消耗了就没了 |
| 所有花色同时执行 | A 失败后 B 能不能飞取决于剩余预算 |
| 每花色一个固定打法 | 每花色多个候选，选择依赖剩余预算 |

---

## 2. 新模型：DFS 构建最优决策树

### 2.1 基本概念

每个花色有一个**候选打法列表**，来自用户配置的所有匹配该 honor_set 的 pp。

每个 PlayPattern 是一个概率事件：

```
PlayPattern(
    success_tricks,    # 成功时拿多少墩
    success_losers,    # 成功时消耗多少输墩预算
    fail_tricks,       # 失败时拿多少墩
    fail_losers,       # 失败时消耗多少输墩预算
    sp,                # 成功概率 = adjusted_weight_factor(hp)
)
```

**不预设任何"安全打法"**——候选列表里有什么就从里面选什么。`success_losers` 和 `fail_losers` 可以相等（表示该打法输墩固定），`success_tricks` 和 `fail_tricks` 也可以相等。

### 2.2 权重的位置

**权重（fill_weight / honor_weight）只在最终加权总体成功率时用**。构建决策树、算单个场景的最优成功率时，权重不参与——它在 honor_set 归并那一层已经融入了 `honor_weight`。所以 DFS 里完全不需要考虑权重。

### 2.3 DFS 状态

每个 DFS 节点代表"还有这些花色没处理、还剩这么多预算"的局面：

```python
state = (done_mask, losers_left, tricks_left)
# done_mask: 4 bit, 哪些花色已处理
# losers_left: 剩余输墩预算（初始 = target_losers）
# tricks_left: 还需要拿多少墩（初始 = target_tricks）
```

### 2.4 剪枝：联合 (tricks, losers) Pareto frontier

**核心错误**：之前用独立的 `max_tricks[s]` 和 `min_losers[s]` 做边界，但没有任何打法能同时达到这两个独立极值。必须联合考虑——每个打法的成功分支给出一个 (tricks, losers) 点，剪枝时看剩余花色的 (tricks, losers) 可行区域能否覆盖当前需求。

#### 2.4.1 预计算

对每个花色 s，收集所有候选打法的**成功分支** (success_tricks, success_losers) 作为候选点：

```python
# 每个花色的可行点集合（最乐观估计 = 假设打法成功）
feasible_points[s] = [
    (pp.success_tricks, pp.success_losers)
    for pp in candidates[s]
]
```

这是剪枝的基础——失败分支比成功分支更差（输墩更多、赢墩更少或相等），所以用成功分支做最乐观估计不会误剪。

#### 2.4.2 Pareto frontier

从 `feasible_points[s]` 里保留 Pareto frontier：一个点 (t1, l1) 被 (t2, l2) 支配意味着 t2 >= t1 且 l2 <= l1（同时赢墩更多、输墩更少或相等），支配点可以删掉。

```python
def pareto_frontier(points):
    pts = sorted(points, key=lambda p: (-p[0], p[1]))  # tricks 降序
    frontier = []
    best_losers = float('inf')
    for t, l in pts:
        if l < best_losers:  # 输墩更少才保留
            frontier.append((t, l))
            best_losers = l
    return frontier
```

Pareto frontier 通常比原始点集合小很多——比如 5 个候选打法可能收敛成 2~3 个 frontier 点。

#### 2.4.3 剩余花色的可行空间

DFS 某个状态下剩余花色是 `remaining = [s1, s2, ...]`，它们的 Pareto frontier 需要做 **Minkowski sum**：每个剩余花色选一个 frontier 点，加在一起。

但我们只需要知道：Minkowski sum 里**有没有**一个点 (T, L) 满足 T >= tricks_left **且** L <= losers_left。

更精确地说，我们需要剩余花色 Minkowski sum 的 Pareto frontier。这可以用 DP 算：

```python
def minkowski_frontier(frontiers):
    # frontiers = [f_s1, f_s2, ...]，每个是 [(t, l), ...] Pareto frontier
    result = [(0, 0)]
    for f in frontiers:
        new_result = []
        for (t1, l1) in result:
            for (t2, l2) in f:
                new_result.append((t1 + t2, l1 + l2))
        result = pareto_frontier(new_result)  # 每步收缩
    return result
```

#### 2.4.4 剪枝判定

得到剩余花色 Minkowski sum 的 Pareto frontier 后：

```python
remaining_frontier = minkowski_frontier([frontiers[s] for s in remaining])
# remaining_frontier 里的每个 (T, L) 代表"剩余花色最乐观能实现 (T, L)"

# 剪枝条件：所有点都不满足 T >= tricks_left 且 L <= losers_left
# 换句话说：没有一个点同时赢墩够 + 输墩不超
can_succeed = any(T >= tricks_left and L <= losers_left
                  for (T, L) in remaining_frontier)

if not can_succeed:
    return 0.0  # 怎么都没救了
```

#### 2.4.5 性能考虑

剩余花色最多 4 个，每个 Pareto frontier 通常 ≤ 4 个点。Minkowski sum 规模：
- 2 花色：4 × 4 = 16，pareto 收缩后 ≤ 4
- 3 花色：4 × 4 × 4 = 64，pareto 收缩后 ≤ 6
- 4 花色：更大，但根节点难被剪枝

这个计算量很小。而且**不需要在每个 DFS 节点重算**——可以对所有 done_mask 预计算：

```python
# done_mask -> Minkowski sum Pareto frontier
remaining_frontiers = {}
for mask in range(16):
    remaining = [s for s in range(4) if not (mask & (1 << s))]
    remaining_frontiers[mask] = minkowski_frontier(
        [pareto_frontier(feasible_points[s]) for s in remaining])
```

这样 DFS 里查字典就行。

### 2.5 DFS 核心逻辑

```python
# === 预计算（每个 honor_set 场景一次）===

# 每个花色的所有候选打法的成功分支 (tricks, losers)
feasible_points = []
for s in range(4):
    feasible_points.append([
        (pp.success_tricks, pp.success_losers)
        for pp in candidates[s]
    ])

# 每个花色的 Pareto frontier
per_suit_frontier = [pareto_frontier(feasible_points[s]) for s in range(4)]

# 所有 done_mask 的剩余花色 Minkowski sum frontier
remaining_frontiers = {}
for mask in range(16):
    rem = [s for s in range(4) if not (mask & (1 << s))]
    remaining_frontiers[mask] = minkowski_frontier(
        [per_suit_frontier[s] for s in rem])

# sp 缓存
sp_cache = {}
for s in range(4):
    for pp in candidates[s]:
        sp_cache[(s, pp.pattern_id)] = pp.adjusted_weight_factor(
            honor_patterns[s], hps_all=honor_patterns)

# === DFS ===

def dfs(done_mask, losers_left, tricks_left):
    if losers_left < 0:
        return 0.0
    if done_mask == 0b1111:
        return 1.0 if tricks_left <= 0 else 0.0
    
    # 剪枝：剩余花色最乐观也达不到
    frontier = remaining_frontiers[done_mask]
    if not any(T >= tricks_left and L <= losers_left
               for (T, L) in frontier):
        return 0.0
    
    best = 0.0
    for s in range(4):
        if done_mask & (1 << s):
            continue
        for pp in candidates[s]:
            sp = sp_cache[(s, pp.pattern_id)]
            p_s = dfs(done_mask | (1 << s),
                      losers_left - pp.success_losers,
                      tricks_left - pp.success_tricks)
            p_f = dfs(done_mask | (1 << s),
                      losers_left - pp.fail_losers,
                      tricks_left - pp.fail_tricks)
            best = max(best, sp * p_s + (1 - sp) * p_f)
    
    return best

rate = dfs(0b0000, target_losers, target_tricks)
```

### 2.6 为什么只考虑成功分支

剪枝是**最乐观估计**——假设每个被选中的打法都成功，还能不能满足约束？如果最乐观都不行，那肯定不行。所以只需要看 `success_tricks` + `success_losers` 这两个值。

失败分支的 (tricks, losers) 永远比成功分支差：`fail_tricks <= success_tricks` 且 `fail_losers >= success_losers`（如果某个打法出现 `fail_tricks > success_tricks` 或 `fail_losers < success_losers`，这是个"失败了反而更好"的异常打法，按 DP/DFS 最优选择会自然避免）。

### 2.7 根节点 vs 深层节点的剪枝效果

- **根节点（done_mask=0）**：**直接不剪**。如果根节点都不满足，说明这个场景从任何组合角度都不可能打成——概率极低，而且 4 花色的 Minkowski sum 本身覆盖面很广（输墩多的花色可以被输墩少的弥补），几乎不会触发剪枝。根节点剪枝的收益远不如深层，而且存在边界 bug 风险。
- **深层节点**（done_mask 有 2~3 个花色）：只剩 1~2 个花色可分配，约束紧了很多。比如只剩花色 A，它的 Pareto frontier 里没有任何点同时 T >= 3 且 L <= 1 → 直接剪枝。这才是剪枝真正起作用的地方。

所以 DFS 里在根节点可以**跳过剪枝判定**，直接进入递归。Minkowski sum 和 Pareto frontier 预计算只用于 `done_mask != 0` 的情况（或者也可以全算，根节点查了就不调用）。

### 2.8 枚举空间分析

每一层选"哪个花色 × 哪个打法"，总共：
- 花色选择：4! 种顺序（实际 DFS 会遍历所有排列）
- 打法选择：每花色 K 个候选，K^4 种组合
- 总节点数 ≤ 4! × K^4 × 2（成功/失败分支）

K=2 时：24 × 16 × 2 = 768 节点
K=3 时：24 × 81 × 2 = 3888 节点
K=5 时：24 × 625 × 2 = 30000 节点

加上深层剪枝，实际更少。性能完全够用。

### 2.9 memoization（DP 优化）

DFS 状态 `(done_mask, losers_left, tricks_left)` 理论上会被不同路径重复访问。losers_left 范围 0~12，tricks_left 范围 0~13，done_mask 16 值——总共 16 × 13 × 14 = 2912 个可能状态。

但你说得对：losers_left 和 tricks_left 随路径变化快，实际不同路径落到同一三元组的概率不高。先写纯 DFS，实测看缓存命中率。如果命中率高再加 `@lru_cache`。

---

## 3. 与现有代码的集成

### 3.1 改动位置

| 位置 | 现有 | 改为 |
|---|---|---|
| `_cross_combine_direct` 里的 `filtered_pps`（656-664） | 匹配的 pp 列表（已经是列表，候选列表就是它） | 保持不变，直接作为 candidates |
| branch_mask 枚举（693-722） | 枚举 2^4 组合，独立乘概率 | **整段删除**，换成 DFS |
| best_branches 筛选 | 选 rate 最大的 branch_mask 组合 | DFS 已经返回最优 |
| `Scenario` 构造 | 每个 branch_mask 一条 Scenario | DFS 不需要 Scenario，直接返回 rate |

### 3.2 候选列表来源

现有代码里 `matched` 已经是候选列表：

```python
matched = [pp for pp in play_patterns_by_suit[s]
           if pp._hp_key is not None and pp._hp_key == hs_tuple]
if not matched:
    matched = [_make_default_play_pattern(hps[s])]
```

**不需要改**——所有匹配的 pp 都保留在这个列表里。

### 3.3 结果输出

DFS 返回一个最优成功率。外层循环（遍历 `honor_weight` 字典的每个 key）不变——DFS 是**每个 honor_set 场景内部**的最优解法，外层还是按 `honor_weight[key]` 加权平均。

最终输出：
```
overall_rate = sum(dfs(honor_set_i) * honor_weight_i) / sum(honor_weight_i)
```

---

## 4. 完整伪代码

```python
def _cross_combine_direct(all_results, play_patterns_by_suit,
                          target_tricks, target_losers,
                          step3_groups, excluded_S, west_hcp_target):
    
    # ... honor_weight 归并（不变）...
    
    def pareto_frontier(points):
        pts = sorted(points, key=lambda p: (-p[0], p[1]))
        frontier = []
        best_l = float('inf')
        for t, l in pts:
            if l < best_l:
                frontier.append((t, l))
                best_l = l
        return frontier
    
    def minkowski_frontier(frontiers):
        result = [(0, 0)]
        for f in frontiers:
            new_result = []
            for (t1, l1) in result:
                for (t2, l2) in f:
                    new_result.append((t1 + t2, l1 + l2))
            result = pareto_frontier(new_result)
        return result
    
    overall_success = 0.0
    overall_weight = 0.0
    
    for (mask, hs_tuple, sl_tuple), tot_w in honor_weight.items():
        # ... 构造 honor_patterns[4] ...
        
        # 从 play_patterns_by_suit 匹配候选列表
        candidates = []
        for s in range(4):
            fh = suit_focus_honors[s]
            focus_hs = hps[s].honor_set & fh if fh else frozenset()
            hs_key = tuple(sorted(focus_hs))
            matched = [pp for pp in play_patterns_by_suit[s]
                       if pp._hp_key is not None and pp._hp_key == hs_key]
            if not matched:
                matched = [_make_default_play_pattern(hps[s])]
            candidates.append(matched)
        
        honor_patterns = hps
        
        # === 预计算 ===
        
        # sp 缓存
        sp_cache = {}
        for s in range(4):
            for pp in candidates[s]:
                sp_cache[(s, pp.pattern_id)] = pp.adjusted_weight_factor(
                    honor_patterns[s], hps_all=honor_patterns)
        
        # 每花色 (tricks, losers) 可行点（成功分支）
        feasible_points = []
        for s in range(4):
            feasible_points.append([
                (pp.success_tricks, pp.success_losers)
                for pp in candidates[s]
            ])
        
        # 每花色 Pareto frontier
        per_suit_frontier = [pareto_frontier(fp) for fp in feasible_points]
        
        # 所有 done_mask 的剩余花色 Minkowski sum
        remaining_frontiers = {}
        for m in range(16):
            rem = [s for s in range(4) if not (m & (1 << s))]
            remaining_frontiers[m] = minkowski_frontier(
                [per_suit_frontier[s] for s in rem])
        
        # === DFS ===
        
        def dfs(done_mask, losers_left, tricks_left):
            if losers_left < 0:
                return 0.0
            if done_mask == 0b1111:
                return 1.0 if tricks_left <= 0 else 0.0
            
            # 剪枝（根节点跳过）
            if done_mask != 0:
                frontier = remaining_frontiers[done_mask]
                if not any(T >= tricks_left and L <= losers_left
                           for (T, L) in frontier):
                    return 0.0
            
            best = 0.0
            for s in range(4):
                if done_mask & (1 << s):
                    continue
                for pp in candidates[s]:
                    sp = sp_cache[(s, pp.pattern_id)]
                    p_s = dfs(done_mask | (1 << s),
                              losers_left - pp.success_losers,
                              tricks_left - pp.success_tricks)
                    p_f = dfs(done_mask | (1 << s),
                              losers_left - pp.fail_losers,
                              tricks_left - pp.fail_tricks)
                    best = max(best, sp * p_s + (1 - sp) * p_f)
            
            return best
        
        rate = dfs(0b0000, target_losers, target_tricks)
        
        overall_success += rate * tot_w
        overall_weight += tot_w
    
    return overall_success / overall_weight if overall_weight > 0 else 0.0
```

---

## 5. 总结

| 维度 | 现有 branch_mask | 新 DFS |
|---|---|---|
| 输墩建模 | 独立加总 | 预算消耗链 |
| 打法选择 | 每花色预选一个，枚举成功/失败 | 候选列表动态选，条件依赖 |
| 条件顺序 | 无（2^4 同时枚举） | 天然支持（done_mask 状态） |
| 赢墩约束 | 独立加总后检查 | 进入状态 |
| 剪枝 | 无 | Pareto frontier + Minkowski sum（成功分支最乐观估计） |
| 正确性 | 预算紧张时完全错误 | 最优解 |
| 计算量 | 16 分支 × 组合数 | ≤ 4000 节点，深层剪枝后更少 |
| memoization | — | 先不加，实测再决定 |