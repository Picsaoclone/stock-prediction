"""
Unified recommendation score - one pure function shared by the API
("Today's recommendations", /api/analyze, portfolio) and the research backtests.

Module weights are company-confidential and are therefore NOT stored in source
code. They are loaded, in order of precedence, from:

  1. the UNIFIED_SCORE_WEIGHTS environment variable (JSON object);
  2. config/scoring_weights.json  (server-side file, excluded from git);
  3. config/scoring_weights.example.json (neutral equal weights for development).

Each module returns a bounded score in [-80, 80]. The recommendation is the
weighted average of the modules that have data; the weight of a module without
data is redistributed to the others instead of being counted as a neutral vote.
"""

from __future__ import annotations

import json
import os
from typing import Dict, Tuple

MODULES = ("news", "long_term", "flow", "supertrend", "sector_wave")

_CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")
_PRIVATE_FILE = os.path.join(_CONFIG_DIR, "scoring_weights.json")
_EXAMPLE_FILE = os.path.join(_CONFIG_DIR, "scoring_weights.example.json")

# Label thresholds on the combined score (not confidential: they define the UI scale)
STRONG_BUY, BUY, SELL, STRONG_SELL = 50.0, 20.0, -20.0, -50.0

_cache: Dict[str, object] = {}


def _validate(weights: dict) -> Dict[str, float]:
    clean = {m: float(weights.get(m, 0.0)) for m in MODULES}
    if any(w < 0 for w in clean.values()) or sum(clean.values()) <= 0:
        raise ValueError("weights must be non-negative and not all zero")
    return clean


def load_weights(force_reload: bool = False) -> Tuple[Dict[str, float], str]:
    """Return ``(weights, source)`` where source is 'env', 'private' or 'example'."""
    if _cache and not force_reload:
        return _cache["weights"], _cache["source"]
    raw_env = os.environ.get("UNIFIED_SCORE_WEIGHTS")
    if raw_env:
        weights, source = _validate(json.loads(raw_env)), "env"
    elif os.path.exists(_PRIVATE_FILE):
        with open(_PRIVATE_FILE, encoding="utf-8") as f:
            weights, source = _validate(json.load(f)), "private"
    elif os.path.exists(_EXAMPLE_FILE):
        with open(_EXAMPLE_FILE, encoding="utf-8") as f:
            weights, source = _validate(json.load(f)), "example"
        print("⚠️ [unified_score] Using example (equal) weights - configure UNIFIED_SCORE_WEIGHTS "
              "or config/scoring_weights.json for production")
    else:
        weights, source = {m: 1.0 / len(MODULES) for m in MODULES}, "example"
    _cache.update(weights=weights, source=source)
    return weights, source


def combine(parts: Dict[str, Tuple[float, bool]], weights: Dict[str, float] = None) -> Tuple[float, Dict[str, float]]:
    """Weighted average over available modules.

    ``parts`` maps module -> (score, available). Returns ``(combined_raw, effective_weights)``,
    where effective weights are the renormalised weights actually applied.
    """
    weights = weights or load_weights()[0]
    available = {k: float(v) for k, (v, ok) in parts.items() if ok and weights.get(k, 0) > 0}
    w_sum = sum(weights[k] for k in available)
    if w_sum <= 0:
        fallback = parts.get("supertrend", (0.0, False))[0]
        return float(fallback), {}
    effective = {k: weights[k] / w_sum for k in available}
    combined = sum(available[k] * effective[k] for k in available)
    return float(combined), effective


def label(combined_raw: float) -> str:
    if combined_raw >= STRONG_BUY:
        return "MUA MẠNH"
    if combined_raw >= BUY:
        return "MUA"
    if combined_raw >= SELL:
        return "GIỮ"
    if combined_raw >= STRONG_SELL:
        return "BÁN"
    return "BÁN MẠNH"


def supertrend_module_score(confidence_score: float) -> float:
    """Map the Supertrend confidence (0..100) to the module scale (-80..80)."""
    return (float(confidence_score) - 50.0) * 1.6


def sector_module_score(sector_score: float) -> float:
    """Map the sector-wave score (0..100) to the module scale (-80..80)."""
    return (float(sector_score) - 50.0) * 1.6


def long_term_score(weekly_close) -> dict:
    """Long-term trend module from weekly closes (oldest first, up to ~6 years).

    Pure function shared by the API (_long_term_signal) and the research backtests.
    """
    import math

    close = [float(c) for c in weekly_close if c == c]
    if len(close) < 40:
        return {}
    last = close[-1]
    first_6y = close[0]
    first_4y = close[-208] if len(close) >= 208 else first_6y
    first_52w = close[-52] if len(close) >= 52 else first_4y
    ret_4y = (last / first_4y - 1.0) if first_4y > 0 else 0.0
    ret_52w = (last / first_52w - 1.0) if first_52w > 0 else 0.0
    sma10 = sum(close[-10:]) / 10
    sma30 = sum(close[-30:]) / 30
    ma_gap = (sma10 / sma30 - 1.0) if sma30 else 0.0
    score_raw = (0.45 * math.tanh(ret_4y * 1.2) + 0.35 * math.tanh(ret_52w * 1.8)
                 + 0.20 * math.tanh(ma_gap * 10.0))
    score = 80.0 * math.tanh(score_raw * 1.35)
    if score >= 25:
        label_lt = 'TĂNG DÀI HẠN'
    elif score <= -25:
        label_lt = 'GIẢM DÀI HẠN'
    else:
        label_lt = 'ĐI NGANG'
    return {'score': round(score, 1), 'label': label_lt, 'return_approx': round(ret_4y * 100, 1),
            'ma': {'sma10': round(sma10, 2), 'sma30': round(sma30, 2)}}
