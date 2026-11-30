import sys
from itertools import combinations
from pathlib import Path

if getattr(sys, 'frozen', False):
    _APP_DIR = Path(sys.executable).parent
    HANDS_DIR = _APP_DIR / "hands"
else:
    _APP_DIR = Path(__file__).parent
    HANDS_DIR = _APP_DIR / "dist" / "hands"
DEFAULT_SAVE = HANDS_DIR / "default.json"
PLAY_TYPES_FILE = HANDS_DIR / "play_types.txt"

_DEFAULT_PLAY_TYPES = [
    "大牌顶张",
    "飞牌",
    "长套",
    "将吃",
    "安全打法",
]

def _load_play_types():
    HANDS_DIR.mkdir(exist_ok=True)
    if not PLAY_TYPES_FILE.exists():
        _save_play_types(_DEFAULT_PLAY_TYPES)
        return list(_DEFAULT_PLAY_TYPES)
    try:
        lines = [ln.strip() for ln in PLAY_TYPES_FILE.read_text(encoding='utf-8').splitlines() if ln.strip()]
        if not lines:
            return list(_DEFAULT_PLAY_TYPES)
        return lines
    except Exception:
        return list(_DEFAULT_PLAY_TYPES)

def _save_play_types(pt_list):
    HANDS_DIR.mkdir(exist_ok=True)
    PLAY_TYPES_FILE.write_text('\n'.join(pt_list) + '\n', encoding='utf-8')

CONTRACT_NAMES = [
    '1♠', '1♥', '1♦', '1♣', '1NT',
    '2♠', '2♥', '2♦', '2♣', '2NT',
    '3♠', '3♥', '3♦', '3♣', '3NT',
    '4♠', '4♥', '4♦', '4♣', '4NT',
    '5♠', '5♥', '5♦', '5♣', '5NT',
    '6♠', '6♥', '6♦', '6♣', '6NT',
    '7♠', '7♥', '7♦', '7♣', '7NT',
]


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



from bridge_ui_core import BridgeAppCore
from bridge_ui_step4 import BridgeAppStep4
from bridge_ui_dialogs import BridgeAppDialogs


class BridgeApp(BridgeAppCore, BridgeAppStep4, BridgeAppDialogs):
    pass


if __name__ == '__main__':
    import tkinter as tk
    root = tk.Tk()
    app = BridgeApp(root)
    root.mainloop()
