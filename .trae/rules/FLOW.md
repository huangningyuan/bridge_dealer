# Bridge Dealer 数据流与交互流程

## 计算管线总览

```
┌─ Step 0 ──────────────────────┐
│ bridge_type: mini / contract  │
└────────┬──────────────────────┘
         ▼
┌─ Step 1 ──────────────────────┐
│ excluded: 13 cards            │
└────────┬──────────────────────┘
         ▼
┌─ Step 2 ─────────────────────────────────────┐
│ shape_min[4] ~ shape_max[4]                  │
│ hcp_min ~ hcp_max                            │
│ ace_mode: unlimited / aces / keycards        │
│   ├─ ace_mode=aces    → ace_min/max          │
│   └─ ace_mode=keycards → keycard_min/max     │
│                       + trump_suit            │
│ controls_required: 每花色 0/1/-1             │
└────────┬──────────────────────────────────────┘
         ▼
┌─ Step 3 ──────────────────────┐
│ groups[0..N]:                  │
│   must_have: frozenset         │
│   avoid: frozenset             │
└────────┬──────────────────────┘
         ▼  _collect_all_for_calc()
    _validate_all()
         ▼
    enumerate_all()         ← bridge_cards
    compute_masked_weights  ← bridge_cards
    compute_atomic_table    ← bridge_cards
         ▼
    atoms[mask, weight, prob, hit]
         ▼
┌─ Step 4 ─────────────────────────────────────┐
│ 左栏: atoms 表格 + 勾选合并 + 👁 样例按钮      │
│ 右栏: merge_rules[expr + rate]                │
│   └─ _recalc_total() → 加权总成功率           │
└──────────────────────────────────────────────┘
```

## enumerate_all 内部流程

```
enumerate_all(excluded, shape_min, shape_max, hcp_min, hcp_max,
              ace_min, ace_max, keycard_min, keycard_max,
              trump_suit, controls_required)
    │
    ├─ 对 4 个花色各预计算:
    │   suit_candidates[s] = enumerate_suit_candidates(excluded, s, min, max)
    │   每个 SuitCandidate 已包含: suit_len, has_control, ace_count,
    │                            king_count, honor_hcp, fill_weight
    │
    └─ DFS (s=0..3, 每张递归):
        预剪枝:
          - cur_len + max_remaining < 13 → return
            (max_remaining = sum(max(c.suit_len for c in suit_candidates[ss])
                                 for ss in range(s, 4)))
          - cur_hcp + 4 * (13 - cur_len) < hcp_min → return
          - cur_hcp > hcp_max → return
          - cur_ace + (13 - cur_len) < ace_min → return
          - cur_key + (13 - cur_len) < keycard_min → return

        对每个候选 SuitCandidate:
          controls_required[s]==1 且 !cand.has_control → skip
          controls_required[s]==-1 且 cand.has_control → skip
          检查 hcp/ace/keycard 不超上限
          累加权重: cur_w += cand.fill_weight
          递归 s+1

        s==4 (叶节点): results.append((cur_cards, cur_w))
```

## compute_masked_weights

```
results = [(cards_fs, weight), ...]
groups = [{'must_have': frozenset, 'avoid': frozenset}, ...]

for (cards_fs, weight) in results:
    mask = 0
    for gi, g in enumerate(groups):
        if g['must_have'].issubset(cards_fs):   # 所有必须大牌在
            if g['avoid'].isdisjoint(cards_fs): # 避免大牌全不在
                mask |= (1 << gi)
    mask_w[mask] = mask_w.get(mask, 0) + weight
    mask_samples[mask].append((cards_fs, weight))

return (mask_w, total_B, mask_samples)
```

mask 语义：bit i = 1 表示第 i 组被命中。纯数字变量名（如 `eval_logic_expr('1&!2', n_vars=4)`）直接对应 bit 0 和 bit 1 翻转后的掩码。

## Step 4 样例弹窗数据流

```
左栏某 mask 行点 👁
    │
    ▼
_show_samples(mask) → _show_samples_from_masks({mask}, mask_for_step4=mask)
    │
    ▼
_render_samples(..., mask_for_step4=mask, n_vars=...)
 ├── 从 self.sample_rates[mask] 恢复每行默认成功率（找不到用 '100'）
 ├── 每行 Entry 旁有 🧮 → 弹出公式计算器
 │   注入变量: w(权重), tw(总权重), tb(全集权重), pct(预设百分比),
 │            s_xxx(花色), so_xxx(在外张数), exact_dist, not_worse
 │   公式范围 [0,1]（小数），计算器内部自动 ×100 填回 Entry
 │
 └── 底部 "✓ 计算加权平均并写入右侧"
    │
    ▼  （calc_and_write 闭包内）
 ├── 保存所有行的成功率 → self.sample_rates[mask] = {ckey: rate}
 │   ckey = ','.join(sorted(card_text(c) for c in cards_fs))
 ├── 计算加权平均 avg = Σ(rate% × weight) / Σweight
 └── _write_mask_rate_into_rule(mask, avg, n_vars)
     ├── 已被某规则覆盖 → 替换该规则的 rate_var
     └── 未覆盖 → simplify_masks_to_expr({mask}, n_vars) 生成 expr
                 → 新建 merge_rules 行
         │
         ▼
    _mark_dirty() → 600ms 防抖 → hands/default.json
```

计算器公式结果范围 **[0,1]**（小数），自动 ×100 填回 Entry 的百分比。超出 [0,1] 会截断并警告。

## 半自动计算管线（bridge_auto）

```
用户点 "半自动成功率计算" 按钮
    │
    ▼
_open_auto_calc_dialog() → 弹出合约配置弹窗
 ├── 解析定约名 → parse_contract(name) → (level, suit, is_major)
 ├── 输入北家将牌张数 → suit_len_N
 ├── 输入西家 HCP 上限 → west_hcp（可选，None=不限制）
 └── 配置打法类型/成功墩数/宕墩数
    │
    ▼
_run_auto_combination()
 ├── 对每个花色:
 │   enumerate_north_honor_patterns(excluded_S, suit, suit_len_N, must_have, avoid, focus_honors)
 │       → List[HonorPattern] 北家该花色的大牌组合（带 West/East pool）
 │
 │   compute_lead_in_probability(excluded_S, suit, suit_len_N)
 │       → float 飞牌成功率概率
 │
 │   HonorPattern.is_in_west_pool(cid) + card_in_west_prob(cid, west_hcp, outside_hcp)
 │       → 带 HCP 限制的条件概率（飞牌场景 HK 必不在 West）
 │
 ├── cross_combine(four_suit_patterns, play_patterns_by_suit, target_tricks, target_losers, n_vars_by_suit, all_results, step3_groups, excluded_S, west_hcp_target)
 │   → List[Scenario]
 │   内部: _cross_combine_direct → honor_set 归并 → 匹配 pps（cross_check 过滤）
 │        → bridge_dfs.build_candidates_from_pps 构造 DFS candidates
 │        → bridge_dfs.expand_decision_tree 展开 DFS 决策树所有叶子
 │        → 每个叶子（含累计概率 total_tricks total_losers success pps tuple）构造一个 Scenario
 │
 │   关键: 旧算法是对每花色 combo 枚举 16 种独立 success/fail branch_mask，
 │        把各花色输墩直接加总——这是错误的（输墩是全局预算）。
 │        DFS 决策树正确建模了顺序依赖：某花色失败消耗输墩后，
 │        后续花色可能已经没有输墩空间了，或者可以选择放弃。
 │
 ├── compute_total_success_probability(scenarios) → 加权总成功率
 │
 ├── aggregate_scenarios_by_mask(scenarios)
 │   用 _pp_signature(pp) 作分组 key: (play_type + tricks + losers + cond_groups签名)
 │   → 相同打法不同大牌分布自动归并（从32组降到2组）
 │
 └── scenarios_to_step4_groups(scenarios, target_tricks, target_losers)
     → 自动填充 Step4 合并规则（按覆盖概率 Pr 倒序排列）
```

### 关键数据结构

| 类 | 作用 |
|---|---|
| `HonorPattern` | 北家某花色的大牌组合，包含 `must_have`/`avoid`/`west_pool`/`east_pool` |
| `CondGroup` | 打法条件组（必须/避免/花色张数），`matches_self(cards_fs)` 判断场景是否命中 |
| `PlayPattern` | 完整打法模式：`play_type` + `success` + `fail` + `cond_groups[]` |
| `Scenario` | 四花色大牌组合 × 打法模式 = 一个带权重的计算场景 |

### 概率计算要点

- **飞牌场景**：`CondGroup.matches_self` 必须同时检查 `must_have` 和 `avoid`，否则 HK 在 West/East 分布被错误匹配（之前 bug 导致成功率 50% 而非 100%）
- **条件 HCP 概率**：`card_in_west_prob(cid, west_hcp, outside_hcp)` 当 `west_hcp=None` 时返回 0.5；有限制时按比例缩放
- **打法签名合并**：`_pp_signature(pp)` 替代 `pattern_id` 作为分组 key，相同打法名自动归并

## 自动保存时机

```python
_bind_auto_save() # 在 __init__ 里绑定以下事件:
    # 所有 Entry / Combobox / Checkbutton 的变化
    # Step 0-3 每个控件的 trace/bind/command

_mark_dirty() → 取消上一次 _auto_save 定时器 → 重启 600ms 定时器
_auto_save()  → _collect_inputs() → json.dump → hands/default.json → 清脏
```

JSON dict 键规则：int 键必须 `str(k)` 存、`int(k)` 读。mask 键、sample_rates 键都这么处理。

## 桥牌模式切换影响的控件

迷你桥牌模式下禁用（state='disabled'）：
- `shape_min_entries[s]`、`shape_max_entries[s]` 全部 8 个
- `hcp_max_entry`
- `controls_widgets[s]` 全部 4 个 Combobox
- `ace_mode_combo`
- `keycard_entry`
- `trump_suit_combo`
- `ace_entry`（通过 `_on_ace_mode_change` 间接控制）

迷你模式下隐藏（grid_remove）：
- `shape_tilde_labels[s]` ×4 个 "~"
- `hcp_tilde_label` 1 个 "~"

迷你模式下自动同步：
- `shape_max_entries[s]` ← `shape_min_entries[s]`（复制值）
- `hcp_max_entry` ← `hcp_min_entry`（复制值）
- 标签文字：`shape_lbl="牌型:"`, `hcp_lbl="HCP:"`

定约桥牌模式下全部恢复启用（state='normal' 或 'readonly'），分隔符和标签恢复原状。