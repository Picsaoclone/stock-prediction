"""Unified score (weight redistribution, labels, config loading) and execution rules of the backtest."""
import json

import numpy as np
import pandas as pd
import pytest

from scoring import unified_score as us

# Illustrative weights only - the production weights are confidential and live in config/.
W = {"news": 0.30, "long_term": 0.20, "flow": 0.10, "supertrend": 0.30, "sector_wave": 0.10}


def test_missing_modules_redistribute_weight():
    parts = {"news": (0, False), "long_term": (0, False), "flow": (0, False),
             "supertrend": (60.0, True), "sector_wave": (-20.0, True)}
    combined, eff = us.combine(parts, W)
    tot = W["supertrend"] + W["sector_wave"]
    assert eff == pytest.approx({"supertrend": W["supertrend"] / tot, "sector_wave": W["sector_wave"] / tot})
    assert combined == pytest.approx(60 * W["supertrend"] / tot - 20 * W["sector_wave"] / tot)


def test_missing_module_is_not_a_neutral_vote():
    only_st = {"supertrend": (40.0, True), "news": (0.0, False)}
    with_neutral_news = {"supertrend": (40.0, True), "news": (0.0, True)}
    assert us.combine(only_st, W)[0] == pytest.approx(40.0)
    assert us.combine(with_neutral_news, W)[0] < 40.0


def test_all_modules_missing_falls_back_to_supertrend_value():
    assert us.combine({"supertrend": (12.0, False)}, W)[0] == 12.0


@pytest.mark.parametrize("raw,lab", [(80, "MUA MẠNH"), (50, "MUA MẠNH"), (20, "MUA"), (0, "GIỮ"),
                                     (-20, "GIỮ"), (-20.1, "BÁN"), (-50, "BÁN"), (-80, "BÁN MẠNH")])
def test_label_thresholds(raw, lab):
    assert us.label(raw) == lab


def test_module_scales():
    assert us.supertrend_module_score(100) == pytest.approx(80)
    assert us.supertrend_module_score(0) == pytest.approx(-80)
    assert us.sector_module_score(50) == 0


def test_weights_from_env_override_files(monkeypatch):
    monkeypatch.setenv("UNIFIED_SCORE_WEIGHTS", json.dumps({"supertrend": 1, "news": 0}))
    weights, source = us.load_weights(force_reload=True)
    assert source == "env" and weights["supertrend"] == 1.0 and weights["news"] == 0.0
    monkeypatch.setenv("UNIFIED_SCORE_WEIGHTS", json.dumps({"supertrend": -1}))
    with pytest.raises(ValueError):
        us.load_weights(force_reload=True)
    monkeypatch.delenv("UNIFIED_SCORE_WEIGHTS")
    us.load_weights(force_reload=True)


def test_example_weights_are_neutral():
    import os
    path = os.path.join(os.path.dirname(us.__file__), "..", "config", "scoring_weights.example.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    values = [data[m] for m in us.MODULES]
    assert len(set(values)) == 1, "the committed example must not reveal production weights"


def test_long_term_score_bounded_and_directional():
    up = us.long_term_score(list(np.linspace(10, 40, 300)))
    down = us.long_term_score(list(np.linspace(40, 10, 300)))
    assert 25 <= up["score"] <= 80 and up["label"] == "TĂNG DÀI HẠN"
    assert -80 <= down["score"] <= -25 and down["label"] == "GIẢM DÀI HẠN"
    assert us.long_term_score([1.0] * 10) == {}


# --- execution rules of the backtest engine (signal_provider path, no TA/ML) -------------

def flat_then(prices):
    n = len(prices)
    t = pd.bdate_range("2025-01-01", periods=n)
    p = np.array(prices, dtype=float)
    return pd.DataFrame({"time": t, "open": p, "high": p * 1.001, "low": p * 0.999, "close": p,
                         "volume": np.full(n, 1_000_000)})


def run_with_provider(df, actions, **kw):
    assert len(df) >= 70, "engine needs train_window + 20 rows"
    from backtest_engine import BacktestEngine

    def provider(window_df, i):
        return actions.get(i, "GIỮ")
    provider.__name__ = "test_provider"
    return BacktestEngine().run(df, "SYN", train_window=50, min_data_for_ta=50,
                                signal_provider=provider, **kw)


def test_take_profit_fills_at_target_and_charges_commission_both_sides():
    prices = [10.0] * 70 + [10.0, 10.2, 10.6, 10.6]
    df = flat_then(prices)
    res = run_with_provider(df, {70: "MUA"}, take_profit_pct=5.0, stop_loss_pct=3.5, commission_pct=0.15)
    pair = res["trade_pairs"][0]
    assert pair["exit_reason"] == "TAKE PROFIT"
    assert pair["exit_price"] == pytest.approx(10.5, abs=0.5)
    gross = pair["shares"] * (10.5 - 10.0)
    fees = pair["shares"] * 10.0 * 0.0015 + pair["shares"] * 10.5 * 0.0015
    assert pair["pnl_value"] == pytest.approx(gross - fees, abs=1)
    assert res["config"]["signal_provider"] == "test_provider"


def test_stop_loss_uses_intraday_low():
    prices = [10.0] * 70 + [10.0, 9.9, 9.5, 9.5]
    df = flat_then(prices)
    df.loc[72, "low"] = 9.4
    res = run_with_provider(df, {70: "MUA"}, take_profit_pct=5.0, stop_loss_pct=3.5)
    pair = res["trade_pairs"][0]
    assert pair["exit_reason"] == "STOP LOSS"
    assert pair["exit_price"] == pytest.approx(9.65, abs=0.5)


def test_cooldown_blocks_immediate_reentry():
    prices = [10.0] * 70
    df = flat_then(prices)
    res = run_with_provider(df, {60: "MUA", 61: "BÁN", 62: "MUA", 63: "MUA", 64: "MUA"}, cooldown_days=2)
    buys = [t for t in res["trades"] if t["type"] == "MUA"]
    dates = [str(df["time"].iloc[i])[:10] for i in (60, 64)]
    assert [b["date"] for b in buys] == dates


def test_static_sector_fallback_covers_all_sectors():
    """Regression: SHB / VIX had no fallback sector and the oil & gas group was always empty."""
    from company_meta_service import _fallback_industry_by_symbol as industry
    assert industry("SHB") == "Ngân hàng"
    assert industry("VIX") == "Chứng khoán"
    assert industry("GAS") == "Dầu khí"
    assert industry("POW") == "Điện - Năng lượng"
    from engines.sector_wave_engine import SECTOR_LIST, _fallback_symbol_universe
    universe = _fallback_symbol_universe()
    assert all(universe.get(sector) for sector in SECTOR_LIST)


def test_min_hold_blocks_early_exit_and_fills_stop_at_gap_open():
    """T+3: a sell signal and a stop touched on day 1 are deferred; the fill is min(stop, open)."""
    prices = [10_000.0] * 70 + [10_000.0, 9_400.0, 9_300.0, 9_200.0, 9_200.0]
    df = flat_then(prices)
    res = run_with_provider(df, {70: "MUA", 71: "BÁN"}, take_profit_pct=0, stop_loss_pct=3.5,
                            min_hold_days=3)
    pair = res["trade_pairs"][0]
    assert pair["exit_date"] == str(df["time"].iloc[73])[:10]
    assert pair["exit_reason"] == "STOP LOSS"
    assert pair["exit_price"] == pytest.approx(9_200, abs=1)   # gap below the 9,650 stop
    assert res["config"]["min_hold_days"] == 3


def test_atr_trailing_stop_follows_the_peak():
    prices = [10_000.0] * 70 + [10_000.0, 10_500.0, 11_000.0, 11_500.0, 12_000.0, 11_000.0, 10_000.0, 10_000.0]
    df = flat_then(prices)
    df["high"] = df["close"] * 1.01
    df["low"] = df["close"] * 0.99
    df["open"] = df["close"].shift(1).fillna(df["close"])   # no overnight gaps
    df["low"] = df[["low", "open"]].min(axis=1)
    res = run_with_provider(df, {70: "MUA"}, take_profit_pct=0, stop_loss_pct=0,
                            trailing_atr_mult=2.0, atr_period=5)
    pair = res["trade_pairs"][0]
    assert pair["exit_reason"] == "ATR TRAILING STOP"
    assert pair["exit_price"] > 10_000        # locked part of the run-up
    assert pair["exit_date"] > str(df["time"].iloc[74])[:10]
    assert res["total_trades"] == len(res["trade_pairs"]) == 1   # new exit types are counted


# --- news module (shared by the API and the point-in-time backtest) ------------------------

def test_news_keyword_fallback_direction_and_strength():
    from scoring import news_score as ns
    assert ns.infer_direction_strength("Lợi nhuận quý 3 đạt kỷ lục")[:2] == ("positive", "high")
    assert ns.infer_direction_strength("Cổ phiếu bị bán tháo")[:2] == ("negative", "high")
    assert ns.infer_direction_strength("Doanh thu tăng nhưng lợi nhuận giảm")[0] == "mixed"
    assert ns.infer_direction_strength("Thông báo họp đại hội cổ đông") == ("neutral", "low", 0.20)


def test_news_score_decays_and_is_bounded():
    from scoring import news_score as ns
    fresh = ns.score_headlines([("Lợi nhuận đạt kỷ lục", 1.0)] * 30)
    old = ns.score_headlines([("Lợi nhuận đạt kỷ lục", 24.0 * 30)] * 30)
    assert 0 < fresh["score"] <= 80 and fresh["label"] == "TÍCH CỰC"
    assert abs(old["score"]) < 1 and old["label"] == "TRUNG LẬP"
    neg = ns.score_headlines([("Cổ phiếu bị bán tháo", 2.0)] * 3)
    assert neg["score"] <= -25 and neg["label"] == "TIÊU CỰC"
    assert ns.score_headlines([("x", 1.0)] * 100)["news_count"] == ns.MAX_ARTICLES
