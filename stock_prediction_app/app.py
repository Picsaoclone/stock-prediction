"""
Flask Web Application - Server chính cho ứng dụng dự đoán chứng khoán
Bao gồm hệ thống đăng ký/đăng nhập và portfolio cá nhân
Hỗ trợ deploy lên Vercel với Supabase database
"""

import sys
# Fix encoding for Windows terminals (cp1252 can't handle emoji/Vietnamese)
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import math

from flask import Flask, render_template, jsonify, request, Response, g
from flask_cors import CORS
from datetime import datetime, timedelta
import os
import sys
import secrets
import threading
import time
import json
import re
import pandas as pd
from pathlib import Path
import unicodedata

# Load environment variables from .env file.
# Important on Windows: current working directory can differ depending on how the app is started,
# so load `.env` relative to this file (and optionally repo root) for consistent behavior.
try:
    from pathlib import Path
    from dotenv import load_dotenv

    _this_dir = Path(__file__).resolve().parent
    _repo_root = _this_dir.parent

    # Prefer stock_prediction_app/.env if present.
    load_dotenv(dotenv_path=_this_dir / '.env', override=False)
    load_dotenv(dotenv_path=_repo_root / '.env', override=False)
except ImportError:
    pass  # python-dotenv not installed, use system environment variables

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from prediction_engine import PredictionEngine, Signal
from stock_data_loader import StockDataLoader
from price_zones_engine import price_zones_engine
from database import db

from vnstock_news_service import fetch_latest_rss, group_by_industry, prefilter_for_ai, prefilter_for_market_relevance
from community_posts_service import add_post, list_posts
from company_meta_service import (
    _get_company_meta,
    _fallback_industry_by_symbol,
    _normalize_industry_label,
    _normalize_text_for_match,
    _AMBIGUOUS_TICKERS,
    _ticker_context_is_likely_stock,
    match_symbol,
)

# Import Company để lấy sự kiện - prefer vnstock_data
VNSTOCK_COMPANY_AVAILABLE = False
try:
    from vnstock_data import Company
    VNSTOCK_COMPANY_AVAILABLE = True
    print("✅ vnstock_data Company đã sẵn sàng")
except (ImportError, SystemExit, Exception):
    try:
        from vnstock import Company
        VNSTOCK_COMPANY_AVAILABLE = True
        print("✅ vnstock Company đã sẵn sàng")
    except (ImportError, SystemExit, Exception):
        print("⚠️ vnstock Company không khả dụng, tính năng sự kiện sẽ bị hạn chế")

# vnstock_news: do NOT import at startup (Windows can hit VFS/log PermissionError).
# We integrate it lazily inside endpoints/services.
VNSTOCK_NEWS_AVAILABLE = False

# === ChatGPT Integration (thay thế Gemini) ===
from sentiment_analysis import sentiment_analyzer, CHATGPT_AVAILABLE
from ml_prediction import ml_predictor, SKLEARN_AVAILABLE
from fundamental_analysis import fundamental_analyzer, FINANCE_AVAILABLE
from backtest_engine import backtest_engine

# === Vùng Xanh-Hồng system (BIG_UPDATE_PLAN.md) - additive, chạy song song với
# hệ thống 7-chỉ-báo/ML/Sentiment/Fundamental cũ ở trên, gated bởi XANH_HONG_ENABLED. ===
from engines.supertrend_engine import get_zone_analysis
from engines.news_impact_engine import aggregate_news_score
from engines.sector_wave_engine import get_sector_wave
from scoring.weight_calculator import calculate_final_score
from scoring.private_weights import get_weights as _private_weights
from scoring import unified_score
from scoring import news_score

# Backward compatibility
GEMINI_AVAILABLE = CHATGPT_AVAILABLE
gemini_client = None  # Deprecated - sử dụng sentiment_analyzer.client

# Feature flag: allow turning off sentiment (OpenAI calls) to keep UX responsive.
SENTIMENT_ENABLED = str(os.environ.get('DISABLE_SENTIMENT', '0')).strip().lower() not in {'1', 'true', 'yes'}
if not SENTIMENT_ENABLED:
    print("🚫 Sentiment Analysis đã bị tắt (DISABLE_SENTIMENT=1)")

# Feature flag: allow turning off News AI classification while still crawling news.
_disable_news_ai_raw = os.environ.get('DISABLE_NEWS_AI')
# Default: follow SENTIMENT_ENABLED to avoid unexpected OpenAI usage.
if _disable_news_ai_raw is None:
    NEWS_AI_ENABLED = bool(SENTIMENT_ENABLED)
else:
    NEWS_AI_ENABLED = str(_disable_news_ai_raw).strip().lower() not in {'1', 'true', 'yes'}
if not NEWS_AI_ENABLED:
    print("🚫 News AI Classification đã bị tắt (DISABLE_NEWS_AI=1)")

# Feature flag: Vùng Xanh-Hồng system (mặc định BẬT, tắt qua DISABLE_XANH_HONG=1).
# Song song với hệ thống cũ - KHÔNG thay thế /api/analyze hay bất kỳ route nào ở trên.
XANH_HONG_ENABLED = str(os.environ.get('DISABLE_XANH_HONG', '0')).strip().lower() not in {'1', 'true', 'yes'}
if not XANH_HONG_ENABLED:
    print("🚫 Vùng Xanh-Hồng system đã bị tắt (DISABLE_XANH_HONG=1)")

print(f"\n🧠 AI Modules Status:")
print(f"   ChatGPT (Sentiment): {'✅ Sẵn sàng' if CHATGPT_AVAILABLE else '⚠️ Chưa có API key (thêm OPENAI_API_KEY vào .env)'}")
print(f"   ML Prediction: {'✅ Sẵn sàng' if SKLEARN_AVAILABLE else '⚠️ Cần cài scikit-learn'}")
print(f"   Fundamental Analysis: {'✅ Sẵn sàng' if FINANCE_AVAILABLE else '⚠️ vnstock Finance không khả dụng'}")

app = Flask(__name__)

# CORS: restrict to the configured front-end origins in production
# (CORS_ORIGINS="https://app.example.com,https://admin.example.com"); "*" only for local dev.
_cors_origins = [o.strip() for o in os.environ.get('CORS_ORIGINS', '*').split(',') if o.strip()]
CORS(app, origins=_cors_origins if _cors_origins != ['*'] else '*')

# === Security layer: RBAC, rate limiting, audit log, security headers ===
from security import (SecurityManager, ROLE_ANALYST, ROLE_ADMIN, VALID_ROLES,
                      bearer_token, effective_role)


def _resolve_user_for_token(token: str):
    """Session token -> user record {id, username, role} (used by SecurityManager)."""
    user_id = get_user_id_from_session(token)
    if not user_id:
        return None
    user = db.get_user_by_id(user_id)
    if not user:
        return None
    return {'id': user.get('id', user_id), 'username': user.get('username', ''),
            'role': user.get('role')}


security = SecurityManager(app, resolve_user=_resolve_user_for_token)
require_role = security.require_role

# Session storage - fallback cho local dev (production dùng MongoDB sessions trong db)
sessions = {}

# Initialize components
engine = PredictionEngine()
data_loader = StockDataLoader(source="KBS", use_premium=True)  # KBS: ổn định 100% success rate (tested 2026-07-02)

# Cache để tránh gọi API quá nhiều (tăng thời gian để tránh rate limit)
_cache = {
    'market_overview': None,
    'market_overview_time': None,
    'top_stocks': None,
    'top_stocks_time': None,
    'ai_analysis': {},  # Cache AI analysis
    'recommendations': {},  # Cache recommendations by exchange
    'cache_duration': 21600  # 6 tiếng - sentiment là daily, không cần refresh thường xuyên
}

# Background refresh tracking (tránh chạy refresh song song nhiều lần)
_bg_refresh_running = set()  # set of exchange codes currently being refreshed in background

# In-memory cache for heavy endpoints (news fetch + optional AI classification)
_news_industry_cache_lock = threading.Lock()
_news_industry_cache: dict = {}

# Company metadata cache/matching relocated to company_meta_service.py (imported below).

# Whale Radar state (in-memory): per-session cursor + small seen set.
_radar_state_lock = threading.Lock()
_radar_state: dict = {}  # session_token -> {"cursor": iso, "seen": set(urls)}


def _radar_detect_symbols_in_article(article: dict) -> list:
    """Detect likely VN stock tickers mentioned in an article title/summary."""
    try:
        title = str((article or {}).get('title') or '')
        desc = str((article or {}).get('short_description') or (article or {}).get('summary') or '')
        text = f"{title} {desc}".upper()
    except Exception:
        text = ""
    if not text:
        return []
    import re
    candidates = re.findall(r"\b([A-Z]{3})\b", text)
    out = []
    for s in candidates:
        if s in _VALID_SYMBOLS and s not in out:
            out.append(s)
        if len(out) >= 5:
            break
    return out


def _get_portfolio_symbols_for_user(user_id: str) -> list:
    try:
        portfolio = db.get_portfolio(user_id)
        symbols = []
        for item in portfolio or []:
            s = str(item.get('symbol') or '').upper().strip()
            if s and s not in symbols:
                symbols.append(s)
        return symbols
    except Exception:
        return []


def _radar_symbol_match(symbol: str, article: dict) -> bool:
    """Match an article to a symbol by ticker OR alias/name with ambiguity guard.

    Delegates to company_meta_service.match_symbol (canonical implementation -
    this function, and the once-nested _symbol_match/_symbol_match_fast below,
    used to each carry their own copy of this logic).
    """
    return match_symbol(symbol, article)


def _radar_parse_pub_dt(article: dict):
    try:
        s = str(article.get('publish_time') or '')
        if s.endswith('Z'):
            s = s[:-1] + '+00:00'
        return datetime.fromisoformat(s)
    except Exception:
        return None


def _radar_infer_direction_strength(article: dict) -> tuple[str, str, float]:
    """Cheap heuristic polarity when Gemini is unavailable."""
    try:
        title = str(article.get('title') or '')
        desc = str(article.get('short_description') or article.get('summary') or '')
        text = f"{title} {desc}".lower()
    except Exception:
        text = ""

    pos_kw = (
        "tăng", "bứt phá", "kỷ lục", "tích cực", "khởi sắc", "phục hồi",
        "cổ tức", "mua lại", "mở rộng", "được duyệt", "nâng hạng",
        "lợi nhuận tăng", "doanh thu tăng", "thắng thầu",
    )
    neg_kw = (
        "giảm", "lao dốc", "bán tháo", "tiêu cực", "suy giảm", "đình trệ",
        "lỗ", "thua lỗ", "bị phạt", "điều tra", "rủi ro", "vỡ nợ",
        "hủy", "hoãn", "cắt giảm", "hạ triển vọng",
    )

    pos = any(k in text for k in pos_kw)
    neg = any(k in text for k in neg_kw)

    if pos and neg:
        direction = 'mixed'
    elif pos:
        direction = 'positive'
    elif neg:
        direction = 'negative'
    else:
        direction = 'neutral'

    strength = 'low'
    if any(k in text for k in ("kỷ lục", "bứt phá", "bán tháo", "lao dốc", "vỡ nợ", "điều tra")):
        strength = 'high'
    elif direction in ('positive', 'negative', 'mixed'):
        strength = 'medium'

    conf = 0.35 if direction != 'neutral' else 0.20
    return direction, strength, conf


def _radar_fomo_warning(article: dict) -> bool:
    try:
        title = str(article.get('title') or '')
        desc = str(article.get('short_description') or article.get('summary') or '')
        text = f"{title} {desc}".lower()
    except Exception:
        text = ""
    fomo_kw = (
        "tăng trần", "đua trần", "nóng", "hot", "bứt phá", "kỷ lục", "phi mã",
        "tin đồn", "đồn đoán", "room", "kích hoạt", "sóng",
    )
    return any(k in text for k in fomo_kw)


def _radar_build_heuristic_alerts(articles: list, portfolio_symbols: list) -> list:
    now = datetime.now()
    alerts = []
    for a in articles or []:
        if not isinstance(a, dict):
            continue
        pub = _radar_parse_pub_dt(a)
        age_h = None
        try:
            if pub:
                age_h = (now - pub.replace(tzinfo=None)).total_seconds() / 3600.0
        except Exception:
            age_h = None

        impacted = []
        for s in portfolio_symbols or []:
            if _radar_symbol_match(s, a):
                impacted.append(s)

        detected = list(a.get('detected_symbols') or []) if isinstance(a, dict) else []

        direction, strength, conf = _radar_infer_direction_strength(a)
        if direction == 'negative':
            advice = 'avoid'
        elif direction == 'positive':
            advice = 'try'
        elif direction == 'mixed':
            advice = 'monitor'
        else:
            advice = 'monitor'

        severity = 'low'
        if strength == 'high':
            severity = 'high'
        elif strength == 'medium':
            severity = 'medium'

        fomo = _radar_fomo_warning(a)
        title = str(a.get('title') or '').strip()
        url = str(a.get('url') or '').strip()

        # If not in portfolio, only emit when advice is actionable (avoid/try) or macro is clearly risky.
        if (not impacted):
            if advice in ('avoid', 'try') and detected:
                # Attach up to 2 detected tickers for transparency.
                impacted = [s for s in detected if s][:2]
            elif (severity == 'low') and (not fomo):
                continue

        alerts.append({
            'id': url or (title[:80] + (pub.isoformat() if pub else '')),
            'polarity': direction,
            'severity': severity,
            'horizon': 'short',
            'impacted_symbols': impacted,
            'summary': title[:160],
            'advice': advice,
            'fomo_warning': bool(fomo),
            'confidence': float(conf),
            'publish_time': (pub.isoformat() if pub else None),
            'url': url,
            'source': str(a.get('source') or ''),
        })
    return alerts


def _radar_extract_json(text: str):
    """Best-effort JSON extraction from LLM output."""
    import json
    if not text:
        return None
    s = text.strip()
    # Try direct
    try:
        return json.loads(s)
    except Exception:
        pass
    # Try to locate first {...} block
    start = s.find('{')
    end = s.rfind('}')
    if start >= 0 and end > start:
        chunk = s[start:end + 1]
        try:
            return json.loads(chunk)
        except Exception:
            return None
    return None


def _radar_gemini_alerts(articles: list, portfolio_symbols: list) -> tuple[list, dict]:
    """Gemini-backed alert generation. Returns (alerts, ai_meta)."""
    import json
    api_key = str(os.environ.get('GEMINI_API_KEY') or '').strip()
    if not api_key:
        return [], {'enabled': False, 'ok': False, 'provider': 'gemini', 'message': 'missing_key'}

    try:
        from google import genai
        try:
            from google.genai import types as _genai_types  # type: ignore
        except Exception:
            _genai_types = None
    except Exception as e:
        return [], {'enabled': True, 'ok': False, 'provider': 'gemini', 'message': f'import_error: {e}'}

    model = str(os.environ.get('GEMINI_MODEL') or 'gemini-2.5-flash').strip()
    max_items = 12

    allowed_symbols = set([str(s).upper().strip() for s in (portfolio_symbols or []) if str(s).strip()])
    for a in (articles or [])[:max_items]:
        try:
            for s in (a.get('detected_symbols') or []):
                ss = str(s).upper().strip()
                if ss:
                    allowed_symbols.add(ss)
        except Exception:
            pass
    compact_articles = []
    for a in (articles or [])[:max_items]:
        if not isinstance(a, dict):
            continue
        compact_articles.append({
            'title': str(a.get('title') or '')[:240],
            'summary': str(a.get('short_description') or a.get('summary') or '')[:360],
            'source': str(a.get('source') or ''),
            'publish_time': str(a.get('publish_time') or ''),
            'url': str(a.get('url') or ''),
            'industry': str(a.get('industry') or a.get('ai_industry') or ''),
            # Optional hint from our own matcher to make portfolio targeting reliable.
            'hint_impacted_symbols': [
                str(s).upper().strip()
                for s in (a.get('impacted_symbols') or [])
                if str(s).strip()
            ],
            # Candidate tickers mentioned in the article (can be outside user's portfolio).
            'detected_symbols': [
                str(s).upper().strip()
                for s in (a.get('detected_symbols') or [])
                if str(s).strip()
            ],
        })

    if not compact_articles:
        return [], {'enabled': True, 'ok': True, 'provider': 'gemini', 'model': model, 'message': 'no_articles'}

    prompt = {
        'now': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'portfolio_symbols': portfolio_symbols or [],
        'allowed_symbols': sorted(list(allowed_symbols))[:80],
        'articles': compact_articles,
        'requirements': {
            'language': 'vi',
            'output': 'json_only',
            'advice_values': ['avoid', 'try', 'monitor'],
            'polarity_values': ['positive', 'negative', 'mixed', 'neutral'],
            'severity_values': ['low', 'medium', 'high'],
        }
    }

    system = (
        "Bạn là trợ lý Whale Radar (Cá voi sát thủ) cho nhà đầu tư chứng khoán Việt Nam. "
        "Nhiệm vụ: đọc tiêu đề/tóm tắt tin tức và tạo cảnh báo ngắn gọn. "
        "Ưu tiên tin liên quan danh mục. Nếu tin vĩ mô/chiến sự/lãi suất có rủi ro lớn, vẫn tạo cảnh báo. "
        "Kết luận phải thực dụng: 'avoid' (tránh), 'try' (thử sức thận trọng), hoặc 'monitor' (theo dõi). "
        "Luôn cảnh báo FOMO nếu tin mang tính hype/đua trần/tin đồn. "
        "KHÔNG bịa dữ kiện ngoài nội dung tin. Trả về JSON thuần, không markdown, không giải thích thêm."
    )

    user = (
        "Phân tích payload JSON sau và trả về JSON với schema: "
        "{\"alerts\":[{\"id\":string,\"polarity\":string,\"severity\":string,\"horizon\":\"short\"|\"mid\"|\"long\",\"impacted_symbols\":[string],\"summary\":string,\"advice\":\"avoid\"|\"try\"|\"monitor\",\"fomo_warning\":bool,\"rationale\":string,\"url\":string,\"publish_time\":string}], "
        "\"overall\":{\"risk_level\":\"low\"|\"medium\"|\"high\",\"one_liner\":string}}. "
        "Gợi ý: impacted_symbols chỉ lấy từ allowed_symbols. Ưu tiên dùng portfolio_symbols nếu có liên quan. "
        "Bạn có thể dùng hint_impacted_symbols/detected_symbols như gợi ý match. Tối đa 8 alerts. "
        "Payload: " + json.dumps(prompt, ensure_ascii=False)
    )

    try:
        client = genai.Client(api_key=api_key)
        # google-genai SDK roles are typically USER/MODEL; 'system' can error (INVALID_ARGUMENT).
        # Prefer system_instruction when supported; otherwise merge system+user into a single prompt.
        if _genai_types is not None:
            resp = client.models.generate_content(
                model=model,
                contents=user,
                config=_genai_types.GenerateContentConfig(
                    system_instruction=system,
                    temperature=0.2,
                    max_output_tokens=900,
                ),
            )
        else:
            merged = system + "\n\n" + user
            resp = client.models.generate_content(
                model=model,
                contents=merged,
            )
        text = getattr(resp, 'text', None) or ''
        data = _radar_extract_json(text)
        if not isinstance(data, dict):
            return [], {'enabled': True, 'ok': False, 'provider': 'gemini', 'model': model, 'message': 'bad_json'}
        alerts = data.get('alerts')
        if not isinstance(alerts, list):
            alerts = []
        cleaned = []
        for al in alerts[:8]:
            if not isinstance(al, dict):
                continue
            impacted = [str(s).upper().strip() for s in (al.get('impacted_symbols') or []) if str(s).strip()]
            impacted = [s for s in impacted if (s in allowed_symbols)]
            cleaned.append({
                'id': str(al.get('id') or al.get('url') or '')[:220] or str(al.get('summary') or '')[:80],
                'polarity': str(al.get('polarity') or 'neutral'),
                'severity': str(al.get('severity') or 'low'),
                'horizon': str(al.get('horizon') or 'short'),
                'impacted_symbols': impacted,
                'summary': str(al.get('summary') or '')[:220],
                'advice': str(al.get('advice') or 'monitor'),
                'fomo_warning': bool(al.get('fomo_warning') or False),
                'rationale': str(al.get('rationale') or '')[:280],
                'url': str(al.get('url') or ''),
                'publish_time': str(al.get('publish_time') or ''),
            })

        meta = {'enabled': True, 'ok': True, 'provider': 'gemini', 'model': model}
        overall = data.get('overall')
        if isinstance(overall, dict):
            meta['overall'] = {
                'risk_level': str(overall.get('risk_level') or ''),
                'one_liner': str(overall.get('one_liner') or ''),
            }
        return cleaned, meta
    except Exception as e:
        return [], {'enabled': True, 'ok': False, 'provider': 'gemini', 'model': model, 'message': f'error: {e}'}


# _normalize_text_for_match / _normalize_industry_label / _fallback_industry_by_symbol /
# _AMBIGUOUS_TICKERS / _ticker_context_is_likely_stock / _get_company_meta relocated to
# company_meta_service.py (imported at top of this file) so engines/ can reuse them
# without a circular import on app.py.


def _news_cache_get(cache_key):
    now = time.time()
    with _news_industry_cache_lock:
        item = _news_industry_cache.get(cache_key)
        if not item:
            return None
        expires_at, payload = item
        if expires_at <= now:
            try:
                del _news_industry_cache[cache_key]
            except Exception:
                pass
            return None
        return payload


def _news_cache_set(cache_key, payload, ttl_seconds: int):
    ttl = int(ttl_seconds or 0)
    if ttl <= 0:
        return
    ttl = max(10, min(ttl, 1800))  # clamp to [10s, 30m]
    expires_at = time.time() + ttl
    with _news_industry_cache_lock:
        _news_industry_cache[cache_key] = (expires_at, payload)
        # soft cap to avoid unbounded growth
        if len(_news_industry_cache) > 200:
            # best-effort prune expired entries
            now = time.time()
            for k in list(_news_industry_cache.keys()):
                try:
                    if _news_industry_cache[k][0] <= now:
                        del _news_industry_cache[k]
                except Exception:
                    continue
            # if still too large, drop arbitrary oldest-ish by key order
            while len(_news_industry_cache) > 200:
                try:
                    _news_industry_cache.pop(next(iter(_news_industry_cache)))
                except Exception:
                    break


def get_portfolio_ai_recommendation(symbol: str, indicators: dict, profit_pct: float) -> str:
    """Phân tích AI với ChatGPT (GPT-4.5 mini) hoặc trả về phân tích kỹ thuật"""
    
    # Check cache
    cache_key = f"{symbol}_{datetime.now().strftime('%Y%m%d%H')}"
    if cache_key in _cache['ai_analysis']:
        return _cache['ai_analysis'][cache_key]
    
    # Sử dụng ChatGPT qua sentiment_analyzer
    analysis = sentiment_analyzer.get_ai_recommendation(symbol, indicators, profit_pct)
    
    if analysis:
        _cache['ai_analysis'][cache_key] = analysis
        return analysis
    
    # Fallback to rule-based analysis
    return None


def get_cache(key):
    """Lấy dữ liệu từ cache nếu còn hạn"""
    if _cache[key] is None:
        return None
    time_key = f'{key}_time'
    if _cache[time_key] is None:
        return None
    if datetime.now() - _cache[time_key] > timedelta(seconds=_cache['cache_duration']):
        return None
    return _cache[key]


def set_cache(key, value):
    """Lưu dữ liệu vào cache"""
    _cache[key] = value
    _cache[f'{key}_time'] = datetime.now()


@app.route('/')
def index():
    """Trang chủ"""
    return render_template('index.html')


@app.route('/api/health')
def health_check():
    """Health check endpoint cho Render/Railway"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'version': '1.0.0'
    })


@app.route('/api/health/data-sources')
def health_check_data_sources():
    """Kiểm tra nhanh tình trạng KBS/VCI/OpenAI/MongoDB - hữu ích để chạy trước
    giờ mở cửa (9:00) theo BIG_UPDATE_TODO.md Phase 7. Mỗi nguồn kiểm tra độc lập,
    lỗi 1 nguồn không làm hỏng response tổng."""

    def _probe(fn):
        start = time.time()
        try:
            ok = bool(fn())
            return {'ok': ok, 'latency_ms': round((time.time() - start) * 1000)}
        except Exception as e:
            return {'ok': False, 'latency_ms': round((time.time() - start) * 1000), 'error': str(e)[:150]}

    def _check_kbs():
        df = data_loader.get_stock_history('VCB', days=5)
        return df is not None and len(df) > 0

    def _check_vci():
        from vnstock_data import Quote
        df = Quote(source='VCI', symbol='VCB').history(
            start=(datetime.now() - timedelta(days=5)).strftime('%Y-%m-%d'),
            end=datetime.now().strftime('%Y-%m-%d'),
            interval='1D',
        )
        return df is not None and len(df) > 0

    def _check_mongodb():
        if not getattr(db, 'use_mongodb', False) or db.mongo_adapter is None:
            return False
        db.mongo_adapter.client.admin.command('ping')
        return True

    result = {
        'kbs': _probe(_check_kbs),
        'vci': _probe(_check_vci),
        # OpenAI: reuse the already-computed flag rather than burning quota on a
        # dedicated API call just for a health check.
        'openai': {'ok': bool(CHATGPT_AVAILABLE), 'latency_ms': 0},
        'mongodb': _probe(_check_mongodb),
        'checked_at': datetime.now().isoformat(),
    }
    result['all_ok'] = all(v.get('ok') for v in (result['kbs'], result['vci'], result['openai'], result['mongodb']))
    return jsonify(result)


@app.route('/api/analyze/<symbol>')
def analyze_stock(symbol: str):
    """
    Phân tích một mã chứng khoán
    
    Args:
        symbol: Mã chứng khoán (VD: VCB, FPT)
    
    Returns:
        JSON với kết quả phân tích
    """
    try:
        symbol = symbol.upper().strip()
        
        if not symbol or len(symbol) > 10:
            return jsonify({'error': 'Mã chứng khoán không hợp lệ'}), 400
        
        # Lấy user_id từ session token (nếu có)
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token) if session_token else None
        
        # Lấy dữ liệu lịch sử
        df = data_loader.get_stock_history(symbol, days=100)
        
        if df is None or len(df) < 50:
            return jsonify({'error': f'Không đủ dữ liệu cho mã {symbol}'}), 404
        
        # Phân tích kỹ thuật (dùng để hiển thị breakdown RSI/MACD/... - KHÔNG còn
        # phải nguồn cho tín hiệu MUA/GIỮ/BÁN chính, xem unified bên dưới)
        result = engine.analyze(df, symbol)

        # Lấy giá hiện tại từ dữ liệu gần nhất
        current_price = 0
        if len(df) > 0:
            try:
                # Lấy giá đóng cửa gần nhất
                if 'close' in df.columns:
                    current_price = float(df['close'].iloc[-1])
                elif 'price' in df.columns:
                    current_price = float(df['price'].iloc[-1])
                # Nếu giá < 1000, có thể là đơn vị nghìn đồng, nhân với 1000
                if current_price > 0 and current_price < 1000:
                    current_price = current_price * 1000
            except Exception as e:
                print(f"Error getting current price: {e}")
                current_price = 0

        # === Tín hiệu MUA/GIỮ/BÁN thống nhất (5 module, trọng số bảo mật trong
        # scoring.unified_score) - CÙNG công thức với "Khuyến Nghị Hôm
        # Nay" (_score_single_recommendation), để trang chi tiết không mâu thuẫn với
        # card khuyến nghị cho cùng 1 mã. ===
        unified = None
        try:
            unified = get_unified_signal(symbol, df=df)
        except Exception as e:
            print(f"⚠️ Unified signal error for {symbol}: {e}")

        if unified:
            signal_value = unified.get('signal', 'GIỮ')
            confidence_value = unified.get('confidence', 50)
            trend_value = unified.get('trend', 'N/A')
            predicted_change_value = unified.get('predicted_change', 0)
            zone = (unified.get('modules') or {}).get('supertrend', {}).get('zone')
            risk_level_value = {'PINK': 'CAO', 'YELLOW': 'TRUNG BÌNH', 'GREEN': 'THẤP'}.get(zone, 'TRUNG BÌNH')
        else:
            # Fallback nếu unified signal lỗi (vd. thiếu dữ liệu Supertrend) - dùng
            # tạm kỹ thuật cũ để không chặn hẳn trang, nhưng đây là trường hợp hiếm.
            signal_value = result.signal.value
            confidence_value = result.confidence
            trend_value = result.trend_direction
            predicted_change_value = result.predicted_change
            risk_level_value = result.risk_level

        # Lấy khuyến nghị cá nhân hóa dựa trên portfolio của user
        prediction_data = {'signal': signal_value, 'confidence': confidence_value}
        personalized = get_personalized_recommendations(user_id, prediction_data, symbol)

        # === ML Prediction (thông tin bổ sung, không còn dùng cho tín hiệu chính) ===
        ml_result = None
        try:
            ml_result = ml_predictor.predict(df, symbol)
        except Exception as e:
            print(f"⚠️ ML prediction error for {symbol}: {e}")

        # === Sentiment Analysis (thông tin bổ sung) ===
        sentiment_result = None
        try:
            price_context = {
                'current_price': current_price,
                'rsi': result.indicators.get('rsi', {}).get('value'),
                'volume_ratio': result.indicators.get('volume', {}).get('ratio'),
                'change_1d': round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0,
                'change_5d': round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0,
            }
            if SENTIMENT_ENABLED:
                sentiment_result = sentiment_analyzer.analyze_sentiment(symbol, price_context)
        except Exception as e:
            print(f"⚠️ Sentiment analysis error for {symbol}: {e}")

        # === Fundamental Analysis (thông tin bổ sung) ===
        fundamental_result = None
        try:
            fundamental_result = fundamental_analyzer.analyze(symbol, current_price)
        except Exception as e:
            print(f"⚠️ Fundamental analysis error for {symbol}: {e}")

        # Format response
        response_data = {
            'symbol': symbol,
            'signal': signal_value,
            'confidence': confidence_value,
            'trend_direction': trend_value,
            'predicted_change': predicted_change_value,
            'risk_level': risk_level_value,
            'reasons': result.reasons,
            'indicators': result.indicators,
            'timestamp': result.timestamp.strftime('%H:%M %d/%m/%Y'),
            'current_price': current_price,
            'personalized': personalized,
            # Tín hiệu thống nhất đầy đủ (entry/target/stop_loss/price_targets/modules)
            'unified_signal': unified,
            # Thông tin bổ sung (KHÔNG dùng cho tín hiệu chính ở trên)
            'ml_prediction': ml_result,
            'sentiment': sentiment_result,
            'fundamental': fundamental_result,
            'analysis_modules': {
                'technical': True,
                'ml': ml_result is not None,
                'sentiment': sentiment_result is not None,
                'fundamental': fundamental_result is not None
            }
        }

        return jsonify(_json_safe(response_data))
        
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        print(f"Error analyzing {symbol}: {e}")
        return jsonify({'error': 'Có lỗi xảy ra khi phân tích. Vui lòng thử lại.'}), 500


@app.route('/api/market-overview')
def market_overview():
    """
    Tổng quan thị trường từ VN30
    
    Returns:
        JSON với thông tin tổng quan thị trường
    """
    # Kiểm tra cache trước
    cached = get_cache('market_overview')
    if cached:
        print("📊 Lấy market overview từ cache")
        return jsonify(cached)
    
    try:
        # Lấy danh sách VN30 (giới hạn 12 mã để tránh rate limit 20 req/phút)
        vn30_symbols = data_loader.get_vn30_stocks()[:12]
        print(f"📊 Đang lấy dữ liệu cho {len(vn30_symbols)} mã VN30...")
        
        # Lấy dữ liệu (giảm xuống 60 ngày)
        stocks_data = data_loader.get_multiple_stocks(vn30_symbols, days=60)
        
        if not stocks_data:
            return jsonify({
                'market_trend': 'KHÔNG XÁC ĐỊNH',
                'market_signal': 'Không có dữ liệu',
                'bullish_stocks': 0,
                'bearish_stocks': 0,
                'neutral_stocks': 0,
                'bullish_percent': 0,
                'bearish_percent': 0
            })
        
        # Phân tích tổng quan
        overview = engine.get_market_overview(stocks_data)
        
        # Lưu vào cache
        set_cache('market_overview', overview)
        print(f"✅ Đã phân tích {len(stocks_data)} mã VN30")
        
        return jsonify(overview)
        
    except Exception as e:
        print(f"Error getting market overview: {e}")
        return jsonify({
            'market_trend': 'LỖI',
            'market_signal': 'Không thể tải dữ liệu',
            'bullish_stocks': 0,
            'bearish_stocks': 0,
            'neutral_stocks': 0
        }), 500


@app.route('/api/top-stocks')
def top_stocks():
    """
    Danh sách top cổ phiếu được khuyến nghị (40 mã phổ biến)
    
    Returns:
        JSON với danh sách top stocks và khuyến nghị
    """
    # Kiểm tra cache trước
    cached = get_cache('top_stocks')
    if cached:
        print("📊 Lấy top stocks từ cache")
        return jsonify(cached)
    
    try:
        # Sử dụng danh sách top stocks phổ biến (10 mã để tránh rate limit)
        top_symbols = data_loader.TOP_STOCKS[:10]
        print(f"📊 Đang lấy dữ liệu cho {len(top_symbols)} top stocks...")
        
        # Lấy dữ liệu (giảm xuống 60 ngày)
        stocks_data = data_loader.get_multiple_stocks(top_symbols, days=60)
        
        results = []
        for symbol, df in stocks_data.items():
            try:
                result = engine.analyze(df, symbol)
                # Get current price from the latest data
                current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
                results.append({
                    'symbol': symbol,
                    'signal': result.signal.value,
                    'confidence': result.confidence,
                    'trend': result.trend_direction,
                    'predicted_change': result.predicted_change,
                    'current_price': current_price
                })
            except Exception as e:
                print(f"Error analyzing {symbol}: {e}")
                continue
        
        # Sắp xếp theo confidence
        results.sort(key=lambda x: x['confidence'], reverse=True)
        
        response = {'stocks': results}
        set_cache('top_stocks', response)
        print(f"✅ Đã phân tích {len(results)} top stocks")
        
        return jsonify(response)
        
    except Exception as e:
        print(f"Error getting top stocks: {e}")
        return jsonify({'stocks': []}), 500


@app.route('/api/all-symbols')
def all_symbols():
    """
    Lấy danh sách TẤT CẢ mã chứng khoán (1500+ mã)
    
    Returns:
        JSON với danh sách tất cả mã
    """
    try:
        df = data_loader.get_all_symbols()
        if df is not None and len(df) > 0:
            return jsonify({
                'total': len(df),
                'symbols': df.to_dict(orient='records')
            })
        return jsonify({'total': 0, 'symbols': []})
    except Exception as e:
        print(f"Error getting all symbols: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/symbols-by-exchange')
def symbols_by_exchange():
    """
    Lấy danh sách mã theo sàn giao dịch
    
    Query params:
        exchange: 'HOSE', 'HNX', 'UPCOM' (optional)
    
    Returns:
        JSON với danh sách mã theo sàn
    """
    try:
        exchange = request.args.get('exchange', None)
        df = data_loader.get_symbols_by_exchange(exchange)
        if df is not None and len(df) > 0:
            return jsonify({
                'exchange': exchange or 'ALL',
                'total': len(df),
                'symbols': df.to_dict(orient='records')
            })
        return jsonify({'exchange': exchange or 'ALL', 'total': 0, 'symbols': []})
    except Exception as e:
        print(f"Error getting symbols by exchange: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/symbols-by-group/<group>')
def symbols_by_group(group: str):
    """
    Lấy danh sách mã theo nhóm
    
    Args:
        group: 'VN30', 'VN100', 'VNMIDCAP', 'VNSMALLCAP', 'HOSE', 'HNX', 'UPCOM', 'ETF'
    
    Returns:
        JSON với danh sách mã trong nhóm
    """
    try:
        symbols = data_loader.get_symbols_by_group(group.upper())
        return jsonify({
            'group': group.upper(),
            'total': len(symbols),
            'symbols': symbols
        })
    except Exception as e:
        print(f"Error getting symbols by group: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/search')
def search_symbol():
    """
    Tìm kiếm mã chứng khoán
    
    Query params:
        q: Từ khóa tìm kiếm
    
    Returns:
        JSON với danh sách mã phù hợp
    """
    try:
        keyword = request.args.get('q', '')
        if not keyword or len(keyword) < 1:
            return jsonify({'results': []})
        
        results = data_loader.search_symbol(keyword)
        return jsonify({'results': results})
    except Exception as e:
        print(f"Error searching: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/price-board')
def price_board():
    """
    Bảng giá realtime
    
    Returns:
        JSON với bảng giá hiện tại
    """
    try:
        symbols = request.args.get('symbols', 'VCB,VIC,VHM,HPG,FPT').split(',')
        symbols = [s.strip().upper() for s in symbols][:20]  # Giới hạn 20 mã
        
        board = data_loader.get_price_board(symbols)
        
        if board is None:
            return jsonify({'error': 'Không thể lấy bảng giá'}), 500
        
        return jsonify({
            'data': board.to_dict(orient='records'),
            'timestamp': datetime.now().strftime('%H:%M:%S %d/%m/%Y')
        })
        
    except Exception as e:
        print(f"Error getting price board: {e}")
        return jsonify({'error': str(e)}), 500


# ======================
# HELPER FUNCTIONS
# ======================

def get_user_id_from_session(session_token: str):
    """Lấy user_id từ session token - ưu tiên DB sessions cho multi-worker"""
    if not session_token:
        return None
    
    # Thử lấy từ database trước (cho multi-worker environments)
    db_user_id = db.get_session(session_token)
    if db_user_id:
        return db_user_id
    
    # Fallback: memory sessions (cho local dev) - có hạn dùng
    entry = sessions.get(session_token)
    if not entry:
        return None
    user_id, expires_at = entry
    if time.time() > expires_at:
        sessions.pop(session_token, None)
        return None
    return user_id


def create_session(user_id: str) -> str:
    """Tạo session token mới và lưu vào database"""
    token = secrets.token_hex(32)
    
    # Lưu vào database (cho multi-worker sync)
    db.create_session(user_id, token)
    
    # Cũng lưu vào memory (fallback), hết hạn sau SESSION_TTL_HOURS
    ttl = float(os.environ.get('SESSION_TTL_HOURS', '24')) * 3600
    sessions[token] = (user_id, time.time() + ttl)
    return token


def get_personalized_recommendations(user_id: str, prediction: dict, symbol: str) -> dict:
    """Đưa ra khuyến nghị cá nhân hóa dựa trên portfolio của user"""
    if not user_id:
        return {
            'has_position': False,
            'recommendation': 'Đăng nhập để nhận khuyến nghị cá nhân',
            'action_text': 'Vui lòng đăng nhập để theo dõi danh mục của bạn'
        }
    
    item = db.find_stock(user_id, symbol)
    
    if not item:
        signal = prediction.get('signal', '')
        confidence = prediction.get('confidence', 0)
        
        if 'MUA MẠNH' in signal and confidence >= 70:
            rec = 'KHUYẾN NGHỊ MUA'
        elif 'MUA' in signal and confidence >= 60:
            rec = 'CÓ THỂ MUA'
        elif 'BÁN' in signal:
            rec = 'KHÔNG NÊN MUA'
        else:
            rec = 'CHỜ ĐỢI'
        
        return {
            'has_position': False,
            'recommendation': rec,
            'action_text': 'Bạn chưa sở hữu cổ phiếu này'
        }
    
    # User đã có cổ phiếu này
    current_price = item['buy_price']
    try:
        df = data_loader.get_stock_history(symbol, days=5)
        if df is not None and len(df) > 0:
            current_price = float(df['close'].iloc[-1])
    except:
        pass
    
    profit_loss_percent = ((current_price - item['buy_price']) / item['buy_price'] * 100)
    signal = prediction.get('signal', '')
    confidence = prediction.get('confidence', 0)
    
    # Khuyến nghị dựa trên tình trạng lãi/lỗ
    if profit_loss_percent > 0:
        if 'BÁN MẠNH' in signal:
            rec = 'CHỐT LỜI NGAY'
        elif 'BÁN' in signal:
            rec = 'CÂN NHẮC CHỐT LỜI'
        elif profit_loss_percent >= 20:
            rec = 'ĐÃ LÃI TỐT - CÓ THỂ CHỐT MỘT PHẦN'
        elif 'MUA' in signal:
            rec = 'GIỮ VÀ CÓ THỂ MUA THÊM'
        else:
            rec = 'TIẾP TỤC GIỮ'
        status = f"Đang lãi {profit_loss_percent:.1f}%"
    else:
        if 'MUA MẠNH' in signal and confidence >= 70:
            rec = 'CƠ HỘI MUA THÊM GIẢM GIÁ TB'
        elif 'MUA' in signal:
            rec = 'CÓ THỂ TRUNG BÌNH GIÁ'
        elif 'BÁN MẠNH' in signal:
            rec = 'CẮT LỖ ĐỂ BẢO TOÀN VỐN'
        elif 'BÁN' in signal and profit_loss_percent < -15:
            rec = 'CÂN NHẮC CẮT LỖ'
        else:
            rec = 'CHỜ ĐỢI - ĐANG TRONG VÙNG LỖ'
        status = f"Đang lỗ {abs(profit_loss_percent):.1f}%"
    
    return {
        'has_position': True,
        'quantity': item['quantity'],
        'buy_price': item['buy_price'],
        'current_price': current_price,
        'profit_loss_percent': round(profit_loss_percent, 2),
        'invested_value': round(item['quantity'] * item['buy_price'], 0),
        'current_value': round(item['quantity'] * current_price, 0),
        'recommendation': rec,
        'action_text': f"{status}. {rec}"
    }


# ======================
# AUTHENTICATION ROUTES
# ======================

@app.route('/api/auth/register', methods=['POST'])
def register():
    """Đăng ký tài khoản mới"""
    try:
        data = request.get_json(silent=True) or {}
        if not isinstance(data.get('username'), str) or not isinstance(data.get('password'), str):
            return jsonify({'success': False, 'message': 'Thiếu tên đăng nhập hoặc mật khẩu'}), 400
        result = db.create_user(
            username=data['username'],
            password=data['password'],
            display_name=data.get('display_name')
        )
        
        if result['success']:
            # Tạo session token
            session_token = create_session(result['user_id'])
            result['session_token'] = session_token
            result['role'] = effective_role({'username': result['username'], 'role': result.get('role')})
            g.audit_action = 'register'
        
        return jsonify(result), (200 if result['success'] else 400)
    except Exception as e:
        print(f"Error registering: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/auth/login', methods=['POST'])
def login():
    """Đăng nhập"""
    try:
        data = request.get_json(silent=True) or {}
        if not isinstance(data.get('username'), str) or not isinstance(data.get('password'), str):
            return jsonify({'success': False, 'message': 'Thiếu tên đăng nhập hoặc mật khẩu'}), 400
        result = db.verify_user(
            username=data['username'],
            password=data['password']
        )
        
        if result['success']:
            # Tạo session token
            session_token = create_session(result['user_id'])
            result['session_token'] = session_token
            result['role'] = effective_role({'username': result['username'], 'role': result.get('role')})
            g.audit_action = 'login'
        else:
            g.audit_action = 'login_failed'
        
        return jsonify(result), (200 if result['success'] else 401)
    except Exception as e:
        print(f"Error logging in: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/auth/logout', methods=['POST'])
def logout():
    """Đăng xuất"""
    try:
        session_token = bearer_token(request)
        sessions.pop(session_token, None)
        db.delete_session(session_token)   # also revoke the persistent session
        g.audit_action = 'logout'
        return jsonify({'success': True, 'message': 'Đã đăng xuất'})
    except Exception as e:
        print(f"Error logging out: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/auth/validate')
def validate_session():
    """Kiểm tra session còn hợp lệ không"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if user_id:
            user = db.get_user_by_id(user_id)
            if user:
                return jsonify({
                    'valid': True,
                    'user_id': user['id'],
                    'username': user['username'],
                    'display_name': user.get('display_name') or user['username'],
                    'role': effective_role(user)
                })
        
        return jsonify({'valid': False})
    except Exception as e:
        print(f"Error validating session: {e}")
        return jsonify({'valid': False}), 500


# ==================== COMMUNITY POSTS ====================

@app.route('/api/posts', methods=['GET'])
def api_list_posts():
    """List community posts (public)."""
    try:
        limit = int(request.args.get('limit', 20))
        offset = int(request.args.get('offset', 0))
    except Exception:
        return jsonify({'success': False, 'error': 'Tham số không hợp lệ'}), 400

    posts, total = list_posts(limit=limit, offset=offset)
    return jsonify({'success': True, 'total': total, 'posts': posts})


@app.route('/api/posts', methods=['POST'])
def api_create_post():
    """Create a new community post (requires login)."""
    session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
    user_id = get_user_id_from_session(session_token)
    if not user_id:
        return jsonify({'success': False, 'error': 'Vui lòng đăng nhập để đăng bài'}), 401

    user = db.get_user_by_id(user_id) or {}
    display_name = user.get('display_name') or user.get('username') or 'User'

    # Accept both JSON and multipart/form-data (for image upload)
    title = ''
    content = ''
    industry = None
    image_url = None

    try:
        content_type = (request.content_type or '').lower()
    except Exception:
        content_type = ''

    if 'multipart/form-data' in content_type:
        form = request.form or {}
        title = form.get('title', '')
        content = form.get('content', '')
        industry = form.get('industry')

        # Optional: also allow an existing image_url field (not used by UI)
        image_url = form.get('image_url')

        file = request.files.get('image')
        if file and getattr(file, 'filename', ''):
            filename = str(file.filename)
            ext = ''
            if '.' in filename:
                ext = filename.rsplit('.', 1)[-1].lower().strip()

            allowed = {'jpg', 'jpeg', 'png', 'webp', 'gif'}
            if ext and ext not in allowed:
                return jsonify({'success': False, 'error': 'Ảnh chỉ hỗ trợ jpg/jpeg/png/webp/gif'}), 400

            upload_dir = Path(app.static_folder or 'static') / 'uploads' / 'community'
            upload_dir.mkdir(parents=True, exist_ok=True)

            safe_ext = (ext or 'jpg')
            stored_name = f"{secrets.token_hex(16)}.{safe_ext}"
            stored_path = upload_dir / stored_name
            try:
                file.save(str(stored_path))
                # Use a stable URL path
                image_url = f"/static/uploads/community/{stored_name}"
            except Exception as e:
                print(f"Error saving upload: {e}")
                return jsonify({'success': False, 'error': 'Không thể lưu ảnh tải lên'}), 500
    else:
        data = request.get_json(silent=True) or {}
        title = data.get('title', '')
        content = data.get('content', '')
        industry = data.get('industry')
        image_url = data.get('image_url')

    try:
        post = add_post(
            user_id=str(user_id),
            display_name=str(display_name),
            title=str(title),
            content=str(content),
            industry=str(industry) if industry is not None else None,
            image_url=str(image_url) if image_url is not None else None,
        )
        return jsonify({'success': True, 'post': post})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        print(f"Error creating post: {e}")
        return jsonify({'success': False, 'error': 'Không thể tạo bài viết'}), 500


# ======================
# PORTFOLIO ROUTES
# ======================

def get_portfolio_summary(user_id: str, include_analysis: bool = True):
    """Tính toán tổng quan portfolio với phân tích và khuyến nghị"""
    portfolio = db.get_portfolio(user_id)
    
    if not portfolio:
        return {
            'items': [],
            'total_invested': 0,
            'total_current_value': 0,
            'total_profit_loss': 0,
            'total_profit_loss_percent': 0,
            'stocks_count': 0,
            'recommendations': []
        }
    
    items = []
    total_invested = 0
    total_current_value = 0
    recommendations = []
    
    for item in portfolio:
        current_price = item['buy_price']  # Default nếu không lấy được giá
        signal = None
        signal_text = ''
        recommendation = ''
        confidence = 0
        
        try:
            df = data_loader.get_stock_history(item['symbol'], days=90)
            if df is not None and len(df) >= 20:  # Cần ít nhất 20 ngày dữ liệu
                current_price = float(df['close'].iloc[-1])
                
                # Phân tích nếu cần
                if include_analysis:
                    try:
                        # Tín hiệu MUA/GIỮ/BÁN thống nhất - CÙNG công thức với
                        # "Khuyến Nghị Hôm Nay" và /api/analyze (get_unified_signal),
                        # để danh mục không hiển thị tín hiệu khác cho cùng 1 mã.
                        unified = get_unified_signal(item['symbol'], df=df)
                        result = engine.analyze(df, item['symbol'])  # chỉ dùng cho indicators (RSI...) bên dưới
                        indicators = result.indicators or {}
                        if unified:
                            signal = unified.get('signal', 'GIỮ')
                            confidence = unified.get('confidence', 50)
                        else:
                            signal = result.signal.value
                            confidence = result.confidence
                        signal_text = signal

                        # Tạo khuyến nghị dựa trên tín hiệu và lãi/lỗ
                        profit_pct = ((current_price - item['buy_price']) / item['buy_price'] * 100)
                        
                        # Thử lấy phân tích AI trước
                        ai_analysis = get_portfolio_ai_recommendation(item['symbol'], indicators, profit_pct)
                        
                        if ai_analysis:
                            recommendation = ai_analysis
                        else:
                            # Fallback: phân tích dựa trên luật
                            if 'MUA MẠNH' in signal:
                                recommendation = '💪 Giữ/Mua thêm - Tín hiệu rất tích cực'
                            elif 'MUA' in signal:
                                if profit_pct > 20:
                                    recommendation = '📈 Cân nhắc chốt lời một phần, giữ core'
                                else:
                                    recommendation = '✅ Giữ - Xu hướng tốt'
                            elif 'BÁN MẠNH' in signal:
                                if profit_pct > 0:
                                    recommendation = '⚠️ Nên chốt lời ngay - Tín hiệu rất tiêu cực'
                                else:
                                    recommendation = '🚨 Cắt lỗ - Tín hiệu rất tiêu cực'
                            elif 'BÁN' in signal:
                                if profit_pct > 15:
                                    recommendation = '💰 Chốt lời - Đã có lãi tốt'
                                elif profit_pct < -10:
                                    recommendation = '⚠️ Cân nhắc cắt lỗ'
                                else:
                                    recommendation = '👀 Theo dõi sát - Có thể giảm'
                            else:  # TRUNG LẬP
                                if profit_pct > 30:
                                    recommendation = '💰 Có thể chốt lời một phần'
                                elif profit_pct < -15:
                                    recommendation = '⏳ Chờ tín hiệu rõ hơn hoặc cắt lỗ'
                                else:
                                    recommendation = '⏸️ Giữ nguyên - Chờ tín hiệu'
                            
                            # Thêm chi tiết chỉ báo
                            rsi_data = indicators.get('rsi', {})
                            rsi_val = rsi_data.get('value') if isinstance(rsi_data, dict) else None
                            if rsi_val:
                                if rsi_val < 30:
                                    recommendation += f' | RSI={rsi_val:.0f} (quá bán)'
                                elif rsi_val > 70:
                                    recommendation += f' | RSI={rsi_val:.0f} (quá mua)'
                                else:
                                    recommendation += f' | RSI={rsi_val:.0f}'
                        
                        # Thêm vào danh sách khuyến nghị quan trọng
                        if 'BÁN' in signal or profit_pct < -15 or profit_pct > 30:
                            recommendations.append({
                                'symbol': item['symbol'],
                                'signal': signal,
                                'profit_pct': round(profit_pct, 2),
                                'recommendation': recommendation,  # Không cắt ngắn - frontend sẽ xử lý
                                'priority': 'high' if 'BÁN MẠNH' in signal or profit_pct < -20 else 'medium'
                            })
                    except Exception as e:
                        print(f"Error analyzing {item['symbol']}: {e}")
                        import traceback
                        traceback.print_exc()
                        recommendation = '⏳ Đang cập nhật phân tích...'
            elif df is not None and len(df) > 0:
                current_price = float(df['close'].iloc[-1])
                recommendation = '📊 Chưa đủ dữ liệu lịch sử để phân tích'
            else:
                recommendation = '⚠️ Không lấy được dữ liệu giá'
        except Exception as e:
            print(f"Error getting data for {item['symbol']}: {e}")
            recommendation = '❓ Không thể phân tích'
        
        invested = item['quantity'] * item['buy_price']
        current_value = item['quantity'] * current_price
        profit_loss = current_value - invested
        profit_loss_percent = (profit_loss / invested * 100) if invested > 0 else 0
        
        items.append({
            'symbol': item['symbol'],
            'quantity': item['quantity'],
            'buy_price': item['buy_price'],
            'buy_date': item.get('buy_date', ''),
            'current_price': current_price,
            'invested': round(invested, 0),
            'current_value': round(current_value, 0),
            'profit_loss': round(profit_loss, 0),
            'profit_loss_percent': round(profit_loss_percent, 2),
            'notes': item.get('notes', ''),
            'signal': signal_text,
            'confidence': confidence,
            'recommendation': recommendation
        })
        
        total_invested += invested
        total_current_value += current_value
    
    total_profit_loss = total_current_value - total_invested
    total_profit_loss_percent = (total_profit_loss / total_invested * 100) if total_invested > 0 else 0
    
    # Sắp xếp khuyến nghị theo độ ưu tiên
    recommendations.sort(key=lambda x: (0 if x['priority'] == 'high' else 1, x['profit_pct']))
    
    return {
        'items': items,
        'total_invested': round(total_invested, 0),
        'total_current_value': round(total_current_value, 0),
        'total_profit_loss': round(total_profit_loss, 0),
        'total_profit_loss_percent': round(total_profit_loss_percent, 2),
        'stocks_count': len(items),
        'recommendations': recommendations[:5]  # Top 5 khuyến nghị quan trọng
    }


@app.route('/api/portfolio')
def get_portfolio():
    """Lấy danh mục đầu tư của người dùng đã đăng nhập"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'error': 'Vui lòng đăng nhập để xem danh mục'}), 401
        
        summary = get_portfolio_summary(user_id)
        return jsonify(summary)
    except Exception as e:
        print(f"Error getting portfolio: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/portfolio/add', methods=['POST'])
def add_to_portfolio():
    """Thêm cổ phiếu vào danh mục của user đã đăng nhập"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'success': False, 'message': 'Vui lòng đăng nhập để thêm cổ phiếu'}), 401
        
        data = request.get_json()
        result = db.add_stock(
            user_id=user_id,
            symbol=data['symbol'],
            quantity=int(data['quantity']),
            buy_price=float(data['buy_price']),
            buy_date=data.get('buy_date'),
            notes=data.get('notes', '')
        )
        return jsonify(result)
    except Exception as e:
        print(f"Error adding to portfolio: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/portfolio/remove', methods=['POST'])
def remove_from_portfolio():
    """Xóa cổ phiếu khỏi danh mục của user đã đăng nhập"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'success': False, 'message': 'Vui lòng đăng nhập để xóa cổ phiếu'}), 401
        
        data = request.get_json()
        result = db.remove_stock(
            user_id=user_id,
            symbol=data['symbol'],
            quantity=data.get('quantity')
        )
        return jsonify(result)
    except Exception as e:
        print(f"Error removing from portfolio: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/portfolio/analysis')
def portfolio_analysis():
    """Phân tích danh mục cá nhân của user"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'error': 'Vui lòng đăng nhập để xem phân tích'}), 401
        
        # Phân tích từng cổ phiếu trong portfolio
        portfolio = db.get_portfolio(user_id)
        if not portfolio:
            return jsonify({
                'status': 'empty',
                'message': 'Danh mục trống. Hãy thêm cổ phiếu để nhận phân tích.',
                'items': []
            })
        
        items = []
        bullish_count = 0
        bearish_count = 0
        
        for item in portfolio:
            try:
                df = data_loader.get_stock_history(item['symbol'], days=60)
                if df is None or len(df) < 30:
                    continue
                
                result = engine.analyze(df, item['symbol'])
                current_price = float(df['close'].iloc[-1])
                profit_loss_percent = ((current_price - item['buy_price']) / item['buy_price'] * 100)
                
                # Đếm tín hiệu
                if 'MUA' in result.signal.value:
                    bullish_count += 1
                elif 'BÁN' in result.signal.value:
                    bearish_count += 1
                
                items.append({
                    'symbol': item['symbol'],
                    'quantity': item['quantity'],
                    'buy_price': item['buy_price'],
                    'current_price': current_price,
                    'profit_loss_percent': round(profit_loss_percent, 2),
                    'signal': result.signal.value,
                    'confidence': result.confidence
                })
            except Exception as e:
                print(f"Error analyzing {item['symbol']}: {e}")
                continue
        
        # Tạo tổng quan
        if bearish_count > bullish_count:
            overall_status = 'warning'
            overall_message = f'⚠️ Có {bearish_count} cổ phiếu cần chú ý'
        elif bullish_count > len(items) // 2:
            overall_status = 'positive'
            overall_message = f'✅ Danh mục tích cực - {bullish_count}/{len(items)} CP có tín hiệu tốt'
        else:
            overall_status = 'neutral'
            overall_message = 'Danh mục ổn định - tiếp tục theo dõi'
        
        return jsonify({
            'status': overall_status,
            'message': overall_message,
            'bullish_count': bullish_count,
            'bearish_count': bearish_count,
            'items': items
        })
    except Exception as e:
        print(f"Error analyzing portfolio: {e}")
        return jsonify({'error': str(e)}), 500


# ======================
# EVENTS & DIVIDENDS API
# ======================

@app.route('/api/events/<symbol>')
def get_stock_events(symbol: str):
    """Lấy sự kiện của một mã cổ phiếu"""
    try:
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        symbol = symbol.upper().strip()
        events = []
        
        # Chỉ dùng VCI theo yêu cầu (không fallback KBS)
        try:
            company = Company(source='VCI', symbol=symbol)
            df = company.events()
            
            if df is not None and not df.empty:
                for _, row in df.iterrows():
                    event = {
                        'symbol': symbol,
                        'title': str(row.get('event_title', '')),
                        'type': str(row.get('event_list_name', '')),
                        'public_date': str(row.get('public_date', '')),
                        'record_date': str(row.get('record_date', '')),
                        'exright_date': str(row.get('exright_date', '')),
                        'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                        'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None
                    }
                    events.append(event)
        except Exception as e:
            print(f"VCI events error for {symbol}: {e}")
        
        return jsonify({
            'symbol': symbol,
            'events': events,
            'total': len(events)
        })
    except Exception as e:
        print(f"Error getting events: {e}")
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/portfolio/events')
def get_portfolio_events():
    """Lấy sự kiện sắp tới cho các cổ phiếu trong danh mục"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'error': 'Vui lòng đăng nhập'}), 401
        
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        portfolio = db.get_portfolio(user_id)
        all_events = []
        today = datetime.now().date()
        three_years_ago = today.replace(year=today.year - 3)  # Chỉ lấy 3 năm gần nhất
        
        for item in portfolio:
            symbol = item['symbol']
            try:
                company = Company(source='VCI', symbol=symbol)
                df = company.events()
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        # Parse dates
                        record_date_str = str(row.get('record_date', ''))
                        exright_date_str = str(row.get('exright_date', ''))
                        
                        # Kiểm tra ngày hết quyền hoặc ngày ghi danh
                        is_valid = False
                        days_until = None
                        event_date = None
                        
                        for date_str in [exright_date_str, record_date_str]:
                            if date_str and date_str != 'nan' and date_str != 'None':
                                try:
                                    # Try different date formats
                                    for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y']:
                                        try:
                                            event_date = datetime.strptime(date_str, fmt).date()
                                            days_until = (event_date - today).days
                                            # Chỉ lấy events trong 3 năm gần nhất
                                            if event_date >= three_years_ago:
                                                is_valid = True
                                            break
                                        except:
                                            continue
                                    if event_date:
                                        break
                                except:
                                    pass
                        
                        event_type = str(row.get('event_list_name', ''))
                        # Chỉ lấy sự kiện quan trọng và trong 3 năm gần nhất
                        important_types = ['cổ tức', 'dividend', 'chia', 'thưởng', 'phát hành', 'tăng vốn']
                        is_important = any(t in event_type.lower() for t in important_types)
                        
                        if is_valid and is_important:
                            event = {
                                'symbol': symbol,
                                'title': str(row.get('event_title', '')),
                                'type': event_type,
                                'public_date': str(row.get('public_date', '')),
                                'record_date': record_date_str,
                                'exright_date': exright_date_str,
                                'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                                'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None,
                                'days_until': days_until,
                                'quantity': item['quantity']
                            }
                            all_events.append(event)
            except Exception as e:
                print(f"Error getting events for {symbol}: {e}")
                continue
        
        # Sắp xếp theo ngày gần nhất với hôm nay (tuyệt đối)
        all_events.sort(key=lambda x: abs(x.get('days_until')) if x.get('days_until') is not None else 9999)
        
        # Lọc sự kiện sắp tới (trong tương lai) và đã qua gần đây
        upcoming = [e for e in all_events if e.get('days_until') is not None and e.get('days_until', -999) >= 0]
        recent = [e for e in all_events if e.get('days_until') is not None and e.get('days_until', 0) < 0]
        
        # Sort upcoming: gần nhất trước (0, 1, 2...)
        upcoming.sort(key=lambda x: x.get('days_until', 9999))
        
        # Sort recent: gần nhất trước (-1, -2, -3...)
        recent.sort(key=lambda x: x.get('days_until', -9999), reverse=True)
        
        return jsonify({
            'events': all_events,
            'upcoming': upcoming[:20],  # Top 20 sắp tới
            'recent': recent[:10],      # Top 10 vừa qua
            'total': len(all_events)
        })
    except Exception as e:
        print(f"Error getting portfolio events: {e}")
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/dividend-news')
def get_dividend_news():
    """Lấy tin tức cổ tức trong 30 ngày (quá khứ + tương lai) cho TẤT CẢ cổ phiếu"""
    try:
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        # Lấy top 50 cổ phiếu thanh khoản cao
        all_symbols = data_loader.TOP_STOCKS[:50]  # Top 50 stocks
        all_events = []
        today = datetime.now().date()
        thirty_days_ago = today - timedelta(days=30)
        thirty_days_later = today + timedelta(days=30)
        
        for symbol in all_symbols:
            try:
                company = Company(source='VCI', symbol=symbol)
                df = company.events()
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        event_type = str(row.get('event_list_name', ''))
                        if 'cổ tức' in event_type.lower() or 'dividend' in event_type.lower():
                            exright_date_str = str(row.get('exright_date', ''))
                            event_date = None
                            
                            # Parse date
                            for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y']:
                                try:
                                    event_date = datetime.strptime(exright_date_str, fmt).date()
                                    break
                                except:
                                    continue
                            
                            # Filter: only events within 30 days window
                            if event_date and thirty_days_ago <= event_date <= thirty_days_later:
                                days_until = (event_date - today).days
                                
                                event = {
                                    'symbol': symbol,
                                    'title': str(row.get('event_title', ''))[:100],
                                    'type': event_type,
                                    'exright_date': exright_date_str,
                                    'record_date': str(row.get('record_date', '')),
                                    'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                                    'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None,
                                    'days_until': days_until,
                                    'event_date': event_date.strftime('%Y-%m-%d'),
                                    'news_summary': None  # Will be filled if vnstock_news available
                                }
                                all_events.append(event)
            except Exception as e:
                print(f"Error getting dividend for {symbol}: {e}")
                continue
        
        # Sort by date (nearest first)
        all_events.sort(key=lambda x: abs(x.get('days_until', 9999)))
        
        # News enrichment intentionally disabled here.
        # Use /api/news/industry to fetch multi-source news safely (lazy vnstock_news import).
        
        return jsonify({
            'events': all_events,
            'total': len(all_events),
            'period': '30 days'
        })
    except Exception as e:
        print(f"Error getting dividend news: {e}")
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/dividend-calendar')
def get_dividend_calendar():
    """Lấy lịch cổ tức của các mã phổ biến (VN30) - chỉ lấy 3 năm gần nhất"""
    try:
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        # Danh sách mã VN30 phổ biến
        popular_symbols = ['VCB', 'BID', 'TCB', 'VHM', 'VIC', 'HPG', 'FPT', 'MBB', 'MSN', 'VNM']
        all_events = []
        today = datetime.now().date()
        three_years_ago = today.replace(year=today.year - 3)  # Chỉ lấy 3 năm gần nhất
        
        for symbol in popular_symbols:
            try:
                company = Company(source='VCI', symbol=symbol)
                df = company.events()
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        event_type = str(row.get('event_list_name', ''))
                        # Chỉ lấy sự kiện cổ tức
                        if 'cổ tức' in event_type.lower() or 'dividend' in event_type.lower():
                            exright_date_str = str(row.get('exright_date', ''))
                            public_date_str = str(row.get('public_date', ''))
                            days_until = None
                            event_date = None
                            
                            # Try to parse exright_date first, then public_date
                            for date_str in [exright_date_str, public_date_str]:
                                if date_str and date_str not in ['nan', 'None', '']:
                                    for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y']:
                                        try:
                                            event_date = datetime.strptime(date_str, fmt).date()
                                            days_until = (event_date - today).days
                                            break
                                        except:
                                            continue
                                    if event_date:
                                        break
                            
                            # Chỉ lấy events trong 3 năm gần nhất
                            if event_date and event_date < three_years_ago:
                                continue
                            
                            event = {
                                'symbol': symbol,
                                'title': str(row.get('event_title', ''))[:100],
                                'type': event_type,
                                'exright_date': exright_date_str,
                                'record_date': str(row.get('record_date', '')),
                                'public_date': public_date_str,
                                'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                                'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None,
                                'days_until': days_until,
                                'event_date': event_date.strftime('%Y-%m-%d') if event_date else None
                            }
                            all_events.append(event)
            except Exception as e:
                print(f"Error getting dividend for {symbol}: {e}")
                continue
        
        # Sắp xếp theo ngày gần nhất (sự kiện có ngày gần hôm nay nhất lên trước)
        all_events.sort(key=lambda x: abs(x.get('days_until') or 9999))
        
        # Lọc sự kiện
        upcoming = [e for e in all_events if e.get('days_until') is not None and e.get('days_until', 9999) >= 0]
        recent = [e for e in all_events if e.get('days_until') is not None and e.get('days_until', 0) < 0]
        
        # Sắp xếp upcoming theo thứ tự gần nhất (days_until tăng dần: 0, 1, 2...)
        upcoming.sort(key=lambda x: x.get('days_until', 9999))
        
        # Sắp xếp recent theo thứ tự gần nhất (days_until giảm dần: -1, -2, -3...)
        recent.sort(key=lambda x: x.get('days_until', -9999), reverse=True)
        
        return jsonify({
            'upcoming': upcoming[:15],  # Sự kiện sắp tới
            'recent': recent[:10],       # Sự kiện đã qua gần nhất
            'all': all_events[:50],
            'total': len(all_events)
        })
    except Exception as e:
        print(f"Error getting dividend calendar: {e}")
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/dividend-news-detailed')
def get_dividend_news_detailed():
    """Lấy tin tức cổ tức 30 ngày gần đây với news crawling (nếu có vnstock_news)"""
    try:
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        # Lấy danh sách tất cả mã phổ biến (VN30 + top stocks + more)
        popular_symbols = data_loader.TOP_STOCKS[:150]  # Top 150 stocks for comprehensive coverage
        all_dividend_news = []
        today = datetime.now().date()
        thirty_days_ago = today - timedelta(days=30)
        thirty_days_future = today + timedelta(days=30)
        
        for symbol in popular_symbols:
            try:
                company = Company(source='VCI', symbol=symbol)
                df = company.events()
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        event_type = str(row.get('event_list_name', ''))
                        # Chỉ lấy sự kiện cổ tức
                        if 'cổ tức' in event_type.lower() or 'dividend' in event_type.lower():
                            exright_date_str = str(row.get('exright_date', ''))
                            public_date_str = str(row.get('public_date', ''))
                            event_date = None
                            
                            # Parse date
                            for date_str in [exright_date_str, public_date_str]:
                                if date_str and date_str not in ['nan', 'None', '']:
                                    for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y']:
                                        try:
                                            event_date = datetime.strptime(date_str, fmt).date()
                                            break
                                        except:
                                            continue
                                    if event_date:
                                        break
                            
                            # Chỉ lấy events trong khoảng 30 ngày trước và sau
                            if event_date and (thirty_days_ago <= event_date <= thirty_days_future):
                                days_until = (event_date - today).days
                                
                                # Note: vnstock_news không hỗ trợ crawl news trực tiếp
                                # Chỉ cung cấp trending analysis
                                news_summary = None
                                news_source = None
                                
                                event = {
                                    'symbol': symbol,
                                    'title': str(row.get('event_title', ''))[:150],
                                    'type': event_type,
                                    'exright_date': exright_date_str,
                                    'record_date': str(row.get('record_date', '')),
                                    'public_date': public_date_str,
                                    'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                                    'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None,
                                    'days_until': days_until,
                                    'event_date': event_date.strftime('%Y-%m-%d'),
                                    'news_summary': news_summary,
                                    'news_source': news_source,
                                    'is_upcoming': days_until >= 0
                                }
                                all_dividend_news.append(event)
            except Exception as e:
                print(f"Error getting dividend news for {symbol}: {e}")
                continue
        
        # Sắp xếp theo ngày gần nhất (tuyệt đối)
        all_dividend_news.sort(key=lambda x: abs(x.get('days_until', 9999)))
        
        return jsonify({
            'events': all_dividend_news,
            'total': len(all_dividend_news),
            'date_range': {
                'from': thirty_days_ago.strftime('%Y-%m-%d'),
                'to': thirty_days_future.strftime('%Y-%m-%d')
            }
        })
    except Exception as e:
        print(f"Error getting dividend news: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/market-overview')
def get_market_overview():
    """Market overview - phân tích tổng quan thị trường theo sàn"""
    try:
        # Get exchange parameter (default VN30)
        exchange = request.args.get('exchange', 'VN30').upper()
        print(f"📊 Market overview request for {exchange}")
        
        # Get symbols for this exchange
        symbols = data_loader.get_symbols_by_exchange(exchange)
        print(f"📊 Found {len(symbols) if symbols else 0} symbols for {exchange}: {symbols[:5] if symbols else []}")
        
        if not symbols:
            return jsonify({
                'market_signal': 'TRUNG LẬP',
                'market_trend': 'CHƯA RÕ', 
                'bullish_stocks': 0,
                'neutral_stocks': 0,
                'bearish_stocks': 0,
                'exchange': exchange,
                'message': f'Không có dữ liệu cho sàn {exchange}'
            })
        
        # Limit to top 20 for performance
        symbols = symbols[:20]
        print(f"📊 Analyzing {len(symbols)} symbols for {exchange}")
        
        bullish_count = 0
        neutral_count = 0 
        bearish_count = 0
        total_analyzed = 0
        
        for symbol in symbols:
            try:
                df = data_loader.get_stock_history(symbol, days=60)
                if df is None or len(df) < 30:
                    continue
                
                result = engine.analyze(df, symbol)
                total_analyzed += 1
                
                signal = result.signal.value
                if 'MUA' in signal:
                    bullish_count += 1
                elif 'BÁN' in signal:
                    bearish_count += 1
                else:
                    neutral_count += 1
                
                # Debug first few symbols
                if total_analyzed <= 3:
                    print(f"  {symbol}: {signal} (conf: {result.confidence}%)")
                    
            except Exception as e:
                print(f"Error analyzing {symbol} for market overview: {e}")
                continue
        
        print(f"📊 {exchange} analysis: {bullish_count} MUA, {neutral_count} GIỮ, {bearish_count} BÁN (total: {total_analyzed})")
        
        if total_analyzed == 0:
            return jsonify({
                'market_signal': 'TRUNG LẬP',
                'market_trend': 'CHƯA RÕ',
                'bullish_stocks': 0,
                'neutral_stocks': 0,
                'bearish_stocks': 0,
                'exchange': exchange
            })
        
        # Determine market signal
        bullish_pct = (bullish_count / total_analyzed) * 100
        bearish_pct = (bearish_count / total_analyzed) * 100
        
        if bullish_pct >= 50:
            market_signal = "Nên MUA"
            market_trend = "TĂNG"
        elif bearish_pct >= 50:
            market_signal = "Nên BÁN"  
            market_trend = "GIẢM"
        elif bullish_pct >= 35:
            market_signal = "Thận trọng MUA"
            market_trend = "TĂNG"
        elif bearish_pct >= 35:
            market_signal = "Thận trọng BÁN"
            market_trend = "GIẢM"
        else:
            market_signal = "TRUNG LẬP"
            market_trend = "ĐI NGANG"
        
        result = {
            'market_signal': market_signal,
            'market_trend': market_trend,
            'bullish_stocks': bullish_count,
            'neutral_stocks': neutral_count,
            'bearish_stocks': bearish_count,
            'exchange': exchange,
            'total_analyzed': total_analyzed,
            'bullish_pct': round(bullish_pct, 1),
            'bearish_pct': round(bearish_pct, 1)
        }
        
        print(f"📊 {exchange} final: {market_signal} ({bullish_pct:.1f}% MUA, {bearish_pct:.1f}% BÁN)")
        
        return jsonify(result)
        
    except Exception as e:
        print(f"Error getting market overview: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'market_signal': 'LỖI',
            'market_trend': 'CHƯA RÕ', 
            'bullish_stocks': 0,
            'neutral_stocks': 0,
            'bearish_stocks': 0,
            'error': str(e)
        }), 500


def _score_single_recommendation(sym, r):
    """Tinh diem + khuyen nghi cho MOT ma, dung chung cong thuc 5 module
    (News, Long-term, Flow, Supertrend, Sector Wave - trong so bao mat, nap tu
    scoring.unified_score.load_weights()) cho toan he
    thong (Khuyen Nghi Hom Nay, /api/analyze, Portfolio) - mot nguon duy nhat
    cho y nghia MUA MANH/MUA/GIU/BAN/BAN MANH, tranh 2 cho hien thi 2 tin hieu
    khac nhau cho cung 1 ma.

    r can co: current_price, df, _supertrend, _sector_wave, _news_signal,
    _long_term, _flow (optional keys tuy nguon nao co san - cong thuc tu phan
    bo lai trong so neu thieu, xem logic parts/w_sum ben duoi).
    """
    from engines.supertrend_engine import SupertrendEngine, ZONE_GREEN, ZONE_YELLOW, ZONE_PINK
    _atr_engine = SupertrendEngine()

    current_price = r['current_price']

    st_result = r.get('_supertrend') or {}
    zone = st_result.get('zone')
    supertrend_score = unified_score.supertrend_module_score(st_result.get('confidence_score', 50))

    sector_sig = r.get('_sector_wave') or {}
    sector_score_norm = unified_score.sector_module_score(sector_sig.get('sector_score', 50))

    # Extra signals (optional, injected by callers)
    news_sig = (r.get('_news_signal') or {}) if isinstance(r, dict) else {}
    news_score = 0
    try:
        news_score = float(news_sig.get('score', 0) or 0)
    except Exception:
        news_score = 0

    # Treat news as "available" only when we have symbol-specific evidence.
    # Otherwise a placeholder (score=0, news_count=0) would incorrectly dilute other signals.
    news_count = 0
    try:
        news_count = int(news_sig.get('news_count', 0) or 0)
    except Exception:
        news_count = 0
    try:
        _top_news = news_sig.get('top_news') or []
    except Exception:
        _top_news = []
    # Only count News weight when there is symbol-specific evidence.
    # Note: _top_news can exist for UI even if no match; it should not enable News weight.
    industry_count = 0
    try:
        industry_count = int((news_sig or {}).get('industry_count', 0) or 0)
    except Exception:
        industry_count = 0
    news_available = bool(news_sig) and (news_count > 0 or industry_count > 0 or abs(news_score) >= 1.0)

    lt_sig = (r.get('_long_term') or {}) if isinstance(r, dict) else {}
    lt_score = 0
    try:
        lt_score = float(lt_sig.get('score', 0) or 0)
    except Exception:
        lt_score = 0

    lt_available = bool(lt_sig) and ('score' in lt_sig)

    flow_sig = (r.get('_flow') or {}) if isinstance(r, dict) else {}
    flow_score = 0
    try:
        flow_score = float(flow_sig.get('score', 0) or 0)
    except Exception:
        flow_score = 0

    flow_available = bool(flow_sig) and ('score' in flow_sig)

    # Weighted model (weights are confidential, loaded server-side by
    # scoring.unified_score). Missing modules have their weight redistributed.
    parts = {
        'news': (news_score, news_available),
        'long_term': (lt_score, lt_available),
        'flow': (flow_score, flow_available),
        'supertrend': (supertrend_score, bool(st_result)),
        'sector_wave': (sector_score_norm, bool(sector_sig) and not sector_sig.get('insufficient_data')),
    }
    available_keys = [k for k, (_, available) in parts.items() if available]
    modules_count = len(available_keys)
    combined_raw, _effective_weights = unified_score.combine(parts)
    combined_signal = unified_score.label(combined_raw)
    
    # --- CONFIDENCE: tính từ nhiều nguồn, không chỉ abs(combined_raw) ---
    # Base confidence từ Supertrend confidence_score (0-100) - thay cho tech confidence
    supertrend_conf = float(st_result.get('confidence_score', 50)) if st_result else 50
    # Boost khi nhiều module đồng thuận
    agree_count = sum([
        1 if news_score > 0 else (-1 if news_score < 0 else 0),
        1 if lt_score > 0 else (-1 if lt_score < 0 else 0),
        1 if flow_score > 0 else (-1 if flow_score < 0 else 0),
        1 if supertrend_score > 0 else (-1 if supertrend_score < 0 else 0),
        1 if sector_score_norm > 0 else (-1 if sector_score_norm < 0 else 0),
    ])
    n_modules = sum([
        1 if news_sig else 0,
        1 if lt_sig else 0,
        1 if flow_sig else 0,
        1 if st_result else 0,
        1 if (sector_sig and not sector_sig.get('insufficient_data')) else 0,
    ])
    agreement_ratio = abs(agree_count) / max(n_modules, 1)  # 0.0 → 1.0

    # Weighted confidence: Supertrend + agreement bonus (weights in private config) (không còn nguồn
    # confidence thứ hai kiểu ML, nên dùng nhánh công thức "no-ML" cũ làm mặc định).
    _cw = _private_weights('confidence', ('supertrend', 'agreement'))
    base_conf = supertrend_conf * _cw['supertrend'] + agreement_ratio * 100 * _cw['agreement']
    # Boost từ combined_raw magnitude
    raw_boost = min(15, abs(combined_raw) * 0.3)
    confidence = min(95, max(35, int(base_conf + raw_boost)))

    # Trend suy ra từ vùng Supertrend (thay cho tech.trend_direction)
    if zone == ZONE_GREEN:
        trend = 'TĂNG'
    elif zone == ZONE_PINK:
        trend = 'GIẢM'
    elif zone == ZONE_YELLOW:
        trend = 'ĐI NGANG (cảnh báo)'
    else:
        trend = 'N/A'

    # Predicted change suy ra từ target giá của Supertrend (thay cho tech.predicted_change)
    predicted_change = 0.0
    try:
        take_profit = st_result.get('take_profit')
        if zone == ZONE_GREEN and take_profit and current_price > 0:
            predicted_change = round(((float(take_profit) - current_price) / current_price) * 100, 1)
    except Exception:
        predicted_change = 0.0

    # --- ATR-based price levels (nguồn: Supertrend engine, thay cho tech.indicators['atr']) ---
    atr_pct = 2.0  # default 2%
    try:
        atr_series = _atr_engine.calculate_atr(r['df'])
        atr_val = float(atr_series.iloc[-1]) if len(atr_series) else None
        if atr_val and current_price > 0:
            atr_pct = (atr_val / current_price) * 100
    except Exception:
        pass
    atr_pct = max(atr_pct, 0.5)  # minimum 0.5%

    # --- TARGET PRICE ---
    if combined_signal in ('MUA', 'MUA MẠNH'):
        target_move = atr_pct * 1.0
    else:
        target_move = atr_pct * 0.5  # GIỮ/BÁN: still show a reasonable target
    target_price = round(current_price * (1 + target_move / 100), 1) if current_price > 0 else 0

    # --- STOP LOSS --- (SL rộng hơn khi chưa xác nhận GREEN, tương tự risk_level cũ)
    sl_multiplier = 1.0 if zone == ZONE_GREEN else 1.5
    stop_loss = round(current_price * (1 - atr_pct * sl_multiplier / 100), 1) if current_price > 0 else 0

    # --- 5 TIMEFRAME PRICE TARGETS ---
    # ATR multiplier ladder roughly follows sqrt(time) volatility scaling; each
    # tier's SL is widened less aggressively than target (better R/R further out).
    if current_price > 0:
        # Ngắn hạn (1-5 ngày): 0.8x ATR target, 1.0x ATR SL
        tp_short = round(current_price * (1 + atr_pct * 0.8 / 100), 1)
        sl_short = round(current_price * (1 - atr_pct * 1.0 / 100), 1)
        # Trung hạn (1-4 tuần): 2.0x ATR target, 1.5x ATR SL
        tp_mid   = round(current_price * (1 + atr_pct * 2.0 / 100), 1)
        sl_mid   = round(current_price * (1 - atr_pct * 1.5 / 100), 1)
        # Dài hạn (1-3 tháng): 4.5x ATR target, 2.5x ATR SL
        tp_long  = round(current_price * (1 + atr_pct * 4.5 / 100), 1)
        sl_long  = round(current_price * (1 - atr_pct * 2.5 / 100), 1)
        # Rất dài hạn (3-6 tháng): 7.0x ATR target, 3.2x ATR SL
        tp_vlong = round(current_price * (1 + atr_pct * 7.0 / 100), 1)
        sl_vlong = round(current_price * (1 - atr_pct * 3.2 / 100), 1)
        # Siêu dài hạn (6-12 tháng): 10.0x ATR target, 4.0x ATR SL
        tp_xlong = round(current_price * (1 + atr_pct * 10.0 / 100), 1)
        sl_xlong = round(current_price * (1 - atr_pct * 4.0 / 100), 1)
    else:
        tp_short = sl_short = tp_mid = sl_mid = tp_long = sl_long = tp_vlong = sl_vlong = tp_xlong = sl_xlong = 0
    price_targets = {
        'short': {'label': 'Ngắn hạn', 'period': '1-5 ngày', 'target': tp_short, 'stop_loss': sl_short},
        'mid':   {'label': 'Trung hạn', 'period': '1-4 tuần',  'target': tp_mid,   'stop_loss': sl_mid},
        'long':  {'label': 'Dài hạn',   'period': '1-3 tháng', 'target': tp_long,  'stop_loss': sl_long},
        'very_long': {'label': 'Rất dài hạn', 'period': '3-6 tháng', 'target': tp_vlong, 'stop_loss': sl_vlong},
        'extended':  {'label': 'Siêu dài hạn', 'period': '6-12 tháng', 'target': tp_xlong, 'stop_loss': sl_xlong},
    }

    # --- ENTRY POINT: luôn tính dựa trên support/ATR, không bao giờ = giá hiện tại ---
    if combined_signal in ('MUA', 'MUA MẠNH'):
        # Mua: entry dưới giá hiện tại ~0.3-0.5 ATR (chờ pullback nhẹ)
        entry_point = round(current_price * (1 - atr_pct * 0.35 / 100), 1)
    elif combined_signal in ('BÁN', 'BÁN MẠNH'):
        # Bán: entry trên giá hiện tại (chờ bounce nhẹ trước khi bán)
        entry_point = round(current_price * (1 + atr_pct * 0.35 / 100), 1)
    else:
        # GIỮ: entry tại vùng support gần nhất (~0.2-0.3 ATR dưới)
        entry_point = round(current_price * (1 - atr_pct * 0.25 / 100), 1)
    # Đảm bảo entry khác current (tránh hiển thị giống nhau)
    if entry_point == current_price and current_price > 0:
        entry_point = round(current_price - 0.1, 1)  # trừ 100đ tối thiểu
    
    profit_potential = round((target_price - current_price) / current_price * 100, 1) if current_price > 0 and target_price > 0 else predicted_change
    
    # Modules detail — đếm module đồng thuận với signal cuối cùng (CHỈ tính module available)
    def _sign(val: float) -> int:
        if val > 0:
            return 1
        if val < 0:
            return -1
        return 0

    if combined_signal in ('MUA', 'MUA MẠNH'):
        desired = 1
    elif combined_signal in ('BÁN', 'BÁN MẠNH'):
        desired = -1
    else:
        desired = 0

    # For GIỮ, treat near-zero as neutral to avoid penalizing small noise.
    neutral_eps = 5.0
    modules_agree = 0
    for key, (val, available) in parts.items():
        if not available:
            continue
        if desired == 0:
            if abs(float(val)) <= neutral_eps:
                modules_agree += 1
        else:
            if _sign(float(val)) == desired:
                modules_agree += 1
    
    rec = {
        'symbol': sym,
        'signal': combined_signal,
        'combined_score': round(combined_raw, 1),
        'confidence': confidence,
        'current_price': current_price,
        'entry_point': entry_point,
        'target_price': target_price,
        'stop_loss': stop_loss,
        'price_targets': price_targets,
        'profit_potential': profit_potential,
        'trend': trend,
        'predicted_change': predicted_change,
        'modules_agree': modules_agree,
        'modules_count': modules_count,
        'modules': {
            'supertrend': {
                'zone': zone,
                'zone_label': st_result.get('zone_label'),
                'confidence': st_result.get('confidence_score'),
                'score': round(supertrend_score, 1),
            } if st_result else None,
            'sector_wave': {
                'sector_name': sector_sig.get('sector_name'),
                'wave_status': sector_sig.get('wave_status'),
                'score': round(sector_score_norm, 1),
            } if sector_sig else None,
            'news': news_sig or None,
            'long_term': lt_sig or None,
            'flow': flow_sig or None,
        },
        'change_1d': r.get('change_1d', 0),
        'change_5d': r.get('change_5d', 0),
    }

    # Strategy suggestions (ngắn/trung/dài hạn) derived from the signal mix.
    def _action_from_score(s: float) -> str:
        if s >= 35:
            return 'MUA'
        if s <= -35:
            return 'BÁN'
        return 'GIỮ'

    _hs = _private_weights('horizon_short', ('news', 'supertrend', 'flow'))
    _hm = _private_weights('horizon_mid', ('long_term', 'supertrend', 'news'))
    _hl = _private_weights('horizon_long', ('long_term', 'sector'))
    short_mix = _hs['news'] * news_score + _hs['supertrend'] * supertrend_score + _hs['flow'] * flow_score
    mid_mix = _hm['long_term'] * lt_score + _hm['supertrend'] * supertrend_score + _hm['news'] * news_score
    long_mix = _hl['long_term'] * lt_score + _hl['sector'] * sector_score_norm
    rec['strategies'] = {
        'short_term': {
            'period': price_targets.get('short', {}).get('period', '1-5 ngày'),
            'action': _action_from_score(short_mix),
            'entry': entry_point,
            'take_profit': price_targets.get('short', {}).get('target', target_price),
            'stop_loss': price_targets.get('short', {}).get('stop_loss', stop_loss),
            'drivers': ['news', 'supertrend', 'flow'],
        },
        'mid_term': {
            'period': price_targets.get('mid', {}).get('period', '1-4 tuần'),
            'action': _action_from_score(mid_mix),
            'entry': entry_point,
            'take_profit': price_targets.get('mid', {}).get('target', target_price),
            'stop_loss': price_targets.get('mid', {}).get('stop_loss', stop_loss),
            'drivers': ['long_term', 'supertrend', 'news'],
        },
        'long_term': {
            'period': price_targets.get('long', {}).get('period', '1-3 tháng'),
            'action': _action_from_score(long_mix),
            'entry': entry_point,
            'take_profit': price_targets.get('long', {}).get('target', target_price),
            'stop_loss': price_targets.get('long', {}).get('stop_loss', stop_loss),
            'drivers': ['long_term', 'sector_wave'],
        },
    }
    return rec


def _combine_scores(phase1_results):
    """Combine multi-signal scores into a final, sorted recommendations list -
    thin loop wrapper around _score_single_recommendation() (one symbol at a time).
    """
    recommendations = [_score_single_recommendation(sym, r) for sym, r in phase1_results.items()]
    recommendations.sort(key=lambda x: x.get('combined_score', 0), reverse=True)
    return recommendations


# Giới hạn số mã quét cho từng sàn (cân bằng giữa chất lượng và tốc độ)
_EXCHANGE_LIMITS = {'VN30': 30, 'HOSE': 25, 'HNX': 15, 'UPCOM': 12}
# Fallback cứng nếu API listing lỗi
_EXCHANGE_FALLBACK = {
    'VN30':  ['VCB','VHM','FPT','HPG','MSN','GAS','MBB','VIC','TCB','ACB',
              'SSI','VPB','HDB','STB','NVL','PDR','VRE','BCM','SAB','PLX',
              'BID','CTG','VNM','DHG','REE','GMD','HAG','DGC','KDH','VHC'],
    'HOSE':  ['VCB','VHM','FPT','HPG','VIC','MBB','TCB','ACB','SSI','VPB',
              'HDB','STB','GAS','MSN','NVL','PDR','VRE','SAB','PLX','BID',
              'CTG','VNM','DHG','REE','GMD','KDH'],
    'HNX':   ['SHB','PVS','CEO','VCS','TNG','SHN','HUT','PHN','VGC','DBC',
              'IDC','PLC','BVH','HHC'],
    'UPCOM': ['VGT','SAN','ALT','MEC','HTP','VEA','ACV','BSR','OIL','MCH','MST','QNS'],
}


def _top_picks(recommendations: list, n: int = 12) -> list:
    """
    Professional multi-factor quantitative ranking for top daily picks.

    ═══════════════════════════════════════════════════════════════
    FACTOR MODEL  (inspired by institutional quant research)
    ═══════════════════════════════════════════════════════════════

    A. DIRECTIONAL MOMENTUM  (weight: private config)
       ─ combined_score: tổng hợp News + Long-term + Flow + Supertrend + Sector Wave (-80→+80)
         được normalize về 0-100
       ─ Price momentum bonus: 5d & 1d thay đổi giá
           • Uptrend confirmed (5d↑ & 1d↑)    → +12 pts (trend continuation)
           • Pullback in uptrend (5d↑, 1d↓)   → +7 pts  (buy-the-dip)
           • Downtrend (5d↓ & 1d↓)            → −12 pts
       ─ Nguồn thực chiến: dual-timeframe momentum là predictor mạnh nhất
         trong Factor Investing (Jegadeesh & Titman 1993, updated 2020s Vietnam)

    B. RISK/REWARD QUALITY  (weight: private config)
       ─ R/R = (target − entry) / (entry − stop_loss)
           • R/R ≥ 3.0 → excellent (100 pts)   [chuẩn quỹ HF]
           • R/R = 2.0 → good      (~67 pts)   [chuẩn retail pro]
           • R/R = 1.0 → minimum   (~33 pts)
           • R/R < 1.0 → poor      (<33 pts)
       ─ Penalty nếu SL quá rộng (>8% từ giá hiện tại) — bảo vệ vốn

    C. SIGNAL CONVICTION  (weight: private config)
       ─ Module consensus ratio: modules_agree / modules_count
         (nhiều module đồng thuận = tín hiệu đáng tin cậy hơn)
       ─ Signal tier: MUA MẠNH > MUA > GIỮ > BÁN > BÁN MẠNH
       ─ Supertrend confidence bonus khi confidence_score > 60%
       ─ Overall confidence từ engine

    D. TREND & SUPERTREND ALIGNMENT  (weight: private config)
       ─ Kiểm tra trend (suy ra từ vùng Supertrend) có khớp với signal không (trend-following)
       ─ predicted_change dương (suy ra từ take_profit của Supertrend) = xác nhận thêm
       ─ Tăng điểm khi cả trend VÀ predicted_change cùng chiều signal

    E. RISK-ADJUSTED PROFIT  (weight: private config)
       ─ profit_potential capped tại 12% (lọc nhiễu từ mã nhỏ thanh khoản thấp)
       ─ normalize về 0-100

    ─── OUTPUT ───────────────────────────────────────────────────
    • LUÔN trả đúng n mã (hoặc tất cả nếu data < n)
    • BÁN MẠNH bị loại trước khi xếp hạng
    • BÁN thông thường bị penalty × 0.35 (không loại — thị trường
      giảm toàn diện vẫn cần chọn mã tốt tương đối)
    """
    # Signal tiers (0-4 scale)
    SIGNAL_TIER = {'MUA MẠNH': 4, 'MUA': 3, 'GIỬ': 2, 'GIỮ': 2, 'BÁN': 1, 'BÁN MẠNH': 0}

    scored = []
    for r in recommendations:
        sig  = r.get('signal', 'GIỮ')
        # Loại BÁN MẠNH — không nên xuất hiện trong khuyến nghị mua
        if sig == 'BÁN MẠNH':
            continue

        combined     = float(r.get('combined_score', 0))     # −80 → +80
        confidence   = float(r.get('confidence', 50))        # 35 → 95
        profit_p     = float(r.get('profit_potential', 0))   # %
        predicted    = float(r.get('predicted_change', 0))   # % (Supertrend take_profit-derived)
        change_1d    = float(r.get('change_1d', 0))
        change_5d    = float(r.get('change_5d', 0))
        modules_agree = int(r.get('modules_agree', 0))
        modules_count = int(r.get('modules_count', 1))
        entry   = float(r.get('entry_point', 0))
        target  = float(r.get('target_price', 0))
        sl      = float(r.get('stop_loss', 0))
        trend   = str(r.get('trend', ''))
        st_data = (r.get('modules') or {}).get('supertrend') or {}

        # ── A. DIRECTIONAL MOMENTUM (0-100) ─────────────────────
        # combined_score: −80..+80 → 0..100
        mom_base = (combined + 80) / 160.0 * 100.0
        # Price momentum bonus/penalty
        if change_5d > 1.0 and change_1d > 0:
            mom_adj = +12    # uptrend confirmed
        elif change_5d > 0 and change_1d < -0.5:
            mom_adj = +7     # buy-the-dip (pullback trong uptrend)
        elif change_5d < -2.0 and change_1d < 0:
            mom_adj = -12    # downtrend
        elif change_5d < 0 and change_1d > 0.5:
            mom_adj = -3     # dead-cat bounce — cẩn thận
        else:
            mom_adj = 0
        factor_a = min(100.0, max(0.0, mom_base + mom_adj))

        # ── B. RISK/REWARD QUALITY (0-100) ───────────────────────
        factor_b = 40.0  # neutral default
        if entry > 0 and target > 0 and sl > 0 and entry > sl:
            upside   = target - entry
            downside = entry - sl
            if downside > 0:
                rr = upside / downside
                # R/R 3.0 = 100 pts, linear capped
                factor_b = min(100.0, rr / 3.0 * 100.0)
                # Penalty: SL quá rộng (>8%) = rủi ro vốn cao
                sl_pct = downside / entry * 100
                if sl_pct > 8:
                    factor_b *= max(0.5, 1 - (sl_pct - 8) / 20)
        factor_b = float(factor_b)

        # ── C. SIGNAL CONVICTION (0-100) ─────────────────────────
        consensus_ratio = modules_agree / max(modules_count, 1)  # 0-1
        tier_normalized = SIGNAL_TIER.get(sig, 2) / 4.0          # 0-1
        conf_normalized = confidence / 100.0                      # 0-1
        # Supertrend confidence bonus (thay ML confidence bonus)
        st_conf_raw = float(st_data.get('confidence', 0))
        st_conf_bonus = 10.0 if st_conf_raw >= 70 else (5.0 if st_conf_raw >= 55 else 0.0)
        factor_c = (consensus_ratio * 35
                    + tier_normalized * 35
                    + conf_normalized * 20
                    + st_conf_bonus / 100 * 10)
        factor_c = min(100.0, max(0.0, factor_c * 100 / 90.0))  # re-scale

        # ── D. TREND & SUPERTREND ALIGNMENT (0-100) ──────────────
        is_bullish_sig = 'MUA' in sig
        is_bearish_sig = 'BÁN' in sig
        trend_up = 'TĂNG' in trend or 'UP' in trend.upper()
        trend_dn = 'GIẢM' in trend or 'DOWN' in trend.upper()

        factor_d = 50.0  # baseline
        if trend_up and is_bullish_sig:
            factor_d += 30.0   # trend & signal aligned — strongest setup
        elif trend_dn and is_bearish_sig:
            factor_d += 10.0   # aligned but bear
        elif trend_up and is_bearish_sig:
            factor_d -= 20.0   # divergence = risky
        # Predicted change (Supertrend take_profit-derived)
        if predicted > 1.5 and is_bullish_sig:
            factor_d += min(20.0, predicted * 3)
        elif predicted > 0.5:
            factor_d += 5.0
        factor_d = min(100.0, max(0.0, factor_d))

        # ── E. RISK-ADJUSTED PROFIT (0-100) ──────────────────────
        # Cap at 12% to filter illiquid noise (small-cap outliers)
        pp_capped = min(max(profit_p, 0.0), 12.0)
        factor_e  = pp_capped / 12.0 * 100.0

        # ── COMPOSITE SCORE ───────────────────────────────────────
        _tq = _private_weights('trade_quality', ('a', 'b', 'c', 'd', 'e'))
        composite = (
            factor_a * _tq['a'] +
            factor_b * _tq['b'] +
            factor_c * _tq['c'] +
            factor_d * _tq['d'] +
            factor_e * _tq['e']
        )

        # Penalty nhẹ cho BÁN (vẫn giữ lại, chỉ hạ điểm)
        if sig == 'BÁN':
            composite *= 0.35

        # Lưu breakdown để debug/display nếu cần
        r['_pick_score'] = round(composite, 2)
        r['_pick_factors'] = {
            'momentum': round(factor_a, 1),
            'risk_reward': round(factor_b, 1),
            'conviction': round(factor_c, 1),
            'trend_ml': round(factor_d, 1),
            'profit': round(factor_e, 1),
        }

        scored.append((composite, r))

    # Sort descending by composite score
    scored.sort(key=lambda x: x[0], reverse=True)
    result = [r for _, r in scored[:n]]

    # Safety net: nếu không đủ n (do filter), lấy thêm từ gốc
    if len(result) < min(n, len(recommendations)):
        picked_ids = {id(r) for r in result}
        extras = [r for r in recommendations if id(r) not in picked_ids]
        result += extras[:n - len(result)]

    return result[:n]


def _get_exchange_symbols(exchange: str) -> list:
    """Lấy danh sách mã top theo sàn từ API listing thực tế.
    
    Ưu tiên: 1) API listing thực tế  2) Lọc qua TOP_STOCKS  3) Fallback cứng.
    Kết quả được giới hạn theo _EXCHANGE_LIMITS để đảm bảo tốc độ.
    """
    limit = _EXCHANGE_LIMITS.get(exchange, 25)
    try:
        if exchange == 'VN30':
            # index chính xác từ API
            syms = data_loader.get_symbols_by_group('VN30')
            if syms and len(syms) >= 10:
                print(f"[Listing] VN30: {len(syms)} ma tu API group")
                return list(syms)[:limit]
            # fallback: lấy HOSE rồi lọc
            df = data_loader.get_symbols_by_exchange('HOSE')
        else:
            df = data_loader.get_symbols_by_exchange(exchange)

        if df is not None and len(df) > 0:
            tick_col = 'ticker' if 'ticker' in df.columns else ('symbol' if 'symbol' in df.columns else df.columns[0])
            all_tickers = list(df[tick_col].dropna().astype(str))
            # Ưu tiên mã có trong TOP_STOCKS (đã được kiểm chứng thanh khoản tốt)
            top_set = set(data_loader.TOP_STOCKS)
            priority = [s for s in all_tickers if s in top_set]
            rest     = [s for s in all_tickers if s not in top_set]
            combined = priority + rest
            print(f"[Listing] {exchange}: {len(all_tickers)} tong, {len(priority)} trong TOP_STOCKS, lay {limit}")
            return combined[:limit]
    except Exception as e:
        print(f"[Listing] Loi lay {exchange}: {e}")

    # fallback cứng
    return _EXCHANGE_FALLBACK.get(exchange, _EXCHANGE_FALLBACK['VN30'])[:limit]


# === Shared signal-computation helpers (News/Long-term/Flow) ===
# Module-level (not nested) so both the batch pipeline (_build_recommendations/
# _fast_recommendations) AND the single-symbol unified signal (get_unified_signal,
# used by /api/analyze and Portfolio) compute News/Long-term/Flow the exact same
# way - one source of truth for what "MUA MẠNH"/"GIỮ"/etc. means anywhere in the app.

def _fetch_market_news(hours: int = 720, ai_max: int = 60):
    default_sites = (
        "nhandan,tienphong,vietnamnet,dantri,vnexpress,baodautu,"
        "thoibaotaichinhvietnam,thanhnien,tuoitre,nld,plo,ktsg,"
        "vneconomy,dddn,ncdt,petrotimes,znews,cafebiz,vietstock,"
        "24h,nguoiquansat"
    )
    sites = [s.strip().lower() for s in default_sites.split(',') if s.strip()]
    cache_key = ('market_news_v1', int(hours), bool(CHATGPT_AVAILABLE), bool(NEWS_AI_ENABLED), int(ai_max))
    cached_payload = _news_cache_get(cache_key)
    if cached_payload is not None:
        return cached_payload

    result = fetch_latest_rss(
        sites=sites,
        limit_per_site=8,
        max_total=140,
        stock_only=True,
        max_age_hours=int(hours),
        include_macro=True,
    )
    articles = list(result.articles or [])
    if CHATGPT_AVAILABLE and NEWS_AI_ENABLED and articles:
        try:
            articles = prefilter_for_ai(articles)
            articles = sentiment_analyzer.classify_news_impacts(articles, max_items=int(ai_max))
        except Exception:
            pass

    payload = {'available': bool(result.available), 'message': str(result.message), 'articles': articles}
    _news_cache_set(cache_key, payload, ttl_seconds=300)
    return payload


def _parse_pub_dt(article: dict):
    try:
        s = str(article.get('publish_time') or '')
        if s.endswith('Z'):
            s = s[:-1] + '+00:00'
        return datetime.fromisoformat(s)
    except Exception:
        return None


def _news_signal_for_symbol(symbol: str, market_articles: list) -> dict:
    import math

    now = datetime.now()
    meta = _get_company_meta(symbol)
    symbol_industry = str(meta.get('industry') or '').strip()

    # Direct match: ticker or alias
    rel = [a for a in (market_articles or []) if isinstance(a, dict) and match_symbol(symbol, a)]
    industry_rel = []

    def _guess_article_industry(a: dict) -> str:
        try:
            raw = a.get('industry') or a.get('ai_industry') or ''
            raw = str(raw or '').strip()
        except Exception:
            raw = ''
        if raw:
            return _normalize_industry_label(raw)

        # Best-effort fallback based on article text.
        try:
            t = str(a.get('title') or '')
            d = str(a.get('short_description') or a.get('summary') or '')
            c = str(a.get('content') or '')
            txt = _normalize_text_for_match(f"{t} {d} {c}")
        except Exception:
            txt = ''
        if not txt:
            return ''

        if any(k in txt for k in ("ngan hang", "bank", "lai suat", "tin dung")):
            return "Ngân hàng"
        if any(k in txt for k in ("chung khoan", "ctck", "moi gioi", "margin")):
            return "Chứng khoán"
        if any(k in txt for k in ("bat dong san", "bds", "can ho", "du an")):
            return "Bất động sản"
        if any(k in txt for k in ("thep", "steel", "ton", "hoa phat", "hoa sen")):
            return "Thép"
        if any(k in txt for k in ("dau", "khi", "oil", "gas", "xang")):
            return "Dầu khí"
        if any(k in txt for k in ("nang luong", "dien", "power", "energy")):
            return "Điện - Năng lượng"
        if any(k in txt for k in ("ban le", "retail")):
            return "Bán lẻ"
        if any(k in txt for k in ("cong nghe", "phan mem", "software", "it")):
            return "Công nghệ"
        return ''

    # Industry match (downweighted) only when there is no direct match.
    if (not rel) and symbol_industry:
        for a in (market_articles or []):
            if not isinstance(a, dict):
                continue
            ai = _guess_article_industry(a)
            if ai and ai == symbol_industry:
                industry_rel.append(a)

    match_mode = "direct" if rel else ("industry" if industry_rel else "")
    industry_weight = news_score.INDUSTRY_MATCH_WEIGHT

    # Only score symbol-specific news. Market-wide headlines can be shown separately but should
    # not distort per-symbol combined_score.
    if not rel and not industry_rel:
        market_top = []
        for a in list(market_articles or [])[:3]:
            if not isinstance(a, dict) or not a.get('title'):
                continue
            market_top.append({
                'title': str(a.get('title'))[:160],
                'source': str(a.get('source') or '')[:30],
            })
        return {
            'score': 0.0,
            'short_score': 0.0,
            'long_score': 0.0,
            'label': 'TRUNG LẬP',
            'news_count': 0,
            'direct_news_count': 0,
            'industry_count': 0,
            'industry': symbol_industry,
            'match_mode': '',
            'top_news': [],
            'market_top_news': market_top,
            'source': 'vnstock_news',
            'ai': bool(CHATGPT_AVAILABLE and NEWS_AI_ENABLED),
        }

    base = rel if rel else industry_rel
    base_mult = 1.0 if rel else industry_weight

    def _infer_direction_strength(article: dict) -> tuple[str, str, float]:
        """Keyword fallback for non-AI articles (lexicon in scoring.news_score)."""
        return news_score.infer_direction_strength(
            str(article.get('title') or ''),
            str(article.get('short_description') or article.get('summary') or ''),
        )

    score_sum = 0.0
    short_sum = 0.0
    long_sum = 0.0
    top = []

    for a in base[:news_score.MAX_ARTICLES]:
        direction = str(a.get('ai_direction') or '').strip() or None
        strength = str(a.get('ai_strength') or '').strip() or None
        conf = a.get('ai_confidence')
        try:
            conf = float(conf) if conf is not None else None
        except Exception:
            conf = None

        if not direction or direction == 'unclear':
            direction, strength, conf_guess = _infer_direction_strength(a)
            if conf is None:
                conf = conf_guess
        else:
            direction = str(direction)
            strength = str(strength or 'low')
            conf = float(conf if conf is not None else 0.35)

        pub = _parse_pub_dt(a)
        age_h = 48.0
        if pub is not None:
            try:
                age_h = max(0.0, (now - pub).total_seconds() / 3600.0)
            except Exception:
                age_h = 48.0
        item = news_score.article_contribution(direction, strength, conf, age_h, base_mult)

        score_sum += item
        if age_h <= 72:
            short_sum += item
        else:
            long_sum += item

        if a.get('title'):
            top.append({
                'title': str(a.get('title'))[:160],
                'source': str(a.get('source') or '')[:30],
                'ai_reason': str(a.get('ai_reason') or '')[:180],
                'ai_direction': direction,
                'ai_strength': strength,
                'ai_horizon': str(a.get('ai_horizon') or ''),
            })

    score = news_score.squash(score_sum, 6.0)
    short_score = news_score.squash(short_sum, 7.0)
    long_score = news_score.squash(long_sum, 5.0)
    label = news_score.label(score)

    return {
        'score': round(score, 1),
        'short_score': round(short_score, 1),
        'long_score': round(long_score, 1),
        'label': label,
        # NOTE: `news_count` reflects evidence count used for scoring.
        # Keep `direct_news_count` for transparency.
        'news_count': int(len(rel) if rel else len(industry_rel)),
        'direct_news_count': int(len(rel)),
        'industry_count': int(len(industry_rel)) if (not rel) else 0,
        'industry': symbol_industry,
        'match_mode': match_mode,
        'top_news': top[:3],
        'source': 'vnstock_news',
        'ai': bool(CHATGPT_AVAILABLE and NEWS_AI_ENABLED),
    }


def _long_term_signal(symbol: str) -> dict:
    """Long-term trend module (weekly bars, ~6 years) - formula in scoring.unified_score."""
    try:
        dfw = data_loader.get_stock_history(symbol, days=365 * 6, interval='1W')
        if dfw is None or len(dfw) < 40:
            return {}
        close = pd.to_numeric(dfw['close'], errors='coerce').dropna()
        result = unified_score.long_term_score(close.tolist())
        if result:
            result.update({'years': 6, 'interval': '1W'})
        return result
    except Exception:
        return {}


def _flow_signal(symbol: str) -> dict:
    try:
        flow = data_loader.get_foreign_and_prop_flow(symbol, days=90)
        if not flow:
            return {}
        foreign = flow.get('foreign') or {}
        prop = flow.get('prop') or {}
        # Combine foreign and prop flow (weights in private config)
        fs = float(foreign.get('score', 0) or 0)
        ps = float(prop.get('score', 0) or 0)
        _fw = _private_weights('flow', ('foreign', 'prop'))
        score = _fw['foreign'] * fs + _fw['prop'] * ps
        label = 'TRUNG LẬP'
        if score >= 20:
            label = 'MUA RÒNG'
        elif score <= -20:
            label = 'BÁN RÒNG'
        return {
            'score': round(float(score), 1),
            'label': label,
            'foreign': foreign,
            'prop': prop,
        }
    except Exception:
        return {}


def get_unified_signal(symbol: str, df=None) -> dict:
    """Tín hiệu MUA/GIỮ/BÁN thống nhất cho MỘT mã - dùng CHUNG công thức
    5 module (News, Long-term, Flow, Supertrend, Sector Wave; trong so bao mat)
    với "Khuyến Nghị Hôm Nay" (_score_single_recommendation), để /api/analyze
    và Portfolio không hiển thị tín hiệu khác với card khuyến nghị cho cùng 1 mã.

    Trả về None nếu không đủ dữ liệu giá. `df` có thể truyền sẵn (vd. từ
    /api/analyze đã fetch) để tránh gọi lại data_loader.
    """
    from engines.supertrend_engine import get_zone_analysis
    from engines.sector_wave_engine import get_sector_wave

    symbol = (symbol or '').upper().strip()
    if not symbol:
        return None

    if df is None:
        df = data_loader.get_stock_history(symbol, days=365)
    if df is None or len(df) < 50:
        return None

    current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
    change_1d = round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0
    change_5d = round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0

    st_result = None
    try:
        st_result = get_zone_analysis(symbol, df)
    except Exception as e:
        print(f"⚠️ [unified_signal] Supertrend error {symbol}: {e}")

    sector_sig = None
    try:
        sector_sig = get_sector_wave(symbol=symbol)
    except Exception as e:
        print(f"⚠️ [unified_signal] Sector wave error {symbol}: {e}")

    # Same params as _build_recommendations's own call -> shares its 5-minute
    # cache entry, so this rarely triggers a fresh market-wide RSS fetch.
    try:
        market_news = _fetch_market_news(hours=720, ai_max=60)
        market_articles = list((market_news or {}).get('articles') or [])
        news_sig = _news_signal_for_symbol(symbol, market_articles)
    except Exception as e:
        print(f"⚠️ [unified_signal] News error {symbol}: {e}")
        news_sig = {}

    lt_sig = _long_term_signal(symbol)
    flow_sig = _flow_signal(symbol)

    r = {
        'symbol': symbol,
        'df': df,
        '_supertrend': st_result,
        '_sector_wave': sector_sig,
        '_news_signal': news_sig,
        '_long_term': lt_sig,
        '_flow': flow_sig,
        'current_price': current_price,
        'change_1d': change_1d,
        'change_5d': change_5d,
    }
    return _score_single_recommendation(symbol, r)


def _build_recommendations(exchange: str):
    """Nội bộ: chạy full analysis (Supertrend+News+Long-term+Flow+Sector Wave) và lưu
    vào cache. Thường được gọi từ background thread, KHÔNG block HTTP request."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from engines.supertrend_engine import get_zone_analysis
    from engines.sector_wave_engine import get_sector_wave

    cache_key = f"recommendations_{exchange}"
    print(f"\n[BG] {'='*55}")
    print(f"[BG] Background rebuild for {exchange}")
    print(f"[BG] {'='*55}")

    symbols = _get_exchange_symbols(exchange)
    print(f"[BG] {exchange}: phan tich {len(symbols)} ma -> {symbols[:8]}{'...' if len(symbols)>8 else ''}")

    def analyze_supertrend(symbol):
        try:
            df = data_loader.get_stock_history(symbol, days=365)
            if df is None or len(df) < 50:
                return None
            current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
            st_result = None
            try:
                st_result = get_zone_analysis(symbol, df)
            except Exception as e:
                print(f"[BG] Supertrend error {symbol}: {e}")
            change_1d = round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0
            change_5d = round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0
            return {'symbol': symbol, 'df': df, '_supertrend': st_result, 'current_price': current_price, 'change_1d': change_1d, 'change_5d': change_5d}
        except Exception as e:
            print(f"[BG] Supertrend error {symbol}: {e}")
            return None

    phase1_results = {}
    n_workers = min(10, max(5, len(symbols) // 3))
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        futures = {executor.submit(analyze_supertrend, s): s for s in symbols}
        for future in as_completed(futures):
            sym = futures[future]
            try:
                r = future.result(timeout=30)
                if r:
                    phase1_results[sym] = r
            except Exception as e:
                print(f"[BG] {sym}: {e}")

    if not phase1_results:
        print(f"[BG] No phase1 results for {exchange}, aborting")
        _bg_refresh_running.discard(exchange)
        return

    sector_wave_results = {}
    def analyze_sector_wave(symbol):
        try:
            return get_sector_wave(symbol=symbol)
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=6) as executor:
        sw_futures = {executor.submit(analyze_sector_wave, sym): sym for sym in phase1_results.keys()}
        for future in as_completed(sw_futures):
            sym = sw_futures[future]
            try:
                sw_r = future.result(timeout=20)
                if sw_r:
                    sector_wave_results[sym] = sw_r
                    phase1_results[sym]['_sector_wave'] = sw_r
            except Exception:
                pass

    # News/Long-term/Flow signals computed via module-level helpers above.

    market_news = _fetch_market_news(hours=720, ai_max=60)
    market_articles = list((market_news or {}).get('articles') or [])

    # Compute signals in parallel (IO heavy)
    long_term_by_symbol = {}
    flow_by_symbol = {}
    news_by_symbol = {}

    with ThreadPoolExecutor(max_workers=6) as executor:
        lt_futs = {executor.submit(_long_term_signal, s): s for s in phase1_results.keys()}
        fl_futs = {executor.submit(_flow_signal, s): s for s in phase1_results.keys()}
        nw_futs = {executor.submit(_news_signal_for_symbol, s, market_articles): s for s in phase1_results.keys()}

        for fut in as_completed({**lt_futs, **fl_futs, **nw_futs}):
            pass
        for fut, sym in lt_futs.items():
            try:
                long_term_by_symbol[sym] = fut.result(timeout=20)
            except Exception:
                long_term_by_symbol[sym] = {}
        for fut, sym in fl_futs.items():
            try:
                flow_by_symbol[sym] = fut.result(timeout=20)
            except Exception:
                flow_by_symbol[sym] = {}
        for fut, sym in nw_futs.items():
            try:
                news_by_symbol[sym] = fut.result(timeout=20)
            except Exception:
                news_by_symbol[sym] = {}

    # Attach signals into phase1_results so _combine_scores can pick them up without signature change.
    for sym, r in phase1_results.items():
        try:
            r['_news_signal'] = news_by_symbol.get(sym) or {}
            r['_long_term'] = long_term_by_symbol.get(sym) or {}
            r['_flow'] = flow_by_symbol.get(sym) or {}
        except Exception:
            pass

    recommendations = _combine_scores(phase1_results)
    top = _top_picks(recommendations)
    result_data = {
        'exchange': exchange,
        'total_analyzed': len(recommendations),
        'buy':  top,
        'top_picks': top,
        'sell': [r for r in recommendations if 'BÁN' in r.get('signal', '')],
        'hold': [r for r in recommendations if r.get('signal', '') == 'GIỮ'],
        'all':  recommendations,
        'cached': False,
        'generated_at': datetime.now().isoformat(),
        'modules': {'supertrend': True, 'sector_wave': bool(sector_wave_results)}
    }
    _cache['recommendations'][cache_key] = (result_data, datetime.now())
    _bg_refresh_running.discard(exchange)
    print(f"[BG] ✅ Cache updated for {exchange} ({len(recommendations)} stocks)")


def _fast_recommendations(exchange: str) -> dict:
    """Đường nhanh: Supertrend + Sector Wave (không News AI classification đầy đủ).
    Dùng khi user chưa có cache nào cả — trả nhanh trong vài giây."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from engines.supertrend_engine import get_zone_analysis
    from engines.sector_wave_engine import get_sector_wave

    all_symbols = _get_exchange_symbols(exchange)
    try:
        fast_limit = int(os.environ.get('FAST_MODE_LIMIT', '12'))
    except Exception:
        fast_limit = 12
    fast_limit = max(6, min(15, fast_limit))
    symbols = list(all_symbols)[:fast_limit]
    print(f"[FAST] Supertrend+SectorWave cho {exchange}: dùng {len(symbols)}/{len(all_symbols)} mã (FAST_MODE_LIMIT={fast_limit})")

    def analyze_fast(symbol):
        try:
            df = data_loader.get_stock_history(symbol, days=365)
            if df is None or len(df) < 50:
                return None
            current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
            st_result = None
            try:
                st_result = get_zone_analysis(symbol, df)
            except Exception as e:
                print(f"[FAST] Supertrend error {symbol}: {e}")
            change_1d = round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0
            change_5d = round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0
            return {'symbol': symbol, 'df': df, '_supertrend': st_result, 'current_price': current_price, 'change_1d': change_1d, 'change_5d': change_5d}
        except Exception as e:
            print(f"[FAST] error {symbol}: {e}")
            return None

    phase1_results = {}
    n_workers = min(10, max(6, len(symbols) // 3))
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        futures = {executor.submit(analyze_fast, s): s for s in symbols}
        for future in as_completed(futures):
            sym = futures[future]
            try:
                r = future.result(timeout=25)
                if r:
                    phase1_results[sym] = r
            except Exception:
                pass

    sector_wave_results = {}
    def get_sw(symbol):
        try:
            return get_sector_wave(symbol=symbol)
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=6) as executor:
        sw_futures = {executor.submit(get_sw, sym): sym for sym in phase1_results.keys()}
        for future in as_completed(sw_futures):
            sym = sw_futures[future]
            try:
                sw_r = future.result(timeout=15)
                if sw_r:
                    sector_wave_results[sym] = sw_r
                    phase1_results[sym]['_sector_wave'] = sw_r
            except Exception:
                pass

    # Minimal signals in fast mode: still include market news + long-term + flow,
    # but keep it bounded for latency.
    try:
        market_news = fetch_latest_rss(
            sites=[
                # Prefer sources with good RSS availability; keep list broad like 24h-style aggregation.
                'vnexpress', 'vietstock', 'vneconomy', 'dantri', 'vietnamnet',
                'nguoiquansat', 'cafebiz', 'znews', '24h',
                'tuoitre', 'thanhnien', 'nld', 'plo',
                'nhandan', 'tienphong', 'thoibaotaichinhvietnam', 'petrotimes'
            ],
            limit_per_site=4,
            max_total=80,
            stock_only=True,
            max_age_hours=72,
            include_macro=True,
        )
        fast_articles = list(market_news.articles or [])
        if CHATGPT_AVAILABLE and NEWS_AI_ENABLED and fast_articles:
            fast_articles = prefilter_for_ai(fast_articles)
            fast_articles = sentiment_analyzer.classify_news_impacts(fast_articles, max_items=24)
    except Exception:
        fast_articles = []

    def _parse_pub_dt_fast(article: dict):
        try:
            s = str(article.get('publish_time') or '')
            if s.endswith('Z'):
                s = s[:-1] + '+00:00'
            return datetime.fromisoformat(s)
        except Exception:
            return None

    def _symbol_match_fast(symbol: str, article: dict) -> bool:
        """Delegates to company_meta_service.match_symbol (canonical implementation)."""
        return match_symbol(symbol, article)

    def _infer_direction_strength_fast(article: dict) -> tuple[str, str, float]:
        """Keyword fallback for non-AI articles (lexicon in scoring.news_score)."""
        return news_score.infer_direction_strength(
            str(article.get('title') or ''),
            str(article.get('short_description') or article.get('summary') or ''),
        )

    def _news_signal_fast(symbol: str, articles: list) -> dict:
        import math
        now = datetime.now()

        meta = _get_company_meta(symbol)
        symbol_industry = str(meta.get('industry') or '').strip()

        rel = [a for a in (articles or []) if isinstance(a, dict) and _symbol_match_fast(symbol, a)]
        industry_rel = []

        def _guess_article_industry_fast(a: dict) -> str:
            try:
                raw = a.get('industry') or a.get('ai_industry') or ''
                raw = str(raw or '').strip()
            except Exception:
                raw = ''
            if raw:
                return _normalize_industry_label(raw)

            try:
                t = str(a.get('title') or '')
                d = str(a.get('short_description') or a.get('summary') or '')
                c = str(a.get('content') or '')
                txt = _normalize_text_for_match(f"{t} {d} {c}")
            except Exception:
                txt = ''
            if not txt:
                return ''

            if any(k in txt for k in ("ngan hang", "bank", "lai suat", "tin dung")):
                return "Ngân hàng"
            if any(k in txt for k in ("chung khoan", "ctck", "moi gioi", "margin")):
                return "Chứng khoán"
            if any(k in txt for k in ("bat dong san", "bds", "can ho", "du an")):
                return "Bất động sản"
            if any(k in txt for k in ("thep", "steel", "ton", "hoa phat", "hoa sen")):
                return "Thép"
            if any(k in txt for k in ("dau", "khi", "oil", "gas", "xang")):
                return "Dầu khí"
            if any(k in txt for k in ("nang luong", "dien", "power", "energy")):
                return "Điện - Năng lượng"
            if any(k in txt for k in ("ban le", "retail")):
                return "Bán lẻ"
            if any(k in txt for k in ("cong nghe", "phan mem", "software", "it")):
                return "Công nghệ"
            return ''

        if (not rel) and symbol_industry:
            for a in (articles or []):
                if not isinstance(a, dict):
                    continue
                ai = _guess_article_industry_fast(a)
                if ai and ai == symbol_industry:
                    industry_rel.append(a)

        match_mode = "direct" if rel else ("industry" if industry_rel else "")
        industry_weight = news_score.INDUSTRY_MATCH_WEIGHT

        if not rel and not industry_rel:
            market_top = []
            for a in list(articles or [])[:3]:
                if not isinstance(a, dict) or not a.get('title'):
                    continue
                market_top.append({
                    'title': str(a.get('title'))[:160],
                    'source': str(a.get('source') or '')[:30],
                })
            return {
                'score': 0.0,
                'short_score': 0.0,
                'long_score': 0.0,
                'label': 'TRUNG LẬP',
                'news_count': 0,
                'direct_news_count': 0,
                'industry_count': 0,
                'industry': symbol_industry,
                'match_mode': '',
                'top_news': [],
                'market_top_news': market_top,
                'source': 'vnstock_news',
                'ai': bool(CHATGPT_AVAILABLE and NEWS_AI_ENABLED),
            }

        base = rel if rel else industry_rel
        base_mult = 1.0 if rel else industry_weight

        score_sum = 0.0
        short_sum = 0.0
        long_sum = 0.0
        top = []

        for a in base[:news_score.MAX_ARTICLES]:
            direction = str(a.get('ai_direction') or '').strip() or None
            strength = str(a.get('ai_strength') or '').strip() or None
            conf = a.get('ai_confidence')
            try:
                conf = float(conf) if conf is not None else None
            except Exception:
                conf = None

            if not direction or direction == 'unclear':
                direction, strength, conf_guess = _infer_direction_strength_fast(a)
                if conf is None:
                    conf = conf_guess
            else:
                direction = str(direction)
                strength = str(strength or 'low')
                conf = float(conf if conf is not None else 0.35)

            pub = _parse_pub_dt_fast(a)
            age_h = 48.0
            if pub is not None:
                try:
                    age_h = max(0.0, (now - pub).total_seconds() / 3600.0)
                except Exception:
                    age_h = 48.0
            item = news_score.article_contribution(direction, strength, conf, age_h, base_mult)

            score_sum += item
            if age_h <= 72:
                short_sum += item
            else:
                long_sum += item

            if a.get('title'):
                top.append({
                    'title': str(a.get('title'))[:160],
                    'source': str(a.get('source') or '')[:30],
                    'ai_reason': str(a.get('ai_reason') or '')[:180],
                    'ai_direction': direction,
                    'ai_strength': strength,
                    'ai_horizon': str(a.get('ai_horizon') or ''),
                })

        score = news_score.squash(score_sum, 6.0)
        short_score = news_score.squash(short_sum, 7.0)
        long_score = news_score.squash(long_sum, 5.0)
        label = news_score.label(score)

        return {
            'score': round(score, 1),
            'short_score': round(short_score, 1),
            'long_score': round(long_score, 1),
            'label': label,
            'news_count': int(len(rel) if rel else len(industry_rel)),
            'direct_news_count': int(len(rel)),
            'industry_count': int(len(industry_rel)) if (not rel) else 0,
            'industry': symbol_industry,
            'match_mode': match_mode,
            'top_news': top[:3],
            'source': 'vnstock_news',
            'ai': bool(CHATGPT_AVAILABLE and NEWS_AI_ENABLED),
        }

    for sym, r in phase1_results.items():
        try:
            r['_news_signal'] = _news_signal_fast(sym, fast_articles)

            r['_long_term'] = {}
            dfw = data_loader.get_stock_history(sym, days=365 * 4, interval='1W')
            if dfw is not None and len(dfw) >= 40:
                close = pd.to_numeric(dfw['close'], errors='coerce').dropna()
                if len(close) >= 40:
                    import math
                    last = float(close.iloc[-1])
                    first_4y = float(close.iloc[0])
                    first_52w = float(close.iloc[-52]) if len(close) >= 52 else first_4y
                    ret_4y = (last / first_4y - 1.0) if first_4y > 0 else 0.0
                    ret_52w = (last / first_52w - 1.0) if first_52w > 0 else 0.0
                    sma10 = float(close.rolling(10).mean().iloc[-1])
                    sma30 = float(close.rolling(30).mean().iloc[-1])
                    ma_gap = (sma10 / sma30 - 1.0) if sma30 else 0.0
                    score_raw = 0.0
                    score_raw += 0.55 * math.tanh(ret_4y * 1.2)
                    score_raw += 0.30 * math.tanh(ret_52w * 1.8)
                    score_raw += 0.15 * math.tanh(ma_gap * 10.0)
                    score = 80.0 * math.tanh(score_raw * 1.35)

                    label = 'ĐI NGANG'
                    if score >= 25:
                        label = 'TĂNG DÀI HẠN'
                    elif score <= -25:
                        label = 'GIẢM DÀI HẠN'

                    r['_long_term'] = {
                        'score': round(score, 1),
                        'label': label,
                        'years': 4,
                        'return_approx': round(ret_4y * 100, 1),
                        'ma': {'sma10': round(sma10, 2), 'sma30': round(sma30, 2)},
                        'interval': '1W'
                    }

            r['_flow'] = {}
            flow = data_loader.get_foreign_and_prop_flow(sym, days=60)
            if flow:
                f = flow.get('foreign') or {}
                p = flow.get('prop') or {}
                fs = float(f.get('score', 0) or 0)
                ps = float(p.get('score', 0) or 0)
                _fw = _private_weights('flow', ('foreign', 'prop'))
                score = round(_fw['foreign'] * fs + _fw['prop'] * ps, 1)
                label = 'TRUNG LẬP'
                if score >= 20:
                    label = 'MUA RÒNG'
                elif score <= -20:
                    label = 'BÁN RÒNG'
                r['_flow'] = {'score': score, 'label': label, 'foreign': f, 'prop': p}
        except Exception:
            pass

    recommendations = _combine_scores(phase1_results)
    top = _top_picks(recommendations)
    return {
        'exchange': exchange,
        'total_analyzed': len(recommendations),
        'buy':  top,
        'top_picks': top,
        'sell': [r for r in recommendations if 'BÁN' in r.get('signal', '')],
        'hold': [r for r in recommendations if r.get('signal', '') == 'GIỮ'],
        'all':  recommendations,
        'cached': False,
        'fast_mode': True,
        'generated_at': datetime.now().isoformat(),
        'modules': {'supertrend': True, 'sector_wave': bool(sector_wave_results)}
    }


@app.route('/api/recommendations/<exchange>')
def get_recommendations_by_exchange(exchange):
    """Lấy khuyến nghị theo sàn — Stale-while-revalidate.
    - Có cache: trả ngay + refresh background nếu > 1h cũ
    - Không có cache: chạy fast mode (Tech+ML+Fundamental, không Sentiment) + bắt đầu background full"""
    import threading
    
    try:
        exchange = exchange.upper()
        print(f"\n{'='*60}")
        print(f"🎯 REQUEST: GET /api/recommendations/{exchange}")
        print(f"{'='*60}")
        
        cache_key = f"recommendations_{exchange}"
        STALE_THRESHOLD = 3600  # 1 giờ → sau 1h refresh background
        
        expert_enabled = str(request.args.get('expert', '0')).strip().lower() in {'1', 'true', 'yes'}

        def _attach_expert(data: dict) -> dict:
            if not expert_enabled:
                return data
            if not CHATGPT_AVAILABLE or not sentiment_analyzer.client:
                return data

            try:
                top = list(data.get('top_picks') or data.get('buy') or [])
            except Exception:
                top = []
            if not top:
                return data

            # Cache expert summaries by (symbol, date)
            today = datetime.now().date().isoformat()
            if '_expert' not in _cache:
                _cache['_expert'] = {}
            exp_cache = _cache['_expert']

            out = []
            for item in top[:8]:
                sym = str(item.get('symbol') or '').upper().strip()
                if not sym:
                    out.append(item)
                    continue
                key = f"{today}:{sym}"
                if key in exp_cache:
                    item['expert_summary'] = exp_cache[key]
                    out.append(item)
                    continue

                mods = item.get('modules') or {}
                news = mods.get('news') or {}
                lt = mods.get('long_term') or {}
                flow = mods.get('flow') or {}
                tech = mods.get('technical') or {}
                fund = mods.get('fundamental') or {}

                prompt = f"""Bạn là chuyên gia phân tích chứng khoán Việt Nam.

Ưu tiên trọng số thông tin: NEWS cao nhất, sau đó xu hướng dài hạn, rồi dòng tiền khối ngoại/khối nội; kỹ thuật chỉ là xác nhận timing.

Mã: {sym}
Tín hiệu hệ thống: {item.get('signal')} | combined_score={item.get('combined_score')} | confidence={item.get('confidence')}%

NEWS: score={news.get('score')} label={news.get('label')} count={news.get('news_count')} top={json.dumps(news.get('top_news') or [], ensure_ascii=False)}
LONG-TERM: score={lt.get('score')} label={lt.get('label')} return%~{lt.get('return_approx')}
FLOW: score={flow.get('score')} label={flow.get('label')} foreign={json.dumps((flow.get('foreign') or {}), ensure_ascii=False)}
TECH: {json.dumps(tech, ensure_ascii=False)}
FUND: {json.dumps(fund, ensure_ascii=False)}

Yêu cầu: Viết 5-7 dòng, không emoji:
1) Luận điểm chính (nhấn mạnh news)
2) Chiến lược ngắn hạn (1-5 ngày): entry/TP/SL theo data đã có
3) Chiến lược trung hạn (1-4 tuần)
4) Chiến lược dài hạn (1-3 tháng)
5) 2 rủi ro chính cần canh"""

                try:
                    resp = sentiment_analyzer.client.chat.completions.create(
                        model=sentiment_analyzer.model,
                        messages=[
                            {"role": "system", "content": "Trả lời tiếng Việt, ngắn gọn, rõ ràng."},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.35,
                        max_tokens=280,
                    )
                    text = (resp.choices[0].message.content or '').strip()
                    exp_cache[key] = text
                    item['expert_summary'] = text
                except Exception:
                    pass
                out.append(item)

            data = dict(data)
            data['top_picks'] = out
            data['buy'] = out
            data['expert'] = {'enabled': True, 'available': True}
            return data

        if cache_key in _cache['recommendations']:
            cached_data, cached_time = _cache['recommendations'][cache_key]
            age_seconds = (datetime.now() - cached_time).total_seconds()
            print(f"✅ Cache hit for {exchange} (age: {int(age_seconds)}s) → return immediately")
            
            if age_seconds > STALE_THRESHOLD and exchange not in _bg_refresh_running:
                _bg_refresh_running.add(exchange)
                print(f"🔄 Triggering background refresh for {exchange}...")
                t = threading.Thread(target=_build_recommendations, args=(exchange,), daemon=True)
                t.start()
            
            payload = {**cached_data, 'cached': True, 'cache_age_seconds': int(age_seconds)}
            payload = _attach_expert(payload)
            return jsonify(payload)
        
        # No cache at all → run fast mode (Tech+ML+Fundamental, no Sentiment) to respond quickly
        # kick off background full analysis at the same time
        print(f"⚡ No cache → fast mode + background full analysis for {exchange}")
        if exchange not in _bg_refresh_running:
            _bg_refresh_running.add(exchange)
            t = threading.Thread(target=_build_recommendations, args=(exchange,), daemon=True)
            t.start()

        fast_data = _fast_recommendations(exchange)
        # Store fast result as temporary cache (will be overwritten by background full analysis)
        _cache['recommendations'][cache_key] = (fast_data, datetime.now() - timedelta(seconds=STALE_THRESHOLD + 1))
        fast_data = _attach_expert(fast_data)
        return jsonify(fast_data)

    except Exception as e:
        print(f"❌ Error getting recommendations for {exchange}: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500
        
@app.route('/api/exchanges')
def get_exchanges():
    """Lấy danh sách sàn và cổ phiếu theo sàn"""
    try:
        # Get all symbols
        all_symbols = data_loader.get_all_symbols()
        
        if all_symbols is None or len(all_symbols) == 0:
            # Fallback to predefined lists
            return jsonify({
                'exchanges': [
                    {'code': 'VN30', 'name': 'VN30', 'count': 30},
                    {'code': 'HOSE', 'name': 'HOSE', 'count': 200},
                    {'code': 'HNX', 'name': 'HNX', 'count': 150},
                    {'code': 'UPCOM', 'name': 'UPCOM', 'count': 800}
                ]
            })
        
        # Group by exchange
        exchanges_data = []
        
        # VN30 (special index)
        vn30_df = data_loader.get_symbols_by_exchange('VN30')
        if vn30_df is not None and not vn30_df.empty:
            vn30_symbols = vn30_df['symbol'].tolist() if 'symbol' in vn30_df.columns else []
        else:
            vn30_symbols = data_loader.VN30_SYMBOLS
        exchanges_data.append({
            'code': 'VN30',
            'name': 'VN30 Index',
            'count': len(vn30_symbols),
            'symbols': vn30_symbols[:12]  # Top 12 for recommendations
        })
        
        # HOSE
        hose_df = data_loader.get_symbols_by_exchange('HOSE')
        if hose_df is not None and not hose_df.empty:
            hose_symbols = hose_df['symbol'].tolist() if 'symbol' in hose_df.columns else []
        else:
            hose_symbols = []
        exchanges_data.append({
            'code': 'HOSE',
            'name': 'HOSE',
            'count': len(hose_symbols),
            'symbols': hose_symbols[:12]  # Top 12
        })
        
        # HNX
        hnx_df = data_loader.get_symbols_by_exchange('HNX')
        if hnx_df is not None and not hnx_df.empty:
            hnx_symbols = hnx_df['symbol'].tolist() if 'symbol' in hnx_df.columns else []
        else:
            hnx_symbols = []
        exchanges_data.append({
            'code': 'HNX',
            'name': 'HNX',
            'count': len(hnx_symbols),
            'symbols': hnx_symbols[:12]
        })
        
        # UPCOM
        upcom_df = data_loader.get_symbols_by_exchange('UPCOM')
        if upcom_df is not None and not upcom_df.empty:
            upcom_symbols = upcom_df['symbol'].tolist() if 'symbol' in upcom_df.columns else []
        else:
            upcom_symbols = []
        exchanges_data.append({
            'code': 'UPCOM',
            'name': 'UPCOM',
            'count': len(upcom_symbols),
            'symbols': upcom_symbols[:12]
        })
        
        return jsonify({'exchanges': exchanges_data})
    except Exception as e:
        print(f"Error getting exchanges: {e}")
        # Fallback
        return jsonify({
            'exchanges': [
                {'code': 'VN30', 'name': 'VN30', 'count': 30, 'symbols': data_loader.VN30_SYMBOLS[:12]},
                {'code': 'HOSE', 'name': 'HOSE', 'count': 200, 'symbols': data_loader.TOP_STOCKS[:12]},
                {'code': 'HNX', 'name': 'HNX', 'count': 150, 'symbols': []},
                {'code': 'UPCOM', 'name': 'UPCOM', 'count': 800, 'symbols': []}
            ]
        })


# Error handlers
@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'Không tìm thấy trang'}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({'error': 'Lỗi server'}), 500


# ==================== PREMIUM API ENDPOINTS ====================

@app.route('/api/stock/<symbol>/intraday')
def get_intraday(symbol):
    """Lấy dữ liệu intraday (premium)"""
    try:
        interval = request.args.get('interval', '5m')
        df = data_loader.get_intraday_data(symbol.upper(), interval)
        
        if df is not None and len(df) > 0:
            return jsonify({
                'symbol': symbol.upper(),
                'interval': interval,
                'data': df.to_dict('records'),
                'count': len(df)
            })
        else:
            return jsonify({'error': 'Không có dữ liệu intraday'}), 404
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stock/<symbol>/price-zones')
def get_price_zones(symbol):
    """Lấy vùng giá mua/bán (premium)"""
    try:
        # Lấy dữ liệu lịch sử
        df = data_loader.get_stock_history(symbol.upper(), days=100)
        
        if df is None or len(df) < 50:
            return jsonify({'error': 'Không đủ dữ liệu để phân tích'}), 404
        
        # Phân tích vùng giá
        zones = price_zones_engine.analyze_price_zones(df)
        
        # Lấy thêm price depth nếu có
        depth = data_loader.get_price_depth(symbol.upper())
        if depth:
            zones['price_depth'] = depth
        
        # Trading stats API hiện không hoạt động, bỏ qua
        # stats = data_loader.get_trading_stats(symbol.upper())
        # if stats:
        #     zones['trading_stats'] = stats
        
        return jsonify({
            'symbol': symbol.upper(),
            'timestamp': datetime.now().isoformat(),
            **zones
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stock/<symbol>/depth')
def get_depth(symbol):
    """Lấy độ sâu thị trường (premium)"""
    try:
        depth = data_loader.get_price_depth(symbol.upper())
        
        if depth and ('bid' in depth or 'ask' in depth):
            return jsonify({
                'symbol': symbol.upper(),
                'timestamp': datetime.now().isoformat(),
                'bid': depth.get('bid', []),
                'ask': depth.get('ask', [])
            })
        else:
            return jsonify({'error': 'Không có dữ liệu price depth'}), 404
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stock/<symbol>/ai-analysis')
def get_ai_analysis(symbol):
    """Đánh giá tổng quan bằng AI cho người mới"""
    try:
        # Lấy dữ liệu từ các endpoints khác
        df = data_loader.get_stock_history(symbol.upper(), days=100)
        if df is None or len(df) < 50:
            return jsonify({'error': 'Không đủ dữ liệu'}), 404
        
        zones = price_zones_engine.analyze_price_zones(df)
        depth = data_loader.get_price_depth(symbol.upper())
        
        # Build AI analysis context
        current_price = zones.get('current_price', 0)
        recommendation = zones.get('recommendation', 'HOLD')
        zone_types = [z['type'] for z in zones.get('zones', [])]
        
        # Thêm technical analysis
        tech = engine.analyze(df, symbol.upper())
        
        prompt = f"""Phân tích {symbol.upper()} (Giá: {current_price:,.0f}đ) - NGẮN GỌN:

Dữ liệu kỹ thuật: Tín hiệu={tech.signal.value}, RSI={tech.indicators.get('rsi',{}).get('value','N/A')}, Confidence={tech.confidence}%
Dự đoán thay đổi: {tech.predicted_change}%, Rủi ro: {tech.risk_level}
Vùng giá: {', '.join(zone_types[:3])}
Khuyến nghị hệ thống: {recommendation}

1. Nên MUA/BÁN/GIỮ + lý do (1 dòng)
2. Mức hỗ trợ/kháng cự quan trọng
3. Rủi ro chính (1 dòng)

Viết tối đa 80 từ, tiếng Việt, chuyên nghiệp."""
        
        # Use OpenAI (ChatGPT) instead of deprecated Gemini
        if CHATGPT_AVAILABLE and sentiment_analyzer.client:
            try:
                response = sentiment_analyzer.client.chat.completions.create(
                    model=sentiment_analyzer.model,
                    messages=[
                        {"role": "system", "content": "Bạn là chuyên gia phân tích chứng khoán Việt Nam. Trả lời ngắn gọn, súc tích, dựa trên dữ liệu."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.4,
                    max_tokens=300
                )
                analysis = response.choices[0].message.content.strip()
            except Exception as e:
                print(f"AI analysis error: {e}")
                analysis = f"""{symbol.upper()} - Giá {current_price:,.0f}đ

Khuyến nghị: {recommendation}
Tín hiệu kỹ thuật: {tech.signal.value} (Confidence: {tech.confidence}%)
RSI: {tech.indicators.get('rsi',{}).get('value','N/A')}

Xem phân tích kỹ thuật chi tiết để quyết định.
Lưu ý: Chỉ đầu tư tiền nhàn rỗi."""
        else:
            analysis = f"""{symbol.upper()} - Giá {current_price:,.0f}đ

Khuyến nghị: {recommendation}
Tín hiệu: {tech.signal.value} | RSI: {tech.indicators.get('rsi',{}).get('value','N/A')}

AI chưa sẵn sàng. Tham khảo phân tích kỹ thuật bên dưới."""
        
        return jsonify({
            'symbol': symbol.upper(),
            'timestamp': datetime.now().isoformat(),
            'analysis': analysis
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ==================== NEWS API ENDPOINTS ====================

@app.route('/api/news/finance')
def get_finance_news():
    """Lấy tin tức chứng khoán mới nhất"""
    try:
        from news_crawler import news_crawler
        
        limit = int(request.args.get('limit', 6))
        articles = news_crawler.get_finance_news(limit=limit)
        
        return jsonify({
            'success': True,
            'category': 'finance',
            'total': len(articles),
            'articles': articles
        })
    except Exception as e:
        print(f"Error fetching finance news: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e),
            'articles': []
        }), 500


@app.route('/api/news/realestate')
def get_realestate_news():
    """Lấy tin tức bất động sản mới nhất"""
    try:
        from news_crawler import news_crawler
        
        limit = int(request.args.get('limit', 6))
        articles = news_crawler.get_realestate_news(limit=limit)
        
        return jsonify({
            'success': True,
            'category': 'realestate',
            'total': len(articles),
            'articles': articles
        })
    except Exception as e:
        print(f"Error fetching realestate news: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e),
            'articles': []
        }), 500


@app.route('/api/news/all')
def get_all_news():
    """Lấy cả tin tức chứng khoán và bất động sản"""
    try:
        from news_crawler import news_crawler
        
        finance_limit = int(request.args.get('finance_limit', 6))
        realestate_limit = int(request.args.get('realestate_limit', 6))
        
        news_data = news_crawler.get_all_news(
            finance_limit=finance_limit,
            realestate_limit=realestate_limit
        )
        
        return jsonify({
            'success': True,
            'finance': news_data['finance'],
            'realestate': news_data['realestate'],
            'total': len(news_data['finance']) + len(news_data['realestate'])
        })
    except Exception as e:
        print(f"Error fetching all news: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e),
            'finance': [],
            'realestate': []
        }), 500


@app.route('/api/news/industry')
def get_news_by_industry():
    """Multi-source news feed grouped by 'nhóm ngành' (RSS via vnstock_news).

    Query params:
      - sites: comma-separated vnstock_news site_name list
      - limit_per_site: max articles per site feed (default 15)
      - max_total: overall cap after merge+dedupe (default 60)
            - hours: only include items within last N hours (default 24)
    """

    default_sites = (
        "nhandan,tienphong,vietnamnet,dantri,vnexpress,baodautu,"
        "thoibaotaichinhvietnam,thanhnien,tuoitre,nld,plo,ktsg,"
        "vneconomy,dddn,ncdt,petrotimes,znews,cafef,cafebiz,vietstock,"
        "24h,nguoiquansat"
    )
    sites_raw = request.args.get('sites', default_sites)
    sites = [s.strip().lower() for s in sites_raw.split(',') if s.strip()]

    force_refresh = bool(request.args.get('_ts'))
    cache_enabled = str(request.args.get('cache', '1')).strip().lower() not in {'0', 'false', 'no'}

    try:
        limit_per_site = int(request.args.get('limit_per_site', 8))
        max_total = int(request.args.get('max_total', 60))
        hours = int(request.args.get('hours', 24))
    except Exception:
        return jsonify({'success': False, 'error': 'Tham số không hợp lệ'}), 400

    stock_only = str(request.args.get('stock_only', '1')).strip().lower() not in {'0', 'false', 'no'}
    include_macro = str(request.args.get('include_macro', '0')).strip().lower() in {'1', 'true', 'yes'}

    ai_enabled = str(request.args.get('ai', '0')).strip().lower() in {'1', 'true', 'yes'}
    ai_filter = str(request.args.get('ai_filter', '1' if ai_enabled else '0')).strip().lower() in {'1', 'true', 'yes'}
    try:
        ai_max = int(request.args.get('ai_max', 24))
    except Exception:
        ai_max = 24
    ai_max = max(0, min(80, ai_max))

    # Cache key includes all params that affect output.
    cache_key = (
        'news_industry_v2',
        tuple(sites),
        int(limit_per_site),
        int(max_total),
        int(hours),
        bool(stock_only),
        bool(include_macro),
        bool(ai_enabled),
        bool(ai_filter),
        int(ai_max),
    )

    if cache_enabled and (not force_refresh):
        cached_payload = _news_cache_get(cache_key)
        if cached_payload is not None:
            # Keep response shape stable but refresh timestamp.
            cached_payload = dict(cached_payload)
            cached_payload['cached'] = True
            cached_payload['timestamp'] = datetime.now().isoformat()
            return jsonify(cached_payload)

    ai_available = bool(CHATGPT_AVAILABLE and NEWS_AI_ENABLED)

    result = fetch_latest_rss(
        sites=sites,
        limit_per_site=limit_per_site,
        max_total=max_total,
        # In AI mode, don't pre-drop macro/politics/war headlines.
        # Let AI decide relevance; we only do a cheap hard-negative prefilter later.
        stock_only=(stock_only and (not ai_enabled)),
        max_age_hours=hours,
        include_macro=include_macro,
    )

    articles = result.articles
    ai_filter_applied = bool(ai_filter)
    if ai_enabled and articles:
        # Nếu không có OpenAI key (hoặc tắt NEWS_AI), fallback sang lọc heuristic (giảm tin rác) nhưng vẫn giữ macro.
        if not ai_available:
            ai_filter = False
            ai_filter_applied = False
            try:
                articles = prefilter_for_market_relevance(articles, include_macro=include_macro)
            except Exception:
                articles = prefilter_for_ai(articles)
        else:
            articles = prefilter_for_ai(articles)
            try:
                # Only classify the first N items to protect quota; endpoint returns the same N items.
                classified = sentiment_analyzer.classify_news_impacts(articles, max_items=ai_max)
            except Exception as _aie:
                classified = articles
                ai_filter = False
                ai_filter_applied = False
            if ai_filter:
                filtered = [a for a in classified if a.get('ai_relevant') is True]
                # Fallback: nếu lọc xong rỗng → trả về unfiltered (vẫn có thể kèm nhãn AI nếu có)
                if filtered:
                    articles = filtered
                else:
                    articles = classified
                    ai_filter_applied = False
            else:
                articles = classified

    grouped = group_by_industry(articles)

    site_counts = {}
    for a in articles:
        src = str(a.get('source') or '').strip().lower() or 'unknown'
        site_counts[src] = site_counts.get(src, 0) + 1

    payload = {
        'success': True,
        'available': result.available,
        'message': result.message,
        'sites': sites,
        'stock_only': stock_only,
        'include_macro': include_macro,
        'ai': {
            'enabled': ai_enabled,
            'available': ai_available,
            'filter': ai_filter_applied,
            'max_items': ai_max,
        },
        'hours': hours,
        'total': len(articles),
        'site_counts': site_counts,
        'groups': grouped,
        'articles': articles,
        'timestamp': datetime.now().isoformat(),
        'cached': False,
    }

    # Default cache TTL: reduce heavy repeated fetch/AI calls on reload.
    # Can be bypassed by passing `_ts` (frontend refresh button) or `cache=0`.
    if cache_enabled and (not force_refresh):
        ttl_seconds = 180
        _news_cache_set(cache_key, payload, ttl_seconds=ttl_seconds)

    return jsonify(payload)


@app.route('/api/radar/poll')
def whale_radar_poll():
    """Whale Radar (Cá voi sát thủ): poll latest market+macro news and return actionable alerts.

    Query params:
      - cursor: ISO datetime; if provided, only return items newer than cursor
      - hours: max lookback window (default 48)
      - max_total: cap on merged RSS items (default 80)

    Auth:
      - If Authorization: Bearer <session_token> is provided, we prioritize matches to the user's portfolio.
    """
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '').strip()
        user_id = get_user_id_from_session(session_token) if session_token else None
        portfolio_symbols = _get_portfolio_symbols_for_user(user_id) if user_id else []

        try:
            hours = int(request.args.get('hours', 48))
        except Exception:
            hours = 48
        hours = max(6, min(240, hours))

        try:
            max_total = int(request.args.get('max_total', 80))
        except Exception:
            max_total = 80
        max_total = max(20, min(160, max_total))

        cursor_raw = str(request.args.get('cursor') or '').strip()
        cursor_dt = None
        if cursor_raw:
            try:
                s = cursor_raw
                if s.endswith('Z'):
                    s = s[:-1] + '+00:00'
                cursor_dt = datetime.fromisoformat(s)
            except Exception:
                cursor_dt = None
        elif session_token:
            with _radar_state_lock:
                st = _radar_state.get(session_token) or {}
                s = str(st.get('cursor') or '').strip()
            if s:
                try:
                    if s.endswith('Z'):
                        s = s[:-1] + '+00:00'
                    cursor_dt = datetime.fromisoformat(s)
                except Exception:
                    cursor_dt = None

        sites = [
            'vnexpress', 'vietstock', 'vneconomy', 'dantri', 'vietnamnet',
            'nguoiquansat', 'cafebiz', 'znews', '24h',
            'tuoitre', 'thanhnien', 'nld', 'plo',
            'nhandan', 'tienphong', 'thoibaotaichinhvietnam', 'petrotimes'
        ]

        result = fetch_latest_rss(
            sites=sites,
            limit_per_site=6,
            max_total=max_total,
            stock_only=False,
            max_age_hours=hours,
            include_macro=True,
        )

        # Drop obvious lifestyle/sports headlines early to reduce noise.
        try:
            result_articles = prefilter_for_ai(result.articles or [])
        except Exception:
            result_articles = result.articles or []

        now = datetime.now()
        articles = [a for a in (result_articles or []) if isinstance(a, dict)]
        # Filter by cursor and de-dupe by url.
        if cursor_dt:
            filtered = []
            for a in articles:
                pub = _radar_parse_pub_dt(a)
                if pub is None:
                    continue
                try:
                    if pub.replace(tzinfo=None) <= cursor_dt.replace(tzinfo=None):
                        continue
                except Exception:
                    pass
                filtered.append(a)
            articles = filtered

        seen_urls = set()
        if session_token:
            with _radar_state_lock:
                st = _radar_state.get(session_token) or {}
                prev_seen = st.get('seen')
                if isinstance(prev_seen, set):
                    seen_urls = set(prev_seen)
                elif isinstance(prev_seen, list):
                    seen_urls = set(prev_seen)

        deduped = []
        for a in articles:
            url = str(a.get('url') or '').strip()
            if url and url in seen_urls:
                continue
            deduped.append(a)
        articles = deduped

        # Determine new cursor (max publish_time) even if we return 0 items.
        max_pub = None
        for a in (result_articles or []):
            if not isinstance(a, dict):
                continue
            pub = _radar_parse_pub_dt(a)
            if pub and (max_pub is None or pub > max_pub):
                max_pub = pub
        new_cursor = (max_pub.isoformat() if max_pub else now.isoformat())

        # Add impacted/detected symbols to a lightweight article list for UI transparency.
        ui_articles = []
        for a in (articles or [])[:25]:
            impacted = []
            for s in portfolio_symbols or []:
                if _radar_symbol_match(s, a):
                    impacted.append(s)
            detected = _radar_detect_symbols_in_article(a)
            ui_articles.append({
                'title': str(a.get('title') or '')[:240],
                'publish_time': str(a.get('publish_time') or ''),
                'source': str(a.get('source') or ''),
                'url': str(a.get('url') or ''),
                'industry': str(a.get('industry') or a.get('ai_industry') or ''),
                'impacted_symbols': impacted,
                'detected_symbols': detected,
            })

        # Generate alerts
        alerts = []
        ai_meta = {'enabled': False, 'ok': False}

        gemini_alerts, gemini_meta = _radar_gemini_alerts(ui_articles, portfolio_symbols)
        if gemini_alerts:
            # Filter: if outside portfolio, only keep actionable advice (avoid/try)
            filtered = []
            pset = set([str(s).upper().strip() for s in (portfolio_symbols or []) if str(s).strip()])
            for al in gemini_alerts:
                impacted = set([str(s).upper().strip() for s in (al.get('impacted_symbols') or []) if str(s).strip()])
                outside = bool(impacted) and not bool(impacted & pset)
                adv = str(al.get('advice') or 'monitor')
                if outside and adv not in ('avoid', 'try'):
                    continue
                filtered.append(al)
            alerts = filtered
            ai_meta = gemini_meta
        else:
            ai_meta = gemini_meta
            alerts = _radar_build_heuristic_alerts(ui_articles, portfolio_symbols)

        # Sort: portfolio hits first, then other tickers, then severity, then recency
        sev_rank = {'high': 0, 'medium': 1, 'low': 2}
        def _alert_sort_key(al: dict):
            impacted = al.get('impacted_symbols') or []
            pset = set([str(s).upper().strip() for s in (portfolio_symbols or []) if str(s).strip()])
            portfolio_hit = bool([s for s in impacted if str(s).upper().strip() in pset])
            sev = str(al.get('severity') or 'low')
            pub = _radar_parse_pub_dt({'publish_time': al.get('publish_time')})
            pub_ts = 0.0
            try:
                if pub:
                    pub_ts = pub.timestamp()
            except Exception:
                pub_ts = 0.0
            # newest first => -pub_ts
            return (0 if portfolio_hit else (1 if impacted else 2), sev_rank.get(sev, 9), -pub_ts)
        alerts.sort(key=_alert_sort_key)

        # Update radar state
        if session_token:
            with _radar_state_lock:
                st = _radar_state.get(session_token) or {}
                st['cursor'] = new_cursor
                seen = st.get('seen')
                if not isinstance(seen, set):
                    seen = set(seen or [])
                for a in ui_articles:
                    url = str(a.get('url') or '').strip()
                    if url:
                        seen.add(url)
                # keep bounded
                if len(seen) > 250:
                    seen = set(list(seen)[-200:])
                st['seen'] = seen
                _radar_state[session_token] = st

        return jsonify({
            'success': True,
            'available': bool(result.available),
            'message': str(result.message),
            'cursor': new_cursor,
            'portfolio_symbols': portfolio_symbols,
            'alerts': alerts,
            'articles': ui_articles,
            'ai': ai_meta,
            'timestamp': now.isoformat(),
        })
    except Exception as e:
        print(f"❌ Whale Radar error: {e}")
        return jsonify({
            'success': False,
            'error': str(e),
            'alerts': [],
            'articles': [],
        }), 500


@app.route('/api/news/videos')
def get_stock_videos():
    """Lấy video chứng khoán từ YouTube RSS feeds"""
    try:
        from news_crawler import video_crawler
        
        limit = int(request.args.get('limit', 12))
        keyword = request.args.get('keyword', '')
        
        if keyword:
            videos = video_crawler.search_videos(keyword=keyword, limit=limit)
        else:
            videos = video_crawler.get_stock_videos(limit=limit)
        
        return jsonify({
            'success': True,
            'videos': videos,
            'total': len(videos)
        })
    except Exception as e:
        print(f"Error fetching videos: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e),
            'videos': []
        }), 500


# =====================================================
# NEW API ENDPOINTS: ML, Sentiment, Fundamental
# =====================================================

@app.route('/api/ml-predict/<symbol>')
def ml_predict(symbol: str):
    """ML Prediction cho một mã cổ phiếu"""
    try:
        symbol = symbol.upper().strip()
        df = data_loader.get_stock_history(symbol, days=200)  # ML cần nhiều data hơn
        
        if df is None or len(df) < 100:
            return jsonify({'error': f'Cần ít nhất 100 ngày dữ liệu cho ML (có {len(df) if df is not None else 0})'}), 400
        
        # Train & predict
        result = ml_predictor.predict(df, symbol)
        
        if result is None:
            return jsonify({'error': 'ML prediction thất bại. Kiểm tra scikit-learn đã cài đặt chưa.'}), 500
        
        return jsonify({
            'symbol': symbol,
            **result,
            'timestamp': datetime.now().strftime('%H:%M %d/%m/%Y')
        })
        
    except Exception as e:
        print(f"❌ ML predict error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/sentiment/<symbol>')
def get_sentiment(symbol: str):
    """Sentiment Analysis cho một mã cổ phiếu"""
    try:
        symbol = symbol.upper().strip()

        if not SENTIMENT_ENABLED:
            # Return fast fallback to keep UI responsive.
            result = sentiment_analyzer._fallback_sentiment(symbol, None)
            return jsonify({
                'symbol': symbol,
                **(result or {}),
                'chatgpt_available': False,
                'disabled': True
            })
        
        # Get basic price data for context
        price_data = None
        try:
            df = data_loader.get_stock_history(symbol, days=20)
            if df is not None and len(df) >= 5:
                price_data = {
                    'current_price': float(df['close'].iloc[-1]),
                    'change_1d': round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2),
                    'change_5d': round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2),
                    'rsi': None,  # Will be computed by analyzer if needed
                    'volume_ratio': round(float(df['volume'].iloc[-1]) / float(df['volume'].tail(20).mean()), 2)
                }
        except:
            pass
        
        result = sentiment_analyzer.analyze_sentiment(symbol, price_data)
        
        return jsonify({
            'symbol': symbol,
            **result,
            'chatgpt_available': CHATGPT_AVAILABLE
        })
        
    except Exception as e:
        print(f"❌ Sentiment error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/fundamental/<symbol>')
def get_fundamental(symbol: str):
    """Fundamental Analysis cho một mã cổ phiếu"""
    try:
        symbol = symbol.upper().strip()
        
        # Get current price
        current_price = None
        try:
            df = data_loader.get_stock_history(symbol, days=5)
            if df is not None and len(df) > 0:
                current_price = float(df['close'].iloc[-1])
        except:
            pass
        
        result = fundamental_analyzer.analyze(symbol, current_price)
        
        if result is None:
            return jsonify({'error': f'Không có dữ liệu tài chính cho {symbol}'}), 404
        
        return jsonify({
            'symbol': symbol,
            **result
        })
        
    except Exception as e:
        print(f"❌ Fundamental error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


# ======================
# VÙNG XANH-HỒNG ROUTES (BIG_UPDATE_PLAN.md) - additive, song song với hệ thống cũ
# ======================

def _json_safe(obj):
    """Đệ quy thay NaN/Infinity bằng None trước khi jsonify().

    Bollinger/ATR có vài dòng đầu (warm-up window) là NaN - Python's json module
    mặc định VẪN serialize NaN/Infinity thành token trần 'NaN'/'Infinity' (không
    hợp lệ theo RFC 8259). Trình duyệt tự parse chặt (JSON.parse) sẽ throw
    SyntaxError trên các token này, khiến fetch().json() lỗi âm thầm ở toàn bộ
    response dù HTTP status vẫn 200 - Python test client (json.loads permissive)
    không phát hiện được lỗi này.
    """
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    return obj


@app.route('/api/supertrend/<symbol>')
def get_supertrend(symbol: str):
    """Supertrend Zone Analysis (Vùng Xanh/Vàng/Hồng) cho một mã cổ phiếu"""
    if not XANH_HONG_ENABLED:
        return jsonify({'error': 'Xanh-Hong system disabled', 'disabled': True}), 503
    try:
        symbol = symbol.upper().strip()
        atr_period = request.args.get('atr_period', 10, type=int)
        multiplier = request.args.get('multiplier', 3.0, type=float)
        days = request.args.get('days', 100, type=int)
        warning_threshold_pct = request.args.get('warning_threshold_pct', 1.5, type=float)

        df = data_loader.get_stock_history(symbol, days=days)
        if df is None or len(df) < 30:
            return jsonify({'error': f'Không đủ dữ liệu cho mã {symbol}'}), 404

        analysis = get_zone_analysis(
            symbol, df, atr_period=atr_period, multiplier=multiplier,
            warning_threshold_pct=warning_threshold_pct
        )
        chart_df = analysis.pop('_dataframe', None)

        chart_data = None
        recent_transition = None
        if chart_df is not None:
            chart_data = {
                'dates': chart_df['time'].astype(str).tolist() if 'time' in chart_df.columns else [],
                'open': chart_df['open'].round(2).tolist(),
                'high': chart_df['high'].round(2).tolist(),
                'low': chart_df['low'].round(2).tolist(),
                'prices': chart_df['close'].round(2).tolist(),
                'up_band': chart_df['supertrend_up'].round(2).tolist(),
                'down_band': chart_df['supertrend_dn'].round(2).tolist(),
                'bb_upper': chart_df['bb_upper'].round(2).tolist(),
                'bb_lower': chart_df['bb_lower'].round(2).tolist(),
                'zone': chart_df['zone'].tolist(),
            }
            # Most recent zone flip within the last 10 bars (e.g. "PINK->YELLOW"),
            # so the UI can call out "vừa chuyển vùng" instead of just the static zone.
            recent = chart_df['zone_transition'].tail(10)
            recent = recent[recent.notna()]
            if len(recent) > 0:
                recent_transition = str(recent.iloc[-1])

        analysis['chart_data'] = chart_data
        analysis['recent_transition'] = recent_transition

        return jsonify(_json_safe(analysis))

    except Exception as e:
        print(f"❌ Supertrend error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/news-impact/<symbol>')
def get_news_impact(symbol: str):
    """News Impact Score cho một mã cổ phiếu (BIG_UPDATE_PLAN.md)"""
    if not XANH_HONG_ENABLED:
        return jsonify({'error': 'Xanh-Hong system disabled', 'disabled': True}), 503
    try:
        symbol = symbol.upper().strip()
        days = request.args.get('days', 7, type=int)
        result = aggregate_news_score(symbol, days=days)
        return jsonify(_json_safe(result))
    except Exception as e:
        print(f"❌ News impact error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/sector-wave/<sector>')
def get_sector_wave_by_name(sector: str):
    """Sector Wave Analysis theo tên ngành (VD: /api/sector-wave/Ngân hàng)"""
    if not XANH_HONG_ENABLED:
        return jsonify({'error': 'Xanh-Hong system disabled', 'disabled': True}), 503
    try:
        result = get_sector_wave(sector=sector)
        return jsonify(_json_safe(result))
    except Exception as e:
        print(f"❌ Sector wave error for {sector}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/sector-wave')
def get_sector_wave_by_symbol():
    """Sector Wave Analysis theo mã cổ phiếu (?symbol=VCB) hoặc theo ngành (?sector=...)"""
    if not XANH_HONG_ENABLED:
        return jsonify({'error': 'Xanh-Hong system disabled', 'disabled': True}), 503
    try:
        symbol = request.args.get('symbol')
        sector = request.args.get('sector')
        if not symbol and not sector:
            return jsonify({'error': 'Cần tham số symbol hoặc sector'}), 400
        result = get_sector_wave(symbol=symbol.upper().strip() if symbol else None, sector=sector)
        return jsonify(_json_safe(result))
    except Exception as e:
        print(f"❌ Sector wave error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/recommendation/<symbol>')
def get_recommendation(symbol: str):
    """API tổng hợp chính: Supertrend + News Impact + Sector Wave
    (BIG_UPDATE_PLAN.md). Mỗi nguồn con lỗi độc lập -> fallback trung lập, không làm
    500 toàn bộ response (giống cách analyze_stock() cũ degrade ML/Sentiment/Fundamental)."""
    if not XANH_HONG_ENABLED:
        return jsonify({'error': 'Xanh-Hong system disabled', 'disabled': True}), 503
    try:
        symbol = symbol.upper().strip()
        partial = False

        df = data_loader.get_stock_history(symbol, days=100)
        if df is None or len(df) < 30:
            return jsonify({'error': f'Không đủ dữ liệu cho mã {symbol}'}), 404

        try:
            supertrend_result = get_zone_analysis(symbol, df)
            supertrend_result.pop('_dataframe', None)
        except Exception as e:
            print(f"⚠️ [recommendation] Supertrend error for {symbol}: {e}")
            supertrend_result = {'zone': 'PINK', 'confidence_score': 0}
            partial = True

        try:
            news_result = aggregate_news_score(symbol, days=7)
        except Exception as e:
            print(f"⚠️ [recommendation] News impact error for {symbol}: {e}")
            news_result = {'news_score': 50}
            partial = True

        try:
            sector_result = get_sector_wave(symbol=symbol)
        except Exception as e:
            print(f"⚠️ [recommendation] Sector wave error for {symbol}: {e}")
            sector_result = {'sector_score': 50}
            partial = True

        final = calculate_final_score(supertrend_result, news_result, sector_result)

        response = {
            'symbol': symbol,
            **final,
            'supertrend': supertrend_result,
            'news_impact': news_result,
            'sector_wave': sector_result,
        }
        if partial:
            response['partial'] = True

        return jsonify(_json_safe(response))

    except Exception as e:
        print(f"❌ Recommendation error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/full-analysis/<symbol>')
def full_analysis(symbol: str):
    """
    Phân tích TOÀN DIỆN: Technical + ML + Sentiment + Fundamental
    Kết hợp tất cả 4 module để đưa ra khuyến nghị cuối cùng
    """
    try:
        symbol = symbol.upper().strip()
        
        # 1. Get price data
        df = data_loader.get_stock_history(symbol, days=200)
        if df is None or len(df) < 50:
            return jsonify({'error': f'Không đủ dữ liệu cho {symbol}'}), 404
        
        current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
        
        # 2. Technical Analysis
        tech_result = engine.analyze(df, symbol)
        tech_score_map = {'MUA MẠNH': 80, 'MUA': 40, 'GIỮ': 0, 'BÁN': -40, 'BÁN MẠNH': -80}
        tech_score = tech_score_map.get(tech_result.signal.value, 0)
        
        # 3. ML Prediction (async-safe)
        ml_result = None
        ml_score = 0
        try:
            ml_result = ml_predictor.predict(df, symbol)
            if ml_result:
                ml_score_map = {'MUA': 60, 'GIỮ': 0, 'BÁN': -60}
                ml_score = ml_score_map.get(ml_result.get('ml_signal', 'GIỮ'), 0)
        except Exception as e:
            print(f"⚠️ ML: {e}")
        
        # 4. Sentiment Analysis
        sentiment_result = None
        sentiment_score = 0
        try:
            price_context = {
                'current_price': current_price,
                'rsi': tech_result.indicators.get('rsi', {}).get('value'),
                'volume_ratio': tech_result.indicators.get('volume', {}).get('ratio'),
                'change_1d': round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0,
                'change_5d': round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0,
            }
            sentiment_result = sentiment_analyzer.analyze_sentiment(symbol, price_context)
            if sentiment_result:
                sentiment_score = sentiment_result.get('sentiment_score', 0)
        except Exception as e:
            print(f"⚠️ Sentiment: {e}")
        
        # 5. Fundamental Analysis
        fundamental_result = None
        fundamental_score = 0
        try:
            fundamental_result = fundamental_analyzer.analyze(symbol, current_price)
            if fundamental_result:
                fundamental_score = fundamental_result.get('fundamental_score', 0)
        except Exception as e:
            print(f"⚠️ Fundamental: {e}")
        
        # === COMBINED SCORING ===
        # Technical + ML + Sentiment + Fundamental (weights in private config)
        weights = _private_weights('legacy_combined', ('technical', 'ml', 'sentiment', 'fundamental'))
        
        combined_score = tech_score * weights['technical']
        active_modules = ['technical']
        
        if ml_result:
            combined_score += ml_score * weights['ml']
            active_modules.append('ml')
        else:
            # Redistribute ML weight to technical
            combined_score += tech_score * weights['ml']
        
        if sentiment_result:
            combined_score += sentiment_score * weights['sentiment']
            active_modules.append('sentiment')
        
        if fundamental_result and fundamental_score != 0:
            combined_score += fundamental_score * weights['fundamental']
            active_modules.append('fundamental')
        
        # Determine final signal
        if combined_score >= 50:
            final_signal = "MUA MẠNH"
        elif combined_score >= 20:
            final_signal = "MUA"
        elif combined_score <= -50:
            final_signal = "BÁN MẠNH"
        elif combined_score <= -20:
            final_signal = "BÁN"
        else:
            final_signal = "GIỮ"
        
        # Consensus analysis
        signals = [tech_result.signal.value]
        if ml_result:
            signals.append(ml_result.get('ml_signal', 'GIỮ'))
        if sentiment_result:
            sig_map = {'TÍCH CỰC': 'MUA', 'TIÊU CỰC': 'BÁN', 'TRUNG LẬP': 'GIỮ'}
            signals.append(sig_map.get(sentiment_result.get('sentiment_label', ''), 'GIỮ'))
        if fundamental_result:
            signals.append(fundamental_result.get('fundamental_signal', 'GIỮ'))
        
        buy_count = sum(1 for s in signals if 'MUA' in s)
        sell_count = sum(1 for s in signals if 'BÁN' in s)
        
        if buy_count >= 3:
            consensus = "ĐỒNG THUẬN MUA MẠNH"
        elif buy_count >= 2:
            consensus = "ĐỒNG THUẬN MUA"
        elif sell_count >= 3:
            consensus = "ĐỒNG THUẬN BÁN MẠNH"
        elif sell_count >= 2:
            consensus = "ĐỒNG THUẬN BÁN"
        else:
            consensus = "CHƯA ĐỒNG THUẬN"
        
        return jsonify({
            'symbol': symbol,
            'current_price': current_price,
            'final_signal': final_signal,
            'combined_score': round(combined_score, 1),
            'consensus': consensus,
            'active_modules': active_modules,
            'weights': weights,
            'technical': {
                'signal': tech_result.signal.value,
                'confidence': tech_result.confidence,
                'score': tech_score,
                'predicted_change': tech_result.predicted_change,
                'risk_level': tech_result.risk_level,
                'indicators': tech_result.indicators,
                'reasons': tech_result.reasons
            },
            'ml_prediction': ml_result,
            'sentiment': sentiment_result,
            'fundamental': fundamental_result,
            'timestamp': datetime.now().strftime('%H:%M %d/%m/%Y')
        })
        
    except Exception as e:
        print(f"❌ Full analysis error for {symbol}: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/set-openai-key', methods=['POST'])
@require_role(ROLE_ADMIN)
def set_openai_key():
    """Cập nhật OpenAI API key (cho ChatGPT) - chỉ admin"""
    try:
        g.audit_action = 'rotate_llm_key'
        data = request.get_json(silent=True) or {}
        api_key = data.get('api_key', '').strip()
        
        if not api_key or not api_key.startswith('sk-'):
            return jsonify({'error': 'API key không hợp lệ. Key phải bắt đầu bằng sk-'}), 400
        
        success = sentiment_analyzer.update_api_key(api_key)
        
        if success:
            return jsonify({
                'success': True,
                'message': 'ChatGPT API key đã được cập nhật thành công',
                'model': sentiment_analyzer.model,
                'chatgpt_available': True
            })
        else:
            return jsonify({'error': 'Không thể cập nhật API key'}), 500
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/ai-status')
def ai_status():
    """Kiểm tra trạng thái các AI modules"""
    return jsonify({
        'chatgpt': {
            'available': CHATGPT_AVAILABLE,
            'model': sentiment_analyzer.model,
            'has_key': bool(os.environ.get('OPENAI_API_KEY', '')),
            'sentiment_enabled': SENTIMENT_ENABLED
        },
        'ml_prediction': {
            'available': SKLEARN_AVAILABLE,
            'trained_models': list(ml_predictor.models.keys()) if SKLEARN_AVAILABLE else []
        },
        'fundamental': {
            'available': FINANCE_AVAILABLE,
            'source': fundamental_analyzer.source
        },
        'modules_active': {
            'technical': True,
            'ml': SKLEARN_AVAILABLE,
            'sentiment': bool(CHATGPT_AVAILABLE and SENTIMENT_ENABLED),
            'fundamental': FINANCE_AVAILABLE
        }
    })


# =====================================================
# AI CHATBOT - Gợi ý mã đánh trong ngày
# =====================================================

@app.route('/api/chatbot/daily-picks', methods=['GET'])
def chatbot_daily_picks():
    """
    AI Chatbot: Gợi ý TOP mã nên đánh trong ngày hôm nay
    Kết hợp Technical + ML + Sentiment + Fundamental
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    try:
        # Check cache (cache 30 phút)
        cache_key = f"daily_picks_{datetime.now().strftime('%Y%m%d%H')}"
        if cache_key in _cache.get('daily_picks', {}):
            cached = _cache['daily_picks'][cache_key]
            return jsonify({**cached, 'cached': True})
        
        # Phân tích top 15 mã phổ biến nhất
        candidates = ['VCB', 'FPT', 'HPG', 'TCB', 'MBB', 'VHM', 'VIC', 'MSN', 
                       'ACB', 'VPB', 'SSI', 'GAS', 'HDB', 'STB', 'VNM']
        
        print(f"\n🤖 AI Chatbot: Đang phân tích {len(candidates)} mã cho gợi ý ngày...")
        
        results = []
        
        # Lấy realtime board data 1 lần cho tất cả mã (KBS free, batch call)
        # → có percent_change chính xác từ sàn + bid/ask 3 mức
        print("📊 Lấy realtime board data (KBS price_board)...")
        board_map = {}
        try:
            board_map = data_loader.get_realtime_board_data(candidates)
        except Exception as _be:
            print(f"⚠️ Board data lỗi: {_be}")
        
        def analyze_candidate(symbol):
            """Phân tích nhanh 1 mã"""
            try:
                df = data_loader.get_stock_history(symbol, days=100)
                if df is None or len(df) < 50:
                    return None
                
                # Technical
                tech = engine.analyze(df, symbol)
                tech_score_map = {'MUA MẠNH': 90, 'MUA': 50, 'GIỮ': 0, 'BÁN': -50, 'BÁN MẠNH': -90}
                tech_score = tech_score_map.get(tech.signal.value, 0)
                
                current_price = float(df['close'].iloc[-1])
                
                # Ưu tiên dùng realtime percent_change từ price_board (KBS)
                # Fallback về tính từ lịch sử khi board không có dữ liệu
                board = board_map.get(symbol, {})
                if board and board.get('change_1d', 0) != 0:
                    change_1d = board['change_1d']
                else:
                    # Fallback: tính từ lịch sử, bỏ qua rows trùng giá (ngày nghỉ)
                    td = df[df['volume'] > 0].copy() if 'volume' in df.columns else df
                    if len(td) < 2: td = df
                    closes = td['close'].values[::-1]
                    last_c = closes[0] if len(closes) > 0 else 0
                    prev_c = next((c for c in closes[1:] if c != last_c), None)
                    change_1d = round(((last_c / prev_c) - 1) * 100, 2) if prev_c else 0
                
                # change_5d: tính từ lịch sử (price_board không có 5-day change)
                td = df[df['volume'] > 0].copy() if 'volume' in df.columns else df
                if len(td) < 2: td = df
                change_5d = round(((td['close'].iloc[-1] / td['close'].iloc[-5]) - 1) * 100, 2) if len(td) >= 5 else 0
                
                # ML
                ml_score = 0
                ml_result = None
                try:
                    ml_result = ml_predictor.predict(df, symbol)
                    if ml_result:
                        ml_map = {'MUA': 60, 'GIỮ': 0, 'BÁN': -60}
                        ml_score = ml_map.get(ml_result.get('ml_signal', 'GIỮ'), 0)
                except:
                    pass
                
                # Combined score (technical + ML + momentum; weights in private config)
                momentum_score = min(50, max(-50, change_5d * 10))
                _dp = _private_weights('daily_pick', ('technical', 'ml', 'momentum'))
                total_score = tech_score * _dp['technical'] + ml_score * _dp['ml'] + momentum_score * _dp['momentum']
                
                return {
                    'symbol': symbol,
                    'current_price': current_price,
                    'change_1d': change_1d,
                    'change_5d': change_5d,
                    'signal': tech.signal.value,
                    'confidence': tech.confidence,
                    'predicted_change': tech.predicted_change,
                    'risk_level': tech.risk_level,
                    'ml_signal': ml_result.get('ml_signal', 'N/A') if ml_result else 'N/A',
                    'ml_confidence': ml_result.get('ml_confidence', 0) if ml_result else 0,
                    'total_score': round(total_score, 1),
                    'rsi': tech.indicators.get('rsi', {}).get('value', 'N/A'),
                    'volume_ratio': tech.indicators.get('volume', {}).get('ratio', 1),
                    'reasons': tech.reasons[:3]
                }
            except Exception as e:
                print(f"  ⚠️ {symbol}: {e}")
                return None
        
        # Parallel analysis
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(analyze_candidate, s): s for s in candidates}
            for future in as_completed(futures):
                result = future.result(timeout=20)
                if result:
                    results.append(result)
        
        # Sort by total_score
        results.sort(key=lambda x: x['total_score'], reverse=True)
        
        # Categorize
        buy_picks = [r for r in results if r['total_score'] >= 20]
        watch_picks = [r for r in results if -20 < r['total_score'] < 20]
        avoid_picks = [r for r in results if r['total_score'] <= -20]
        
        # Build AI summary with ChatGPT
        ai_summary = ""
        if CHATGPT_AVAILABLE and sentiment_analyzer.client:
            try:
                top3 = results[:3]
                bottom3 = results[-3:] if len(results) >= 3 else []
                
                picks_text = "\n".join([
                    f"- {r['symbol']}: Score={r['total_score']}, Signal={r['signal']}, RSI={r['rsi']}, Change5d={r['change_5d']}%"
                    for r in results[:8]
                ])
                
                prompt = f"""Hôm nay là {datetime.now().strftime('%d/%m/%Y')} (thứ {['Hai','Ba','Tư','Năm','Sáu','Bảy','CN'][datetime.now().weekday()]}).

Kết quả phân tích {len(results)} mã chứng khoán VN:
{picks_text}

Dựa trên dữ liệu trên, hãy đưa ra gợi ý ngắn gọn cho nhà đầu tư trong ngày hôm nay:
1. TOP 3 mã nên MUA và lý do (1 dòng mỗi mã)
2. Mã nên TRÁNH và lý do
3. Nhận định thị trường chung hôm nay (1-2 câu)

Viết bằng tiếng Việt, ngắn gọn, chuyên nghiệp. Không emoji."""

                response = sentiment_analyzer.client.chat.completions.create(
                    model=sentiment_analyzer.model,
                    messages=[
                        {"role": "system", "content": "Bạn là chuyên gia tư vấn chứng khoán Việt Nam. Đưa ra gợi ý ngắn gọn, rõ ràng."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.4,
                    max_tokens=500
                )
                ai_summary = response.choices[0].message.content.strip()
                print(f"✅ AI Summary generated")
            except Exception as e:
                print(f"⚠️ AI Summary error: {e}")
                ai_summary = "Không thể tạo tóm tắt AI. Vui lòng tham khảo dữ liệu phân tích bên dưới."
        else:
            # Build rule-based summary
            if buy_picks:
                top = buy_picks[0]
                ai_summary = f"Gợi ý hôm nay {datetime.now().strftime('%d/%m/%Y')}:\n"
                ai_summary += f"TOP 1: {top['symbol']} - {top['signal']} (Confidence: {top['confidence']}%, RSI: {top['rsi']})\n"
                if len(buy_picks) > 1:
                    ai_summary += f"TOP 2: {buy_picks[1]['symbol']} - {buy_picks[1]['signal']}\n"
                if avoid_picks:
                    ai_summary += f"Cẩn thận: {avoid_picks[-1]['symbol']} - Score thấp ({avoid_picks[-1]['total_score']})"
            else:
                ai_summary = f"Thị trường {datetime.now().strftime('%d/%m/%Y')} có xu hướng đi ngang. Nên GIỮ hoặc THEO DÕI, chưa nên mua mới."
        
        response_data = {
            'date': datetime.now().strftime('%d/%m/%Y'),
            'total_analyzed': len(results),
            'ai_summary': ai_summary,
            'buy_picks': buy_picks[:5],
            'watch_list': watch_picks[:5],
            'avoid_list': avoid_picks[:3],
            'all_results': results,
            'cached': False,
            'timestamp': datetime.now().strftime('%H:%M %d/%m/%Y')
        }
        
        # Cache
        if 'daily_picks' not in _cache:
            _cache['daily_picks'] = {}
        _cache['daily_picks'][cache_key] = response_data
        
        return jsonify(response_data)
        
    except Exception as e:
        error_str = str(e)
        print(f"❌ Daily picks error: {error_str}")
        import traceback
        traceback.print_exc()
        
        # Handle 429 rate limit
        if '429' in error_str and ('rate_limit' in error_str.lower() or 'per day' in error_str.lower()):
            return jsonify({
                'error': 'Đã hết giới hạn ChatGPT hôm nay (200 câu/ngày). Vui lòng thử lại vào ngày mai.',
            }), 200
        
        return jsonify({'error': str(e)}), 500


# =====================================================
# RAG-Enhanced Chatbot - Conversation memory per session
# =====================================================
_chatbot_conversations = {}  # session_token -> [messages]
_CHATBOT_MAX_HISTORY = 10   # Keep last 10 messages for context

# Document index of the chatbot (news archive, live news, knowledge base) – see rag.py
from rag import IndexProvider, fallback_reply as rag_fallback_reply, format_sources as rag_format_sources
_RAG_TOP_K = 4


def _rag_live_articles():
    from news_crawler import news_crawler
    return news_crawler.get_finance_news(limit=40) or []


_rag_provider = IndexProvider(
    live_articles=_rag_live_articles if os.getenv('RAG_LIVE_NEWS', '1') == '1' else None,
    ttl=float(os.getenv('RAG_REFRESH_SECONDS', '1800')))

# Valid stock symbols set for reliable detection
_VALID_SYMBOLS = set(StockDataLoader.TOP_STOCKS + StockDataLoader.VN30_SYMBOLS)

def _detect_stock_symbols(text: str) -> list:
    """Detect valid Vietnamese stock symbols in user text. Returns list of matched symbols."""
    import re
    # Match 3-letter uppercase words and validate against known stocks
    candidates = re.findall(r'\b([A-Z]{3})\b', text.upper())
    return [s for s in candidates if s in _VALID_SYMBOLS][:3]

def _build_rag_context(symbols: list, session_token: str = None) -> str:
    """Build rich RAG context with real system data for the chatbot."""
    context_parts = []
    
    for symbol in symbols:
        parts = []
        
        # 1. Technical Analysis + Price Data
        try:
            df = data_loader.get_stock_history(symbol, days=60)
            if df is not None and len(df) >= 50:
                tech = engine.analyze(df, symbol)
                price = float(df['close'].iloc[-1])
                change_1d = round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0
                change_5d = round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0
                vol_ratio = tech.indicators.get('volume', {}).get('ratio', 'N/A')
                
                parts.append(f"Giá={price:,.0f}đ, 1d={change_1d:+.2f}%, 5d={change_5d:+.2f}%")
                parts.append(f"Tín hiệu={tech.signal.value}, Confidence={tech.confidence}%")
                parts.append(f"RSI={tech.indicators.get('rsi',{}).get('value','N/A')}, MACD={tech.indicators.get('macd',{}).get('signal','N/A')}")
                parts.append(f"Dự đoán thay đổi={tech.predicted_change}%, Rủi ro={tech.risk_level}")
                parts.append(f"Volume ratio={vol_ratio}, Lý do: {'; '.join(tech.reasons[:3])}")
                
                # ML Prediction
                try:
                    ml_result = ml_predictor.predict(df, symbol)
                    if ml_result:
                        parts.append(f"ML: {ml_result.get('ml_signal','N/A')} (conf={ml_result.get('ml_confidence',0)}%)")
                except:
                    pass
        except:
            pass
        
        # 2. Fundamental Data (P/E, ROE, EPS, etc.)
        try:
            if FINANCE_AVAILABLE:
                fund = fundamental_analyzer.analyze(symbol)
                if fund and fund.get('ratios'):
                    r = fund['ratios']
                    fund_items = []
                    for key in ['pe', 'pb', 'roe', 'roa', 'eps', 'dividend_yield']:
                        val = r.get(key)
                        if val is not None:
                            fund_items.append(f"{key.upper()}={val}")
                    if fund_items:
                        parts.append(f"Cơ bản: {', '.join(fund_items)}")
                    if fund.get('recommendation'):
                        parts.append(f"Đánh giá cơ bản: {fund['recommendation']}")
        except:
            pass
        
        # 3. Recent News Headlines
        try:
            from news_crawler import news_crawler
            news = news_crawler.get_finance_news(limit=5)
            if news:
                # Filter news mentioning this symbol
                symbol_news = [n for n in news if symbol.lower() in (n.get('title','') + n.get('description','')).lower()]
                if not symbol_news:
                    symbol_news = news[:3]  # fallback: top 3 general news
                headlines = [n.get('title', '')[:80] for n in symbol_news[:3] if n.get('title')]
                if headlines:
                    parts.append(f"Tin mới: {' | '.join(headlines)}")
        except:
            pass
        
        if parts:
            context_parts.append(f"\n[DỮ LIỆU {symbol}]:\n" + "\n".join(parts))
    
    # 4. User Portfolio Context (if logged in)
    portfolio_context = ""
    if session_token:
        try:
            user_id = get_user_id_from_session(session_token)
            if user_id:
                portfolio = db.get_portfolio(user_id)
                if portfolio:
                    holdings = []
                    for item in portfolio[:10]:
                        s = item.get('symbol', '')
                        qty = item.get('quantity', 0)
                        buy_price = item.get('buy_price', 0)
                        holdings.append(f"{s}({qty}cp@{buy_price:,.0f}đ)")
                    if holdings:
                        portfolio_context = f"\n[DANH MỤC USER]: {', '.join(holdings)}"
        except:
            pass
    
    return "".join(context_parts) + portfolio_context


@app.route('/api/chatbot/ask', methods=['POST'])
def chatbot_ask():
    """
    AI Chatbot RAG: Trả lời câu hỏi về chứng khoán với dữ liệu thực từ hệ thống
    và các nguồn truy xuất từ chỉ mục tài liệu (tin tức + knowledge base), có trích dẫn.
    Body: {"message": "Nên mua VCB không?", "history": [{"role":"user","content":"..."}]}
    """
    try:
        data = request.get_json(silent=True) or {}
        user_message = (data.get('message') or '').strip()
        history = data.get('history', [])  # Frontend gửi lịch sử cuộc trò chuyện

        if not user_message:
            return jsonify({'error': 'Tin nhắn trống'}), 400

        if len(user_message) > 500:
            return jsonify({'error': 'Tin nhắn quá dài (tối đa 500 ký tự)'}), 400

        # Document retrieval (RAG): filtered by the caller's role and by time, with citations
        security.current_identity()
        detected_for_search = _detect_stock_symbols(user_message)
        try:
            rag_hits = _rag_provider.get().search(user_message, k=_RAG_TOP_K,
                                                  symbols=detected_for_search, role=g.role)
        except Exception as rag_error:
            print(f"⚠️ RAG retrieval failed: {rag_error}")
            rag_hits = []
        rag_source_list = [h.as_dict() for h in rag_hits]

        if not CHATGPT_AVAILABLE or not sentiment_analyzer.client:
            # Deterministic fallback: no LLM, return the retrieved sources only
            return jsonify({
                'reply': rag_fallback_reply(rag_hits),
                'sources': rag_source_list,
                'fallback': True,
                'stocks_mentioned': detected_for_search,
                'timestamp': datetime.now().strftime('%H:%M')
            })

        # Get session for portfolio context
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        
        # Detect valid stock symbols in user message
        detected_symbols = _detect_stock_symbols(user_message)
        
        # Also detect from conversation history for context continuity
        if not detected_symbols and history:
            for msg in reversed(history[-4:]):
                detected_symbols = _detect_stock_symbols(msg.get('content', ''))
                if detected_symbols:
                    break
        
        # Build rich RAG context with real system data
        rag_context = _build_rag_context(detected_symbols, session_token) if detected_symbols else ""
        
        # System prompt with RAG context
        system_prompt = f"""Bạn là AI trợ lý tư vấn chứng khoán Việt Nam của BTGGROUPS, chuyên gia phân tích thị trường chứng khoán.
Ngày hôm nay: {datetime.now().strftime('%d/%m/%Y %H:%M')}

NĂNG LỰC CỦA BẠN:
- Truy cập dữ liệu giá chứng khoán thời gian thực từ sàn HOSE/HNX/UPCOM
- Phân tích kỹ thuật (RSI, MACD, Bollinger Bands, MA) dựa trên data hệ thống
- Dự đoán bằng Machine Learning (Random Forest + Gradient Boosting)
- Phân tích cơ bản (P/E, ROE, EPS, P/B) từ báo cáo tài chính
- Tổng hợp tin tức tài chính từ CafeF, VnExpress, VnDirect
- Nếu user đã đăng nhập, bạn biết danh mục đầu tư của họ

QUY TẮC:
- Trả lời bằng tiếng Việt, chuyên nghiệp nhưng dễ hiểu
- DỰA TRÊN DỮ LIỆU THỰC bên dưới khi trả lời về mã cụ thể
- Nếu dữ liệu cho thấy tín hiệu rõ ràng, hãy nêu rõ MUA/BÁN/GIỮ
- Luôn kèm disclaimer: "Đây chỉ là tham khảo, không phải khuyên đầu tư chính thức"
- Trả lời ngắn gọn, tối đa 250 từ. Dùng bullet points cho dễ đọc
- Khi user hỏi về danh mục của họ, tham khảo [DANH MỤC USER] bên dưới
- Khi dùng thông tin từ [NGUỒN THAM KHẢO], ghi số nguồn dạng [1], [2]; không bịa nguồn
- Nếu dữ liệu và nguồn bên dưới không đủ để trả lời, nói rõ là chưa đủ thông tin
{rag_context}
{chr(10) + '[NGUỒN THAM KHẢO]:' + chr(10) + rag_format_sources(rag_hits) if rag_hits else ''}"""
        
        # Build messages array with conversation history
        messages = [{"role": "system", "content": system_prompt}]
        
        # Add conversation history (last N messages) for multi-turn context
        if history:
            for msg in history[-_CHATBOT_MAX_HISTORY:]:
                role = msg.get('role', 'user')
                content = msg.get('content', '')
                if role in ('user', 'assistant') and content:
                    messages.append({"role": role, "content": content[:500]})
        
        # Add current user message
        messages.append({"role": "user", "content": user_message})
        
        response = sentiment_analyzer.client.chat.completions.create(
            model=sentiment_analyzer.model,
            messages=messages,
            temperature=0.5,
            max_tokens=500
        )
        
        reply = response.choices[0].message.content.strip()
        
        return jsonify({
            'reply': reply,
            'stocks_mentioned': detected_symbols,
            'has_data': bool(rag_context),
            'rag_sources': ['technical', 'fundamental', 'news', 'portfolio'] if rag_context else [],
            'sources': rag_source_list,
            'fallback': False,
            'model': sentiment_analyzer.model,
            'timestamp': datetime.now().strftime('%H:%M')
        })
        
    except Exception as e:
        error_str = str(e)
        print(f"❌ Chatbot error: {error_str}")
        
        # Handle 429 rate limit - return friendly message
        if '429' in error_str and ('rate_limit' in error_str.lower() or 'per day' in error_str.lower() or 'RPD' in error_str):
            return jsonify({
                'reply': '⚠️ Đã hết giới hạn ChatGPT hôm nay (200 câu/ngày). Vui lòng thử lại vào ngày mai hoặc nâng cấp tài khoản OpenAI.',
                'error': 'rate_limit_exceeded'
            }), 200  # Return 200 so frontend shows the message normally
        
        return jsonify({
            'error': error_str,
            'reply': 'Xin lỗi, tôi gặp lỗi khi xử lý. Vui lòng thử lại.'
        }), 500


# ==========================================
# BACKTEST API
# ==========================================

@app.route('/api/backtest/<symbol>')
@require_role(ROLE_ANALYST)
def api_backtest(symbol):
    """Chạy backtest cho một mã cổ phiếu (analyst trở lên)"""
    try:
        g.audit_action = 'run_backtest'
        symbol = symbol.upper()
        days = int(request.args.get('days', 365))
        use_ml = request.args.get('ml', '1') == '1'
        use_ta = request.args.get('ta', '1') == '1'
        stop_loss = float(request.args.get('sl', 3.5))
        take_profit = float(request.args.get('tp', 5.0))
        capital = float(request.args.get('capital', 100_000_000))
        mode = request.args.get('mode', 'single')  # 'single' hoặc 'multi'
        
        print(f"\n{'='*60}")
        print(f"📊 BACKTEST: {symbol} | {days} ngày | mode={mode}")
        print(f"{'='*60}")
        
        # Lấy data
        # +320 calendar days ~ 220 trading rows of warm-up for the 200-day ML window
        df = data_loader.get_stock_history(symbol, days=days + 320)
        if df is None or len(df) < 240:
            return jsonify({'error': f'Không đủ dữ liệu cho {symbol} ({len(df) if df is not None else 0} ngày)'}), 400
        
        if mode == 'multi':
            # Multi-range mode: chạy 4 bộ SL/TP hợp lý
            result = backtest_engine.run_multi_range(
                df=df, symbol=symbol,
                initial_capital=capital, days=days,
            )
            if result.get('best'):
                b = result['best']
                print(f"✅ Best range: {b.get('label')} SL={b.get('sl')}% TP={b.get('tp')}% | Alpha={b.get('alpha')}%")
            return jsonify(result)
        else:
            # Single mode
            result = backtest_engine.run(
                df=df, symbol=symbol,
                initial_capital=capital,
                use_ml=use_ml, use_ta=use_ta,
                stop_loss_pct=stop_loss, take_profit_pct=take_profit,
            )
            if 'error' in result:
                return jsonify(result), 400
            print(f"✅ Backtest {symbol}: Return={result['strategy_return_pct']}% | B&H={result['buyhold_return_pct']}% | Alpha={result['alpha']}%")
            return jsonify(result)
        
    except Exception as e:
        print(f"❌ Backtest error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ==================== ADMIN (RBAC: admin only) ====================

@app.route('/api/admin/audit-log')
@require_role(ROLE_ADMIN)
def admin_audit_log():
    """Xem các bản ghi audit gần nhất (admin)"""
    try:
        limit = int(request.args.get('limit', 100))
    except ValueError:
        return jsonify({'success': False, 'error': 'invalid_limit'}), 400
    g.audit_action = 'read_audit_log'
    entries = security.audit.tail(limit)
    return jsonify({'success': True, 'count': len(entries), 'entries': entries})


@app.route('/api/admin/users')
@require_role(ROLE_ADMIN)
def admin_list_users():
    """Danh sách tài khoản và role (admin)"""
    g.audit_action = 'list_users'
    users = db.list_users()
    for u in users:
        u['role'] = effective_role(u)
    return jsonify({'success': True, 'users': users})


@app.route('/api/admin/users/<username>/role', methods=['POST'])
@require_role(ROLE_ADMIN)
def admin_set_user_role(username: str):
    """Gán role viewer / analyst / admin cho tài khoản (admin)"""
    data = request.get_json(silent=True) or {}
    role = str(data.get('role', '')).lower()
    if role not in VALID_ROLES:
        return jsonify({'success': False, 'error': 'invalid_role', 'valid_roles': list(VALID_ROLES)}), 400
    g.audit_action = f'set_role:{username}:{role}'
    result = db.set_user_role(username, role)
    return jsonify(result), (200 if result.get('success') else 404)


@app.route('/api/openapi.json')
def openapi_spec():
    """OpenAPI specification generated from the registered Flask routes."""
    paths = {}
    for rule in app.url_map.iter_rules():
        rule_path = str(rule)
        if rule_path == '/static/<path:filename>' or rule_path in {'/api/openapi.json', '/api/docs'}:
            continue

        openapi_path = rule_path
        for part in rule.arguments:
            openapi_path = openapi_path.replace(f'<{part}>', f'{{{part}}}')

        methods = sorted(
            method for method in rule.methods
            if method not in {'HEAD', 'OPTIONS'}
        )
        parameters = [{
            'name': part,
            'in': 'path',
            'required': True,
            'schema': {'type': 'string'},
        } for part in rule.arguments]

        operations = paths.setdefault(openapi_path, {})
        for method in methods:
            if method.lower() in operations:
                continue  # duplicate registration: Flask dispatches to the first one
            view = app.view_functions.get(rule.endpoint)
            summary = (getattr(view, '__doc__', '') or rule.endpoint).strip().split('\n')[0]
            required_role = getattr(view, 'required_role', None)
            op = {
                'summary': summary,
                'parameters': parameters,
                'responses': {
                    '200': {'description': 'Successful response'},
                    '400': {'description': 'Invalid request'},
                    '401': {'description': 'Authentication required'},
                    '429': {'description': 'Rate limit exceeded'},
                    '500': {'description': 'Server error'},
                },
            }
            if required_role:
                op['security'] = [{'bearerAuth': []}]
                op['x-required-role'] = required_role
                op['responses']['403'] = {'description': f'Requires role {required_role}'}
            operations[method.lower()] = op

    return jsonify({
        'openapi': '3.0.3',
        'info': {
            'title': 'Vietnamese Stock Prediction API',
            'version': '1.0.0',
            'description': 'Market data, technical analysis, ML prediction, news, portfolio, chatbot and backtesting API.',
        },
        'servers': [{'url': '/'}],
        'components': {'securitySchemes': {'bearerAuth': {'type': 'http', 'scheme': 'bearer'}}},
        'paths': dict(sorted(paths.items())),
    })


@app.route('/api/docs')
def api_docs():
    """Interactive browser page listing all API endpoints."""
    html = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>API Documentation</title>
  <style>
    body { margin: 0; background: #0b1220; color: #e5edf7; font-family: Inter, Segoe UI, sans-serif; }
    header { padding: 22px 28px; background: #111b2e; border-bottom: 1px solid #263650; }
    h1 { margin: 0 0 6px; font-size: 24px; } #status { color: #91a4bf; font-size: 13px; }
    main { max-width: 1100px; margin: 0 auto; padding: 24px; }
    .toolbar { display: flex; gap: 10px; margin-bottom: 18px; }
    input { flex: 1; min-width: 180px; border: 1px solid #304460; background: #101a2b; color: #fff; border-radius: 8px; padding: 10px 12px; }
    button { border: 0; border-radius: 8px; background: #2f80ed; color: #fff; padding: 10px 14px; cursor: pointer; }
    .endpoint { border: 1px solid #263650; border-radius: 10px; margin: 9px 0; overflow: hidden; background: #101a2b; }
    .endpoint-head { display: flex; gap: 10px; align-items: center; padding: 12px 14px; cursor: pointer; }
    .method { min-width: 64px; text-align: center; border-radius: 5px; padding: 5px 7px; font-size: 12px; font-weight: 700; color: #07111f; background: #8bd3a8; }
    .method.post { background: #ffd166; } .method.put,.method.patch { background: #f4a261; } .method.delete { background: #ef767a; }
    .path { font-family: Consolas, monospace; color: #dce9fa; }
    .summary { margin-left: auto; color: #91a4bf; font-size: 13px; }
    .role { border: 1px solid #f4a261; color: #f4a261; border-radius: 999px; padding: 2px 9px; font-size: 11px; font-weight: 600; white-space: nowrap; }
    .details { display: none; border-top: 1px solid #263650; padding: 12px 14px; color: #b9c7da; }
    .endpoint.open .details { display: block; } code { background: #09101c; border-radius: 5px; padding: 2px 5px; }
  </style>
</head>
<body>
  <header><h1>Vietnamese Stock Prediction API</h1><div id="status">Loading endpoints...</div></header>
  <main>
    <div class="toolbar"><input id="search" placeholder="Search endpoint or summary"><button id="openapi">Open OpenAPI JSON</button></div>
    <div id="list"></div>
  </main>
  <script>
    const list = document.getElementById('list');
    const status = document.getElementById('status');
    document.getElementById('openapi').onclick = () => window.open('/api/openapi.json', '_blank');
    fetch('/api/openapi.json').then(r => r.json()).then(spec => {
      const rows = [];
      for (const [path, ops] of Object.entries(spec.paths)) {
        for (const [method, op] of Object.entries(ops)) rows.push({path, method, op});
      }
      status.textContent = `${rows.length} registered operations`;
      function render(filter='') {
        const needle = filter.toLowerCase();
        list.innerHTML = '';
        rows.filter(row => `${row.method} ${row.path} ${row.op.summary}`.toLowerCase().includes(needle)).forEach(row => {
          const div = document.createElement('div');
          div.className = 'endpoint';
          const params = (row.op.parameters || []).map(p => `<code>${p.name}</code> (${p.in}, required)`).join(', ') || 'None';
          div.innerHTML = `<div class="endpoint-head"><span class="method ${row.method}">${row.method.toUpperCase()}</span><span class="path">${row.path}</span><span class="summary">${row.op.summary || ''}</span>${row.op['x-required-role'] ? `<span class="role">role: ${row.op['x-required-role']}</span>` : ''}</div><div class="details"><b>Path parameters:</b> ${params}<br><b>Required role:</b> ${row.op['x-required-role'] || 'public / session'}<br><b>Response:</b> JSON</div>`;
          div.querySelector('.endpoint-head').onclick = () => div.classList.toggle('open');
          list.appendChild(div);
        });
      }
      document.getElementById('search').oninput = e => render(e.target.value);
      render();
    }).catch(() => { status.textContent = 'Unable to load API specification'; });
  </script>
</body>
</html>
"""
    return Response(html, mimetype='text/html')


if __name__ == '__main__':
    # Get port from environment or default to 5000
    port = int(os.environ.get('PORT', 5000))
    
    print(f"""
    ╔═══════════════════════════════════════════════════════════════╗
    ║                                                               ║
    ║   🎯 DỰ ĐOÁN CHỨNG KHOÁN VIỆT NAM (PREMIUM + AI EDITION)       ║
    ║   ─────────────────────────────────────────────────────────   ║
    ║   Server đang chạy tại: http://localhost:{port}                 ║
    ║   ✅ Technical Analysis: 7 chỉ báo kỹ thuật                  ║
    ║   ✅ ML Prediction: Random Forest + Gradient Boosting        ║
    ║   ✅ Sentiment Analysis: ChatGPT (GPT-4.5 mini)             ║
    ║   ✅ Fundamental Analysis: P/E, EPS, ROE, ROA, P/B          ║
    ║   ✅ vnstock_data Premium: Intraday + Price Depth            ║
    ║                                                               ║
    ║   API Endpoints mới:                                          ║
    ║   /api/full-analysis/<symbol> - Phân tích toàn diện          ║
    ║   /api/ml-predict/<symbol> - ML Prediction                   ║
    ║   /api/sentiment/<symbol> - Sentiment Analysis               ║
    ║   /api/fundamental/<symbol> - Fundamental Analysis           ║
    ║   /api/ai-status - Trạng thái AI modules                     ║
    ║   /api/set-openai-key - Cập nhật ChatGPT API key             ║
    ║                                                               ║
    ║   Nhấn Ctrl+C để dừng server                                  ║
    ║                                                               ║
    ╚═══════════════════════════════════════════════════════════════╝
    """)
    
    debug_env = os.environ.get('FLASK_DEBUG', '').strip().lower()
    debug = debug_env in ('1', 'true', 'yes', 'on')
    app.run(host='0.0.0.0', port=port, debug=debug, use_reloader=debug)
