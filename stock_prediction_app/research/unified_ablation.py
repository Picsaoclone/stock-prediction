"""
Point-in-time backtest of the delivered unified recommendation (report Table 4.5).

    python research/unified_ablation.py --out research/results/unified_ablation.json

For every test day t the script rebuilds the modules the production code uses, with
data available up to t only:

  * Supertrend zone/confidence  - engines.supertrend_engine.get_zone_analysis on the
    last ~245 sessions (production fetches 365 calendar days);
  * sector wave                 - green-zone share and 5-day momentum of the members of
    the stock's sector (static fallback map, ~68 sessions per member as in production),
    combined with the production formula (engines.sector_wave_engine);
  * long-term trend             - scoring.unified_score.long_term_score on weekly closes
    of the last 6 years.

News and foreign/proprietary flow have no stored history, so they are unavailable and
their weight is redistributed exactly as in production. Modules are added one at a time
and each configuration is traded by the same BacktestEngine (SL 3.5 %, TP 5 %,
0.15 % commission per side, 2-day cooldown) on the same window as Table 4.4.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import warnings

import pandas as pd

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
warnings.filterwarnings("ignore")

from backtest_study import _init_worker, aggregate, load_daily, select_universe  # noqa: E402

OWN_WINDOW = 245      # ~365 calendar days, as in get_unified_signal()
SECTOR_WINDOW = 68    # ~100 calendar days, as in sector_wave_engine._stock_snapshot()
WEEKS_6Y = 313

CONFIGS = {
    "supertrend": ("supertrend",),
    "supertrend+sector": ("supertrend", "sector_wave"),
    "supertrend+sector+long_term": ("supertrend", "sector_wave", "long_term"),
}


def static_sector_map() -> dict:
    """Production static fallback: StockDataLoader.TOP_STOCKS + _fallback_industry_by_symbol."""
    from company_meta_service import _fallback_industry_by_symbol
    from stock_data_loader import StockDataLoader
    mapping = {}
    for symbol in StockDataLoader.TOP_STOCKS:
        industry = _fallback_industry_by_symbol(symbol)
        if industry:
            mapping.setdefault(industry, []).append(symbol)
    return mapping


def zone_series(df: pd.DataFrame, dates: list, window: int, symbol: str) -> dict:
    """date -> (zone, confidence_score, change_5d) using only rows <= date."""
    from engines.supertrend_engine import get_zone_analysis
    out = {}
    idx = {d: i for i, d in enumerate(df["time"])}
    for d in dates:
        i = idx.get(d)
        if i is None or i + 1 < 25:
            continue
        w = df.iloc[max(0, i + 1 - window): i + 1].reset_index(drop=True)
        try:
            z = get_zone_analysis(symbol, w)
        except Exception:
            continue
        close = w["close"]
        ch5 = float((close.iloc[-1] / close.iloc[-6] - 1) * 100) if len(close) > 5 else 0.0
        out[d] = (z["zone"], float(z["confidence_score"]), ch5)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.path.join(APP_DIR, "..", "data", "daily"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--symbols", default="")
    ap.add_argument("--liq-start", default="2025-12-01")
    ap.add_argument("--end", default="2026-03-10")
    ap.add_argument("--test-days", type=int, default=200)
    ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()

    from backtest_engine import BacktestEngine
    from engines.supertrend_engine import ZONE_GREEN
    from engines.sector_wave_engine import _normalize_momentum
    from scoring import unified_score as us

    weights, weight_source = us.load_weights()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] or \
        select_universe(args.data_dir, args.liq_start, args.end, 15)
    sector_map = static_sector_map()
    sector_of = {s: sec for sec, members in sector_map.items() for s in members}
    print("Universe:", symbols, "| weights:", weight_source, flush=True)
    print("Static sector map:", {k: len(v) for k, v in sector_map.items()}, flush=True)

    end = pd.Timestamp(args.end)
    frames = {}
    for s in set(symbols) | set(sector_of):
        path = os.path.join(args.data_dir, f"{s}.csv")
        if os.path.exists(path):
            df = load_daily(path)
            frames[s] = df[df["time"] <= end].reset_index(drop=True)

    # Common test dates = last test-days sessions of the first symbol's window
    ref = frames[symbols[0]].iloc[-(args.warmup + args.test_days):]
    test_dates = list(ref["time"].iloc[args.warmup:])

    t0 = time.time()
    from concurrent.futures import ProcessPoolExecutor
    jobs = [("member", s, SECTOR_WINDOW) for s in sector_of if s in frames] + \
           [("own", s, OWN_WINDOW) for s in symbols]
    member_zones, own_zones = {}, {}
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker, initargs=("",)) as pool:
        futs = [(kind, s, pool.submit(zone_series, frames[s], test_dates, win, s)) for kind, s, win in jobs]
        for kind, s, fut in futs:
            (member_zones if kind == "member" else own_zones)[s] = fut.result()
    print(f"Zones computed in {time.time() - t0:.0f}s", flush=True)

    def sector_score(sector: str, d) -> float | None:
        snaps = [member_zones[m][d] for m in sector_map.get(sector, []) if d in member_zones.get(m, {})]
        if not snaps:
            return None
        green = sum(1 for z, _, _ in snaps if z == ZONE_GREEN) / len(snaps)
        mom = sum(c for _, _, c in snaps) / len(snaps)
        return green * 100 * 0.6 + _normalize_momentum(mom) * 0.4   # production formula

    def long_term(symbol: str, d) -> dict:
        df = frames[symbol]
        hist = df[df["time"] <= d].set_index("time")["close"]
        weekly = hist.resample("W-FRI").last().dropna().iloc[-WEEKS_6Y:]
        return us.long_term_score(weekly.tolist())

    results = []
    for cfg, modules in CONFIGS.items():
        for s in symbols:
            df = frames[s].iloc[-(args.warmup + args.test_days):].reset_index(drop=True)
            lt_cache = {}

            def provider(window_df, i, s=s, df=df, modules=modules, lt_cache=lt_cache):
                d = df["time"].iloc[i]
                z = own_zones[s].get(d)
                parts = {m: (0.0, False) for m in us.MODULES}
                if z:
                    parts["supertrend"] = (us.supertrend_module_score(z[1]), True)
                if "sector_wave" in modules and s in sector_of:
                    sc = sector_score(sector_of[s], d)
                    if sc is not None:
                        parts["sector_wave"] = (us.sector_module_score(sc), True)
                if "long_term" in modules:
                    if d not in lt_cache:
                        lt_cache[d] = long_term(s, d)
                    lt = lt_cache[d]
                    if lt:
                        parts["long_term"] = (lt["score"], True)
                raw, _ = us.combine(parts, weights)
                return us.label(raw)
            provider.__name__ = f"unified:{cfg}"

            res = BacktestEngine().run(df, s, initial_capital=100_000_000, commission_pct=0.15,
                                       stop_loss_pct=3.5, take_profit_pct=5.0, cooldown_days=2,
                                       train_window=args.warmup, signal_provider=provider)
            close = df["close"].iloc[args.warmup:].astype(float)
            daily = close.pct_change().dropna()
            row = {
                "symbol": s, "config": cfg, "sector": sector_of.get(s),
                "strategy_return_pct": float(res["strategy_return_pct"]),
                "buyhold_return_pct": float(res["buyhold_return_pct"]),
                "total_trades": int(res["total_trades"]),
                "winning_trades": int(res["winning_trades"]),
                "losing_trades": int(res["losing_trades"]),
                "win_rate_pct": float(res["win_rate_pct"]),
                "max_drawdown_pct": float(res["max_drawdown_pct"]),
                "buyhold_max_drawdown_pct": round(float(((close / close.cummax()) - 1).min() * -100), 2),
                "sharpe_ratio": float(res["sharpe_ratio"]),
                "buyhold_sharpe": round(float(daily.mean() / daily.std() * 252 ** 0.5), 2),
                "exposure_pct": float(res["exposure_pct"]),
                "total_commission": float(res["total_commission"]),
            }
            results.append(row)
            print(f"{cfg:30s} {s:4s} {row['strategy_return_pct']:7.2f}% vs B&H {row['buyhold_return_pct']:7.2f}%",
                  flush=True)

    summary = {cfg: aggregate([r for r in results if r["config"] == cfg]) for cfg in CONFIGS}
    payload = {"protocol": vars(args), "weights_source": weight_source,
               "sector_map_sizes": {k: len(v) for k, v in sector_map.items()},
               "universe": symbols, "summary": summary, "per_stock": results}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
