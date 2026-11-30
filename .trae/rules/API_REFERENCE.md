# Bridge Dealer API 速查

## bridge_cards.py

底层纯函数模块，只依赖 `math`。

### 编码互转

| 函数 | 作用 |
|---|---|
| `card_id(suit, rank)` | 花色 + rank → 整数编码，suit=0♠1♥2♦3♣，rank=0(A)~12(2) |
| `suit_of(cid)` / `rank_of(cid)` / `hcp_of(cid)` / `is_ace(cid)` / `is_ten(cid)` | 编码 → 属性 |
| `card_text(cid)` | 编码 → 显示字符（`'♠A'`, `'♥K'`...） |
| `card_from_text(txt)` | 显示字符 → 编码 |
| `format_suit_display(cards_fs, suit, total_in_suit, hit_union=frozenset())` | 生成花色内大牌高亮文本 |
| `card_label(cid)` | 大牌简称（`'A'`, `'K'`...） |

### 常量

| 常量 | 值 |
|---|---|
| `SUITS` | `['♠', '♥', '♦', '♣']` |
| `SUIT_COLORS` | 各花色 foreground color（红黑交替） |
| `HONOR_RANKS` | `[0,1,2,3,4]` — A K Q J T 的 rank |
| `TEN_RANK` | `4` — T 的 rank |

### SuitCandidate 类

枚举花色候选时的数据结构。

```python
SuitCandidate(
    honor_set,      # frozenset: 该花色包含的大牌 cid
    honor_hcp,      # int: 该花色 HCP
    ace_count,      # int: 0 或 1
    king_count,     # int: 0 或 1
    suit_len,       # int: 该花色总张数
    has_control,    # bool: 前两轮控制（A/K 或 单张/缺门 ≤1）
    fill_weight,    # int: C(available, needed) 组合权重
    cards           # frozenset: 该花色完整牌组
)
```

### 枚举函数

**`enumerate_suit_candidates(excluded_cards, suit, len_min, len_max)`**

生成指定花色、张数范围内的所有候选 SuitCandidate 列表。这是 DFS 枚举的叶子节点预计算。

**`enumerate_all(excluded_cards, shape_min, shape_max, hcp_min, hcp_max, ace_min, ace_max, keycard_min=0, keycard_max=4, trump_suit=-1, controls_required=(0,0,0,0))`**

枚举所有满足约束的 13 张手牌组合，返回 `[(cards_fs, weight), ...]`。

参数说明：

| 参数 | 类型 | 含义 |
|---|---|---|
| `excluded_cards` | `frozenset[int]` | 已知排除的牌（13 张） |
| `shape_min`, `shape_max` | `list[int]` | 4 花色张数范围，如 `[2,1,3,3]` ~ `[4,3,5,5]` |
| `hcp_min`, `hcp_max` | `int` | 总 HCP 范围 |
| `ace_min`, `ace_max` | `int` | A 的数量范围 |
| `keycard_min`, `keycard_max` | `int` | 关键张数量（4A + 将牌 K），默认 0~4 不限 |
| `trump_suit` | `int` | 将牌花色索引（0~3），-1 表示未指定 |
| `controls_required` | `tuple[int]` | 4 花色前两轮控制要求：`0=不限`, `1=必须有`, `-1=必须无` |

关键张剪枝逻辑：`关键张 = ace_count + (king_count if suit == trump_suit else 0)`。

前两轮控制定义：该花色有 A 或 K，或张数 ≤1（单张/缺门）。

**`enumerate_all_legacy(excluded_cards, shape, target_hcp, ace_min, ace_max)`**

旧版签名兼容层：把精确 shape 和 HCP 自动转成 min=max 的范围，调 `enumerate_all`。

### 概率计算

**`compute_masked_weights(results, groups)`**

对每组关心大牌组计算 mask 权重。

- `results` = `enumerate_all` 的返回值
- `groups` = `[{'must_have': frozenset, 'avoid': frozenset}, ...]`
- 返回 `(mask_w, total_B, mask_samples)`
  - `mask_w` = `{mask_int: total_weight}`
  - `total_B` = 所有权重之和
  - `mask_samples` = `{mask: [(cards_fs, weight), ...]}` 供样例弹窗使用

**`compute_atomic_table(mask_w, total_B, else_rate, n_groups)`**

归一化为原子事件概率表，返回 `[{'mask', 'weight', 'prob', 'hit'}, ...]`。
- `else_rate` = 未命中任何组时的成功率（%）
- `prob` = `weight / total_B`

---

## bridge_logic.py

**`LogicExprParser`** — 布尔表达式解析器

- 支持运算符：`||`（或）、`|`（或）、`&`（与）、`^`（异或）、`!`（非）、括号
- 变量名同时支持 `G1` 和纯数字 `1` 两种写法
- `parse(text)` → AST

**`eval_logic_expr(text, n_vars)`**

解析 + 对所有 2^n_vars 个 mask 求值，返回覆盖位掩码（Python `set` of int）。

**`simplify_masks_to_expr(mask_set, n_vars)`**

Quine-McCluskey 质蕴含化简 → **单个最简 SOP 表达式字符串**。

⚠️ **返回的是字符串，不是列表！** 直接用，不要 `'||'.join(simplify_masks_to_expr(...))`。

**`_adjust_ast_for_delete(ast, deleted_idx, new_n)`**

删除大牌组时调整 AST：被删组→`0`，`!被删组`→`1`，后续组编号前移 + 常量折叠。

**`_ast_to_expr(ast)`** — AST 序列化为可解析表达式字符串。

---

## bridge_dist.py

**`_OPP_SPLIT_TABLE`** — 硬编码双边合并分布表 `{s_out: {a: prob}}`

- `s_out` = 对手在外的张数
- `a` = 单边持有的张数（自动归一为 min(a, s_out-a)）
- 对称分布 a==b 不乘 2

**`exact_dist(s_out, a)`** — 对手在外 s_out 张恰好 a vs s_out-a 的双边合并概率

**`not_worse(s_out, a)`** — cum 概率：∑ exact_dist(s_out, a') 对 a' ≤ min(a, s_out-a)

**`_safe_eval_expr(expr, variables)`** — 受限 `__builtins__` 的安全公式求值

支持变量：`sqrt`, `log`, `comb`, `fact`, `abs`, `min`, `max`, `sum`, `pi`, `e`, `exact_dist`, `not_worse`。

**`_suit_counts(cards_fs)`** — 从手牌集合提取 4 个花色张数 `[♠,♥,♦,♣]`

### 经典值对照（用于验证）

| s_out | 分布 | 概率 |
|---|---|---|
| 6 | 3-3 | **35.53%** |
| 6 | 2-4 / 4-2 | **48.45%** |
| 7 | 3-4 / 4-3 | 62.17% |
| 5 | 2-3 / 3-2 | 67.83% |

---

## bridge_probability.py — BridgeApp

### UI 构建方法

| 方法 | 作用 |
|---|---|
| `_build_bridge_type` | Step 0：迷你桥牌 / 定约桥牌 单选 |
| `_build_excluded` | Step 1：13 张排除牌面板 |
| `_build_constraints` | Step 2：牌型范围 / HCP 范围 / A/关键张 / 前两轮控制 |
| `_build_groups` | Step 3：关心大牌组（多组 must/avoid + 各自 HCP 目标） |
| `_build_actions` | 保存输入 / 加载输入 / 清空 / 交叉分组 / 计算按钮 |
| `_build_step4_rate` | Step 4：左栏原子事件 + 右栏合并规则 |
| `_make_collapsible(parent, title, row)` | 统一折叠容器，返回内部 frame |

### 桥牌模式切换

| 方法 | 作用 |
|---|---|
| `_on_bridge_type_change` | 迷你↔定约：切换标签文字、分隔符显隐、控件 state、自动同步 min/max |
| `_on_ace_mode_change` | ace_mode 切换：控制 ace_entry / keycard_entry / trump_suit_combo 的 state |

### 数据采集 / 持久化

| 方法 | 作用 |
|---|---|
| `_controls_to_tuple` | `['不限'/'有'/'无']` → `(0/1/-1,)*4`，供 enumerate_all 调用 |
| `_collect_inputs` | 序列化全部状态 → JSON dict |
| `_restore_inputs(data)` | 反序列化，含旧版 JSON 兼容层 |
| `_collect_groups` | 收集 Step 3 所有关心大牌组 → `[{'must_have': frozenset, 'avoid': frozenset}, ...]` |
| `_collect_all_for_calc` | 采集完整计算参数 tuple（含 controls、else_rate、groups） |

### 计算管线

```
_validate_all → _collect_all_for_calc → _run_enumeration
                                            → enumerate_all
                                            → compute_masked_weights
                                            → compute_atomic_table
```

### Step 3 大牌组

| 属性 | 类型 | 说明 |
|---|---|---|
| `group_widgets[i]` | `dict` | 含 `frame`, `suit_vars[4][13]`, `avoid_vars[4][13]`, `hcp_var`, `hcp_lbl` |
| `_update_group_hcp_labels` | — | 根据 must_have 实际已选张数更新"已选HCP/可选HCP" |
| `_remove_group(idx)` | — | 删除组，自动调 `_adjust_merge_rules_for_group_delete` |

### Step 4 合并规则

| 属性 | 类型 | 说明 |
|---|---|---|
| `merge_rules` | `list[dict]` | `{expr_var: StringVar, rate_var: StringVar}` |
| `sample_rates` | `dict[int, dict[str, str]]` | 样例成功率持久化：`mask → {cards_key: rate_str}` |
| `mask_samples` | `dict[int, list[tuple[frozenset, int]]]` | 枚举结果缓存：`mask → [(cards_fs, weight)]` |
| `atoms` | `list[dict]` | 当前原子事件表 |

| 方法 | 作用 |
|---|---|
| `_render_step4` | 渲染 Step 4 左右栏 |
| `_step4_refresh` | 合并规则变化时刷新覆盖预览 |
| `_add_merge_rule_row` / `_delete_merge_rule` | 增删规则行 |
| `_step4_simplify_checked` | 左栏 mask 勾选后自动生成最简 SOP 表达式 |
| `_write_mask_rate_into_rule(mask, rate, n_vars)` | 样例弹窗写回：已覆盖→替换 rate，未覆盖→新建规则 |
| `_validate_merge_rules` | 校验规则 expr 能否被 LogicExprParser 解析 |

### 弹窗

| 方法 | 作用 |
|---|---|
| `_render_samples` | 样例弹窗通用渲染 |
| `_show_samples(mask)` | 单 mask 样例 |
| `_show_group_samples` | 单组样例（不含 mask 过滤） |
| `_show_samples_from_masks(masks, mask_for_step4=None, ...)` | 多 mask 联合样例 |
| `_show_opponent_splits` | 对手花色分布表（复用 `_OPP_SPLIT_TABLE`） |

### 自动保存

| 属性/方法 | 作用 |
|---|---|
| `_mark_dirty()` | 标记脏，重启 600ms 防抖定时器 |
| `_auto_save()` | 写 `hands/default.json`，清脏 |
| `_bind_auto_save()` | 在 `__init__` 里绑定 `<Configure>` 等事件 |

### _restore_inputs 旧版 JSON 兼容映射

| 旧字段 | 新字段 | 转换 |
|---|---|---|
| `bridge_type` 缺失 | 默认 `'mini'` | — |
| `shape: [3,2,4,4]` | `shape_min` + `shape_max` | 自动拆 min=max |
| `hcp: 15` | `hcp_min` + `hcp_max` | 自动拆 min=max |
| `ace_unlimited: bool` + `ace: str` | `ace_mode: 'unlimited'/'aces'` | 判断转换 |
| `controls: [true/false,...]` | `['不限'/'有'/'无']` | true→'有', false→'不限' |
| `controls: [1/-1/0,...]` | `['有'/'无'/'不限']` | 直接映射 |
| `controls: 缺失` | 全 `'不限'` | — |

---

## bridge_auto.py（自动分析，今天新增）

### 合约解析与概率计算

| 函数 | 作用 |
|---|---|
| `parse_contract(name)` | `"4♥"` → `(4, 1, True)` 返回 (level, suit_idx, is_major) |
| `compute_lead_in_probability(excluded_S, suit, suit_len_N)` | 飞牌成功概率（北家引，西家缺门） |
| `compute_outside_hcp(excluded_S)` | 剩余未排除牌的总 HCP |
| `card_in_west_prob(cid, west_hcp, outside_hcp)` | 指定牌在 West 的条件概率（west_hcp=None 时返回 0.5，公式 `(W - h/2) / (O - h)`，`W < h` 返回 0） |
| `joint_hcp_probability(must_west, must_east, free_cards, west_hcp, east_hcp, outside_hcp)` | **联合概率估计核心函数**（见下） |

### joint_hcp_probability — 联合概率估计

完整建模 West/East 两边的 HCP 预算约束，而非独立概率乘积。

**分解公式**：
```
P(总) = P(must_west 全在 W) × P(must_east 全在 E)
      × P(自由大牌分配满足 HCP 约束 | must 条件已满足)
```

| 部分 | 计算方式 |
|---|---|
| `p_must_w` | 对 must_west 每张算 `card_in_west_prob(c, W, O)` 连乘（W=None 时 0.5） |
| `p_must_e` | 对 must_east 每张算 `1 - card_in_west_prob(c, W, O)` 连乘 |
| `free_total` | 枚举自由大牌所有 2^F 种 West/East 分配，对每种算概率乘积，**仅计入**同时满足 `must_w_hcp + free_W_hcp ≤ W` 和 `must_e_hcp + free_E_hcp ≤ E` 的可行分配 |

**硬保底**（直接返回 0）：
- `must_w_hcp > W` → West 装不下必须持有的大牌
- `must_e_hcp > E` → East 装不下必须持有的大牌

**退避策略**：F > 12 时直接返回 `p_must_w × p_must_e`（自由牌太多，跳过枚举）。

**在 weight_factor 中的调用**：
```python
must_west = {cid for cid in cond_group.must_have if hp.is_in_west_pool(cid)}
must_east = {cid for cid in cond_group.avoid if hp.is_in_west_pool(cid)}

# 全局 west_pool 大牌 = 所有大牌 - excluded_S - 北家四花色已持有的大牌
all_pool_honors = {全部大牌 cid | cid ∉ excluded_S 且 cid ∉ north_held}
free_cards = all_pool_honors - must_west - must_east

joint_p = joint_hcp_probability(must_west, must_east, free_cards,
                                west_hcp, outside_hcp - west_hcp, outside_hcp)
```

### 三组 must_have/avoid 语义对比（极其重要！）

代码里存在三套 `must_have` / `avoid`，分别约束不同对象，绝不能混淆：

| 组 | 约束对象 | 代码位置 | 语义 | 作用 |
|---|---|---|---|---|
| **① Step3 groups** | **北家（明手）** 必须持有 | `step3_groups[i]['must_have']` / `['avoid']` | 北家枚举 all_results 时做 mask 条件：`mh.issubset(cards_fs)` 且 `av.isdisjoint(cards_fs)` | 决定哪些北家持牌组合被纳入自动分析范围，也决定 `suit_focus_honors` 提取哪些大牌作为 honor_set 的候选 |
| **② CondGroup.must_have/avoid** | **西家**（West pool 条件概率） | `pp.cond_groups[i].must_have` / `avoid` | `weight_factor` 里查 `hp.is_in_west_pool(cid)`：这些大牌如果在 West，飞牌成功；avoid 则在 West 时失败 | 计算打法成功概率权重。**不检查北家！**北家是否有这些大牌由 `_hp_key` 精确匹配负责 |
| **③ CondGroup.cross_honor_conds** | **北家**（跨花色 honor_set） | `pp.cond_groups[i].cross_honor_conds` | `cross_check` 里 `mh.issubset(hps_all[s].honor_set)` — 检查北家在**其他花色**是否必须有某大牌 | 跨花色条件（如"打 ♠ 的打法要求北家 ♥ 不能有 Q"） |

**`_hp_key`**（PlayPattern 主键） = 北家某花色 honor_set 的精确 tuple，用于匹配用户配置的打法到对应的北家持牌场景。匹配不到则 fallback `_make_default_play_pattern(hp)`。

### CondGroup 类

打法条件组——描述某花色打法的概率权重条件。

```python
CondGroup(
    suit_len_min,              # int 西家该花色最少张数（默认 0）
    suit_len_max,              # Optional[int] 西家该花色最多张数（None=任意）
    must_have=frozenset(),     # frozenset[int] 西家 pool 中必须有的大牌（用于飞牌目标等）
    avoid=frozenset(),         # frozenset[int] 西家 pool 中避免有的大牌
    alt_suit_conds=[],         # [(suit_idx, lmin, lmax), ...] 其他花色西家张数条件
    cross_honor_conds=[],      # [(suit_idx, must, avoid), ...] 其他花色北家 honor_set 条件
)
```

| 方法 | 作用 |
|---|---|
| `matches_self(hp)` | 只检查 **北家 honor_set 不包含 `avoid`**。**不再检查 `must_have`！**（must_have 由 weight_factor 处理 West pool） |
| `cross_check(hps_all)` | 检查 `cross_honor_conds` 指定的跨花色北家 honor_set 条件 |
| `_west_len_weight(suit_out)` | 根据 suit_len_min/max 计算西家长度匹配的概率权重（用 `exact_dist` 加总） |
| `cross_alt_weight(hps_all)` | `alt_suit_conds` 指定的跨花色西家长度概率权重 |
| `weight_factor(hp, hps_all)` | **核心概率计算**：先 `_west_len_weight`，再**保底检查**（见下），然后对每个 `must_have` 查 `hp.is_in_west_pool(cid)` 乘以 `card_in_west_prob(cid, west_hcp, outside_hcp)`（或默认 0.5），对 `avoid` 则乘以 `(1 - card_in_west_prob)`，最后乘 `cross_alt_weight` |

**HCP 保底检查**（`w_hcp` 不为 None 时）：
1. `must_hs > w_hcp` → 0（West 必须持有的大牌 HCP 总和超 West 上限）
2. `avoid_hs > o_hcp - w_hcp` → 0（East 必须持有的大牌 HCP 总和超 East 隐含上限）
   - `must_hs` = 所有在 `west_pool` 中的 `must_have` 大牌 HCP 之和（排除南家已拿的、北家已拿的），West 必须持有 → 加进 West HCP
   - `avoid_hs` = 所有在 `west_pool` 中的 `avoid` 大牌 HCP 之和，**必须在 East** → 加进 East HCP
   - `o_hcp - w_hcp` = East 隐含 HCP 上限（在外大牌总 HCP - West 上限）

### PlayPattern 类

完整的打法模式。

```python
PlayPattern(
    pattern_id,          # str 唯一标识（合并时不使用，用 signature 替代）
    play_type,           # str 打法名，如 "大牌顶张", "飞牌", "安全打法"
    lead_source,         # str 首攻条件："不限" / "被首攻" / "不被首攻"
    cond_groups,         # List[CondGroup] 概率条件组（必须至少一个）
    success_tricks,      # int 成功时赢墩数
    success_losers,      # int 成功时输墩数
    fail_tricks,         # int 失败时赢墩数
    fail_losers,         # int 失败时输墩数
    _hp_key,             # Optional[tuple[int]] 北家 honor_set 精确键，None 表示匹配所有 honor_set
)
```

| 方法 | 作用 |
|---|---|
| `matches(hp)` | 若有 `group_expr`（布尔表达式），则用 `eval_logic_expr` 判断；否则检查任意 cond_group 的 `matches_self` |
| `cross_check(hps_all)` | 检查任意 cond_group 的 `cross_check` |
| `adjusted_weight_factor(hp, hps_all)` | **总成功率计算入口**：先应用 `lead_source` 系数（被首攻 × `hp.lead_in_p`），再累加所有通过 `matches_self` + `cross_check` 过滤的 cond_group 的 `weight_factor` |

### HonorPattern 类

北家某花色大牌组合的运行时表示（由 `_cross_combine_direct` 构造）。

```python
HonorPattern(
    suit,                # int 花色 0~3
    honor_set,           # frozenset[int] 北家持有的该花色**全部大牌**（含聚焦大牌 + 非聚焦大牌）
    honor_hcp,           # int honor_set 的 HCP 合计
    suit_len_N,          # int 北家该花色总张数
    suit_out,            # int 东西两家合计持有的该花色张数 = 13 - excluded_S - suit_len_N
    lead_in_p,           # float 北家被首攻的概率
    fill_weight,         # float 填充权重（组合数 C）
    excluded_S,          # frozenset[int] 南家已排除的牌
    hit_mask,            # int Step3 mask
    mask_set,            # frozenset[int] 单元素 mask 集合
    west_hcp_target,     # Optional[int] 西家 HCP 上限（用于条件概率）
    outside_hcp,         # int 剩余未排除牌的总 HCP
)
```

| 方法/属性 | 作用 |
|---|---|
| `is_in_west_pool(cid)` | **关键！** 判断某大牌是否可能在 West：`cid not in excluded_S and cid not in honor_set` |
| `is_in_east_pool(cid)` | 同理，且 `not is_in_west_pool(cid)` 等价 |

### 核心管线函数

| 函数 | 作用 |
|---|---|
| `_cross_combine_direct(all_results, play_patterns_by_suit, target_tricks, target_losers, step3_groups, excluded_S, west_hcp_target)` | 把 enumerate_all 结果直接按 `step3_groups` 归并 honor_set → 构造四花色 hps → 匹配 pps → 选最佳打法组合 → 对所有 16 种成功/失败分支算加权成功率 |
| `_make_default_play_pattern(hp)` | 匹配不到任何用户配置 pp 时的 fallback：根据北家持有的顶大牌数算默认 tricks，success_losers=0, fail_losers=0 |
| `cross_combine(...)` | 旧版入口（无 all_results 时走枚举器路线） |
| `compute_total_success_probability(scenarios)` | 加权总成功率 |
| `aggregate_scenarios_by_mask(scenarios)` | 用 `_pp_signature(pp)` 作分组 key，相同打法不同大牌分布自动归并 |
| `_pp_signature(pp)` | 生成打法唯一签名：`(play_type, success_tricks, success_losers, fail_tricks, fail_losers, cond_groups元组)` |
| `scenarios_to_step4_groups(scenarios, target_tricks, target_losers)` | 把自动分析结果转成 Step4 可识别的合并规则数据 |

### 2024-11-30 修复的关键 Bug

| Bug | 修复 |
|---|---|
| `CondGroup.matches_self` 检查 `must_have ⊆ honor_set` — 但 must_have 语义是西家条件！北家没这些牌时 pp 被错误跳过 | 移除 must_have 检查，matches_self 只检查北家 avoid。must_have 交给 `weight_factor` 里的 `is_in_west_pool` 逻辑 |
| `_hp_key` 包含冗余 mask 字段导致跨 mask 打法匹配失败 | `_hp_key` 简化为仅 honor_set tuple，旧 JSON 自动兼容 |
| 空 honor_set（如北家没聚焦大牌场景）`if pp._hp_key` 误判为 False | 全链路改用 `pp._hp_key is not None` 判断 |
| 点 "+" 新加的打法行没绑 trace → 改值不触发 is_default=False → 保存时被跳过 | trace 绑定收进 `_add_pp_row` 内部，所有创建方式统一处理 |
| `card_in_west_prob(cid, W, O)` 公式 `(W-h)/(O-h)` 在 `W==h` 时返回 0 — West HCP 上限刚好卡着某大牌 HCP 时，该大牌在 West 的概率被错误算成 0 | 改为 `(W-h/2)/(O-h)`，给 cid 留"半档 HCP 缓冲"，保证 `W>=h` 时有正概率。加边界 `if W<h: return 0`（West 上限比牌还低不可能持有） |
| `_cross_combine_direct` 归并 key 只用 Step3 聚焦大牌 → 北家持有非聚焦大牌（如 ♥Q、♠J、♦T）被错误合并到同一 HonorPattern → `honor_set` 遗漏这些牌 → `is_in_west_pool` 误判它们可能在 West → `joint_hcp_probability` 的 free_cards 多算 → 概率被严重压低（overall_rate 从正确的 ~0.65 降到 0.077） | 归并 key 改为 `(mask, 全部四花色 honor_set tuple, suit_lens tuple)`；打法匹配时用 `honor_set & suit_focus_honors` 取聚焦子集对比 `_hp_key` |

---

## bridge_ui_config.py（UI 共享常量，今天新增）

| 导出 | 作用 |
|---|---|
| `HANDS_DIR` | `Path('hands')` JSON 保存目录 |
| `DEFAULT_SAVE` | `HANDS_DIR / 'default.json'` |
| `CONTRACT_NAMES` | `['1♠', '1♥', '1♦', '1♣', '2♠', ..., '7♣']` 全部定约名列表 |
| `_DEFAULT_PLAY_TYPES` | `[('top', '顶张', ...), ('finesse', '飞牌', ...), ('ruff', '将吃', ...), ...]` 默认打法配置 |
| `_load_play_types()` | 从 `HANDS_DIR / 'play_types.json'` 加载用户自定义打法类型 |
| `_save_play_types(data)` | 保存到 `play_types.json` |
| `exact_k(m, k, probs)` | m 个独立事件恰好 k 个发生的概率 |
| `cum_k(m, k, probs)` | m 个独立事件至少 k 个发生的概率 |

---

## BridgeApp Mixin 归属

原来的单一 BridgeApp 已拆分为三个 mixin + 一个薄壳。所有方法分散在：

| Mixin 文件 | 方法数 | 职责 |
|---|---|---|
| `bridge_ui_core.py` → `BridgeAppCore` | ~51 | Step0-3 构建、持久化 `_collect_inputs/_restore_inputs`、计算管线 `_do_calc/_validate_all/_run_enumeration` |
| `bridge_ui_step4.py` → `BridgeAppStep4` | ~21 | Step4 合并规则构建 `_render_step4`、半自动分析入口 `_open_auto_calc_dialog/_run_auto_combination`、花色/打法配置 |
| `bridge_ui_dialogs.py` → `BridgeAppDialogs` | ~11 | 所有弹窗：`_render_samples/_show_samples/_show_opponent_splits` + 计算器弹窗 |
| `bridge_probability.py` | 薄壳 | `class BridgeApp(Core, Step4, Dialogs): pass` + re-export 底层模块 |

**IDE 跨 mixin 调用提示**：如果某个方法（如 `_do_calc`）在 core 里，但 step4 里的代码写了 `self._do_calc()`，IDE 静态分析会报"未解析引用"。这是正常的——Python 运行时 MRO 会正确合并三个 mixin 的方法表。