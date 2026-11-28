from bridge_probability import *
from math import comb

excl = {
    card_id(0,0), card_id(0,1), card_id(0,2), card_id(0,3), card_id(0,4),
    card_id(1,5), card_id(1,6), card_id(1,7), card_id(1,8),
    card_id(1,9), card_id(1,10), card_id(1,11), card_id(1,12),
}
print(f'排除牌数: {len(excl)}')

remaining = 52 - 13
total_comb = comb(remaining, 13)
print(f'剩余可用牌: {remaining}, C({remaining},13)={total_comb:,}')

shape = [3, 2, 4, 4]
results = enumerate_all(excl, shape, shape, 12, 12, 0, 4)
total_B = sum(w for _, w in results)
print(f'结果数: {len(results)}, |B| = {total_B:,}')
print(f'占全集: {total_B / total_comb * 100:.6f}%')

groups = [
    {'must_have': frozenset([card_id(1,0), card_id(1,1)]), 'avoid': frozenset()},
    {'must_have': frozenset([card_id(2,0)]), 'avoid': frozenset()},
]

mask_w, total_B_2, mask_samples = compute_masked_weights(results, groups)
atoms = compute_atomic_table(mask_w, total_B, 0.0, 2)

print()
print('原子事件分解 (条件概率，分母=|B|):')
print(f'{"mask":<8} {"命中组":<12} {"概率":>12} {"成功率":>10} {"规则"}')
for a in atoms:
    hit_text = ' + '.join(f'G{i+1}' for i in a['hit']) if a['mask'] else '(未命中)'
    rate_str = f'{a["rate"]:.1f}%' if a['rate'] is not None else '手动★'
    print(f'{a["mask"]:02b}      {hit_text:<12} {a["prob"]*100:>10.4f}% {rate_str:>10} {a["rule"]}')

total = sum(a['prob'] * (a['rate'] if a['rate'] is not None else 0) for a in atoms)
print(f'\n★ 加权总成功率 = {total:.4f}%')

print('\n=== 验证计算正确性 ===')
print(f'所有mask概率之和应=1.0: {sum(a["prob"] for a in atoms):.8f}')
print('计算引擎验证完成!')