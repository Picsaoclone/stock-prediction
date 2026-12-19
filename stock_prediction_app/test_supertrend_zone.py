"""
Test Supertrend Zone Engine (engines/supertrend_engine.py)
- Part 1: Synthetic data - verify PINK/YELLOW/GREEN state machine mechanics
  (programmatic assertions, no network required).
- Part 2: Real data smoke test for VCB/HPG/FPT/ACB/VHM (manual sanity check,
  degrades gracefully if data source unavailable).
"""

import sys
import os
sys.path.append(os.path.dirname(__file__))

import numpy as np
import pandas as pd

from engines.supertrend_engine import (
    SupertrendEngine, get_zone_analysis, ZONE_GREEN, ZONE_YELLOW, ZONE_PINK
)

print("=" * 70)
print("PART 1: SYNTHETIC ZONE STATE MACHINE TEST")
print("=" * 70)

failures = []


def check(label, condition):
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}")
    if not condition:
        failures.append(label)


# Build a synthetic downtrend (60 bars) followed by a sharp reversal (10 bars)
np.random.seed(42)
n_down = 60
n_up = 10
n = n_down + n_up

base_down = 100 - np.cumsum(np.abs(np.random.normal(0.6, 0.3, n_down)))
base_up = base_down[-1] + np.cumsum(np.abs(np.random.normal(1.5, 0.3, n_up)))
close = np.concatenate([base_down, base_up])

high = close + np.abs(np.random.normal(0.5, 0.2, n))
low = close - np.abs(np.random.normal(0.5, 0.2, n))
open_ = close + np.random.normal(0, 0.2, n)

df = pd.DataFrame({
    'time': pd.date_range('2026-01-01', periods=n, freq='D'),
    'open': open_,
    'high': high,
    'low': low,
    'close': close,
    'volume': np.random.randint(100000, 500000, n),
})

engine = SupertrendEngine(atr_period=10, multiplier=3.0)
df_st = engine.calculate_supertrend(df)

# Sanity: trend must eventually flip to GREEN (1) given the strong reversal
check("Synthetic series ends in an uptrend (trend flips to GREEN)", df_st['trend'].iloc[-1] == 1)
# Bar n_down-5: late enough in the decline for ATR warmup (period=10) to have
# resolved and the sustained downtrend to be reflected, but still before the
# reversal phase (n_down onward) begins.
check(
    "Synthetic series is in a downtrend just before the reversal (trend == PINK)",
    df_st['trend'].iloc[n_down - 5] == -1
)

# --- Degenerate threshold cases ---
df_zero = engine.detect_zone(df_st, warning_threshold_pct=0.0)
pink_bars = df_zero[df_zero['trend'] == -1]
check(
    "warning_threshold_pct=0 => no PINK bar is ever promoted to YELLOW",
    (pink_bars['zone'] == ZONE_PINK).all()
)

df_huge = engine.detect_zone(df_st, warning_threshold_pct=1e9)
pink_bars_huge = df_huge[df_huge['trend'] == -1]
check(
    "warning_threshold_pct=huge => every downtrend bar becomes YELLOW",
    (pink_bars_huge['zone'] == ZONE_YELLOW).all()
)
check(
    "No PINK bars can coexist with an uptrend bar (trend==1 always GREEN)",
    (df_huge.loc[df_huge['trend'] == 1, 'zone'] == ZONE_GREEN).all()
)

# --- Precisely-tuned threshold: pick one downtrend bar and set the threshold
#     to exactly its computed distance_to_green (+ epsilon) so only bars with
#     distance <= that value become YELLOW, others stay PINK.
pink_idx = df_zero.index[df_zero['trend'] == -1]
target_i = pink_idx[len(pink_idx) // 2]
target_distance = df_zero.loc[target_i, 'distance_to_green']

df_tuned = engine.detect_zone(df_st, warning_threshold_pct=float(target_distance) + 0.01)
check(
    "Tuned threshold turns the target bar YELLOW",
    df_tuned.loc[target_i, 'zone'] == ZONE_YELLOW
)

far_pink_candidates = df_zero.loc[pink_idx][df_zero.loc[pink_idx, 'distance_to_green'] > target_distance + 5]
if len(far_pink_candidates) > 0:
    far_i = far_pink_candidates.index[0]
    check(
        "A bar much farther from the trigger level stays PINK under the same tuned threshold",
        df_tuned.loc[far_i, 'zone'] == ZONE_PINK
    )
else:
    print("  [SKIP] No far-PINK candidate bar found in this random seed (not a failure)")

# --- Zone transition events fire exactly on state changes ---
transitions = df_tuned[df_tuned['zone_transition'].notna()]
check("At least one zone_transition event recorded", len(transitions) >= 1)
check(
    "Every recorded transition's 'from' state matches the immediately preceding bar's zone",
    all(
        df_tuned['zone'].loc[idx - 1] == t.split('->')[0]
        for idx, t in transitions['zone_transition'].items()
    )
)
final_transition = transitions['zone_transition'].iloc[-1] if len(transitions) else None
check(
    "The final transition in the synthetic series lands on GREEN",
    final_transition is not None and final_transition.endswith('GREEN')
)

# --- End-to-end wrapper sanity ---
result = get_zone_analysis('SYNTH', df.copy(), warning_threshold_pct=2.0)
check("get_zone_analysis returns a zone in {GREEN,YELLOW,PINK}", result['zone'] in (ZONE_GREEN, ZONE_YELLOW, ZONE_PINK))
check("get_zone_analysis confidence_score is in [0,100]", 0 <= result['confidence_score'] <= 100)
check("get_zone_analysis includes zone_label/zone_reason", bool(result['zone_label']) and bool(result['zone_reason']))
check("get_zone_analysis strips the internal dataframe from the JSON-safe result", 'dataframe' not in result)

print()
print("=" * 70)
print("PART 2: REAL DATA SMOKE TEST (VCB, HPG, FPT, ACB, VHM)")
print("=" * 70)

try:
    from stock_data_loader import StockDataLoader
    loader = StockDataLoader(source='KBS', use_premium=True)

    for symbol in ['VCB', 'HPG', 'FPT', 'ACB', 'VHM']:
        try:
            hist = loader.get_stock_history(symbol, days=100)
            if hist is None or len(hist) < 50:
                print(f"  [SKIP] {symbol}: not enough data")
                continue
            analysis = get_zone_analysis(symbol, hist)
            icon = {"GREEN": "\U0001F7E2", "YELLOW": "\U0001F7E1", "PINK": "\U0001F534"}[analysis['zone']]
            print(
                f"  {icon} {symbol}: {analysis['zone_label']} | "
                f"confidence={analysis['confidence_score']} | "
                f"price={analysis['current_price']:,.0f} | "
                f"distance_to_green={analysis['distance_to_green']}%"
            )
        except Exception as e:
            print(f"  [WARN] {symbol}: {e}")
except Exception as e:
    print(f"  [SKIP] Real-data section unavailable: {e}")

print()
print("=" * 70)
if failures:
    print(f"RESULT: {len(failures)} FAILURE(S)")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
else:
    print("RESULT: ALL SYNTHETIC ASSERTIONS PASSED")
    sys.exit(0)
