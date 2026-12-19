"""vnstock_news integration helpers.

Key constraint: importing vnstock_news can fail on Windows (virtual file system / log permission).
So we always import it lazily and treat failures as "news unavailable".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from datetime import timedelta, timezone
from email.utils import parsedate_to_datetime
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import feedparser


@dataclass(frozen=True)
class NewsFetchResult:
    available: bool
    message: str
    articles: List[Dict[str, Any]]


_VNSTOCK_NEWS_IMPORT_ERROR: Optional[str] = None
_VNSTOCK_NEWS_CRAWLER = None


def _lazy_get_crawler_class():
    global _VNSTOCK_NEWS_IMPORT_ERROR
    global _VNSTOCK_NEWS_CRAWLER

    if _VNSTOCK_NEWS_CRAWLER is not None:
        return _VNSTOCK_NEWS_CRAWLER

    if _VNSTOCK_NEWS_IMPORT_ERROR is not None:
        raise RuntimeError(_VNSTOCK_NEWS_IMPORT_ERROR)

    try:
        from vnstock_news import Crawler  # type: ignore

        _VNSTOCK_NEWS_CRAWLER = Crawler
        return _VNSTOCK_NEWS_CRAWLER
    except Exception as exc:  # includes PermissionError on Windows VFS
        _VNSTOCK_NEWS_IMPORT_ERROR = f"vnstock_news import failed: {exc}"
        raise RuntimeError(_VNSTOCK_NEWS_IMPORT_ERROR) from exc


def _as_text(article: Dict[str, Any]) -> str:
    title = str(article.get("title") or "")
    desc = str(article.get("short_description") or "")
    content = str(article.get("content") or "")
    # Normalize to NFC to avoid accidental substring matches on NFD text (common in RSS/HTML decoding)
    # e.g. "ngân" (n g a + combining) would otherwise contain plain "nga".
    text = f"{title}\n{desc}\n{content}".lower()
    try:
        return unicodedata.normalize("NFC", text)
    except Exception:
        return text


_STOCK_CONTEXT_KEYWORDS: Tuple[str, ...] = (
    "chứng khoán",
    "cổ phiếu",
    "vn-index",
    "vnindex",
    "hny-index",
    "hnx",
    "hose",
    "upcom",
    "khối ngoại",
    "tự doanh",
    "margin",
    "ctck",
    "định giá",
    "p/e",
    "p/b",
    "eps",
    "lợi nhuận",
    "doanh thu",
    "cổ tức",
    "phát hành",
    "tăng vốn",
    "mua lại cổ phiếu",
    "room ngoại",
)


# Always exclude these (lifestyle/entertainment/household tips etc.)
_HARD_NEGATIVE_KEYWORDS: Tuple[str, ...] = (
    "bạn gái",
    "bạn trai",
    "tình yêu",
    "hẹn hò",
    "ly hôn",
    "du lịch",
    "ẩm thực",
    "thời trang",
    "showbiz",
    "xe máy",
    "giải trí",
    "bóng đá",
    "thể thao",
    "cầu thủ",
    "hậu vệ",
    "tiền đạo",
    "tiền vệ",
    "huấn luyện viên",
    "hlv",
    "đội tuyển",
    "v-league",
    "vleague",
    "premier league",
    "champions league",
    "world cup",
    "asian cup",

    # Household/lifestyle tips (often not stock-related)
    "điều hòa",
    "máy lạnh",
    "quạt",
    "tốn điện",
    "tiền điện",
    "hóa đơn điện",
    "mẹo",
)


# Exclude these only when user wants strictly stock-only.
# When include_macro=True (or AI mode), we allow them because they can be market-moving.
_SOFT_NEGATIVE_KEYWORDS: Tuple[str, ...] = (
    # Politics / diplomacy
    "tổng bí thư",
    "chủ tịch nước",
    "thủ tướng",
    "quốc hội",
    "bộ trưởng",
    "đảng",
    "ngoại giao",
    "thăm cấp nhà",

    # Geopolitics / war / disasters
    "chiến sự",
    "xung đột",
    "tấn công",
    "tên lửa",
    "đánh bom",
    "ukraine",
    "iran",
    "israel",
    "động đất",
    "lũ lụt",
)


def _maybe_get_thumbnail(article: Dict[str, Any]) -> Optional[str]:
    for key in ("thumbnail", "image", "img_url", "image_url", "imageUrl", "thumb"):
        val = article.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()

    # Some RSS parsers store media/enclosure fields as dicts.
    for key in ("enclosure", "media", "media_content", "media:content"):
        val = article.get(key)
        if isinstance(val, dict):
            for inner_key in ("url", "href"):
                inner_val = val.get(inner_key)
                if isinstance(inner_val, str) and inner_val.strip():
                    return inner_val.strip()
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict):
                    for inner_key in ("url", "href"):
                        inner_val = item.get(inner_key)
                        if isinstance(inner_val, str) and inner_val.strip():
                            return inner_val.strip()
    return None


# Extra RSS feeds (fallback) for sites not covered by vnstock_news.Crawler SITES_CONFIG.
# If a URL fails, we try the next candidate.
_EXTRA_RSS_FEEDS: Dict[str, List[str]] = {
    "dantri": [
        "https://dantri.com.vn/rss/kinh-doanh.rss",
        "https://dantri.com.vn/rss/tai-chinh-dau-tu.rss",
    ],
    "vietnamnet": [
        "https://vietnamnet.vn/rss/kinh-doanh.rss",
        "https://vietnamnet.vn/rss/tai-chinh.rss",
    ],
    "tuoitre": [
        "https://tuoitre.vn/rss/kinh-doanh.rss",
        "https://tuoitre.vn/rss/kinh-doanh/tai-chinh.rss",
    ],
    "thanhnien": [
        "https://thanhnien.vn/rss/tai-chinh-kinh-doanh.rss",
        "https://thanhnien.vn/rss/kinh-te.rss",
    ],
    "nld": [
        "https://nld.com.vn/rss/kinh-te.rss",
        "https://nld.com.vn/rss/chung-khoan.rss",
    ],
    "plo": [
        "https://plo.vn/rss/kinh-te-1.rss",
        "https://plo.vn/rss/chung-khoan-5.rss",
    ],
    "nhandan": [
        "https://nhandan.vn/rss/kinhte.rss",
        "https://nhandan.vn/rss/tai-chinh.rss",
    ],
    "tienphong": [
        "https://tienphong.vn/rss/kinh-te-3.rss",
        "https://tienphong.vn/rss/kinh-te-dau-tu-80.rss",
    ],

    "znews": [
        "https://znews.vn/rss/kinh-doanh.rss",
        "https://znews.vn/rss/tai-chinh.rss",
    ],
    "24h": [
        "https://www.24h.com.vn/upload/rss/kinhdoanh.rss",
        "https://www.24h.com.vn/upload/rss/tinchungkhoan.rss",
    ],
    "petrotimes": [
        "https://petrotimes.vn/rss/kinh-te.rss",
        "https://petrotimes.vn/rss/tai-chinh.rss",
    ],
    "nguoiquansat": [
        "https://nguoiquansat.vn/rss",
        "https://nguoiquansat.vn/rss/kinh-doanh",
    ],
    "thoibaotaichinhvietnam": [
        "https://thoibaotaichinhvietnam.vn/rss/tai-chinh.rss",
        "https://thoibaotaichinhvietnam.vn/rss/chung-khoan.rss",
    ],
}


def _fetch_rss_via_feedparser(site: str, urls: Sequence[str], limit: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for url in urls:
        try:
            feed = feedparser.parse(url)
            entries = list(feed.entries or [])
            if not entries:
                continue

            for ent in entries[: max(0, int(limit))]:
                try:
                    title = str(ent.get("title") or "").strip()
                    link = str(ent.get("link") or "").strip()
                    published = ent.get("published") or ent.get("updated") or ent.get("pubDate")
                    summary = ent.get("summary") or ent.get("description") or ""

                    article: Dict[str, Any] = {
                        "title": title,
                        "url": link,
                        "short_description": str(summary).strip(),
                        "publish_time": _normalize_publish_time(published),
                        "source": site,
                    }

                    # Try common media fields from feedparser
                    if ent.get("media_thumbnail"):
                        article["media_content"] = ent.get("media_thumbnail")
                    if ent.get("media_content"):
                        article["media_content"] = ent.get("media_content")
                    if ent.get("links"):
                        # feedparser stores enclosures in links with rel='enclosure'
                        links = ent.get("links")
                        if isinstance(links, list):
                            for l in links:
                                if isinstance(l, dict) and (l.get("rel") == "enclosure"):
                                    href = l.get("href")
                                    if isinstance(href, str) and href.strip():
                                        article["enclosure"] = {"url": href.strip()}
                                        break

                    thumb = _maybe_get_thumbnail(article)
                    if thumb:
                        article["thumbnail"] = thumb
                    article["industry"] = classify_industry(article)
                    out.append(article)
                except Exception:
                    continue

            if out:
                return out[: int(limit)]
        except Exception:
            continue

    return out[: int(limit)]


def _is_stock_related(article: Dict[str, Any], include_macro: bool = False) -> bool:
    text = _as_text(article)
    url = str(article.get("url") or "").lower()

    title_raw = str(article.get("title") or "")

    if any(k in text for k in _HARD_NEGATIVE_KEYWORDS):
        return False

    if (not include_macro) and any(k in text for k in _SOFT_NEGATIVE_KEYWORDS):
        return False

    # If the URL clearly indicates business/finance/stock sections, accept.
    url_finance_hints = (
        "chung-khoan",
        "co-phieu",
        "tai-chinh",
        "tien-te",
        "chung-khoan-phai-sinh",
        "doanh-nghiep",
        "kinh-doanh",
        "stock",
        "invest",
    )
    if any(k in url for k in url_finance_hints):
        return True

    # If the title contains a ticker-like token (e.g. VCB, SSI, HPG), accept.
    # Keep it conservative to reduce false positives.
    ticker_candidates = re.findall(r"\b[A-Z]{3,5}\b", title_raw)
    if ticker_candidates:
        non_ticker_acronyms = {
            "USD",
            "VND",
            "VN",
            "GDP",
            "CPI",
            "FED",
            "IMF",
            "WB",
            "EU",
            "UK",
            "US",
            "UAE",
            "WHO",
            "NATO",
            "OPEC",
            "ETF",
            "IPO",
            "CEO",
            "CFO",
            "COO",
            "AI",
            "IT",

            # Common location/administration acronyms that are NOT tickers
            "HCM",
            "UBND",
            "HĐND",
            "HĐQT",
            "HN",

            # Common sports/association acronyms
            "VFF",
            "AFC",
            "AFF",
            "FIFA",
        }

        # Only accept a ticker-like token when there is SOME stock-context hint in the title/text.
        # This avoids false positives like "TP HCM ..." where "HCM" was treated as a ticker.
        title_text = str(title_raw or "").lower()
        title_stock_hints = (
            "cổ phiếu",
            "chứng khoán",
            "mã ",
            "sàn",
            "vnindex",
            "vn-index",
            "hose",
            "hnx",
            "upcom",
            "khuyến nghị",
            "định giá",
            "cổ tức",
            "phát hành",
            "tăng vốn",
            "mua lại",
        )
        has_stock_hint = any(h in text for h in _STOCK_CONTEXT_KEYWORDS) or any(h in title_text for h in title_stock_hints)

        if has_stock_hint:
            for token in ticker_candidates:
                if token not in non_ticker_acronyms:
                    return True

    # Otherwise require at least one stock context keyword.
    if any(k in text for k in _STOCK_CONTEXT_KEYWORDS):
        return True

    return False


def prefilter_for_ai(articles: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Cheap prefilter before AI scoring.

    Keeps macro/politics/war headlines (AI will decide relevance) but removes
    obvious lifestyle/entertainment/household-tip items to save quota.
    """

    out: List[Dict[str, Any]] = []
    for a in articles or []:
        try:
            if not isinstance(a, dict):
                continue
            text = _as_text(a)
            if any(k in text for k in _HARD_NEGATIVE_KEYWORDS):
                continue
            out.append(a)
        except Exception:
            continue
    return out


def prefilter_for_market_relevance(
    articles: Sequence[Dict[str, Any]],
    include_macro: bool = True,
) -> List[Dict[str, Any]]:
    """Fallback prefilter when AI relevance scoring is unavailable.

    Goal: remove obvious non-market items (sports/lifestyle/household tips), while still
    keeping macro/politics/war headlines that can move markets.
    """

    macro_keywords: Tuple[str, ...] = (
        # Rates / FX / inflation
        "lãi suất",
        "tỷ giá",
        "usd",
        "vnd",
        "lạm phát",
        "cpi",
        "gdp",
        "fed",
        "ngân hàng trung ương",
        "trái phiếu",
        "bond",
        # Commodities
        "giá dầu",
        "dầu thô",
        "oil",
        "gas",
        "giá vàng",
        "gold",
        # Policy / geopolitics
        "thuế",
        "tariff",
        "cấm vận",
        "sanctions",
        "chiến sự",
        "xung đột",
        "tấn công",
        "ukraine",
        "iran",
        "israel",
        "đàm phán",
        "hiệp định",
    )

    out: List[Dict[str, Any]] = []
    for a in articles or []:
        try:
            if not isinstance(a, dict):
                continue
            text = _as_text(a)
            if any(k in text for k in _HARD_NEGATIVE_KEYWORDS):
                continue

            # Stock-related always stays.
            if _is_stock_related(a, include_macro=include_macro):
                out.append(a)
                continue

            if include_macro and any(k in text for k in macro_keywords):
                out.append(a)
                continue
        except Exception:
            continue

    return out


# Keep this intentionally simple and editable.
_INDUSTRY_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    (
        "Ngân hàng",
        (
            "ngân hàng",
            "bank",
            "lãi suất",
            "tín dụng",
            "huy động",
            "cho vay",
            # Big banks
            "vietcombank",
            "vietinbank",
            "bidv",
            "agribank",
            # Common listed banks / brands
            "acb",
            "techcombank",
            "tcb",
            "vpbank",
            "vpb",
            "mb",
            "mbb",
            "sacombank",
            "stb",
            "hdbank",
            "hdb",
            "shb",
            "vib",
            "ocb",
            "msb",
            "eximbank",
            "eib",
            "lienvietpostbank",
            "lpb",
            "seabank",
            "ssb",
        ),
    ),
    ("Chứng khoán", ("chứng khoán", "ctck", "môi giới", "margin", "vn-index", "hnx-index", "upcom", "hose")),
    ("Bất động sản", ("bất động sản", "nhà đất", "căn hộ", "chung cư", "đất nền", "bđs", "condotel")),
    ("Thép", ("thép", "hpg", "hoa phát", "tôn", "ống thép")),
    ("Dầu khí", ("dầu", "khí", "petrolimex", "pvn", "pvd", "pvs", "brent", "wti")),
    ("Điện - Năng lượng", ("điện", "năng lượng", "thủy điện", "nhiệt điện", "điện gió", "điện mặt trời")),
    ("Bán lẻ", ("bán lẻ", "tiêu dùng", "siêu thị", "mwg", "fpt retail", "pnj")),
    ("Công nghệ", ("công nghệ", "phần mềm", "ai", "fpt", "chuyển đổi số")),
    ("Vĩ mô", ("cpi", "gdp", "tỷ giá", "usd", "lạm phát", "vĩ mô", "fed", "trái phiếu")),
]

_POLITICS_PATTERNS: Tuple[re.Pattern, ...] = (
    # War / conflict (explicit)
    re.compile(
        r"\b(chiến\s*tranh|chiến\s*sự|xung\s*đột|tấn\s*công|khủng\s*bố|đánh\s*bom|tên\s*lửa|không\s*kích|nổ\s*súng|quân\s*đội)\b",
        re.IGNORECASE,
    ),
    # Sanctions / trade war policy actions
    re.compile(r"\b(cấm\s*vận|trừng\s*phạt|lệnh\s*trừng\s*phạt|sanction|tariff)\b", re.IGNORECASE),
    # Diplomacy / geopolitics terms
    re.compile(r"\b(địa\s*chính\s*trị|ngoại\s*giao|đàm\s*phán|ngừng\s*bắn|ceasefire)\b", re.IGNORECASE),
    # Political institutions / elections
    re.compile(r"\b(quốc\s*hội|chính\s*phủ|thủ\s*tướng|tổng\s*thống|bầu\s*cử|biểu\s*tình|đảo\s*chính)\b", re.IGNORECASE),
)


def classify_industry(article: Dict[str, Any]) -> str:
    text = _as_text(article)

    # Dedicated group for politics/geopolitics (avoid false positives by using regex patterns).
    try:
        if any(p.search(text) for p in _POLITICS_PATTERNS):
            return "CHÍNH TRỊ"
    except Exception:
        pass

    for industry, keywords in _INDUSTRY_RULES:
        if any(k in text for k in keywords):
            return industry
    return "Thị trường chung"


def _normalize_publish_time(value: Any) -> Optional[str]:
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.isoformat()

    as_str = str(value).strip()
    if not as_str or as_str.lower() in {"nan", "none"}:
        return None

    # Try common ISO-like strings first.
    try:
        # Allow 'Z' suffix.
        if as_str.endswith("Z"):
            as_str = as_str[:-1] + "+00:00"
        return datetime.fromisoformat(as_str).isoformat()
    except Exception:
        return str(value)


def _parse_publish_time(value: Any) -> Optional[datetime]:
    if value is None:
        return None

    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).strip()
        if not s or s.lower() in {"nan", "none"}:
            return None

        # First try ISO-like strings.
        try:
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            dt = datetime.fromisoformat(s)
        except Exception:
            # Then try RFC2822/RSS pubDate.
            try:
                dt = parsedate_to_datetime(s)
            except Exception:
                return None

    if dt.tzinfo is None:
        # Be conservative: treat naive as local time.
        dt = dt.replace(tzinfo=timezone.utc)

    return dt.astimezone(timezone.utc)


def _dedupe_by_url(articles: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out: List[Dict[str, Any]] = []
    for a in articles:
        url = str(a.get("url") or "").strip()
        key = url or (str(a.get("title") or "").strip() + "|" + str(a.get("publish_time") or "").strip())
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(a)
    return out


def fetch_latest_rss(
    sites: Sequence[str],
    limit_per_site: int = 15,
    max_total: int = 60,
    stock_only: bool = True,
    max_age_hours: Optional[int] = None,
    include_macro: bool = False,
) -> NewsFetchResult:
    """Fetch latest news via RSS for multiple sites.

    Uses vnstock_news.Crawler.get_articles_from_feed for speed.
    """

    crawler_error: Optional[str] = None
    Crawler = None
    try:
        Crawler = _lazy_get_crawler_class()
    except Exception as exc:
        # Still allow feedparser fallback via _EXTRA_RSS_FEEDS.
        crawler_error = str(exc)

    all_articles: List[Dict[str, Any]] = []
    cutoff: Optional[datetime] = None
    if max_age_hours is not None:
        try:
            hours = int(max_age_hours)
            if hours > 0:
                cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        except Exception:
            cutoff = None

    for site in sites:
        site = (site or "").strip().lower()
        if not site:
            continue

        # RSS fallback for non-vnstock_news sources.
        if site in _EXTRA_RSS_FEEDS:
            try:
                articles = _fetch_rss_via_feedparser(site, _EXTRA_RSS_FEEDS[site], limit=int(limit_per_site))

                normalized: List[Dict[str, Any]] = []
                for a in articles:
                    if not isinstance(a, dict):
                        continue
                    a.setdefault("source", site)
                    a["publish_time"] = _normalize_publish_time(a.get("publish_time"))
                    thumb = _maybe_get_thumbnail(a)
                    if thumb:
                        a["thumbnail"] = thumb
                    a["industry"] = classify_industry(a)
                    normalized.append(a)

                if cutoff is not None:
                    tmp: List[Dict[str, Any]] = []
                    for a in normalized:
                        dt = _parse_publish_time(a.get("publish_time"))
                        if dt is None:
                            continue
                        if dt >= cutoff:
                            tmp.append(a)
                    normalized = tmp

                if stock_only:
                    normalized = [a for a in normalized if _is_stock_related(a, include_macro=include_macro)]

                all_articles.extend(normalized)
            except Exception:
                pass
            continue

        # If vnstock_news is unavailable, we can only serve sites in _EXTRA_RSS_FEEDS.
        if Crawler is None:
            continue

        try:
            crawler = Crawler(site_name=site)

            # Prefer fast RSS.
            articles = crawler.get_articles_from_feed(limit_per_feed=int(limit_per_site)) or []

            # Fallback to broader method (RSS + sitemap) when RSS missing/empty.
            if not articles:
                try:
                    articles = crawler.get_articles(limit=int(limit_per_site)) or []
                except Exception:
                    articles = []

            for a in articles:
                if isinstance(a, dict):
                    a.setdefault("source", site)
                    a["publish_time"] = _normalize_publish_time(a.get("publish_time"))
                    thumb = _maybe_get_thumbnail(a)
                    if thumb:
                        a["thumbnail"] = thumb
                    a["industry"] = classify_industry(a)

            normalized = [a for a in articles if isinstance(a, dict)]

            if cutoff is not None:
                tmp: List[Dict[str, Any]] = []
                for a in normalized:
                    dt = _parse_publish_time(a.get("publish_time"))
                    if dt is None:
                        continue
                    if dt >= cutoff:
                        tmp.append(a)
                normalized = tmp

            if stock_only:
                normalized = [a for a in normalized if _is_stock_related(a, include_macro=include_macro)]
            all_articles.extend(normalized)
        except Exception:
            # Per-site failures should not fail the whole response.
            continue

    all_articles = _dedupe_by_url(all_articles)

    def sort_key(a: Dict[str, Any]) -> str:
        return str(a.get("publish_time") or "")

    try:
        all_articles.sort(key=sort_key, reverse=True)
    except Exception:
        pass

    if max_total and max_total > 0:
        all_articles = all_articles[: int(max_total)]

    if all_articles:
        msg = "ok"
        if crawler_error:
            msg = f"fallback_ok (vnstock_news unavailable: {crawler_error})"
        return NewsFetchResult(available=True, message=msg, articles=all_articles)

    # No articles at all.
    if crawler_error:
        return NewsFetchResult(available=False, message=crawler_error, articles=[])
    return NewsFetchResult(available=False, message="no articles", articles=[])


def group_by_industry(articles: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for a in articles:
        industry = str(a.get("industry") or "Thị trường chung")
        # Backward-compat: rename legacy geopolitics label -> CHÍNH TRỊ
        if industry.strip().lower() in {
            "thế giới & địa chính trị",
            "the gioi & dia chinh tri",
            "thế giới và địa chính trị",
            "the gioi va dia chinh tri",
        }:
            industry = "CHÍNH TRỊ"
        grouped.setdefault(industry, []).append(a)
    return grouped
