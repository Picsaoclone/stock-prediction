"""
Stock Prediction Engine - Hệ thống phân tích và dự đoán chứng khoán
Sử dụng kết hợp nhiều chỉ báo kỹ thuật để đưa ra khuyến nghị MUA/BÁN/GIỮ
"""

import pandas as pd
import numpy as np
from scoring.private_weights import get_weights as _private_weights
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional
from enum import Enum


class Signal(Enum):
    """Tín hiệu giao dịch"""
    STRONG_BUY = "MUA MẠNH"
    BUY = "MUA"
    HOLD = "GIỮ"
    SELL = "BÁN"
    STRONG_SELL = "BÁN MẠNH"


@dataclass
class PredictionResult:
    """Kết quả dự đoán"""
    symbol: str
    signal: Signal
    confidence: float  # 0-100%
    trend_direction: str  # "UP", "DOWN", "SIDEWAY"
    indicators: Dict[str, dict]
    reasons: List[str]
    predicted_change: float  # % thay đổi dự đoán
    risk_level: str  # "THẤP", "TRUNG BÌNH", "CAO"
    timestamp: datetime


class TechnicalIndicators:
    """Tính toán các chỉ báo kỹ thuật"""
    
    @staticmethod
    def sma(data: pd.Series, period: int) -> pd.Series:
        """Simple Moving Average"""
        return data.rolling(window=period).mean()
    
    @staticmethod
    def ema(data: pd.Series, period: int) -> pd.Series:
        """Exponential Moving Average"""
        return data.ewm(span=period, adjust=False).mean()
    
    @staticmethod
    def rsi(data: pd.Series, period: int = 14) -> pd.Series:
        """Relative Strength Index"""
        delta = data.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))
    
    @staticmethod
    def macd(data: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Moving Average Convergence Divergence"""
        ema_fast = data.ewm(span=fast, adjust=False).mean()
        ema_slow = data.ewm(span=slow, adjust=False).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        histogram = macd_line - signal_line
        return macd_line, signal_line, histogram
    
    @staticmethod
    def bollinger_bands(data: pd.Series, period: int = 20, std_dev: int = 2) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Bollinger Bands"""
        middle = data.rolling(window=period).mean()
        std = data.rolling(window=period).std()
        upper = middle + (std * std_dev)
        lower = middle - (std * std_dev)
        return upper, middle, lower
    
    @staticmethod
    def stochastic(high: pd.Series, low: pd.Series, close: pd.Series, 
                   k_period: int = 14, d_period: int = 3) -> Tuple[pd.Series, pd.Series]:
        """Stochastic Oscillator"""
        lowest_low = low.rolling(window=k_period).min()
        highest_high = high.rolling(window=k_period).max()
        k = 100 * (close - lowest_low) / (highest_high - lowest_low)
        d = k.rolling(window=d_period).mean()
        return k, d
    
    @staticmethod
    def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
        """Average True Range - Đo lường biến động"""
        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(window=period).mean()
    
    @staticmethod
    def adx(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
        """Average Directional Index - Đo lường cường độ xu hướng"""
        plus_dm = high.diff()
        minus_dm = low.diff()
        plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0)
        minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0)
        
        tr = TechnicalIndicators.atr(high, low, close, 1)
        atr = tr.rolling(window=period).mean()
        
        plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
        minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
        
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
        adx = dx.rolling(window=period).mean()
        return adx
    
    @staticmethod
    def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
        """On-Balance Volume - Khối lượng cân bằng"""
        return (np.sign(close.diff()) * volume).fillna(0).cumsum()
    
    @staticmethod
    def vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series) -> pd.Series:
        """Volume Weighted Average Price"""
        typical_price = (high + low + close) / 3
        return (typical_price * volume).cumsum() / volume.cumsum()


class PredictionEngine:
    """
    Hệ thống phân tích và dự đoán chứng khoán
    Kết hợp nhiều chỉ báo kỹ thuật để đưa ra khuyến nghị
    """
    
    def __init__(self):
        self.indicators = TechnicalIndicators()
        # Trọng số cho từng chỉ báo (điều chỉnh dựa trên backtesting; lưu trong cấu hình riêng)
        self.weights = _private_weights('ta_indicators', ('rsi', 'macd', 'bollinger', 'stochastic', 'trend_ma', 'volume', 'adx'))
    
    def analyze(self, df: pd.DataFrame, symbol: str) -> PredictionResult:
        """
        Phân tích toàn diện một mã chứng khoán
        
        Args:
            df: DataFrame với các cột: time, open, high, low, close, volume
            symbol: Mã chứng khoán
            
        Returns:
            PredictionResult với khuyến nghị và các chỉ số
        """
        if len(df) < 50:
            raise ValueError("Cần ít nhất 50 ngày dữ liệu để phân tích")
        
        # Đảm bảo dữ liệu đã sắp xếp theo thời gian
        df = df.sort_values('time').reset_index(drop=True)
        
        close = df['close']
        high = df['high']
        low = df['low']
        volume = df['volume']
        
        # Tính toán các chỉ báo
        indicators = {}
        signals = {}
        reasons = []
        
        # 1. RSI Analysis
        rsi = self.indicators.rsi(close, 14)
        current_rsi = rsi.iloc[-1]
        indicators['rsi'] = {'value': round(current_rsi, 2), 'status': 'neutral'}
        
        if current_rsi < 30:
            signals['rsi'] = 2  # Strong buy
            indicators['rsi']['status'] = 'oversold'
            reasons.append("RSI quá bán (< 30): Tín hiệu mua mạnh")
        elif current_rsi < 40:
            signals['rsi'] = 1  # Buy
            indicators['rsi']['status'] = 'oversold'
            reasons.append("RSI thấp (30-40): Tín hiệu mua")
        elif current_rsi > 70:
            signals['rsi'] = -2  # Strong sell
            indicators['rsi']['status'] = 'overbought'
            reasons.append("RSI quá mua (> 70): Tín hiệu bán mạnh")
        elif current_rsi > 60:
            signals['rsi'] = -1  # Sell
            indicators['rsi']['status'] = 'overbought'
            reasons.append("RSI cao (60-70): Tín hiệu bán")
        else:
            signals['rsi'] = 0
            indicators['rsi']['status'] = 'neutral'
        
        # 2. MACD Analysis
        macd_line, signal_line, histogram = self.indicators.macd(close)
        current_macd = macd_line.iloc[-1]
        current_signal = signal_line.iloc[-1]
        prev_macd = macd_line.iloc[-2]
        prev_signal = signal_line.iloc[-2]
        
        indicators['macd'] = {
            'macd': round(current_macd, 2),
            'signal': round(current_signal, 2),
            'histogram': round(histogram.iloc[-1], 2),
            'status': 'neutral'
        }
        
        # MACD crossover
        if prev_macd < prev_signal and current_macd > current_signal:
            signals['macd'] = 2  # Golden cross
            indicators['macd']['status'] = 'bullish_cross'
            reasons.append("MACD cắt lên Signal: Tín hiệu mua mạnh")
        elif prev_macd > prev_signal and current_macd < current_signal:
            signals['macd'] = -2  # Death cross
            indicators['macd']['status'] = 'bearish_cross'
            reasons.append("MACD cắt xuống Signal: Tín hiệu bán mạnh")
        elif current_macd > current_signal:
            signals['macd'] = 1
            indicators['macd']['status'] = 'bullish'
            reasons.append("MACD trên Signal: Xu hướng tăng")
        elif current_macd < current_signal:
            signals['macd'] = -1
            indicators['macd']['status'] = 'bearish'
            reasons.append("MACD dưới Signal: Xu hướng giảm")
        else:
            signals['macd'] = 0
        
        # 3. Bollinger Bands Analysis
        upper, middle, lower = self.indicators.bollinger_bands(close)
        current_close = close.iloc[-1]
        current_upper = upper.iloc[-1]
        current_lower = lower.iloc[-1]
        
        bb_position = (current_close - current_lower) / (current_upper - current_lower) * 100
        indicators['bollinger'] = {
            'upper': round(current_upper, 2),
            'middle': round(middle.iloc[-1], 2),
            'lower': round(current_lower, 2),
            'position': round(bb_position, 2),
            'status': 'neutral'
        }
        
        if current_close < current_lower:
            signals['bollinger'] = 2
            indicators['bollinger']['status'] = 'below_lower'
            reasons.append("Giá dưới dải Bollinger dưới: Có thể hồi phục")
        elif current_close > current_upper:
            signals['bollinger'] = -2
            indicators['bollinger']['status'] = 'above_upper'
            reasons.append("Giá trên dải Bollinger trên: Có thể điều chỉnh")
        elif bb_position < 20:
            signals['bollinger'] = 1
            indicators['bollinger']['status'] = 'near_lower'
            reasons.append("Giá gần dải Bollinger dưới: Có thể mua")
        elif bb_position > 80:
            signals['bollinger'] = -1
            indicators['bollinger']['status'] = 'near_upper'
            reasons.append("Giá gần dải Bollinger trên: Cẩn thận")
        else:
            signals['bollinger'] = 0
        
        # 4. Stochastic Analysis
        stoch_k, stoch_d = self.indicators.stochastic(high, low, close)
        current_k = stoch_k.iloc[-1]
        current_d = stoch_d.iloc[-1]
        prev_k = stoch_k.iloc[-2]
        prev_d = stoch_d.iloc[-2]
        
        indicators['stochastic'] = {
            'k': round(current_k, 2),
            'd': round(current_d, 2),
            'status': 'neutral'
        }
        
        if current_k < 20 and prev_k < prev_d and current_k > current_d:
            signals['stochastic'] = 2
            indicators['stochastic']['status'] = 'oversold_cross'
            reasons.append("Stochastic quá bán + cắt lên: Mua mạnh")
        elif current_k > 80 and prev_k > prev_d and current_k < current_d:
            signals['stochastic'] = -2
            indicators['stochastic']['status'] = 'overbought_cross'
            reasons.append("Stochastic quá mua + cắt xuống: Bán mạnh")
        elif current_k < 20:
            signals['stochastic'] = 1
            indicators['stochastic']['status'] = 'oversold'
            reasons.append("Stochastic quá bán: Có thể mua")
        elif current_k > 80:
            signals['stochastic'] = -1
            indicators['stochastic']['status'] = 'overbought'
            reasons.append("Stochastic quá mua: Có thể bán")
        else:
            signals['stochastic'] = 0
        
        # 5. Moving Average Trend Analysis
        sma_20 = self.indicators.sma(close, 20)
        sma_50 = self.indicators.sma(close, 50)
        ema_12 = self.indicators.ema(close, 12)
        
        indicators['moving_averages'] = {
            'sma_20': round(sma_20.iloc[-1], 2),
            'sma_50': round(sma_50.iloc[-1], 2),
            'ema_12': round(ema_12.iloc[-1], 2),
            'price_vs_sma20': round((current_close / sma_20.iloc[-1] - 1) * 100, 2),
            'status': 'neutral'
        }
        
        # Golden/Death cross
        prev_sma20 = sma_20.iloc[-2]
        prev_sma50 = sma_50.iloc[-2]
        
        if prev_sma20 < prev_sma50 and sma_20.iloc[-1] > sma_50.iloc[-1]:
            signals['trend_ma'] = 2
            indicators['moving_averages']['status'] = 'golden_cross'
            reasons.append("Golden Cross (SMA20 cắt lên SMA50): Mua mạnh")
        elif prev_sma20 > prev_sma50 and sma_20.iloc[-1] < sma_50.iloc[-1]:
            signals['trend_ma'] = -2
            indicators['moving_averages']['status'] = 'death_cross'
            reasons.append("Death Cross (SMA20 cắt xuống SMA50): Bán mạnh")
        elif current_close > sma_20.iloc[-1] > sma_50.iloc[-1]:
            signals['trend_ma'] = 1
            indicators['moving_averages']['status'] = 'uptrend'
            reasons.append("Giá > SMA20 > SMA50: Xu hướng tăng")
        elif current_close < sma_20.iloc[-1] < sma_50.iloc[-1]:
            signals['trend_ma'] = -1
            indicators['moving_averages']['status'] = 'downtrend'
            reasons.append("Giá < SMA20 < SMA50: Xu hướng giảm")
        else:
            signals['trend_ma'] = 0
        
        # 6. Volume Analysis
        avg_volume = volume.rolling(window=20).mean()
        current_volume = volume.iloc[-1]
        volume_ratio = current_volume / avg_volume.iloc[-1]
        
        # OBV trend
        obv = self.indicators.obv(close, volume)
        obv_sma = self.indicators.sma(obv, 20)
        
        indicators['volume'] = {
            'current': int(current_volume),
            'avg_20': int(avg_volume.iloc[-1]),
            'ratio': round(volume_ratio, 2),
            'obv_trend': 'up' if obv.iloc[-1] > obv_sma.iloc[-1] else 'down',
            'status': 'neutral'
        }
        
        if volume_ratio > 2 and close.iloc[-1] > close.iloc[-2]:
            signals['volume'] = 2
            indicators['volume']['status'] = 'high_bullish'
            reasons.append("Khối lượng cao + giá tăng: Xác nhận mua")
        elif volume_ratio > 2 and close.iloc[-1] < close.iloc[-2]:
            signals['volume'] = -2
            indicators['volume']['status'] = 'high_bearish'
            reasons.append("Khối lượng cao + giá giảm: Xác nhận bán")
        elif volume_ratio > 1.5:
            signals['volume'] = 1 if close.iloc[-1] > close.iloc[-2] else -1
            indicators['volume']['status'] = 'above_average'
        else:
            signals['volume'] = 0
        
        # 7. ADX - Trend Strength
        adx = self.indicators.adx(high, low, close)
        current_adx = adx.iloc[-1]
        
        indicators['adx'] = {
            'value': round(current_adx, 2),
            'status': 'neutral'
        }
        
        if current_adx > 40:
            indicators['adx']['status'] = 'strong_trend'
            reasons.append(f"ADX = {round(current_adx, 1)}: Xu hướng rất mạnh")
        elif current_adx > 25:
            indicators['adx']['status'] = 'trend'
            reasons.append(f"ADX = {round(current_adx, 1)}: Xu hướng đang hình thành")
        else:
            indicators['adx']['status'] = 'range'
            reasons.append(f"ADX = {round(current_adx, 1)}: Thị trường đi ngang")
        
        # Tính điểm tổng hợp
        total_score = sum(
            signals.get(key, 0) * self.weights.get(key, 0.1)
            for key in signals
        )
        
        # Normalize score to -100 to 100
        max_possible = sum(2 * w for w in self.weights.values())
        normalized_score = (total_score / max_possible) * 100
        
        # Xác định tín hiệu cuối cùng
        if normalized_score >= 60:
            final_signal = Signal.STRONG_BUY
        elif normalized_score >= 25:
            final_signal = Signal.BUY
        elif normalized_score <= -60:
            final_signal = Signal.STRONG_SELL
        elif normalized_score <= -25:
            final_signal = Signal.SELL
        else:
            final_signal = Signal.HOLD
        
        # Tính confidence dựa trên sự đồng thuận của các chỉ báo
        positive_signals = sum(1 for s in signals.values() if s > 0)
        negative_signals = sum(1 for s in signals.values() if s < 0)
        total_signals = len(signals)
        
        if final_signal in [Signal.STRONG_BUY, Signal.BUY]:
            confidence = (positive_signals / total_signals) * 100
        elif final_signal in [Signal.STRONG_SELL, Signal.SELL]:
            confidence = (negative_signals / total_signals) * 100
        else:
            # For HOLD, confidence is based on how neutral everything is
            neutral_signals = sum(1 for s in signals.values() if s == 0)
            confidence = 50 + (neutral_signals / total_signals) * 30
        
        # Xác định xu hướng
        if normalized_score > 15:
            trend_direction = "UP"
        elif normalized_score < -15:
            trend_direction = "DOWN"
        else:
            trend_direction = "SIDEWAY"
        
        # Dự đoán % thay đổi trong 5-10 phiên tới
        # Dựa trên ATR (biên độ giao động) và xu hướng hiện tại
        atr = self.indicators.atr(high, low, close)
        atr_percent = (atr.iloc[-1] / current_close) * 100
        
        # Tính momentum gần đây (5 phiên)
        recent_change = ((close.iloc[-1] / close.iloc[-5]) - 1) * 100 if len(close) >= 5 else 0
        
        # Dự đoán = trọng số của score và momentum gần đây
        if trend_direction == "UP":
            # Xu hướng tăng: dự đoán tăng thêm 1-3% trong 5 phiên
            predicted_change = min(atr_percent * 0.5, 3.0) + (normalized_score / 50)
        elif trend_direction == "DOWN":
            # Xu hướng giảm: dự đoán giảm 1-3%
            predicted_change = max(-atr_percent * 0.5, -3.0) + (normalized_score / 50)
        else:
            # Sideway: dự đoán dao động trong biên độ nhỏ
            predicted_change = recent_change * 0.3  # Có thể tiếp tục xu hướng ngắn hạn
        
        # Đánh giá rủi ro
        volatility = close.pct_change().std() * 100
        if volatility > 3:
            risk_level = "CAO"
        elif volatility > 1.5:
            risk_level = "TRUNG BÌNH"
        else:
            risk_level = "THẤP"
        
        return PredictionResult(
            symbol=symbol,
            signal=final_signal,
            confidence=round(confidence, 1),
            trend_direction=trend_direction,
            indicators=indicators,
            reasons=reasons,
            predicted_change=round(predicted_change, 2),
            risk_level=risk_level,
            timestamp=datetime.now()
        )
    
    def get_market_overview(self, vn30_data: Dict[str, pd.DataFrame]) -> Dict:
        """
        Phân tích tổng quan thị trường từ VN30
        
        Args:
            vn30_data: Dict mapping symbol -> DataFrame
            
        Returns:
            Market overview với khuyến nghị
        """
        bullish_count = 0
        bearish_count = 0
        neutral_count = 0
        
        stock_analyses = []
        
        for symbol, df in vn30_data.items():
            try:
                result = self.analyze(df, symbol)
                stock_analyses.append({
                    'symbol': symbol,
                    'signal': result.signal.value,
                    'confidence': result.confidence,
                    'trend': result.trend_direction
                })
                
                if result.signal in [Signal.STRONG_BUY, Signal.BUY]:
                    bullish_count += 1
                elif result.signal in [Signal.STRONG_SELL, Signal.SELL]:
                    bearish_count += 1
                else:
                    neutral_count += 1
            except Exception as e:
                continue
        
        total = bullish_count + bearish_count + neutral_count
        
        if bullish_count > bearish_count * 1.5:
            market_trend = "TĂNG"
            market_signal = "Nên MUA"
        elif bearish_count > bullish_count * 1.5:
            market_trend = "GIẢM"
            market_signal = "Nên BÁN"
        else:
            market_trend = "ĐI NGANG"
            market_signal = "NÊN GIỮ"
        
        return {
            'market_trend': market_trend,
            'market_signal': market_signal,
            'bullish_stocks': bullish_count,
            'bearish_stocks': bearish_count,
            'neutral_stocks': neutral_count,
            'bullish_percent': round(bullish_count / total * 100, 1) if total > 0 else 0,
            'bearish_percent': round(bearish_count / total * 100, 1) if total > 0 else 0,
            'stock_analyses': sorted(stock_analyses, key=lambda x: x['confidence'], reverse=True)
        }


# Singleton instance
engine = PredictionEngine()
