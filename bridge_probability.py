import json
import sys
import tkinter as tk
from itertools import combinations, product
from math import comb
from pathlib import Path
from tkinter import ttk, messagebox, filedialog

if getattr(sys, 'frozen', False):
    _APP_DIR = Path(sys.executable).parent
    HANDS_DIR = _APP_DIR / "hands"
else:
    _APP_DIR = Path(__file__).parent
    HANDS_DIR = _APP_DIR / "dist" / "hands"
DEFAULT_SAVE = HANDS_DIR / "default.json"

SUITS = ['♠', '♥', '♦', '♣']
SUIT_COLORS = ['#000000', '#cc0000', '#cc0000', '#000000']
RANK_LABELS = ['A', 'K', 'Q', 'J', '10', '9', '8', '7', '6', '5', '4', '3', '2']
HCP_MAP = {0: 4, 1: 3, 2: 2, 3: 1, 4: 0}
HONOR_RANKS = [0, 1, 2, 3, 4]
NON_HONOR_RANKS = list(range(5, 13))
ACE_RANK = 0
TEN_RANK = 4
MAX_GROUPS = 8


def card_id(suit, rank):
    return suit * 13 + rank


def suit_of(cid):
    return cid // 13


def rank_of(cid):
    return cid % 13


def is_ace(cid):
    return rank_of(cid) == ACE_RANK


SUIT_CHARS = ['s', 'h', 'd', 'c']
RANK_CHARS = ['A', 'K', 'Q', 'J', 'T', '9', '8', '7', '6', '5', '4', '3', '2']
_RANK_CHAR_TO_IDX = {c: i for i, c in enumerate(RANK_CHARS)}
_SUIT_CHAR_TO_IDX = {c: i for i, c in enumerate(SUIT_CHARS)}


def card_text(cid):
    return SUIT_CHARS[suit_of(cid)] + RANK_CHARS[rank_of(cid)]


def format_suit_display(cards_fs, suit, total_in_suit, hit_union=frozenset()):
    honor_chars = []
    for r in HONOR_RANKS:
        cid = suit * 13 + r
        if cid in cards_fs:
            if r == TEN_RANK and cid not in hit_union:
                continue
            honor_chars.append(RANK_LABELS[r])
    small_n = max(0, total_in_suit - len(honor_chars))
    parts = honor_chars + ['x'] * small_n
    return ' '.join(parts) if parts else '—'


def card_from_text(txt):
    if len(txt) != 2:
        raise ValueError(f"无效牌张: {txt}")
    s = _SUIT_CHAR_TO_IDX[txt[0].lower()]
    r = _RANK_CHAR_TO_IDX[txt[1].upper()]
    return card_id(s, r)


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


def compute_atomic_table(mask_w, total_B, else_rate, n_groups):
    atoms = []
    for mask in range(1 << n_groups):
        w = mask_w.get(mask, 0)
        prob = w / total_B if total_B > 0 else 0.0
        hit = [i for i in range(n_groups) if (mask >> i) & 1]
        hc = len(hit)
        if hc == 0:
            rate, rule = else_rate, "else"
        elif hc == 1:
            rate, rule = 100.0, f"自动=G{hit[0]+1}(默认100)"
        else:
            rate, rule = None, "手动★"
        atoms.append({'mask': mask, 'hit': hit, 'prob': prob, 'rate': rate, 'rule': rule, 'weight': w})
    return atoms


class LogicExprParser:
    """Parse boolean expression like 1||2, 1&!2, 1|(2&^3), variables are 1-indexed group numbers.
    Returns an AST that can be evaluated against a mask."""

    def __init__(self, text, n_vars):
        self.text = text
        self.n_vars = n_vars
        self.pos = 0

    def parse(self):
        self.pos = 0
        result = self._parse_or()
        self._skip_ws()
        if self.pos < len(self.text):
            raise ValueError(f"意外字符 at {self.pos}: '{self.text[self.pos:]}'")
        return result

    def _skip_ws(self):
        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1

    def _peek(self):
        self._skip_ws()
        if self.pos >= len(self.text):
            return ''
        return self.text[self.pos]

    def _consume(self, s):
        self._skip_ws()
        if not self.text.startswith(s, self.pos):
            raise ValueError(f"期望 '{s}' at {self.pos}")
        self.pos += len(s)

    def _parse_or(self):
        left = self._parse_xor()
        while self._peek() == '|':
            self._consume('|')
            if self._peek() == '|':
                self._consume('|')
            right = self._parse_xor()
            left = ('or', left, right)
        return left

    def _parse_xor(self):
        left = self._parse_and()
        while self._peek() == '^':
            self._consume('^')
            right = self._parse_and()
            left = ('xor', left, right)
        return left

    def _parse_and(self):
        left = self._parse_not()
        while self._peek() == '&':
            self._consume('&')
            right = self._parse_not()
            left = ('and', left, right)
        return left

    def _parse_not(self):
        if self._peek() == '!':
            self._consume('!')
            operand = self._parse_not()
            return ('not', operand)
        if self._peek() == '^':
            self._consume('^')
            operand = self._parse_not()
            return ('not', operand)
        return self._parse_primary()

    def _parse_primary(self):
        c = self._peek()
        if c == '(':
            self._consume('(')
            result = self._parse_or()
            self._consume(')')
            return result
        is_g = False
        if c.upper() == 'G':
            self._consume('G')
            is_g = True
        if self._peek().isdigit():
            start = self.pos
            while self.pos < len(self.text) and self.text[self.pos].isdigit():
                self.pos += 1
            n = int(self.text[start:self.pos])
            if not is_g and n == 0:
                return ('const', False)
            if not is_g and n == 1:
                return ('const', True)
            if n < 1 or n > self.n_vars:
                raise ValueError(f"组号 {n} 超出范围 1..{self.n_vars}")
            return ('var', n - 1)
        raise ValueError(f"无法解析 at {self.pos}: '{self.text[self.pos:]}'")


def _eval_ast(ast, mask):
    op = ast[0]
    if op == 'const':
        return ast[1]
    if op == 'var':
        idx = ast[1]
        return bool((mask >> idx) & 1)
    if op == 'not':
        return not _eval_ast(ast[1], mask)
    if op == 'and':
        return _eval_ast(ast[1], mask) and _eval_ast(ast[2], mask)
    if op == 'or':
        return _eval_ast(ast[1], mask) or _eval_ast(ast[2], mask)
    if op == 'xor':
        return _eval_ast(ast[1], mask) ^ _eval_ast(ast[2], mask)
    raise ValueError(f"未知 AST 节点: {op}")


def _adjust_ast_for_delete(ast, deleted_idx, new_n):
    op = ast[0]
    if op == 'var':
        idx = ast[1]
        if idx == deleted_idx:
            return ('const', False)
        if idx > deleted_idx:
            return ('var', idx - 1)
        return ast
    if op == 'not':
        inner = _adjust_ast_for_delete(ast[1], deleted_idx, new_n)
        if inner[0] == 'const':
            return ('const', not inner[1])
        return ('not', inner)
    if op in ('and', 'or', 'xor'):
        l = _adjust_ast_for_delete(ast[1], deleted_idx, new_n)
        r = _adjust_ast_for_delete(ast[2], deleted_idx, new_n)
        if l[0] == 'const' and r[0] == 'const':
            if op == 'and':
                return ('const', l[1] and r[1])
            if op == 'or':
                return ('const', l[1] or r[1])
            if op == 'xor':
                return ('const', l[1] ^ r[1])
        if l[0] == 'const':
            if op == 'and':
                return r if l[1] else ('const', False)
            if op == 'or':
                return ('const', True) if l[1] else r
            if op == 'xor':
                return ('not', r) if l[1] else r
        if r[0] == 'const':
            if op == 'and':
                return l if r[1] else ('const', False)
            if op == 'or':
                return ('const', True) if r[1] else l
            if op == 'xor':
                return ('not', l) if r[1] else l
        return (op, l, r)
    raise ValueError(f"未知 AST 节点: {op}")


def _ast_to_expr(ast, parent_prec=0):
    PREC = {'or': 1, 'xor': 2, 'and': 3, 'not': 4}
    op = ast[0]
    if op == 'var':
        return f"G{ast[1] + 1}"
    if op == 'const':
        return '1' if ast[1] else '0'
    if op == 'not':
        inner = _ast_to_expr(ast[1], PREC['not'])
        return f"!{inner}"
    if op in ('and', 'or', 'xor'):
        sym = {'and': '&', 'or': '||', 'xor': '^'}[op]
        cur_prec = PREC[op]
        left = _ast_to_expr(ast[1], cur_prec)
        right = _ast_to_expr(ast[2], cur_prec)
        if cur_prec < parent_prec:
            return f"({left}{sym}{right})"
        return f"{left}{sym}{right}"
    raise ValueError(f"未知 AST 节点: {op}")


def _parse_expr_to_ast(text, n_vars):
    if not text or not text.strip():
        raise ValueError("表达式为空")
    return LogicExprParser(text, n_vars).parse()


def eval_logic_expr(text, n_vars):
    """Return a bitmask where bit m is 1 iff mask=m satisfies the expression."""
    ast = _parse_expr_to_ast(text, n_vars)
    result = 0
    total = 1 << n_vars
    for m in range(total):
        if _eval_ast(ast, m):
            result |= 1 << m
    return result


def _count_bits(x):
    return bin(x).count('1')


def _merge_legal(a, b, n_vars, minterms_set):
    merged_mask = a['mask'] & b['mask']
    changed_bit = a['mask'] ^ b['mask']
    merged_dc = a['dc'] | b['dc'] | changed_bit
    term = {'mask': merged_mask, 'dc': merged_dc, 'covered': False}
    for combo in product([0, 1], repeat=_count_bits(merged_dc)):
        actual_mask = merged_mask
        dc_bits = [bi for bi in range(n_vars) if merged_dc & (1 << bi)]
        for idx, bit_val in enumerate(combo):
            if bit_val:
                actual_mask |= 1 << dc_bits[idx]
        if actual_mask not in minterms_set:
            return None
    return term


def _can_merge(a, b, n_vars):
    diff = a['mask'] ^ b['mask']
    diff &= ~(a['dc'] | b['dc'])
    if _count_bits(diff) != 1:
        return False
    return True


def _term_covers_mask(term, mask, n_vars):
    for b in range(n_vars):
        if term['dc'] & (1 << b):
            continue
        if (term['mask'] >> b) & 1 != (mask >> b) & 1:
            return False
    return True


def _prime_implicants(minterms, n_vars):
    minterms_set = set(minterms)
    groups = {}
    for m in minterms:
        bc = _count_bits(m)
        groups.setdefault(bc, []).append({'mask': m, 'dc': 0, 'covered': False})

    all_primes = []
    while groups:
        group_keys = sorted(groups.keys())
        new_groups = {}
        merged_set = set()
        for ki in group_keys:
            for kj in group_keys:
                if kj <= ki:
                    continue
                if kj - ki != 1:
                    continue
                for pi in groups[ki]:
                    for pj in groups[kj]:
                        if _can_merge(pi, pj, n_vars):
                            pi['covered'] = True
                            pj['covered'] = True
                            mt = _merge_legal(pi, pj, n_vars, minterms_set)
                            if mt is None:
                                continue
                            key = (mt['mask'], mt['dc'])
                            if key not in merged_set:
                                merged_set.add(key)
                                new_bc = _count_bits(mt['mask'] & ~mt['dc'])
                                new_groups.setdefault(new_bc, []).append(mt)
        for k in group_keys:
            for p in groups[k]:
                if not p['covered']:
                    all_primes.append(p)
        groups = new_groups
    return all_primes


def _essence_and_selection(primes, minterms, n_vars):
    cover_count = {}
    minterm_covers = {}
    for pi, term in enumerate(primes):
        covers = set()
        for m in minterms:
            if _term_covers_mask(term, m, n_vars):
                covers.add(m)
        for m in covers:
            minterm_covers.setdefault(m, set()).add(pi)
        cover_count[pi] = covers

    selected = set()
    uncovered = set(minterms)
    while uncovered:
        essential = None
        for m in list(uncovered):
            candidates = minterm_covers.get(m, set())
            if len(candidates) == 1:
                essential = candidates.pop()
                break
        if essential is None:
            break
        selected.add(essential)
        for m in cover_count[essential]:
            uncovered.discard(m)

    while uncovered:
        best_pi = None
        best_cover = -1
        for pi in range(len(primes)):
            if pi in selected:
                continue
            cov = len(cover_count[pi] & uncovered)
            if cov > best_cover:
                best_cover = cov
                best_pi = pi
        if best_pi is None or best_cover == 0:
            break
        selected.add(best_pi)
        for m in cover_count[best_pi]:
            uncovered.discard(m)

    return selected


def simplify_masks_to_expr(mask_set, n_vars):
    """Minimal sum-of-products expression for given mask_set over n_vars variables (G1..Gn)."""
    if not mask_set:
        return "0"
    if mask_set == set(range(1 << n_vars)):
        return "1"

    primes = _prime_implicants(list(mask_set), n_vars)
    selected_indices = _essence_and_selection(primes, list(mask_set), n_vars)
    if not selected_indices:
        return "0"

    def format_term(term):
        parts = []
        for b in range(n_vars):
            if term['dc'] & (1 << b):
                continue
            name = f"G{b+1}"
            if term['mask'] & (1 << b):
                parts.append(name)
            else:
                parts.append(f"!{name}")
        return "&".join(parts) if parts else "1"

    prime_exprs = []
    for pi in sorted(selected_indices):
        prime_exprs.append(format_term(primes[pi]))

    if len(prime_exprs) == 1:
        return prime_exprs[0]
    return "||".join(prime_exprs)


class BridgeApp:
    def __init__(self, root):
        self.root = root
        root.title("桥牌大牌分布概率计算器")
        root.geometry("1100x960")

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
        self.sample_count = 10
        self._dirty = False
        self._auto_save_job = None
        self.merge_rules = []

        self._build_excluded()
        self._build_constraints()
        self._build_groups()
        self._build_actions()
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

    # ── Step 1: 排除牌 ──
    def _build_excluded(self):
        f = self._make_collapsible(self.main_inner, " Step 1: 排除 13 张牌 ", row=0)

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
        for cid in list(self.excluded):
            self._toggle_excl(cid)

    # ── Step 2: 基本约束 ──
    def _build_constraints(self):
        f = self._make_collapsible(self.main_inner, " Step 2: 基本约束 ", row=1)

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
        self.hcp_entry.bind('<KeyRelease>', lambda ev: self._check_target_rollback())

        ttk.Label(f, text="A 数:").grid(row=1, column=0, padx=2, sticky='w')
        self.ace_entry = ttk.Entry(f, width=4)
        self.ace_entry.grid(row=1, column=1, padx=2)
        self.ace_unlimited = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="不限", variable=self.ace_unlimited,
                        command=self._ace_toggle).grid(row=1, column=2, padx=2)
        self.ace_entry.bind('<KeyRelease>', lambda ev: self._check_target_rollback())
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
        self._mark_dirty()
        self._check_target_rollback()

    def _check_target_rollback(self):
        try:
            target = int(self.hcp_entry.get()) if self.hcp_entry.get().strip() else None
        except ValueError:
            target = None
        ace_target = None
        if not self.ace_unlimited.get():
            try:
                ace_target = int(self.ace_entry.get())
            except ValueError:
                pass
        rolled = []
        for i, gw in enumerate(self.group_widgets):
            must_hcp = 0
            must_ace = 0
            for s in range(4):
                for r in range(len(gw['suit_vars'][s])):
                    if gw['suit_vars'][s][r]['var'].get():
                        c = gw['suit_vars'][s][r]['cid']
                        must_hcp += hcp_of(c)
                        if is_ace(c):
                            must_ace += 1
            over_hcp = target is not None and must_hcp > target
            over_ace = ace_target is not None and must_ace > ace_target
            if over_hcp or over_ace:
                reasons = []
                if over_hcp:
                    reasons.append(f"HCP={must_hcp}>{target}")
                if over_ace:
                    reasons.append(f"A={must_ace}>{ace_target}")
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
        self.groups_frame = self._make_collapsible(self.main_inner, " Step 3: 关心大牌组 (每组: 必须包含的大牌 + 不能同时有的大牌) ", row=2)

        for _ in range(1):
            self._add_group()

        bottom_frame = ttk.Frame(self.groups_frame)
        bottom_frame.grid(row=100, column=0, sticky='we', pady=3)
        self.add_group_btn = ttk.Button(bottom_frame, text=f"+ 添加一组 (最多{MAX_GROUPS})", command=self._add_group)
        self.add_group_btn.pack(side='left', padx=4)

        ttk.Label(bottom_frame, text="样例条数:").pack(side='left', padx=(12, 2))
        self.sample_count_entry = ttk.Entry(bottom_frame, width=4)
        self.sample_count_entry.insert(0, str(self.sample_count))
        self.sample_count_entry.pack(side='left', padx=2)
        self.sample_count_entry.bind('<FocusOut>', lambda ev: self._update_sample_count())
        self.sample_count_entry.bind('<Return>', lambda ev: self._update_sample_count())

        ttk.Label(bottom_frame, text="未命中任何组的成功率:").pack(side='left', padx=(12, 2))
        self.else_rate_entry = ttk.Entry(bottom_frame, width=6)
        self.else_rate_entry.insert(0, "0")
        self.else_rate_entry.pack(side='left', padx=2)
        ttk.Label(bottom_frame, text="%").pack(side='left')
        ttk.Button(bottom_frame, text="👁 样例", width=6,
                   command=self._show_else_samples).pack(side='left', padx=(8, 0))

    def _add_group(self, expand_avoid=False):
        if self.n_groups_ui >= MAX_GROUPS:
            messagebox.showinfo("提示", f"最多 {MAX_GROUPS} 组")
            return
        self.n_groups_ui += 1
        group_frame = ttk.Frame(self.groups_frame)
        group_frame.grid(row=self.n_groups_ui * 2 - 1, column=0, sticky='w', pady=(2, 0))
        group_frame.columnconfigure(2, weight=1)

        ttk.Label(group_frame, text=f"G{self.n_groups_ui}", width=3).grid(row=0, column=0, sticky='w')
        ttk.Label(group_frame, text="必须有:", foreground='#15803d', font=("", 9, "bold")).grid(row=0, column=1, sticky='w', padx=(0, 2))

        suit_frame = ttk.Frame(group_frame)
        suit_frame.grid(row=0, column=2, sticky='w')
        suit_vars = self._build_honor_row(suit_frame, self._toggle_honor_btn, '#3b82f6', self.n_groups_ui - 1)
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
        avoid_vars = self._build_honor_row(avoid_suit_frame, self._toggle_avoid_btn, '#ef4444', self.n_groups_ui - 1, show_suit_label=False)

        avoid_open = {'val': expand_avoid}
        if expand_avoid:
            avoid_wrap.grid(row=1, column=0, columnspan=7, sticky='w', pady=(1, 0))

        gw = {
            'frame': group_frame,
            'suit_vars': suit_vars,
            'avoid_vars': avoid_vars,
            'avoid_wrap': avoid_wrap,
            'avoid_toggle': avoid_toggle,
            'avoid_open': avoid_open,
        }
        self.group_widgets.append(gw)
        self._refresh_group_buttons()
        self._update_group_hcp_labels()
        self._update_avoid_toggle_state(self.n_groups_ui - 1)
        self._mark_dirty()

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
            gw['frame'].grid(row=i * 2 + 1, column=0, sticky='w', pady=(2, 0))
            for w in gw['frame'].winfo_children():
                if isinstance(w, ttk.Frame):
                    for c in w.winfo_children():
                        if isinstance(c, ttk.Label):
                            txt = c.cget('text')
                            if txt.startswith('G'):
                                c.config(text=f"G{i+1}")
                        elif isinstance(c, tk.Button):
                            try:
                                t = c.cget('text')
                            except Exception:
                                continue
                            if t == "👁 样例":
                                c.config(command=lambda idx=i: self._show_group_samples(idx))
                            elif t == "✕":
                                c.config(command=lambda idx=i: self._remove_group(idx))

    def _build_honor_row(self, parent, toggle_fn, active_color, group_idx, show_suit_label=True):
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
                                command=lambda sv=suit_vars, si=s, rii=ri, tc=active_color, gi=group_idx: toggle_fn(sv, si, rii, tc, gi))
                btn.pack(side='left')
                rank_btns.append({'var': v, 'btn': btn, 'rank': ri, 'cid': cid})
            suit_vars.append(rank_btns)
        return suit_vars

    def _toggle_honor_btn(self, suit_vars, si, ri, active_color='#3b82f6', group_idx=-1):
        entry = suit_vars[si][ri]
        if entry['cid'] in self.excluded:
            return
        new_val = not entry['var'].get()
        if new_val and group_idx >= 0:
            gw = self.group_widgets[group_idx]
            avoid_entry = gw['avoid_vars'][si][ri]
            if avoid_entry['var'].get():
                avoid_entry['var'].set(False)
                avoid_entry['btn'].config(relief='raised', bd=2, bg='SystemButtonFace',
                                          fg=SUIT_COLORS[si], activebackground='#e0e0e0')

            try:
                target = int(self.hcp_entry.get()) if self.hcp_entry.get().strip() else None
            except ValueError:
                target = None
            ace_target = None
            if not self.ace_unlimited.get():
                try:
                    ace_target = int(self.ace_entry.get())
                except ValueError:
                    pass
            must_hcp = 0
            must_ace = 0
            for s in range(4):
                for r in range(len(gw['suit_vars'][s])):
                    if gw['suit_vars'][s][r]['var'].get():
                        c = gw['suit_vars'][s][r]['cid']
                        must_hcp += hcp_of(c)
                        if is_ace(c):
                            must_ace += 1
            new_hcp = must_hcp + hcp_of(entry['cid'])
            new_ace = must_ace + (1 if is_ace(entry['cid']) else 0)
            if target is not None and new_hcp > target:
                messagebox.showwarning("超限", f"该组已选 HCP={must_hcp}，加上这张后 HCP={new_hcp}，超过目标 {target}")
                return
            if ace_target is not None and new_ace > ace_target:
                messagebox.showwarning("超限", f"该组已选 A={must_ace}，加上这张后 A={new_ace}，超过目标 {ace_target}")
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

    def _toggle_avoid_btn(self, suit_vars, si, ri, active_color='#ef4444', group_idx=-1):
        entry = suit_vars[si][ri]
        if entry['cid'] in self.excluded:
            return
        new_val = not entry['var'].get()
        if new_val and group_idx >= 0:
            gw = self.group_widgets[group_idx]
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
            target = int(self.hcp_entry.get()) if self.hcp_entry.get().strip() else None
        except ValueError:
            target = None
        ace_target = None
        if not self.ace_unlimited.get():
            try:
                ace_target = int(self.ace_entry.get())
            except ValueError:
                pass
        shape_valid = True
        try:
            shape = [int(e.get()) for e in self.shape_entries]
            shape_sum = sum(shape)
            shape_valid = (shape_sum == 13 and all(s >= 0 for s in shape))
        except ValueError:
            shape_valid = False
            shape = None

        for i, gw in enumerate(self.group_widgets):
            if i >= len(self.group_hcp_labels):
                break
            must_hcp = 0
            must_ace = 0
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
            avoid_cards = set()
            for si in range(4):
                for ri in range(len(gw['avoid_vars'][si])):
                    if gw['avoid_vars'][si][ri]['var'].get():
                        avoid_cards.add(gw['avoid_vars'][si][ri]['cid'])

            avail_pool = []
            avail_hcp = 0
            avail_ace = 0
            for s in range(4):
                for r in HONOR_RANKS:
                    cid = card_id(s, r)
                    if cid in self.excluded or cid in must_cards or cid in avoid_cards:
                        continue
                    avail_pool.append(cid)
                    avail_hcp += hcp_of(cid)
                    if is_ace(cid):
                        avail_ace += 1

            suit_errs = []
            if shape_valid:
                for s in range(4):
                    if suit_counts[s] > shape[s]:
                        suit_errs.append(f"{SUITS[s]}需≤{shape[s]}")

            lbl = self.group_hcp_labels[i]
            parts = [f"已选HCP={must_hcp}"]
            if target is not None:
                diff = target - must_hcp
                parts.append(f"可选HCP≤{diff}")
            if ace_target is not None:
                parts.append(f"已选A={must_ace} 可选A={avail_ace}")
            color = '#555'
            if target is not None and must_hcp > target:
                color = '#b91c1c'
                parts.append("HCP超限!")
            elif suit_errs:
                color = '#b91c1c'
                parts.append("花色超限:" + ','.join(suit_errs))
            elif target is not None and must_hcp == target:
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

        top5 = sorted(merged.items(), key=lambda x: -x[1])[:self.sample_count]
        pr = (total_w / total_B * 100) if total_B else 0
        my_shape = [int(e.get()) for e in self.shape_entries]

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
                text = format_suit_display(key_cards, s, my_shape[s], hit_union)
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
        f = ttk.Frame(self.main_inner)
        f.grid(row=3, column=0, columnspan=6, pady=6)
        ttk.Button(f, text="💾 保存输入", command=self._save_inputs).pack(side='left', padx=4)
        ttk.Button(f, text="📂 加载输入", command=self._load_inputs).pack(side='left', padx=4)
        ttk.Separator(f, orient='vertical').pack(side='left', fill='y', padx=8)
        ttk.Button(f, text="🔀 交叉分组", command=self._preview_cross).pack(side='left', padx=4)
        ttk.Button(f, text="▶ 计算总成功率", command=self._do_calc).pack(side='left', padx=4)
        ttk.Separator(f, orient='vertical').pack(side='left', fill='y', padx=8)
        ttk.Button(f, text="📊 对手张数分布表", command=self._show_opponent_splits).pack(side='left', padx=4)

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

    def _build_step4_rate(self):
        outer = self._make_collapsible(self.main_inner, " Step 4: 填写成功率 — 左栏选mask → 自动生成最简式，或右栏直接写表达式 ", row=4)
        outer.columnconfigure(0, weight=0, minsize=300)
        outer.columnconfigure(1, weight=1)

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
            left_canvas.configure(scrollregion=left_canvas.bbox('all'), width=ev.width)

        def _on_left_canvas_configure(ev):
            left_canvas.create_window((0, 0), window=self.step4_left, anchor='nw')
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
        right_canvas = tk.Canvas(right_wrap, highlightthickness=0, borderwidth=0)
        right_vsb = ttk.Scrollbar(right_wrap, orient='vertical', command=right_canvas.yview)
        right_canvas.configure(yscrollcommand=right_vsb.set)
        right_canvas.pack(side='left', fill='both', expand=True)
        right_vsb.pack(side='right', fill='y')
        self.step4_right = ttk.Frame(right_canvas)
        right_canvas.create_window((0, 0), window=self.step4_right, anchor='nw')

        def _on_right_configure(ev):
            right_canvas.configure(scrollregion=right_canvas.bbox('all'), width=ev.width)

        def _on_right_canvas_configure(ev):
            right_canvas.create_window((0, 0), window=self.step4_right, anchor='nw')
            right_canvas.configure(scrollregion=right_canvas.bbox('all'))

        self.step4_right.bind('<Configure>', _on_right_configure)
        right_canvas.bind('<Configure>', _on_right_canvas_configure)
        self._step4_right_canvas = right_canvas
        _bind_wheel(right_canvas, self.step4_right)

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
            'shape': [e.get() for e in self.shape_entries],
            'hcp': self.hcp_entry.get(),
            'ace_unlimited': self.ace_unlimited.get(),
            'ace': self.ace_entry.get(),
            'groups': groups_data,
            'else_rate': self.else_rate_entry.get(),
            'sample_count': self.sample_count,
            'atomic_rates': atomic_rates,
            'merge_rules': merge_rules_data,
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

        shape = data.get('shape', ['', '', '', ''])
        for i, v in enumerate(shape):
            if i < len(self.shape_entries):
                self.shape_entries[i].delete(0, 'end')
                self.shape_entries[i].insert(0, str(v))

        self.hcp_entry.delete(0, 'end')
        self.hcp_entry.insert(0, str(data.get('hcp', '')))

        self.ace_unlimited.set(data.get('ace_unlimited', True))
        self._ace_toggle()
        self.ace_entry.delete(0, 'end')
        self.ace_entry.insert(0, str(data.get('ace', '')))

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
        self._dirty = False

        if self._pending_merge_rules:
            self.root.after(100, self._do_calc)

    def _clear_all(self):
        for cid in list(self.excluded):
            self._toggle_excl(cid)
        for e in self.shape_entries:
            e.delete(0, 'end')
        self.hcp_entry.delete(0, 'end')
        self.ace_entry.delete(0, 'end')
        self.ace_unlimited.set(True)
        self._ace_toggle()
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
        self._refresh_group_buttons()

    def _bind_auto_save(self):
        for e in self.shape_entries:
            e.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.hcp_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.ace_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.else_rate_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())
        self.sample_count_entry.bind('<KeyRelease>', lambda ev: self._mark_dirty())

    def _mark_dirty(self):
        self._dirty = True
        if self._auto_save_job:
            self.root.after_cancel(self._auto_save_job)
        self._auto_save_job = self.root.after(600, self._auto_save)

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
            shape = [int(e.get()) for e in self.shape_entries]
        except ValueError:
            messagebox.showerror("错误", "牌型输入无效")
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
                if suit_counts[s] > shape[s]:
                    bad.append(f"{SUITS[s]}选了{suit_counts[s]}张但牌型只有{shape[s]}张")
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
            shape = [int(e.get()) for e in self.shape_entries]
            if sum(shape) != 13 or any(s < 0 or s > 13 for s in shape):
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "牌型输入无效 (四张之和=13)")
            return None
        try:
            hcp = int(self.hcp_entry.get())
            if hcp < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("错误", "HCP 必须是非负整数")
            return None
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
        return shape, hcp, ace_min, ace_max, else_r, groups

    def _run_enumeration(self, shape, hcp, ace_min, ace_max, groups, else_r):
        results = enumerate_all(self.excluded, shape, hcp, ace_min, ace_max)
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
        shape, hcp, ace_min, ace_max, else_r, groups = v
        total_B, mask_samples, atoms = self._run_enumeration(shape, hcp, ace_min, ace_max, groups, else_r)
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
        for a in atoms:
            if a['weight'] == 0:
                hidden_count += 1
                continue
            mask_str = f"{a['mask']:0{ng}b}"
            prob_str = f"{a['prob'] * 100:.2f}%"
            hit_text = "(无)" if a['mask'] == 0 else \
                ' + '.join(f'G{i + 1}' for i in a['hit'])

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
        rc.pack(fill='both', expand=True)
        rc.columnconfigure(0, weight=0, minsize=150)
        rc.columnconfigure(1, weight=0, minsize=70)
        rc.columnconfigure(2, weight=1)
        rc.columnconfigure(3, weight=0, minsize=38)
        rc.columnconfigure(4, weight=0, minsize=38)
        rc.columnconfigure(5, weight=0, minsize=72)

        ttk.Label(rc, text="表达式", anchor='w', font=("", 9, "bold")).grid(row=0, column=0, sticky='w')
        ttk.Label(rc, text="成功率", anchor='w', font=("", 9, "bold")).grid(row=0, column=1, padx=2, sticky='w')
        ttk.Label(rc, text="覆盖", anchor='w', font=("", 9, "bold")).grid(row=0, column=2, sticky='w')
        ttk.Label(rc, text="详情", anchor='center', font=("", 9, "bold")).grid(row=0, column=3, sticky='ew')
        ttk.Label(rc, text="大牌", anchor='center', font=("", 9, "bold")).grid(row=0, column=4, sticky='ew')
        ttk.Label(rc, text="▲▼", anchor='center', font=("", 9, "bold")).grid(row=0, column=5, sticky='ew')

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
            rate_entry = ttk.Entry(rc, textvariable=rule['rate_var'])
            rate_entry.grid(row=r, column=1, padx=2, sticky='we')
            rule['coverage_lbl'] = ttk.Label(rc, text="", foreground='#555')
            rule['coverage_lbl'].grid(row=r, column=2, padx=2, sticky='we')
            self._bind_copy(rule['coverage_lbl'])

            ttk.Button(rc, text="详情", width=4,
                       command=lambda idx=i: self._show_rule_coverage_detail(idx)).grid(row=r, column=3, sticky='ew')
            ttk.Button(rc, text="大牌", width=4,
                       command=lambda idx=i: self._show_merge_rule_samples(idx)).grid(row=r, column=4, sticky='ew')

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
        for a in self.atoms:
            if a['weight'] == 0:
                continue
            rate = mask_to_rate.get(a['mask'])
            if rate is None:
                continue
            total += a['prob'] * rate

        all_cov = not uncovered
        if all_cov:
            self.step4_total_lbl.config(
                text=f"★ 加权总成功率 = {total:.4f}%", foreground='#006')
        else:
            self.step4_total_lbl.config(
                text=f"★ 加权总成功率 (已覆盖部分) = {total:.4f}%   ⚠ 仍有未覆盖mask",
                foreground='#b45309')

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

        import math as _math
        C26_13 = _math.comb(26, 13)

        def split_prob(missing, a):
            b = missing - a
            if a < 0 or b < 0:
                return 0.0
            if a == b:
                return _math.comb(missing, a) * _math.comb(26 - missing, 13 - a) / C26_13
            return 2 * _math.comb(missing, a) * _math.comb(26 - missing, 13 - a) / C26_13

        for item in tree.get_children():
            tree.delete(item)

        for missing in range(2, 9):
            own = 13 - missing
            rows = []
            for a in range(missing // 2 + 1):
                b = missing - a
                rows.append((a, b, split_prob(missing, a)))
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
        self._split_c26_13 = C26_13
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
                hit_text = "(无)" if not hit else ' + '.join(f'G{i+1}' for i in hit)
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

    def _show_samples(self, mask):
        self._show_samples_from_masks({mask}, title_suffix=f"mask={mask:0{len(self.groups or [])}b}")

    def _show_samples_from_masks(self, masks, title_suffix=""):
        matched = []
        total_w = 0
        hit_union = frozenset()
        for m in masks:
            for cards_fs, w in self.mask_samples.get(m, []):
                matched.append((cards_fs, w))
                total_w += w
            if self.groups:
                for i in range(len(self.groups)):
                    if (m >> i) & 1:
                        g = self.groups[i]
                        hit_union |= g.get('must_have', frozenset()) | g.get('avoid', frozenset())
        if not matched:
            messagebox.showinfo("样例", "没有大牌组合样例")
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

        topN = sorted(merged.items(), key=lambda x: -x[1])[:self.sample_count]
        my_shape = [int(e.get()) for e in self.shape_entries]

        win = tk.Toplevel(self.root)
        win.title(f"大牌示例 — {title_suffix}" if title_suffix else "大牌示例")
        win.geometry("1600x900")

        row_f = ttk.Frame(win)
        row_f.pack(fill='both', expand=True, padx=20, pady=20)
        for s in range(1, 5):
            row_f.columnconfigure(s, uniform='suit', weight=1)

        total_B = sum(ww for ml in self.mask_samples.values() for _, ww in ml)
        ttk.Label(row_f,
                  text=f"覆盖 {len(masks)} 个mask   共 {len(matched):,} 种大牌组合  (合并10后 {len(merged):,} 种)"
                       f"  权重 {total_w:,}  在 |B|={total_B:,} 中占 {total_w/total_B*100:.4f}%",
                  font=("", 16, "bold"), foreground='#064').grid(row=0, column=0, columnspan=8, sticky='w', pady=(0, 12))

        ttk.Label(row_f, text="牌型:", font=("", 14, "bold")).grid(row=1, column=0, padx=8, sticky='w')
        for s in range(4):
            tk.Label(row_f, text=f"{SUITS[s]}{my_shape[s]}", fg=SUIT_COLORS[s],
                     font=("", 18, "bold")).grid(row=1, column=s + 1, padx=8, sticky='')

        for idx, (cards_fs, w_sum) in enumerate(topN):
            sample_row = 2 + idx
            ttk.Label(row_f, text=str(idx + 1), width=3, font=("", 14)).grid(row=sample_row, column=0, padx=4, sticky='w')
            for s in range(4):
                text = format_suit_display(cards_fs, s, my_shape[s], hit_union)
                tk.Label(row_f, text=text, fg=SUIT_COLORS[s], font=("Consolas", 26, "bold")).grid(
                    row=sample_row, column=s + 1, padx=8, pady=6, sticky='')

        bottom_row = 2 + len(topN)
        excluded_by_suit = []
        for s in range(4):
            cards = sorted([cid for cid in self.excluded if suit_of(cid) == s], key=lambda c: rank_of(c))
            excluded_by_suit.append(cards)

        sep_row = bottom_row
        ttk.Separator(row_f, orient='horizontal').grid(
            row=sep_row, column=0, columnspan=5, sticky='ew', pady=(12, 8))

        my_row = sep_row + 1
        ttk.Label(row_f, text="我方:", font=("", 14, "bold")).grid(
            row=my_row, column=0, padx=8, sticky='w')
        for s in range(4):
            text = ' '.join(RANK_LABELS[rank_of(cid)] for cid in excluded_by_suit[s]) if excluded_by_suit[s] else '—'
            tk.Label(row_f, text=text, fg=SUIT_COLORS[s], font=("Consolas", 20, "bold")).grid(
                row=my_row, column=s + 1, padx=8, sticky='')

        ttk.Button(win, text="关闭", command=win.destroy).pack(pady=8)


if __name__ == "__main__":
    root = tk.Tk()
    app = BridgeApp(root)
    root.mainloop()