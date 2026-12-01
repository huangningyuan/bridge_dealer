# Bridge Dealer 维护规则

## 1. 项目结构

```
bridge_cards.py      ← 底层：牌张编码、HCP、花色文本、枚举、原子事件计算
bridge_logic.py      ← 逻辑：LogicExprParser + Quine-McCluskey 质蕴含化简
bridge_dist.py       ← 概率：双边花色分布硬编码表 + 安全公式求值器
bridge_dfs.py        ← 算法：DFS 决策树构建 + 剪枝 + 最优决策树回溯
bridge_auto.py       ← 自动分析：打法匹配、候选构造、cross_combine 入口
bridge_ui_config.py  ← UI 共享常量：HANDS_DIR, CONTRACT_NAMES, 默认打法类型
bridge_ui_core.py    ← UI Mixin：BridgeAppCore — Step0-3 构建、持久化、计算管线
bridge_ui_step4.py   ← UI Mixin：BridgeAppStep4 — Step4 合并规则、自动分析入口、花色/打法配置
bridge_ui_dialogs.py ← UI Mixin：BridgeAppDialogs — 所有弹窗：样例、决策树、计算器、对手分布
bridge_probability.py ← UI 薄壳：class BridgeApp(Core, Step4, Dialogs): pass
test_engine.py       ← 单元测试（cards / logic / dist / dfs 纯函数部分）
build_exe.py         ← PyInstaller 打包脚本
hands/
  default.json       ← 自动保存（每 600ms 防抖），含 auto_result 决策树缓存
  *.json             ← 用户手动保存/加载
  play_types.json    ← 用户自定义打法类型
```

### 依赖方向（严格单向，不能反过来）

```
bridge_cards    （纯函数，只依赖 math）
   ↑
bridge_logic    （依赖 cards 的 enumerate_all；只用 itertools）
   ↑
bridge_dist     （独立；只用 math + bridge_cards 的 card_text / _suit_counts）
   ↑
bridge_dfs      （独立纯函数，只用 math；不依赖任何上层）
   ↑
bridge_auto     （依赖 cards + dist + dfs；不依赖 UI）
   ↑
bridge_ui_config  （依赖 cards 常量；不依赖其他 UI）
   ↑
bridge_ui_core / step4 / dialogs  （import 上面所有）
   ↑
bridge_probability  （薄壳聚合三个 mixin）
```

## 2. 各模块 API

### bridge_cards.py

| 函数 | 作用 |
|---|---|
| `card_id / suit_of / rank_of / hcp_of / is_ace / card_text / card_from_text` | 牌面编码 ↔ 显示文字互转 |
| `SUITS / SUIT_COLORS / HONOR_RANKS / TEN_RANK` | 花色名、颜色常量、大牌 rank 表 |
| `enumerate_all(excluded, shape, hcp, ace_min, ace_max)` | 枚举所有满足条件的手牌组合，返回权重表 `[(cards_fs, weight)]` |
| `compute_masked_weights(results, groups)` | 对每组 mask 计算权重（命中组 bitmask）→ `{mask: weight}` |
| `compute_atomic_table(mask_w, groups)` | 归一化为原子事件概率表 → `[{mask, weight, prob, hit}]` |

### bridge_logic.py

| 类/函数 | 作用 |
|---|---|
| `LogicExprParser` | 布尔表达式解析器（`||`, `|`, `&`, `^`, `!`, 括号；同时支持 `G1` 和纯数字 `1` 两种变量名） |
| `eval_logic_expr(text, n_vars)` | 解析 + 对所有 mask 求值，返回覆盖位掩码（Python `set` of int） |
| `simplify_masks_to_expr(mask_set, n_vars)` | Quine-McCluskey 化简 → **单个**最简 SOP 表达式字符串 |
| `_adjust_ast_for_delete(ast, deleted_idx, new_n)` | 删除大牌组时调整 AST |
| `_ast_to_expr(ast)` | AST 序列化为可解析表达式 |

**注意**：`simplify_masks_to_expr` 返回**字符串**，不是列表。错误写法 `'||'.join(simplify_masks_to_expr(...))` 会把字符串当可迭代对象按字符拆分，产生 `G1||&||!||G||2` 这种诡异输出。直接用返回值即可。

### bridge_dist.py

| 函数/常量 | 作用 |
|---|---|
| `_OPP_SPLIT_TABLE` | 硬编码双边合并分布表：`{s_out: {a: prob}}`，a 自动归一为 min(a, s_out-a)；对称分布 a==b 不乘 2 |
| `exact_dist(s_out, a)` | 对手在外 s_out 张恰好 a vs s_out-a 的双边合并概率 |
| `not_worse(s_out, a)` | cum 概率：∑ exact_dist(s_out, a') 对 a' ≤ min(a, s_out-a) |
| `_safe_eval_expr(expr, variables)` | 受限 `__builtins__` 的安全公式求值，支持 `sqrt/log/comb/fact/abs/min/max/sum/pi/e/exact_dist/not_worse` |
| `_suit_counts(cards_fs)` | 从手牌集合提取 4 个花色张数 `[♠,♥,♦,♣]` |

经典值对照（用于验证）：

| s_out | 分布 | 概率 |
|---|---|---|
| 6 | 3-3 | **35.53%** |
| 6 | 2-4 / 4-2 | **48.45%** |
| 7 | 3-4 / 4-3 | 62.17% |
| 5 | 2-3 / 3-2 | 67.83% |

### bridge_dfs.py — DFS 决策树算法

| 函数 | 作用 |
|---|---|
| `dfs_success_probability(candidates_per_suit, target_tricks, target_losers)` | 带剪枝的 DFS 主函数，返回 `(best_rate, strategy_path)` |
| `expand_decision_tree(candidates_per_suit, target_tricks, target_losers)` | 展开所有叶子，返回 List[dict] 含 `prob/total_tricks/total_losers/success/pps` |
| `build_optimal_decision_tree(candidates_per_suit, target_tricks, target_losers)` | 从 DFS memo 回溯完整最优决策树节点结构 |
| `build_candidates_from_pps(hps, all_matched_pps_per_suit)` | 从 HonorPattern + PlayPattern 构造 DFS candidates |
| `serialize_tree(node)` / `deserialize_tree(arr)` | 决策树紧凑序列化/反序列化（数组格式 `['N', suit, cand_idx, prob, node_rate, st, sl, ft, fl, tl, ll, succ, fail]`） |
| `_pareto_frontier(points)` | (tricks, losers) 点集筛 Pareto 前沿 |
| `_minkowski_sum(frontiers)` | 多 Pareto 前沿 Minkowski 和 |

### bridge_auto.py — 自动分析与 cross_combine

| 函数 | 作用 |
|---|---|
| `parse_contract(name)` | `"4♥"` → `(4, 1, True)` |
| `joint_hcp_probability(must_west, must_east, free_cards, west_hcp, east_hcp, outside_hcp)` | West/East HCP 约束下联合概率估计 |
| `cross_combine(all_results, play_patterns_by_suit, target_tricks, target_losers, step3_groups, excluded_S, west_hcp_target)` | 自动分析入口 |
| `_cross_combine_direct(...)` | 有 all_results 时走 direct 路径，调 DFS |
| `aggregate_scenarios_by_mask(scenarios)` | 用 `_pp_signature` 作 key 归并，返回 `{mask: {rate, best_rate, best_pps, mask_w, dfs_succ, dfs_total}}` |
| `build_tree_entries_for_json(mask_trees, T, L)` | 从内存 mask_trees 生成 JSON 可序列化条目 |

### bridge_probability.py（BridgeApp 薄壳 + Mixin 归属）

BridgeApp 已拆分为三个 mixin + 一个薄壳，IDE 静态分析跨 mixin 方法时会报"未解析引用"，但 Python MRO 运行时正确合并。

| Mixin 文件 | 类名 | 方法数 | 职责 |
|---|---|---|---|
| `bridge_ui_core.py` | `BridgeAppCore` | ~51 | Step0-3 构建、持久化、计算管线 |
| `bridge_ui_step4.py` | `BridgeAppStep4` | ~21 | Step4 合并规则、自动分析入口、花色/打法配置 |
| `bridge_ui_dialogs.py` | `BridgeAppDialogs` | ~11 | 所有弹窗：样例、决策树、计算器、对手分布 |
| `bridge_probability.py` | `BridgeApp(Core, Step4, Dialogs)` | — | 薄壳聚合 + re-export 底层模块 |

| 职责 | 方法 |
|---|---|
| UI 构建 | `_make_collapsible`，`_build_excluded / _build_constraints / _build_groups / _build_actions / _build_step4_rate` |
| 数据采集 | `_collect_inputs`（含 auto_result），`_restore_inputs`（调用 `_restore_auto_result_from_json`），`_collect_groups` |
| 计算 | `_validate_all` → `_run_enumeration` → `compute_masked_weights` → `compute_atomic_table` |
| Step4 交互 | `_render_step4`, `_step4_refresh`, `_add_merge_rule_row`, `_delete_merge_rule`, `_step4_simplify_checked`, `_recalc_total`, `_validate_merge_rules`, `_write_mask_rate_into_rule` |
| 自动分析 | `_run_auto_combination` → `cross_combine` → `aggregate_scenarios_by_mask` → `scenarios_to_step4_groups` |
| 样例弹窗 | `_render_samples`, `_show_samples`, `_show_group_samples`, `_show_samples_from_masks` |
| 决策树弹窗 | `_show_dfs_detail(mask)` — 弹出最优决策树（缩进树状结构，南北家完整牌型） |
| 分布表弹窗 | `_show_opponent_splits` |
| 自动保存 | `_bind_auto_save`, `_mark_dirty`, `_auto_save`（600ms 防抖写 default.json，含 auto_result） |
| 持久化 | `_collect_auto_result_for_json()` → 导出 auto_result；`_restore_auto_result_from_json(data)` → 恢复 |

**关键状态**：

| 属性 | 类型 | 说明 |
|---|---|---|
| `merge_rules` | `list[dict]` | 右栏每条规则：`{expr_var: StringVar, rate_var: StringVar}` |
| `sample_rates` | `dict[int, dict[str, str]]` | 样例成功率持久化：`mask → {cards_key: rate_str}` |
| `mask_samples` | `dict[int, list[tuple[frozenset, int]]]` | 枚举结果缓存：`mask → [(cards_fs, weight)]` |
| `_auto_mask_trees` | `dict[int, list[dict]]` | **决策树缓存**：`mask → [{north_hs, north_sl, weight, tree}]`，`tree` 是 `serialize_tree` 后的数组 |
| `_auto_mask_rates` | `dict[int, dict]` | mask 级成功率：`mask → {rate, best_rate, mask_w}` |
| `_auto_scenarios` | `list` | 自动分析的 Scenario 列表（用于 UI 判断"是否已运行过自动分析"） |

## 3. Step4 样例弹窗数据流

```
左栏点击 mask 的 👁
       │
       ▼
_show_samples(mask) → _show_samples_from_masks({mask}, mask_for_step4=mask)
       │
       ▼
_render_samples(..., mask_for_step4=mask, n_vars=...)
 ├── 从 self.sample_rates[mask] 恢复每行默认成功率（找不到用 '100'）
 ├── 每行 Entry 旁有 🧮 → 弹出公式计算器（注入 w/tw/tb/pct/s_xxx/so_xxx/exact_dist/not_worse）
 └── 底部 "✓ 计算加权平均并写入右侧"
       │
       ▼ （calc_and_write 闭包内）
 ├── 保存所有行的成功率 → self.sample_rates[mask] = {ckey: rate}
 ├── 计算加权平均 avg
 └── _write_mask_rate_into_rule(mask, avg, n_vars)
       ├── 已被某规则覆盖 → 替换该规则的 rate
       └── 未覆盖 → simplify_masks_to_expr({mask}, n_vars) 生成 expr → 新建规则
       │
       ▼
_mark_dirty() → 600ms 防抖 → default.json
```

计算器公式范围 **[0,1]**（小数），自动 ×100 填回 Entry 的百分比。超出 [0,1] 会截断并警告。

## 4. 强制开发规则

### 规则 A：新输入控件必须接入自动保存

三种触发方式，**至少用一种**：

```python
# 方式 1: Entry 绑定 KeyRelease
new_entry = ttk.Entry(parent, ...)
new_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
# 然后在 _bind_auto_save 里加一行

# 方式 2: StringVar.trace_add
self.some_var = tk.StringVar(value='')
self.some_var.trace_add('write', lambda *_: (self._do_something(), self._mark_dirty()))

# 方式 3: Checkbutton / Radiobutton 的 command
ttk.Checkbutton(parent, variable=self.some_bool,
                command=self._mark_dirty)
```

### 规则 B：新状态必须接入保存 / 加载

`_collect_inputs()` 写 JSON 的键，`_restore_inputs(data)` 读回：

```python
# 保存
return {
    ...
    'sample_rates': {str(k): v for k, v in self.sample_rates.items()},  # mask 转字符串键
    'NEW_FIELD': ...,
}

# 加载
self.sample_rates = {int(k): v for k, v in data.get('sample_rates', {}).items()}  # 转回 int
```

mask 作为 JSON dict 键时必须 `str(mask)`（JSON 不允许 int key），读回时 `int(k)` 还原。

### 规则 C：Step4 规则 StringVar 必须双绑定

```python
rule['expr_var'].trace_add('write',
    lambda *_: (self._step4_refresh(), self._mark_dirty()))
```

### 规则 D：删除大牌组时合并规则必须自动调整

`_remove_group(idx)` 最后调：

```python
self._adjust_merge_rules_for_group_delete(deleted_idx, old_n, new_n)
```

这个函数会解析每条规则的表达式 AST，做：被删组→`0`，`!被删组`→`1`，后续组编号前移 + 常量折叠。**不要跳过这步**。

### 规则 E：折叠容器用 `_make_collapsible`，不要直接用 `ttk.LabelFrame`

### 规则 F：Step4 左右栏用 grid 对齐，不要用 pack

- 左栏：每列固定 `width`，中间"命中组"列 `columnconfigure(3, weight=1)`
- 右栏：每列固定 `width`，中间"覆盖预览"列 `columnconfigure(2, weight=1)`

### 规则 G：Step4 左栏每行禁用时保留按钮可用

```python
for child in item['frame'].winfo_children():
    if isinstance(child, ttk.Button):
        child.config(state='normal')
    else:
        child.config(state='disabled' if is_cov else 'normal')
```

### 规则 H：ttk 控件没有 `-bg` / `-fg` 这种老 Tk 选项

用 `tk.Frame` / `tk.Label` 或 `ttk.Style` 配置。

### 规则 I：表达式必须支持纯数字变量名

`LogicExprParser._parse_primary` 同时支持 `G1` 和 `1` 两种写法。修改解析器时不要破坏。

### 规则 J：计算器公式结果范围是 [0,1]（小数），不是 [0,100]（百分比）

- 计算器内部、`_safe_eval_expr` 返回值、提示文案全部用 [0,1]
- 填回 Entry 时 `×100` 转百分比
- 超出 [0,1] 截断并在计算器弹窗里警告

### 规则 K：拆模块必须保持依赖方向单向

```
cards → logic → dist → UI
```

**禁止** cards import logic，禁止 logic import dist，禁止 dist import UI 任何东西。跨模块测试用 `test_engine.py` 只测前三个模块。

## 5. 扩展清单（加新功能时照着过）

1. **新输入控件（Entry/Checkbutton/Combobox）**
   - [ ] 绑定 `_mark_dirty`（规则 A）
   - [ ] 加入 `_collect_inputs`
   - [ ] 加入 `_restore_inputs`

2. **新计算结果**
   - [ ] 检查是否影响 `atoms` 结构（加新字段）
   - [ ] 如果影响 mask 语义，检查 `eval_logic_expr` / `simplify_masks_to_expr`
   - [ ] 跨模块逻辑放到前三个模块（cards / logic / dist），不要塞 UI 类里

3. **新弹窗**
   - [ ] 放在 `BridgeApp` 方法里，用 `tk.Toplevel(self.root)`
   - [ ] 弹窗关闭调用 `destroy()`
   - [ ] 如果涉及新的可持久化数据，按规则 B 接入 JSON

4. **新大牌组相关**
   - [ ] 如果加了组属性，检查 `_remove_group` / `_adjust_merge_rules_for_group_delete`

5. **新模块函数**
   - [ ] 依赖方向合法（规则 K）
   - [ ] 在 `test_engine.py` 加单元测试
   - [ ] 在本文档的模块 API 表格里补充说明

## 6. 已知坑

| 坑 | 解法 |
|---|---|
| `simplify_masks_to_expr` 返回字符串不是列表 | 直接用，不要 `'||'.join(它)` |
| JSON dict 键不能是 int | 存时 `{str(k): v}`，读时 `{int(k): v}` |
| `ttk.Frame` 没有 `bg` | 用 `tk.Frame` 或 `ttk.Style` |
| `pack` + `grid` 混用布局会错位 | 同一个父容器里只用一种 geometry manager |
| lambda 闭包捕获循环变量 | 用默认参数 `lambda m=mask: handler(m)` |
| Pylance 报类型警告 | 可忽略，是对 AST tuple 类型推断过严 |
| 计算器结果范围 | 记住是 [0,1]，不是 [0,100] |