"""
Point-in-time selection of the "volatile / news-driven" universe (report Section 4.4.4).

    python research/select_volatile_universe.py --data-dir ../data/daily \
        --out research/results/volatile_universe.json

Rule (fixed before any backtest of this universe):
  * only information before the first test day (--start) is used, so the selection cannot
    look at the returns being evaluated;
  * liquidity: mean traded value of the last 120 sessions >= --min-value-bn (VND billion);
  * rank by annualized volatility of daily log returns over the last 250 sessions;
  * stocks of the large-cap universe of Table 4.6 are excluded (the two sets are disjoint);
  * the stocks named by the reviewer (--include) are always kept; the rest of the list is
    filled by volatility rank up to --size stocks.
"""

from __future__ import annotations

import argparse
import glob
import json
import os

import numpy as np
import pandas as pd

LARGE_CAP = "HPG,SHB,FPT,SSI,VIC,VHM,MBB,VIX,STB,MWG,VCB,VPB,CTG,MSN,HDB"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="2025-05-22")
    ap.add_argument("--min-value-bn", type=float, default=50.0)
    ap.add_argument("--size", type=int, default=15)
    ap.add_argument("--include", default="NVL,DGC,LPB")
    args = ap.parse_args()

    start = pd.Timestamp(args.start)
    exclude = set(LARGE_CAP.split(","))
    include = [s.strip().upper() for s in args.include.split(",") if s.strip()]
    rows = []
    for path in glob.glob(os.path.join(args.data_dir, "*.csv")):
        sym = os.path.splitext(os.path.basename(path))[0]
        try:
            d = pd.read_csv(path, usecols=["date", "close", "volume"])
        except (ValueError, KeyError):
            continue
        d["date"] = pd.to_datetime(d["date"])
        d = d[d["date"] < start].sort_values("date")
        if len(d) < 500 or d["date"].iloc[-1] < start - pd.Timedelta(days=10):
            continue
        last = d.iloc[-250:]
        value_bn = float((last["close"] * 1000 * last["volume"]).iloc[-120:].mean() / 1e9)
        vol = float(np.log(last["close"]).diff().dropna().std() * np.sqrt(252) * 100)
        rows.append({"symbol": sym, "value_bn": round(value_bn, 1), "volatility_pct": round(vol, 1)})
    df = pd.DataFrame(rows)
    liquid = df[(df["value_bn"] >= args.min_value_bn) & (~df["symbol"].isin(exclude))]
    ranked = liquid.sort_values("volatility_pct", ascending=False)
    chosen = list(include)
    for s in ranked["symbol"]:
        if len(chosen) >= args.size:
            break
        if s not in chosen:
            chosen.append(s)
    table = df.set_index("symbol").loc[chosen].reset_index().to_dict("records")
    payload = {"rule": {k: v for k, v in vars(args).items() if k not in ("data_dir", "out")},
               "candidates_with_history": int(len(df)), "liquid_candidates": int(len(liquid)),
               "universe": chosen, "stocks": table}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(",".join(chosen))
    for r in table:
        print(r)


if __name__ == "__main__":
    main()
