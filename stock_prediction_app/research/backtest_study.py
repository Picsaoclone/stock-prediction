"""
Reproducible walk-forward study of the TA + ML backtest engine (report Table 4.4 / Appendix C).

    python research/backtest_study.py --data-dir ../data/daily --out research/results/ta_ml_current.json

Protocol (fixed so that every number in the report can be regenerated):
  * universe  : the N most liquid symbols by average traded value (close x volume)
                between --liq-start and --end, from the stored vnstock daily exports;
  * window    : the last --test-days sessions ending at --end, after --warmup sessions;
  * capital   : VND 100 million, commission 0.15 % per side, SL 3.5 %, TP 5 %,
                2-day cooldown, ML retrained every 5 sessions on a 200-session window;
  * configs   : TA + ML, TA only (rule baseline), ML only, compared with buy-and-hold.

--engine-dir lets the same script run an older copy of the engine (e.g. the
pre-fix version exported from git) to show the effect of a code change.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import pandas as pd

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIGS = {
    "ta_ml": {"use_ta": True, "use_ml": True},
    "ta": {"use_ta": True, "use_ml": False},
    "ml": {"use_ta": False, "use_ml": True},
}


def load_daily(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df = df.rename(columns={"date": "time"})
    df["time"] = pd.to_datetime(df["time"])
    df = df.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    return df[["time", "open", "high", "low", "close", "volume"]]


def select_universe(data_dir: str, start: str, end: str, top_n: int) -> list:
    rows = []
    for path in glob.glob(os.path.join(data_dir, "*.csv")):
        symbol = os.path.splitext(os.path.basename(path))[0]
        try:
            df = pd.read_csv(path, usecols=["date", "close", "volume"])
        except (ValueError, KeyError):
            continue
        df = df[(df["date"] >= start) & (df["date"] <= end)]
        if len(df) < 20:
            continue
        # prices are stored in thousand VND
        rows.append((symbol, float((df["close"] * 1000 * df["volume"]).mean())))
    rows.sort(key=lambda r: r[1], reverse=True)
    return [s for s, _ in rows[:top_n]]


def _init_worker(engine_dir: str):
    os.environ.setdefault("LOKY_MAX_CPU_COUNT", "2")
    os.environ["PYTHONIOENCODING"] = "utf-8"
    import warnings
    warnings.filterwarnings("ignore")
    # engine_dir must take precedence over APP_DIR so an alternative engine is really used
    for d in [APP_DIR, engine_dir]:
        if d:
            if d in sys.path:
                sys.path.remove(d)
            sys.path.insert(0, d)
    import io
    sys.stdout = io.TextIOWrapper(open(os.devnull, "wb"), encoding="utf-8")  # silence engine prints


def run_one(task: dict) -> dict:
    from backtest_engine import BacktestEngine  # resolved via engine_dir first
    df = load_daily(task["path"])
    df = df[df["time"] <= pd.Timestamp(task["end"])]
    df = df.iloc[-(task["warmup"] + task["test_days"]):].reset_index(drop=True)
    kwargs = dict(CONFIGS[task["config"]])
    kwargs.update(dict(initial_capital=100_000_000, commission_pct=0.15, stop_loss_pct=3.5,
                       take_profit_pct=5.0, cooldown_days=2, ml_retrain_every=5,
                       train_window=task["train_window"]))
    t0 = time.time()
    res = BacktestEngine().run(df, task["symbol"], **kwargs)
    if "error" in res:
        return {**task, "error": res["error"]}
    start_idx = max(task["train_window"], 50)          # same rule as BacktestEngine.run
    test = df.iloc[start_idx:]
    close = test["close"].astype(float)
    daily = close.pct_change().dropna()
    bh_mdd = float(((close / close.cummax()) - 1).min() * -100)
    bh_sharpe = float(daily.mean() / daily.std() * (252 ** 0.5)) if daily.std() > 0 else 0.0
    out = {
        "symbol": task["symbol"], "config": task["config"],
        "start": str(test["time"].iloc[0])[:10], "end": str(test["time"].iloc[-1])[:10],
        "strategy_return_pct": float(res["strategy_return_pct"]),
        "buyhold_return_pct": float(res["buyhold_return_pct"]),
        "total_trades": int(res["total_trades"]),
        "winning_trades": int(res["winning_trades"]),
        "losing_trades": int(res["losing_trades"]),
        "win_rate_pct": float(res["win_rate_pct"]),
        "max_drawdown_pct": float(res["max_drawdown_pct"]),
        "buyhold_max_drawdown_pct": round(bh_mdd, 2),
        "sharpe_ratio": float(res["sharpe_ratio"]),
        "buyhold_sharpe": round(bh_sharpe, 2),
        "exposure_pct": float(res["exposure_pct"]),
        "total_commission": float(res["total_commission"]),
        "ml_diagnostics": res.get("ml_diagnostics"),
        "seconds": round(time.time() - t0, 1),
    }
    return out


def aggregate(rows: list) -> dict:
    def mean(key):
        vals = [r[key] for r in rows if r.get(key) == r.get(key)]
        return round(statistics.mean(vals), 2) if vals else None

    wins = sum(r["winning_trades"] for r in rows)
    closed = sum(r["winning_trades"] + r["losing_trades"] for r in rows)
    return {
        "n_stocks": len(rows),
        "mean_return_pct": mean("strategy_return_pct"),
        "median_return_pct": round(statistics.median(r["strategy_return_pct"] for r in rows), 2),
        "mean_buyhold_pct": mean("buyhold_return_pct"),
        "mean_buyhold_mdd_pct": mean("buyhold_max_drawdown_pct"),
        "mean_buyhold_sharpe": mean("buyhold_sharpe"),
        "median_buyhold_pct": round(statistics.median(r["buyhold_return_pct"] for r in rows), 2),
        "beat_buyhold": sum(r["strategy_return_pct"] > r["buyhold_return_pct"] for r in rows),
        "total_trades": sum(r["total_trades"] for r in rows),
        "winning_trades": wins,
        "closed_trades_with_pnl": closed,
        "win_rate_pct": round(100 * wins / closed, 1) if closed else 0.0,
        "mean_max_drawdown_pct": mean("max_drawdown_pct"),
        "mean_sharpe": mean("sharpe_ratio"),
        "mean_exposure_pct": mean("exposure_pct"),
        "total_commission_vnd": round(sum(r["total_commission"] for r in rows)),
        "ml_train_failures": sum((r.get("ml_diagnostics") or {}).get("train_failures", 0) for r in rows),
        "ml_train_attempts": sum((r.get("ml_diagnostics") or {}).get("train_attempts", 0) for r in rows),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.path.join(APP_DIR, "..", "data", "daily"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--engine-dir", default="", help="directory with an alternative backtest_engine.py")
    ap.add_argument("--configs", default="ta_ml,ta,ml")
    ap.add_argument("--symbols", default="", help="comma list; default = liquidity universe")
    ap.add_argument("--top-n", type=int, default=15)
    ap.add_argument("--liq-start", default="2025-12-01")
    ap.add_argument("--end", default="2026-03-10")
    ap.add_argument("--test-days", type=int, default=200)
    ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--train-window", type=int, default=200)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] or \
        select_universe(args.data_dir, args.liq_start, args.end, args.top_n)
    print("Universe:", ", ".join(symbols), flush=True)

    tasks = [{"symbol": s, "config": c, "path": os.path.join(args.data_dir, f"{s}.csv"),
              "end": args.end, "warmup": args.warmup, "test_days": args.test_days,
              "train_window": args.train_window}
             for c in args.configs.split(",") for s in symbols]
    results = []
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker,
                             initargs=(os.path.abspath(args.engine_dir) if args.engine_dir else "",)) as pool:
        futures = {pool.submit(run_one, t): t for t in tasks}
        for fut in as_completed(futures):
            r = fut.result()
            results.append(r)
            print(f"[{len(results)}/{len(tasks)}] {r.get('config')} {r.get('symbol')} "
                  f"{r.get('strategy_return_pct', r.get('error'))}", flush=True)

    summary = {}
    for c in args.configs.split(","):
        rows = [r for r in results if r.get("config") == c and "error" not in r]
        if rows:
            summary[c] = aggregate(rows)
    payload = {"protocol": vars(args), "universe": symbols, "summary": summary,
               "per_stock": sorted(results, key=lambda r: (r.get("config"), -r.get("buyhold_return_pct", 0)))}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
