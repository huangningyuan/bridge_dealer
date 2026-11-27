import tkinter as tk
from tkinter import ttk, messagebox
from itertools import combinations
from math import comb

SUITS = ['♠', '♥', '♦', '♣']
SUIT_COLORS = ['#000000', '#cc0000', '#cc0000', '#000000']
RANK_LABELS = ['A', 'K', 'Q', 'J', '10', '9', '8', '7', '6', '5', '4', '3', '2']
HCP_MAP = {0: 4, 1: 3, 2: 2, 3: 1, 4: 0}
HONOR_RANKS = [0, 1, 2, 3, 4]
NON_HONOR_RANKS = list(range(5, 13))
ACE_RANK = 0
TEN_RANK = 4
MAX_GROUPS = 6


def card_id(suit, rank):
    return suit * 13 + rank


def suit_of(cid):
    return cid // 13


def rank_of(cid):
    return cid % 13


def is_ace(cid):
    return rank_of(cid) == ACE_RANK


def is_ten(cid):
    return rank_of(cid) == TEN_RANK


def hcp_of(cid):
    return HCP_MAP.get(rank_of(cid), 0)


def card_label(cid):
    return SUITS[suit_of(cid)] + RANK_LABELS[rank_of(cid)]


class SuitCandidate:
    __slots__ = ('honor_set', 'honor_hcp', 'ace_count', 'fill_weight')

    def __init__(self, honor_set, honor_hcp, ace_count, fill_weight):
        self.honor_set = honor_set
        self.honor_hcp = honor_hcp
        self.ace_count = ace_count
        self.fill_weight = fill_weight


def enumerate_suit_candidates(excluded_cards, suit, shape_suit):
    available_honors = []
    small_count = 0
    for rank in range(13):
        cid = card_id(suit, rank)
        if cid in excluded_cards:
            continue
        if rank in HONOR_RANKS:
            available_honors.append(cid)
        else:
            small_count += 1

    result = []
    k_max = min(len(available_honors), shape_suit)
    for k in range(k_max + 1):
        fill_count = shape_suit - k
        if fill_count < 0 or fill_count > small_count:
            continue
        fill_w = comb(small_count, fill_count)
        for subset in combinations(available_honors, k):
            h_set = frozenset(subset)
            h_hcp = sum(hcp_of(c) for c in subset)
            h_ace = sum(1 for c in subset if is_ace(c))
            result.append(SuitCandidate(h_set, h_hcp, h_ace, fill_w))
    return result


def enumerate_all(excluded_cards, shape, target_hcp, ace_min, ace_max):
    suit_candidates = [enumerate_suit_candidates(excluded_cards, s, shape[s]) for s in range(4)]
    results = []

    def dfs(s, cur_hcp, cur_ace, cur_w, cur_cards):
        if s == 4:
            if cur_hcp != target_hcp:
                return
            if cur_ace < ace_min or cur_ace > ace_max:
                return
            results.append((cur_cards, cur_w))
            return

        for cand in suit_candidates[s]:
            nh = cur_hcp + cand.honor_hcp
            if nh > target_hcp:
                continue
            na = cur_ace + cand.ace_count
            if na > ace_max:
                continue
            dfs(s + 1, nh, na, cur_w * cand.fill_weight, cur_cards | cand.honor_set)

    dfs(0, 0, 0, 1, frozenset())
    return results


def compute_masked_weights(results, groups):
    n = len(groups)
    mask_w = {}
    mask_samples = {}
    total_B = 0
    for cards_fs, w in results:
        mask = 0
        for i, g in enumerate(groups):
            must_have = g.get('must_have', frozenset())
            avoid = g.get('avoid', frozenset())
            hit = must_have.issubset(cards_fs) and (avoid & cards_fs) == frozenset()
            if hit:
                mask |= 1 << i
        mask_w[mask] = mask_w.get(mask, 0) + w
        mask_samples.setdefault(mask, []).append((cards_fs, w))
        total_B += w
    for m in range(1 << n):
        mask_w.setdefault(m, 0)
        mask_samples.setdefault(m, [])
    return mask_w, total_B, mask_samples


def compute_atomic_table(mask_w, total_B, group_rates, else_rate, n_groups):
    atoms = []
    for mask in range(1 << n_groups):
        w = mask_w.get(mask, 0)
        prob = w / total_B if total_B > 0 else 0.0
        hit = [i for i in range(n_groups) if (mask >> i) & 1]
        hc = len(hit)
        if hc == 0:
            rate, rule = else_rate, "else"
        elif hc == 1:
            rate, rule = group_rates[hit[0]], f"自动=G{hit[0]+1}"
        else:
            hit_rates = [group_rates[i] for i in hit]
            if any(r == 100.0 for r in hit_rates):
                rate, rule = 100.0, "自动✓(含100%)"
            else:
                rate, rule = None, "手动★"
        atoms.append({'mask': mask, 'hit': hit, 'prob': prob, 'rate': rate, 'rule': rule, 'weight': w})
    return atoms


class BridgeApp:
    def __init__(self, root):
        self.root = root
        root.title("桥牌大牌分布概率计算器")
        root.geometry("1100x960")

        self.excluded = set()
        self.excl_buttons = {}
        self.shape_entries = []
        self.hcp_entry = None
        self.ace_entry = None
        self.ace_unlimited = None
        self.group_widgets = []
        self.groups_frame = None
        self.else_rate_entry = None
        self.atomic_entries = []
        self.atoms = None
        self.n_groups_ui = 0
        self.group_hcp_labels = []
        self.hcp_lbls = []

        self._build_excluded()
        self._build_constraints()
        self._build_groups()
        self._build_actions()
        self._build_results()

    # ── Step 1: 排除牌 ──
    def _build_excluded(self):
        f = ttk.LabelFrame(self.root, text=" Step 1: 排除 13 张牌 ", padding=5)
        f.grid(row=0, column=0, columnspan=6, sticky='we', padx=8, pady=4)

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

    def _clear_excl(self):
        for cid in list(self.excluded):
            self._toggle_excl(cid)

    # ── Step 2: 基本约束 ──
    def _build_constraints(self):
        f = ttk.LabelFrame(self.root, text=" Step 2: 基本约束 ", padding=5)
        f.grid(row=1, column=0, columnspan=6, sticky='we', padx=8, pady=4)

        ttk.Label(f, text="牌型:").grid(row=0, column=0, sticky='w', padx=2)
        self.shape_entries = []
        for s in range(4):
            ttk.Label(f, text=SUITS[s], foreground=SUIT_COLORS[s]).grid(row=0, column=s * 3 + 1, padx=2)
            e = ttk.Entry(f, width=4)
            e.grid(row=0, column=s * 3 + 2, padx=2)
            e.bind('<KeyRelease>', lambda ev: self._update_shape_sum())
            self.shape_entries.append(e)
        self.shape_sum_lbl = ttk.Label(f, text="(和=?)")
        self.shape_sum_lbl.grid(row=0, column=13, padx=4)

        ttk.Label(f, text="HCP:").grid(row=0, column=14, padx=2)
        self.hcp_entry = ttk.Entry(f, width=5)
        self.hcp_entry.grid(row=0, column=15, padx=2)
        self.hcp_entry.bind('<KeyRelease>', lambda ev: self._update_group_hcp_labels())

        ttk.Label(f, text="A 数:").grid(row=1, column=0, padx=2, sticky='w')
        self.ace_entry = ttk.Entry(f, width=4)
        self.ace_entry.grid(row=1, column=1, padx=2)
        self.ace_unlimited = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="不限", variable=self.ace_unlimited,
                        command=self._ace_toggle).grid(row=1, column=2, padx=2)
        self._ace_toggle()

    def _update_shape_sum(self):
        try:
            total = sum(int(e.get()) for e in self.shape_entries)
            color = 'green' if total == 13 else 'red'
            self.shape_sum_lbl.config(text=f"(和={total}{' ✓' if total == 13 else ''})", foreground=color)
        except ValueError:
            self.shape_sum_lbl.config(text="(和=?)", foreground='black')

    def _ace_toggle(self):
        self.ace_entry.config(state=('disabled' if self.ace_unlimited.get() else 'normal'))

    HONOR_LABELS = ['A', 'K', 'Q', 'J', '10']
    HONOR_RANKS_UI = [0, 1, 2, 3, 4]

    def _build_groups(self):
        self.groups_frame = ttk.LabelFrame(self.root, text=" Step 3: 关心大牌组 (每组: 必须包含的大牌 + 成功率) ", padding=5)
        self.groups_frame.grid(row=2, column=0, columnspan=6, sticky='we', padx=8, pady=4)

        suit_headers_frame = ttk.Frame(self.groups_frame)
        suit_headers_frame.grid(row=0, column=0, sticky='w', pady=(0, 2))
        ttk.Label(suit_headers_frame, text=" ", width=4).pack(side='left')
        for s in range(4):
            ttk.Label(suit_headers_frame, text=SUITS[s], foreground=SUIT_COLORS[s],
                      font=("", 10, "bold")).pack(side='left', padx=(6, 2))
            for lbl in self.HONOR_LABELS:
                ttk.Label(suit_headers_frame, text=lbl, width=2,
                          foreground=SUIT_COLORS[s]).pack(side='left')
        ttk.Label(suit_headers_frame, text="成功率(%)", font=("", 10, "bold")).pack(side='left', padx=(10, 0))

        for _ in range(1):
            self._add_group()

        bottom_frame = ttk.Frame(self.groups_frame)
        bottom_frame.grid(row=100, column=0, sticky='we', pady=3)
        self.add_group_btn = ttk.Button(bottom_frame, text="+ 添加一组 (最多6)", command=self._add_group)
        self.add_group_btn.pack(side='left', padx=4)

        ttk.Label(bottom_frame, text="未命中任何组的成功率:").pack(side='left', padx=(30, 2))
        self.else_rate_entry = ttk.Entry(bottom_frame, width=6)
        self.else_rate_entry.insert(0, "0")
        self.else_rate_entry.pack(side='left', padx=2)
        ttk.Label(bottom_frame, text="%").pack(side='left')
        ttk.Button(bottom_frame, text="👁 样例", width=6,
                   command=self._show_else_samples).pack(side='left', padx=(8, 0))

    def _add_group(self):
        if self.n_groups_ui >= MAX_GROUPS:
            messagebox.showinfo("提示", f"最多 {MAX_GROUPS} 组")
            return
        self.n_groups_ui += 1
        group_frame = ttk.Frame(self.groups_frame)
        group_frame.grid(row=self.n_groups_ui * 2 - 1, column=0, sticky='w', pady=(2, 0))

        must_row = ttk.Frame(group_frame)
        must_row.pack(side='top', anchor='w')
        ttk.Label(must_row, text=f"G{self.n_groups_ui}", width=3).pack(side='left')
        ttk.Label(must_row, text="必须有:", foreground='#15803d', font=("", 9, "bold")).pack(side='left', padx=(0, 2))
        suit_vars = self._build_honor_row(must_row, self._toggle_honor_btn, '#3b82f6')
        self.hcp_lbls.append(None)
        self.group_hcp_labels.append(ttk.Label(must_row, text="", width=12, foreground='#555', font=("", 9)))
        self.group_hcp_labels[-1].pack(side='left', padx=(6, 4))
        ttk.Label(must_row, text="成功率(%):").pack(side='left', padx=(2, 2))
        rate_var = tk.StringVar(value="0")
        ttk.Entry(must_row, width=6, textvariable=rate_var).pack(side='left')
        ttk.Button(must_row, text="👁 样例", width=6,
                   command=lambda idx=self.n_groups_ui - 1: self._show_group_samples(idx)).pack(side='left', padx=(6, 0))

        avoid_row = ttk.Frame(group_frame)
        avoid_row.pack(side='top', anchor='w', pady=(1, 0))
        ttk.Label(avoid_row, text="  ", width=3).pack(side='left')
        ttk.Label(avoid_row, text="且不能同时有:", foreground='#b91c1c', font=("", 9, "bold")).pack(side='left', padx=(0, 2))
        avoid_vars = self._build_honor_row(avoid_row, self._toggle_avoid_btn, '#ef4444')

        self.group_widgets.append({'suit_vars': suit_vars, 'avoid_vars': avoid_vars, 'rate_var': rate_var})
        self._refresh_group_buttons()
        self._update_group_hcp_labels()

    def _build_honor_row(self, parent, toggle_fn, active_color):
        suit_vars = []
        for s in range(4):
            rank_btns = []
            for ri in self.HONOR_RANKS_UI:
                v = tk.BooleanVar(value=False)
                lbl = self.HONOR_LABELS[ri]
                cid = card_id(s, ri)
                is_excl = cid in self.excluded
                btn = tk.Button(parent, text=lbl, width=2, height=1,
                                font=("", 11, "bold"),
                                fg='#999' if is_excl else SUIT_COLORS[s],
                                relief='raised', bd=2,
                                state='disabled' if is_excl else 'normal',
                                command=lambda sv=suit_vars, si=s, rii=ri, tc=active_color: toggle_fn(sv, si, rii, tc))
                btn.pack(side='left', padx=(3 if ri == 0 else 1, 0))
                rank_btns.append({'var': v, 'btn': btn, 'rank': ri, 'cid': cid})
            suit_vars.append(rank_btns)
        return suit_vars

    def _toggle_honor_btn(self, suit_vars, si, ri, active_color='#3b82f6'):
        entry = suit_vars[si][ri]
        if entry['cid'] in self.excluded:
            return
        new_val = not entry['var'].get()
        entry['var'].set(new_val)
        btn = entry['btn']
        if new_val:
            btn.config(relief='sunken', bd=2, bg=active_color, fg='white', activebackground='#2563eb')
        else:
            btn.config(relief='raised', bd=2, bg='SystemButtonFace',
                       fg=SUIT_COLORS[si], activebackground='#e0e0e0')
        self._update_group_hcp_labels()

    def _toggle_avoid_btn(self, suit_vars, si, ri, active_color='#ef4444'):
        entry = suit_vars[si][ri]
        if entry['cid'] in self.excluded:
            return
        new_val = not entry['var'].get()
        entry['var'].set(new_val)
        btn = entry['btn']
        if new_val:
            btn.config(relief='sunken', bd=2, bg=active_color, fg='white', activebackground='#dc2626')
        else:
            btn.config(relief='raised', bd=2, bg='SystemButtonFace',
                       fg=SUIT_COLORS[si], activebackground='#e0e0e0')

    def _refresh_group_buttons(self):
        for gw in self.group_widgets:
            for row in (gw['suit_vars'], gw['avoid_vars']):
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
                        else:
                            btn.config(state='normal', relief='raised',
                                       bg='SystemButtonFace', fg=SUIT_COLORS[si], bd=2)
        self._update_group_hcp_labels()

    def _update_group_hcp_labels(self):
        try:
            target = int(self.hcp_entry.get()) if self.hcp_entry.get().strip() else None
        except ValueError:
            target = None
        for i, gw in enumerate(self.group_widgets):
            if i >= len(self.group_hcp_labels):
                break
            must_hcp = 0
            for si in range(4):
                for ri in range(len(gw['suit_vars'][si])):
                    if gw['suit_vars'][si][ri]['var'].get():
                        must_hcp += hcp_of(gw['suit_vars'][si][ri]['cid'])
            lbl = self.group_hcp_labels[i]
            if target is None:
                lbl.config(text=f"must HCP={must_hcp}")
            elif must_hcp > target:
                lbl.config(text=f"must HCP={must_hcp} > {target} 超限!", foreground='#b91c1c')
            elif must_hcp == target:
                lbl.config(text=f"must HCP={must_hcp} = {target}", foreground='#15803d')
            else:
                lbl.config(text=f"must HCP={must_hcp} / {target}", foreground='#555')

    def _validate_and_enumerate(self):
        if len(self.excluded) != 13:
            messagebox.showwarning("提示", "请先在 Step 1 排除 13 张牌")
            return None
        try:
            shape = [int(e.get()) for e in self.shape_entries]
            hcp = int(self.hcp_entry.get())
            if sum(shape) != 13 or any(s < 0 for s in shape) or hcp < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("提示", "请先填写正确的牌型(四数和=13)和 HCP")
            return None
        if self.ace_unlimited.get():
            ace_min, ace_max = 0, 4
        else:
            try:
                av = int(self.ace_entry.get())
                ace_min = ace_max = av
            except ValueError:
                ace_min, ace_max = 0, 4
        results = enumerate_all(self.excluded, shape, hcp, ace_min, ace_max)
        return results

    def _open_samples_window(self, title, matched, total_w, total_B, hit_union, extra_text=""):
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
            merged[key] = merged.get(key, 0) + w

        top5 = sorted(merged.items(), key=lambda x: -x[1])[:5]
        pr = (total_w / total_B * 100) if total_B else 0

        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry("760x360")

        row_f = ttk.Frame(win)
        row_f.pack(fill='both', expand=True, padx=8, pady=8)

        header = f"命中组合 {len(matched):,} 种  (合并10后 {len(merged):,} 种)  " \
                 f"权重 {total_w:,}  在 |B|={total_B:,} 中占 {pr:.4f}%"
        if extra_text:
            header += "   " + extra_text
        ttk.Label(row_f, text=header, font=("", 10, "bold")).grid(
            row=0, column=0, columnspan=8, sticky='w', pady=(0, 6))

        headers = ["#", "♠", "♥", "♦", "♣"]
        for ci, h in enumerate(headers):
            c = '#000' if h in ('♠', '♣') else '#cc0000' if h in ('♥', '♦') else '#333'
            ttk.Label(row_f, text=h, foreground=c, font=("", 10, "bold")).grid(row=1, column=ci, padx=8, sticky='w')

        for idx, (key_cards, w_sum) in enumerate(top5):
            sample_row = 2 + idx
            ttk.Label(row_f, text=str(idx + 1), width=3).grid(row=sample_row, column=0, padx=4, sticky='w')
            for s in range(4):
                suit_cards = sorted([cid for cid in key_cards if suit_of(cid) == s], key=lambda c: rank_of(c))
                text = ' '.join(RANK_LABELS[rank_of(cid)] for cid in suit_cards) if suit_cards else '—'
                lbl = tk.Label(row_f, text=text, fg=SUIT_COLORS[s], font=("Consolas", 10, "bold"))
                lbl.grid(row=sample_row, column=s + 1, padx=8, sticky='w')

        ttk.Button(win, text="关闭", command=win.destroy).pack(pady=8)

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
        self._open_samples_window(f"G{idx+1} 大牌样例", matched, total_w, total_B, hit_union,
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
        self._open_samples_window("未命中任何组 — 大牌样例", matched, total_w, total_B, all_hit,
                                   extra_text=f"(一个关心组都没命中)")

    # ── 动作 & 结果 ──
    def _build_actions(self):
        f = ttk.Frame(self.root)
        f.grid(row=3, column=0, columnspan=6, pady=6)
        ttk.Button(f, text="▶ 计算总成功率", command=self._do_calc).pack()

    def _build_results(self):
        outer = ttk.LabelFrame(self.root, text=" 结果 ", padding=2)
        outer.grid(row=4, column=0, columnspan=6, sticky='nsew', padx=8, pady=4)
        self.root.rowconfigure(4, weight=1)
        self.root.columnconfigure(0, weight=1)

        self.res_canvas = tk.Canvas(outer, highlightthickness=0, borderwidth=0)
        self.res_scroll = ttk.Scrollbar(outer, orient='vertical', command=self.res_canvas.yview)
        self.results_frame = ttk.Frame(self.res_canvas)

        self.results_frame.bind(
            '<Configure>',
            lambda e: self.res_canvas.configure(scrollregion=self.res_canvas.bbox('all')))
        self.res_canvas.create_window((0, 0), window=self.results_frame, anchor='nw')
        self.res_canvas.configure(yscrollcommand=self.res_scroll.set)

        self.res_canvas.pack(side='left', fill='both', expand=True)
        self.res_scroll.pack(side='right', fill='y')

        def _on_mousewheel(event):
            self.res_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self.res_canvas.bind('<Enter>', lambda e: self.res_canvas.bind_all('<MouseWheel>', _on_mousewheel))
        self.res_canvas.bind('<Leave>', lambda e: self.res_canvas.unbind_all('<MouseWheel>'))

    # ── 收集关心组 ──
    def _collect_groups(self):
        groups = []
        rates = []
        for gw in self.group_widgets:
            must_have = set()
            for s in range(4):
                for ri in self.HONOR_RANKS_UI:
                    if gw['suit_vars'][s][ri]['var'].get():
                        must_have.add(card_id(s, ri))
            avoid = set()
            for s in range(4):
                for ri in self.HONOR_RANKS_UI:
                    if gw['avoid_vars'][s][ri]['var'].get():
                        avoid.add(card_id(s, ri))
            if must_have & avoid:
                messagebox.showerror("错误", "同一组里「必须有」和「不能同时有」有重复的大牌")
                return None
            try:
                r = float(gw['rate_var'].get().strip())
            except ValueError:
                messagebox.showerror("错误", f"G{len(groups)+1} 成功率不是有效数字")
                return None
            groups.append({'must_have': frozenset(must_have), 'avoid': frozenset(avoid)})
            rates.append(r)
        return groups, rates

    # ── 主计算 ──
    def _do_calc(self):
        if len(self.excluded) != 13:
            messagebox.showerror("错误", "请先选择正好 13 张排除牌")
            return

        try:
            shape = [int(e.get()) for e in self.shape_entries]
            if sum(shape) != 13 or any(s < 0 or s > 13 for s in shape):
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "牌型输入无效 (四张之和=13)")
            return

        try:
            hcp = int(self.hcp_entry.get())
            if hcp < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "HCP 必须是非负整数")
            return

        if self.ace_unlimited.get():
            ace_min, ace_max = 0, 4
        else:
            try:
                av = int(self.ace_entry.get())
                if not (0 <= av <= 4):
                    raise ValueError
                ace_min = ace_max = av
            except ValueError:
                messagebox.showerror("错误", "A 数必须是 0-4 的整数")
                return

        try:
            else_r = float(self.else_rate_entry.get())
        except ValueError:
            messagebox.showerror("错误", "else 成功率不是有效数字")
            return

        collected = self._collect_groups()
        if collected is None:
            return
        groups, group_rates = collected

        remaining = 52 - len(self.excluded)

        results = enumerate_all(self.excluded, shape, hcp, ace_min, ace_max)
        total_B = sum(w for _, w in results)

        mask_w, total_B, mask_samples = compute_masked_weights(results, groups)
        atoms = compute_atomic_table(mask_w, total_B, group_rates, else_r, len(groups))

        self.atoms = atoms
        self.mask_samples = mask_samples
        self.groups = groups
        self._render_results(remaining, total_B, atoms, len(groups))

    # ── 渲染结果 ──
    def _render_results(self, remaining, total_B, atoms, ng):
        for w in self.results_frame.winfo_children():
            w.destroy()
        self.atomic_entries = []
        self.total_lbl = None

        r = 0
        ttk.Label(self.results_frame,
                  text=f"剩余牌数: {remaining}    |B| = {total_B:,}   (满足牌型+HCP+A数的组合权重总和)",
                  font=("", 10, "bold")).grid(row=r, column=0, columnspan=9, sticky='w'); r += 1

        ttk.Separator(self.results_frame, orient='horizontal').grid(row=r, column=0, columnspan=9, sticky='we', pady=4); r += 1

        if ng == 0:
            ttk.Label(self.results_frame, text="（未设置关心大牌组，无需原子事件分解）").grid(row=r, column=0, sticky='w'); r += 1
            return

        headers = ["mask", "命中组", "概率 Pr", "成功率(%)", "规则", "大牌示例"]
        for col, h in enumerate(headers):
            ttk.Label(self.results_frame, text=h, font=("", 10, "bold")).grid(row=r, column=col, padx=4, sticky='w')
        r += 1

        for a in atoms:
            if a['mask'] == 0:
                hit_text = "(未命中任何组)"
            else:
                hit_text = ' + '.join(f'G{i + 1}' for i in a['hit'])

            mask_str = f"{a['mask']:0{ng}b}"
            prob_str = f"{a['prob'] * 100:.4f}%"

            ttk.Label(self.results_frame, text=mask_str).grid(row=r, column=0, padx=4, sticky='w')
            ttk.Label(self.results_frame, text=hit_text).grid(row=r, column=1, padx=4, sticky='w')
            ttk.Label(self.results_frame, text=prob_str).grid(row=r, column=2, padx=4, sticky='w')

            rate_entry = ttk.Entry(self.results_frame, width=8)
            if a['rate'] is not None:
                rate_entry.insert(0, f"{a['rate']:.1f}")
                if a['rule'].startswith("自动"):
                    rate_entry.config(state='readonly')
            rate_entry.grid(row=r, column=3, padx=2)

            ttk.Label(self.results_frame, text=a['rule']).grid(row=r, column=4, padx=4, sticky='w')

            has_samples = self.mask_samples and self.mask_samples.get(a['mask'])
            if has_samples:
                ttk.Button(self.results_frame, text="👁 查看 (最多5个)", width=14,
                           command=lambda m=a['mask']: self._show_samples(m)).grid(row=r, column=5, padx=4)
            else:
                ttk.Label(self.results_frame, text="—").grid(row=r, column=5, padx=4)

            self.atomic_entries.append({'mask': a['mask'], 'entry': rate_entry})
            r += 1

        ttk.Separator(self.results_frame, orient='horizontal').grid(row=r, column=0, columnspan=9, sticky='we', pady=4); r += 1

        ttk.Button(self.results_frame, text="↩ 读取并重新计算总成功率",
                   command=self._recalc_total).grid(row=r, column=0, columnspan=5, sticky='w'); r += 1

        self.total_lbl = ttk.Label(self.results_frame, text="★ 加权总成功率 = 待计算",
                                   font=("", 12, "bold"), foreground='#006')
        self.total_lbl.grid(row=r, column=0, columnspan=9, sticky='w', pady=4); r += 1

        self._recalc_total()

    def _show_samples(self, mask):
        samples = self.mask_samples.get(mask, [])
        if not samples:
            return

        hit_group_union = frozenset()
        if self.groups:
            for i in range(len(self.groups)):
                if (mask >> i) & 1:
                    g = self.groups[i]
                    hit_group_union |= g.get('must_have', frozenset()) | g.get('avoid', frozenset())

        sorted_samples = sorted(samples, key=lambda x: -x[1])[:5]

        win = tk.Toplevel(self.root)
        win.title(f"大牌示例 — mask={mask:0{len(self.groups or [])}b}")
        win.geometry("760x360")

        row_f = ttk.Frame(win)
        row_f.pack(fill='both', expand=True, padx=8, pady=8)

        ttk.Label(row_f, text=f"该原子事件共 {len(samples):,} 种不同大牌组合，"
                              f"权重 {sum(w for _, w in samples):,}",
                  font=("", 10, "bold")).grid(row=0, column=0, columnspan=8, sticky='w', pady=(0, 6))

        headers = ["#", "♠", "♥", "♦", "♣"]
        for ci, h in enumerate(headers):
            c = '#000' if h == '♠' or h == '♣' else '#cc0000' if h in ('♥', '♦') else '#333'
            ttk.Label(row_f, text=h, foreground=c, font=("", 10, "bold")).grid(row=1, column=ci, padx=8, sticky='w')

        for idx, (cards_fs, w) in enumerate(sorted_samples):
            sample_row = 2 + idx
            ttk.Label(row_f, text=str(idx + 1), width=3).grid(row=sample_row, column=0, padx=4, sticky='w')
            for s in range(4):
                suit_cards = sorted([cid for cid in cards_fs if suit_of(cid) == s], key=lambda c: rank_of(c))
                show_labels = []
                for cid in suit_cards:
                    rn = rank_of(cid)
                    if rn == TEN_RANK and cid not in hit_group_union:
                        continue
                    show_labels.append(RANK_LABELS[rn])
                text = ' '.join(show_labels) if show_labels else '—'
                lbl = tk.Label(row_f, text=text, fg=SUIT_COLORS[s], font=("Consolas", 10, "bold"))
                lbl.grid(row=sample_row, column=s + 1, padx=8, sticky='w')

        ttk.Button(win, text="关闭", command=win.destroy).pack(pady=8)

    # ── 从entry读取成功率并重新计算 ──
    def _recalc_total(self):
        if self.atoms is None:
            return
        total = 0.0
        for i, a in enumerate(self.atoms):
            try:
                val = float(self.atomic_entries[i]['entry'].get())
            except ValueError:
                self.total_lbl.config(text=f"★ 加权总成功率 = 错误: mask={a['mask']} 成功率无效",
                                      foreground='#c00')
                return
            total += a['prob'] * val
        if self.total_lbl:
            self.total_lbl.config(text=f"★ 加权总成功率 = {total:.4f}%", foreground='#006')


if __name__ == "__main__":
    root = tk.Tk()
    app = BridgeApp(root)
    root.mainloop()