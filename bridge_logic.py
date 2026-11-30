"""逻辑表达式解析 + Quine-McCluskey 质蕴含化简"""
from itertools import product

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
                            mt = _merge_legal(pi, pj, n_vars, minterms_set)
                            if mt is None:
                                continue
                            pi['covered'] = True
                            pj['covered'] = True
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


def simplify_masks_to_terms(mask_set, n_vars):
    """返回最简 SOP 的每个素项表达式列表。"""
    if not mask_set:
        return ["0"]
    if mask_set == set(range(1 << n_vars)):
        return ["1"]

    primes = _prime_implicants(list(mask_set), n_vars)
    selected_indices = _essence_and_selection(primes, list(mask_set), n_vars)
    if not selected_indices:
        return ["0"]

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

    return [format_term(primes[pi]) for pi in sorted(selected_indices)]