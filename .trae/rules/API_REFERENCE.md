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