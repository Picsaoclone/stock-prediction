"""
Weight Calculator - Tổng hợp 3 điểm số (Supertrend, News, Sector) thành khuyến nghị cuối cùng
(BIG_UPDATE_TODO.md: luật riêng cho VÙNG VÀNG).

Trọng số là thông tin bảo mật của công ty nên KHÔNG nằm trong mã nguồn. Thứ tự đọc:
  1. biến môi trường ZONE_SCORE_WEIGHTS (JSON: {"supertrend": .., "news": .., "sector": ..});
  2. config/zone_weights.json (file trên server, đã loại khỏi git);
  3. config/zone_weights.example.json (trọng số bằng nhau cho môi trường phát triển).
"""

import json
import os

from engines.supertrend_engine import ZONE_GREEN, ZONE_YELLOW, ZONE_PINK

ZONE_MODULES = ("supertrend", "news", "sector")

_CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")
_PRIVATE_FILE = os.path.join(_CONFIG_DIR, "zone_weights.json")
_EXAMPLE_FILE = os.path.join(_CONFIG_DIR, "zone_weights.example.json")
_cache = {}

# Điểm cố định cho VÙNG VÀNG: "tích cực vừa phải, ưu tiên watchlist, thấp hơn XANH"
# (BIG_UPDATE_TODO.md Phase 2). Hằng số riêng để dễ tinh chỉnh sau khi backtest,
# dù giá trị hiện tại khớp với confidence_score mặc định của engines/supertrend_engine.py.
YELLOW_ZONE_SCORE = 55


def _normalise(weights: dict) -> dict:
    clean = {m: float(weights.get(m, 0.0)) for m in ZONE_MODULES}
    total = sum(clean.values())
    if any(w < 0 for w in clean.values()) or total <= 0:
        raise ValueError("zone weights must be non-negative and not all zero")
    return {m: w / total for m, w in clean.items()}


def load_zone_weights(force_reload: bool = False):
    """Trả về (weights, source); source là 'env', 'private' hoặc 'example'."""
    if _cache and not force_reload:
        return _cache["weights"], _cache["source"]
    raw_env = os.environ.get("ZONE_SCORE_WEIGHTS")
    if raw_env:
        weights, source = _normalise(json.loads(raw_env)), "env"
    elif os.path.exists(_PRIVATE_FILE):
        with open(_PRIVATE_FILE, encoding="utf-8") as f:
            weights, source = _normalise(json.load(f)), "private"
    else:
        if os.path.exists(_EXAMPLE_FILE):
            with open(_EXAMPLE_FILE, encoding="utf-8") as f:
                weights = _normalise(json.load(f))
        else:
            weights = {m: 1.0 / len(ZONE_MODULES) for m in ZONE_MODULES}
        source = "example"
        print("⚠️ [weight_calculator] Using example (equal) zone weights - configure ZONE_SCORE_WEIGHTS "
              "or config/zone_weights.json for production")
    _cache.update(weights=weights, source=source)
    return weights, source


def score_supertrend(supertrend_result: dict) -> int:
    """Điểm Supertrend 0-100. Dùng lại confidence_score đã tính sẵn trong
    engines/supertrend_engine.py (đã áp dụng đúng công thức GREEN=100(+20 fresh/-30
    xa entry)/YELLOW=55/PINK=0 từ BIG_UPDATE_PLAN.md) thay vì tính lại."""
    if not supertrend_result:
        return 0
    if 'confidence_score' in supertrend_result and supertrend_result['confidence_score'] is not None:
        return int(supertrend_result['confidence_score'])

    zone = supertrend_result.get('zone')
    if zone == ZONE_GREEN:
        return 100
    if zone == ZONE_YELLOW:
        return YELLOW_ZONE_SCORE
    return 0


def score_news(news_result: dict) -> int:
    """Điểm News Impact 0-100 (đã tính sẵn trong engines/news_impact_engine.py).
    Mặc định trung lập 50 khi không có dữ liệu."""
    if not news_result:
        return 50
    return int(round(news_result.get('news_score', 50)))


def score_sector(sector_result: dict) -> int:
    """Điểm Sector Wave 0-100 (đã tính sẵn trong engines/sector_wave_engine.py).
    Mặc định trung lập 50 khi không có dữ liệu."""
    if not sector_result or sector_result.get('insufficient_data'):
        return 50
    return int(round(sector_result.get('sector_score', 50)))


def get_recommendation_label(final_score: float, zone: str):
    """Trả về (recommendation, confidence). VÙNG VÀNG luôn có nhãn riêng, không
    rơi vào ngưỡng số chung (BIG_UPDATE_TODO.md: 'THEO DÕI SÁT / CHUẨN BỊ MUA'
    khi Yellow + tin/ngành hỗ trợ) - để user phân biệt được với "THEO DÕI" (điểm
    chung chung nhưng chưa rõ vùng)."""
    if zone == ZONE_YELLOW:
        return "THEO DÕI SÁT / CHUẨN BỊ MUA", "Trung bình"

    if final_score >= 75:
        return "MUA MẠNH", "Rất cao"
    if final_score >= 60:
        return "MUA", "Cao"
    if final_score >= 50:
        return "THEO DÕI", "Trung bình"
    if final_score >= 35:
        return "TRÁNH", "Thấp"
    return "BÁN/THOÁT", "Rất thấp"


def _build_reasons(supertrend_result: dict, news_result: dict, sector_result: dict, zone: str) -> list:
    reasons = []

    if zone == ZONE_GREEN:
        reasons.append("✅ Cổ phiếu đang trong VÙNG XANH (xu hướng tăng)")
    elif zone == ZONE_YELLOW:
        reasons.append("⚠️ Cổ phiếu đang trong VÙNG VÀNG (cảnh báo sắp vào vùng mua)")
    else:
        reasons.append("🔴 Cổ phiếu đang trong VÙNG HỒNG (xu hướng giảm)")

    news_score = score_news(news_result)
    if news_score >= 60:
        reasons.append(f"✅ Tin tức gần đây tích cực (score: {news_score}/100)")
    elif news_score <= 40:
        reasons.append(f"⚠️ Tin tức gần đây tiêu cực (score: {news_score}/100)")
    else:
        reasons.append(f"⚪ Tin tức trung lập (score: {news_score}/100)")

    sector_score = score_sector(sector_result)
    sector_name = (sector_result or {}).get('sector_name') or 'ngành'
    if sector_score > 70:
        reasons.append(f"✅ Ngành {sector_name} đang có sóng mạnh ({sector_score}/100)")
    elif sector_score >= 40:
        reasons.append(f"⚪ Ngành {sector_name} đang trong giai đoạn trung lập ({sector_score}/100)")
    else:
        reasons.append(f"⚠️ Ngành {sector_name} đang yếu ({sector_score}/100)")

    return reasons


def _fmt_vnd(value) -> str:
    try:
        return f"{float(value):,.0f} VNĐ"
    except (TypeError, ValueError):
        return "N/A"


def _build_action_items(supertrend_result: dict, zone: str) -> list:
    items = []
    if not supertrend_result:
        return items

    entry = supertrend_result.get('entry_price')
    stop_loss = supertrend_result.get('stop_loss')
    take_profit = supertrend_result.get('take_profit')
    current_price = supertrend_result.get('current_price')

    if zone == ZONE_GREEN:
        if entry:
            items.append(f"Mua quanh vùng giá: {_fmt_vnd(entry)}")
        if stop_loss:
            items.append(f"Stop loss: {_fmt_vnd(stop_loss)}")
        if take_profit:
            items.append(f"Target: {_fmt_vnd(take_profit)} (+25%)")
    elif zone == ZONE_YELLOW:
        items.append("Có thể chuẩn bị giải ngân từng phần (không phải tín hiệu mua chính thức)")
        if current_price:
            items.append(f"Theo dõi sát vùng giá hiện tại: {_fmt_vnd(current_price)}")
    else:
        items.append("Tránh mua mới / cân nhắc thoát vị thế hiện có")
        if stop_loss:
            items.append(f"Kháng cự gần nhất: {_fmt_vnd(stop_loss)}")

    return items


def calculate_final_score(supertrend_result: dict, news_result: dict = None, sector_result: dict = None) -> dict:
    """Tổng hợp 3 điểm số -> khuyến nghị cuối cùng.

    Args:
        supertrend_result: output của engines.supertrend_engine.get_zone_analysis()
        news_result: output của engines.news_impact_engine.aggregate_news_score() (optional)
        sector_result: output của engines.sector_wave_engine.get_sector_wave() (optional)
    """
    supertrend_result = supertrend_result or {}
    zone = supertrend_result.get('zone', ZONE_PINK)

    st_score = score_supertrend(supertrend_result)
    news_score = score_news(news_result)
    sector_score = score_sector(sector_result)

    weights, _source = load_zone_weights()
    st_weighted = round(st_score * weights["supertrend"], 1)
    news_weighted = round(news_score * weights["news"], 1)
    sector_weighted = round(sector_score * weights["sector"], 1)

    final_score = round(st_weighted + news_weighted + sector_weighted, 1)
    final_score = max(0.0, min(100.0, final_score))

    recommendation, confidence = get_recommendation_label(final_score, zone)

    return {
        'final_score': final_score,
        'zone': zone,
        'recommendation': recommendation,
        'confidence': confidence,
        'breakdown': {
            'supertrend': st_weighted,
            'news': news_weighted,
            'sector': sector_weighted,
        },
        'reasons': _build_reasons(supertrend_result, news_result, sector_result, zone),
        'action_items': _build_action_items(supertrend_result, zone),
    }


if __name__ == "__main__":
    print("Weight Calculator - Test Module")
    print("Example: python -c \"from scoring.weight_calculator import calculate_final_score; "
          "print(calculate_final_score({'zone':'GREEN','confidence_score':100,'entry_price':85500,"
          "'stop_loss':82300,'take_profit':106875,'current_price':87200}))\"")
