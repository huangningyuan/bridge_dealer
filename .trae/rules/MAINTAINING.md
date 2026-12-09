# Bridge Dealer 强制开发规则

## 项目结构

```
bridge_cards.py       ← 底层：牌张编码、HCP、花色文本、枚举、原子事件计算（208行）
bridge_logic.py       ← 逻辑：LogicExprParser + Quine-McCluskey 质蕴含化简（329行）
bridge_dist.py        ← 概率：双边花色分布硬编码表 + 安全公式求值器（90行）
bridge_auto.py        ← 自动分析：HonorPattern/CondGroup/PlayPattern/Scenario + 交叉组合 + 签名合并（477行）
bridge_ui_config.py   ← UI 共享常量：HANDS_DIR、CONTRACT_NAMES、exact_k/cum_k、play_types 持久化（63行）
bridge_ui_core.py     ← Mixin：Step0-3 构建、持久化、计算管线 _do_calc、枚举（~1600行）
bridge_ui_step4.py    ← Mixin：Step4 合并规则、半自动分析、花色/打法配置（~1360行）
bridge_ui_dialogs.py  ← Mixin：所有弹窗（样例窗口、公式计算器、对手分布表等）（~880行）
bridge_probability.py ← 薄壳：多继承组合 BridgeApp(BridgeAppCore, Step4, Dialogs) + re-export（112行）
build_exe.py          ← PyInstaller 打包脚本
hands/
  default.json        ← 自动保存（每 600ms 防抖）
  *.json              ← 用户手动保存/加载
```

## 依赖方向（严格单向，不能反过来）

```
bridge_cards    （纯函数，只依赖 math）
   ↑
bridge_logic    （依赖 cards 的 enumerate_all；只用 itertools）
   ↑
bridge_dist     （独立；只用 math + bridge_cards 的 card_text / _suit_counts）
   ↑
bridge_auto     （依赖 cards 的 card_text/hcp_of/enumerate_all + dist 的 exact_dist/not_worse + logic 的 simplify_masks_to_terms）
   ↑
bridge_ui_config    （依赖 cards 的 SUITS + auto 的 HonorPattern + pathlib/json）
   ↑
bridge_ui_core      （依赖 cards/logic/auto/config）
   ↑
bridge_ui_step4     （依赖 cards/logic/auto/dist/config）
   ↑
bridge_ui_dialogs   （依赖 cards/dist/auto/config）
   ↑
bridge_probability  （薄壳：import 全部 mixin + re-export 三个底层模块的 API）
```

禁止 cards import logic，禁止 logic import dist，禁止 dist import UI 任何东西。跨模块逻辑下沉到底层模块（cards/logic/dist/auto），UI 层只调用 API。

**Mixin 合并规则**：BridgeApp 通过多继承组合 BridgeAppCore → BridgeAppStep4 → BridgeAppDialogs。各 mixin 通过 `self.xxx` 跨 mixin 调用方法，IDE 静态分析会报"未解析引用"——这是正常现象，Python 运行时 MRO 会正确找到。

**切分边界**：如果新增了纯函数逻辑，放到 bridge_auto.py（或更底层 cards/logic/dist）；如果是 UI 构建/事件回调，看职责归到 Core/Step4/Dialogs 之一；BridgeApp 薄壳只加 import 和 `pass`。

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

## 规则 M：Mixin 文件必须显式导入所有用到的名字

切分后每个 mixin（`bridge_ui_core.py`, `bridge_ui_step4.py`, `bridge_ui_dialogs.py`）是**独立 Python 模块**。原来在 `bridge_probability.py` 里全局可用的名字（函数、类、常量、stdlib），现在必须在每个文件头部显式 `from xxx import yyy`。

**检查方法**：用 AST 扫描对比"文件中使用的名字"vs"文件头部 import 的名字"。以下是可直接运行的检查脚本思路：

```python
import ast
with open('bridge_ui_xxx.py', encoding='utf-8') as f:
    tree = ast.parse(f.read())
# 1. 收集所有 import 的名字
imported = set()
for node in tree.body:
    if isinstance(node, ast.ImportFrom):
        for a in node.names: imported.add(a.asname or a.name)
# 2. 收集所有 Name 节点（排除 self、builtins、文件内定义的函数）
used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
# 3. 差集 = 缺失的导入
missing = used - imported - set(dir(__builtins__))
# 4. 在 bridge_cards / bridge_logic / bridge_dist / bridge_auto / bridge_ui_config / stdlib 中查找
```

**不要依赖"运行时从 bridge_probability.py re-export 能找到"**——IDE 静态分析不会跨文件追踪 mixin 合并，会导致 Pylance 报大量"未解析引用"警告。这些警告虽然运行时不影响，但会掩盖真正的 bug。

常见容易漏掉的导入：
- `collections.defaultdict`（在多个 mixin 里用）
- `math.comb`（bridge_ui_step4.py / dialogs.py）
- `bridge_dist.exact_dist`, `bridge_dist.not_worse`（公式计算器注入变量）
- `bridge_logic.simplify_masks_to_expr`（注意：不是 `simplify_masks_to_terms`）
- `bridge_ui_config.cum_k`, `bridge_ui_config.exact_k`（概率计算）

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
   - [ ] 如需验证，写一个临时脚本直接 import 调用跑通核心路径（放在项目根目录即删）
   - [ ] 更新 `API_REFERENCE.md` 中的签名说明

6. **修改 / 切分 mixin 文件**
   - [ ] 每个文件头部显式 import 所有用到的名字（规则 M），用 AST 扫描检查脚本验证
   - [ ] 用 py_compile 编译所有 9 个 .py 文件确认无语法错误
   - [ ] 用 `hasattr(app, method_name)` 对比切分前后的方法列表，确保零丢失
   - [ ] 逐个触发所有对话框入口点（`_open_auto_calc_dialog`, `_open_suit_dialog`, `_show_samples`, `_show_opponent_splits` 等），捕获 NameError
7. **修改后通用验证（规则 N）**
   - [ ] 跑 `python -m py_compile` 全部 9 个 .py 文件确认无语法错误
   - [ ] 涉及纯函数逻辑（cards/logic/dist/auto）→ 写临时脚本 import 调用验证核心路径
   - [ ] 涉及 UI 改动 → 打开 GUI 手动验证受影响的入口点
   - [ ] 涉及数据流/API → 更新 `API_REFERENCE.md` 或 `FLOW.md`
   - [ ] 提交并推送（`git add . && git commit && git push`，除非明确说"只提交不推送"）

## 规则 N：修改后必须验证，验证后更新文档，提交时一起推送

所有代码修改完成后必须执行以下流程，**不能跳过**：

### 1. 设计验证方式

对每次修改，先问自己：
- **语法检查需要吗？** → 跑 `python -m py_compile bridge_cards.py bridge_logic.py bridge_dist.py bridge_auto.py bridge_ui_config.py bridge_ui_core.py bridge_ui_step4.py bridge_ui_dialogs.py bridge_probability.py`（全部 9 个 .py 文件）
- **纯函数逻辑能临时脚本验证吗？**（cards / logic / dist / auto）→ 写一个临时脚本（项目根目录，用完即删）import 模块调用核心函数跑通
- **静态检查需要吗？** → 对 mixin 切分或改动，用规则 M 里的 AST 扫描脚本检查缺失 import
- **运行时手动验证需要吗？** → 打开 GUI，逐个触发受影响的入口点（如 `_open_auto_calc_dialog`、样例弹窗、保存/加载等）

### 2. 执行验证

能自动跑的先自动跑。跑完再决定是否需要手动验证。

如果需要手动验证，**必须在回复中明确告诉开发者手动验证的步骤**，例如：
> "请打开 GUI → Step3 勾 G1:[K] G2:[Q] → 进入花色打法配置 → 确认 S 区 `sl` 输入框在 `/` 和 `F:` 之间显示正确"

### 3. 更新文档（如需要）

修改涉及以下内容时，同步更新：
- 新增/修改了底层模块的函数签名或行为 → 更新 `API_REFERENCE.md`
- 修改了数据流或交互流程 → 更新 `FLOW.md`
- 新增了规则或踩了新坑 → 更新本文件（MAINTAINING.md）的规则和已知坑部分

### 4. 提交并推送

验证通过后直接执行 `git add . && git commit && git push`。除非开发者明确说"只提交不推送"，否则提交后**一律**推送。

commit message 格式：`fix: 描述` / `feat: 描述` / `refactor: 描述` / `docs: 描述`

### 例外

紧急热修复（如 GitHub issue 阻塞他人）可先推送再补验证说明，但必须在 commit message 或后续回复中注明验证状态。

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
| **Mixin 切分丢失方法**（今天踩过） | 切完必须对比 git HEAD 的方法列表，用 `ast` 解析确保零丢失。`_do_calc` 是典型的边界方法，在两个 mixin 之间容易被跳过 |
| **IDE 报跨 mixin "未解析引用"**（正常现象） | Core/Step4/Dialogs 三个 mixin 互相调 `self._xxx`，单文件静态分析看不到。不要因此加多余的 import |
| **`CondGroup.matches_self` 必须检查 avoid 字段** | 只判断 must_have 会导致飞牌成功率被错算（HK 不在 West 但 must_have 不含 HK，avoid 含 HK 才能排除） |
| **相同打法合并 key 不能用 pattern_id** | 必须用 `_pp_signature(pp)`（play_type + tricks + losers + cond_groups），否则相同打法不同 HCP 被拆成不同 play_group |