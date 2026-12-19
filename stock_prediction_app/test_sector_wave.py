"""
Test Sector Wave Engine (engines/sector_wave_engine.py)
Network-dependent (KBS price history + VCI sector map, with fallback to a
static sector map when VCI is unavailable - this is expected/normal).
"""

import sys
import os
import time
sys.path.append(os.path.dirname(__file__))

from engines.sector_wave_engine import (
    get_sector_stocks, get_stock_sector, calculate_green_ratio,
    rank_sectors, get_sector_wave, SECTOR_LIST,
)

failures = []


def check(label, condition):
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}")
    if not condition:
        failures.append(label)


print("=" * 70)
print("TEST 1: get_sector_stocks('Ngân hàng') contains known bank tickers")
print("=" * 70)

bank_stocks = get_sector_stocks('Ngân hàng')
print(f"  -> {len(bank_stocks)} stocks: {bank_stocks[:10]}")
check("Non-empty bank sector list", len(bank_stocks) > 0)
check("Contains VCB/BID/CTG (known bank tickers)", all(t in bank_stocks for t in ('VCB', 'BID', 'CTG')))

print()
print("=" * 70)
print("TEST 2: get_stock_sector() reverse lookup")
print("=" * 70)

hpg_sector = get_stock_sector('HPG')
print(f"  -> HPG sector: {hpg_sector}")
check("HPG classified as Thép", hpg_sector == 'Thép')

print()
print("=" * 70)
print("TEST 3: calculate_green_ratio on a small hardcoded list")
print("=" * 70)

ratio = calculate_green_ratio(['VCB', 'HPG', 'FPT'])
print(f"  -> green_ratio(VCB,HPG,FPT) = {ratio}")
check("green_ratio is a float in [0,1]", 0.0 <= ratio <= 1.0)

print()
print("=" * 70)
print("TEST 4: rank_sectors() covers every predefined sector")
print("=" * 70)

t0 = time.time()
ranked = rank_sectors()
elapsed_first = time.time() - t0
print(f"  -> ranked {len(ranked)} sectors in {elapsed_first:.1f}s")
for r in ranked:
    print(f"     {r['sector_name']:<20} score={r['sector_score']:>6} status={r['wave_status']:<8} green_ratio={r['green_ratio']}")

check("rank_sectors() returns one entry per SECTOR_LIST item", len(ranked) == len(SECTOR_LIST))
check("Every sector has a valid wave_status", all(r['wave_status'] in ('STRONG', 'NEUTRAL', 'WEAK') for r in ranked))
check("Every sector_score is in [0,100]", all(0 <= r['sector_score'] <= 100 for r in ranked))

print()
print("=" * 70)
print("TEST 5: Cache-hit behavior (second call should be near-instant)")
print("=" * 70)

t0 = time.time()
ranked_again = rank_sectors()
elapsed_second = time.time() - t0
print(f"  -> second call took {elapsed_second:.3f}s (first call took {elapsed_first:.1f}s)")
check("Second call is dramatically faster (cache hit)", elapsed_second < max(0.5, elapsed_first * 0.3))
check("Cached result is identical to first call", ranked == ranked_again)

print()
print("=" * 70)
print("TEST 6: get_sector_wave(symbol=...) end-to-end")
print("=" * 70)

wave = get_sector_wave(symbol='VCB')
print(f"  -> VCB -> sector={wave['sector_name']} score={wave['sector_score']} status={wave['wave_status']}")
check("get_sector_wave(symbol='VCB') resolves to Ngân hàng", wave['sector_name'] == 'Ngân hàng')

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
