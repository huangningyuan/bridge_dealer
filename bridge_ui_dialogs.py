import tkinter as tk
from math import comb
from tkinter import ttk, messagebox

from bridge_auto import HonorPattern, parse_contract, compute_lead_in_probability
from bridge_cards import (
    SUITS, SUIT_COLORS, RANK_LABELS, HONOR_RANKS, card_id, suit_of, rank_of, hcp_of, card_text, format_suit_display,
    enumerate_all,
)
from bridge_dist import (
    _OPP_SPLIT_TABLE, exact_dist, not_worse, _safe_eval_expr, _suit_counts,
)
from bridge_ui_config import CONTRACT_NAMES, cum_k, exact_k


class BridgeAppDialogs:

    def _render_samples(self, title, matched, total_w, total_B, hit_union, extra_text="",
                        mask_for_step4=None, n_vars=None, play_patterns=None, all_masks=None,
                        west_hcp_target=None):
        if not matched:
            messagebox.showinfo("样例", "没有满足条件的大牌组合")
            return

        merged = {}
        for cards_fs, w in matched:
            key_cards = set()
            for cid in cards_fs:
                if cid in hit_union:
                    key_cards.add(cid)
            key = frozenset(key_cards)
            entry = merged.setdefault(key, {'weight': 0, 'first_cards': cards_fs})
            entry['weight'] += w

        topN = sorted(merged.items(), key=lambda kv: -kv[1]['weight'])[:self.sample_count]
        my_shape_lo = [int(e.get()) for e in self.shape_min_entries]
        my_shape_hi = [int(e.get()) for e in self.shape_max_entries]
        is_step4 = mask_for_step4 is not None or bool(all_masks)
        is_complete = len(merged) <= self.sample_count

        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry("")
        extra_cols = 4 if is_step4 else 0
        win.minsize(800 + 100 * extra_cols, 400)

        row_f = ttk.Frame(win)
        row_f.pack(fill='both', expand=True, padx=20, pady=20)

        s_hcp_val = sum(hcp_of(c) for c in self.excluded) if self.excluded else 0
        pr = (total_w / total_B * 100) if total_B else 0
        header = f"共 {len(merged):,}({len(matched):,}) 种组合  " \
                 f"权重 {total_w:,}  在 |B|={total_B:,} 中占 {pr:.4f}%"
        if extra_text:
            header += "   " + extra_text
        hdr_lbl = ttk.Label(row_f, text=header, font=("", 16, "bold"), foreground='#064',
                            wraplength=780, justify='left')
        hdr_lbl.grid(row=0, column=0, columnspan=5 + extra_cols, sticky='w', pady=(0, 2))

        n_hcp_set = set()
        for _, entry in merged.items():
            n_hcp_set.add(sum(hcp_of(c) for c in entry['first_cards']))
        if n_hcp_set:
            nh_min = min(n_hcp_set); nh_max = max(n_hcp_set)
            ew_range = sorted(40 - s_hcp_val - nh for nh in n_hcp_set)
            ew_lo = ew_range[0]; ew_hi = ew_range[-1]
            if west_hcp_target is not None:
                if ew_lo == ew_hi:
                    w_txt = west_hcp_target
                    e_txt = ew_lo - west_hcp_target
                else:
                    w_txt = f"{west_hcp_target}"
                    e_txt = f"{ew_lo - west_hcp_target}~{ew_hi - west_hcp_target}"
                hcp_header = (f"南 S HCP = {s_hcp_val}   北 N HCP = "
                              f"{nh_min if nh_min == nh_max else f'{nh_min}~{nh_max}'}   "
                              f"W HCP = {w_txt}   E HCP = {e_txt}")
            else:
                hcp_header = (f"南 S HCP = {s_hcp_val}   北 N HCP = "
                              f"{nh_min if nh_min == nh_max else f'{nh_min}~{nh_max}'}   "
                              f"EW 合计 HCP = {ew_lo if ew_lo == ew_hi else f'{ew_lo}~{ew_hi}'}")
            ttk.Label(row_f, text=hcp_header, font=("", 12), foreground='#b45309'
                      ).grid(row=1 if not (is_step4 and not is_complete) else 2,
                             column=0, columnspan=5 + extra_cols, sticky='w', pady=(0, 12))

        def _on_hdr_resize(ev=None):
            hdr_lbl.config(wraplength=max(300, hdr_lbl.winfo_width()))
        row_f.bind('<Configure>', _on_hdr_resize)

        show_rate_cols = False
        if is_step4 and not is_complete:
            ttk.Label(row_f,
                      text=f"⚠ 仅展示 top {self.sample_count}（共 {len(merged):,} 种），未覆盖全部组合，无法分别填写成功率",
                      foreground='#c00', font=("", 11, "bold")).grid(
                row=2, column=0, columnspan=5 + extra_cols, sticky='w', pady=(0, 6))

        header_row = 3 if (is_step4 and not is_complete) else 2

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
        if mask_for_step4 is not None:
            saved_map = self.sample_rates.get(mask_for_step4, {})
        elif all_masks:
            saved_map = {}
            for m in all_masks:
                rates_for_m = self.sample_rates.get(m, {})
                for ckey, rate in rates_for_m.items():
                    if ckey not in saved_map:
                        saved_map[ckey] = rate
        else:
            saved_map = {}
        for idx, (key_fs, entry) in enumerate(topN):
            w_sum = entry['weight']
            cards_fs = entry['first_cards']
            sample_row = header_row + 1 + idx * 2
            ttk.Label(row_f, text=str(idx + 1), width=6, font=("", 14)
                      ).grid(row=sample_row, column=0, padx=4, sticky='')
            shape_N_sample = [sum(1 for c in cards_fs if suit_of(c) == s) for s in range(4)]
            actual_mask = 0
            for gi, g in enumerate(self.groups or []):
                mh = g.get('must_have', frozenset())
                av = g.get('avoid', frozenset())
                if mh.issubset(cards_fs) and av.isdisjoint(cards_fs):
                    actual_mask |= (1 << gi)
            for s in range(4):
                suit_count = shape_N_sample[s]
                text = format_suit_display(cards_fs, s, suit_count, hit_union)
                tk.Label(row_f, text=text, fg=SUIT_COLORS[s], font=("Consolas", 26, "bold")).grid(
                    row=sample_row, column=s + 1, padx=8, pady=6, sticky='')
            suit_btn_row = sample_row + 1
            for s in range(4):
                btn_state = 'normal' if shape_N_sample[s] > 0 else 'disabled'
                ttk.Button(row_f, text=f"{SUITS[s]}→", width=5, state=btn_state,
                           command=lambda si=s, sm=actual_mask, sn=shape_N_sample:
                               self._open_suit_dialog(si, sn, target_mask=sm)
                           ).grid(row=suit_btn_row, column=s + 1, padx=8, pady=(0, 2), sticky='nsew')
            if show_rate_cols:
                ttk.Label(row_f, text=f"{w_sum:,}", font=("", 12)).grid(row=sample_row, column=5, padx=8, sticky='')
                ckey_full = ','.join(sorted(card_text(c) for c in cards_fs))
                key_cards = frozenset(c for c in cards_fs if c in hit_union)
                ckey_hit = ','.join(sorted(card_text(c) for c in key_cards))
                default_rate = saved_map.get(ckey_full)
                if default_rate is None:
                    default_rate = saved_map.get(ckey_hit)
                if default_rate is None and mask_for_step4 is not None:
                    dfs_rates = getattr(self, '_auto_mask_rates', None) or {}
                    dfs_r = dfs_rates.get(mask_for_step4, {}).get('rate')
                    if dfs_r is not None:
                        default_rate = f"{dfs_r:.2f}"
                if default_rate is None:
                    default_rate = '100'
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

        bottom_row = header_row + 1 + len(topN) * 2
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

        final_btns_row = btns_row + (1 if show_rate_cols else 0)

        if mask_for_step4 is not None and getattr(self, '_auto_scenarios', None) is not None:
            _rates = getattr(self, '_auto_mask_rates', {}) or {}
            dfs_rate = _rates.get(mask_for_step4, {}).get('rate', 0)
            ttk.Label(row_f, text=f"最优成功率: {dfs_rate:.2f}%",
                      font=("", 11, "bold"), foreground='#064').grid(
                row=final_btns_row, column=0, padx=8, sticky='w')
            if dfs_rate > 0:
                ttk.Button(row_f, text="🔬 查看打法",
                           command=lambda m=mask_for_step4: self._show_dfs_detail(m)).grid(
                    row=final_btns_row, column=1, columnspan=3, sticky='w', padx=8)

        shape_N = [(lo + hi) // 2 for lo, hi in zip(my_shape_lo, my_shape_hi)]
        suit_btn_row = final_btns_row + 1
        for s in range(4):
            btn_state = 'normal' if shape_N[s] > 0 else 'disabled'
            ttk.Button(row_f, text=f"{SUITS[s]}打法", state=btn_state,
                       command=lambda si=s: self._open_suit_dialog(si, shape_N)
                       ).grid(row=suit_btn_row, column=s, padx=4, sticky='w')

        ttk.Button(row_f, text="关闭", command=win.destroy).grid(
            row=suit_btn_row, column=4, columnspan=1 + extra_cols, sticky='e', pady=8)


    def _show_dfs_detail(self, mask):
        """弹出最优决策树窗口"""
        if getattr(self, '_auto_mask_trees', None) is None:
            messagebox.showinfo("提示", "请先运行自动分析")
            return

        mask_rates = getattr(self, '_auto_mask_rates', {}) or {}
        mask_mr = mask_rates.get(mask, {})
        overall_rate = mask_mr.get('rate', 0)
        mask_w = mask_mr.get('mask_w', 0)

        tree_entries = self._auto_mask_trees.get(mask, [])
        if not tree_entries:
            messagebox.showinfo("提示", "该 mask 没有可用的决策树数据")
            return

        from bridge_cards import SUITS, SUIT_COLORS, rank_of, suit_of

        suit_focus_honors = [frozenset() for _ in range(4)]
        for g in (getattr(self, 'groups', None) or []):
            for cid in g.get('must_have', frozenset()):
                s = suit_of(cid)
                suit_focus_honors[s] = suit_focus_honors[s] | frozenset({cid})
            for cid in g.get('avoid', frozenset()):
                s = suit_of(cid)
                suit_focus_honors[s] = suit_focus_honors[s] | frozenset({cid})

        win = tk.Toplevel(self.root)
        win.title(f"最优决策树 — mask={mask:0{len(self.groups or [])}b}")
        win.geometry("1100x750")
        win.transient(self.root)
        win.grab_set()

        from bridge_dfs import build_optimal_decision_tree
        from bridge_cards import card_text

        canvas = tk.Canvas(win, highlightthickness=0)
        scroll = ttk.Scrollbar(win, orient='vertical', command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.create_window((0, 0), window=inner, anchor='nw')
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side='left', fill='both', expand=True, padx=(16, 0), pady=4)
        scroll.pack(side='right', fill='y', pady=4)

        normalized = []
        top_sl = getattr(self, '_auto_north_shape', None) or []
        for entry in tree_entries:
            if isinstance(entry, dict):
                root = entry.get('tree')
                north_hs = [frozenset(entry.get('north_hs', [[], [], [], []])[s]) for s in range(4)]
                tot_w = entry.get('weight', 0)
            else:
                try:
                    hps, cands, tot_w = entry
                    root = build_optimal_decision_tree(
                        cands, self._auto_target_tricks, self._auto_target_losers)
                    north_hs = [frozenset(hps[s].honor_set) for s in range(4)]
                    if not top_sl:
                        top_sl = [hps[s].suit_len_N for s in range(4)]
                except Exception:
                    continue
            if root is None:
                continue
            normalized.append((root, north_hs, tot_w))

        from bridge_auto import serialize_tree
        merged = {}
        for root, north_hs, tot_w in normalized:
            tree_key = (str(serialize_tree(root)), round(root.get('node_rate', 0), 10))
            if tree_key not in merged:
                merged[tree_key] = (root, north_hs, 0.0)
            _, _, w0 = merged[tree_key]
            merged[tree_key] = (root, north_hs, w0 + tot_w)
        normalized = list(merged.values())

        hdr = (f"mask={mask:0{len(self.groups or [])}b}  共 {len(normalized)} 种不同打法场景")
        ttk.Label(win, text=hdr, font=("", 11, "bold"), foreground='#064',
                  justify='left', wraplength=1060).pack(padx=16, pady=(12, 6), anchor='w')

        for ei, (root, north_hs, tot_w) in enumerate(normalized):

            frame = ttk.LabelFrame(inner, padding=6)
            frame.pack(fill='x', padx=6, pady=4)

            if root and not root.get('is_leaf'):
                frame.config(text=f"组合 #{ei+1}  权重={tot_w:,.0f}  最优成功率={root['node_rate']*100:.2f}%")
            elif root and root.get('is_leaf'):
                if root.get('success'):
                    frame.config(text=f"组合 #{ei+1}  权重={tot_w:,.0f}  最优成功率=100.00% (所有花色自动成功)")
                else:
                    frame.config(text=f"组合 #{ei+1}  权重={tot_w:,.0f}  最优成功率=0.00%")
            else:
                frame.config(text=f"组合 #{ei+1}  权重={tot_w:,.0f}  无可行打法")

            RANKS = ['A', 'K', 'Q', 'J', 'T', '9', '8', '7', '6', '5', '4', '3', '2']
            RANK_CN = {'A':'顶张', 'K':'K', 'Q':'Q', 'J':'J', 'T':'T'}
            north_frames = []
            south_frames = []
            for s in range(4):
                suit_cards = [cid for cid in range(52) if cid // 13 == s]
                south_sorted = sorted([cid for cid in suit_cards if cid in self.excluded], key=rank_of)
                focus_hs = north_hs[s] & suit_focus_honors[s] if suit_focus_honors[s] else north_hs[s]
                north_sorted = sorted(list(focus_hs), key=rank_of)
                non_focus_honors = north_hs[s] - suit_focus_honors[s] if suit_focus_honors[s] else set()
                sl = top_sl[s] if s < len(top_sl) else len(north_hs[s])
                hidden_count = len(non_focus_honors) + (sl - len(north_hs[s]))
                focus_str = ''.join(RANKS[rank_of(c)] for c in north_sorted)
                if hidden_count > 0:
                    north_display = focus_str + 'x' * hidden_count
                else:
                    north_display = focus_str
                south_display = ''.join(RANKS[rank_of(c)] for c in south_sorted)
                north_frames.append((s, north_display))
                south_frames.append((s, south_display))

            ns_frame = ttk.Frame(frame)
            ns_frame.pack(fill='x', padx=4, pady=(2, 4))
            ttk.Label(ns_frame, text="北家:", foreground='#006', font=('', 12)).grid(row=0, column=0, sticky='e', padx=(0, 4))
            for col, (s, disp) in enumerate(north_frames):
                tk.Label(ns_frame, text=disp, fg=SUIT_COLORS[s],
                         font=('Consolas', 16, 'bold')).grid(row=0, column=col * 2 + 1, sticky='w')
                if col < 3:
                    ttk.Label(ns_frame, text=' ').grid(row=0, column=col * 2 + 2)
            ttk.Label(ns_frame, text="南家:", foreground='#a40', font=('', 12)).grid(row=1, column=0, sticky='e', padx=(0, 4))
            for col, (s, disp) in enumerate(south_frames):
                tk.Label(ns_frame, text=disp, fg=SUIT_COLORS[s],
                         font=('Consolas', 16, 'bold')).grid(row=1, column=col * 2 + 1, sticky='w')
                if col < 3:
                    ttk.Label(ns_frame, text=' ').grid(row=1, column=col * 2 + 2)

            txt = tk.Text(frame, height=16, wrap='none', font=('Consolas', 12),
                          bg='#fafafa', relief='solid', bd=1,
                          tabs=(96, 216, 312, 408, 504))
            txt.tag_configure('ok', foreground='#064')
            txt.tag_configure('fail', foreground='#a33')
            txt.tag_configure('h', foreground='#000', font=('Consolas', 12, 'bold'))
            txt.pack(fill='x', padx=4, pady=4)

            header = f"{'':>4}\t打法\t成功概率\t节点成功率\t剩余T/L\t→ 分支\n"
            txt.insert('end', header, 'h')

            def add_lines(node, depth=0):
                indent = "│  " * depth
                if node.get('is_leaf'):
                    ok = node.get('success', False)
                    label = '✅ 成功' if ok else '❌ 失败'
                    line = f"{indent}{'└→':>4}\t{label}\t\t\t{node.get('tricks_left','?')}/{node.get('losers_left','?')}\n"
                    txt.insert('end', line, 'ok' if ok else 'fail')
                    return

                pp = node['pp']
                pp_obj = pp.get('pp')
                if pp_obj:
                    action_str = f"{SUITS[node['suit']]} {pp_obj.play_type}"
                else:
                    action_str = f"{SUITS[node['suit']]} (默认)"

                raw_children = node.get('children')
                if raw_children is None:
                    succ = node.get('success_child') or {}
                    fail = node.get('fail_child')
                    raw_children = [succ]
                    if fail is not None:
                        raw_children.append(fail)
                children = [c for c in raw_children if c is not None]

                def _lbl(c):
                    if c.get('is_leaf'):
                        return '✅' if c.get('success') else '❌'
                    s = c.get('suit', -1)
                    return SUITS[s] if 0 <= s < 4 else '?'

                if len(children) == 0:
                    arrow = '→ —'
                elif len(children) == 1:
                    arrow = f"→ {_lbl(children[0])}"
                else:
                    arrow = ' / '.join(_lbl(c) for c in children)

                line = (f"{indent}{depth+1:>4}\t{action_str}\t"
                        f"{node['prob']*100:.1f}%\t"
                        f"{node['node_rate']*100:.2f}%\t"
                        f"{node['tricks_left']}/{node['losers_left']}\t"
                        f"{arrow}\n")
                txt.insert('end', line)
                for c in children:
                    add_lines(c, depth + 1)

            if root:
                add_lines(root)

            txt.config(state='disabled')

        ttk.Button(win, text="关闭", command=win.destroy).pack(pady=8)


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


    def _show_samples(self, mask):
        self._show_samples_from_masks({mask}, title_suffix=f"mask={mask:0{len(self.groups or [])}b}")

    def _show_samples_from_masks(self, masks, title_suffix="", play_patterns=None):
        matched = []
        total_w = 0
        all_hit_union = frozenset()
        hit_text_parts = []
        for m in sorted(masks):
            for cards_fs, w in self.mask_samples.get(m, []):
                matched.append((cards_fs, w))
                total_w += w
            hit_indices = []
            if self.groups:
                for i in range(len(self.groups)):
                    g = self.groups[i]
                    all_hit_union |= g.get('must_have', frozenset()) | g.get('avoid', frozenset())
                    if (m >> i) & 1:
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
        auto_trees = getattr(self, '_auto_mask_trees', None) or {}
        mask_for_step4 = next((m for m in sorted(masks) if m in auto_trees), None)
        n_vars = len(self.groups) if self.groups else None
        try:
            west_hcp_tgt = int(self.auto_west_hcp_var.get())
        except (ValueError, tk.TclError, AttributeError):
            west_hcp_tgt = None
        self._render_samples(title, matched, total_w, total_B, all_hit_union, extra_text=extra,
                             mask_for_step4=mask_for_step4,
                             all_masks=sorted(masks),
                             n_vars=n_vars, play_patterns=play_patterns,
                             west_hcp_target=west_hcp_tgt)

    # ── 半自动成功率计算 ──

    def _open_auto_calc_dialog(self):
        if len(self.excluded) != 13:
            messagebox.showerror("错误", "请先在 Step 1 选好 13 张排除牌（南家 S）")
            return
        if self.bridge_type_var.get() != 'mini':
            messagebox.showinfo("提示", "半自动计算建议在迷你桥牌模式下使用（精确牌型）")

        shape_N = []
        shape_valid = True
        for s in range(4):
            try:
                v = int(self.shape_min_entries[s].get())
                shape_N.append(v)
            except ValueError:
                shape_valid = False
                break
        if not shape_valid or sum(shape_N) != 13:
            messagebox.showerror("错误", "请先在 Step 2 填好精确的 13 张牌型（迷你桥牌模式）")
            return

        win = tk.Toplevel(self.root)
        win.title("🎯 半自动成功率计算")
        win.geometry("780x620")
        win.transient(self.root)

        top = ttk.Frame(win, padding=8)
        top.pack(fill='x')
        ttk.Label(top, text="定约:").pack(side='left')
        ttk.Combobox(top, textvariable=self.auto_contract, width=6,
                     values=CONTRACT_NAMES, state='readonly').pack(side='left', padx=4)

        try:
            s_hcp = sum(hcp_of(c) for c in self.excluded)
        except Exception:
            s_hcp = 0
        n_hcp_str = self.hcp_min_entry.get().strip()
        n_hcp = int(n_hcp_str) if n_hcp_str else 0

        hcp_info = ttk.Frame(win, padding=4)
        hcp_info.pack(fill='x', padx=8)

        def _update_east_hcp(*_args):
            try:
                w = int(self.auto_west_hcp_var.get())
                e = 40 - s_hcp - n_hcp - w
                if 0 <= e <= 40:
                    self.auto_east_hcp_var.set(str(e))
                else:
                    self.auto_east_hcp_var.set(f'{e} (超范围!)')
            except ValueError:
                self.auto_east_hcp_var.set('自动')

        ttk.Label(hcp_info, text=f"南 S HCP = {s_hcp}", foreground='#006', font=("", 10, "bold")
                  ).pack(side='left')
        ttk.Label(hcp_info, text="  |  ").pack(side='left')
        ttk.Label(hcp_info, text=f"北 N HCP = {n_hcp}", foreground='#006', font=("", 10, "bold")
                  ).pack(side='left')
        ttk.Label(hcp_info, text="  |  西 W HCP =").pack(side='left')
        west_entry = ttk.Entry(hcp_info, textvariable=self.auto_west_hcp_var, width=3)
        west_entry.pack(side='left')
        self.auto_west_hcp_var.trace_add('write', _update_east_hcp)
        west_entry.bind('<KeyRelease>', lambda ev: (_update_east_hcp(), self._mark_dirty()))
        ttk.Label(hcp_info, text="  →  东 E HCP =").pack(side='left')
        ttk.Label(hcp_info, textvariable=self.auto_east_hcp_var,
                  foreground='#0a7a0a', font=("", 10, "bold")).pack(side='left')

        if self.auto_west_hcp_var.get():
            _update_east_hcp()

        contract = parse_contract(self.auto_contract.get())
        info = ttk.LabelFrame(win, text="定约信息", padding=6)
        info.pack(fill='x', padx=8, pady=4)
        info_lbl = ttk.Label(info, font=("", 11, "bold"), foreground='#006')
        info_lbl.pack(anchor='w')
        hint_lbl = ttk.Label(win, foreground='#b45309', font=("", 9, "italic"))
        hint_lbl.pack(anchor='w', padx=8)

        def _refresh_contract_info(*_args):
            c = parse_contract(self.auto_contract.get())
            tt = c['target_tricks']
            tl = c['target_losers']
            ts = SUITS[c['trump_suit']] if c['trump_suit'] >= 0 else "无将"
            info_lbl.config(text=f"{c['level']} 阶 {ts}  |  需要赢 ≥ {tt} 墩  |  允许输 ≤ {tl} 墩")
            hint_lbl.config(text=f"注意: 成功判定 = 四花色合计赢墩 ≥ {tt} 且 四花色合计输墩 ≤ {tl}（赢墩撞车逻辑）")

        _refresh_contract_info()
        _contract_trace = self.auto_contract.trace_add('write', _refresh_contract_info)

        suits_frame = ttk.LabelFrame(win, text="四花色打法配置（点击按钮编辑各花色）", padding=6)
        suits_frame.pack(fill='x', padx=8, pady=6)

        suit_btn_refs = []
        for s in range(4):
            row = ttk.Frame(suits_frame)
            row.pack(fill='x', pady=3)
            ttk.Label(row, text=SUITS[s], foreground=SUIT_COLORS[s],
                      font=("", 12, "bold"), width=3).pack(side='left')
            ttk.Label(row, text=f"北张数={shape_N[s]}", width=10).pack(side='left', padx=2)
            btn = ttk.Button(row, text=f"编辑 打法 →",
                             command=lambda si=s: self._open_suit_dialog(si, shape_N, refresh_status))
            btn.pack(side='left', padx=4)
            status_lbl = ttk.Label(row, text="", foreground='#555')
            status_lbl.pack(side='left', padx=6)
            suit_btn_refs.append((s, btn, status_lbl))

        def refresh_status():
            for s, _, lbl in suit_btn_refs:
                pps = self.suit_play_patterns[s]
                if pps:
                    lbl.config(text=f"已配置 {len(pps)} 种打法")
                else:
                    lbl.config(text="未配置")

        refresh_status()

        action = ttk.Frame(win, padding=8)
        action.pack(fill='x', side='bottom')

        def _on_win_destroy(_ev=None):
            try:
                self.auto_contract.trace_remove('write', _contract_trace)
            except Exception:
                pass

        win.bind('<Destroy>', _on_win_destroy)
        ttk.Button(action, text="⟳ 刷新状态", command=refresh_status).pack(side='right', padx=2)
        ttk.Button(action, text="▶ 交叉组合并计算成功率", width=28,
                   command=lambda: [self._run_auto_combination(shape_N, contract),
                                    _on_win_destroy(), win.destroy()]).pack(side='right', padx=8)
        ttk.Button(action, text="✕ 取消", width=8,
                   command=lambda: [_on_win_destroy(), win.destroy()]).pack(side='right')

    def _extract_suit_constraints(self, suit):
        must_have = set()
        avoid = set()
        for gw in self.group_widgets:
            for ri in self.HONOR_RANKS_UI:
                if gw['suit_vars'][suit][ri]['var'].get():
                    must_have.add(card_id(suit, ri))
                if gw['avoid_vars'][suit][ri]['var'].get():
                    avoid.add(card_id(suit, ri))
        return frozenset(must_have), frozenset(avoid)

    def _get_suit_group_info(self, suit):
        suit_groups = []
        focus = set()
        for gi, gw in enumerate(self.group_widgets):
            g_mh = set()
            g_av = set()
            for ri in self.HONOR_RANKS_UI:
                if gw['suit_vars'][suit][ri]['var'].get():
                    cid = card_id(suit, ri)
                    g_mh.add(cid)
                    focus.add(cid)
                if gw['avoid_vars'][suit][ri]['var'].get():
                    cid = card_id(suit, ri)
                    g_av.add(cid)
                    focus.add(cid)
            if g_mh or g_av:
                suit_groups.append((gi, frozenset(g_mh), frozenset(g_av)))
        return frozenset(focus), suit_groups

    def _enumerate_suit_honor_patterns(self, suit, suit_len_N, step3_groups,
                                        focus_honors, shape_min_v, shape_max_v,
                                        hcp_lo, hcp_hi, ace_min, ace_max,
                                        keycard_min, keycard_max, trump_suit,
                                        controls, west_hcp=None,
                                        precomputed_results=None):
        from collections import defaultdict
        try:
            if precomputed_results is not None:
                results = precomputed_results
            else:
                results = enumerate_all(
                    self.excluded, shape_min_v, shape_max_v,
                    hcp_lo, hcp_hi, ace_min, ace_max,
                    keycard_min, keycard_max, trump_suit, controls,
                )
        except Exception:
            results = []
        if results:
            agg = defaultdict(int)
            mask_by_honor = defaultdict(set)
            all_h_by_key = {}
            for cards_fs, w in results:
                my_honor = frozenset(
                    c for c in cards_fs
                    if suit_of(c) == suit and rank_of(c) in HONOR_RANKS
                    and c in focus_honors
                )
                my_all_h = frozenset(
                    c for c in cards_fs
                    if suit_of(c) == suit and rank_of(c) in HONOR_RANKS
                )
                mask = 0
                for gi, g in enumerate(step3_groups):
                    mh = g['must_have']; av = g['avoid']
                    if mh.issubset(cards_fs) and av.isdisjoint(cards_fs):
                        mask |= (1 << gi)
                agg[my_honor] += w
                mask_by_honor[my_honor].add(mask)
                if my_honor not in all_h_by_key:
                    all_h_by_key[my_honor] = my_all_h
            if agg:
                s_in_S = sum(1 for c in self.excluded if suit_of(c) == suit)
                suit_out = 13 - s_in_S - suit_len_N
                patterns = []
                for honor_set, fw in agg.items():
                    hp = HonorPattern(
                        suit=suit, honor_set=honor_set,
                        honor_hcp=sum(hcp_of(c) for c in honor_set),
                        suit_len_N=suit_len_N, suit_out=suit_out,
                        lead_in_p=compute_lead_in_probability(self.excluded, suit, suit_len_N),
                        fill_weight=fw, excluded_S=self.excluded,
                        hit_mask=max(mask_by_honor.get(honor_set, {0})),
                        west_hcp_target=west_hcp,
                        mask_set=frozenset(mask_by_honor.get(honor_set, {0})),
                        all_honors=all_h_by_key.get(honor_set, honor_set),
                    )
                    patterns.append(hp)
                patterns.sort(key=lambda h: -h.fill_weight)
                return patterns
        s_in_S = sum(1 for c in self.excluded if suit_of(c) == suit)
        pool_size = 13 - s_in_S
        suit_out = pool_size - suit_len_N
        fw = comb(pool_size, suit_len_N)
        return [HonorPattern(
            suit=suit, honor_set=frozenset(), honor_hcp=0,
            suit_len_N=suit_len_N, suit_out=suit_out,
            lead_in_p=compute_lead_in_probability(self.excluded, suit, suit_len_N),
            fill_weight=fw, excluded_S=self.excluded, hit_mask=0,
            west_hcp_target=west_hcp, mask_set=frozenset({0}),
        )]


    def _compute_honor_sub_mask(self, honor_set, suit_groups):
        mask = 0
        for bit, (_gi, g_mh, g_av) in enumerate(suit_groups):
            if g_mh.issubset(honor_set) and g_av.isdisjoint(honor_set):
                mask |= (1 << bit)
        return mask

    def _open_pp_advanced_dialog(self, parent_row, suit, hp, adv_state, on_saved=None):
        win = tk.Toplevel(parent_row.winfo_toplevel())
        win.title(f"⚙️ 高级设置 — {SUITS[suit]} 打法")
        win.geometry("600x560")
        win.minsize(480, 400)
        win.transient(parent_row.winfo_toplevel())

        nb = ttk.Notebook(win)
        nb.pack(fill='both', expand=True, padx=6, pady=6)

        tab_self = ttk.Frame(nb, padding=6)
        nb.add(tab_self, text="📋 本花色条件（多组=或）")
        tab_self.columnconfigure(0, weight=1)
        tab_self.rowconfigure(2, weight=1)

        ttk.Label(tab_self, text=f"{SUITS[suit]} 北家(N): {format_suit_display(hp.all_honors, suit, hp.suit_len_N, hp.all_honors)}",
                  font=("", 10, "bold"), foreground='#006').grid(row=0, column=0, columnspan=6, sticky='w')
        s_in_S = sum(1 for c in hp.excluded_S if suit_of(c) == suit)
        w_pool = [c for c in range(13) if card_id(suit, c) not in hp.excluded_S and card_id(suit, c) not in hp.all_honors]
        w_pool_honors = [card_id(suit, r) for r in HONOR_RANKS if card_id(suit, r) not in hp.excluded_S and card_id(suit, r) not in hp.all_honors]
        ttk.Label(tab_self, text=f"庄家(S): {s_in_S}张  西家池(W+E分): {len(w_pool)}张  其中大牌: {' '.join(card_text(c) for c in w_pool_honors) if w_pool_honors else '无'}",
                  foreground='#666').grid(row=1, column=0, columnspan=6, sticky='w', pady=(0, 6))

        if 'cond_groups' not in adv_state:
            raw_smax = adv_state.get('suit_len_max')
            if raw_smax is None:
                raw_smax = hp.suit_out
            adv_state['cond_groups'] = [{
                'suit_len_min': adv_state.get('suit_len_min', 0),
                'suit_len_max': raw_smax,
                'must_have': set(adv_state.get('must_have', set())),
                'avoid': set(adv_state.get('avoid', set())),
            }]

        scroll_frame = ttk.Frame(tab_self)
        scroll_frame.grid(row=2, column=0, columnspan=6, sticky='nsew')
        scroll_frame.columnconfigure(0, weight=1)
        scroll_frame.rowconfigure(0, weight=1)

        canvas = tk.Canvas(scroll_frame, highlightthickness=0, borderwidth=0)
        canvas.grid(row=0, column=0, sticky='nsew')
        vsb = ttk.Scrollbar(scroll_frame, orient='vertical', command=canvas.yview)
        vsb.grid(row=0, column=1, sticky='ns')
        canvas.configure(yscrollcommand=vsb.set)

        groups_container = ttk.Frame(canvas)
        canvas_window = canvas.create_window((0, 0), window=groups_container, anchor='nw')

        def _on_configure(_event=None):
            canvas.configure(scrollregion=canvas.bbox('all'))
            canvas.itemconfig(canvas_window, width=canvas.winfo_width())
        groups_container.bind('<Configure>', _on_configure)
        canvas.bind('<Configure>', _on_configure)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-event.delta / 120), 'units')
        canvas.bind('<Enter>', lambda _e: canvas.bind_all('<MouseWheel>', _on_mousewheel))
        canvas.bind('<Leave>', lambda _e: canvas.unbind_all('<MouseWheel>'))

        group_widgets = []

        def _build_group(parent, g_data, idx):
            gf = ttk.LabelFrame(parent, text=f"条件组 {idx + 1}（与其他组 OR）", padding=4)
            gf.pack(fill='x', pady=3)

            row1 = ttk.Frame(gf)
            row1.pack(fill='x')
            ttk.Label(row1, text="西家张数:", foreground='#059').pack(side='left')
            lmin_v = tk.StringVar(value=str(g_data.get('suit_len_min', 0)))
            raw_max = g_data.get('suit_len_max')
            if raw_max is None:
                raw_max = hp.suit_out
            lmax_v = tk.StringVar(value=str(raw_max))
            ttk.Label(row1, text="min").pack(side='left', padx=(4, 0))
            ttk.Entry(row1, textvariable=lmin_v, width=3).pack(side='left')
            ttk.Label(row1, text="max").pack(side='left', padx=(4, 0))
            ttk.Entry(row1, textvariable=lmax_v, width=3).pack(side='left')

            mh_frame = ttk.Frame(gf)
            mh_frame.pack(fill='x', pady=(4, 0))
            ttk.Label(mh_frame, text="W:", width=6, foreground='#059', font=("", 9, "bold")).pack(side='left')
            mh_vars = {}
            for rank in HONOR_RANKS:
                cid = card_id(suit, rank)
                v = tk.BooleanVar(value=(cid in g_data.get('must_have', set())))
                mh_vars[cid] = v
                btn = ttk.Checkbutton(mh_frame, text=RANK_LABELS[rank], variable=v)
                if cid not in w_pool_honors:
                    btn.config(state='disabled')
                btn.pack(side='left')

            av_frame = ttk.Frame(gf)
            av_frame.pack(fill='x', pady=2)
            ttk.Label(av_frame, text="E:", width=6, foreground='#b91c1c', font=("", 9, "bold")).pack(side='left')
            av_vars = {}
            for rank in HONOR_RANKS:
                cid = card_id(suit, rank)
                v = tk.BooleanVar(value=(cid in g_data.get('avoid', set())))
                av_vars[cid] = v
                btn = ttk.Checkbutton(av_frame, text=RANK_LABELS[rank], variable=v)
                if cid not in w_pool_honors:
                    btn.config(state='disabled')
                btn.pack(side='left')

            for cid in mh_vars:
                def _mk_w_trace(c):
                    def _trace(*_):
                        if mh_vars[c].get():
                            av_vars[c].set(False)
                    return _trace
                mh_vars[cid].trace_add('write', _mk_w_trace(cid))
            for cid in av_vars:
                def _mk_e_trace(c):
                    def _trace(*_):
                        if av_vars[c].get():
                            mh_vars[c].set(False)
                    return _trace
                av_vars[cid].trace_add('write', _mk_e_trace(cid))

            for cid in list(mh_vars.keys()):
                if mh_vars[cid].get() and cid in av_vars and av_vars[cid].get():
                    av_vars[cid].set(False)

            def _remove():
                if len(group_widgets) <= 1:
                    messagebox.showinfo("提示", "至少保留一个条件组")
                    return
                gf.destroy()
                group_widgets.remove(entry)
                _renumber()

            btn_bar = ttk.Frame(gf)
            btn_bar.pack(fill='x', pady=(2, 0))
            ttk.Button(btn_bar, text="✕ 删除此组", width=12, command=_remove).pack(side='right')

            res_row = ttk.Frame(gf)
            res_row.pack(fill='x', pady=(4, 0))
            ttk.Label(res_row, text="📌 命中此条件 → 结果", foreground='#2563eb').pack(side='left')
            ttk.Label(res_row, text="赢墩:").pack(side='left', padx=(8, 0))
            res_t_v = tk.StringVar(value=str(g_data.get('result_tricks', '')) if g_data.get('result_tricks') is not None else '')
            ttk.Entry(res_row, textvariable=res_t_v, width=3).pack(side='left')
            ttk.Label(res_row, text="输墩:").pack(side='left', padx=(8, 0))
            res_l_v = tk.StringVar(value=str(g_data.get('result_losers', '')) if g_data.get('result_losers') is not None else '')
            ttk.Entry(res_row, textvariable=res_l_v, width=3).pack(side='left')

            entry = {
                'frame': gf, 'lmin': lmin_v, 'lmax': lmax_v,
                'mh_vars': mh_vars, 'av_vars': av_vars,
                'res_t': res_t_v, 'res_l': res_l_v,
                'remove': _remove,
            }
            group_widgets.append(entry)

        def _renumber():
            for i, gw in enumerate(group_widgets):
                gw['frame'].config(text=f"条件组 {i + 1}（与其他组 OR）")

        def _add_group_UI():
            _build_group(groups_container, {}, len(group_widgets))

        for g in adv_state['cond_groups']:
            _build_group(groups_container, g, len(group_widgets))

        ttk.Button(tab_self, text="+ 添加条件组（OR）", command=_add_group_UI).grid(
            row=4, column=0, columnspan=6, sticky='w', pady=4)

        def _collect_groups():
            result = []
            for gw in group_widgets:
                try:
                    lmin = int(gw['lmin'].get() or 0)
                    lmax_raw = gw['lmax'].get()
                    lmax = int(lmax_raw) if lmax_raw else hp.suit_out
                except ValueError:
                    messagebox.showerror("错误", "张数必须是整数")
                    return None
                mh = {cid for cid, v in gw['mh_vars'].items() if v.get()}
                av = {cid for cid, v in gw['av_vars'].items() if v.get()}
                r_t = None
                r_l = None
                t_raw = gw['res_t'].get().strip()
                l_raw = gw['res_l'].get().strip()
                if t_raw or l_raw:
                    try:
                        r_t = int(t_raw) if t_raw else 0
                        r_l = int(l_raw) if l_raw else 0
                    except ValueError:
                        messagebox.showerror("错误", "结果赢墩/输墩必须是整数")
                        return None
                result.append({
                    'suit_len_min': lmin, 'suit_len_max': lmax,
                    'must_have': mh, 'avoid': av,
                    'result_tricks': r_t, 'result_losers': r_l,
                })
            return result

        fb_row = ttk.LabelFrame(tab_self, text="🛟 全不命中时（兜底结果）", padding=4)
        fb_row.grid(row=3, column=0, columnspan=6, sticky='ew', pady=(6, 2))
        fb_inner = ttk.Frame(fb_row)
        fb_inner.pack(fill='x')
        fb = adv_state.get('fallback', {})
        ttk.Label(fb_inner, text="赢墩:").pack(side='left')
        fb_st_v = tk.StringVar(value=str(fb.get('success_tricks', 0)))
        ttk.Entry(fb_inner, textvariable=fb_st_v, width=3).pack(side='left')
        ttk.Label(fb_inner, text="输墩:").pack(side='left', padx=(8, 0))
        fb_sl_v = tk.StringVar(value=str(fb.get('success_losers', 0)))
        ttk.Entry(fb_inner, textvariable=fb_sl_v, width=3).pack(side='left')

        tab_other = ttk.Frame(nb, padding=6)
        nb.add(tab_other, text="🔗 跨花色条件")

        alt_frame = ttk.LabelFrame(tab_other, text="其他花色张数范围 (可多条)", padding=4)
        alt_frame.pack(fill='x', pady=4)
        alt_rows = []

        def _add_alt_row():
            r = ttk.Frame(alt_frame)
            r.pack(fill='x', pady=1)
            suit_combo = ttk.Combobox(r, values=[SUITS[s] for s in range(4) if s != suit], width=4, state='readonly')
            suit_combo.pack(side='left')
            ttk.Label(r, text="min").pack(side='left', padx=(4, 0))
            lmin_v = tk.StringVar(value='')
            ttk.Entry(r, textvariable=lmin_v, width=3).pack(side='left')
            ttk.Label(r, text="max").pack(side='left', padx=(4, 0))
            lmax_v = tk.StringVar(value='')
            ttk.Entry(r, textvariable=lmax_v, width=3).pack(side='left')
            ttk.Button(r, text="✕", width=2, command=r.destroy).pack(side='left', padx=6)
            alt_rows.append({'frame': r, 'suit_var': suit_combo, 'lmin': lmin_v, 'lmax': lmax_v})

        for cond in adv_state['alt_suit_conds']:
            _add_alt_row()
            last = alt_rows[-1]
            last['suit_var'].set(SUITS[cond[0]])
            last['lmin'].set(str(cond[1]))
            last['lmax'].set(str(cond[2]))

        ttk.Button(alt_frame, text="+ 添加张数条件", command=_add_alt_row).pack(anchor='w', pady=2)

        cross_frame = ttk.LabelFrame(tab_other, text="其他花色大牌条件 (可多条)", padding=4)
        cross_frame.pack(fill='x', pady=4)
        cross_rows = []

        def _add_cross_row():
            r = ttk.Frame(cross_frame)
            r.pack(fill='x', pady=2)
            suit_combo = ttk.Combobox(r, values=[SUITS[s] for s in range(4) if s != suit], width=4, state='readonly')
            suit_combo.pack(side='left')

            ttk.Label(r, text="必须有:").pack(side='left', padx=(4, 0))
            mh_row = ttk.Frame(r)
            mh_row.pack(side='left', padx=2)
            ttk.Label(r, text="不能有:").pack(side='left', padx=(8, 0))
            av_row = ttk.Frame(r)
            av_row.pack(side='left', padx=2)

            def _build_honor_checks():
                for w in mh_row.winfo_children() + av_row.winfo_children():
                    w.destroy()
                cs = SUITS.index(suit_combo.get()) if suit_combo.get() else -1
                mh_v.clear()
                av_v.clear()
                for rank in HONOR_RANKS:
                    cid = card_id(cs, rank) if cs >= 0 else -1
                    lbl = RANK_LABELS[rank]
                    v = tk.BooleanVar(value=False)
                    if cs >= 0:
                        mh_v[cid] = v
                    ttk.Checkbutton(mh_row, text=lbl, variable=v).pack(side='left')
                for rank in HONOR_RANKS:
                    cid = card_id(cs, rank) if cs >= 0 else -1
                    lbl = RANK_LABELS[rank]
                    v = tk.BooleanVar(value=False)
                    if cs >= 0:
                        av_v[cid] = v
                    ttk.Checkbutton(av_row, text=lbl, variable=v).pack(side='left')
                for cid in mh_v:
                    if cid in av_v:
                        def _mk_w_trace(c):
                            def _trace(*_):
                                if mh_v[c].get():
                                    av_v[c].set(False)
                            return _trace
                        mh_v[cid].trace_add('write', _mk_w_trace(cid))
                for cid in av_v:
                    if cid in mh_v:
                        def _mk_e_trace(c):
                            def _trace(*_):
                                if av_v[c].get():
                                    mh_v[c].set(False)
                            return _trace
                        av_v[cid].trace_add('write', _mk_e_trace(cid))
                for cid in list(mh_v.keys()):
                    if mh_v[cid].get() and cid in av_v and av_v[cid].get():
                        av_v[cid].set(False)

            mh_v = {}
            av_v = {}
            _build_honor_checks()
            suit_combo.bind('<<ComboboxSelected>>', lambda _e: _build_honor_checks())

            ttk.Button(r, text="✕", width=2, command=r.destroy).pack(side='left', padx=6)
            cross_rows.append({
                'frame': r, 'suit_var': suit_combo,
                'mh_vars': mh_v, 'av_vars': av_v,
            })

        for cond in adv_state['cross_honor_conds']:
            _add_cross_row()
            last = cross_rows[-1]
            last['suit_var'].set(SUITS[cond[0]])
            for cid in cond[1]:
                if cid in last['mh_vars']:
                    last['mh_vars'][cid].set(True)
            for cid in cond[2]:
                if cid in last['av_vars']:
                    last['av_vars'][cid].set(True)

        ttk.Button(cross_frame, text="+ 添加大牌条件", command=_add_cross_row).pack(anchor='w', pady=2)

        def on_save():
            groups_data = _collect_groups()
            if groups_data is None:
                return
            adv_state['cond_groups'] = groups_data
            if groups_data:
                adv_state['suit_len_min'] = groups_data[0]['suit_len_min']
                adv_state['suit_len_max'] = groups_data[0]['suit_len_max']
                adv_state['must_have'] = groups_data[0]['must_have']
                adv_state['avoid'] = groups_data[0]['avoid']

            is_multi = any(g.get('result_tricks') is not None for g in groups_data)
            adv_state['multi_mode'] = is_multi
            try:
                fb_st = int(fb_st_v.get() or 0)
                fb_sl = int(fb_sl_v.get() or 0)
            except ValueError:
                messagebox.showerror("错误", "兜底输赢墩必须是整数")
                return
            adv_state['fallback'] = {
                'success_tricks': fb_st, 'success_losers': fb_sl,
                'fail_tricks': 0, 'fail_losers': 0,
            }

            adv_state['alt_suit_conds'] = []
            for row in alt_rows:
                if not row['suit_var'].get():
                    continue
                cs = SUITS.index(row['suit_var'].get())
                try:
                    lmin = int(row['lmin'].get() or 0)
                    lmax = int(row['lmax'].get() or 13)
                except ValueError:
                    continue
                adv_state['alt_suit_conds'].append([cs, lmin, lmax])

            adv_state['cross_honor_conds'] = []
            for row in cross_rows:
                if not row['suit_var'].get():
                    continue
                cs = SUITS.index(row['suit_var'].get())
                mh_set = {cid for cid, v in row['mh_vars'].items() if v.get()}
                av_set = {cid for cid, v in row['av_vars'].items() if v.get()}
                adv_state['cross_honor_conds'].append([cs, list(mh_set), list(av_set)])

            win.destroy()
            if on_saved:
                on_saved()

        btn_row = ttk.Frame(win)
        btn_row.pack(fill='x', side='bottom', padx=6, pady=4)
        ttk.Button(btn_row, text="✅ 确定", width=10, command=on_save).pack(side='right', padx=4)