"""
Backtest - tinh chỉnh warning_threshold_pct cho VÙNG VÀNG (BIG_UPDATE_TODO.md Phase 9:
"Backtest Yellow threshold values to avoid early false positives").

KHÔNG dùng chung với backtest_engine.py (dựng riêng cho P&L của hệ thống
PredictionEngine/ML cũ - không phù hợp câu hỏi ở đây, vốn là một câu hỏi về
CHẤT LƯỢNG TÍN HIỆU: "khi giá vào VÙNG VÀNG, nó có thực sự dẫn tới VÙNG XANH
trong X ngày tới hay không?").

Với mỗi threshold ứng viên, với mỗi lần chuyển PINK->YELLOW trong lịch sử:
- SUCCESS: đạt GREEN trong vòng LOOKAHEAD_DAYS ngày tới.
- FALSE POSITIVE: quay lại PINK (không qua GREEN) trong vòng LOOKAHEAD_DAYS ngày.
- INCONCLUSIVE: vẫn còn VÀNG khi hết cửa sổ theo dõi (không tính vào tỷ lệ).
"""

import sys
import os
sys.path.append(os.path.dirname(__file__))

from engines.supertrend_engine import SupertrendEngine, ZONE_GREEN, ZONE_YELLOW, ZONE_PINK
from stock_data_loader import StockDataLoader

CANDIDATE_THRESHOLDS = [1.5, 2.0, 2.5, 3.0]
LOOKAHEAD_DAYS = 10
HISTORY_DAYS = 500  # ~2 năm giao dịch

# Basket đa ngành, thanh khoản cao (giống watchlist scanner + test_xanh_hong_e2e.py)
SYMBOLS = [
    'VCB', 'BID', 'CTG', 'TCB', 'ACB',   # Ngân hàng
    'VIC', 'VHM', 'NVL', 'KDH',           # Bất động sản
    'HPG', 'HSG',                          # Thép
    'FPT', 'CMG',                          # Công nghệ
    'SSI', 'VND',                          # Chứng khoán
    'MWG', 'PNJ',                          # Bán lẻ
    'GAS', 'PLX',                          # Dầu khí
    'POW',                                 # Điện - Năng lượng
]


def evaluate_threshold(dfs_with_supertrend, threshold_pct):
    """dfs_with_supertrend: list of (symbol, df already run through calculate_supertrend())."""
    engine = SupertrendEngine()  # only used for .detect_zone(), stateless
    success = 0
    false_positive = 0
    inconclusive = 0
    bars_to_green = []

    for symbol, df_st in dfs_with_supertrend:
        df_zone = engine.detect_zone(df_st, warning_threshold_pct=threshold_pct)
        zones = df_zone['zone'].tolist()
        transitions = df_zone['zone_transition'].tolist()

        for i, t in enumerate(transitions):
            if t != f'{ZONE_PINK}->{ZONE_YELLOW}':
                continue

            outcome = 'inconclusive'
            bars = None
            for j in range(i + 1, min(i + 1 + LOOKAHEAD_DAYS, len(zones))):
                if zones[j] == ZONE_GREEN:
                    outcome = 'success'
                    bars = j - i
                    break
                if zones[j] == ZONE_PINK:
                    outcome = 'false_positive'
                    break
                # zones[j] == YELLOW -> keep scanning within the lookahead window

            if outcome == 'success':
                success += 1
                bars_to_green.append(bars)
            elif outcome == 'false_positive':
                false_positive += 1
            else:
                inconclusive += 1

    total_conclusive = success + false_positive
    success_rate = (success / total_conclusive * 100) if total_conclusive else 0.0
    avg_bars = (sum(bars_to_green) / len(bars_to_green)) if bars_to_green else None

    return {
        'threshold_pct': threshold_pct,
        'total_signals': success + false_positive + inconclusive,
        'success': success,
        'false_positive': false_positive,
        'inconclusive': inconclusive,
        'success_rate_pct': round(success_rate, 1),
        'avg_bars_to_green': round(avg_bars, 1) if avg_bars is not None else None,
    }


def main():
    print("=" * 78)
    print(f"BACKTEST: warning_threshold_pct cho VÙNG VÀNG ({len(SYMBOLS)} mã, "
          f"{HISTORY_DAYS} ngày lịch sử, lookahead {LOOKAHEAD_DAYS} phiên)")
    print("=" * 78)

    loader = StockDataLoader(source='KBS', use_premium=True)
    engine = SupertrendEngine()

    # Tính calculate_supertrend() MỘT LẦN cho mỗi mã (không phụ thuộc threshold),
    # rồi tái sử dụng cho cả 4 threshold - tránh gọi API lặp lại.
    dfs_with_supertrend = []
    for symbol in SYMBOLS:
        try:
            df = loader.get_stock_history(symbol, days=HISTORY_DAYS)
            if df is None or len(df) < 60:
                print(f"  [SKIP] {symbol}: không đủ dữ liệu")
                continue
            df_st = engine.calculate_supertrend(df)
            dfs_with_supertrend.append((symbol, df_st))
            print(f"  [OK] {symbol}: {len(df)} phiên")
        except Exception as e:
            print(f"  [WARN] {symbol}: {e}")
            continue

    if not dfs_with_supertrend:
        print("Không có dữ liệu để backtest - dừng.")
        sys.exit(1)

    print()
    print("=" * 78)
    print("KẾT QUẢ THEO THRESHOLD")
    print("=" * 78)
    print(f"{'Threshold':>10} {'Tổng tín hiệu':>14} {'Success':>9} {'False+':>8} "
          f"{'Chưa rõ':>9} {'Success%':>10} {'TB phiên->Xanh':>16}")
    print("-" * 78)

    results = []
    for t in CANDIDATE_THRESHOLDS:
        r = evaluate_threshold(dfs_with_supertrend, t)
        results.append(r)
        print(f"{r['threshold_pct']:>9}% {r['total_signals']:>14} {r['success']:>9} "
              f"{r['false_positive']:>8} {r['inconclusive']:>9} {r['success_rate_pct']:>9}% "
              f"{str(r['avg_bars_to_green']):>16}")

    print()
    print("=" * 78)
    print("KHUYẾN NGHỊ")
    print("=" * 78)

    # Ưu tiên success_rate cao NHƯNG loại các threshold có quá ít tín hiệu (< 5)
    # để tránh chọn một threshold "tốt" chỉ vì nó hiếm khi kích hoạt.
    MIN_SIGNALS = 5
    eligible = [r for r in results if r['total_signals'] >= MIN_SIGNALS]
    if not eligible:
        print(f"Không có threshold nào đạt tối thiểu {MIN_SIGNALS} tín hiệu trong mẫu này.")
        print("Cân nhắc mở rộng basket mã hoặc khoảng thời gian lịch sử.")
    else:
        best = max(eligible, key=lambda r: r['success_rate_pct'])
        print(f"Đề xuất: warning_threshold_pct = {best['threshold_pct']}%")
        print(f"  (success_rate={best['success_rate_pct']}%, "
              f"{best['total_signals']} tín hiệu, "
              f"TB {best['avg_bars_to_green']} phiên tới XANH)")
        print()
        print("Lưu ý: đây là kết quả trên 1 mẫu lịch sử tại 1 thời điểm - nên chạy lại")
        print("định kỳ (vd. mỗi quý) khi có thêm dữ liệu, không nên coi là số cố định vĩnh viễn.")


if __name__ == "__main__":
    main()
