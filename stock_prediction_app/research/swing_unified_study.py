"""
Point-in-time evaluation of the delivered unified recommendation, traded as a swing /
position strategy (report Section 4.4).

    python research/swing_unified_study.py --end 2026-03-10 --test-days 200 \
        --out research/results/swing_historical.json
    python research/swing_unified_study.py --end 2026-06-30 --test-days 77 \
        --out research/results/swing_live.json

For every test day t the modules are rebuilt from data available at the close of t only:

  * Supertrend zone / confidence  (engines.supertrend_engine, last ~245 sessions);
  * sector wave                   (green share + 5-day momentum of the sector members,
                                   production formula and static fallback sector map);
  * news                          (CafeF headlines published before 14:30 of t, scored by
                                   scoring.news_score - the production keyword fallback; the
                                   LLM classification is not replayed, see the report);
  * long-term trend               (scoring.unified_score.long_term_score, 6 years weekly);
  * ML filter                     (RF + GB of ml_prediction, walk-forward, retrained every
                                   5 sessions on 200 sessions with a 5-session embargo).

Foreign / proprietary flow has no stored history and is unavailable; its weight is
redistributed exactly as in production.

Trading rules (fixed before any run, identical for every configuration):
  entry : unified label is a buy state, the stock's own Supertrend zone is GREEN and its
          sector is not classified WEAK (when the sector module is used); with the ML filter
          the entry is also vetoed when the model predicts a fall;
  exit  : Supertrend turns PINK or the unified label turns to a sell state, or a 3 x ATR(14)
          chandelier trailing stop is hit (intraday, gap-aware);
  other : minimum holding period 3 sessions (T+ settlement), 5-session rest after an exit,
          no fixed take-profit, VND 100 million, 0.15 % commission per side.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(APP_DIR)
sys.path.insert(0, APP_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
warnings.filterwarnings("ignore")

from backtest_study import _init_worker, aggregate, load_daily  # noqa: E402
from unified_ablation import OWN_WINDOW, SECTOR_WINDOW, WEEKS_6Y, static_sector_map, zone_series  # noqa: E402

UNIVERSE = "HPG,SHB,FPT,SSI,VIC,VHM,MBB,VIX,STB,MWG,VCB,VPB,CTG,MSN,HDB"

CONFIGS = {
    "supertrend":            {"modules": ("supertrend",), "ml_filter": False},
    "st+sector":             {"modules": ("supertrend", "sector_wave"), "ml_filter": False},
    "st+sector+news":        {"modules": ("supertrend", "sector_wave", "news"), "ml_filter": False},
    "st+sector+news+lt":     {"modules": ("supertrend", "sector_wave", "news", "long_term"), "ml_filter": False},
    "st+sector+news+lt+ml":  {"modules": ("supertrend", "sector_wave", "news", "long_term"), "ml_filter": True},
}

RULES = dict(initial_capital=100_000_000, commission_pct=0.15, stop_loss_pct=0.0, take_profit_pct=0.0,
             trailing_atr_mult=3.0, atr_period=14, min_hold_days=3, cooldown_days=5)
SECTOR_WEAK_BELOW = 40.0          # production wave_status boundary (engines.sector_wave_engine)
NEWS_LOOKBACK_DAYS = 14           # older headlines have decayed to < 1 % weight
DECISION_CUTOFF = pd.Timedelta(hours=14, minutes=30)   # before the closing auction
FORWARD_DAYS = 5                  # horizon of the information-coefficient diagnostic


def ml_series(df: pd.DataFrame, dates: list, symbol: str, train_window: int = 200,
              retrain_every: int = 5, embargo: int = 5) -> dict:
    """date -> 'MUA'/'GIỮ'/'BÁN' with the same walk-forward schedule as BacktestEngine."""
    from ml_prediction import MLPredictor
    model, trained_at, last = MLPredictor(), -999, "GIỮ"
    idx = {d: i for i, d in enumerate(df["time"])}
    out = {}
    for d in dates:
        i = idx.get(d)
        if i is None or i < train_window:
            continue
        window = df.iloc[max(0, i - train_window - 20): i + 1].reset_index(drop=True)
        if i - trained_at >= retrain_every:
            try:
                res = model.train(window.iloc[:-1].copy(), symbol, embargo_days=embargo)
                if "error" not in res:
                    trained_at = i
            except Exception:
                pass
        try:
            pred = model.predict(window, symbol)
            if pred:
                last = pred["ml_signal"]
        except Exception:
            pass
        out[d] = last
    return out


def load_news(news_dir: str, symbol: str) -> pd.DataFrame:
    path = os.path.join(news_dir, f"{symbol}.csv")
    if not os.path.exists(path):
        return pd.DataFrame(columns=["publish_time", "title", "available"])
    df = pd.read_csv(path)
    df["publish_time"] = pd.to_datetime(df["publish_time"])
    # A time of exactly 00:00 is a date-only stamp: treat it as known only after that day.
    date_only = (df["publish_time"].dt.hour == 0) & (df["publish_time"].dt.minute == 0)
    df["available"] = df["publish_time"] + np.where(date_only, pd.Timedelta(hours=23, minutes=59), pd.Timedelta(0))
    return df.sort_values("available", ascending=False).reset_index(drop=True)


def news_at(news: pd.DataFrame, d: pd.Timestamp):
    """Production news module at the close of day d, or None when no headline is available."""
    from scoring import news_score as ns
    cutoff = d + DECISION_CUTOFF
    rows = news[(news["available"] <= cutoff) & (news["available"] > cutoff - pd.Timedelta(days=NEWS_LOOKBACK_DAYS))]
    if rows.empty:
        return None
    decision = d + pd.Timedelta(hours=15)
    items = [(t, (decision - p).total_seconds() / 3600.0) for t, p in zip(rows["title"], rows["publish_time"])]
    return ns.score_headlines(items)


def spearman(a, b) -> float | None:
    s = pd.DataFrame({"a": a, "b": b}).dropna()
    if len(s) < 5 or s["a"].nunique() < 2 or s["b"].nunique() < 2:
        return None
    return float(s["a"].rank().corr(s["b"].rank()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.path.join(ROOT_DIR, "data", "daily_live"))
    ap.add_argument("--news-dir", default=os.path.join(ROOT_DIR, "data", "news_history"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--symbols", default=UNIVERSE)
    ap.add_argument("--end", default="2026-03-10")
    ap.add_argument("--test-days", type=int, default=200)
    ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--ref-symbol", default="VNINDEX", help="trading calendar of the test window")
    args = ap.parse_args()

    from backtest_engine import BacktestEngine
    from engines.supertrend_engine import ZONE_GREEN, ZONE_PINK
    from engines.sector_wave_engine import _normalize_momentum
    from scoring import unified_score as us

    weights, weight_source = us.load_weights()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    sector_map = static_sector_map()
    sector_of = {s: sec for sec, members in sector_map.items() for s in members}
    end = pd.Timestamp(args.end)
    frames = {}
    for s in set(symbols) | set(sector_of):
        path = os.path.join(args.data_dir, f"{s}.csv")
        if os.path.exists(path):
            df = load_daily(path)
            frames[s] = df[df["time"] <= end].reset_index(drop=True)
    ref_path = os.path.join(args.data_dir, f"{args.ref_symbol}.csv")
    ref_frame = load_daily(ref_path) if os.path.exists(ref_path) else frames[symbols[0]]
    ref_frame = ref_frame[ref_frame["time"] <= end].reset_index(drop=True)
    ref = ref_frame.iloc[-(args.warmup + args.test_days):]
    test_dates = list(ref["time"].iloc[args.warmup:])
    calendar = list(ref_frame["time"])

    # Stocks without any trade in the test window cannot be evaluated; stocks that stop trading
    # inside the window (suspension, delisting) are kept - no survivorship filter - and valued at
    # their last price, with no new entries, from the first missing session on.
    excluded, halted = {}, {s: set() for s in symbols}
    for s in list(symbols):
        f = frames.get(s)
        if f is None or f["time"].iloc[-1] < test_dates[0]:
            excluded[s] = "no trading in the test window"
            symbols.remove(s)
            continue
        own = set(f["time"])
        span = calendar[-(args.warmup + args.test_days):]          # sessions the backtest uses
        missing = [d for d in span if d >= f["time"].iloc[0] and d not in own]
        if missing:
            g = f.set_index("time").reindex([d for d in calendar if d >= f["time"].iloc[0]])
            g["close"] = g["close"].ffill()
            for col in ("open", "high", "low"):
                g[col] = g[col].fillna(g["close"])
            g["volume"] = g["volume"].fillna(0)
            frames[s] = g.reset_index().rename(columns={"index": "time"})
            halted[s] = {d for d in missing if d >= test_dates[0]}
            if halted[s]:
                print(f"{s}: {len(halted[s])} test sessions without trading (valued at last price)", flush=True)
    if excluded:
        print("Excluded:", excluded, flush=True)
    print(f"Universe {symbols} | weights: {weight_source} | test {test_dates[0].date()} .. "
          f"{test_dates[-1].date()} ({len(test_dates)} sessions)", flush=True)

    # ---- point-in-time module inputs (parallel) ----
    t0 = time.time()
    member_zones, own_zones, ml_sig = {}, {}, {}
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker, initargs=("",)) as pool:
        futs = [("member", s, pool.submit(zone_series, frames[s], test_dates, SECTOR_WINDOW, s))
                for s in sector_of if s in frames]
        futs += [("own", s, pool.submit(zone_series, frames[s], test_dates, OWN_WINDOW, s)) for s in symbols]
        futs += [("ml", s, pool.submit(ml_series, frames[s], test_dates, s)) for s in symbols]
        for kind, s, fut in futs:
            {"member": member_zones, "own": own_zones, "ml": ml_sig}[kind][s] = fut.result()
    print(f"Zones + ML computed in {time.time() - t0:.0f}s", flush=True)

    def sector_score(sector: str, d):
        snaps = [member_zones[m][d] for m in sector_map.get(sector, []) if d in member_zones.get(m, {})]
        if not snaps:
            return None
        green = sum(1 for z, _, _ in snaps if z == ZONE_GREEN) / len(snaps)
        mom = sum(c for _, _, c in snaps) / len(snaps)
        return green * 100 * 0.6 + _normalize_momentum(mom) * 0.4   # production formula

    # ---- module values per (symbol, day), shared by all configurations ----
    modules = {}   # (s, d) -> dict
    news_cov = {}
    for s in symbols:
        news = load_news(args.news_dir, s)
        hist = frames[s].set_index("time")["close"]
        n_avail = 0
        for d in test_dates:
            z = own_zones[s].get(d)
            sec = sector_score(sector_of[s], d) if s in sector_of else None
            nw = news_at(news, d)
            n_avail += nw is not None
            weekly = hist[hist.index <= d].resample("W-FRI").last().dropna().iloc[-WEEKS_6Y:]
            lt = us.long_term_score(weekly.tolist())
            modules[(s, d)] = {
                "zone": z[0] if z else None,
                "supertrend": us.supertrend_module_score(z[1]) if z else None,
                "sector_raw": sec,
                "sector_wave": us.sector_module_score(sec) if sec is not None else None,
                "news": nw["score"] if nw else None,
                "news_count": nw["news_count"] if nw else 0,
                "long_term": lt["score"] if lt else None,
                "ml": ml_sig[s].get(d),
            }
        news_cov[s] = {"headlines_total": int(len(news)), "days_with_news_pct": round(100 * n_avail / len(test_dates), 1)}

    def decision(s, d, cfg):
        m = modules[(s, d)]
        parts = {k: (0.0, False) for k in us.MODULES}
        for k in cfg["modules"]:
            if m.get(k) is not None:
                parts[k] = (float(m[k]), True)
        raw, _ = us.combine(parts, weights)
        lab = us.label(raw)
        if m["zone"] == ZONE_PINK or "BÁN" in lab:
            return "BÁN", raw
        entry = "MUA" in lab and m["zone"] == ZONE_GREEN
        if entry and "sector_wave" in cfg["modules"] and m["sector_raw"] is not None:
            entry = m["sector_raw"] >= SECTOR_WEAK_BELOW
        if entry and cfg["ml_filter"]:
            entry = m["ml"] != "BÁN"
        return ("MUA" if entry else "GIỮ"), raw

    # ---- trading ----
    months = len(test_dates) / 21.0
    results, trade_log = [], []
    for name, cfg in CONFIGS.items():
        for s in symbols:
            df = frames[s].iloc[-(args.warmup + args.test_days):].reset_index(drop=True)

            def provider(window_df, i, s=s, df=df, cfg=cfg):
                d = df["time"].iloc[i]
                if d in halted[s]:
                    return "GIỮ"      # no trading possible; open positions keep their last price
                return decision(s, d, cfg)[0]
            provider.__name__ = f"swing:{name}"

            res = BacktestEngine().run(df, s, train_window=args.warmup, signal_provider=provider, **RULES)
            close = df["close"].iloc[args.warmup:].astype(float)
            daily = close.pct_change().dropna()
            pairs = res.get("trade_pairs", [])
            reasons = {}
            for p in pairs:
                reasons[p["exit_reason"]] = reasons.get(p["exit_reason"], 0) + 1
                trade_log.append({"config": name, "symbol": s, **{k: p[k] for k in (
                    "entry_date", "exit_date", "entry_price", "exit_price", "pnl_pct", "exit_reason", "holding_days")}})
            row = {
                "symbol": s, "config": name, "sector": sector_of.get(s),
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
                "mean_holding_days": round(statistics.mean(p["holding_days"] for p in pairs), 1) if pairs else 0.0,
                "exit_reasons": reasons,
            }
            results.append(row)
        print(f"{name:24s} done", flush=True)

    summary = {}
    for name in CONFIGS:
        rows = [r for r in results if r["config"] == name]
        agg = aggregate(rows)
        pairs = [t for t in trade_log if t["config"] == name]
        agg["trades_per_stock"] = round(agg["total_trades"] / len(rows), 2)
        agg["trades_per_stock_per_month"] = round(agg["total_trades"] / len(rows) / months, 2)
        agg["mean_holding_days"] = round(statistics.mean(t["holding_days"] for t in pairs), 1) if pairs else 0.0
        agg["mean_trade_pnl_pct"] = round(statistics.mean(t["pnl_pct"] for t in pairs), 2) if pairs else 0.0
        agg["stocks_without_trade"] = sum(1 for r in rows if r["total_trades"] == 0)
        reasons = {}
        for t in pairs:
            reasons[t["exit_reason"]] = reasons.get(t["exit_reason"], 0) + 1
        agg["exit_reasons"] = reasons
        summary[name] = agg

    # ---- module diagnostic: rank information coefficient vs forward 5-session return ----
    fwd = {}
    for s in symbols:
        c = frames[s].set_index("time")["close"].astype(float)
        f = c.shift(-FORWARD_DAYS) / c - 1
        for d in test_dates:
            fwd[(s, d)] = np.nan if d in halted[s] else f.get(d, np.nan)
    ic = {}
    for key in ("supertrend", "sector_wave", "news", "long_term"):
        vals = []
        for d in test_dates:
            v = spearman([modules[(s, d)][key] for s in symbols], [fwd[(s, d)] for s in symbols])
            if v is not None:
                vals.append(v)
        ic[key] = {"mean_ic": round(statistics.mean(vals), 3) if vals else None,
                   "ic_t_stat": round(statistics.mean(vals) / (statistics.stdev(vals) / len(vals) ** 0.5), 2)
                   if len(vals) > 2 and statistics.stdev(vals) > 0 else None,
                   "days": len(vals)}
    # ML: hit rate of 'BÁN' (fall) and 'MUA' (rise) calls on the forward 5-session return
    ml_hits = {"MUA": [0, 0], "BÁN": [0, 0], "GIỮ": [0, 0]}
    for (s, d), m in modules.items():
        r = fwd[(s, d)]
        if m["ml"] in ml_hits and r == r:
            ml_hits[m["ml"]][1] += 1
            ml_hits[m["ml"]][0] += int((r > 0) if m["ml"] == "MUA" else (r < 0) if m["ml"] == "BÁN" else abs(r) < 0.02)
    ic["ml_calls"] = {k: {"n": n, "hit_rate_pct": round(100 * h / n, 1) if n else None} for k, (h, n) in ml_hits.items()}
    base_up = [fwd[k] > 0 for k in modules if fwd[k] == fwd[k]]
    ic["base_rate_up_pct"] = round(100 * sum(base_up) / len(base_up), 1) if base_up else None

    protocol = {k: (os.path.relpath(v, ROOT_DIR).replace("\\", "/") if k in ("data_dir", "news_dir", "out") else v)
                for k, v in vars(args).items()}
    protocol.update({"rules": RULES, "sector_weak_below": "production WEAK boundary",
                     "news_lookback_days": NEWS_LOOKBACK_DAYS, "decision_cutoff": "14:30",
                     "first_test_day": str(test_dates[0].date()), "last_test_day": str(test_dates[-1].date()),
                     "test_sessions": len(test_dates)})
    payload = {"protocol": protocol, "weights_source": weight_source, "universe": symbols,
               "excluded": excluded, "halted_sessions": {k: len(v) for k, v in halted.items() if v},
               "sector_coverage": {s: sector_of.get(s) for s in symbols},
               "news_coverage": news_cov, "summary": summary, "module_ic": ic,
               "per_stock": results, "trades": trade_log}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
    for name, agg in summary.items():
        print(f"{name:24s} mean {agg['mean_return_pct']:7.2f}%  median {agg['median_return_pct']:7.2f}%  "
              f"trades {agg['total_trades']:3d} ({agg['trades_per_stock_per_month']:.2f}/stock/month)  "
              f"win {agg['win_rate_pct']:5.1f}%  MDD {agg['mean_max_drawdown_pct']:5.2f}  "
              f"Sharpe {agg['mean_sharpe']:5.2f}  beat B&H {agg['beat_buyhold']}/{agg['n_stocks']}  hold {agg['mean_holding_days']}d")
    print("B&H mean", summary["supertrend"]["mean_buyhold_pct"], "median", summary["supertrend"]["median_buyhold_pct"])
    print(json.dumps(ic, ensure_ascii=False))
    print(json.dumps(news_cov))


if __name__ == "__main__":
    main()
