"""分布概率: 花色分配表、安全公式求值器"""
import math
from math import comb

_SAFE_MATH_FUNCS = {
    'abs': abs, 'round': round,
    'floor': math.floor, 'ceil': math.ceil,
    'sqrt': math.sqrt, 'log': math.log, 'ln': math.log,
    'log10': math.log10, 'log2': math.log2,
    'exp': math.exp, 'sin': math.sin, 'cos': math.cos, 'tan': math.tan,
    'min': min, 'max': max, 'sum': sum,
    'comb': comb, 'fact': math.factorial, 'factorial': math.factorial,
    'pi': math.pi, 'e': math.e,
}

# 对手花色张数分布表(双边合并)
# _OPP_SPLIT_TABLE[s_out][a] = 对手在外共 s_out 张, 分布为 a-(s_out-a) 的合并方向概率 [0,1]
# key a 取 min(东,西), 所以 0 ≤ a ≤ s_out//2
_OPP_SPLIT_TABLE = {
    0: {0: 1.0},
    1: {0: 1.0},
    2: {0: 0.48, 1: 0.52},
    3: {0: 0.22, 1: 0.78},
    4: {0: 0.09565217391304348, 1: 0.4973913043478261, 2: 0.40695652173913044},
    5: {0: 0.0391304347826087, 1: 0.2826086956521739, 2: 0.6782608695652174},
    6: {0: 0.014906832298136646, 1: 0.1453416149068323, 2: 0.484472049689441, 3: 0.3552795031055901},
    7: {0: 0.0052173913043478265, 1: 0.06782608695652174, 2: 0.30521739130434783, 3: 0.6217391304347826},
    8: {0: 0.0016475972540045767, 1: 0.028558352402745995, 2: 0.17135011441647596, 3: 0.4712128146453089, 4: 0.32723112128146453},
    9: {0: 0.0004576659038901602, 1: 0.010709382151029748, 2: 0.08567505720823798, 3: 0.31414187643020597, 4: 0.5890160183066362},
    10: {0: 0.00010768609503297887, 1: 0.0034997980885718132, 2: 0.037797819356575585, 3: 0.18478933907659173, 4: 0.46197334769147935, 5: 0.31183200969174857},
    11: {0: 2.0191142818683536e-05, 1: 0.0009624444743572486, 2: 0.01443666711535873, 3: 0.09528200296136762, 4: 0.31760667653789204, 5: 0.5716920177682057},
    12: {0: 2.6921523758244718e-06, 1: 0.00020998788531430878, 2: 0.004619733476914793, 3: 0.04234755687171894, 4: 0.19056400592273523, 5: 0.45735361421456455, 6: 0.30490240947637637},
    13: {0: 1.9229659827317656e-07, 1: 3.2498125108166834e-05, 2: 0.0011699325038940062, 3: 0.01572909255235275, 4: 0.09830682845220468, 5: 0.3185141241851432, 6: 0.566247331884699},
}


def exact_dist(s_out, a):
    """对手在外 s_out 张, 分布为 a-(s_out-a) 的合并方向概率 [0,1]
    a 自动规范化: exact_dist(6,2)=exact_dist(6,4)≈48.45%
    短名: e_d"""
    s_out = int(s_out)
    a = int(a)
    if s_out < 0 or s_out > 13:
        return 0.0
    if a < 0 or a > s_out:
        return 0.0
    a = min(a, s_out - a)
    return _OPP_SPLIT_TABLE[s_out].get(a, 0.0)


def not_worse(s_out, a):
    """不坏于分布: 双边概率 cum over a' ≥ min(a, s_out-a) 的概率 [0,1]
    例: not_worse(6,2) ≈ 2-4+3-3 = 83.98% (至少像 2-4/4-2 一样平均)
    短名: n_w"""
    s_out = int(s_out)
    a = int(a)
    if s_out < 0 or s_out > 13:
        return 0.0
    if a < 0:
        return 0.0
    if a > s_out:
        a = s_out
    a = min(a, s_out - a)
    row = _OPP_SPLIT_TABLE[s_out]
    return sum(row[i] for i in row if i >= a)


# 把分布函数及其短名别名注册到安全数学函数表里, 供公式计算器直接使用
_SAFE_MATH_FUNCS['exact_dist'] = exact_dist
_SAFE_MATH_FUNCS['e_d'] = exact_dist
_SAFE_MATH_FUNCS['not_worse'] = not_worse
_SAFE_MATH_FUNCS['n_w'] = not_worse


def _safe_eval_expr(expr, variables=None):
    if not expr or not expr.strip():
        raise ValueError("公式为空")
    safe_builtins = {
        'abs': abs, 'round': round, 'min': min, 'max': max, 'sum': sum,
        'int': int, 'float': float, 'pow': pow,
        '__import__': None, 'eval': None, 'exec': None, 'open': None,
        'input': None, 'print': None, 'globals': None, 'locals': None,
        'dir': None, 'vars': None, 'getattr': None, 'setattr': None,
        'delattr': None, 'hasattr': None, 'isinstance': None,
        'issubclass': None, 'type': None, 'object': None, 'super': None,
    }
    local = dict(_SAFE_MATH_FUNCS)
    if variables:
        local.update(variables)
    return eval(expr.strip(), {'__builtins__': safe_builtins}, local)


def _suit_counts(cards_fs):
    """给定我方持有牌的集合, 返回 [spades, hearts, diamonds, clubs] 张数"""
    counts = [0, 0, 0, 0]
    for c in cards_fs:
        rank = c // 4
        if rank >= 13:
            continue
        suit = rank // 13
        counts[suit] += 1
    return counts