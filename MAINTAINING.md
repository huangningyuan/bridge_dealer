# bridge_probability.py 维护规则

## 1. 项目结构

```
bridge_probability.py          ← 唯一源文件
hands/
  default.json                ← 自动保存（每 600ms 防抖）
  *.json                      ← 用户手动保存/加载
```

## 2. 关键类与函数

### 顶部工具函数（纯函数，可单元测试）

| 函数 | 作用 |
|---|---|
| `card_id / suit_of / rank_of / hcp_of / card_text / card_from_text` | 牌面编码 ↔ 显示文字互转 |
| `enumerate_all` | 枚举所有满足牌型+HCP+A数的手牌组合，返回权重表 |
| `compute_masked_weights` | 对每组 mask 计算权重（命中组 bitmask） |
| `compute_atomic_table` | 归一化为原子事件概率表 |

### 逻辑表达式模块（纯函数）

| 类/函数 | 作用 |
|---|---|
| `LogicExprParser` | 布尔表达式解析器（`||`, `|`, `&`, `^`, `!`, 括号） |
| `eval_logic_expr(text, n_vars)` | 解析 + 对所有 mask 求值，返回覆盖位掩码 |
| `simplify_masks_to_expr(mask_set, n_vars)` | Quine-McCluskey 化简 → 最简 SOP 表达式 |
| `_adjust_ast_for_delete(ast, deleted_idx, new_n)` | 删除大牌组时调整 AST（被删组→0, !被删组→1, 后续组编号前移） |
| `_ast_to_expr(ast)` | AST 序列化为可解析表达式 |

### `BridgeApp` 类（UI + 状态）

| 职责 | 方法 |
|---|---|
| UI 构建 | `_make_collapsible`（统一折叠容器），`_build_excluded / _build_constraints / _build_groups / _build_actions / _build_step4_rate` |
| 数据采集 | `_collect_inputs`（序列化全部状态→JSON），`_restore_inputs`（反序列化），`_collect_groups`（收集关心大牌组） |
| 计算 | `_validate_all` → `_run_enumeration` → `compute_masked_weights` → `compute_atomic_table` |
| Step4 交互 | `_render_step4`, `_step4_refresh`, `_add_merge_rule_row`, `_delete_merge_rule`, `_step4_simplify_checked`, `_recalc_total`, `_validate_merge_rules` |
| 样例弹窗 | `_show_group_samples`, `_show_samples(mask)`, `_open_samples_window` |
| 自动保存 | `_bind_auto_save`, `_mark_dirty`, `_auto_save`（600ms 防抖写 default.json） |
| 辅助弹窗 | `_show_opponent_splits`（对手张数分布表） |

## 3. 数据流

```
用户输入 Step1~3
       │
       ▼
_do_calc()
 ├── _collect_groups()        → groups 列表
 ├── _validate_all()          → 校验合法
 ├── _run_enumeration()       → enumerate_all() → results
 ├── compute_masked_weights  → mask_w: {mask: weight}
 ├── compute_atomic_table    → atoms: [{mask, weight, prob, hit}]
 ├── _render_step4(atoms, ng)  → 左栏 mask 列表 + 右栏合并规则
 └── _step4_refresh()        → 计算覆盖 / 总成功率
```

## 4. 强制开发规则（防止遗忘）

### 规则 A：新输入控件必须接入自动保存

三种触发方式，**至少用一种**：

```python
# 方式 1: Entry 绑定 KeyRelease
new_entry = ttk.Entry(parent, ...)
new_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
# 然后在 _bind_auto_save 里加一行：
#   new_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())

# 方式 2: StringVar.trace_add（Step4 合并规则用的方式）
self.some_var = tk.StringVar(value='')
self.some_var.trace_add('write', lambda *_: (self._do_something(), self._mark_dirty()))

# 方式 3: Checkbutton / Radiobutton 的 command
ttk.Checkbutton(parent, variable=self.some_bool,
                command=self._mark_dirty)
```

**绝对禁止**：只做 UI 不接 `_mark_dirty` —— 改完输入关窗口，下次打开丢失。

### 规则 B：新状态必须接入保存 / 加载

`_collect_inputs()` 写 JSON 的键，`_restore_inputs(data)` 读回：

```python
# 保存
def _collect_inputs(self):
    ...
    return {
        'excluded': [...],
        'groups': [...],
        'merge_rules': [...],
        'NEW_FIELD': self.new_widget.get(),   # ← 新字段放这里
    }

# 加载
def _restore_inputs(self, data):
    ...
    self.new_widget.set(data.get('NEW_FIELD', default_value))
```

**绝对禁止**：UI 有了但 `_collect_inputs` 和 `_restore_inputs` 不更新 —— 保存/加载时丢失新功能数据。

### 规则 C：Step4 规则 StringVar 必须双绑定

在 `_render_step4` 里每条规则的 `expr_var` / `rate_var` 必须有：

```python
rule['expr_var'].trace_add('write',
    lambda *_: (self._step4_refresh(), self._mark_dirty()))
```

即 **刷新 + 脏标记** 两个都要有。只刷新不标记 = auto-save 漏掉。

### 规则 D：删除大牌组时合并规则必须自动调整

`_remove_group(idx)` 最后调：

```python
self._adjust_merge_rules_for_group_delete(deleted_idx, old_n, new_n)
```

这个函数会解析每条规则的表达式 AST，做：被删组→`0`，`!被删组`→`1`，后续组编号前移 + 常量折叠。**不要跳过这步**，否则表达式引用越界。

### 规则 E：折叠容器用 `_make_collapsible`，不要直接用 `ttk.LabelFrame`

```python
# ✅ 正确
content = self._make_collapsible(self.root, " 标题 ", row=2)

# ❌ 错误 —— 不能折叠
f = ttk.LabelFrame(self.root, text="标题", padding=5)
f.grid(row=2, ...)
```

返回的 `content` 是 `ttk.Frame`，直接往里面 pack/grid 子控件。

### 规则 F：Step4 左右栏用 grid 对齐，不要用 pack

- 左栏：每列固定 `width`，中间"命中组"列 `columnconfigure(3, weight=1)`
- 右栏：每列固定 `width`，中间"覆盖预览"列 `columnconfigure(2, weight=1)`
- 表头 frame 和数据行 frame 的列号必须一一对应

### 规则 G：Step4 左栏每行禁用时保留按钮可用

`_step4_refresh` 里对已覆盖 mask 的子控件禁用时，**跳过 `ttk.Button`**：

```python
for child in item['frame'].winfo_children():
    if isinstance(child, ttk.Button):
        child.config(state='normal')  # 按钮永远可用
    else:
        child.config(state='disabled' if is_cov else 'normal')
```

这样"👁 查看示例"永远可点，勾选框和标签才变灰。

### 规则 H：ttk 控件没有 `-bg` / `-fg` 这种老 Tk 选项

```python
# ❌ 错误 —— ttk.Frame 不支持 bg
ttk.Frame(parent, bg='red')

# ✅ 正确 —— 要么用 tk.Frame，要么用 ttk.Style
style = ttk.Style()
style.configure('Red.TFrame', background='red')
ttk.Frame(parent, style='Red.TFrame')
```

### 规则 I：表达式必须支持纯数字变量名

`LogicExprParser._parse_primary` 同时支持 `G1` 和 `1` 两种写法：

```
G1 | G2       ← OK
1 || 2        ← OK（同 G1||G2）
!G1 & 2       ← OK
```

修改解析器时不要破坏这个兼容性。

## 5. 扩展清单（加新功能时照着过）

1. **新输入控件（Entry/Checkbutton/Combobox）**
   - [ ] 绑定 `_mark_dirty`（见规则 A）
   - [ ] 加入 `_collect_inputs`
   - [ ] 加入 `_restore_inputs`

2. **新计算结果**
   - [ ] 检查是否影响 `atoms` 结构（加新字段）
   - [ ] 如果影响 mask 语义，检查 `eval_logic_expr` / `simplify_masks_to_expr` 是否需要更新

3. **新弹窗**
   - [ ] 放在 `BridgeApp` 方法里，用 `tk.Toplevel(self.root)`
   - [ ] 弹窗关闭调用 `destroy()`

4. **新大牌组相关**
   - [ ] 如果加了组属性，检查 `_remove_group` / `_adjust_merge_rules_for_group_delete` 是否需要适配

## 6. 已知坑

| 坑 | 解法 |
|---|---|
| `ttk.Frame` 没有 `bg` | 用 `tk.Frame` 或 `ttk.Style` |
| `pack` + `grid` 混用布局会错位 | 同一个父容器里只用一种 geometry manager |
| lambda 闭包捕获循环变量 | 用默认参数 `lambda m=mask: handler(m)` |
| `ttk.LabelFrame` 标题不可点击 | 用 `_make_collapsible` 替代 |
| `StringVar.trace_add` 的回调只在值"变化"时触发 | 初始化 StringVar 后立即手动调一次 `_step4_refresh()` 或类似函数 |
| Pylance 报 81 个类型警告 | 可忽略，是对 AST tuple 类型推断过严，运行时完全正确 |