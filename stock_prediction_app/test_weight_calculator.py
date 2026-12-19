"""
Test Weight Calculator (scoring/weight_calculator.py)
Pure logic, no network required.
"""

import sys
import os
sys.path.append(os.path.dirname(__file__))

from scoring.weight_calculator import calculate_final_score

failures = []


def check(label, condition):
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}")
    if not condition:
        failures.append(label)


print("=" * 70)
print("TEST 1: GREEN zone + strong news + strong sector -> MUA MẠNH")
print("=" * 70)

st_green = {
    'zone': 'GREEN', 'confidence_score': 100,
    'entry_price': 85500, 'stop_loss': 82300, 'take_profit': 106875, 'current_price': 87200,
}
news_strong = {'news_score': 80}
sector_strong = {'sector_name': 'Ngân hàng', 'sector_score': 85}

result_green = calculate_final_score(st_green, news_strong, sector_strong)
print(f"  -> final_score={result_green['final_score']} recommendation={result_green['recommendation']}")
check("final_score >= 75", result_green['final_score'] >= 75)
check("recommendation == 'MUA MẠNH'", result_green['recommendation'] == 'MUA MẠNH')
check("action_items mention entry price", any('85' in str(i) or '85,500' in str(i) for i in result_green['action_items']))

print()
print("=" * 70)
print("TEST 2: PINK zone + weak news + weak sector -> BÁN/THOÁT")
print("=" * 70)

st_pink = {
    'zone': 'PINK', 'confidence_score': 0,
    'stop_loss': 60000, 'current_price': 58000,
}
news_weak = {'news_score': 15}
sector_weak = {'sector_name': 'Thép', 'sector_score': 10}

result_pink = calculate_final_score(st_pink, news_weak, sector_weak)
print(f"  -> final_score={result_pink['final_score']} recommendation={result_pink['recommendation']}")
check("final_score < 35", result_pink['final_score'] < 35)
check("recommendation is a sell/avoid label", result_pink['recommendation'] in ('BÁN/THOÁT', 'TRÁNH'))

print()
print("=" * 70)
print("TEST 3: YELLOW zone + neutral news/sector -> explicit Yellow-flavored label")
print("=" * 70)

st_yellow = {
    'zone': 'YELLOW', 'confidence_score': 55,
    'current_price': 61000,
}
news_neutral = {'news_score': 50}
sector_neutral = {'sector_name': 'Bán lẻ', 'sector_score': 50}

result_yellow = calculate_final_score(st_yellow, news_neutral, sector_neutral)
print(f"  -> final_score={result_yellow['final_score']} recommendation={result_yellow['recommendation']}")
check(
    "Yellow recommendation explicitly mentions CHUẨN BỊ (not generic THEO DÕI)",
    'CHUẨN BỊ' in result_yellow['recommendation']
)
check(
    "Yellow recommendation is distinguishable from the generic mid-score label",
    result_yellow['recommendation'] != 'THEO DÕI'
)

print()
print("=" * 70)
print("TEST 4: breakdown values sum to final_score (rounding-tolerant)")
print("=" * 70)

for name, result in [('GREEN', result_green), ('PINK', result_pink), ('YELLOW', result_yellow)]:
    breakdown_sum = sum(result['breakdown'].values())
    diff = abs(breakdown_sum - result['final_score'])
    print(f"  -> {name}: breakdown_sum={breakdown_sum} final_score={result['final_score']} diff={diff}")
    check(f"{name}: breakdown sums to final_score (tolerance 1.0)", diff < 1.0)

print()
print("=" * 70)
if failures:
    print(f"RESULT: {len(failures)} FAILURE(S)")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
else:
    print("RESULT: ALL ASSERTIONS PASSED")
    sys.exit(0)
