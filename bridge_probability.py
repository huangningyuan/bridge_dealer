import json
import sys
import tkinter as tk
from itertools import combinations
from pathlib import Path
from tkinter import ttk, messagebox, filedialog

from bridge_cards import (
    SUITS, SUIT_COLORS, RANK_LABELS, HONOR_RANKS, TEN_RANK, MAX_GROUPS,
    card_id, suit_of, rank_of, is_ace, card_text, format_suit_display,
    card_from_text, hcp_of, enumerate_all, compute_masked_weights, compute_atomic_table,
)
from bridge_dist import (
    _OPP_SPLIT_TABLE, exact_dist, not_worse,
    _safe_eval_expr, _suit_counts,
)
from bridge_logic import (
    _adjust_ast_for_delete, _ast_to_expr,
    _parse_expr_to_ast, eval_logic_expr,
    simplify_masks_to_expr,
)

if getattr(sys, 'frozen', False):
    _APP_DIR = Path(sys.executable).parent
    HANDS_DIR = _APP_DIR / "hands"
else:
    _APP_DIR = Path(__file__).parent
    HANDS_DIR = _APP_DIR / "dist" / "hands"
DEFAULT_SAVE = HANDS_DIR / "default.json"


def exact_k(m, k, probs):
    """m 个独立事件中恰好 k 个发生的概率；probs 为长度 m 的概率列表。"""
    if isinstance(probs, str):
        raise TypeError("probs 必须是列表/元组，不是字符串")
    m, k = int(m), int(k)
    if k < 0 or k > m:
        return 0.0
    if m != len(probs):
        raise ValueError(f"m={m} 与 len(probs)={len(probs)} 不一致")
    total = 0.0
    for picked in combinations(range(m), k):
        p = 1.0
        picked_set = set(picked)
        for i in range(m):
            pi = float(probs[i])
            p *= pi if i in picked_set else (1.0 - pi)
        total += p
    return total


def cum_k(m, k, probs):
    """m 个独立事件中至少 k 个发生的概率。"""
    if k < 0:
        return 1.0
    if k > m:
        return 0.0
    return sum(exact_k(m, j, probs) for j in range(k, m + 1))


class BridgeApp:
    def __init__(self, root):
        self.root = root
        root.title("桥牌大牌分布概率计算器")
        root.geometry("")

        outer = ttk.Frame(root)
        outer.pack(fill='both', expand=True)
        self.main_canvas = tk.Canvas(outer, highlightthickness=0, borderwidth=0)
        main_vsb = ttk.Scrollbar(outer, orient='vertical', command=self.main_canvas.yview)
        self.main_canvas.configure(yscrollcommand=main_vsb.set)
        self.main_canvas.pack(side='left', fill='both', expand=True)
        main_vsb.pack(side='right', fill='y')
        self.main_inner = ttk.Frame(self.main_canvas)
        self.main_canvas.create_window((0, 0), window=self.main_inner, anchor='nw')

        self.main_inner.bind('<Configure>',
                             lambda _e: self.main_canvas.configure(
                                 scrollregion=self.main_canvas.bbox('all')))

        def _on_main_canvas_configure(ev):
            self.main_canvas.create_window((0, 0), window=self.main_inner,
                                          anchor='nw', width=ev.width)
            self.main_canvas.configure(scrollregion=self.main_canvas.bbox('all'))

        self.main_canvas.bind('<Configure>', _on_main_canvas_configure)

        def _on_main_wheel(ev):
            self.main_canvas.yview_scroll(int(-ev.delta / 120), 'units')

        self.main_canvas.bind('<Enter>', lambda e: self.main_canvas.bind_all('<MouseWheel>', _on_main_wheel))
        self.main_canvas.bind('<Leave>', lambda e: self.main_canvas.unbind_all('<MouseWheel>'))

        self.excluded = set()
        self.excl_buttons = {}
        self.shape_min_vars = []
        self.shape_min_entries = []
        self.shape_max_entries = []
        self.shape_tilde_labels = []
        self.shape_lbl = None
        self.hcp_min_entry = None
        self.hcp_max_entry = None
        self.hcp_tilde_label = None
        self.hcp_lbl = None
        self.ace_mode_var = None
        self.ace_mode_combo = None
        self.ace_entry = None
        self.keycard_entry = None
        self.trump_suit_var = None
        self.trump_suit_combo = None
        self.controls_vars = []
        self.controls_widgets = []
        self.bridge_type_var = None
        self.group_widgets = []
        self.groups_frame = None
        self.else_rate_entry = None
        self.atomic_entries = []
        self.atoms = None
        self.n_groups_ui = 0
        self.group_hcp_labels = []
        self.hcp_lbls = []
        self.sample_count = 10
        self._dirty = False
        self._auto_save_job = None
        self._recalc_job = None
        self.merge_rules = []
        self.sample_rates = {}

        self._build_bridge_type()
        self._build_excluded()
        self._build_constraints()
        self._build_groups()
        self._build_step4_rate()

        HANDS_DIR.mkdir(exist_ok=True)
        if DEFAULT_SAVE.exists():
            try:
                with open(DEFAULT_SAVE, 'r', encoding='utf-8') as f:
                    self._restore_inputs(json.load(f))
            except Exception:
                pass
        self._bind_auto_save()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.root.update_idletasks()
        req_w = max(self.main_inner.winfo_reqwidth() + 20, 720)
        req_h = min(max(self.main_inner.winfo_reqheight() + 40, 560), 900)
        self.root.geometry(f"{req_w}x{req_h}")
        self.root.minsize(req_w, req_h)

    def _make_collapsible(self, parent, title, row, default_open=True, rowspan=1):
        outer = ttk.Frame(parent)
        outer.grid(row=row, column=0, columnspan=6, rowspan=rowspan,
                   sticky='we', padx=8, pady=4)

        header = ttk.Frame(outer, relief='groove')
        header.pack(fill='x')

        toggle_var = tk.StringVar(value='▼' if default_open else '▶')
        toggle_lbl = ttk.Label(header, textvariable=toggle_var, cursor='hand2', width=2)
        toggle_lbl.pack(side='left', padx=(2, 4), pady=2)
        title_lbl = ttk.Label(header, text=title, cursor='hand2',
                              font=("", 10, "bold"))
        title_lbl.pack(side='left', pady=2)

        content = ttk.Frame(outer, padding=4)
        content.pack(fill='x', expand=True)
        if not default_open:
            content.pack_forget()

        state = {'open': default_open}

        def toggle(evt=None):
            state['open'] = not state['open']
            if state['open']:
                content.pack(fill='x', expand=True)
                toggle_var.set('▼')
            else:
                content.pack_forget()
                toggle_var.set('▶')

        for w in (header, toggle_lbl, title_lbl):
            w.bind('<Button-1>', toggle)

        return content

    def _build_bridge_type(self):
        f = self._make_collapsible(self.main_inner, " Step 0: 桥牌类型 ", row=0)

        self.bridge_type_var = tk.StringVar(value='mini')
        ttk.Label(f, text="选择:", font=("", 10, "bold")).grid(row=0, column=0, padx=2, sticky='w')
        rb_mini = ttk.Radiobutton(f, text="迷你桥牌 (排除13张, 牌型+HCP精确值)",
                                  variable=self.bridge_type_var, value='mini',
                                  command=self._on_bridge_type_change)
        rb_mini.grid(row=0, column=1, padx=4, sticky='w')
        rb_contract = ttk.Radiobutton(f, text="定约桥牌 (范围约束 + 前两轮控制 + 关键张)",
                                      variable=self.bridge_type_var, value='contract',
                                      command=self._on_bridge_type_change)
        rb_contract.grid(row=0, column=2, padx=4, sticky='w')

    def _schedule_mini_sync(self):
        try:
            self.root.after(0, self._mini_sync_max)
        except AttributeError:
            self._mini_sync_max()

    def _mini_sync_max(self):
        is_mini = (self.bridge_type_var.get() == 'mini')
        if not is_mini:
            return
        for s in range(4):
            try:
                v = int(self.shape_min_entries[s].get())
                self.shape_max_entries[s].config(state='normal')
                self.shape_max_entries[s].delete(0, 'end')
                self.shape_max_entries[s].insert(0, str(v))
                self.shape_max_entries[s].config(state='disabled')
            except ValueError:
                pass
        try:
            v = int(self.hcp_min_entry.get())
            self.hcp_max_entry.config(state='normal')
            self.hcp_max_entry.delete(0, 'end')
            self.hcp_max_entry.insert(0, str(v))
            self.hcp_max_entry.config(state='disabled')
        except ValueError:
            pass

    def _on_bridge_type_change(self):
        is_mini = (self.bridge_type_var.get() == 'mini')
        self.shape_lbl.config(text="牌型:" if is_mini else "牌型范围:")
        self.hcp_lbl.config(text="HCP:" if is_mini else "HCP 范围:")
        for s in range(4):
            self.shape_min_entries[s].config(state='normal')
            if is_mini:
                self.shape_max_entries[s].grid_remove()
                self.shape_tilde_labels[s].grid_remove()
            else:
                self.shape_max_entries[s].grid()
                self.shape_tilde_labels[s].grid()
        self.hcp_min_entry.config(state='normal')
        if is_mini:
            self.hcp_max_entry.grid_remove()
            self.hcp_tilde_label.grid_remove()
        else:
            self.hcp_max_entry.grid()
            self.hcp_tilde_label.grid()
        for w in self.controls_row_widgets:
            if is_mini:
                w.grid_remove()
            else:
                w.grid()
        for cb in self.controls_widgets:
            cb.config(state=('disabled' if is_mini else 'readonly'))
        for w in (self.keycard_entry, self.trump_suit_combo):
            if w is not None:
                w.config(state=('disabled' if is_mini else 'normal'))
        if is_mini:
            self._mini_sync_max()
            self.ace_mode_combo['values'] = ['不限', 'A 的数量']
            if self.ace_mode_var.get() == '关键张':
                self.ace_mode_var.set('A 的数量')
                self._on_ace_mode_change()
            for var in self.controls_vars:
                var.set('不限')
        else:
            self.ace_mode_combo['values'] = ['不限', 'A 的数量', '关键张']
        self._mark_dirty()

    # ── Step 1: 排除牌 ──
    def _build_excluded(self):
        f = self._make_collapsible(self.main_inner, " Step 1: 排除牌 ", row=1)

        self.excl_count_lbl = ttk.Label(f, text="已选: 0 / 13")
        self.excl_count_lbl.grid(row=0, column=0, columnspan=14, sticky='e')

        for suit in range(4):
            ttk.Label(f, text=SUITS[suit], foreground=SUIT_COLORS[suit],
                      font=("", 11, "bold")).grid(row=suit + 1, column=0, padx=4, pady=2, sticky='w')
            for rank in range(13):
                cid = card_id(suit, rank)
                b = tk.Button(f, text=RANK_LABELS[rank], width=3,
                              command=lambda c=cid: self._toggle_excl(c),
                              fg=SUIT_COLORS[suit], activebackground='#ffd')
                b.grid(row=suit + 1, column=rank + 1, padx=1, pady=1)
                self.excl_buttons[cid] = b

        ttk.Button(f, text="清空", command=self._clear_excl).grid(row=5, column=0, columnspan=2, sticky='w', pady=3)

    def _toggle_excl(self, cid):
        if cid in self.excluded:
            self.excluded.discard(cid)
            self.excl_buttons[cid].config(relief='raised', bg='SystemButtonFace')
        else:
            if len(self.excluded) >= 13:
                messagebox.showwarning("提示", "最多只能选 13 张排除牌")
                return
            self.excluded.add(cid)
            self.excl_buttons[cid].config(relief='sunken', bg='#bbb')
        self.excl_count_lbl.config(text=f"已选: {len(self.excluded)} / 13")
        self._refresh_group_buttons()
        self._mark_dirty()

    def _clear_excl(self):
        self._clear_all()

    # ── Step 2: 基本约束 ──
    def _build_constraints(self):
        f = self._make_collapsible(self.main_inner, " Step 2: 基本约束 ", row=2)

        self.shape_lbl = ttk.Label(f, text="牌型范围:")
        self.shape_lbl.grid(row=0, column=0, sticky='w', padx=2)
        for s in range(4):
            ttk.Label(f, text=SUITS[s], foreground=SUIT_COLORS[s]).grid(row=0, column=s * 4 + 1, padx=2)
            var_s = tk.StringVar()
            self.shape_min_vars.append(var_s)
            e_min = ttk.Entry(f, width=3, textvariable=var_s)
            e_min.grid(row=0, column=s * 4 + 2, padx=(0, 1))
            e_min.bind('<KeyRelease>', lambda ev: self._update_shape_sum())
            var_s.trace_add('write', lambda *_: self._schedule_mini_sync())
            tilde = ttk.Label(f, text="~")
            tilde.grid(row=0, column=s * 4 + 3)
            self.shape_tilde_labels.append(tilde)
            e_max = ttk.Entry(f, width=3)
            e_max.grid(row=0, column=s * 4 + 4, padx=(0, 4))
            e_max.bind('<KeyRelease>', lambda ev: self._update_shape_sum())
            self.shape_min_entries.append(e_min)
            self.shape_max_entries.append(e_max)
        self.shape_sum_lbl = ttk.Label(f, text="")
        self.shape_sum_lbl.grid(row=0, column=17, padx=4, sticky='w')

        self.hcp_lbl = ttk.Label(f, text="HCP 范围:")
        self.hcp_lbl.grid(row=1, column=0, sticky='w', padx=2)
        self.hcp_min_var = tk.StringVar()
        self.hcp_min_entry = ttk.Entry(f, width=4, textvariable=self.hcp_min_var)
        self.hcp_min_entry.grid(row=1, column=1, padx=2)
        self.hcp_tilde_label = ttk.Label(f, text="~")
        self.hcp_tilde_label.grid(row=1, column=2)
        self.hcp_max_entry = ttk.Entry(f, width=4)
        self.hcp_max_entry.grid(row=1, column=3, padx=2)
        self.hcp_min_entry.bind('<KeyRelease>', lambda ev: self._check_target_rollback())
        self.hcp_min_var.trace_add('write', lambda *_: self._schedule_mini_sync())
        self.hcp_max_entry.bind('<KeyRelease>', lambda ev: self._check_target_rollback())

        ttk.Label(f, text="A/关键张:").grid(row=2, column=0, sticky='w', padx=2)
        self.ace_mode_var = tk.StringVar(value='不限')
        self.ace_mode_combo = ttk.Combobox(f, textvariable=self.ace_mode_var, width=10,
                                            values=['不限', 'A 的数量', '关键张'],
                                            state='readonly')
        self.ace_mode_combo.grid(row=2, column=1, padx=2)
        self.ace_mode_combo.bind('<<ComboboxSelected>>', lambda ev: self._on_ace_mode_change())
        self.ace_entry = ttk.Entry(f, width=4)
        self.ace_entry.grid(row=2, column=2, padx=2)
        self.ace_entry.bind('<KeyRelease>', lambda ev: self._check_target_rollback())
        self.keycard_entry = ttk.Entry(f, width=4)
        self.keycard_entry.grid(row=2, column=3, padx=2)
        self.keycard_entry.bind('<KeyRelease>', lambda ev: self._check_target_rollback())
        self.trump_lbl = ttk.Label(f, text="将牌:")
        self.trump_lbl.grid(row=2, column=4, padx=(6, 2))
        self.trump_suit_var = tk.StringVar(value='♠')
        self.trump_suit_combo = ttk.Combobox(f, textvariable=self.trump_suit_var, width=5,
                                              values=SUITS, state='readonly')
        self.trump_suit_combo.grid(row=2, column=5, padx=2)
        self.trump_suit_combo.bind('<<ComboboxSelected>>', lambda ev: self._mark_dirty())
        self._on_ace_mode_change()

        self.controls_vars = []
        self.controls_widgets = []
        self.controls_row_widgets = []
        lbl_title = ttk.Label(f, text="前两轮控制:")
        lbl_title.grid(row=3, column=0, sticky='w', padx=2, pady=(6, 0))
        self.controls_row_widgets.append(lbl_title)
        for s in range(4):
            lbl_s = tk.Label(f, text=SUITS[s], fg=SUIT_COLORS[s],
                     font=("", 10, "bold"))
            lbl_s.grid(row=3, column=s * 2 + 1, padx=(8, 0), pady=(6, 0), sticky='e')
            self.controls_row_widgets.append(lbl_s)
            var = tk.StringVar(value='不限')
            self.controls_vars.append(var)
            cb = ttk.Combobox(f, textvariable=var, width=5,
                              values=['不限', '有', '无'], state='readonly')
            cb.grid(row=3, column=s * 2 + 2, padx=(0, 4), pady=(6, 0))
            cb.bind('<<ComboboxSelected>>', lambda ev: self._mark_dirty())
            self.controls_widgets.append(cb)
            self.controls_row_widgets.append(cb)

        lbl_hint = ttk.Label(f, text="(A/K 或 单张/缺门)",
                  foreground='#888', font=("", 8, "italic"))
        lbl_hint.grid(
            row=3, column=9, columnspan=8, sticky='w', padx=4, pady=(6, 0))
        self.controls_row_widgets.append(lbl_hint)

    def _controls_to_tuple(self):
        mapping = {'不限': 0, '有': 1, '无': -1}
        return tuple(mapping.get(v.get(), 0) for v in self.controls_vars)

    def _update_shape_sum(self):
        try:
            lo = sum(int(e.get()) for e in self.shape_min_entries)
            hi = sum(int(e.get()) for e in self.shape_max_entries)
            ok = lo <= 13 <= hi
            color = 'green' if ok else 'red'
            self.shape_sum_lbl.config(
                text=f"(张数范围 {lo}~{hi}, 13{' ✓' if ok else ' ✗'})",
                foreground=color)
        except ValueError:
            self.shape_sum_lbl.config(text="(张数范围 ?)", foreground='black')

    def _on_ace_mode_change(self):
        mode = self.ace_mode_var.get()
        is_key = (mode == '关键张')
        is_ace = (mode == 'A 的数量')
        if is_ace:
            self.ace_entry.grid()
        else:
            self.ace_entry.grid_remove()
        if is_key:
            self.keycard_entry.grid()
            self.trump_lbl.grid()
            self.trump_suit_combo.grid()
        else:
            self.keycard_entry.grid_remove()
            self.trump_lbl.grid_remove()
            self.trump_suit_combo.grid_remove()
        self._mark_dirty()
        self._check_target_rollback()

    def _check_target_rollback(self):
        try:
            hcp_lo = int(self.hcp_min_entry.get()) if self.hcp_min_entry.get().strip() else 0
            hcp_hi = int(self.hcp_max_entry.get()) if self.hcp_max_entry.get().strip() else 40
        except ValueError:
            hcp_lo, hcp_hi = 0, 40
        mode = self.ace_mode_var.get()
        ace_target = None
        keycard_target = None
        if mode == 'A 的数量':
            try:
                ace_target = int(self.ace_entry.get())
            except ValueError:
                pass
        elif mode == '关键张':
            try:
                keycard_target = int(self.keycard_entry.get())
            except ValueError:
                pass
        rolled = []
        for i, gw in enumerate(self.group_widgets):
            must_hcp = 0
            must_ace = 0
            must_key = 0
            trump_s = SUITS.index(self.trump_suit_var.get())
            for s in range(4):
                for r in range(len(gw['suit_vars'][s])):
                    if gw['suit_vars'][s][r]['var'].get():
                        c = gw['suit_vars'][s][r]['cid']
                        must_hcp += hcp_of(c)
                        if is_ace(c):
                            must_ace += 1
                            must_key += 1
                        elif rank_of(c) == 1 and s == trump_s:
                            must_key += 1
            over_hcp = must_hcp > hcp_hi
            over_ace = ace_target is not None and must_ace > ace_target
            over_key = keycard_target is not None and must_key > keycard_target
            if over_hcp or over_ace or over_key:
                reasons = []
                if over_hcp:
                    reasons.append(f"HCP={must_hcp}>{hcp_hi}")
                if over_ace:
                    reasons.append(f"A={must_ace}>{ace_target}")
                if over_key:
                    reasons.append(f"关键张={must_key}>{keycard_target}")
                for s in range(4):
                    for r in range(len(gw['suit_vars'][s])):
                        gw['suit_vars'][s][r]['var'].set(False)
                        gw['suit_vars'][s][r]['btn'].config(relief='raised', bd=2,
                                                            bg='SystemButtonFace',
                                                            fg=SUIT_COLORS[s], activebackground='#e0e0e0')
                rolled.append(f"G{i+1}({','.join(reasons)})")
        if rolled:
            messagebox.showwarning("已自动回退", "以下关心组已选大牌超限，已自动取消:\n" + '\n'.join(rolled))
        self._update_group_hcp_labels()

    HONOR_LABELS = ['A', 'K', 'Q', 'J', '10']
    HONOR_RANKS_UI = [0, 1, 2, 3, 4]

    def _build_groups(self):
        self.groups_frame = self._make_collapsible(self.main_inner, " Step 3: 关心大牌组 (每组: 必须包含的大牌 + 不能同时有的大牌) ", row=3)

        for _ in range(1):
            self._add_group()

        bottom_frame = ttk.Frame(self.groups_frame)
        bottom_frame.grid(row=100, column=0, sticky='we', pady=3)
        bottom_frame.columnconfigure(0, weight=1)

        row1 = ttk.Frame(bottom_frame)
        row1.grid(row=0, column=0, sticky='w')
        self.add_group_btn = ttk.Button(row1, text=f"+ 添加一组 (最多{MAX_GROUPS})", command=self._add_group)
        self.add_group_btn.pack(side='left', padx=4)

        ttk.Label(row1, text="样例条数:").pack(side='left', padx=(12, 2))
        self.sample_count_entry = ttk.Entry(row1, width=4)
        self.sample_count_entry.insert(0, str(self.sample_count))
        self.sample_count_entry.pack(side='left', padx=2)
        self.sample_count_entry.bind('<FocusOut>', lambda ev: self._update_sample_count())
        self.sample_count_entry.bind('<Return>', lambda ev: self._update_sample_count())

        ttk.Label(row1, text="未命中任何组的成功率:").pack(side='left', padx=(12, 2))
        self.else_rate_entry = ttk.Entry(row1, width=6)
        self.else_rate_entry.insert(0, "0")
        self.else_rate_entry.pack(side='left', padx=2)
        ttk.Label(row1, text="%").pack(side='left')
        ttk.Button(row1, text="👁 样例", width=6,
                   command=self._show_else_samples).pack(side='left', padx=(8, 0))

        row2 = ttk.Frame(bottom_frame)
        row2.grid(row=1, column=0, sticky='w', pady=(4, 0))
        ttk.Button(row2, text="💾 保存输入", command=self._save_inputs).pack(side='left', padx=2)
        ttk.Button(row2, text="📂 加载输入", command=self._load_inputs).pack(side='left', padx=2)
        ttk.Separator(row2, orient='vertical').pack(side='left', fill='y', padx=10)
        ttk.Button(row2, text="🔀 交叉分组", command=self._preview_cross).pack(side='left', padx=2)
        ttk.Button(row2, text="▶ 计算总成功率", command=self._do_calc).pack(side='left', padx=2)
        ttk.Separator(row2, orient='vertical').pack(side='left', fill='y', padx=10)
        ttk.Button(row2, text="📊 对手张数分布表", command=self._show_opponent_splits).pack(side='left', padx=2)

    def _add_group(self, expand_avoid=False):
        if self.n_groups_ui >= MAX_GROUPS:
            messagebox.showinfo("提示", f"最多 {MAX_GROUPS} 组")
            return
        self.n_groups_ui += 1
        group_frame = ttk.Frame(self.groups_frame)
        group_frame.grid(row=self.n_groups_ui * 2 - 1, column=0, sticky='w', pady=(2, 0))
        group_frame.columnconfigure(2, weight=1)

        gw = {'idx': self.n_groups_ui - 1}

        ttk.Label(group_frame, text=f"G{self.n_groups_ui}", width=3).grid(row=0, column=0, sticky='w')
        ttk.Label(group_frame, text="必须有:", foreground='#15803d', font=("", 9, "bold")).grid(row=0, column=1, sticky='w', padx=(0, 2))

        suit_frame = ttk.Frame(group_frame)
        suit_frame.grid(row=0, column=2, sticky='w')
        suit_vars = self._build_honor_row(suit_frame, self._toggle_honor_btn, '#3b82f6', gw)
        self.hcp_lbls.append(None)

        self.group_hcp_labels.append(ttk.Label(group_frame, text="", width=22, foreground='#555', font=("", 9)))
        self.group_hcp_labels[-1].grid(row=0, column=3, sticky='w', padx=(6, 4))

        ttk.Button(group_frame, text="👁 样例", width=6,
                   command=lambda idx=self.n_groups_ui - 1: self._show_group_samples(idx)).grid(row=0, column=4, sticky='w', padx=(4, 0))

        del_btn = tk.Button(group_frame, text="✕", width=2, relief='flat', bd=1,
                            fg='#b91c1c', font=("", 9, "bold"),
                            command=lambda idx=self.n_groups_ui - 1: self._remove_group(idx))
        del_btn.grid(row=0, column=5, sticky='w', padx=(8, 0))

        avoid_toggle = ttk.Button(group_frame, text="⛔ 不能同时有", width=12,
                                  command=lambda idx=self.n_groups_ui - 1: self._toggle_avoid_row(idx))
        avoid_toggle.grid(row=0, column=6, sticky='w', padx=(6, 0))

        avoid_wrap = ttk.Frame(group_frame)
        avoid_row_lbl = ttk.Label(avoid_wrap, text="", width=3)
        avoid_row_lbl.grid(row=0, column=0, sticky='w')
        ttk.Label(avoid_wrap, text="且不能同时有:", foreground='#b91c1c', font=("", 9, "bold")).grid(row=0, column=1, sticky='w', padx=(0, 2))
        avoid_suit_frame = ttk.Frame(avoid_wrap)
        avoid_suit_frame.grid(row=0, column=2, sticky='w')
        avoid_vars = self._build_honor_row(avoid_suit_frame, self._toggle_avoid_btn, '#ef4444', gw, show_suit_label=False)

        avoid_open = {'val': expand_avoid}
        if expand_avoid:
            avoid_wrap.grid(row=1, column=0, columnspan=7, sticky='w', pady=(1, 0))

        gw.update({
            'frame': group_frame,
            'suit_vars': suit_vars,
            'avoid_vars': avoid_vars,
            'avoid_wrap': avoid_wrap,
            'avoid_toggle': avoid_toggle,
            'avoid_open': avoid_open,
        })
        self.group_widgets.append(gw)
        self._refresh_group_buttons()
        self._update_group_hcp_labels()
        self._update_avoid_toggle_state(self.n_groups_ui - 1)
        self._mark_dirty()
        self._schedule_recalc()

    def _count_avoid(self, idx):
        gw = self.group_widgets[idx]
        n = 0
        for si in range(4):
            for ri in range(len(gw['avoid_vars'][si])):
                if gw['avoid_vars'][si][ri]['var'].get():
                    n += 1
        return n

    def _toggle_avoid_row(self, idx):
        gw = self.group_widgets[idx]
        if gw['avoid_open']['val']:
            if self._count_avoid(idx) > 0:
                return
            gw['avoid_wrap'].grid_remove()
            gw['avoid_open']['val'] = False
        else:
            gw['avoid_wrap'].grid(row=1, column=0, columnspan=7, sticky='w', pady=(1, 0))
            gw['avoid_open']['val'] = True
        self._update_avoid_toggle_state(idx)

    def _update_avoid_toggle_state(self, idx):
        gw = self.group_widgets[idx]
        n = self._count_avoid(idx)
        open_ = gw['avoid_open']['val']
        if open_:
            gw['avoid_toggle'].config(text="⛔ 不能同时有 ▾")
        else:
            if n > 0:
                gw['avoid_toggle'].config(text=f"⛔ 不能同时有 ({n}) 🔒")
            else:
                gw['avoid_toggle'].config(text="⛔ 不能同时有 ▸")

    def _maybe_lock_avoid_row(self, idx):
        gw = self.group_widgets[idx]
        if self._count_avoid(idx) > 0 and not gw['avoid_open']['val']:
            gw['avoid_wrap'].grid(row=1, column=0, columnspan=7, sticky='w', pady=(1, 0))
            gw['avoid_open']['val'] = True
        self._update_avoid_toggle_state(idx)

    def _remove_group(self, idx):
        if self.n_groups_ui <= 1:
            messagebox.showinfo("提示", "至少保留一组")
            return
        old_n = self.n_groups_ui
        new_n = old_n - 1
        gw = self.group_widgets.pop(idx)
        gw['frame'].destroy()
        self.group_hcp_labels.pop(idx)
        self.hcp_lbls.pop(idx)
        self.n_groups_ui -= 1
        self._renumber_groups()
        self._adjust_merge_rules_for_group_delete(idx, old_n, new_n)
        self._mark_dirty()
        self._schedule_recalc()

    def _adjust_merge_rules_for_group_delete(self, deleted_idx, old_n, new_n):
        for rule in self.merge_rules:
            expr_var = rule.get('expr_var')
            if not expr_var:
                continue
            text = expr_var.get().strip()
            if not text:
                continue
            try:
                ast = _parse_expr_to_ast(text, old_n)
                adjusted = _adjust_ast_for_delete(ast, deleted_idx, new_n)
                new_expr = _ast_to_expr(adjusted)
                expr_var.set(new_expr)
            except Exception:
                pass

    def _renumber_groups(self):
        for i, gw in enumerate(self.group_widgets):
            gw['idx'] = i
            gw['frame'].grid(row=i * 2 + 1, column=0, sticky='w', pady=(2, 0))
            for c in gw['frame'].winfo_children():
                if isinstance(c, ttk.Label):
                    txt = c.cget('text')
                    if txt.startswith('G') and len(txt) > 1 and txt[1:].isdigit():
                        c.config(text=f"G{i+1}")
                elif isinstance(c, ttk.Button):
                    try:
                        t = c.cget('text')
                    except Exception:
                        continue
                    if t == "👁 样例":
                        c.config(command=lambda idx=i: self._show_group_samples(idx))
                    elif t.startswith("⛔"):
                        c.config(command=lambda idx=i: self._toggle_avoid_row(idx))
                elif isinstance(c, tk.Button):
                    try:
                        t = c.cget('text')
                    except Exception:
                        continue
                    if t == "✕":
                        c.config(command=lambda idx=i: self._remove_group(idx))

    def _build_honor_row(self, parent, toggle_fn, active_color, gw, show_suit_label=True):
        suit_vars = []
        for s in range(4):
            suit_col = ttk.Frame(parent)
            suit_col.pack(side='left', padx=(3 if s > 0 else 0, 0))
            if show_suit_label:
                ttk.Label(suit_col, text=SUITS[s], foreground=SUIT_COLORS[s],
                          font=("", 11, "bold")).pack()
            rank_row = ttk.Frame(suit_col)
            rank_row.pack()
            rank_btns = []
            for ri in self.HONOR_RANKS_UI:
                v = tk.BooleanVar(value=False)
                lbl = self.HONOR_LABELS[ri]
                cid = card_id(s, ri)
                is_excl = cid in self.excluded
                btn = tk.Button(rank_row, text=lbl, width=2, height=1,
                                font=("", 11, "bold"),
                                fg='#999' if is_excl else SUIT_COLORS[s],
                                relief='raised', bd=2,
                                state='disabled' if is_excl else 'normal',
                                command=lambda sv=suit_vars, si=s, rii=ri, tc=active_color, gw_ref=gw: toggle_fn(sv, si, rii, tc, gw_ref))
                btn.pack(side='left')
                rank_btns.append({'var': v, 'btn': btn, 'rank': ri, 'cid': cid})
            suit_vars.append(rank_btns)
        return suit_vars

    def _toggle_honor_btn(self, suit_vars, si, ri, active_color='#3b82f6', gw=None):
        entry = suit_vars[si][ri]
        if entry['cid'] in self.excluded:
            return
        group_idx = gw['idx'] if gw is not None else -1
        new_val = not entry['var'].get()
        if new_val and group_idx >= 0:
            avoid_entry = gw['avoid_vars'][si][ri]
            if avoid_entry['var'].get():
                avoid_entry['var'].set(False)
                avoid_entry['btn'].config(relief='raised', bd=2, bg='SystemButtonFace',
                                          fg=SUIT_COLORS[si], activebackground='#e0e0e0')

            try:
                hcp_hi = int(self.hcp_max_entry.get()) if self.hcp_max_entry.get().strip() else 40
            except ValueError:
                hcp_hi = 40
            ace_target = None
            keycard_target = None
            mode = self.ace_mode_var.get()
            if mode == 'A 的数量':
                try:
                    ace_target = int(self.ace_entry.get())
                except ValueError:
                    pass
            elif mode == '关键张':
                try:
                    keycard_target = int(self.keycard_entry.get())
                except ValueError:
                    pass
            must_hcp = 0
            must_ace = 0
            must_key = 0
            trump_s = SUITS.index(self.trump_suit_var.get())
            for s in range(4):
                for r in range(len(gw['suit_vars'][s])):
                    if gw['suit_vars'][s][r]['var'].get():
                        c = gw['suit_vars'][s][r]['cid']
                        must_hcp += hcp_of(c)
                        if is_ace(c):
                            must_ace += 1
                            must_key += 1
                        elif rank_of(c) == 1 and s == trump_s:
                            must_key += 1
            new_hcp = must_hcp + hcp_of(entry['cid'])
            new_ace = must_ace + (1 if is_ace(entry['cid']) else 0)
            new_key = must_key
            if is_ace(entry['cid']):
                new_key += 1
            elif rank_of(entry['cid']) == 1 and SUITS.index(self.trump_suit_var.get()) == suit_of(entry['cid']):
                new_key += 1
            if new_hcp > hcp_hi:
                messagebox.showwarning("超限", f"该组已选 HCP={must_hcp}，加上这张后 HCP={new_hcp}，超过上限 {hcp_hi}")
                return
            if ace_target is not None and new_ace > ace_target:
                messagebox.showwarning("超限", f"该组已选 A={must_ace}，加上这张后 A={new_ace}，超过目标 {ace_target}")
                return
            if keycard_target is not None and new_key > keycard_target:
                messagebox.showwarning("超限", f"该组已选关键张={must_key}，加上这张后关键张={new_key}，超过目标 {keycard_target}")
                return
        entry['var'].set(new_val)
        btn = entry['btn']
        if new_val:
            btn.config(relief='sunken', bd=2, bg=active_color, fg='white', activebackground='#2563eb')
        else:
            btn.config(relief='raised', bd=2, bg='SystemButtonFace',
                       fg=SUIT_COLORS[si], activebackground='#e0e0e0')
        self._update_group_hcp_labels()
        self._mark_dirty()
        self._schedule_recalc()

    def _toggle_avoid_btn(self, suit_vars, si, ri, active_color='#ef4444', gw=None):
        entry = suit_vars[si][ri]
        if entry['cid'] in self.excluded:
            return
        group_idx = gw['idx'] if gw is not None else -1
        new_val = not entry['var'].get()
        if new_val and group_idx >= 0:
            must_entry = gw['suit_vars'][si][ri]
            if must_entry['var'].get():
                must_entry['var'].set(False)
                must_entry['btn'].config(relief='raised', bd=2, bg='SystemButtonFace',
                                         fg=SUIT_COLORS[si], activebackground='#e0e0e0')
        entry['var'].set(new_val)
        btn = entry['btn']
        if new_val:
            btn.config(relief='sunken', bd=2, bg=active_color, fg='white', activebackground='#dc2626')
        else:
            btn.config(relief='raised', bd=2, bg='SystemButtonFace',
                       fg=SUIT_COLORS[si], activebackground='#e0e0e0')
        self._update_group_hcp_labels()
        if group_idx >= 0:
            self._maybe_lock_avoid_row(group_idx)
        self._mark_dirty()
        self._schedule_recalc()

    def _refresh_group_buttons(self):
        for gw in self.group_widgets:
            for row, active_color in ((gw['suit_vars'], '#3b82f6'), (gw['avoid_vars'], '#ef4444')):
                for si in range(4):
                    for ri in range(len(row[si])):
                        entry = row[si][ri]
                        cid = entry['cid']
                        btn = entry['btn']
                        if cid in self.excluded:
                            if entry['var'].get():
                                entry['var'].set(False)
                            btn.config(state='disabled', relief='flat',
                                       bg='#e0e0e0', fg='#aaaaaa', bd=1)
                        elif entry['var'].get():
                            btn.config(state='normal', relief='sunken', bd=2,
                                       bg=active_color, fg='white')
                        else:
                            btn.config(state='normal', relief='raised',
                                       bg='SystemButtonFace', fg=SUIT_COLORS[si], bd=2)
        self._update_group_hcp_labels()

    def _update_group_hcp_labels(self):
        try:
            hcp_lo = int(self.hcp_min_entry.get()) if self.hcp_min_entry.get().strip() else 0
            hcp_hi = int(self.hcp_max_entry.get()) if self.hcp_max_entry.get().strip() else 40
        except ValueError:
            hcp_lo, hcp_hi = 0, 40
        ace_target = None
        keycard_target = None
        mode = self.ace_mode_var.get()
        if mode == 'A 的数量':
            try:
                ace_target = int(self.ace_entry.get())
            except ValueError:
                pass
        elif mode == '关键张':
            try:
                keycard_target = int(self.keycard_entry.get())
            except ValueError:
                pass
        shape_min_v = [0] * 4
        shape_max_v = [13] * 4
        shape_valid = True
        try:
            for s in range(4):
                mn = self.shape_min_entries[s].get().strip()
                mx = self.shape_max_entries[s].get().strip()
                shape_min_v[s] = int(mn) if mn else 0
                shape_max_v[s] = int(mx) if mx else 13
        except ValueError:
            shape_valid = False

        trump_s = SUITS.index(self.trump_suit_var.get())

        for i, gw in enumerate(self.group_widgets):
            if i >= len(self.group_hcp_labels):
                break
            must_hcp = 0
            must_ace = 0
            must_key = 0
            must_cards = set()
            suit_counts = [0] * 4
            for si in range(4):
                for ri in range(len(gw['suit_vars'][si])):
                    if gw['suit_vars'][si][ri]['var'].get():
                        cid = gw['suit_vars'][si][ri]['cid']
                        must_cards.add(cid)
                        must_hcp += hcp_of(cid)
                        suit_counts[si] += 1
                        if is_ace(cid):
                            must_ace += 1
                            must_key += 1
                        elif rank_of(cid) == 1 and si == trump_s:
                            must_key += 1
            avoid_cards = set()
            for si in range(4):
                for ri in range(len(gw['avoid_vars'][si])):
                    if gw['avoid_vars'][si][ri]['var'].get():
                        avoid_cards.add(gw['avoid_vars'][si][ri]['cid'])

            avail_pool = []
            avail_hcp = 0
            avail_ace = 0
            avail_key = 0
            for s in range(4):
                for r in HONOR_RANKS:
                    cid = card_id(s, r)
                    if cid in self.excluded or cid in must_cards or cid in avoid_cards:
                        continue
                    avail_pool.append(cid)
                    avail_hcp += hcp_of(cid)
                    if is_ace(cid):
                        avail_ace += 1
                        avail_key += 1
                    elif rank_of(cid) == 1 and s == trump_s:
                        avail_key += 1

            suit_errs = []
            if shape_valid:
                for s in range(4):
                    if suit_counts[s] > shape_max_v[s]:
                        suit_errs.append(f"{SUITS[s]}需≤{shape_max_v[s]}")

            lbl = self.group_hcp_labels[i]
            parts = [f"已选HCP={must_hcp}"]
            diff_hi = hcp_hi - must_hcp
            if diff_hi >= 0:
                parts.append(f"可选HCP≤{diff_hi}")
            if ace_target is not None:
                parts.append(f"A: {must_ace}/{ace_target}")
            if keycard_target is not None:
                parts.append(f"关键张: {must_key}/{keycard_target}")
            color = '#555'
            if must_hcp > hcp_hi:
                color = '#b91c1c'
                parts.append("HCP超限!")
            elif suit_errs:
                color = '#b91c1c'
                parts.append("花色超限:" + ','.join(suit_errs))
            elif must_hcp >= hcp_lo and must_hcp <= hcp_hi:
                color = '#15803d'
            lbl.config(text=' '.join(parts), foreground=color)

    def _update_sample_count(self):
        try:
            n = int(self.sample_count_entry.get())
            if n < 1:
                n = 1
            elif n > 200:
                n = 200
        except ValueError:
            n = 10
        self.sample_count = n
        self.sample_count_entry.delete(0, 'end')
        self.sample_count_entry.insert(0, str(n))
        self._mark_dirty()

    def _validate_and_enumerate(self):
        if len(self.excluded) != 13:
            messagebox.showwarning("提示", "请先在 Step 1 排除 13 张牌")
            return None
        is_mini = (self.bridge_type_var.get() == 'mini')
        try:
            shape_min_v = [int(e.get()) for e in self.shape_min_entries]
            shape_max_v = [int(e.get()) for e in self.shape_max_entries]
            hcp_lo = int(self.hcp_min_entry.get())
            hcp_hi = int(self.hcp_max_entry.get())
            if is_mini:
                if any(m != M for m, M in zip(shape_min_v, shape_max_v)):
                    raise ValueError
                shape_sum = sum(shape_min_v)
                if shape_sum != 13:
                    raise ValueError
                if hcp_lo != hcp_hi:
                    raise ValueError
            else:
                if sum(shape_min_v) > 13 or sum(shape_max_v) < 13:
                    raise ValueError
        except ValueError:
            if is_mini:
                messagebox.showwarning("提示", "迷你桥牌：牌型需精确值且和=13，HCP需精确值")
            else:
                messagebox.showwarning("提示", "定约桥牌：牌型范围需覆盖13张，HCP需填写")
            return None

        mode = self.ace_mode_var.get()
        ace_min, ace_max = 0, 4
        keycard_min, keycard_max = 0, 4
        trump_suit = -1
        if mode == 'A 的数量':
            try:
                v = int(self.ace_entry.get())
                ace_min = ace_max = v
            except ValueError:
                pass
        elif mode == '关键张':
            try:
                v = int(self.keycard_entry.get())
                keycard_min = keycard_max = v
                trump_suit = SUITS.index(self.trump_suit_var.get())
            except ValueError:
                pass

        controls = self._controls_to_tuple()

        results = enumerate_all(
            self.excluded, shape_min_v, shape_max_v,
            hcp_lo, hcp_hi,
            ace_min, ace_max,
            keycard_min, keycard_max,
            trump_suit,
            controls,
        )
        return results

    def _render_samples(self, title, matched, total_w, total_B, hit_union, extra_text="",
                        mask_for_step4=None, n_vars=None):
        if not matched:
            messagebox.showinfo("样例", "没有满足条件的大牌组合")
            return

        merged = {}
        for cards_fs, w in matched:
            key_cards = set()
            for cid in cards_fs:
                if rank_of(cid) == TEN_RANK and cid not in hit_union:
                    continue
                key_cards.add(cid)
            key = frozenset(key_cards)
            entry = merged.setdefault(key, {'weight': 0, 'first_cards': cards_fs})
            entry['weight'] += w

        topN = sorted(merged.items(), key=lambda kv: -kv[1]['weight'])[:self.sample_count]
        my_shape_lo = [int(e.get()) for e in self.shape_min_entries]
        my_shape_hi = [int(e.get()) for e in self.shape_max_entries]
        is_step4 = mask_for_step4 is not None
        is_complete = len(merged) <= self.sample_count

        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry("")
        extra_cols = 4 if is_step4 else 0
        win.minsize(800 + 100 * extra_cols, 400)

        row_f = ttk.Frame(win)
        row_f.pack(fill='both', expand=True, padx=20, pady=20)

        pr = (total_w / total_B * 100) if total_B else 0
        header = f"共 {len(merged):,}({len(matched):,}) 种组合  " \
                 f"权重 {total_w:,}  在 |B|={total_B:,} 中占 {pr:.4f}%"
        if extra_text:
            header += "   " + extra_text
        ttk.Label(row_f, text=header, font=("", 16, "bold"), foreground='#064').grid(
            row=0, column=0, columnspan=5 + extra_cols, sticky='w', pady=(0, 12))

        show_rate_cols = is_step4 and is_complete
        if is_step4 and not is_complete:
            ttk.Label(row_f,
                      text=f"⚠ 仅展示 top {self.sample_count}（共 {len(merged):,} 种），未覆盖全部组合，无法分别填写成功率",
                      foreground='#c00', font=("", 11, "bold")).grid(
                row=1, column=0, columnspan=5 + extra_cols, sticky='w', pady=(0, 6))

        header_row = 2 if (is_step4 and not is_complete) else 1

        ttk.Label(row_f, text="牌型:", font=("", 14, "bold")).grid(row=header_row, column=0, padx=8, sticky='w')
        for s in range(4):
            if my_shape_lo[s] == my_shape_hi[s]:
                txt = f"{SUITS[s]}{my_shape_lo[s]}"
            else:
                txt = f"{SUITS[s]}{my_shape_lo[s]}~{my_shape_hi[s]}"
            tk.Label(row_f, text=txt, fg=SUIT_COLORS[s],
                     font=("", 18, "bold")).grid(row=header_row, column=s + 1, padx=8, sticky='')
        if show_rate_cols:
            ttk.Label(row_f, text="权重", font=("", 12, "bold")).grid(row=header_row, column=5, padx=8, sticky='')
            ttk.Label(row_f, text="成功率 %", font=("", 12, "bold")).grid(row=header_row, column=6, padx=8, sticky='')
            ttk.Label(row_f, text="", width=2).grid(row=header_row, column=7)
            ttk.Label(row_f, text="占比", font=("", 12, "bold")).grid(row=header_row, column=8, padx=8, sticky='')

        rate_vars = []
        saved_map = self.sample_rates.get(mask_for_step4, {}) if is_step4 else {}
        for idx, (key_fs, entry) in enumerate(topN):
            w_sum = entry['weight']
            cards_fs = entry['first_cards']
            sample_row = header_row + 1 + idx
            ttk.Label(row_f, text=str(idx + 1), width=3, font=("", 14)).grid(row=sample_row, column=0, padx=4, sticky='w')
            for s in range(4):
                suit_count = sum(1 for c in cards_fs if suit_of(c) == s)
                text = format_suit_display(cards_fs, s, suit_count, hit_union)
                tk.Label(row_f, text=text, fg=SUIT_COLORS[s], font=("Consolas", 26, "bold")).grid(
                    row=sample_row, column=s + 1, padx=8, pady=6, sticky='')
            if show_rate_cols:
                ttk.Label(row_f, text=f"{w_sum:,}", font=("", 12)).grid(row=sample_row, column=5, padx=8, sticky='')
                ckey = ','.join(sorted(card_text(c) for c in cards_fs))
                default_rate = saved_map.get(ckey, '100')
                rv = tk.StringVar(value=default_rate)
                rate_vars.append((rv, cards_fs))
                e = ttk.Entry(row_f, textvariable=rv, width=8)
                e.grid(row=sample_row, column=6, padx=8, sticky='')
                row_pct = w_sum / total_w * 100 if total_w else 0
                own_suits = _suit_counts(cards_fs)

                def _open_calc(_rv=rv, _w=w_sum, _tw=total_w, _tb=total_B, _pct=row_pct, _suits=own_suits):
                    calc_win = tk.Toplevel(win)
                    calc_win.title("公式计算器")
                    calc_win.transient(win)
                    calc_win.grab_set()
                    calc_win.geometry("720x400")
                    vars_hint = (
                        f"通用变量:  w={_w}  tw={_tw}  tb={_tb}  pct(%)={_pct:.4f}\n"
                        f"我方花色:  s_spades={_suits[0]}  s_hearts={_suits[1]}  "
                        f"s_diamonds={_suits[2]}  s_clubs={_suits[3]}\n"
                        f"对手在外:  so_spades={13-_suits[0]}  so_hearts={13-_suits[1]}  "
                        f"so_diamonds={13-_suits[2]}  so_clubs={13-_suits[3]}\n"
                        f"分布函数(双边合并):  exact_dist(s_out, a)  not_worse(s_out, a)\n"
                        f"  例: exact_dist(6,3)≈35.53% (3-3), exact_dist(6,2)≈48.45% (2-4/4-2)\n"
                        f"      not_worse(6,2)≈83.98% (cum 2-4+3-3, 至少像2-4一样平均)\n"
                        f"常用函数: sqrt, log, comb, fact, abs, min, max, sum, pi, e\n"
            f"独立事件: exact_k(m, n, [p1,p2,...]) 恰好 n 个发生\n"
            f"          cum_k(m, n, [p1,p2,...])  至少 n 个发生\n"
                        f"独立事件: exact_k(m, n, [p1,p2,...]) 恰好 n 个发生\n"
                        f"          cum_k(m, n, [p1,p2,...])  至少 n 个发生\n"
                        f"结果应为 [0,1]，自动 ×100 填入成功率"
                    )
                    btn_bar = ttk.Frame(calc_win)
                    btn_bar.pack(side='bottom', fill='x', padx=14, pady=(6, 14))
                    status_lbl = ttk.Label(calc_win, text="", foreground='#c00', font=("", 11))
                    status_lbl.pack(side='bottom', fill='x', padx=14, pady=(0, 4))
                    ttk.Label(calc_win, text=vars_hint, justify='left',
                              foreground='#555').pack(side='top', fill='x', padx=14, pady=(12, 6))
                    ttk.Label(calc_win, text="公式 (回车换行, Ctrl+Enter 提交):", font=("", 11, "bold")).pack(side='top', anchor='w', padx=14)
                    text_frame = ttk.Frame(calc_win)
                    text_frame.pack(fill='both', expand=True, padx=14, pady=(0, 4))
                    text_widget = tk.Text(text_frame, height=8, font=("Consolas", 13),
                                          wrap='none', undo=True)
                    text_widget.pack(side='left', fill='both', expand=True)
                    text_vsb = ttk.Scrollbar(text_frame, orient='vertical', command=text_widget.yview)
                    text_vsb.pack(side='right', fill='y')
                    text_widget.configure(yscrollcommand=text_vsb.set)
                    text_widget.focus_set()

                    def _build_vmap():
                        return {
                            'w': _w, 'weight': _w,
                            'tw': _tw, 'total_weight': _tw,
                            'tb': _tb, 'total_samples': _tb,
                            'pct': _pct,
                            'W': _tw, 'B': _tb,
                            's_spades': _suits[0], 's_hearts': _suits[1],
                            's_diamonds': _suits[2], 's_clubs': _suits[3],
                            'so_spades': 13 - _suits[0], 'so_hearts': 13 - _suits[1],
                            'so_diamonds': 13 - _suits[2], 'so_clubs': 13 - _suits[3],
                            'exact_dist': exact_dist, 'not_worse': not_worse,
                            'exact_k': exact_k, 'cum_k': cum_k,
                        }

                    def _get_expr():
                        raw = text_widget.get('1.0', 'end').strip()
                        if '\n' in raw:
                            return '(' + raw + ')'
                        return raw

                    def _do_eval(show_close=False):
                        expr = _get_expr()
                        try:
                            raw = _safe_eval_expr(expr, _build_vmap())
                        except Exception as ex:
                            status_lbl.config(text=f"❌ 计算失败: {ex}", foreground='#c00')
                            return
                        f01 = float(raw)
                        if f01 < 0:
                            f01 = 0.0
                        elif f01 > 1:
                            f01 = 1.0
                        pct_val = f01 * 100
                        _rv.set(f"{pct_val:.4f}")
                        status_lbl.config(
                            text=f"✓ [0,1] = {f01:.6f}   → 百分比 = {pct_val:.4f}%",
                            foreground='#064')
                        if show_close:
                            calc_win.after(400, calc_win.destroy)

                    def do_calc(_rv2=_rv):
                        _do_eval(show_close=False)

                    def do_calc_close(_rv2=_rv):
                        expr = _get_expr()
                        try:
                            raw = _safe_eval_expr(expr, _build_vmap())
                        except Exception as ex:
                            status_lbl.config(text=f"❌ 计算失败: {ex}", foreground='#c00')
                            return
                        f01 = float(raw)
                        if f01 < 0:
                            f01 = 0.0
                        elif f01 > 1:
                            f01 = 1.0
                        _rv.set(f"{f01 * 100:.4f}")
                        calc_win.destroy()

                    def _on_ctrl_return(_e):
                        do_calc_close()
                        return 'break'

                    text_widget.bind('<Control-Return>', _on_ctrl_return)
                    ttk.Button(btn_bar, text="计算并填入", command=do_calc_close).pack(side='right')
                    ttk.Button(btn_bar, text="预览", command=do_calc).pack(side='right', padx=6)

                ttk.Button(row_f, text="🧮", width=3, command=_open_calc).grid(
                    row=sample_row, column=7, padx=2, sticky='')
                ttk.Label(row_f, text=f"{row_pct:.2f}%", font=("", 12), foreground='#555').grid(
                    row=sample_row, column=8, padx=8, sticky='')

        bottom_row = header_row + 1 + len(topN)
        excluded_by_suit = []
        for s in range(4):
            cards = sorted([cid for cid in self.excluded if suit_of(cid) == s], key=lambda c: rank_of(c))
            excluded_by_suit.append(cards)

        sep_row = bottom_row
        ttk.Separator(row_f, orient='horizontal').grid(
            row=sep_row, column=0, columnspan=5 + extra_cols, sticky='ew', pady=(12, 8))

        my_row = sep_row + 1
        ttk.Label(row_f, text="我方:", font=("", 14, "bold")).grid(
            row=my_row, column=0, padx=8, sticky='w')
        for s in range(4):
            text = ' '.join(RANK_LABELS[rank_of(cid)] for cid in excluded_by_suit[s]) if excluded_by_suit[s] else '—'
            tk.Label(row_f, text=text, fg=SUIT_COLORS[s], font=("Consolas", 20, "bold")).grid(
                row=my_row, column=s + 1, padx=8, sticky='')

        btns_row = my_row + 1
        if show_rate_cols:
            result_lbl = ttk.Label(row_f, text="", font=("", 13, "bold"), foreground='#064')
            result_lbl.grid(row=btns_row, column=0, columnspan=6, sticky='w', padx=8, pady=(12, 0))

            def calc_and_write():
                nonlocal total_w
                twr = 0.0
                new_map = {}
                for i, ((_key, entry), (rv, cards_fs)) in enumerate(zip(topN, rate_vars)):
                    w_sum = entry['weight']
                    try:
                        r = float(rv.get())
                    except ValueError:
                        messagebox.showerror("错误", f"第 {i + 1} 行成功率不是有效数字")
                        return
                    twr += w_sum * r
                    ckey = ','.join(sorted(card_text(c) for c in cards_fs))
                    new_map[ckey] = rv.get().strip()
                if total_w <= 0:
                    messagebox.showwarning("提示", "权重和为 0")
                    return
                self.sample_rates[mask_for_step4] = new_map
                avg = twr / total_w
                target_rate_str = f"{avg:.4f}"
                ok, created = self._write_mask_rate_into_rule(mask_for_step4, target_rate_str, n_vars)
                if ok:
                    verb = "新建" if created else "替换"
                    result_lbl.config(text=f"✓ 加权平均 = {avg:.4f}%  已{verb}右侧规则 + 已保存样例成功率")
                    self._step4_refresh()
                    self._mark_dirty()
                else:
                    result_lbl.config(text=f"⚠ 加权平均 = {avg:.4f}%  （写入失败）",
                                      foreground='#b45309')

            ttk.Button(row_f, text="✓ 计算加权平均并写入右侧",
                       command=calc_and_write).grid(row=btns_row, column=6, columnspan=2, sticky='e', padx=8, pady=(12, 0))

        ttk.Button(row_f, text="关闭", command=win.destroy).grid(row=btns_row + (1 if show_rate_cols else 0), column=0, columnspan=5 + extra_cols, pady=8)

    def _show_group_samples(self, idx):
        results = self._validate_and_enumerate()
        if results is None:
            return

        gw = self.group_widgets[idx]
        must_have = set()
        for si in range(4):
            for ri in range(len(gw['suit_vars'][si])):
                if gw['suit_vars'][si][ri]['var'].get():
                    must_have.add(gw['suit_vars'][si][ri]['cid'])
        avoid = set()
        for si in range(4):
            for ri in range(len(gw['avoid_vars'][si])):
                if gw['avoid_vars'][si][ri]['var'].get():
                    avoid.add(gw['avoid_vars'][si][ri]['cid'])

        matched = []
        total_w = 0
        for cards_fs, w in results:
            if must_have and not must_have.issubset(cards_fs):
                continue
            if avoid and (avoid & cards_fs):
                continue
            matched.append((cards_fs, w))
            total_w += w

        must_hcp = sum(hcp_of(c) for c in must_have)
        total_B = sum(w for _, w in results)
        hit_union = frozenset(must_have | avoid)
        self._render_samples(f"G{idx+1} 大牌样例", matched, total_w, total_B, hit_union,
                             extra_text=f"must HCP={must_hcp}")

    def _show_else_samples(self):
        results = self._validate_and_enumerate()
        if results is None:
            return

        group_constraints = []
        for gw in self.group_widgets:
            mh = set()
            for si in range(4):
                for ri in range(len(gw['suit_vars'][si])):
                    if gw['suit_vars'][si][ri]['var'].get():
                        mh.add(gw['suit_vars'][si][ri]['cid'])
            av = set()
            for si in range(4):
                for ri in range(len(gw['avoid_vars'][si])):
                    if gw['avoid_vars'][si][ri]['var'].get():
                        av.add(gw['avoid_vars'][si][ri]['cid'])
            if mh or av:
                group_constraints.append((frozenset(mh), frozenset(av)))

        matched = []
        total_w = 0
        for cards_fs, w in results:
            hit_any = False
            for mh, av in group_constraints:
                if mh.issubset(cards_fs) and (av & cards_fs) == frozenset():
                    hit_any = True
                    break
            if not hit_any:
                matched.append((cards_fs, w))
                total_w += w

        total_B = sum(w for _, w in results)
        all_hit = frozenset()
        for mh, av in group_constraints:
            all_hit |= mh | av
        self._render_samples("未命中任何组 — 大牌样例", matched, total_w, total_B, all_hit,
                             extra_text=f"(一个关心组都没命中)")

    # ── 动作 & 结果 ──
    def _show_copy_toast(self, preview=""):
        msg = "✓ 已复制到剪贴板"
        if preview:
            p = str(preview).replace('\n', ' ')
            if len(p) > 40:
                p = p[:40] + "…"
            msg += f"  →  {p}"
        toast = tk.Toplevel(self.root)
        toast.overrideredirect(True)
        toast.attributes('-topmost', True)
        tk.Label(toast, text=msg, bg='#2d3748', fg='white', font=("", 10),
                 padx=14, pady=8, bd=0).pack()
        toast.update_idletasks()
        pw = toast.winfo_width()
        ph = toast.winfo_height()
        self.root.update_idletasks()
        rx = self.root.winfo_rootx()
        ry = self.root.winfo_rooty()
        rw = self.root.winfo_width()
        rh = self.root.winfo_height()
        x = rx + rw - pw - 20
        y = ry + rh - ph - 50
        toast.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        toast.after(1500, toast.destroy)

    def _bind_copy(self, widget):
        def _do_copy(_evt=None):
            text = widget.cget('text') if hasattr(widget, 'cget') else ''
            if not text and hasattr(widget, 'get'):
                text = widget.get()
            text = str(text).strip()
            if not text:
                return
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
            self._show_copy_toast(text)
        widget.bind('<Double-Button-1>', _do_copy)
        widget.bind('<Button-3>', _do_copy)

    def _bind_tooltip(self, widget, text):
        tip_win = {'w': None}

        def enter(ev):
            if tip_win['w'] is not None:
                return
            tip_win['w'] = tw = tk.Toplevel(widget)
            tw.wm_overrideredirect(True)
            tw.wm_geometry(f"+{ev.x_root + 12}+{ev.y_root + 12}")
            tk.Label(tw, text=text, background='#ffffe0', relief='solid',
                     borderwidth=1, padx=4, pady=2, font=("", 9)).pack()

        def leave(_ev):
            if tip_win['w'] is not None:
                tip_win['w'].destroy()
                tip_win['w'] = None

        widget.bind('<Enter>', enter)
        widget.bind('<Leave>', leave)

    @staticmethod
    def _compress_hit_indices(hit):
        sorted_indices = sorted(hit)
        if not sorted_indices:
            return "(无)"
        parts = []
        start = prev = sorted_indices[0]
        for i in sorted_indices[1:]:
            if i == prev + 1:
                prev = i
            else:
                parts.append(f"{start + 1}-{prev + 1}" if start != prev else f"{start + 1}")
                start = prev = i
        parts.append(f"{start + 1}-{prev + 1}" if start != prev else f"{start + 1}")
        return ','.join(parts)

    def _build_step4_rate(self):
        outer = self._make_collapsible(self.main_inner, " Step 4: 填写成功率 — 左栏选mask → 自动生成最简式，或右栏直接写表达式 ", row=4)
        outer.columnconfigure(0, weight=0, minsize=300)
        outer.columnconfigure(1, weight=1, minsize=600)

        left_wrap = ttk.LabelFrame(outer, text="未覆盖原子事件 (可多选)", padding=4)
        left_wrap.grid(row=0, column=0, sticky='nsew', padx=(0, 4))
        left_canvas = tk.Canvas(left_wrap, highlightthickness=0, borderwidth=0)
        left_vsb = ttk.Scrollbar(left_wrap, orient='vertical', command=left_canvas.yview)
        left_canvas.configure(yscrollcommand=left_vsb.set)
        left_canvas.pack(side='left', fill='both', expand=True)
        left_vsb.pack(side='right', fill='y')
        self.step4_left = ttk.Frame(left_canvas)
        left_canvas.create_window((0, 0), window=self.step4_left, anchor='nw')

        def _on_left_configure(ev):
            left_canvas.configure(scrollregion=(0, 0, ev.width, ev.height))

        def _on_left_canvas_configure(ev):
            left_canvas.itemconfigure(left_canvas.find_withtag('all')[0], width=ev.width)
            left_canvas.configure(scrollregion=left_canvas.bbox('all'))

        self.step4_left.bind('<Configure>', _on_left_configure)
        left_canvas.bind('<Configure>', _on_left_canvas_configure)
        self._step4_left_canvas = left_canvas

        def _bind_wheel(canv, frame):
            def _on_wheel(ev):
                canv.yview_scroll(int(-ev.delta / 120), 'units')
            canv.bind('<Enter>', lambda e: canv.bind_all('<MouseWheel>', _on_wheel))
            canv.bind('<Leave>', lambda e: canv.unbind_all('<MouseWheel>'))
            frame.bind('<Enter>', lambda e: canv.bind_all('<MouseWheel>', _on_wheel))
            frame.bind('<Leave>', lambda e: canv.unbind_all('<MouseWheel>'))
            canv.bind('<MouseWheel>', _on_wheel)
            frame.bind('<MouseWheel>', _on_wheel)

        _bind_wheel(left_canvas, self.step4_left)
        self._step4_left_widgets = []

        right_wrap = ttk.LabelFrame(outer, text="合并规则 (表达式 + 成功率)", padding=4)
        right_wrap.grid(row=0, column=1, sticky='nsew', padx=(4, 0))
        self.step4_right = ttk.Frame(right_wrap)
        self.step4_right.pack(fill='both', expand=True)

        bottom = ttk.Frame(outer)
        bottom.grid(row=1, column=0, columnspan=2, sticky='we', pady=(6, 0))
        ttk.Button(bottom, text="🔁 生成最简式 (从左侧勾选)", width=24,
                   command=self._step4_simplify_checked).pack(side='left', padx=(0, 4))
        ttk.Button(bottom, text="+ 添加空规则", width=12,
                   command=self._add_merge_rule_row_and_render).pack(side='left', padx=4)
        ttk.Button(bottom, text="⟲ 刷新覆盖状态", width=14,
                   command=self._step4_refresh).pack(side='left', padx=4)
        self.step4_total_lbl = ttk.Label(bottom, text="★ 加权总成功率 = 待计算",
                                         font=("", 11, "bold"), foreground='#006')
        self.step4_total_lbl.pack(side='left', padx=(16, 4))

    def _collect_inputs(self):
        groups_data = []
        for gw in self.group_widgets:
            must = []
            avoid = []
            for si in range(4):
                for ri in range(len(gw['suit_vars'][si])):
                    if gw['suit_vars'][si][ri]['var'].get():
                        must.append(card_text(gw['suit_vars'][si][ri]['cid']))
                for ri in range(len(gw['avoid_vars'][si])):
                    if gw['avoid_vars'][si][ri]['var'].get():
                        avoid.append(card_text(gw['avoid_vars'][si][ri]['cid']))
            groups_data.append({
                'must': sorted(must),
                'avoid': sorted(avoid),
            })
        atomic_rates = {}
        if self.atomic_entries:
            for ae in self.atomic_entries:
                txt = ae['entry'].get().strip()
                if txt:
                    atomic_rates[ae['mask']] = txt
        merge_rules_data = []
        for rule in self.merge_rules:
            expr = rule.get('expr_var')
            rate = rule.get('rate_var')
            merge_rules_data.append({
                'expr': expr.get() if expr else '',
                'rate': rate.get() if rate else '',
            })
        return {
            'excluded': sorted(card_text(c) for c in self.excluded),
            'bridge_type': self.bridge_type_var.get(),
            'shape_min': [e.get() for e in self.shape_min_entries],
            'shape_max': [e.get() for e in self.shape_max_entries],
            'hcp_min': self.hcp_min_entry.get(),
            'hcp_max': self.hcp_max_entry.get(),
            'ace_mode': self.ace_mode_var.get(),
            'ace': self.ace_entry.get(),
            'keycard': self.keycard_entry.get(),
            'trump_suit': self.trump_suit_var.get(),
            'controls': [cb.get() for cb in self.controls_vars],
            'groups': groups_data,
            'else_rate': self.else_rate_entry.get(),
            'sample_count': self.sample_count,
            'atomic_rates': atomic_rates,
            'merge_rules': merge_rules_data,
            'sample_rates': {str(k): v for k, v in self.sample_rates.items()},
        }

    @staticmethod
    def _parse_cid(v):
        if isinstance(v, int):
            return v
        if isinstance(v, str):
            return card_from_text(v)
        raise ValueError(f"无效牌张: {v!r}")

    def _restore_inputs(self, data):
        self._clear_all()
        self._pending_atomic_rates = data.get('atomic_rates', {})
        self._pending_merge_rules = data.get('merge_rules', [])

        for v in data.get('excluded', []):
            try:
                cid = self._parse_cid(v)
            except Exception:
                continue
            if cid not in self.excluded:
                self._toggle_excl(cid)

        for s in range(4):
            self.shape_min_entries[s].config(state='normal')
            self.shape_max_entries[s].config(state='normal')
        self.hcp_min_entry.config(state='normal')
        self.hcp_max_entry.config(state='normal')
        for cb in self.controls_widgets:
            cb.config(state='readonly')
        for w in (self.ace_mode_combo, self.keycard_entry):
            if w is not None:
                w.config(state='normal')

        shape_min_data = data.get('shape_min', [''] * 4)
        shape_max_data = data.get('shape_max', [''] * 4)
        shape_old = data.get('shape')
        for i in range(4):
            self.shape_min_entries[i].delete(0, 'end')
            self.shape_max_entries[i].delete(0, 'end')
            if shape_min_data[i] or shape_max_data[i]:
                self.shape_min_entries[i].insert(0, str(shape_min_data[i]))
                self.shape_max_entries[i].insert(0, str(shape_max_data[i]))
            elif shape_old and i < len(shape_old) and shape_old[i]:
                self.shape_min_entries[i].insert(0, str(shape_old[i]))
                self.shape_max_entries[i].insert(0, str(shape_old[i]))

        hcp_min_data = data.get('hcp_min', '')
        hcp_max_data = data.get('hcp_max', '')
        hcp_old = data.get('hcp', '')
        self.hcp_min_entry.delete(0, 'end')
        self.hcp_max_entry.delete(0, 'end')
        if hcp_min_data or hcp_max_data:
            self.hcp_min_entry.insert(0, str(hcp_min_data))
            self.hcp_max_entry.insert(0, str(hcp_max_data))
        elif hcp_old:
            self.hcp_min_entry.insert(0, str(hcp_old))
            self.hcp_max_entry.insert(0, str(hcp_old))

        ace_mode = data.get('ace_mode')
        if ace_mode is None:
            ace_unl = data.get('ace_unlimited')
            ace_v = data.get('ace', '')
            if ace_unl or not ace_v:
                ace_mode = '不限'
            else:
                ace_mode = 'A 的数量'
        elif ace_mode == 'unlimited':
            ace_mode = '不限'
        elif ace_mode == 'aces':
            ace_mode = 'A 的数量'
        elif ace_mode == 'keycards':
            ace_mode = '关键张'
        self.ace_mode_var.set(ace_mode)
        self._on_ace_mode_change()
        self.ace_entry.delete(0, 'end')
        self.ace_entry.insert(0, str(data.get('ace', '')))
        self.keycard_entry.delete(0, 'end')
        self.keycard_entry.insert(0, str(data.get('keycard', '')))
        self.trump_suit_var.set(data.get('trump_suit', SUITS[0]))

        for i, cb in enumerate(self.controls_vars):
            controls_data = data.get('controls')
            if controls_data and i < len(controls_data):
                v = controls_data[i]
                if isinstance(v, bool):
                    cb.set('有' if v else '不限')
                elif v == 1:
                    cb.set('有')
                elif v == -1:
                    cb.set('无')
                elif v in ('不限', '有', '无'):
                    cb.set(v)
                else:
                    cb.set('不限')
            else:
                cb.set('不限')

        bt = data.get('bridge_type', 'mini')
        self.bridge_type_var.set(bt)
        self._on_bridge_type_change()

        for _ in range(len(data.get('groups', [])) - 1):
            self._add_group()

        for i, gd in enumerate(data.get('groups', [])):
            if i >= len(self.group_widgets):
                break
            gw = self.group_widgets[i]
            must_cids = set()
            for v in gd.get('must', []):
                try:
                    cid = self._parse_cid(v)
                except Exception:
                    continue
                si = suit_of(cid)
                ri = rank_of(cid)
                if si < 4 and ri < len(gw['suit_vars'][si]):
                    gw['suit_vars'][si][ri]['var'].set(True)
                    gw['suit_vars'][si][ri]['btn'].config(
                        relief='sunken', bd=2, bg='#3b82f6', fg='white', activebackground='#2563eb')
                    must_cids.add(cid)
            for v in gd.get('avoid', []):
                try:
                    cid = self._parse_cid(v)
                except Exception:
                    continue
                if cid in must_cids:
                    continue
                si = suit_of(cid)
                ri = rank_of(cid)
                if si < 4 and ri < len(gw['avoid_vars'][si]):
                    gw['avoid_vars'][si][ri]['var'].set(True)
                    gw['avoid_vars'][si][ri]['btn'].config(
                        relief='sunken', bd=2, bg='#ef4444', fg='white', activebackground='#dc2626')
            if gd.get('avoid'):
                self._maybe_lock_avoid_row(i)

        self.else_rate_entry.delete(0, 'end')
        self.else_rate_entry.insert(0, str(data.get('else_rate', '0')))

        sc = data.get('sample_count', 10)
        try:
            sc = int(sc)
            if sc < 1:
                sc = 10
        except (ValueError, TypeError):
            sc = 10
        self.sample_count = sc
        self.sample_count_entry.delete(0, 'end')
        self.sample_count_entry.insert(0, str(sc))

        self._refresh_group_buttons()
        self._update_shape_sum()
        self._check_target_rollback()
        self.sample_rates = {int(k): v for k, v in data.get('sample_rates', {}).items()}
        self._dirty = False

        if self._pending_merge_rules:
            self.root.after(100, self._do_calc)

    def _clear_all(self):
        for cid in list(self.excluded):
            self._toggle_excl(cid)
        for e in self.shape_min_entries:
            e.delete(0, 'end')
        for e in self.shape_max_entries:
            e.delete(0, 'end')
        self.hcp_min_entry.delete(0, 'end')
        self.hcp_max_entry.delete(0, 'end')
        self.ace_entry.delete(0, 'end')
        self.keycard_entry.delete(0, 'end')
        self.ace_mode_var.set('不限')
        self._on_ace_mode_change()
        for cb in self.controls_vars:
            cb.set('不限')
        self.trump_suit_var.set(SUITS[0])
        self.bridge_type_var.set('mini')
        self._on_bridge_type_change()
        while self.n_groups_ui > 1:
            last = self.group_widgets.pop()
            last['frame'].destroy()
            self.group_hcp_labels.pop()
            self.hcp_lbls.pop()
            self.n_groups_ui -= 1
        for gw in self.group_widgets:
            for si in range(4):
                for ri in range(len(gw['suit_vars'][si])):
                    gw['suit_vars'][si][ri]['var'].set(False)
                    gw['suit_vars'][si][ri]['btn'].config(
                        relief='raised', bd=2, bg='SystemButtonFace',
                        fg=SUIT_COLORS[si], activebackground='#e0e0e0')
                for ri in range(len(gw['avoid_vars'][si])):
                    gw['avoid_vars'][si][ri]['var'].set(False)
                    gw['avoid_vars'][si][ri]['btn'].config(
                        relief='raised', bd=2, bg='SystemButtonFace',
                        fg=SUIT_COLORS[si], activebackground='#e0e0e0')
        self.else_rate_entry.delete(0, 'end')
        self.else_rate_entry.insert(0, '0')
        self.sample_count = 10
        self.sample_count_entry.delete(0, 'end')
        self.sample_count_entry.insert(0, '10')
        self.merge_rules = []
        self.sample_rates = {}
        self._refresh_group_buttons()
        if hasattr(self, 'step4_left'):
            self._render_step4([], 0)
        self.step4_total_lbl.config(text="★ 加权总成功率 = 待计算")
        self._mark_dirty()

    def _bind_auto_save(self):
        for e in self.shape_min_entries:
            e.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        for e in self.shape_max_entries:
            e.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.hcp_min_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.hcp_max_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.ace_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.keycard_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.else_rate_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.sample_count_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())

    def _mark_dirty(self):
        self._dirty = True
        if self._auto_save_job:
            self.root.after_cancel(self._auto_save_job)
        self._auto_save_job = self.root.after(600, self._auto_save)

    def _schedule_recalc(self):
        if not self.atoms:
            return
        if self._recalc_job:
            self.root.after_cancel(self._recalc_job)
        self._recalc_job = self.root.after(600, self._do_calc)

    def _auto_save(self):
        self._auto_save_job = None
        if not self._dirty:
            return
        try:
            HANDS_DIR.mkdir(exist_ok=True)
            with open(DEFAULT_SAVE, 'w', encoding='utf-8') as f:
                json.dump(self._collect_inputs(), f, ensure_ascii=False, indent=2)
            self._dirty = False
        except Exception:
            pass

    def _on_close(self):
        self._auto_save()
        self.root.destroy()

    def _save_inputs(self):
        data = self._collect_inputs()
        HANDS_DIR.mkdir(exist_ok=True)
        path = filedialog.asksaveasfilename(
            title="保存输入", defaultextension=".json",
            initialdir=str(HANDS_DIR),
            filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            messagebox.showinfo("成功", f"已保存到\n{path}")
        except Exception as ex:
            messagebox.showerror("保存失败", str(ex))

    def _load_inputs(self):
        HANDS_DIR.mkdir(exist_ok=True)
        path = filedialog.askopenfilename(
            title="加载输入",
            initialdir=str(HANDS_DIR),
            filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            self._restore_inputs(data)
            messagebox.showinfo("成功", f"已加载\n{path}")
        except Exception as ex:
            messagebox.showerror("加载失败", str(ex))

    # ── 收集关心组 ──
    def _collect_groups(self):
        try:
            shape_max_v = [int(e.get()) if e.get().strip() else 13 for e in self.shape_max_entries]
        except ValueError:
            messagebox.showerror("错误", "牌型上限输入无效")
            return None
        groups = []
        for gi, gw in enumerate(self.group_widgets):
            must_have = set()
            suit_counts = [0] * 4
            for s in range(4):
                for ri in self.HONOR_RANKS_UI:
                    if gw['suit_vars'][s][ri]['var'].get():
                        cid = card_id(s, ri)
                        must_have.add(cid)
                        suit_counts[s] += 1
            avoid = set()
            for s in range(4):
                for ri in self.HONOR_RANKS_UI:
                    if gw['avoid_vars'][s][ri]['var'].get():
                        avoid.add(card_id(s, ri))
            if must_have & avoid:
                messagebox.showerror("错误", f"G{gi+1} 同一组里「必须有」和「不能同时有」有重复的大牌")
                return None
            bad = []
            for s in range(4):
                if suit_counts[s] > shape_max_v[s]:
                    bad.append(f"{SUITS[s]}选了{suit_counts[s]}张但上限只有{shape_max_v[s]}张")
            if bad:
                messagebox.showerror("错误", f"G{gi+1} 不合法: " + "; ".join(bad))
                return None
            groups.append({'must_have': frozenset(must_have), 'avoid': frozenset(avoid)})
        return groups

    # ── 主计算 ──
    def _validate_all(self):
        if len(self.excluded) != 13:
            messagebox.showerror("错误", "请先选择正好 13 张排除牌")
            return None
        try:
            shape_min_v = [int(e.get()) for e in self.shape_min_entries]
            shape_max_v = [int(e.get()) for e in self.shape_max_entries]
            if sum(shape_min_v) > 13 or sum(shape_max_v) < 13:
                raise ValueError
            hcp_lo = int(self.hcp_min_entry.get())
            hcp_hi = int(self.hcp_max_entry.get())
            if hcp_lo < 0 or hcp_hi < hcp_lo:
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "基本约束输入无效")
            return None
        mode = self.ace_mode_var.get()
        ace_min, ace_max = 0, 4
        keycard_min, keycard_max = 0, 4
        trump_suit = -1
        if mode == 'A 的数量':
            try:
                av = int(self.ace_entry.get())
                ace_min = ace_max = av
            except ValueError:
                messagebox.showerror("错误", "A 数无效")
                return None
        elif mode == '关键张':
            try:
                kv = int(self.keycard_entry.get())
                keycard_min = keycard_max = kv
                trump_suit = SUITS.index(self.trump_suit_var.get())
            except ValueError:
                messagebox.showerror("错误", "关键张数无效")
                return None
        try:
            else_r = float(self.else_rate_entry.get())
        except ValueError:
            messagebox.showerror("错误", "else 成功率不是有效数字")
            return None
        collected = self._collect_groups()
        if collected is None:
            return None
        groups = collected
        controls = self._controls_to_tuple()
        return (shape_min_v, shape_max_v, hcp_lo, hcp_hi,
                ace_min, ace_max, keycard_min, keycard_max,
                trump_suit, controls, else_r, groups)

    def _run_enumeration(self, shape_min_v, shape_max_v, hcp_lo, hcp_hi,
                         ace_min, ace_max, keycard_min, keycard_max,
                         trump_suit, controls, groups, else_r):
        results = enumerate_all(
            self.excluded, shape_min_v, shape_max_v,
            hcp_lo, hcp_hi,
            ace_min, ace_max,
            keycard_min, keycard_max,
            trump_suit, controls,
        )
        total_B = sum(w for _, w in results)
        mask_w, total_B, mask_samples = compute_masked_weights(results, groups)
        atoms = compute_atomic_table(mask_w, total_B, else_r, len(groups))
        return total_B, mask_samples, atoms

    def _preview_cross(self):
        self._do_calc()

    def _do_calc(self):
        v = self._validate_all()
        if v is None:
            return
        (shape_min_v, shape_max_v, hcp_lo, hcp_hi,
         ace_min, ace_max, keycard_min, keycard_max,
         trump_suit, controls, else_r, groups) = v
        total_B, mask_samples, atoms = self._run_enumeration(
            shape_min_v, shape_max_v, hcp_lo, hcp_hi,
            ace_min, ace_max, keycard_min, keycard_max,
            trump_suit, controls, groups, else_r)
        self.atoms = atoms
        self.mask_samples = mask_samples
        self.groups = groups
        self.ng_vars = len(groups)
        self._merge_vars = []

        self._render_step4(atoms, len(groups))
        self._step4_refresh()

    # ── 合并规则 ──
    def _load_pending_merge_rules(self):
        pending = getattr(self, '_pending_merge_rules', None)
        if not pending:
            for rule in self.merge_rules:
                rule['expr_var'].set(rule.get('expr', ''))
                rule['rate_var'].set(rule.get('rate', ''))
            return
        self.merge_rules = []
        for rd in pending:
            self._add_merge_rule_row(
                expr=rd.get('expr', ''),
                rate=rd.get('rate', ''),
            )
        self._pending_merge_rules = None

    def _add_merge_rule_row(self, expr='', rate=''):
        rule = {
            'expr_var': tk.StringVar(value=expr),
            'rate_var': tk.StringVar(value=rate),
            'row_frame': None,
            'coverage_lbl': None,
            'delete_btn': None,
        }
        self.merge_rules.append(rule)
        return rule

    def _add_merge_rule_row_and_render(self):
        self._add_merge_rule_row()
        if self.atoms and self.groups:
            self._render_step4(self.atoms, len(self.groups))
            self._step4_refresh()
        self._mark_dirty()

    def _get_merge_mask_set(self, expr, n_vars):
        if not expr or not expr.strip():
            return set()
        try:
            covered = eval_logic_expr(expr, n_vars)
        except ValueError as e:
            raise ValueError(f"表达式解析失败: {e}")
        return {m for m in range(1 << n_vars) if (covered >> m) & 1}

    # ── Step4 渲染 ──
    def _render_step4(self, atoms, ng):
        for w in self.step4_left.winfo_children():
            w.destroy()
        for w in self.step4_right.winfo_children():
            w.destroy()
        self._step4_left_widgets = []
        self._step4_owner_by_mask = {}
        self._step4_rule_labels = []

        c = ttk.Frame(self.step4_left)
        c.pack(fill='x')
        c.columnconfigure(3, weight=1)

        ttk.Label(c, text="mask", anchor='w', font=("", 9, "bold")).grid(row=0, column=1, sticky='w')
        ttk.Label(c, text="概率", anchor='e', font=("", 9, "bold")).grid(row=0, column=2, sticky='e', padx=(8, 0))
        ttk.Label(c, text="命中组", anchor='w', font=("", 9, "bold")).grid(row=0, column=3, sticky='w', padx=(8, 0))
        ttk.Label(c, text="组合数", anchor='center', font=("", 9, "bold")).grid(row=0, column=4, sticky='ew', padx=(10, 0))
        ttk.Label(c, text="大牌", anchor='center', font=("", 9, "bold")).grid(row=0, column=5, sticky='ew', padx=(6, 0))

        hidden_count = 0
        row_idx = 1
        sorted_atoms = sorted(atoms, key=lambda a: a['prob'], reverse=True)
        for a in sorted_atoms:
            if a['weight'] == 0:
                hidden_count += 1
                continue
            mask_str = f"{a['mask']:0{ng}b}"
            prob_str = f"{a['prob'] * 100:.2f}%"
            hit_text = "(无)" if a['mask'] == 0 else self._compress_hit_indices(a['hit'])

            hit_union = frozenset()
            if self.groups:
                for i in range(len(self.groups)):
                    if (a['mask'] >> i) & 1:
                        g = self.groups[i]
                        hit_union |= g.get('must_have', frozenset()) | g.get('avoid', frozenset())
            merged_set = set()
            for cards_fs, _w in self.mask_samples.get(a['mask'], []):
                key_cards = set()
                for cid in cards_fs:
                    if rank_of(cid) == TEN_RANK and cid not in hit_union:
                        continue
                    key_cards.add(cid)
                merged_set.add(frozenset(key_cards))
            combo_n = len(merged_set)

            r = row_idx
            row_widgets = []
            var = tk.BooleanVar(value=False)
            chk = ttk.Checkbutton(c, variable=var, command=self._step4_left_check_changed)
            chk.grid(row=r, column=0, sticky='w', padx=(0, 2))
            row_widgets.append(chk)
            w_mask = ttk.Label(c, text=mask_str, anchor='w')
            w_mask.grid(row=r, column=1, sticky='w', padx=(0, 4))
            self._bind_copy(w_mask)
            row_widgets.append(w_mask)
            w_prob = ttk.Label(c, text=prob_str, anchor='e')
            w_prob.grid(row=r, column=2, sticky='e', padx=(4, 4))
            self._bind_copy(w_prob)
            row_widgets.append(w_prob)
            w_hit = ttk.Label(c, text=hit_text, anchor='w')
            w_hit.grid(row=r, column=3, sticky='w', padx=(6, 4))
            self._bind_copy(w_hit)
            self._bind_tooltip(w_hit, hit_text)
            row_widgets.append(w_hit)
            w_combo = ttk.Label(c, text=str(combo_n), anchor='center', foreground='#555')
            w_combo.grid(row=r, column=4, sticky='ew', padx=(6, 4))
            self._bind_copy(w_combo)
            row_widgets.append(w_combo)
            w_btn = ttk.Button(c, text="👁", width=2,
                       command=lambda m=a['mask']: self._show_samples(m))
            w_btn.grid(row=r, column=5, sticky='ew', padx=(4, 0))
            row_widgets.append(w_btn)

            self._step4_left_widgets.append({
                'mask': a['mask'],
                'var': var,
                'covered': False,
                'widgets': row_widgets,
            })
            row_idx += 1

        if hidden_count > 0:
            ttk.Label(self.step4_left,
                      text=f"(隐藏 {hidden_count} 个无分布mask)",
                      foreground='#888', font=("", 8, "italic")).pack(anchor='w', pady=(2, 0))

        rc = ttk.Frame(self.step4_right)
        rc.pack(fill='x')
        rc.columnconfigure(0, weight=1)
        rc.columnconfigure(1, weight=0)
        rc.columnconfigure(2, weight=0)

        ttk.Label(rc, text="表达式", anchor='w', font=("", 9, "bold")).grid(row=0, column=0, sticky='w')
        rate_header = ttk.Frame(rc)
        rate_header.grid(row=0, column=1, padx=2, sticky='w')
        ttk.Label(rate_header, text="成功率", anchor='w', font=("", 9, "bold")).pack(side='left')
        ttk.Label(rc, text="覆盖", anchor='w', font=("", 9, "bold")).grid(row=0, column=2, sticky='w')
        ttk.Label(rc, text="详情", anchor='center', font=("", 9, "bold")).grid(row=0, column=3, sticky='')
        ttk.Label(rc, text="大牌", anchor='center', font=("", 9, "bold")).grid(row=0, column=4, sticky='')
        ttk.Label(rc, text="▲▼", anchor='center', font=("", 9, "bold")).grid(row=0, column=5, sticky='')

        pending = getattr(self, '_pending_merge_rules', None)
        if pending:
            self.merge_rules = []
            for rd in pending:
                self._add_merge_rule_row(
                    expr=rd.get('expr', ''), rate=rd.get('rate', ''))
            self._pending_merge_rules = None
        elif not self.merge_rules:
            self._add_merge_rule_row()

        for i, rule in enumerate(self.merge_rules):
            r = i + 1
            expr_entry = ttk.Entry(rc, textvariable=rule['expr_var'])
            expr_entry.grid(row=r, column=0, sticky='we')
            rate_frame = ttk.Frame(rc)
            rate_frame.grid(row=r, column=1, padx=2, sticky='')
            rate_entry = ttk.Entry(rate_frame, textvariable=rule['rate_var'], width=10)
            rate_entry.pack(side='left', fill='x', expand=True)
            tk.Button(rate_frame, text="🧮", width=3, relief='flat', bd=1,
                      command=lambda idx=i, rv=rule['rate_var']: self._open_rate_calc(idx, rv)).pack(side='left', padx=(2, 0))
            rule['coverage_lbl'] = ttk.Label(rc, text="", foreground='#555')
            rule['coverage_lbl'].grid(row=r, column=2, padx=2, sticky='')
            self._bind_copy(rule['coverage_lbl'])

            ttk.Button(rc, text="详情", width=4,
                       command=lambda idx=i: self._show_rule_coverage_detail(idx)).grid(row=r, column=3, sticky='')
            ttk.Button(rc, text="大牌", width=4,
                       command=lambda idx=i: self._show_merge_rule_samples(idx)).grid(row=r, column=4, sticky='')

            btn_row = ttk.Frame(rc)
            btn_row.grid(row=r, column=5, sticky='w')
            tk.Button(btn_row, text="▲", width=2, relief='flat', bd=1,
                      command=lambda idx=i: self._move_merge_rule(idx, -1)).pack(side='left', padx=(0, 1))
            tk.Button(btn_row, text="▼", width=2, relief='flat', bd=1,
                      command=lambda idx=i: self._move_merge_rule(idx, +1)).pack(side='left', padx=(0, 1))
            tk.Button(btn_row, text="✕", width=2, relief='flat', bd=1,
                      fg='#b91c1c', font=("", 9, "bold"),
                      command=lambda idx=i: self._delete_merge_rule(idx)).pack(side='left')

            rule['expr_var'].trace_add('write', lambda *_: (self._step4_refresh(), self._mark_dirty()))
            rule['rate_var'].trace_add('write', lambda *_: (self._step4_refresh(), self._mark_dirty()))

        self.step4_right.update_idletasks()

    def _step4_refresh(self):
        if not self.atoms:
            return
        n_vars = len(self.groups)

        for i, rule in enumerate(self.merge_rules):
            expr = rule['expr_var'].get().strip()
            if not expr:
                rule['coverage_lbl'].config(text="(空表达式)", foreground='#888')
                continue
            try:
                ms = self._get_merge_mask_set(expr, n_vars)
            except ValueError as e:
                rule['coverage_lbl'].config(text=f"❌ {e}", foreground='#c00')
                continue
            masks_in_atoms = {a['mask'] for a in self.atoms if a['weight'] > 0}
            actual_hit = ms & masks_in_atoms
            total_prob = sum(a['prob'] for a in self.atoms if a['mask'] in actual_hit)
            if actual_hit:
                rule['coverage_lbl'].config(
                    text=f"{len(actual_hit)}m Pr={total_prob*100:.2f}%",
                    foreground='#15803d')
            else:
                rule['coverage_lbl'].config(text="无命中", foreground='#b45309')

        all_covered = set()
        for rule in self.merge_rules:
            expr = rule['expr_var'].get().strip()
            if not expr:
                continue
            try:
                all_covered |= self._get_merge_mask_set(expr, n_vars)
            except ValueError:
                pass
        masks_in_atoms = {a['mask'] for a in self.atoms if a['weight'] > 0}

        for item in self._step4_left_widgets:
            mask = item['mask']
            is_cov = mask in all_covered and mask in masks_in_atoms
            item['covered'] = is_cov
            for w in item['widgets']:
                try:
                    if isinstance(w, (ttk.Button, tk.Button)):
                        w.config(state='normal')
                    else:
                        w.config(state='disabled' if is_cov else 'normal')
                except tk.TclError:
                    pass

        self._recalc_total()

    def _open_rate_calc(self, rule_idx, rate_var):
        calc_win = tk.Toplevel(self.root)
        calc_win.title("成功率公式计算器")
        calc_win.transient(self.root)
        calc_win.grab_set()
        calc_win.geometry("720x400")

        rule = self.merge_rules[rule_idx]
        try:
            shape_lo = [int(e.get()) if e.get().strip() else 0 for e in self.shape_min_entries]
            shape_hi = [int(e.get()) if e.get().strip() else 13 for e in self.shape_max_entries]
        except ValueError:
            shape_lo = [0, 0, 0, 0]
            shape_hi = [13, 13, 13, 13]
        shape = [(shape_lo[s] + shape_hi[s]) // 2 for s in range(4)]
        so = [13 - shape[s] for s in range(4)]

        n_vars = len(self.groups)
        try:
            ms = self._get_merge_mask_set(rule['expr_var'].get().strip(), n_vars) if self.atoms else set()
        except Exception:
            ms = set()
        masks_in_atoms = {a['mask'] for a in self.atoms if a['weight'] > 0} if self.atoms else set()
        hit_masks = ms & masks_in_atoms
        cov = sum(a['prob'] for a in self.atoms if a['mask'] in hit_masks) if self.atoms else 0.0

        vars_hint = (
            f"当前规则:  {rule['expr_var'].get()}\n"
            f"覆盖率 cov = {cov*100:.4f}%  ({cov:.6f} in [0,1])\n"
            f"我方牌型:  s_spades={shape[0]}  s_hearts={shape[1]}  "
            f"s_diamonds={shape[2]}  s_clubs={shape[3]}\n"
            f"对手在外:  so_spades={so[0]}  so_hearts={so[1]}  "
            f"so_diamonds={so[2]}  so_clubs={so[3]}\n"
            f"分布函数(双边合并):  exact_dist(s_out, a)  not_worse(s_out, a)\n"
            f"  例: exact_dist(6,3)≈35.53% (3-3), exact_dist(6,2)≈48.45% (2-4/4-2)\n"
            f"      not_worse(6,2)≈83.98% (cum 2-4+3-3)\n"
            f"常用函数: sqrt, log, comb, fact, abs, min, max, sum, pi, e\n"
            f"独立事件: exact_k(m, n, [p1,p2,...]) 恰好 n 个发生\n"
            f"          cum_k(m, n, [p1,p2,...])  至少 n 个发生\n"
            f"结果应为 [0,1]，自动 ×100 填入成功率"
        )

        btn_bar = ttk.Frame(calc_win)
        btn_bar.pack(side='bottom', fill='x', padx=14, pady=(6, 14))
        status_lbl = ttk.Label(calc_win, text="", foreground='#c00', font=("", 11))
        status_lbl.pack(side='bottom', fill='x', padx=14, pady=(0, 4))
        ttk.Label(calc_win, text=vars_hint, justify='left',
                  foreground='#555').pack(side='top', fill='x', padx=14, pady=(12, 6))
        ttk.Label(calc_win, text="公式 (回车换行, Ctrl+Enter 提交):", font=("", 11, "bold")).pack(side='top', anchor='w', padx=14)

        text_frame = ttk.Frame(calc_win)
        text_frame.pack(fill='both', expand=True, padx=14, pady=(0, 4))
        text_widget = tk.Text(text_frame, height=8, font=("Consolas", 13),
                              wrap='none', undo=True)
        text_widget.pack(side='left', fill='both', expand=True)
        text_vsb = ttk.Scrollbar(text_frame, orient='vertical', command=text_widget.yview)
        text_vsb.pack(side='right', fill='y')
        text_widget.configure(yscrollcommand=text_vsb.set)
        text_widget.focus_set()

        def _build_vmap():
            return {
                'cov': cov, 'coverage': cov,
                'cov_pct': cov * 100,
                's_spades': shape[0], 's_hearts': shape[1],
                's_diamonds': shape[2], 's_clubs': shape[3],
                'so_spades': so[0], 'so_hearts': so[1],
                'so_diamonds': so[2], 'so_clubs': so[3],
                'exact_dist': exact_dist, 'not_worse': not_worse,
            }

        def _get_expr():
            raw = text_widget.get('1.0', 'end').strip()
            if '\n' in raw:
                return '(' + raw + ')'
            return raw

        def _do_eval(show_close=False):
            expr = _get_expr()
            try:
                raw = _safe_eval_expr(expr, _build_vmap())
            except Exception as ex:
                status_lbl.config(text=f"❌ 计算失败: {ex}", foreground='#c00')
                return
            f01 = float(raw)
            if f01 < 0:
                f01 = 0.0
            elif f01 > 1:
                f01 = 1.0
            pct_val = f01 * 100
            rate_var.set(f"{pct_val:.4f}")
            status_lbl.config(
                text=f"✓ [0,1] = {f01:.6f}   → 百分比 = {pct_val:.4f}%",
                foreground='#064')
            if show_close:
                calc_win.after(400, calc_win.destroy)

        def do_calc():
            _do_eval(show_close=False)

        def do_calc_close():
            _do_eval(show_close=True)

        def _on_ctrl_return(_e):
            do_calc_close()
            return 'break'

        text_widget.bind('<Control-Return>', _on_ctrl_return)
        ttk.Button(btn_bar, text="计算并填入", command=do_calc_close).pack(side='right')
        ttk.Button(btn_bar, text="预览", command=do_calc).pack(side='right', padx=6)

    def _step4_left_check_changed(self):
        pass

    def _step4_simplify_checked(self):
        if not self.atoms:
            messagebox.showinfo("提示", "请先计算")
            return
        n_vars = len(self.groups)
        selected = set()
        for item in self._step4_left_widgets:
            if item['covered']:
                continue
            if item['var'].get():
                selected.add(item['mask'])
        if not selected:
            messagebox.showinfo("提示", "请先在左侧勾选若干未覆盖的mask")
            return
        simplified = simplify_masks_to_expr(selected, n_vars)
        empty_rule_idx = None
        for i, rule in enumerate(self.merge_rules):
            if not rule['expr_var'].get().strip():
                empty_rule_idx = i
                break
        if empty_rule_idx is None:
            self._add_merge_rule_row(expr=simplified, rate='')
            self._render_step4(self.atoms, n_vars)
        else:
            self.merge_rules[empty_rule_idx]['expr_var'].set(simplified)
        self._step4_refresh()
        self._mark_dirty()

    def _validate_merge_rules(self):
        if not self.atoms:
            return None, "请先运行计算"
        n_vars = len(self.groups)
        masks_in_atoms = {a['mask'] for a in self.atoms if a['weight'] > 0}

        rule_masks = []
        all_covered = set()
        errors = []
        for i, rule in enumerate(self.merge_rules):
            expr = rule['expr_var'].get().strip()
            rate_txt = rule['rate_var'].get().strip()
            if not expr:
                errors.append(f"规则 {i+1}: 表达式为空")
                continue
            try:
                ms = self._get_merge_mask_set(expr, n_vars)
            except ValueError as e:
                errors.append(f"规则 {i+1}: {e}")
                continue
            overlap = ms & all_covered
            if overlap:
                overlapped = [f"{m:0{n_vars}b}" for m in sorted(overlap)]
                errors.append(f"规则 {i+1} 与已有规则覆盖冲突: {', '.join(overlapped)}")
            if not rate_txt:
                errors.append(f"规则 {i+1}: 成功率为空")
                continue
            try:
                rate = float(rate_txt)
            except ValueError:
                errors.append(f"规则 {i+1}: 成功率 '{rate_txt}' 不是数字")
                continue
            rule_masks.append({'masks': ms, 'rate': rate, 'idx': i})
            all_covered |= ms

        uncovered = masks_in_atoms - all_covered
        return (rule_masks, uncovered, errors)

    def _recalc_total(self):
        if self.atoms is None:
            return
        result = self._validate_merge_rules()
        if result is None:
            return
        rule_masks, uncovered, errors = result
        n_vars = len(self.groups)

        if errors:
            self.step4_total_lbl.config(text="❌ " + "; ".join(errors), foreground='#c00')
            return

        mask_to_rate = {}
        for rm in rule_masks:
            for m in rm['masks']:
                mask_to_rate[m] = rm['rate']

        if uncovered:
            desc = ', '.join(f"{m:0{n_vars}b}" for m in sorted(uncovered))
            self.step4_total_lbl.config(
                text=f"⚠ 未覆盖: {desc}  |  (覆盖率不足，未计入这些mask)",
                foreground='#b45309')

        total = 0.0
        covered_prob_sum = 0.0
        for a in self.atoms:
            if a['weight'] == 0:
                continue
            rate = mask_to_rate.get(a['mask'])
            if rate is None:
                continue
            total += a['prob'] * rate
            covered_prob_sum += a['prob']

        all_cov = not uncovered
        if all_cov:
            self.step4_total_lbl.config(
                text=f"★ 加权总成功率 = {total:.4f}%", foreground='#006')
        elif covered_prob_sum > 0:
            avg_rate = total / covered_prob_sum
            self.step4_total_lbl.config(
                text=f"★ 已覆盖加权平均 = {avg_rate:.4f}%   ⚠ 仍有未覆盖mask",
                foreground='#b45309')
        else:
            self.step4_total_lbl.config(
                text=f"⚠ 未覆盖任何mask", foreground='#b45309')

    # ── 渲染结果 ──
    def _delete_merge_rule(self, idx):
        if len(self.merge_rules) <= 1:
            messagebox.showinfo("提示", "至少保留一条规则")
            return
        self.merge_rules.pop(idx)
        if self.atoms:
            self._render_step4(self.atoms, len(self.groups))
        self._step4_refresh()
        self._mark_dirty()

    def _move_merge_rule(self, idx, delta):
        new_idx = idx + delta
        if new_idx < 0 or new_idx >= len(self.merge_rules):
            return
        self.merge_rules[idx], self.merge_rules[new_idx] = \
            self.merge_rules[new_idx], self.merge_rules[idx]
        if self.atoms:
            self._render_step4(self.atoms, len(self.groups))
        self._step4_refresh()
        self._mark_dirty()

    def _show_opponent_splits(self):
        win = tk.Toplevel(self.root)
        win.title("📊 对手花色张数分布表")
        win.geometry("640x560")
        win.transient(self.root)
        win.grab_set()

        intro = ttk.Label(win,
                          text="在桥牌中，若你方（N+S）在某花色共有 N 张，则对手（E+W）有 (13−N) 张。\n"
                               "下表按分布整齐度排序（差值从小到大：4-4 排在 3-5 之前）。\n"
                               "右列累积概率 = “不坏于该分布”的概率，覆盖你方持牌 2~9 张（对手缺张 11~4 张）。",
                          justify='left', wraplength=600, font=("", 9))
        intro.pack(padx=10, pady=(10, 6), anchor='w')

        calc_frame = ttk.Frame(win)
        calc_frame.pack(padx=10, pady=4, fill='x')
        ttk.Label(calc_frame, text="💡 快速查我方持牌").pack(side='left')
        self.split_var = tk.IntVar(value=8)
        ttk.Spinbox(calc_frame, from_=2, to=10, width=4,
                    textvariable=self.split_var, command=self._split_refresh,
                    exportselection=False).pack(side='left', padx=6)
        ttk.Button(calc_frame, text="显示该张数", command=self._split_refresh).pack(side='left', padx=4)
        self.split_detail_lbl = ttk.Label(calc_frame, text="")
        self.split_detail_lbl.pack(side='left', padx=10)

        cols = ('own', 'missing', 'dist', 'prob', 'cum')
        tree = ttk.Treeview(win, columns=cols, show='headings', height=22)
        tree.pack(padx=10, pady=6, fill='both', expand=True)
        tree.heading('own', text='我方持牌')
        tree.heading('missing', text='对手缺张')
        tree.heading('dist', text='东-西分布 (整齐→悬殊)')
        tree.heading('prob', text='该分布概率')
        tree.heading('cum', text='不坏于此 (≥该整齐度)')
        tree.column('own', width=90, anchor='center')
        tree.column('missing', width=90, anchor='center')
        tree.column('dist', width=110, anchor='center')
        tree.column('prob', width=120, anchor='e')
        tree.column('cum', width=120, anchor='e')
        tree.configure(selectmode='browse')

        def _copy_row_or_all(evt=None):
            sel = tree.selection()
            if sel:
                vals = tree.item(sel[0], 'values')
                text = '\t'.join(vals)
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.root.update()
                self._show_copy_toast(text)
            else:
                lines = ['我方持牌\t对手缺张\t分布\t概率\t不坏于此']
                for item in tree.get_children():
                    vals = tree.item(item, 'values')
                    if vals and vals[0]:
                        lines.append('\t'.join(vals))
                text = '\n'.join(lines)
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.root.update()
                self._show_copy_toast(f"{len(tree.get_children())} 行 TSV")

        def _copy_cell(evt):
            row_id = tree.identify_row(evt.y)
            col_id = tree.identify_column(evt.x)
            if not row_id or not col_id:
                return
            col_idx = int(col_id.replace('#', '')) - 1
            vals = tree.item(row_id, 'values')
            if col_idx < 0 or col_idx >= len(vals):
                return
            text = str(vals[col_idx]).strip()
            if not text:
                return
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
            self._show_copy_toast(text)

        tree.bind('<Double-1>', _copy_cell)
        tree.bind('<Button-3>', _copy_cell)
        tree.bind('<Return>', _copy_row_or_all)
        tree.bind('<Control-c>', _copy_row_or_all)

        btn_row = ttk.Frame(win)
        btn_row.pack(padx=10, pady=(2, 4), fill='x')
        ttk.Button(btn_row, text="📋 复制选中行 (双击/回车)",
                   command=_copy_row_or_all).pack(side='left', padx=2)
        ttk.Button(btn_row, text="📋 复制全部 (TSV，可粘Excel)",
                   command=_copy_row_or_all).pack(side='left', padx=2)
        ttk.Label(btn_row, text="提示：双击/右键=复制该格；Ctrl+C/回车=复制整行；没选中行时点第二个按钮复制整张表。",
                  foreground='#888', font=("", 8, "italic")).pack(side='right')

        scroll = ttk.Scrollbar(win, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.place(relx=1.0, y=0, rely=1, anchor='ne', height=430)

        for item in tree.get_children():
            tree.delete(item)

        for missing in range(2, 9):
            own = 13 - missing
            rows = []
            for a in range(missing // 2 + 1):
                b = missing - a
                rows.append((a, b, _OPP_SPLIT_TABLE[missing][a]))
            rows.sort(key=lambda x: abs(x[0] - x[1]))
            cum = 0.0
            for i, (a, b, p) in enumerate(rows):
                cum += p
                prob_pct = p * 100
                cum_pct = cum * 100
                if i == 0:
                    tree.insert('', 'end', values=(
                        f"{own} 张", f"{missing} 张",
                        f"{a}-{b}",
                        f"{prob_pct:.2f}%",
                        f"≥{a}-{b}: {cum_pct:.2f}%",
                    ))
                else:
                    tree.insert('', 'end', values=(
                        "", "",
                        f"{a}-{b}",
                        f"{prob_pct:.2f}%",
                        f"≥{a}-{b}: {cum_pct:.2f}%",
                    ))

            tree.insert('', 'end', values=("", "", "", "", ""))

        for item in tree.get_children():
            tree.item(item, tags=())
        tree.tag_configure('highlight', background='#fff7ed')

        note = ttk.Label(win,
                         text="注：概率来自超几何分布公式 C(missing,a)·C(26−missing,13−a)/C(26,13)，对称分布已合并方向（如 3-2 含 2-3）。",
                         foreground='#666', font=("", 8, "italic"))
        note.pack(padx=10, pady=(0, 6), anchor='w')

        self._split_tree = tree
        self._split_refresh()

    def _split_refresh(self):
        if not hasattr(self, '_split_tree'):
            return
        own = self.split_var.get()
        if own < 4 or own > 12:
            return
        missing = 13 - own
        tree = self._split_tree
        tree.selection_remove(tree.selection())
        for item in tree.get_children():
            vals = tree.item(item, 'values')
            if vals and str(vals[0]).startswith(f"{own}"):
                tree.see(item)
                tree.selection_set(item)
                break
        self.split_detail_lbl.config(
            text=f"▶ 你方 {own} 张 → 对手 {missing} 张。最可能分布：{missing // 2 + missing % 2}-{missing // 2}",
            foreground='#006')

    def _show_rule_coverage_detail(self, rule_idx):
        if not self.atoms or not self.groups:
            messagebox.showinfo("提示", "请先计算")
            return
        n_vars = len(self.groups)
        rule = self.merge_rules[rule_idx]
        expr = rule['expr_var'].get().strip()
        if not expr:
            messagebox.showinfo("提示", "该规则表达式为空")
            return
        try:
            ms = self._get_merge_mask_set(expr, n_vars)
        except ValueError as e:
            messagebox.showerror("错误", f"表达式解析失败: {e}")
            return

        masks_in_atoms = {a['mask'] for a in self.atoms if a['weight'] > 0}
        actual_hit = sorted(ms & masks_in_atoms)
        total_prob = sum(a['prob'] for a in self.atoms if a['mask'] in actual_hit)
        atom_by_mask = {a['mask']: a for a in self.atoms}

        win = tk.Toplevel(self.root)
        win.title(f"规则{rule_idx+1} 覆盖详情: {expr}")
        win.geometry("560x440")

        top = ttk.Frame(win)
        top.pack(fill='x', padx=10, pady=(10, 4))
        ttk.Label(top, text=f"覆盖 {len(actual_hit)} 个mask   总概率={total_prob*100:.4f}%   表达式: {expr}",
                  font=("", 10, "bold"), foreground='#064').pack(anchor='w')

        mid_wrap = ttk.Frame(win)
        mid_wrap.pack(fill='both', expand=True, padx=10, pady=6)
        mid_canvas = tk.Canvas(mid_wrap, highlightthickness=0, borderwidth=0)
        mid_vsb = ttk.Scrollbar(mid_wrap, orient='vertical', command=mid_canvas.yview)
        mid_canvas.configure(yscrollcommand=mid_vsb.set)
        mid_canvas.pack(side='left', fill='both', expand=True)
        mid_vsb.pack(side='right', fill='y')
        mid_frame = ttk.Frame(mid_canvas)
        mid_canvas.create_window((0, 0), window=mid_frame, anchor='nw')

        mid_frame.bind('<Configure>',
                       lambda _e: mid_canvas.configure(scrollregion=mid_canvas.bbox('all')))
        mid_canvas.bind('<Configure>',
                       lambda e: mid_canvas.create_window(
                           (0, 0), window=mid_frame, anchor='nw', width=e.width))

        ttk.Label(mid_frame, text="mask", width=10, font=("", 9, "bold")).grid(row=0, column=0, padx=4, sticky='w')
        ttk.Label(mid_frame, text="概率 Pr", width=12, font=("", 9, "bold")).grid(row=0, column=1, padx=4, sticky='e')
        ttk.Label(mid_frame, text="命中组", font=("", 9, "bold")).grid(row=0, column=2, padx=4, sticky='w')
        ttk.Label(mid_frame, text="大牌", width=5, font=("", 9, "bold")).grid(row=0, column=3, padx=4, sticky='')
        ttk.Label(mid_frame, text="", width=3).grid(row=0, column=4)
        mid_frame.columnconfigure(2, weight=1)

        if not actual_hit:
            ttk.Label(mid_frame, text="(没有命中任何有分布的mask)",
                      foreground='#a00').grid(row=1, column=0, columnspan=5, pady=10)
        else:
            for ri, m in enumerate(actual_hit, start=1):
                a = atom_by_mask.get(m, {})
                hit = a.get('hit', [])
                hit_text = self._compress_hit_indices(hit)
                ttk.Label(mid_frame, text=f"{m:0{n_vars}b}", width=10).grid(row=ri, column=0, padx=4, sticky='w')
                ttk.Label(mid_frame, text=f"{a.get('prob', 0)*100:.4f}%", width=12).grid(row=ri, column=1, padx=4, sticky='e')
                ttk.Label(mid_frame, text=hit_text).grid(row=ri, column=2, padx=4, sticky='w')
                ttk.Button(mid_frame, text="👁", width=3,
                           command=lambda mm=m: self._show_samples(mm)).grid(row=ri, column=3, padx=4, sticky='')

        btms = ttk.Frame(win)
        btms.pack(fill='x', pady=(0, 10))
        ttk.Button(btms, text="关闭", command=win.destroy).pack()

    def _show_merge_rule_samples(self, rule_idx):
        if not self.atoms or not self.groups:
            messagebox.showinfo("提示", "请先计算")
            return
        n_vars = len(self.groups)
        rule = self.merge_rules[rule_idx]
        expr = rule['expr_var'].get().strip()
        if not expr:
            messagebox.showinfo("提示", "该规则表达式为空")
            return
        try:
            ms = self._get_merge_mask_set(expr, n_vars)
        except ValueError as e:
            messagebox.showerror("错误", f"表达式解析失败: {e}")
            return
        masks_in_atoms = {a['mask'] for a in self.atoms if a['weight'] > 0}
        actual_hit = ms & masks_in_atoms
        if not actual_hit:
            messagebox.showinfo("样例", "该规则覆盖的 mask 没有大牌组合样例")
            return
        self._show_samples_from_masks(actual_hit, title_suffix=f"规则{rule_idx+1}: {expr}")

    def _write_mask_rate_into_rule(self, mask, rate_str, n_vars):
        for rule in self.merge_rules:
            expr = rule['expr_var'].get().strip()
            if not expr:
                continue
            try:
                ms = self._get_merge_mask_set(expr, n_vars)
            except ValueError:
                continue
            if mask in ms:
                rule['rate_var'].set(rate_str)
                return True, False

        try:
            expr = simplify_masks_to_expr({mask}, n_vars)
        except Exception:
            return False, False
        if not expr:
            return False, False
        rule = self._add_merge_rule_row(expr=expr, rate=rate_str)
        self._render_step4(self.atoms, n_vars)
        return True, True

    def _show_samples(self, mask):
        self._show_samples_from_masks({mask}, title_suffix=f"mask={mask:0{len(self.groups or [])}b}")

    def _show_samples_from_masks(self, masks, title_suffix=""):
        matched = []
        total_w = 0
        hit_union = frozenset()
        hit_text_parts = []
        for m in sorted(masks):
            for cards_fs, w in self.mask_samples.get(m, []):
                matched.append((cards_fs, w))
                total_w += w
            hit_indices = []
            if self.groups:
                for i in range(len(self.groups)):
                    if (m >> i) & 1:
                        g = self.groups[i]
                        hit_union |= g.get('must_have', frozenset()) | g.get('avoid', frozenset())
                        hit_indices.append(i)
            hit_text_parts.append(
                f"mask={m:0{len(self.groups or [])}b}: {self._compress_hit_indices(hit_indices)}"
            )
        if not matched:
            messagebox.showinfo("样例", "没有大牌组合样例")
            return

        total_B = sum(ww for ml in self.mask_samples.values() for _, ww in ml)
        title = f"大牌示例 — {title_suffix}" if title_suffix else "大牌示例"
        extra = "覆盖 %d 个mask: %s" % (len(masks), ' ｜ '.join(hit_text_parts)) if hit_text_parts else ""
        mask_for_step4 = masks.copy() if len(masks) == 1 else None
        n_vars = len(self.groups) if self.groups else None
        self._render_samples(title, matched, total_w, total_B, hit_union, extra_text=extra,
                             mask_for_step4=next(iter(mask_for_step4)) if mask_for_step4 is not None else None,
                             n_vars=n_vars)


if __name__ == "__main__":
    root = tk.Tk()
    app = BridgeApp(root)
    root.mainloop()