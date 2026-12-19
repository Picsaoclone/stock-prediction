"""
Supertrend Zone Engine - Chiến lược "Vùng Xanh - Hồng" (Thehungstock / xanh hong.txt)

Mở rộng từ stock_prediction_app/supertrend_engine.py (bản gốc, giữ nguyên không đổi)
để thêm:
- VÙNG VÀNG (YELLOW): cảnh báo sắp vào vùng mua, khi giá còn đang trong xu hướng
  giảm (PINK) nhưng đã tới gần ngưỡng đảo chiều sang XANH (GREEN) trong phạm vi
  warning_threshold_pct.
- confidence_score và output shape khớp với BIG_UPDATE_PLAN.md / BIG_UPDATE_TODO.md.

Không phụ thuộc vnstock_ta (tránh vnii license gate làm crash trên Railway) -
toàn bộ tính toán ATR/Supertrend/Bollinger Bands là pandas thuần.
"""

import numpy as np
import pandas as pd

ZONE_GREEN = "GREEN"
ZONE_YELLOW = "YELLOW"
ZONE_PINK = "PINK"

ZONE_LABELS = {
    ZONE_GREEN: "VÙNG XANH MUA",
    ZONE_YELLOW: "VÙNG VÀNG CẢNH BÁO",
    ZONE_PINK: "VÙNG HỒNG BÁN",
}


class SupertrendEngine:
    """
    Tính toán Supertrend + Bollinger Bands để xác định:
    - VÙNG XANH (GREEN): Xu hướng tăng đã xác nhận (Mua)
    - VÙNG VÀNG (YELLOW): Xu hướng còn giảm nhưng giá đã áp sát ngưỡng đảo chiều (Cảnh báo)
    - VÙNG HỒNG (PINK): Xu hướng giảm đang hoạt động (Bán/Tránh)
    """

    def __init__(self, atr_period: int = 10, multiplier: float = 3.0):
        """
        Args:
            atr_period: Chu kỳ ATR (default: 10)
            multiplier: Hệ số nhân ATR (default: 3.0)
        """
        self.atr_period = atr_period
        self.multiplier = multiplier

    def calculate_atr(self, df: pd.DataFrame) -> pd.Series:
        """Tính Average True Range"""
        high = df['high']
        low = df['low']
        close = df['close']

        tr1 = high - low
        tr2 = (high - close.shift(1)).abs()
        tr3 = (low - close.shift(1)).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

        atr = tr.rolling(window=self.atr_period).mean()
        return atr

    def calculate_supertrend(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Tính toán Supertrend indicator

        Returns:
            DataFrame với các cột bổ sung:
            - supertrend_up: Vùng hỗ trợ (khi trend tăng)
            - supertrend_dn: Vùng kháng cự (khi trend giảm) - cũng là ngưỡng
              giá cần vượt qua để đảo chiều PINK -> GREEN
            - trend: 1 (tăng/xanh) hoặc -1 (giảm/hồng)
            - signal: 'BUY', 'SELL', hoặc None
        """
        df = df.copy()

        atr = self.calculate_atr(df)
        hl2 = (df['high'] + df['low']) / 2

        basic_upper = hl2 - (self.multiplier * atr)
        basic_lower = hl2 + (self.multiplier * atr)

        df['supertrend_up'] = 0.0
        df['supertrend_dn'] = 0.0
        df['trend'] = 1

        for i in range(1, len(df)):
            if df['close'].iloc[i - 1] > df['supertrend_up'].iloc[i - 1]:
                df.loc[df.index[i], 'supertrend_up'] = max(basic_upper.iloc[i], df['supertrend_up'].iloc[i - 1])
            else:
                df.loc[df.index[i], 'supertrend_up'] = basic_upper.iloc[i]

            if df['close'].iloc[i - 1] < df['supertrend_dn'].iloc[i - 1]:
                df.loc[df.index[i], 'supertrend_dn'] = min(basic_lower.iloc[i], df['supertrend_dn'].iloc[i - 1])
            else:
                df.loc[df.index[i], 'supertrend_dn'] = basic_lower.iloc[i]

            if df['trend'].iloc[i - 1] == -1 and df['close'].iloc[i] > df['supertrend_dn'].iloc[i - 1]:
                df.loc[df.index[i], 'trend'] = 1
            elif df['trend'].iloc[i - 1] == 1 and df['close'].iloc[i] < df['supertrend_up'].iloc[i - 1]:
                df.loc[df.index[i], 'trend'] = -1
            else:
                df.loc[df.index[i], 'trend'] = df['trend'].iloc[i - 1]

        df['signal'] = None
        df.loc[(df['trend'] == 1) & (df['trend'].shift(1) == -1), 'signal'] = 'BUY'
        df.loc[(df['trend'] == -1) & (df['trend'].shift(1) == 1), 'signal'] = 'SELL'

        return df

    def calculate_bollinger_bands(self, df: pd.DataFrame,
                                   length: int = 20,
                                   std_dev: float = 2.0,
                                   ma_type: str = 'SMA') -> pd.DataFrame:
        """Tính Bollinger Bands để tạo vùng màu (visualization)"""
        df = df.copy()
        close = df['close']

        if ma_type == 'EMA':
            basis = close.ewm(span=length, adjust=False).mean()
        elif ma_type == 'WMA':
            weights = np.arange(1, length + 1)
            basis = close.rolling(window=length).apply(
                lambda x: np.dot(x, weights) / weights.sum(), raw=True
            )
        else:  # SMA default
            basis = close.rolling(window=length).mean()

        std = close.rolling(window=length).std()
        df['bb_upper'] = basis + (std_dev * std)
        df['bb_middle'] = basis
        df['bb_lower'] = basis - (std_dev * std)

        return df

    def detect_zone(self, df: pd.DataFrame, warning_threshold_pct: float = 1.5) -> pd.DataFrame:
        """
        Thêm cột 'zone' (GREEN/YELLOW/PINK), 'green_trigger_level',
        'distance_to_green' (% - đã nhân 100) và 'zone_transition'
        (vd. 'PINK->YELLOW') vào df. Yêu cầu df đã qua calculate_supertrend().

        Args:
            warning_threshold_pct: % khoảng cách tới ngưỡng XANH để coi là
                VÀNG (default 1.5%). Backtest trên 20 mã/373 phiên
                (backtest_yellow_threshold.py) so sánh 1.5/2.0/2.5/3.0%:
                success rate (đạt XANH trong 10 phiên) = 43.6/41.4/38.0/33.7%,
                giảm đều khi threshold tăng -> 1.5% cho tỷ lệ thành công cao
                nhất với ít tín hiệu nhiễu hơn. Nên chạy lại backtest định kỳ
                khi có thêm dữ liệu, số này không cố định vĩnh viễn.
        """
        df = df.copy()

        # Ngưỡng giá cần vượt qua để đảo chiều PINK -> GREEN là supertrend_dn
        # (xem calculate_supertrend: trend==-1 và close > supertrend_dn(prev) -> trend=1)
        df['green_trigger_level'] = df['supertrend_dn']
        df['distance_to_green'] = (
            (df['close'] - df['green_trigger_level']).abs() / df['green_trigger_level']
        ) * 100

        warning_mask = df['distance_to_green'] <= warning_threshold_pct

        df['zone'] = np.where(
            df['trend'] == 1,
            ZONE_GREEN,
            np.where(warning_mask, ZONE_YELLOW, ZONE_PINK)
        )

        prev_zone = df['zone'].shift(1)
        df['zone_transition'] = None
        changed = (df['zone'] != prev_zone) & prev_zone.notna()
        df.loc[changed, 'zone_transition'] = prev_zone[changed] + '->' + df.loc[changed, 'zone']

        return df

    def calculate_confidence_score(self, df: pd.DataFrame, zone: str,
                                    entry_price: float = None) -> int:
        """
        Điểm tin cậy tín hiệu 0-100, theo công thức BIG_UPDATE_PLAN.md
        (mục "Supertrend Signal"), mở rộng cho 3 trạng thái.
        """
        if zone == ZONE_PINK:
            return 0

        score = 100 if zone == ZONE_GREEN else 55  # YELLOW: điểm cảnh báo vừa phải

        if zone == ZONE_GREEN:
            # Bonus nếu vừa mới chuyển sang XANH (fresh signal)
            if len(df) >= 2 and df['trend'].iloc[-2] == -1:
                score += 20

            # Penalty nếu giá đã đi quá xa so với entry (>15%)
            if entry_price:
                current_price = df['close'].iloc[-1]
                distance_from_entry = (current_price - entry_price) / entry_price
                if distance_from_entry > 0.15:
                    score -= 30

        return int(max(0, min(100, score)))

    def analyze_stock(self, df: pd.DataFrame, warning_threshold_pct: float = 1.5) -> dict:
        """
        Phân tích cổ phiếu và trả về tín hiệu + thông tin dashboard đầy đủ
        (bao gồm zone Vàng mới).
        """
        df = self.calculate_supertrend(df)
        df = self.calculate_bollinger_bands(df)
        df = self.detect_zone(df, warning_threshold_pct=warning_threshold_pct)

        latest = df.iloc[-1]
        zone = latest['zone']

        signal_rows = df[df['signal'].notna()]
        if len(signal_rows) > 0:
            latest_signal_row = signal_rows.iloc[-1]
            signal = latest_signal_row['signal']
            signal_date = latest_signal_row.get('time', latest_signal_row.name)

            if signal == 'BUY':
                entry = latest_signal_row['low']
                stop_loss = latest['supertrend_up']  # cập nhật động theo bar mới nhất
                take_profit = entry * 1.25  # +25%
            else:  # SELL
                entry = latest_signal_row['high']
                stop_loss = latest['supertrend_dn']
                take_profit = entry / 1.25  # -20%
        else:
            signal = None
            signal_date = None
            entry = None
            stop_loss = latest['supertrend_up'] if latest['trend'] == 1 else latest['supertrend_dn']
            take_profit = None

        current_price = latest['close']
        if entry and signal == 'BUY':
            pnl_pct = ((current_price / entry) - 1) * 100
        elif entry and signal == 'SELL':
            pnl_pct = ((entry / current_price) - 1) * 100
        else:
            pnl_pct = 0.0

        confidence_score = self.calculate_confidence_score(df, zone, entry_price=entry)

        if zone == ZONE_GREEN:
            zone_reason = "Xu hướng tăng đã xác nhận (giá đóng cửa vượt Supertrend)"
        elif zone == ZONE_YELLOW:
            zone_reason = (
                f"Giá đang cách ngưỡng vào Vùng Xanh khoảng "
                f"{latest['distance_to_green']:.2f}% (ngưỡng cảnh báo: {warning_threshold_pct}%)"
            )
        else:
            zone_reason = "Xu hướng giảm đang hoạt động (giá dưới Supertrend)"

        return {
            'zone': zone,
            'zone_label': ZONE_LABELS[zone],
            'zone_reason': zone_reason,
            'distance_to_green': round(float(latest['distance_to_green']), 2),
            'warning_threshold_pct': warning_threshold_pct,
            'signal': signal,
            'entry_price': entry,
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'support_resistance': stop_loss,
            'signal_date': signal_date,
            'current_price': current_price,
            'pnl_percent': pnl_pct,
            'confidence_score': confidence_score,
            'up_band': latest['supertrend_up'],
            'down_band': latest['supertrend_dn'],
            'bollinger_upper': latest['bb_upper'],
            'bollinger_middle': latest['bb_middle'],
            'bollinger_lower': latest['bb_lower'],
            'dataframe': df,  # Full data for charting
        }

    def scan_multiple_stocks(self, stocks_data: dict) -> pd.DataFrame:
        """Quét nhiều mã cổ phiếu, trả về bảng tổng hợp zone/signal/pnl"""
        results = []

        for symbol, df in stocks_data.items():
            try:
                analysis = self.analyze_stock(df)
                results.append({
                    'symbol': symbol,
                    'zone': analysis['zone'],
                    'signal': analysis['signal'],
                    'entry_price': analysis['entry_price'],
                    'current_price': analysis['current_price'],
                    'stop_loss': analysis['stop_loss'],
                    'take_profit': analysis['take_profit'],
                    'pnl_percent': analysis['pnl_percent'],
                    'confidence_score': analysis['confidence_score'],
                    'signal_date': analysis['signal_date'],
                })
            except Exception as e:
                print(f"Error analyzing {symbol}: {e}")
                continue

        return pd.DataFrame(results)


def get_zone_analysis(symbol: str, df: pd.DataFrame,
                       atr_period: int = 10,
                       multiplier: float = 3.0,
                       warning_threshold_pct: float = 1.5) -> dict:
    """
    Wrapper function để tích hợp vào Flask API - trả về dict JSON-serializable
    (trừ 'chart_data' phải build riêng từ full df nếu cần).

    Usage:
        from stock_data_loader import StockDataLoader
        from engines.supertrend_engine import get_zone_analysis

        loader = StockDataLoader(source='KBS', use_premium=True)
        df = loader.get_stock_history('VCB', days=100)
        analysis = get_zone_analysis('VCB', df)
    """
    engine = SupertrendEngine(atr_period=atr_period, multiplier=multiplier)
    result = engine.analyze_stock(df, warning_threshold_pct=warning_threshold_pct)

    full_df = result.pop('dataframe')

    return {
        'symbol': symbol,
        'zone': result['zone'],
        'zone_label': result['zone_label'],
        'zone_reason': result['zone_reason'],
        'distance_to_green': result['distance_to_green'],
        'warning_threshold_pct': result['warning_threshold_pct'],
        'trend': 1 if result['zone'] == ZONE_GREEN else -1,
        'signal': result['signal'],
        'entry_price': round(result['entry_price'], 2) if result['entry_price'] else None,
        'current_price': round(result['current_price'], 2),
        'stop_loss': round(result['stop_loss'], 2) if result['stop_loss'] is not None else None,
        'take_profit': round(result['take_profit'], 2) if result['take_profit'] else None,
        'pnl_percent': round(result['pnl_percent'], 2),
        'support_resistance': round(result['support_resistance'], 2) if result['support_resistance'] is not None else None,
        'signal_date': str(result['signal_date']) if result['signal_date'] else None,
        'confidence_score': result['confidence_score'],
        'up_band': round(result['up_band'], 2),
        'down_band': round(result['down_band'], 2),
        'bollinger_bands': {
            'upper': round(result['bollinger_upper'], 2),
            'middle': round(result['bollinger_middle'], 2),
            'lower': round(result['bollinger_lower'], 2),
        },
        '_dataframe': full_df,  # internal use only (chart_data building) - strip before jsonify
    }


if __name__ == "__main__":
    print("Supertrend Zone Engine - Test Module")
    print("Sử dụng module này cùng với StockDataLoader để phân tích")
    print("\nExample:")
    print("""
    from stock_data_loader import StockDataLoader
    from engines.supertrend_engine import get_zone_analysis

    loader = StockDataLoader(source='KBS', use_premium=True)
    df = loader.get_stock_history('VCB', days=100)
    analysis = get_zone_analysis('VCB', df)
    print(analysis)
    """)
