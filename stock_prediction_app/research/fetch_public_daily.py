"""
Download public daily OHLCV (vnstock, VCI source) for the research universe so the
live-test window can be replayed on public data.

    python research/fetch_public_daily.py --out ../data/daily_live --start 2018-01-01 --end 2026-06-30

Writes one CSV per symbol with the same schema as data/daily (date, open, high, low,
close, volume, symbol, source). Respects the free-tier rate limit (default 18 req/min).
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import pandas as pd

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)


def fetch(symbol: str, start: str, end: str, source: str) -> pd.DataFrame:
    from vnstock import Quote
    df = Quote(symbol=symbol, source=source).history(start=start, end=end, interval="1D")
    df = df.rename(columns={"time": "date"})
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    df["symbol"], df["source"] = symbol, source
    return df[["date", "open", "high", "low", "close", "volume", "symbol", "source"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--symbols", default="", help="comma list; default = Table 4.4 universe + static sector map + VNINDEX")
    ap.add_argument("--start", default="2018-01-01")
    ap.add_argument("--end", default="2026-06-30")
    ap.add_argument("--source", default="VCI")
    ap.add_argument("--per-minute", type=int, default=18)
    args = ap.parse_args()

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if not symbols:
        from research.unified_ablation import static_sector_map
        universe = ["HPG", "SHB", "FPT", "SSI", "VIC", "VHM", "MBB", "VIX", "STB", "MWG",
                    "VCB", "VPB", "CTG", "MSN", "HDB"]
        members = sorted({s for v in static_sector_map().values() for s in v})
        symbols = ["VNINDEX"] + universe + [s for s in members if s not in universe]

    os.makedirs(args.out, exist_ok=True)
    gap = 60.0 / args.per_minute
    for n, s in enumerate(symbols, 1):
        path = os.path.join(args.out, f"{s}.csv")
        if os.path.exists(path):
            continue
        for attempt in range(3):
            try:
                t0 = time.time()
                df = fetch(s, args.start, args.end, args.source)
                df.to_csv(path, index=False)
                print(f"[{n}/{len(symbols)}] {s}: {len(df)} rows, last {df['date'].iloc[-1]}", flush=True)
                time.sleep(max(0.0, gap - (time.time() - t0)))
                break
            except Exception as e:  # rate limit / transient network error
                print(f"[{n}/{len(symbols)}] {s}: retry {attempt + 1} ({e})", flush=True)
                time.sleep(20 * (attempt + 1))


if __name__ == "__main__":
    main()
