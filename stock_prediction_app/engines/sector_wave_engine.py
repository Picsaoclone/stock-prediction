"""
Sector Wave Engine - Nhận định sóng ngành (BIG_UPDATE_PLAN.md)

Dùng chung taxonomy ngành đã có trong company_meta_service (_normalize_industry_label /
_fallback_industry_by_symbol / _get_company_meta) thay vì tạo danh sách ngành song song
mới, để tránh lệch nhãn giữa News industry grouping và Sector Wave.

VCI (vnstock_data Listing.symbols_by_industries) là nguồn duy nhất hỗ trợ phân ngành ICB
đầy đủ (KBS không hỗ trợ - đã xác nhận qua nghiên cứu docs/vnstock-data). Nguồn này có
thể gián đoạn (rate limit / outage) nên luôn có fallback về danh sách tĩnh
(StockDataLoader.TOP_STOCKS + _fallback_industry_by_symbol) khi VCI lỗi, theo đúng yêu cầu
"Add fallback handling when sector mapping/data missing" trong BIG_UPDATE_TODO.md Phase 4.
"""

import time

from company_meta_service import _get_company_meta, _fallback_industry_by_symbol, _normalize_industry_label
from engines.supertrend_engine import get_zone_analysis, ZONE_GREEN
from stock_data_loader import StockDataLoader

# Cùng taxonomy với _normalize_industry_label (không phải danh sách prose trong
# BIG_UPDATE_PLAN.md, để nhất quán với phần News industry grouping đã có sẵn).
SECTOR_LIST = [
    "Ngân hàng", "Chứng khoán", "Bất động sản", "Thép",
    "Dầu khí", "Điện - Năng lượng", "Công nghệ", "Bán lẻ",
]

_SECTOR_MAP_CACHE_TTL = 24 * 3600  # Sector membership hiếm khi đổi
_SECTOR_SCORE_CACHE_TTL = 3600  # Hourly refresh theo BIG_UPDATE_PLAN.md

_sector_map_cache = {'data': None, 'cached_at': 0.0}
_sector_score_cache: dict = {}  # sector_name -> {'data': {...}, 'cached_at': ts}

_loader = StockDataLoader(source='KBS', use_premium=True)


def _fallback_symbol_universe() -> dict:
    """Sector map tĩnh dùng TOP_STOCKS + _fallback_industry_by_symbol khi VCI lỗi."""
    mapping: dict = {}
    for symbol in _loader.TOP_STOCKS:
        industry = _fallback_industry_by_symbol(symbol)
        if not industry:
            continue
        mapping.setdefault(industry, []).append(symbol)
    return mapping


def _build_sector_map_from_vci() -> dict:
    from vnstock_data import Listing
    listing = Listing(source='VCI')
    df = listing.symbols_by_industries(lang='vi')

    if df is None or 'icb_name2' not in df.columns or 'symbol' not in df.columns:
        raise ValueError("symbols_by_industries() thiếu cột symbol/icb_name2")

    mapping: dict = {}
    for _, row in df.iterrows():
        symbol = str(row.get('symbol') or '').strip().upper()
        raw_industry = str(row.get('icb_name2') or '').strip()
        if not symbol or not raw_industry:
            continue
        industry = _normalize_industry_label(raw_industry)
        mapping.setdefault(industry, []).append(symbol)

    if not mapping:
        raise ValueError("symbols_by_industries() trả về rỗng")
    return mapping


def _get_sector_map() -> dict:
    """{sector_name: [symbols]}, cache ~24h. Thử VCI trước, fallback tĩnh nếu lỗi."""
    now = time.time()
    cached = _sector_map_cache['data']
    if cached and (now - _sector_map_cache['cached_at']) < _SECTOR_MAP_CACHE_TTL:
        return cached

    try:
        mapping = _build_sector_map_from_vci()
    except Exception as e:
        print(f"⚠️ [sector_wave_engine] VCI symbols_by_industries() lỗi, dùng fallback tĩnh: {e}")
        mapping = _fallback_symbol_universe()

    _sector_map_cache['data'] = mapping
    _sector_map_cache['cached_at'] = now
    return mapping


def get_sector_stocks(sector_name: str) -> list:
    """Lấy danh sách mã thuộc 1 ngành."""
    mapping = _get_sector_map()
    return list(mapping.get(sector_name, []))


def get_stock_sector(symbol: str) -> str:
    """Lấy ngành của 1 mã - tái sử dụng _get_company_meta (đã có chain
    VCI Company.overview -> fallback tĩnh), không tự dò lại từ đầu."""
    meta = _get_company_meta(symbol)
    industry = meta.get('industry') or ''
    if industry:
        return industry
    return _fallback_industry_by_symbol(symbol) or "Thị trường chung"


def _stock_snapshot(symbol: str, days: int = 100):
    """Fetch lịch sử giá 1 lần, trả về zone (Supertrend) + momentum 5d/20d.
    Dùng chung cho green_ratio/momentum/top-performers để tránh gọi API lặp lại."""
    try:
        df = _loader.get_stock_history(symbol, days=days)
        if df is None or len(df) < 25:
            return None
        close = df['close']
        zone_result = get_zone_analysis(symbol, df)
        change_5d = round(((close.iloc[-1] / close.iloc[-6]) - 1) * 100, 2) if len(close) > 5 else 0.0
        change_20d = round(((close.iloc[-1] / close.iloc[-21]) - 1) * 100, 2) if len(close) > 20 else 0.0
        return {
            'symbol': symbol,
            'zone': zone_result['zone'],
            'change_5d': change_5d,
            'change_20d': change_20d,
        }
    except Exception as e:
        print(f"⚠️ [sector_wave_engine] snapshot error {symbol}: {e}")
        return None


def calculate_green_ratio(stock_list: list) -> float:
    """% mã trong VÙNG XANH (0.0 - 1.0)."""
    snapshots = [s for s in (_stock_snapshot(sym) for sym in stock_list) if s]
    if not snapshots:
        return 0.0
    return round(sum(1 for s in snapshots if s['zone'] == ZONE_GREEN) / len(snapshots), 4)


def calculate_sector_momentum(stock_list: list, period: int = 5) -> float:
    """Momentum trung bình (%) trong `period` ngày, dùng KBS (rẻ hơn VCI)."""
    if not stock_list:
        return 0.0
    changes = []
    for symbol in stock_list:
        try:
            df = _loader.get_stock_history(symbol, days=period + 15)
            if df is None or len(df) <= period:
                continue
            close = df['close']
            changes.append(((close.iloc[-1] / close.iloc[-(period + 1)]) - 1) * 100)
        except Exception:
            continue
    return round(sum(changes) / len(changes), 2) if changes else 0.0


def _normalize_momentum(momentum_5d: float) -> float:
    """Map momentum% vào thang 0-100 (clamp ở +/-10%)."""
    return max(0.0, min(100.0, (momentum_5d + 10.0) / 20.0 * 100.0))


def _compute_sector_score(sector_name: str, stock_list: list) -> dict:
    """Tính sector_score cho 1 ngành - fetch lịch sử giá MỖI MÃ ĐÚNG 1 LẦN
    (dùng chung cho green_ratio + momentum + top/bottom performers)."""
    snapshots = [s for s in (_stock_snapshot(sym) for sym in stock_list) if s]

    if not snapshots:
        # No member data (e.g. a symbol outside the sector map). Mark the module as
        # unavailable so the unified score redistributes its weight, instead of
        # casting a strongly bearish vote (score 0 -> -80 on the module scale).
        return {
            'sector_name': sector_name,
            'sector_score': 50,
            'insufficient_data': True,
            'wave_status': 'N/A',
            'green_ratio': 0.0,
            'momentum_5d': 0.0,
            'momentum_20d': 0.0,
            'top_performers': [],
            'bottom_performers': [],
            'recommendation': 'Không đủ dữ liệu để đánh giá ngành này',
        }

    green_ratio = round(sum(1 for s in snapshots if s['zone'] == ZONE_GREEN) / len(snapshots), 4)
    momentum_5d = round(sum(s['change_5d'] for s in snapshots) / len(snapshots), 2)
    momentum_20d = round(sum(s['change_20d'] for s in snapshots) / len(snapshots), 2)

    normalized_momentum = _normalize_momentum(momentum_5d)
    # sector_score = (green_ratio * 0.6) + (normalize(momentum) * 0.4), theo BIG_UPDATE_PLAN.md
    sector_score = round((green_ratio * 100 * 0.6) + (normalized_momentum * 0.4), 1)

    if sector_score > 70:
        wave_status = 'STRONG'
        recommendation = 'Ngành đang hot, ưu tiên MUA mã trong ngành này'
    elif sector_score >= 40:
        wave_status = 'NEUTRAL'
        recommendation = 'Theo dõi, chờ breakout'
    else:
        wave_status = 'WEAK'
        recommendation = 'Tránh mua, cân nhắc BÁN nếu đang hold'

    performers_sorted = sorted(snapshots, key=lambda s: s['change_5d'], reverse=True)
    top_performers = [{'symbol': s['symbol'], 'change_5d': s['change_5d']} for s in performers_sorted[:5]]
    bottom_performers = [{'symbol': s['symbol'], 'change_5d': s['change_5d']} for s in performers_sorted[-5:][::-1]]

    return {
        'sector_name': sector_name,
        'sector_score': sector_score,
        'wave_status': wave_status,
        'green_ratio': green_ratio,
        'momentum_5d': momentum_5d,
        'momentum_20d': momentum_20d,
        'top_performers': top_performers,
        'bottom_performers': bottom_performers,
        'recommendation': recommendation,
    }


def _get_or_compute_sector_score(sector_name: str) -> dict:
    now = time.time()
    cached = _sector_score_cache.get(sector_name)
    if cached and (now - cached['cached_at']) < _SECTOR_SCORE_CACHE_TTL:
        return cached['data']

    stock_list = get_sector_stocks(sector_name)
    data = _compute_sector_score(sector_name, stock_list)
    _sector_score_cache[sector_name] = {'data': data, 'cached_at': now}
    return data


def rank_sectors() -> list:
    """Tính sector_score cho TẤT CẢ ngành trong SECTOR_LIST (cache theo giờ)."""
    return [_get_or_compute_sector_score(s) for s in SECTOR_LIST]


def get_sector_wave(symbol: str = None, sector: str = None) -> dict:
    """Flask-ready wrapper - truyền `sector` trực tiếp hoặc `symbol` để tự dò ngành."""
    if not sector:
        if not symbol:
            raise ValueError("get_sector_wave() cần 'symbol' hoặc 'sector'")
        sector = get_stock_sector(symbol) or "Thị trường chung"
    return _get_or_compute_sector_score(sector)


if __name__ == "__main__":
    print("Sector Wave Engine - Test Module")
    print("Example: python -c \"from engines.sector_wave_engine import get_sector_wave; print(get_sector_wave(symbol='VCB'))\"")
