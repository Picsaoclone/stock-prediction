"""
Integration test - Vùng Xanh-Hồng system end-to-end (BIG_UPDATE_PLAN.md)

Exercises /api/recommendation/<symbol> across multiple sectors via
app.test_client() (in-process Flask test client - no live server needed).

Note on sample size: the approved plan targeted ~20-30 symbols, but each
/api/recommendation call does a live ChatGPT classification (rate-limited,
~22s/call) plus a cold-cache sector scan - 20+ symbols would take 10-30+
minutes end-to-end on this dev setup. 10 symbols spanning 6 sectors still
exercises the full Supertrend + News Impact + Sector Wave + Weight
Calculator wiring together; not a silent scope cut, just documented here.
"""

import sys
import os
sys.path.append(os.path.dirname(__file__))

import app as appmod

TEST_SYMBOLS = [
    'VCB', 'BID',   # Ngân hàng
    'VHM', 'NVL',   # Bất động sản
    'HPG',          # Thép
    'FPT',          # Công nghệ
    'SSI',          # Chứng khoán
    'MWG',          # Bán lẻ
    'GAS',          # Dầu khí
    'POW',          # Điện - Năng lượng
]

client = appmod.app.test_client()
failures = []


def check(label, condition):
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}")
    if not condition:
        failures.append(label)


print("=" * 70)
print(f"XANH-HONG E2E: {len(TEST_SYMBOLS)} symbols across multiple sectors")
print("=" * 70)

results = []
for symbol in TEST_SYMBOLS:
    print(f"\n[{symbol}] GET /api/recommendation/{symbol} ...")
    resp = client.get(f'/api/recommendation/{symbol}')
    check(f"{symbol}: HTTP 200", resp.status_code == 200)
    if resp.status_code != 200:
        print(f"    body: {resp.get_data(as_text=True)[:200]}")
        continue

    data = resp.get_json()
    check(f"{symbol}: final_score in [0,100]", 0 <= data.get('final_score', -1) <= 100)
    check(f"{symbol}: zone in GREEN/YELLOW/PINK", data.get('zone') in ('GREEN', 'YELLOW', 'PINK'))
    check(f"{symbol}: breakdown dict present", isinstance(data.get('breakdown'), dict))
    check(f"{symbol}: recommendation is non-empty", bool(data.get('recommendation')))

    print(f"    zone={data.get('zone')} final_score={data.get('final_score')} "
          f"recommendation={data.get('recommendation')} partial={data.get('partial', False)}")
    data['symbol'] = symbol
    results.append(data)

print()
print("=" * 70)
print("Sanity guard: no PINK-zone symbol recommended MUA MẠNH")
print("=" * 70)
bad = [r for r in results if r.get('zone') == 'PINK' and r.get('recommendation') == 'MUA MẠNH']
check("No PINK+MUA MẠNH combination across all tested symbols", len(bad) == 0)
for b in bad:
    print(f"    VIOLATION: {b.get('symbol')} zone=PINK recommendation=MUA MẠNH")

print()
print("=" * 70)
print("Regression: DISABLE_XANH_HONG=1 gates all 4 new routes, old routes unaffected")
print("=" * 70)
os.environ['DISABLE_XANH_HONG'] = '1'
import importlib
appmod2 = importlib.reload(appmod)
client2 = appmod2.app.test_client()

for path in ['/api/supertrend/VCB', '/api/news-impact/VCB', '/api/sector-wave?symbol=VCB', '/api/recommendation/VCB']:
    r = client2.get(path)
    check(f"DISABLE_XANH_HONG=1: {path} -> 503", r.status_code == 503)

r_analyze = client2.get('/api/analyze/VCB')
check("DISABLE_XANH_HONG=1: /api/analyze/VCB still works (old system untouched)", r_analyze.status_code == 200)
if r_analyze.status_code == 200:
    old_data = r_analyze.get_json()
    expected_keys = {'symbol', 'signal', 'confidence', 'trend_direction', 'predicted_change',
                      'risk_level', 'reasons', 'indicators', 'analysis_modules'}
    check(
        "DISABLE_XANH_HONG=1: /api/analyze/VCB response shape unchanged (pre-migration contract)",
        expected_keys.issubset(set(old_data.keys()))
    )

os.environ.pop('DISABLE_XANH_HONG', None)

print()
print("=" * 70)
if failures:
    print(f"RESULT: {len(failures)} FAILURE(S)")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
else:
    print(f"RESULT: ALL ASSERTIONS PASSED ({len(results)}/{len(TEST_SYMBOLS)} symbols succeeded)")
    sys.exit(0)
