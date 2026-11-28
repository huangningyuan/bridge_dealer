# Bridge Dealer 强制开发规则

## 项目结构

```
bridge_cards.py      ← 底层：牌张编码、HCP、花色文本、枚举、原子事件计算
bridge_logic.py      ← 逻辑：LogicExprParser + Quine-McCluskey 质蕴含化简
bridge_dist.py       ← 概率：双边花色分布硬编码表 + 安全公式求值器
bridge_probability.py ← UI：BridgeApp 主类（Tkinter），聚合上面三个模块
test_engine.py       ← 单元测试（cards / logic / dist 纯函数部分）
build_exe.py         ← PyInstaller 打包脚本
hands/
  default.json       ← 自动保存（每 600ms 防抖）
  *.json             ← 用户手动保存/加载
```

## 依赖方向（严格单向，不能反过来）

```
bridge_cards    （纯函数，只依赖 math）
   ↑
bridge_logic    （依赖 cards 的 enumerate_all；只用 itertools）
   ↑
bridge_dist     （独立；只用 math + bridge_cards 的 card_text / _suit_counts）
   ↑
bridge_probability  （UI 层，import 上面三个）
```

禁止 cards import logic，禁止 logic import dist，禁止 dist import UI 任何东西。跨模块测试用 `test_engine.py` 只测前三个模块。

## 规则 A：新输入控件必须接入自动保存

三种触发方式，**至少用一种**：

```python
# 方式 1: Entry 绑定 KeyRelease
new_entry = ttk.Entry(parent, ...)
new_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())

# 方式 2: StringVar.trace_add
self.some_var = tk.StringVar(value='')
self.some_var.trace_add('write', lambda *_: (self._do_something(), self._mark_dirty()))

# 方式 3: Checkbutton / Radiobutton 的 command
ttk.Checkbutton(parent, variable=self.some_bool, command=self._mark_dirty)
```

## 规则 B：新状态必须接入保存 / 加载

`_collect_inputs()` 写 JSON 的键，`_restore_inputs(data)` 读回：

```python
# 保存
return {
    ...
    'sample_rates': {str(k): v for k, v in self.sample_rates.items()},
    'NEW_FIELD': ...,
}

# 加载
self.sample_rates = {int(k): v for k, v in data.get('sample_rates', {}).items()}
```

mask 作为 JSON dict 键时必须 `str(mask)`（JSON 不允许 int key），读回时 `int(k)` 还原。

**重要**：`_restore_inputs` 里先调了 `_clear_all()`，它会把控件 disabled 掉。填数据前必须先手动 re-enable 所有需要写入的控件，填完所有字段后最后才调 `_on_bridge_type_change()` / `_on_ace_mode_change()` 来应用正确的 state。

## 规则 C：Step4 规则 StringVar 必须双绑定

```python
rule['expr_var'].trace_add('write',
    lambda *_: (self._step4_refresh(), self._mark_dirty()))
```

## 规则 D：删除大牌组时合并规则必须自动调整

`_remove_group(idx)` 最后调：

```python
self._adjust_merge_rules_for_group_delete(deleted_idx, old_n, new_n)
```

这个函数会解析每条规则的表达式 AST，做：被删组→`0`，`!被删组`→`1`，后续组编号前移 + 常量折叠。**不要跳过这步**。

## 规则 E：折叠容器用 `_make_collapsible`，不要直接用 `ttk.LabelFrame`

## 规则 F：Step4 左右栏用 grid 对齐，不要用 pack

- 左栏：每列固定 `width`，中间"命中组"列 `columnconfigure(3, weight=1)`
- 右栏：每列固定 `width`，中间"覆盖预览"列 `columnconfigure(2, weight=1)`

## 规则 G：Step4 左栏每行禁用时保留按钮可用

```python
for child in item['frame'].winfo_children():
    if isinstance(child, ttk.Button):
        child.config(state='normal')
    else:
        child.config(state='disabled' if is_cov else 'normal')
```

## 规则 H：ttk 控件没有 `-bg` / `-fg` 这种老 Tk 选项

用 `tk.Frame` / `tk.Label` 或 `ttk.Style` 配置。同理 Combobox 的 state 用 `'readonly'` 而不是 `'normal'`。

## 规则 I：表达式必须支持纯数字变量名

`LogicExprParser._parse_primary` 同时支持 `G1` 和 `1` 两种写法。修改解析器时不要破坏。

## 规则 J：计算器公式结果范围是 [0,1]（小数），不是 [0,100]（百分比）

- 计算器内部、`_safe_eval_expr` 返回值、提示文案全部用 [0,1]
- 填回 Entry 时 `×100` 转百分比
- 超出 [0,1] 截断并在计算器弹窗里警告

## 规则 K：拆模块必须保持依赖方向单向

cards → logic → dist → UI。跨模块逻辑下沉到底层模块，UI 层只调用 API。

## 规则 L：迷你/定约桥牌模式切换

`_on_bridge_type_change()` 负责：
1. 标签文字切换（`"牌型:"` ↔ `"牌型范围:"`）
2. 分隔符 `~` 的显隐（`grid_remove()` ↔ `grid()`）
3. max Entry 和范围控件的 state
4. 迷你模式下自动把 max 复制成 min（精确值）
5. 迷你模式禁用：shape max entry、hcp max entry、controls combos、ace_mode_combo、keycard_entry、trump_suit_combo

控件引用需在 `__init__` 和 `_build_constraints` 中预先保存为实例变量（如 `self.shape_tilde_labels`、`self.hcp_tilde_label`、`self.controls_widgets`）。

## 扩展清单（加新功能时照着过）

1. **新输入控件（Entry/Checkbutton/Combobox）**
   - [ ] 绑定 `_mark_dirty`（规则 A）
   - [ ] 控件引用存实例变量（如果需要在模式切换时改 state）
   - [ ] 加入 `_collect_inputs`
   - [ ] 加入 `_restore_inputs`（含旧 JSON 兼容，规则 B 附注的 re-enable 顺序）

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
   - [ ] 更新 `API_REFERENCE.md` 中的签名说明

## 已知坑

| 坑 | 解法 |
|---|---|
| `simplify_masks_to_expr` 返回字符串不是列表 | 直接用，不要 `'||'.join(它)` |
| JSON dict 键不能是 int | 存时 `{str(k): v}`，读时 `{int(k): v}` |
| `ttk.Frame` 没有 `bg` | 用 `tk.Frame` 或 `ttk.Style` |
| `pack` + `grid` 混用布局会错位 | 同一个父容器里只用一种 geometry manager |
| lambda 闭包捕获循环变量 | 用默认参数 `lambda m=mask: handler(m)` |
| Pylance 报类型警告 | 可忽略，是对 AST tuple 类型推断过严 |
| 计算器结果范围 | 记住是 [0,1]，不是 [0,100] |
| Combobox state | 迷你桥牌禁用用 `'disabled'`，启用用 `'readonly'`（不是 `'normal'`） |
| `_restore_inputs` 填写被 `_clear_all` 后的 disabled 控件 | 填之前先 re-enable，填完最后才调 `_on_bridge_type_change` |
| `enumerate_all` DFS 预剪枝 | 剩余张数计算用 `range(s, 4)`（包含当前花色），HCP 上界用 4（每张最多 4 点） |