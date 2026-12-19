"""
News Impact Engine - Đánh giá tác động tin tức theo BIG_UPDATE_PLAN.md
(News_Score = weighted sum of Price_Impact, Source_Credibility, Recency and Coverage;
 the weights are read from private config, see scoring/private_weights.py)

Theo quyết định của user: KHÔNG xây rule-based sentiment/keyword dictionary từ đầu -
tái sử dụng ChatGPT client/rate-limit/quota đã có trong sentiment_analysis.py
(sentiment_analyzer singleton) để phân loại category + price impact + rationale
cho từng bài viết. Source_Credibility/Recency/Coverage là rule-based thuần Python
(không cần AI).

Module này KHÔNG sửa sentiment_analysis.py - chỉ import sentiment_analyzer để dùng
lại .client/._rate_limit_sleep_if_needed()/quota state (dùng chung ngân sách OpenAI
hàng ngày với hệ thống sentiment cũ), với prompt và cache riêng của module này.
"""

import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import sentiment_analysis as _sentiment_mod
from scoring.private_weights import get_weights as _private_weights
from company_meta_service import match_symbol, _normalize_text_for_match
from vnstock_news_service import fetch_latest_rss, _parse_publish_time

DEFAULT_NEWS_SITES = [
    s.strip().lower() for s in (
        "nhandan,tienphong,vietnamnet,dantri,vnexpress,baodautu,"
        "thoibaotaichinhvietnam,thanhnien,tuoitre,nld,plo,ktsg,"
        "vneconomy,dddn,ncdt,petrotimes,znews,cafebiz,vietstock,"
        "24h,nguoiquansat"
    ).split(',') if s.strip()
]

# Tier theo BIG_UPDATE_PLAN.md ("Độ tin cậy nguồn")
_TIER_1_SOURCES = {"hsx", "hnx", "ssc"}  # Công bố chính thức HOSE/HNX/UBCKNN
_TIER_2_SOURCES = {"cafef", "vietstock", "vneconomy", "cafebiz", "ndh"}  # Chuyên trang tài chính
_TIER_3_SOURCES = {  # Báo lớn có mục kinh doanh/tài chính
    "vnexpress", "tuoitre", "thanhnien", "dantri", "vietnamnet", "baodautu",
    "thoibaotaichinhvietnam", "nld", "plo", "tienphong", "nhandan", "znews",
    "24h", "nguoiquansat", "petrotimes", "dddn", "ncdt", "ktsg",
}

_impact_cache: dict = {}  # key -> {'data': {...}, 'cached_at': datetime}
_IMPACT_CACHE_DURATION = 86400  # 24h, giống pattern của sentiment_analysis.py


def _cache_key(article: dict) -> str:
    url = str(article.get('url') or '').strip()
    if url:
        return f"impact::{url}"
    title = str(article.get('title') or '').strip().lower()
    source = str(article.get('source') or '').strip().lower()
    pub = str(article.get('publish_time') or '').strip()
    return f"impact::{source}::{title}::{pub}"


def fetch_symbol_news(symbol: str, days: int = 7, sites=None) -> list:
    """Crawl tin tức gần đây và lọc theo mã cổ phiếu (ticker hoặc alias công ty)."""
    symbol = (symbol or '').upper().strip()
    if not symbol:
        return []

    result = fetch_latest_rss(
        sites=sites or DEFAULT_NEWS_SITES,
        limit_per_site=8,
        max_total=150,
        stock_only=True,
        max_age_hours=int(days) * 24,
        include_macro=True,
    )
    articles = list(result.articles or [])
    return [a for a in articles if isinstance(a, dict) and match_symbol(symbol, a)]


def get_source_credibility(article: dict) -> int:
    """Rule-based, 0-100. Theo BIG_UPDATE_PLAN.md Tier 1/2/3."""
    source = str(article.get('source') or '').strip().lower()
    if not source:
        url = str(article.get('url') or '')
        try:
            source = urlparse(url).netloc.lower().replace('www.', '').split('.')[0]
        except Exception:
            source = ''

    if source in _TIER_1_SOURCES:
        return 100
    if source in _TIER_2_SOURCES:
        return 75
    if source in _TIER_3_SOURCES:
        return 55
    return 30  # Nguồn không xác định / blog / forum


def get_recency_weight(publish_time) -> int:
    """Rule-based, 0-100. Theo BIG_UPDATE_PLAN.md (24h=100, 1-3d=70, 3-7d=40, >7d=10)."""
    dt = _parse_publish_time(publish_time)
    if dt is None:
        return 10  # Không rõ ngày -> coi như tin cũ, ít trọng số

    now = datetime.now(timezone.utc)
    hours_ago = (now - dt).total_seconds() / 3600.0
    if hours_ago < 0:
        hours_ago = 0

    if hours_ago <= 24:
        return 100
    if hours_ago <= 72:
        return 70
    if hours_ago <= 168:
        return 40
    return 10


def get_coverage_score(articles: list) -> int:
    """Rule-based, 0-100. Ước lượng số nguồn độc lập đưa tin về CÙNG một sự kiện,
    bằng cách nhóm theo 6 từ đầu tiên của tiêu đề (đã chuẩn hoá) rồi đếm số
    nguồn khác nhau trong nhóm lớn nhất.
    """
    if not articles:
        return 0

    clusters: dict = {}
    for a in articles:
        title_norm = _normalize_text_for_match(str(a.get('title') or ''))
        key = ' '.join(title_norm.split()[:6])
        if not key:
            continue
        clusters.setdefault(key, set()).add(str(a.get('source') or '').strip().lower())

    if clusters:
        max_sources = max(len(v) for v in clusters.values())
    else:
        max_sources = len({str(a.get('source') or '').strip().lower() for a in articles})

    if max_sources <= 1:
        return 30
    if max_sources == 2:
        return 55
    if max_sources == 3:
        return 75
    return 100


def classify_news_impact(articles: list, max_items: int = 24) -> list:
    """Gắn thêm vào mỗi article: category, price_impact (1-3), direction
    ('positive'|'negative'|'neutral'), rationale - dùng ChatGPT (tái sử dụng
    sentiment_analyzer.client). Nếu ChatGPT không khả dụng, trả về nguyên
    articles không có các field trên (aggregate_news_score sẽ dùng default trung lập).
    """
    if not articles:
        return []

    work_items = list(articles)[: max(0, int(max_items))]
    analyzer = _sentiment_mod.sentiment_analyzer

    if not _sentiment_mod.CHATGPT_AVAILABLE or analyzer.client is None:
        return work_items
    if getattr(analyzer, '_quota_exhausted', False):
        return work_items

    now_dt = datetime.now()
    pending = []
    for idx, article in enumerate(work_items):
        key = _cache_key(article)
        cached = _impact_cache.get(key)
        if cached:
            elapsed = (now_dt - cached['cached_at']).total_seconds()
            if elapsed < _IMPACT_CACHE_DURATION:
                article.update(cached['data'])
                continue
        pending.append((idx, article))

    if not pending:
        return work_items

    batch_size = 10
    for start in range(0, len(pending), batch_size):
        if getattr(analyzer, '_quota_exhausted', False):
            break

        batch = pending[start:start + batch_size]
        items = []
        for local_id, (idx, article) in enumerate(batch):
            title = str(article.get('title') or '').strip()
            source = str(article.get('source') or '').strip()
            summary = str(article.get('short_description') or article.get('content') or '').strip()
            summary = re.sub(r"\s+", " ", summary)[:280]
            items.append({
                'id': local_id,
                'title': title[:220],
                'source': source[:50],
                'summary': summary,
            })

        prompt = f"""Bạn là chuyên gia phân tích tác động tin tức tới cổ phiếu Việt Nam.

Với từng bản tin dưới đây, phân loại category, đánh giá mức độ tác động tới giá cổ phiếu (price_impact)
và chiều tác động (direction). Trả về CHÍNH XÁC JSON array (không markdown, không giải thích thêm).
Mỗi phần tử:
{{
  "id": <số>,
  "category": "M&A"|"Financial"|"Legal"|"Contract"|"Personnel"|"Other",
  "price_impact": <1=thấp, 2=trung bình, 3=cao>,
  "direction": "positive"|"negative"|"neutral",
  "rationale": <chuỗi ngắn tiếng Việt, tối đa 160 ký tự>
}}

Quy tắc:
- M&A: sáp nhập, mua bán, tăng vốn, phát hành cổ phiếu/trái phiếu.
- Financial: kết quả kinh doanh, lợi nhuận, doanh thu vượt/dưới kỳ vọng.
- Legal: điều tra, kiện tụng, xử phạt, vi phạm quy định.
- Contract: hợp đồng lớn, dự án mới, đối tác chiến lược.
- Personnel: thay đổi lãnh đạo, nhân sự cấp cao.
- Other: các loại tin khác liên quan tới công ty/ngành.
- price_impact=3 chỉ dùng cho tin có khả năng ảnh hưởng giá rõ rệt (kết quả kinh doanh bất ngờ,
  kiện tụng lớn, M&A lớn...). Tin thông thường dùng 1-2.

Danh sách tin:
{json.dumps(items, ensure_ascii=False)}"""

        try:
            analyzer._rate_limit_sleep_if_needed()
            analyzer._daily_call_count += 1

            response = analyzer.client.chat.completions.create(
                model=analyzer.model,
                messages=[
                    {"role": "system", "content": "Trả lời chính xác JSON array, không markdown."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=900,
            )

            text = (response.choices[0].message.content or '').strip()
            if text.startswith('```'):
                text = re.sub(r'^```\w*\n?', '', text)
                text = re.sub(r'\n?```$', '', text)

            parsed = json.loads(text)
            if not isinstance(parsed, list):
                continue

            by_id = {}
            for obj in parsed:
                try:
                    by_id[int(obj.get('id'))] = obj
                except Exception:
                    continue

            for local_id, (idx, article) in enumerate(batch):
                obj = by_id.get(local_id)
                if not isinstance(obj, dict):
                    continue

                try:
                    price_impact = int(obj.get('price_impact') or 1)
                except Exception:
                    price_impact = 1
                price_impact = max(1, min(3, price_impact))

                impact_data = {
                    'category': str(obj.get('category') or 'Other'),
                    'price_impact': price_impact,
                    'direction': str(obj.get('direction') or 'neutral'),
                    'rationale': str(obj.get('rationale') or '').strip()[:180],
                }
                article.update(impact_data)

                key = _cache_key(article)
                _impact_cache[key] = {'data': impact_data, 'cached_at': datetime.now()}

        except json.JSONDecodeError:
            continue
        except Exception as e:
            error_str = str(e)
            if '429' in error_str and ('per day' in error_str or 'RPD' in error_str or 'requests per day' in error_str):
                analyzer._quota_exhausted = True
            continue

    return work_items


def _directional_price_impact(article: dict) -> float:
    """Chuyển price_impact (1-3, độ lớn) + direction thành thang 0-100
    (50=trung lập, >50=tích cực, <50=tiêu cực), theo tinh thần News_Score
    của BIG_UPDATE_PLAN.md (>70 rất tích cực, <30 rất tiêu cực)."""
    price_impact = article.get('price_impact')
    direction = str(article.get('direction') or 'neutral').lower()

    if not price_impact:
        return 50.0

    magnitude_pct = (float(price_impact) / 3.0) * 50.0  # 1->16.7, 2->33.3, 3->50
    if direction == 'positive':
        return 50.0 + magnitude_pct
    if direction == 'negative':
        return 50.0 - magnitude_pct
    return 50.0


def aggregate_news_score(symbol: str, days: int = 7) -> dict:
    """Tính News Impact Score tổng hợp theo công thức BIG_UPDATE_PLAN.md.

    Output shape theo docs/BIG_UPDATE_PLAN.md (engines/news_impact_engine.py section).
    """
    symbol = (symbol or '').upper().strip()
    articles = fetch_symbol_news(symbol, days=days)

    if not articles:
        return {
            'symbol': symbol,
            'news_score': 50,
            'sentiment': 'NEUTRAL',
            'impact_level': 'LOW',
            'news_count': 0,
            'top_news': [],
            'recommendation': 'Không có tin tức đáng chú ý trong khoảng thời gian này',
        }

    articles = classify_news_impact(articles)

    coverage_score = get_coverage_score(articles)

    per_article = []
    for a in articles:
        credibility = get_source_credibility(a)
        recency = get_recency_weight(a.get('publish_time'))
        price_impact_score = _directional_price_impact(a)
        per_article.append({
            'article': a,
            'price_impact_score': price_impact_score,
            'credibility': credibility,
            'recency': recency,
        })

    total_weight = sum(p['recency'] for p in per_article) or len(per_article)
    avg_price_impact = sum(p['price_impact_score'] * p['recency'] for p in per_article) / total_weight
    avg_credibility = sum(p['credibility'] * p['recency'] for p in per_article) / total_weight
    avg_recency = sum(p['recency'] for p in per_article) / len(per_article)

    _nw = _private_weights('news_impact', ('price_impact', 'credibility', 'recency', 'coverage'))
    news_score = (
        avg_price_impact * _nw['price_impact'] +
        avg_credibility * _nw['credibility'] +
        avg_recency * _nw['recency'] +
        coverage_score * _nw['coverage']
    )
    news_score = round(max(0.0, min(100.0, news_score)), 1)

    if news_score >= 70:
        sentiment = 'POSITIVE'
        recommendation = 'Tin tức hỗ trợ xu hướng tăng'
    elif news_score >= 50:
        sentiment = 'POSITIVE'
        recommendation = 'Tin tức tích cực nhẹ'
    elif news_score >= 30:
        sentiment = 'NEGATIVE' if news_score < 40 else 'NEUTRAL'
        recommendation = 'Tin tức trung lập tới hơi tiêu cực'
    else:
        sentiment = 'NEGATIVE'
        recommendation = 'Tin tức tiêu cực, cần thận trọng'

    max_impact = max((p['price_impact_score'] for p in per_article), default=50.0)
    if abs(max_impact - 50) >= 40:
        impact_level = 'HIGH'
    elif abs(max_impact - 50) >= 20:
        impact_level = 'MEDIUM'
    else:
        impact_level = 'LOW'

    per_article.sort(key=lambda p: abs(p['price_impact_score'] - 50) * (p['credibility'] / 100.0), reverse=True)
    top_news = []
    for p in per_article[:5]:
        a = p['article']
        top_news.append({
            'title': a.get('title'),
            'url': a.get('url'),
            'date': a.get('publish_time'),
            'source': a.get('source'),
            'impact_score': round(p['price_impact_score'], 1),
            'impact_level': (
                'HIGH' if abs(p['price_impact_score'] - 50) >= 40 else
                'MEDIUM' if abs(p['price_impact_score'] - 50) >= 20 else 'LOW'
            ),
            'category': a.get('category'),
            'rationale': a.get('rationale'),
        })

    return {
        'symbol': symbol,
        'news_score': news_score,
        'sentiment': sentiment,
        'impact_level': impact_level,
        'news_count': len(articles),
        'top_news': top_news,
        'recommendation': recommendation,
        'breakdown': {
            'price_impact': round(avg_price_impact, 1),
            'source_credibility': round(avg_credibility, 1),
            'recency': round(avg_recency, 1),
            'coverage': coverage_score,
        },
    }


if __name__ == "__main__":
    print("News Impact Engine - Test Module")
    print("Example: python -c \"from engines.news_impact_engine import aggregate_news_score; print(aggregate_news_score('VCB'))\"")
