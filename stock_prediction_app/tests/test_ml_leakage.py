"""Leakage and evaluation-protocol tests for ml_prediction and backtest_engine."""
import numpy as np
import pandas as pd
import pytest

from ml_prediction import MLPredictor, SKLEARN_AVAILABLE

pytestmark = pytest.mark.skipif(not SKLEARN_AVAILABLE, reason="scikit-learn not installed")


def synthetic_ohlcv(n=320, seed=7):
    rng = np.random.default_rng(seed)
    close = 20 * np.exp(np.cumsum(rng.normal(0.0005, 0.018, n)))
    high = close * (1 + rng.uniform(0, 0.015, n))
    low = close * (1 - rng.uniform(0, 0.015, n))
    open_ = np.r_[close[0], close[:-1]]
    vol = rng.integers(1_000_000, 5_000_000, n)
    time = pd.bdate_range("2024-01-01", periods=n)
    return pd.DataFrame({"time": time, "open": open_, "high": high, "low": low, "close": close, "volume": vol})


def test_last_forward_rows_are_purged_not_labelled_hold():
    df = synthetic_ohlcv(100)
    labels = MLPredictor()._create_labels(df, forward_days=5)
    assert labels.iloc[-5:].isna().all(), "rows without an observable 5-day return must be excluded"
    assert labels.iloc[:-5].notna().all()
    assert set(labels.dropna().unique()) <= {-1.0, 0.0, 1.0}


def test_labels_match_forward_return_definition():
    df = synthetic_ohlcv(60)
    labels = MLPredictor()._create_labels(df, forward_days=5, buy_threshold=2.0, sell_threshold=-2.0)
    fwd = (df["close"].shift(-5) / df["close"] - 1) * 100
    for i in range(len(df) - 5):
        expected = 1 if fwd[i] > 2 else (-1 if fwd[i] < -2 else 0)
        assert labels[i] == expected


def test_embargo_reduces_training_samples():
    df = synthetic_ohlcv(220)
    m = MLPredictor()
    base = m.train(df, "SYN", embargo_days=0)
    emb = m.train(df, "SYN", embargo_days=5)
    assert "error" not in base and "error" not in emb
    assert base["n_samples"] - emb["n_samples"] == 5


def test_small_window_reports_error_instead_of_silently_training():
    df = synthetic_ohlcv(80)
    res = MLPredictor().train(df, "SYN")
    assert "error" in res and res["accuracy"] == 0


def test_backtest_has_no_look_ahead():
    """Changing prices AFTER day k must not change any signal on or before day k."""
    from backtest_engine import BacktestEngine
    df = synthetic_ohlcv(260)
    k = 245
    shocked = df.copy()
    shocked.loc[k + 1:, ["open", "high", "low", "close"]] *= 1.5
    kw = dict(use_ta=False, use_ml=True, train_window=200, ml_retrain_every=10, embargo_days=5)
    a = BacktestEngine().run(df, "SYN", **kw)
    b = BacktestEngine().run(shocked, "SYN", **kw)
    cutoff = str(df["time"].iloc[k])[:10]
    sig_a = [(s["date"], s["ml_signal"], s["action"]) for s in a["signals"] if s["date"] <= cutoff]
    sig_b = [(s["date"], s["ml_signal"], s["action"]) for s in b["signals"] if s["date"] <= cutoff]
    assert sig_a and sig_a == sig_b


def test_backtest_surfaces_ml_training_failures():
    from backtest_engine import BacktestEngine
    df = synthetic_ohlcv(120)
    res = BacktestEngine().run(df, "SYN", use_ta=False, use_ml=True, train_window=60)
    diag = res["ml_diagnostics"]
    assert diag["train_attempts"] > 0
    assert diag["train_failures"] == diag["train_attempts"]
    assert diag["ml_effective"] is False
    assert res.get("warnings"), "a run whose ML never trained must say so"


def test_backtest_trains_with_default_window():
    from backtest_engine import BacktestEngine
    df = synthetic_ohlcv(260)
    res = BacktestEngine().run(df, "SYN", use_ta=False, use_ml=True, ml_retrain_every=20)
    diag = res["ml_diagnostics"]
    assert res["config"]["train_window"] == 200
    assert diag["train_failures"] == 0 and diag["ml_effective"] is True
