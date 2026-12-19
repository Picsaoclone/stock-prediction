"""
Test News Impact Engine (engines/news_impact_engine.py)
- Rule-based sub-tests (source credibility, recency, coverage) are deterministic
  and require NO network/API key.
- The AI-dependent aggregate_news_score() smoke test degrades gracefully if
  CHATGPT_AVAILABLE is False (mirrors sentiment_analysis.py's own degrade pattern).
"""

import sys
import os
sys.path.append(os.path.dirname(__file__))

from datetime import datetime, timedelta, timezone

from engines.news_impact_engine import (
    get_source_credibility, get_recency_weight, get_coverage_score,
)

failures = []


def check(label, condition):
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}")
    if not condition:
        failures.append(label)


print("=" * 70)
print("TEST 1: get_source_credibility (deterministic, no network)")
print("=" * 70)

tier1 = get_source_credibility({'source': 'hsx'})
tier2 = get_source_credibility({'source': 'cafef'})
tier3 = get_source_credibility({'source': 'vnexpress'})
unknown = get_source_credibility({'source': 'some-random-blog'})
via_url_fallback = get_source_credibility({'source': '', 'url': 'https://cafef.vn/some-article.html'})

check("Tier 1 (hsx) == 100", tier1 == 100)
check("Tier 2 (cafef) == 75", tier2 == 75)
check("Tier 3 (vnexpress) == 55", tier3 == 55)
check("Unknown source == 30", unknown == 30)
check("Tier ordering: tier1 > tier2 > tier3 > unknown", tier1 > tier2 > tier3 > unknown)
check("Falls back to URL domain when 'source' missing", via_url_fallback == 75)

print()
print("=" * 70)
print("TEST 2: get_recency_weight (deterministic, no network)")
print("=" * 70)

now = datetime.now(timezone.utc)
w_2h = get_recency_weight((now - timedelta(hours=2)).isoformat())
w_2d = get_recency_weight((now - timedelta(days=2)).isoformat())
w_5d = get_recency_weight((now - timedelta(days=5)).isoformat())
w_10d = get_recency_weight((now - timedelta(days=10)).isoformat())
w_none = get_recency_weight(None)

check("2h ago -> 100 (within 24h bucket)", w_2h == 100)
check("2d ago -> 70 (1-3d bucket)", w_2d == 70)
check("5d ago -> 40 (3-7d bucket)", w_5d == 40)
check("10d ago -> 10 (>7d bucket)", w_10d == 10)
check("Unparseable date -> 10 (treated as old)", w_none == 10)
check("Recency strictly decreasing with age", w_2h > w_2d > w_5d > w_10d)

print()
print("=" * 70)
print("TEST 3: get_coverage_score (deterministic, no network)")
print("=" * 70)

same_event_3_sources = [
    {'title': 'VCB cong bo loi nhuan quy 2 tang 18%', 'source': 'cafef'},
    {'title': 'VCB cong bo loi nhuan quy 2 tang manh', 'source': 'vietstock'},
    {'title': 'VCB cong bo loi nhuan quy 2 vuot ky vong', 'source': 'vnexpress'},
]
unrelated_articles = [
    {'title': 'Thoi tiet Ha Noi hom nay nang dep', 'source': 'a'},
    {'title': 'Gia vang the gioi bien dong manh', 'source': 'b'},
    {'title': 'FPT ra mat san pham AI moi', 'source': 'c'},
]
single_source = [
    {'title': 'VCB cong bo loi nhuan quy 2', 'source': 'cafef'},
]

score_multi = get_coverage_score(same_event_3_sources)
score_unrelated = get_coverage_score(unrelated_articles)
score_single = get_coverage_score(single_source)
score_empty = get_coverage_score([])

check("3 sources reporting the same event -> higher coverage than unrelated singletons", score_multi > score_unrelated)
check("Single-source article -> lowest non-zero coverage tier (30)", score_single == 30)
check("No articles -> coverage 0", score_empty == 0)
check("Coverage scores are within [0,100]", all(0 <= s <= 100 for s in [score_multi, score_unrelated, score_single, score_empty]))

print()
print("=" * 70)
print("TEST 4: aggregate_news_score end-to-end (network + optional AI)")
print("=" * 70)

try:
    from engines.news_impact_engine import aggregate_news_score
    import sentiment_analysis as sm

    if not sm.CHATGPT_AVAILABLE:
        print("  [SKIP] CHATGPT_AVAILABLE=False (no OPENAI_API_KEY) - degrades gracefully")
    result = aggregate_news_score('VCB', days=7)
    check("aggregate_news_score returns news_score in [0,100]", 0 <= result['news_score'] <= 100)
    check("aggregate_news_score returns a valid sentiment label", result['sentiment'] in ('POSITIVE', 'NEGATIVE', 'NEUTRAL'))
    check("aggregate_news_score returns a valid impact_level", result['impact_level'] in ('HIGH', 'MEDIUM', 'LOW'))
    print(f"  -> VCB news_score={result['news_score']} sentiment={result['sentiment']} "
          f"impact={result['impact_level']} news_count={result['news_count']}")
    if result['top_news']:
        print(f"  -> Top news: {result['top_news'][0].get('title')}")
except Exception as e:
    print(f"  [WARN] End-to-end test unavailable: {e}")

print()
print("=" * 70)
if failures:
    print(f"RESULT: {len(failures)} FAILURE(S)")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
else:
    print("RESULT: ALL DETERMINISTIC ASSERTIONS PASSED")
    sys.exit(0)
