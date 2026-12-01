import tkinter as tk
from math import comb
from tkinter import ttk, messagebox

from bridge_auto import (
    compute_lead_in_probability,
    HonorPattern, CondGroup, PlayPattern,
    cross_combine, compute_total_success_probability,
    aggregate_scenarios_by_mask, _pp_signature,
    build_tree_entries_for_json, deserialize_tree,
    _make_default_play_pattern,
)
from bridge_cards import (
    SUITS, SUIT_COLORS, RANK_LABELS, HONOR_RANKS, TEN_RANK, card_id, suit_of, rank_of, hcp_of, format_suit_display,
    enumerate_all, compute_masked_weights, compute_atomic_table,
)
from bridge_dist import _safe_eval_expr, exact_dist, not_worse
from bridge_logic import (
    eval_logic_expr, simplify_masks_to_terms, simplify_masks_to_expr,
)
from bridge_ui_config import (
    _save_play_types, _DEFAULT_PLAY_TYPES,
)


class BridgeAppStep4:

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

        mask_to_rate = {}
        mask_to_rate_idx = {}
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
            if not rate_txt:
                errors.append(f"规则 {i+1}: 成功率为空")
                continue
            try:
                rate = float(rate_txt)
            except ValueError:
                errors.append(f"规则 {i+1}: 成功率 '{rate_txt}' 不是数字")
                continue
            for m in ms:
                if m in mask_to_rate:
                    if abs(mask_to_rate[m] - rate) > 0.001:
                        msg = (f"mask {m:0{n_vars}b} 被规则 {i+1} (rate={rate}) 和 "
                               f"规则 {mask_to_rate_idx[m]+1} (rate={mask_to_rate[m]}) 以不同成功率覆盖冲突")
                        errors.append(msg)
                else:
                    mask_to_rate[m] = rate
                    mask_to_rate_idx[m] = i

        all_covered = set(mask_to_rate.keys())
        uncovered = masks_in_atoms - all_covered
        if uncovered:
            desc = ', '.join(f"{m:0{n_vars}b}" for m in sorted(uncovered))
        return (mask_to_rate, uncovered, errors)

    def _recalc_total(self):
        if self.atoms is None:
            return
        result = self._validate_merge_rules()
        if result is None:
            return
        mask_to_rate, uncovered, errors = result
        n_vars = len(self.groups)

        if errors:
            self.step4_total_lbl.config(text="❌ " + "; ".join(errors), foreground='#c00')
            return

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
        pps = rule.get('_pps')
        self._show_samples_from_masks(actual_hit, title_suffix=f"规则{rule_idx+1}: {expr}",
                                      play_patterns=pps)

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


    def _open_play_type_manager(self):
        win = tk.Toplevel(self.root)
        win.title("📋 打法名称管理")
        win.transient(self.root)
        win.resizable(False, False)

        frame = ttk.Frame(win, padding=10)
        frame.pack(fill='both', expand=True)

        ttk.Label(frame, text="每行一个打法名称：").pack(anchor='w')

        txt = tk.Text(frame, width=30, height=12, font=("", 11))
        txt.pack(pady=6)
        txt.insert('1.0', '\n'.join(self.play_type_list))

        def _save():
            raw = txt.get('1.0', 'end').splitlines()
            cleaned = [ln.strip() for ln in raw if ln.strip()]
            if not cleaned:
                messagebox.showerror("错误", "至少保留一个打法名称")
                return
            self.play_type_list = cleaned
            _save_play_types(cleaned)
            self._mark_dirty()
            win.destroy()

        btns = ttk.Frame(frame)
        btns.pack(fill='x', pady=(4, 0))
        ttk.Button(btns, text="重置为默认",
                   command=lambda: txt.delete('1.0', 'end') or txt.insert('1.0', '\n'.join(_DEFAULT_PLAY_TYPES))
                   ).pack(side='left')
        ttk.Button(btns, text="取消", width=8,
                   command=win.destroy).pack(side='right', padx=4)
        ttk.Button(btns, text="保存", width=8,
                   command=_save).pack(side='right')


    def _open_suit_dialog(self, suit_idx, shape_N, on_saved=None, target_mask=None):
        suit = suit_idx
        suit_len_N = shape_N[suit]
        if suit_len_N <= 0:
            messagebox.showinfo("提示", f"{SUITS[suit]} 北家 0 张，跳过")
            return

        focus_honors, suit_groups = self._get_suit_group_info(suit)

        win = tk.Toplevel(self.root)
        win.title(f"{SUITS[suit]} 花色打法配置 — 北 {suit_len_N} 张")
        win.transient(self.root)

        top = ttk.Frame(win, padding=4)
        top.pack(fill='x')

        if suit_groups:
            ttk.Label(top, text=f"Step 3 涉及 {len(suit_groups)} 组:", foreground='#006',
                      font=("", 9, "bold")).pack(side='left')
            for gi, g_mh, g_av in suit_groups:
                mh_t = '+'.join(RANK_LABELS[rank_of(c)] for c in sorted(g_mh)) or ''
                av_t = '+'.join(RANK_LABELS[rank_of(c)] for c in sorted(g_av)) or ''
                label = f"G{gi + 1}:[{mh_t}]" + (f" !{av_t}" if av_t else "")
                ttk.Label(top, text=label, foreground='#006').pack(side='left', padx=3)
            ttk.Label(top, text="  未选中的聚焦大牌视为小牌", foreground='#888', font=("", 8)
                      ).pack(side='left', padx=6)
        else:
            ttk.Label(top, text="Step 3 无约束 → 北家该花色大牌视为小牌，打法覆盖所有分布",
                      foreground='#b45309', font=("", 9, "bold")).pack(side='left')

        if suit_groups:
            va = self._validate_all()
            if va is None:
                win.destroy()
                return
            shape_min_v, shape_max_v, hcp_lo, hcp_hi, \
                ace_min, ace_max, keycard_min, keycard_max, \
                trump_suit, controls, _else_r, groups = va
            try:
                results = enumerate_all(
                    self.excluded, shape_min_v, shape_max_v,
                    hcp_lo, hcp_hi, ace_min, ace_max,
                    keycard_min, keycard_max, trump_suit, controls,
                )
            except Exception as e:
                messagebox.showerror("错误", f"枚举失败: {e}")
                win.destroy()
                return
            if not results:
                messagebox.showinfo("提示", "整手牌枚举无可用结果")
                win.destroy()
                return
            from collections import defaultdict
            agg = defaultdict(int)
            mask_by_honor = defaultdict(set)
            for cards_fs, w in results:
                my_honor = frozenset(
                    c for c in cards_fs
                    if suit_of(c) == suit and rank_of(c) in HONOR_RANKS
                    and c in focus_honors
                )
                mask = 0
                for gi, g in enumerate(groups):
                    mh = g.get('must_have', frozenset())
                    av = g.get('avoid', frozenset())
                    if mh.issubset(cards_fs) and av.isdisjoint(cards_fs):
                        mask |= (1 << gi)
                agg[my_honor] += w
                mask_by_honor[my_honor].add(mask)
            if not agg:
                messagebox.showinfo("提示", f"{SUITS[suit]} 聚焦枚举无可用结果")
                win.destroy()
                return
            s_in_S = sum(1 for c in self.excluded if suit_of(c) == suit)
            suit_out = 13 - s_in_S - suit_len_N
            patterns = []
            for honor_set, fw in agg.items():
                hp = HonorPattern(
                    suit=suit, honor_set=honor_set,
                    honor_hcp=sum(hcp_of(c) for c in honor_set),
                    suit_len_N=suit_len_N, suit_out=suit_out,
                    lead_in_p=compute_lead_in_probability(self.excluded, suit, suit_len_N),
                    fill_weight=fw, excluded_S=self.excluded, hit_mask=0,
                )
                hp.hit_mask = max(mask_by_honor.get(honor_set, {0}))
                patterns.append(hp)
            patterns.sort(key=lambda h: -h.fill_weight)
        else:
            s_in_S = sum(1 for c in self.excluded if suit_of(c) == suit)
            pool_size = 13 - s_in_S
            suit_out = pool_size - suit_len_N
            fw = comb(pool_size, suit_len_N)
            patterns = [HonorPattern(
                suit=suit, honor_set=frozenset(), honor_hcp=0,
                suit_len_N=suit_len_N, suit_out=suit_out,
                lead_in_p=compute_lead_in_probability(self.excluded, suit, suit_len_N),
                fill_weight=fw, excluded_S=self.excluded, hit_mask=0,
            )]

        if target_mask is not None and patterns and suit_groups:
            filtered = [hp for hp in patterns
                        if target_mask in mask_by_honor.get(hp.honor_set, set())]
            if not filtered:
                messagebox.showinfo("提示",
                    f"mask={target_mask:0{len(self.groups or [])}b} 在 {SUITS[suit]} 花色没有匹配的聚焦大牌组合，窗口将显示全部")
            else:
                patterns = filtered
                win.title(f"{SUITS[suit]} 花色打法配置 — 北 {suit_len_N} 张  mask={target_mask:0{len(self.groups or [])}b}")

        mine_in_suit = sorted(c for c in self.excluded if suit_of(c) == suit)

        list_frame = ttk.Frame(win)
        list_frame.pack(fill='both', expand=True, padx=6, pady=4)

        canvas = tk.Canvas(list_frame, highlightthickness=0)
        vsb = ttk.Scrollbar(list_frame, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')
        inner = ttk.Frame(canvas)
        inner_item = canvas.create_window((0, 0), window=inner, anchor='nw')
        inner.grid_columnconfigure(0, weight=1)

        inner.bind('<Configure>', lambda ev: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda ev: canvas.itemconfigure(inner_item, width=ev.width))

        def _on_wheel(ev):
            canvas.yview_scroll(int(-ev.delta / 120), 'units')
        canvas.bind('<Enter>', lambda e: canvas.bind_all('<MouseWheel>', _on_wheel))
        canvas.bind('<Leave>', lambda e: canvas.unbind_all('<MouseWheel>'))

        headers = ttk.Frame(inner)
        headers.grid(row=0, column=0, sticky='ew', padx=2, pady=2)
        if suit_groups:
            ttk.Label(headers, text="命中组", width=22, font=("", 9, "bold"), anchor='w').pack(side='left', padx=2)
        ttk.Label(headers, text="北家样例 (大牌+小牌x)", font=("", 9, "bold"), anchor='w').pack(side='left', padx=2)
        ttk.Label(headers, text="权重", width=6, font=("", 9, "bold"), anchor='e').pack(side='left', padx=4)
        ttk.Label(headers, text="打法", font=("", 9, "bold")).pack(side='left', padx=6, fill='x', expand=True)

        existing_pps = self.suit_play_patterns[suit]
        row_data = []

        for i, hp in enumerate(patterns):
            r = i + 1
            row_frame = ttk.Frame(inner)
            row_frame.grid(row=r, column=0, sticky='ew', padx=2, pady=2)

            check_var = tk.BooleanVar(value=False)
            ttk.Checkbutton(row_frame, variable=check_var).pack(side='left', padx=2)

            if suit_groups:
                hit_labels = []
                for _bit, (gi, g_mh, g_av) in enumerate(suit_groups):
                    if g_mh.issubset(hp.honor_set) and g_av.isdisjoint(hp.honor_set):
                        mh_t = '+'.join(RANK_LABELS[rank_of(c)] for c in sorted(g_mh)) or ''
                        av_t = '+'.join(RANK_LABELS[rank_of(c)] for c in sorted(g_av)) or ''
                        lbl = f"G{gi + 1}:[{mh_t}]" + (f" !{av_t}" if av_t else "")
                        hit_labels.append(lbl)
                hit_text = ', '.join(hit_labels) if hit_labels else '—'
                fg_color = '#006' if hit_labels else '#999'
                ttk.Label(row_frame, text=hit_text, width=22, anchor='w',
                          foreground=fg_color).pack(side='left', padx=2)

            display_text = format_suit_display(hp.honor_set, suit, hp.suit_len_N, focus_honors)
            tk.Label(row_frame, text=display_text, fg=SUIT_COLORS[suit],
                     font=("Consolas", 20, "bold")).pack(side='left', padx=(4, 8))
            ttk.Label(row_frame, text=str(hp.fill_weight), width=6, anchor='e').pack(side='left', padx=4)

            pp_frame = ttk.Frame(row_frame)
            pp_frame.pack(side='left', padx=4, fill='x', expand=True)
            pp_widgets = []
            plus_btn = [None]
            row_cov = [False]
            _update_cover_lbl = None

            def _row_on_edit():
                if not row_cov[0]:
                    row_cov[0] = True
                    if _update_cover_lbl:
                        _update_cover_lbl(row_cov, cover_lbl)

            def _add_pp_row(pf=pp_frame, ppw=pp_widgets, hp_cap=hp, on_edit=None):
                if on_edit is None:
                    on_edit = _row_on_edit
                pp_type = tk.StringVar(value='大牌顶张')
                lead_var = tk.StringVar(value='不限')
                st_var = tk.StringVar(value='')
                sl_var = tk.StringVar(value='')
                ft_var = tk.StringVar(value='')
                fl_var = tk.StringVar(value='')
                entry = {}
                adv_state = {
                    'cond_groups': [{
                        'suit_len_min': 0, 'suit_len_max': hp_cap.suit_out,
                        'must_have': set(), 'avoid': set(),
                    }],
                    'alt_suit_conds': [], 'cross_honor_conds': [],
                }

                row = ttk.Frame(pf)
                row.pack(anchor='w', pady=1)
                pp_combo = ttk.Combobox(row, textvariable=pp_type, width=10,
                             values=self.play_type_list, state='readonly')
                pp_combo.pack(side='left')
                ttk.Button(row, text="📋", width=2,
                           command=self._open_play_type_manager).pack(side='left', padx=1)
                lead_combo = ttk.Combobox(row, textvariable=lead_var, width=6,
                             values=['被首攻', '不被首攻', '不限'], state='readonly')
                lead_combo.pack(side='left', padx=2)
                ttk.Label(row, text="S:").pack(side='left')
                st_entry = ttk.Entry(row, textvariable=st_var, width=2)
                st_entry.pack(side='left')
                ttk.Label(row, text="/").pack(side='left')
                sl_entry = ttk.Entry(row, textvariable=sl_var, width=2)
                sl_entry.pack(side='left', padx=(0, 4))
                ttk.Label(row, text="F:").pack(side='left')
                ft_entry = ttk.Entry(row, textvariable=ft_var, width=2)
                ft_entry.pack(side='left')
                ttk.Label(row, text="/").pack(side='left')
                fl_entry = ttk.Entry(row, textvariable=fl_var, width=2)
                fl_entry.pack(side='left')

                def _wheel_to_canvas(*_):
                    return "break"
                def _make_wheel_handler(target):
                    def _h(ev):
                        canvas.yview_scroll(int(-ev.delta / 120), 'units')
                        return "break"
                    return _h
                for w in (pp_combo, lead_combo, st_entry, sl_entry, ft_entry, fl_entry):
                    w.bind('<MouseWheel>', _make_wheel_handler(canvas))

                def _open_advanced(pe_ref=entry, hp_c=hp_cap, r=row):
                    self._open_pp_advanced_dialog(r, suit, hp_c, pe_ref['adv_state'],
                                                  on_saved=pe_ref.get('on_saved'))
                ttk.Button(row, text="⚙️", width=2, command=_open_advanced).pack(side='left', padx=2)

                entry.update({
                    'hp': hp_cap,
                    'type_var': pp_type, 'lead_var': lead_var,
                    'st_var': st_var, 'sl_var': sl_var,
                    'ft_var': ft_var, 'fl_var': fl_var,
                    'adv_state': adv_state,
                    'is_default': True,
                })

                def _make_edit_handler(pe=entry):
                    def _h(*_a):
                        if pe.get('_suspend_trace', False):
                            return
                        pe['is_default'] = False
                        if on_edit:
                            on_edit()
                    return _h

                _h_edit = _make_edit_handler()
                pp_type.trace_add('write', _h_edit)
                lead_var.trace_add('write', _h_edit)
                st_var.trace_add('write', _h_edit)
                sl_var.trace_add('write', _h_edit)
                ft_var.trace_add('write', _h_edit)
                fl_var.trace_add('write', _h_edit)
                entry['on_saved'] = _h_edit

                def _remove(r=row, ppw_ref=ppw, ent=entry):
                    r.destroy()
                    if ent in ppw_ref:
                        ppw_ref.remove(ent)
                ttk.Button(row, text="✕", width=2, command=_remove).pack(side='left', padx=2)

                ppw.append(entry)
                return entry

            def _count_top_honors(hp_for_top):
                combined = set(mine_in_suit) | hp_for_top.honor_set
                count = 0
                for rank in range(5):
                    cid = card_id(suit, rank)
                    if cid in combined:
                        count += 1
                    else:
                        break
                suit_in_S = sum(1 for c in self.excluded if suit_of(c) == suit)
                max_NS = max(hp_for_top.suit_len_N, suit_in_S)
                if count > hp_for_top.suit_out:
                    return max_NS
                return min(count, max_NS)

            _add_pp_row()
            hs_tuple = tuple(sorted(hp.honor_set))
            matched_eps = [ep for ep in existing_pps if ep._hp_key is not None and ep._hp_key == hs_tuple]

            if matched_eps:
                for idx, ep in enumerate(matched_eps):
                    if idx > 0:
                        _add_pp_row()
                    pe = pp_widgets[idx]
                    pe['type_var'].set(ep.play_type)
                    pe['lead_var'].set(ep.lead_source)
                    pe['st_var'].set(str(ep.success_tricks))
                    pe['sl_var'].set(str(ep.success_losers))
                    pe['ft_var'].set(str(ep.fail_tricks))
                    pe['fl_var'].set(str(ep.fail_losers))
                    adv_new = {
                        'cond_groups': [
                            {
                                'suit_len_min': cg.suit_len_min,
                                'suit_len_max': cg.suit_len_max if cg.suit_len_max is not None else hp.suit_out,
                                'must_have': set(cg.must_have),
                                'avoid': set(cg.avoid),
                            }
                            for cg in ep.cond_groups
                        ],
                        'alt_suit_conds': [list(c) for c in ep.cond_groups[0].alt_suit_conds] if ep.cond_groups else [],
                        'cross_honor_conds': [list(c) for c in ep.cond_groups[0].cross_honor_conds] if ep.cond_groups else [],
                    }
                    pe['adv_state'] = adv_new
                    pe['is_default'] = False
                row_covered = True
            else:
                top_count = _count_top_honors(hp)
                if top_count > 0:
                    pe = pp_widgets[0]
                    pe['_suspend_trace'] = True
                    pe['type_var'].set('大牌顶张')
                    pe['lead_var'].set('不限')
                    pe['st_var'].set(str(top_count))
                    pe['sl_var'].set('0')
                    pe['ft_var'].set(str(top_count))
                    pe['fl_var'].set('0')
                    pe['_suspend_trace'] = False
                row_covered = False

            plus_btn[0] = ttk.Button(pp_frame, text="+", width=2)
            def _on_plus(pf=pp_frame, ppw=pp_widgets, hc=hp, pb_ref=plus_btn, oe=_row_on_edit):
                pb_ref[0].pack_forget()
                _add_pp_row(pf, ppw, hc, on_edit=oe)
                pb_ref[0].pack(anchor='w')
            plus_btn[0].config(command=_on_plus)
            plus_btn[0].pack(anchor='w')

            cover_lbl = tk.Label(row_frame, text="", width=16, anchor='e',
                                  font=("", 9, "bold"))
            cover_lbl.pack(side='left', padx=(4, 0))

            def _do_update_cover_lbl(cov, cl):
                if cov[0]:
                    cl.config(text="✓ 已配置", foreground='#16a34a')
                else:
                    cl.config(text="○ 默认大牌顶张", foreground='#888')

            row_cov[0] = row_covered
            _update_cover_lbl = lambda cov=None, cl=None: _do_update_cover_lbl(cov or row_cov, cl or cover_lbl)
            _do_update_cover_lbl(row_cov, cover_lbl)

            row_data.append({
                'hp': hp, 'check': check_var,
                'pp_widgets': pp_widgets,
                'covered': row_cov,
            })

        if suit_groups:
            hint_parts = [f"G{bi+1}=组{gi+1}" for bi, (gi, _gmh, _gav) in enumerate(suit_groups)]
            n_vars_total = max((hp.hit_mask.bit_length() for hp in patterns), default=len(suit_groups))
        else:
            hint_parts = []
            n_vars_total = 0

        batch_frame = ttk.LabelFrame(win, text="📝 批量应用（多选行 或 写表达式 → 自动匹配命中行）", padding=6)
        batch_frame.pack(fill='x', padx=6, pady=(0, 4))

        batch_expr_var = tk.StringVar(value='')
        batch_type_var = tk.StringVar(value='大牌顶张')
        batch_lead_var = tk.StringVar(value='不限')
        batch_st_var = tk.StringVar(value='')
        batch_sl_var = tk.StringVar(value='')
        batch_ft_var = tk.StringVar(value='')
        batch_fl_var = tk.StringVar(value='')
        batch_len_min_var = tk.StringVar(value='0')
        batch_len_max_var = tk.StringVar(value=str(suit_out))

        b_row1 = ttk.Frame(batch_frame)
        b_row1.pack(fill='x')
        if suit_groups:
            ttk.Label(b_row1, text="表达式:").pack(side='left')
            ttk.Entry(b_row1, textvariable=batch_expr_var, width=20).pack(side='left', padx=3)
            ttk.Label(b_row1, text=f"变量: {', '.join(hint_parts)}  支持: & | ^ ! ( )",
                      foreground='#888', font=("", 8)).pack(side='left', padx=4)
        else:
            ttk.Label(b_row1, text="（无 Step3 组，只能靠多选行）",
                      foreground='#888', font=("", 9)).pack(side='left')

        b_row2 = ttk.Frame(batch_frame)
        b_row2.pack(fill='x', pady=(4, 0))
        ttk.Label(b_row2, text="打法:").pack(side='left')
        ttk.Combobox(b_row2, textvariable=batch_type_var, width=10,
                     values=self.play_type_list, state='readonly').pack(side='left', padx=3)
        ttk.Button(b_row2, text="📋", width=2,
                   command=self._open_play_type_manager).pack(side='left')
        ttk.Label(b_row2, text="首攻:").pack(side='left')
        ttk.Combobox(b_row2, textvariable=batch_lead_var, width=6,
                     values=['被首攻', '不被首攻', '不限'], state='readonly').pack(side='left', padx=3)
        ttk.Label(b_row2, text="S:").pack(side='left')
        ttk.Entry(b_row2, textvariable=batch_st_var, width=2).pack(side='left')
        ttk.Label(b_row2, text="/").pack(side='left')
        ttk.Entry(b_row2, textvariable=batch_sl_var, width=2).pack(side='left', padx=(2, 6))
        ttk.Label(b_row2, text="F:").pack(side='left')
        ttk.Entry(b_row2, textvariable=batch_ft_var, width=2).pack(side='left')
        ttk.Label(b_row2, text="/").pack(side='left')
        ttk.Entry(b_row2, textvariable=batch_fl_var, width=2).pack(side='left', padx=(2, 6))

        b_row3 = ttk.Frame(batch_frame)
        b_row3.pack(fill='x', pady=(4, 0))
        ttk.Label(b_row3, text="西家单独张数:", foreground='#006').pack(side='left')
        ttk.Label(b_row3, text="最小").pack(side='left', padx=(6, 0))
        ttk.Entry(b_row3, textvariable=batch_len_min_var, width=3).pack(side='left')
        ttk.Label(b_row3, text="最大").pack(side='left', padx=(6, 0))
        ttk.Entry(b_row3, textvariable=batch_len_max_var, width=3).pack(side='left')

        b_row_mh = ttk.Frame(batch_frame)
        b_row_mh.pack(fill='x', pady=(2, 0))
        ttk.Label(b_row_mh, text="必须有:", foreground='#006', width=8).pack(side='left')
        batch_mh_vars = {}
        for rank in HONOR_RANKS:
            cid = card_id(suit, rank)
            v = tk.BooleanVar(value=False)
            batch_mh_vars[cid] = v
            ttk.Checkbutton(b_row_mh, text=RANK_LABELS[rank], variable=v).pack(side='left')

        b_row_av = ttk.Frame(batch_frame)
        b_row_av.pack(fill='x', pady=(2, 0))
        ttk.Label(b_row_av, text="不能有:", foreground='#006', width=8).pack(side='left')
        batch_av_vars = {}
        for rank in HONOR_RANKS:
            cid = card_id(suit, rank)
            v = tk.BooleanVar(value=False)
            batch_av_vars[cid] = v
            ttk.Checkbutton(b_row_av, text=RANK_LABELS[rank], variable=v).pack(side='left')

        other_suits = [SUITS[s] for s in range(4) if s != suit]
        batch_alt_suit_var = tk.StringVar(value='')
        batch_alt_lmin_var = tk.StringVar(value='')
        batch_alt_lmax_var = tk.StringVar(value='')
        batch_cross_suit_var = tk.StringVar(value='')
        batch_cross_mh_vars = {}
        batch_cross_av_vars = {}

        b_row_alt = ttk.Frame(batch_frame)
        b_row_alt.pack(fill='x', pady=(6, 0))
        ttk.Label(b_row_alt, text="跨花色张数:", foreground='#059').pack(side='left')
        ttk.Combobox(b_row_alt, textvariable=batch_alt_suit_var, width=4,
                     values=other_suits, state='readonly').pack(side='left', padx=(4, 0))
        ttk.Label(b_row_alt, text="min").pack(side='left', padx=(4, 0))
        ttk.Entry(b_row_alt, textvariable=batch_alt_lmin_var, width=3).pack(side='left')
        ttk.Label(b_row_alt, text="max").pack(side='left', padx=(4, 0))
        ttk.Entry(b_row_alt, textvariable=batch_alt_lmax_var, width=3).pack(side='left')

        b_row_cross = ttk.Frame(batch_frame)
        b_row_cross.pack(fill='x', pady=(2, 0))
        ttk.Label(b_row_cross, text="跨花色大牌:", foreground='#059').pack(side='left')
        cross_suit_combo = ttk.Combobox(b_row_cross, textvariable=batch_cross_suit_var, width=4,
                                        values=other_suits, state='readonly')
        cross_suit_combo.pack(side='left', padx=(4, 0))
        ttk.Label(b_row_cross, text="必须有:").pack(side='left', padx=(4, 0))
        cross_mh_row = ttk.Frame(b_row_cross)
        cross_mh_row.pack(side='left', padx=2)
        for rank in HONOR_RANKS:
            v = tk.BooleanVar(value=False)
            batch_cross_mh_vars[rank] = v
            ttk.Checkbutton(cross_mh_row, text=RANK_LABELS[rank], variable=v).pack(side='left')
        ttk.Label(b_row_cross, text="不能有:").pack(side='left', padx=(8, 0))
        cross_av_row = ttk.Frame(b_row_cross)
        cross_av_row.pack(side='left', padx=2)
        for rank in HONOR_RANKS:
            v = tk.BooleanVar(value=False)
            batch_cross_av_vars[rank] = v
            ttk.Checkbutton(cross_av_row, text=RANK_LABELS[rank], variable=v).pack(side='left')

        def _apply_batch():
            expr = batch_expr_var.get().strip()
            selected_rows = [rd for rd in row_data if rd['check'].get()]

            if selected_rows:
                targets = selected_rows
            elif expr and suit_groups:
                try:
                    covered_mask = eval_logic_expr(expr, n_vars_total)
                except Exception as e:
                    messagebox.showerror("表达式错误", str(e))
                    return
                targets = [rd for rd in row_data if covered_mask & (1 << rd['hp'].hit_mask)]
                if not targets:
                    messagebox.showinfo("提示", f"表达式命中 {bin(covered_mask)}，但没有匹配的行")
                    return
            else:
                messagebox.showinfo("提示", "请先勾选行 或 填写表达式")
                return

            batch_must = frozenset(cid for cid, v in batch_mh_vars.items() if v.get())
            batch_avoid = frozenset(cid for cid, v in batch_av_vars.items() if v.get())
            try:
                batch_lmin = int(batch_len_min_var.get() or 0)
                batch_lmax = int(batch_len_max_var.get() or 13)
            except ValueError:
                messagebox.showerror("错误", "西家张数范围必须是整数")
                return

            alt_conds = []
            av_suit_txt = batch_alt_suit_var.get().strip()
            if av_suit_txt:
                cs = SUITS.index(av_suit_txt)
                try:
                    alt_conds.append([cs, int(batch_alt_lmin_var.get() or 0), int(batch_alt_lmax_var.get() or 13)])
                except ValueError:
                    messagebox.showerror("错误", "跨花色张数必须是整数")
                    return

            cross_conds = []
            cv_suit_txt = batch_cross_suit_var.get().strip()
            if cv_suit_txt:
                cs = SUITS.index(cv_suit_txt)
                mh_set = [card_id(cs, rank) for rank, v in batch_cross_mh_vars.items() if v.get()]
                av_set = [card_id(cs, rank) for rank, v in batch_cross_av_vars.items() if v.get()]
                if mh_set or av_set:
                    cross_conds.append([cs, mh_set, av_set])

            for rd in targets:
                rd['check'].set(True)
                pe = rd['pp_widgets'][0]
                pe['type_var'].set(batch_type_var.get())
                pe['lead_var'].set(batch_lead_var.get())
                pe['st_var'].set(batch_st_var.get())
                pe['sl_var'].set(batch_sl_var.get())
                pe['ft_var'].set(batch_ft_var.get())
                pe['fl_var'].set(batch_fl_var.get())
                pe['adv_state']['suit_len_min'] = batch_lmin
                pe['adv_state']['suit_len_max'] = batch_lmax
                pe['adv_state']['must_have'] = set(batch_must)
                pe['adv_state']['avoid'] = set(batch_avoid)
                if alt_conds:
                    pe['adv_state']['alt_suit_conds'] = alt_conds
                if cross_conds:
                    pe['adv_state']['cross_honor_conds'] = cross_conds

            batch_expr_var.set('')
            batch_st_var.set('')
            batch_sl_var.set('')
            batch_ft_var.set('')
            batch_fl_var.set('')
            batch_len_min_var.set('0')
            batch_len_max_var.set('13')
            batch_alt_suit_var.set('')
            batch_alt_lmin_var.set('')
            batch_alt_lmax_var.set('')
            batch_cross_suit_var.set('')
            for v in batch_mh_vars.values():
                v.set(False)
            for v in batch_av_vars.values():
                v.set(False)
            for v in batch_cross_mh_vars.values():
                v.set(False)
            for v in batch_cross_av_vars.values():
                v.set(False)

        ttk.Button(b_row2, text="→ 应用到目标行", command=_apply_batch).pack(side='right')

        bottom = ttk.Frame(win, padding=4)
        bottom.pack(fill='x', side='bottom')

        mine_line = ttk.Frame(bottom)
        mine_line.pack(fill='x', pady=(0, 6))
        ttk.Label(mine_line, text=f"我方 {SUITS[suit]}:", font=("", 11, "bold"),
                  foreground='#c00').pack(side='left')
        mine_display = format_suit_display(mine_in_suit, suit, len(mine_in_suit), frozenset())
        tk.Label(mine_line, text=mine_display, fg=SUIT_COLORS[suit],
                 font=("Consolas", 22, "bold")).pack(side='left', padx=(6, 0))

        btn_row = ttk.Frame(bottom)
        btn_row.pack(fill='x')

        def save_and_close():
            new_pps = []
            for rd in row_data:
                hp = rd['hp']
                for pe in rd['pp_widgets']:
                    if pe.get('is_default', True):
                        continue
                    try:
                        st = int(pe['st_var'].get() or 0)
                        sl = int(pe['sl_var'].get() or 13)
                        ft = int(pe['ft_var'].get() or 0)
                        fl = int(pe['fl_var'].get() or 13)
                    except ValueError:
                        messagebox.showerror("错误", "赢墩/输墩数必须是整数")
                        return
                    adv = pe['adv_state']
                    raw_groups = adv.get('cond_groups') or [{
                        'suit_len_min': adv.get('suit_len_min', 0),
                        'suit_len_max': adv.get('suit_len_max', 13),
                        'must_have': adv.get('must_have', set()),
                        'avoid': adv.get('avoid', set()),
                    }]
                    alt_list = [tuple(c) for c in adv.get('alt_suit_conds', [])]
                    cross_list = [(c[0], tuple(c[1]), tuple(c[2])) for c in adv.get('cross_honor_conds', [])]
                    cg_list = []
                    for rg in raw_groups:
                        cg_list.append(CondGroup(
                            suit_len_min=rg.get('suit_len_min', 0),
                            suit_len_max=rg.get('suit_len_max', 13),
                            must_have=frozenset(rg.get('must_have', set())),
                            avoid=frozenset(rg.get('avoid', set())),
                            alt_suit_conds=list(alt_list),
                            cross_honor_conds=[list(c) for c in cross_list],
                        ))
                    pp = PlayPattern(
                        pattern_id=f"{SUITS[suit]}-{hp.label}-{len(new_pps)}",
                        play_type=pe['type_var'].get(),
                        lead_source=pe['lead_var'].get(),
                        cond_groups=cg_list,
                        group_expr=None,
                        success_tricks=st, success_losers=sl,
                        fail_tricks=ft, fail_losers=fl,
                        _hp_key=tuple(sorted(hp.honor_set)),
                    )
                    new_pps.append(pp)
            hs_keys_with_top = set()
            for pp in new_pps:
                if pp.play_type == '大牌顶张' and pp.success_losers == 0:
                    hs_keys_with_top.add(pp._hp_key)
            for rd in row_data:
                hp = rd['hp']
                hs_key = tuple(sorted(hp.honor_set))
                if hs_key in hs_keys_with_top:
                    continue
                default_pp = _make_default_play_pattern(hp)
                default_pp.pattern_id = f"{SUITS[suit]}-default-{len(new_pps)}"
                new_pps.append(default_pp)
            self.suit_play_patterns[suit] = new_pps
            self._mark_dirty()
            if on_saved:
                on_saved()
            win.destroy()

        ttk.Button(btn_row, text="💾 保存并返回", width=16, command=save_and_close).pack(side='right', padx=4)

        win.update_idletasks()
        req_w = win.winfo_reqwidth()
        req_h = win.winfo_reqheight()
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        w = max(960, min(req_w + 40, sw - 60))
        h = max(480, min(req_h + 30, sh - 80))
        x = max(30, (sw - w) // 2)
        y = max(20, (sh - h) // 2)
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.minsize(960, 400)
        win.event_generate('<Configure>', width=w, height=h)
        win.update_idletasks()


    def _run_auto_combination(self, shape_N, contract):
        target_tricks = contract['target_tricks']
        target_losers = contract['target_losers']

        va = self._validate_all()
        if va is None:
            return
        (shape_min_v, shape_max_v, hcp_lo, hcp_hi,
         ace_min, ace_max, keycard_min, keycard_max,
         trump_suit, controls, _else_r, step3_groups) = va

        try:
            west_hcp = int(self.auto_west_hcp_var.get())
        except (ValueError, tk.TclError):
            west_hcp = None

        results = enumerate_all(
            self.excluded, shape_min_v, shape_max_v, hcp_lo, hcp_hi,
            ace_min, ace_max, keycard_min, keycard_max,
            trump_suit, controls,
        )

        mask_w, total_B, mask_samples = compute_masked_weights(results, step3_groups)
        atoms = compute_atomic_table(mask_w, total_B, self.else_rate_entry.get() or '0', len(step3_groups))

        four_suit_patterns = []
        n_vars_by_suit = []
        for s in range(4):
            suit_len = shape_N[s]
            focus_honors, suit_groups = self._get_suit_group_info(s)
            n_vars_by_suit.append(len(suit_groups))
            if suit_len <= 0:
                four_suit_patterns.append([])
                continue
            hps = self._enumerate_suit_honor_patterns(
                s, suit_len, step3_groups, focus_honors,
                shape_min_v, shape_max_v, hcp_lo, hcp_hi,
                ace_min, ace_max, keycard_min, keycard_max,
                trump_suit, controls, west_hcp,
                precomputed_results=results,
            )
            four_suit_patterns.append(hps)

        if not any(four_suit_patterns):
            messagebox.showwarning("无结果", "没有任何花色可枚举")
            return

        scenarios, mask_trees = cross_combine(
            four_suit_patterns,
            self.suit_play_patterns,
            target_tricks, target_losers,
            n_vars_by_suit=n_vars_by_suit,
            all_results=results,
            step3_groups=step3_groups,
            excluded_S=self.excluded,
            west_hcp_target=west_hcp,
        )

        if not scenarios:
            messagebox.showwarning("无结果", "交叉组合后没有任何合法场景（可能大牌有重复）")
            return

        total_pct, (w_succ, w_total) = compute_total_success_probability(scenarios)

        mask_rates = aggregate_scenarios_by_mask(scenarios)
        mask_rate_map = {mr['mask']: mr['rate'] for mr in mask_rates}

        atoms_total_B = sum(mask_w.values())
        total_pct = 0.0
        for mask, w in mask_w.items():
            total_pct += (w / atoms_total_B) * mask_rate_map.get(mask, 0)

        self._auto_scenarios = scenarios
        self._auto_contract = self.auto_contract.get() if hasattr(self, 'auto_contract') else str(contract)
        self._auto_target_tricks = target_tricks
        self._auto_target_losers = target_losers
        self._auto_success_pct = total_pct
        self._auto_mask_trees = mask_trees
        self._auto_north_shape = shape_N

        self.atoms = atoms
        self.mask_samples = mask_samples
        self.groups = step3_groups
        self.ng_vars = len(step3_groups)

        self.sample_rates = {}
        self.merge_rules = []
        self._merge_vars = []

        hit_union = frozenset()
        for g in step3_groups:
            hit_union |= g['must_have']
            hit_union |= g['avoid']

        self._auto_mask_rates = {}
        for mr in mask_rates:
            self._auto_mask_rates[mr['mask']] = mr

        masks_in_atoms = {a['mask'] for a in atoms if a['weight'] > 0}

        play_groups = {}
        for mr in mask_rates:
            if mr['mask'] in masks_in_atoms:
                pp_sigs = tuple(_pp_signature(pp) for pp in mr['best_pps']) if mr['best_pps'] else ()
                pg = play_groups.setdefault(pp_sigs, {'masks': set(), 'rate_sum_w': 0.0, 'w_sum': 0.0, 'pps': mr['best_pps']})
                pg['masks'].add(mr['mask'])
                atom_w = mask_w.get(mr['mask'], 0)
                pg['rate_sum_w'] += mr['rate'] * atom_w
                pg['w_sum'] += atom_w

        n_vars = len(step3_groups)
        for pp_sigs, pg in play_groups.items():
            avg_rate = pg['rate_sum_w'] / pg['w_sum'] if pg['w_sum'] > 0 else 0.0
            terms = simplify_masks_to_terms(pg['masks'], n_vars)
            for term in terms:
                rule = self._add_merge_rule_row(expr=term, rate=str(round(avg_rate, 3)))
                rule['_pps'] = pg['pps']
                rule['_pp_sigs'] = pp_sigs

        prob_by_mask = {a['mask']: a['prob'] for a in atoms if a['weight'] > 0}
        all_masks = list(prob_by_mask.keys())
        def _rule_coverage(rule):
            expr = rule['expr_var'].get().strip()
            if not expr:
                return 0.0
            try:
                bits = eval_logic_expr(expr, n_vars)
            except ValueError:
                return 0.0
            total = 0.0
            for m in all_masks:
                if bits & (1 << m):
                    total += prob_by_mask[m]
            return total
        self.merge_rules.sort(key=_rule_coverage, reverse=True)

        self._render_step4(atoms, len(step3_groups))
        self._step4_refresh()
        self._mark_dirty()

        self.root.update_idletasks()
        req_w = max(self.main_inner.winfo_reqwidth() + 20, 720)
        req_h = min(max(self.main_inner.winfo_reqheight() + 40, 560), 900)
        self.root.geometry(f"{req_w}x{req_h}")

        if not self._auto_are_all_configured():
            messagebox.showinfo("半自动结果",
                f"🎯 半自动成功率 = {total_pct:.2f}%\n"
                f"（部分花色未配置打法，已自动用默认大牌顶张兜底）")

        self._mark_dirty()

    def _auto_are_all_configured(self):
        return all(self.suit_play_patterns[s] for s in range(4))

    def _collect_auto_result_for_json(self):
        trees = getattr(self, '_auto_mask_trees', None)
        if not trees:
            return None
        try:
            return {
                'version': 1,
                'contract': self._auto_contract,
                'target_tricks': self._auto_target_tricks,
                'target_losers': self._auto_target_losers,
                'north_shape': list(getattr(self, '_auto_north_shape', [])),
                'overall_rate': round(self._auto_success_pct, 4),
                'mask_rates': {str(k): {
                    'rate': round(v['rate'], 4),
                    'best_rate': round(v['best_rate'], 4),
                    'mask_w': int(v['mask_w']),
                } for k, v in (getattr(self, '_auto_mask_rates', {}) or {}).items()},
                'trees': build_tree_entries_for_json(
                    trees, self._auto_target_tricks, self._auto_target_losers),
            }
        except Exception:
            return None

    def _restore_auto_result_from_json(self, data):
        if not data or data.get('version') != 1:
            return False
        try:
            self._auto_contract = data.get('contract', '')
            self._auto_target_tricks = data.get('target_tricks', 0)
            self._auto_target_losers = data.get('target_losers', 0)
            self._auto_north_shape = data.get('north_shape', [])
            self._auto_success_pct = data.get('overall_rate', 0)
            self._auto_mask_rates = {}
            for k, v in data.get('mask_rates', {}).items():
                self._auto_mask_rates[int(k)] = v
            self._auto_mask_trees = {}
            for mask_str, entries in data.get('trees', {}).items():
                mask = int(mask_str)
                restored = []
                for e in entries:
                    restored.append({
                        'north_hs': e.get('north_hs', [[], [], [], []]),
                        'weight': e.get('weight', 0),
                        'tree': deserialize_tree(e.get('tree')),
                    })
                self._auto_mask_trees[mask] = restored
            self._auto_scenarios = []
            return True
        except Exception:
            return False

    def _auto_fill_step4_from_groups(self, group_data, contract):
        groups = []
        for gd in group_data:
            groups.append({
                'must_have': gd['must_have'],
                'avoid': gd['avoid'],
            })

        results = enumerate_all(
            self.excluded,
            [int(e.get()) for e in self.shape_min_entries],
            [int(e.get()) for e in self.shape_max_entries],
            int(self.hcp_min_entry.get()) if self.hcp_min_entry.get().strip() else 0,
            int(self.hcp_max_entry.get()) if self.hcp_max_entry.get().strip() else 40,
            0, 4,
        )
        total_B, mask_samples, atoms = compute_masked_weights(results, groups)
        atoms = compute_atomic_table(mask_samples, total_B, self.else_rate_entry.get() or '0', len(groups))

        self.atoms = atoms
        self.mask_samples = mask_samples
        self.groups = groups
        self.ng_vars = len(groups)
        self._merge_vars = []

        self._render_step4(atoms, len(groups))
        self._step4_refresh()

        self.merge_rules = []
        all_mask_w = {}
        for gd in group_data:
            mask = groups.index(groups[list(group_data).index(gd)]) if gd in groups else -1

        n_vars = len(groups)
        success_mask_set = set()
        failure_mask_set = set()
        for gi, gd in enumerate(group_data):
            if gd['success']:
                success_mask_set.add(1 << gi)
            else:
                failure_mask_set.add(1 << gi)

        def _add_rule(mask_set, rate):
            if not mask_set:
                return
            expr = simplify_masks_to_expr(mask_set, n_vars)
            self._add_merge_rule_row(expr=expr, rate=str(rate))

        _add_rule(success_mask_set, round(self._auto_success_pct, 4))
        if failure_mask_set:
            _add_rule(failure_mask_set, round(self._auto_success_pct - 1, 4)
                      if self._auto_success_pct > 0 else 0)

        if not failure_mask_set:
            pass

        self._render_step4(self.atoms, n_vars)
        self._step4_refresh()

        self._mark_dirty()