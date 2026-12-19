"""
Supertrend Engine - Xác định xu hướng và vùng Xanh/Hồng
Tích hợp chiến lược Thehungstock vào hệ thống
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Optional
from datetime import datetime


class SupertrendEngine:
    """
    Tính toán Supertrend indicator để xác định:
    - VÙNG XANH: Xu hướng tăng (Mua)
    - VÙNG HỒNG: Xu hướng giảm (Bán)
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
        
        # True Range
        tr1 = high - low
        tr2 = abs(high - close.shift(1))
        tr3 = abs(low - close.shift(1))
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        # ATR
        atr = tr.rolling(window=self.atr_period).mean()
        return atr
    
    def calculate_supertrend(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Tính toán Supertrend indicator
        
        Returns:
            DataFrame với các cột:
            - supertrend_up: Vùng hỗ trợ
            - supertrend_dn: Vùng kháng cự  
            - trend: 1 (tăng/xanh) hoặc -1 (giảm/hồng)
            - signal: 'BUY', 'SELL', hoặc None
        """
        df = df.copy()
        
        # Tính ATR
        atr = self.calculate_atr(df)
        
        # HL/2 source
        hl2 = (df['high'] + df['low']) / 2
        
        # Tính basic bands
        basic_upper = hl2 - (self.multiplier * atr)
        basic_lower = hl2 + (self.multiplier * atr)
        
        # Initialize
        df['supertrend_up'] = 0.0
        df['supertrend_dn'] = 0.0
        df['trend'] = 1
        
        # Calculate Supertrend
        for i in range(1, len(df)):
            # Upper band
            if df['close'].iloc[i-1] > df['supertrend_up'].iloc[i-1]:
                df.loc[df.index[i], 'supertrend_up'] = max(basic_upper.iloc[i], df['supertrend_up'].iloc[i-1])
            else:
                df.loc[df.index[i], 'supertrend_up'] = basic_upper.iloc[i]
            
            # Lower band
            if df['close'].iloc[i-1] < df['supertrend_dn'].iloc[i-1]:
                df.loc[df.index[i], 'supertrend_dn'] = min(basic_lower.iloc[i], df['supertrend_dn'].iloc[i-1])
            else:
                df.loc[df.index[i], 'supertrend_dn'] = basic_lower.iloc[i]
            
            # Determine trend
            if df['trend'].iloc[i-1] == -1 and df['close'].iloc[i] > df['supertrend_dn'].iloc[i-1]:
                df.loc[df.index[i], 'trend'] = 1
            elif df['trend'].iloc[i-1] == 1 and df['close'].iloc[i] < df['supertrend_up'].iloc[i-1]:
                df.loc[df.index[i], 'trend'] = -1
            else:
                df.loc[df.index[i], 'trend'] = df['trend'].iloc[i-1]
        
        # Detect signals
        df['signal'] = None
        df.loc[(df['trend'] == 1) & (df['trend'].shift(1) == -1), 'signal'] = 'BUY'
        df.loc[(df['trend'] == -1) & (df['trend'].shift(1) == 1), 'signal'] = 'SELL'
        
        return df
    
    def calculate_bollinger_bands(self, df: pd.DataFrame, 
                                  length: int = 20, 
                                  std_dev: float = 2.0,
                                  ma_type: str = 'SMA') -> pd.DataFrame:
        """
        Tính Bollinger Bands để tạo vùng màu
        
        Args:
            length: Chu kỳ MA
            std_dev: Số lượng standard deviation
            ma_type: Loại MA (SMA, EMA, WMA)
        """
        df = df.copy()
        
        close = df['close']
        
        # Calculate MA
        if ma_type == 'SMA':
            basis = close.rolling(window=length).mean()
        elif ma_type == 'EMA':
            basis = close.ewm(span=length, adjust=False).mean()
        elif ma_type == 'WMA':
            weights = np.arange(1, length + 1)
            basis = close.rolling(window=length).apply(
                lambda x: np.dot(x, weights) / weights.sum(), raw=True
            )
        else:
            basis = close.rolling(window=length).mean()
        
        # Calculate bands
        std = close.rolling(window=length).std()
        df['bb_upper'] = basis + (std_dev * std)
        df['bb_middle'] = basis
        df['bb_lower'] = basis - (std_dev * std)
        
        return df
    
    def analyze_stock(self, df: pd.DataFrame) -> Dict:
        """
        Phân tích cổ phiếu và trả về tín hiệu + thông tin dashboard
        
        Returns:
            Dict chứa:
            - current_zone: 'XANH' hoặc 'HONG'
            - signal: 'BUY', 'SELL', hoặc None
            - entry_price: Giá vào lệnh
            - stop_loss: Giá cắt lỗ
            - take_profit: Giá chốt lãi
            - support_resistance: Hỗ trợ/kháng cự hiện tại
            - signal_date: Ngày phát sinh tín hiệu
        """
        # Calculate indicators
        df = self.calculate_supertrend(df)
        df = self.calculate_bollinger_bands(df)
        
        # Get latest data
        latest = df.iloc[-1]
        
        # Determine zone
        zone = 'XANH' if latest['trend'] == 1 else 'HONG'
        
        # Find latest signal
        signal_rows = df[df['signal'].notna()]
        if len(signal_rows) > 0:
            latest_signal_row = signal_rows.iloc[-1]
            signal = latest_signal_row['signal']
            signal_date = latest_signal_row.get('time', latest_signal_row.name)
            
            if signal == 'BUY':
                entry = latest_signal_row['low']
                stop_loss = latest_signal_row['supertrend_up']
                take_profit = entry * 1.25  # +25%
            else:  # SELL
                entry = latest_signal_row['high']
                stop_loss = latest_signal_row['supertrend_dn']
                take_profit = entry / 1.25  # -20%
        else:
            signal = None
            signal_date = None
            entry = latest['close']
            stop_loss = latest['supertrend_up'] if zone == 'XANH' else latest['supertrend_dn']
            take_profit = None
        
        # Current support/resistance
        current_sr = latest['supertrend_up'] if zone == 'XANH' else latest['supertrend_dn']
        
        # Calculate P&L if in position
        current_price = latest['close']
        if signal == 'BUY':
            pnl_pct = ((current_price / entry) - 1) * 100
        elif signal == 'SELL':
            pnl_pct = ((entry / current_price) - 1) * 100
        else:
            pnl_pct = 0
        
        return {
            'current_zone': zone,
            'zone_color': 'green' if zone == 'XANH' else 'pink',
            'signal': signal,
            'entry_price': entry,
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'support_resistance': current_sr,
            'signal_date': signal_date,
            'current_price': current_price,
            'pnl_percent': pnl_pct,
            'bollinger_upper': latest['bb_upper'],
            'bollinger_middle': latest['bb_middle'],
            'bollinger_lower': latest['bb_lower'],
            'dataframe': df  # Full data for charting
        }
    
    def scan_multiple_stocks(self, stocks_data: Dict[str, pd.DataFrame]) -> pd.DataFrame:
        """
        Quét nhiều mã cổ phiếu và trả về bảng tổng hợp
        
        Args:
            stocks_data: Dict {symbol: dataframe}
        
        Returns:
            DataFrame với các cột:
            - symbol, zone, signal, entry, stop_loss, take_profit, pnl_percent
        """
        results = []
        
        for symbol, df in stocks_data.items():
            try:
                analysis = self.analyze_stock(df)
                results.append({
                    'symbol': symbol,
                    'zone': analysis['current_zone'],
                    'signal': analysis['signal'],
                    'entry_price': analysis['entry_price'],
                    'current_price': analysis['current_price'],
                    'stop_loss': analysis['stop_loss'],
                    'take_profit': analysis['take_profit'],
                    'pnl_percent': analysis['pnl_percent'],
                    'signal_date': analysis['signal_date']
                })
            except Exception as e:
                print(f"Error analyzing {symbol}: {e}")
                continue
        
        return pd.DataFrame(results)


# Helper function for Flask integration
def get_supertrend_analysis(symbol: str, df: pd.DataFrame, 
                           atr_period: int = 10, 
                           multiplier: float = 3.0) -> Dict:
    """
    Wrapper function để dễ dàng tích hợp vào Flask API
    
    Usage:
        from stock_data_loader import StockDataLoader
        from supertrend_engine import get_supertrend_analysis
        
        loader = StockDataLoader(source='KBS', use_premium=True)
        df = loader.get_historical_data('VCB', days=100)
        analysis = get_supertrend_analysis('VCB', df)
    """
    engine = SupertrendEngine(atr_period=atr_period, multiplier=multiplier)
    result = engine.analyze_stock(df)
    
    # Format for API response
    return {
        'symbol': symbol,
        'zone': result['current_zone'],
        'zone_label': f"VÙNG {result['current_zone']} {'MUA' if result['current_zone'] == 'XANH' else 'BÁN'}",
        'signal': result['signal'],
        'entry_price': round(result['entry_price'], 2) if result['entry_price'] else None,
        'current_price': round(result['current_price'], 2),
        'stop_loss': round(result['stop_loss'], 2) if result['stop_loss'] else None,
        'take_profit': round(result['take_profit'], 2) if result['take_profit'] else None,
        'pnl_percent': round(result['pnl_percent'], 2),
        'support_resistance': round(result['support_resistance'], 2),
        'signal_date': str(result['signal_date']) if result['signal_date'] else None,
        'bollinger_bands': {
            'upper': round(result['bollinger_upper'], 2),
            'middle': round(result['bollinger_middle'], 2),
            'lower': round(result['bollinger_lower'], 2)
        }
    }


if __name__ == "__main__":
    # Test with sample data
    print("Supertrend Engine - Test Module")
    print("Sử dụng module này cùng với StockDataLoader để phân tích")
    print("\nExample:")
    print("""
    from stock_data_loader import StockDataLoader
    from supertrend_engine import get_supertrend_analysis
    
    loader = StockDataLoader(source='KBS', use_premium=True)
    df = loader.get_historical_data('VCB', days=100)
    analysis = get_supertrend_analysis('VCB', df)
    print(analysis)
    """)
