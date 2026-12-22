"""
News module of the unified recommendation score - pure functions shared by the API
(``app._news_signal_for_symbol``) and the point-in-time research backtests.

Each article contributes  direction x strength x confidence x time-decay x match-weight.
Direction/strength come from the LLM classification when available; otherwise from the
controlled Vietnamese keyword lexicon below (the production fallback). The sum of the
contributions is squashed into [-80, 80] so that the news module has the same range as
the other modules of the unified score.
"""

from __future__ import annotations

import math
from typing import Iterable, Optional, Tuple

from scoring.private_weights import get_value as _private_value

POSITIVE_KEYWORDS = (
    "tăng", "bứt phá", "kỷ lục", "tích cực", "khởi sắc", "phục hồi",
    "cổ tức", "mua lại", "mở rộng", "được duyệt", "nâng hạng",
    "lợi nhuận tăng", "doanh thu tăng", "thắng thầu",
)
NEGATIVE_KEYWORDS = (
    "giảm", "lao dốc", "bán tháo", "tiêu cực", "suy giảm", "đình trệ",
    "lỗ", "thua lỗ", "bị phạt", "điều tra", "rủi ro", "vỡ nợ",
    "hủy", "hoãn", "cắt giảm", "hạ triển vọng",
)
HIGH_STRENGTH_KEYWORDS = ("kỷ lục", "bứt phá", "bán tháo", "lao dốc", "vỡ nợ")

DIRECTION_WEIGHT = {"positive": 1.0, "negative": -1.0, "mixed": 0.3, "neutral": 0.0}

STRENGTH_WEIGHT = {"high": 1.0, "medium": 0.6, "low": 0.3}

DECAY_HOURS = 72.0          # e-folding time of a headline's influence
SHORT_HORIZON_HOURS = 72.0  # split between short- and long-horizon sub-scores
MAX_ARTICLES = 60           # evidence cap per symbol (newest first)
INDUSTRY_MATCH_WEIGHT = _private_value('news_match', 'industry', 0.5)  # private config
DEFAULT_AGE_HOURS = 48.0
POSITIVE_LABEL, NEGATIVE_LABEL = 25.0, -25.0


def infer_direction_strength(title: str, description: str = "") -> Tuple[str, str, float]:
    """Keyword fallback used when an article has no LLM classification.

    Returns ``(direction, strength, confidence)``; confidence is deliberately low.
    """
    text = f"{title or ''} {description or ''}".lower()
    pos = any(k in text for k in POSITIVE_KEYWORDS)
    neg = any(k in text for k in NEGATIVE_KEYWORDS)
    if pos and neg:
        direction = "mixed"
    elif pos:
        direction = "positive"
    elif neg:
        direction = "negative"
    else:
        direction = "neutral"

    strength = "low"
    if any(k in text for k in HIGH_STRENGTH_KEYWORDS):
        strength = "high"
    elif direction in ("positive", "negative", "mixed"):
        strength = "medium"
    conf = 0.35 if direction != "neutral" else 0.20
    return direction, strength, conf


def article_contribution(direction: str, strength: Optional[str], conf: Optional[float],
                         age_hours: Optional[float], match_weight: float = 1.0) -> float:
    """Signed contribution of one article to the news sum."""
    dir_w = DIRECTION_WEIGHT.get(direction, 0.0)
    str_w = STRENGTH_WEIGHT.get(strength or "low", 0.3)
    age = DEFAULT_AGE_HOURS if age_hours is None else max(0.0, float(age_hours))
    decay = math.exp(-age / DECAY_HOURS)
    return dir_w * str_w * max(0.2, float(conf or 0.35)) * decay * float(match_weight)


def squash(total: float, gain: float = 6.0) -> float:
    return 80.0 * math.tanh(total * gain)


def label(score: float) -> str:
    if score >= POSITIVE_LABEL:
        return "TÍCH CỰC"
    if score <= NEGATIVE_LABEL:
        return "TIÊU CỰC"
    return "TRUNG LẬP"


def score_headlines(items: Iterable[Tuple[str, float]], match_weight: float = 1.0) -> dict:
    """Score ``(title, age_hours)`` pairs with the keyword fallback (newest first, capped).

    Used by the backtests, where only headlines published before the decision time are passed.
    """
    total = short = long_ = 0.0
    n = 0
    for title, age_h in list(items)[:MAX_ARTICLES]:
        d, s, c = infer_direction_strength(title)
        x = article_contribution(d, s, c, age_h, match_weight)
        total += x
        if age_h is not None and age_h <= SHORT_HORIZON_HOURS:
            short += x
        else:
            long_ += x
        n += 1
    score = squash(total, 6.0)
    return {"score": round(score, 1), "short_score": round(squash(short, 7.0), 1),
            "long_score": round(squash(long_, 5.0), 1), "label": label(score), "news_count": n}
