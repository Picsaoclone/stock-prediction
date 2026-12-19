"""
Backtest Engine - Kiểm tra hiệu quả chiến lược dựa trên dữ liệu lịch sử
Chạy Technical Analysis + ML (Random Forest + Gradient Boosting) trên data quá khứ
"""

import pandas as pd
import numpy as np
from scoring.private_weights import get_weights as _private_weights
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import warnings
warnings.filterwarnings('ignore')

try:
    from prediction_engine import PredictionEngine, Signal
    from ml_prediction import MLPredictor, SKLEARN_AVAILABLE
    ENGINE_AVAILABLE = True
except ImportError:
    ENGINE_AVAILABLE = False
    SKLEARN_AVAILABLE = False


class BacktestEngine:
    """
    Backtest hệ thống dự đoán trên dữ liệu lịch sử.
    
    Chiến lược:
    - MUA MẠNH / MUA → Long (mua)
    - BÁN MẠNH / BÁN → Short (thoát / bán)
    - GIỮ → Giữ nguyên position
    
    Walk-forward:
    - Train ML trên window (ví dụ 60 ngày)
    - Test trên ngày tiếp theo
    - Trượt window lên 1 ngày, lặp lại
    """
    
    def __init__(self):
        self.engine = PredictionEngine() if ENGINE_AVAILABLE else None
        
    def run(self, df: pd.DataFrame, symbol: str,
            initial_capital: float = 100_000_000,
            commission_pct: float = 0.15,
            train_window: int = 60,
            min_data_for_ta: int = 50,
            use_ml: bool = True,
            use_ta: bool = True,
            stop_loss_pct: float = 3.5,
            take_profit_pct: float = 5.0) -> Dict:
        """
        Chạy backtest.
        
        Args:
            df: DataFrame [time, open, high, low, close, volume]
            symbol: Mã cổ phiếu
            initial_capital: Vốn ban đầu (VND)
            commission_pct: Phí giao dịch mỗi chiều (%)
            train_window: Số ngày train ML
            min_data_for_ta: Số ngày tối thiểu cho TA
            use_ml: Có dùng ML không
            use_ta: Có dùng TA không
            stop_loss_pct: % cắt lỗ
            take_profit_pct: % chốt lời
        
        Returns:
            Dict kết quả backtest
        """
        if not ENGINE_AVAILABLE:
            return {'error': 'prediction_engine / ml_prediction không khả dụng'}
        
        df = df.copy().sort_values('time').reset_index(drop=True)
        
        if len(df) < train_window + 20:
            return {'error': f'Cần ít nhất {train_window + 20} ngày dữ liệu, chỉ có {len(df)}'}
        
        # ============================================================
        #  Walk-forward loop
        # ============================================================
        trades: List[Dict] = []
        daily_equity: List[Dict] = []
        signals_log: List[Dict] = []
        
        cash = initial_capital
        position = 0         # Số cổ phiếu đang giữ
        entry_price = 0.0
        entry_date = None
        
        start_idx = max(train_window, min_data_for_ta)
        
        ml_predictor_bt = MLPredictor() if (SKLEARN_AVAILABLE and use_ml) else None
        
        for i in range(start_idx, len(df)):
            current_date = str(df['time'].iloc[i])[:10]
            current_price = float(df['close'].iloc[i])
            
            # Slice data dùng cho phân tích (window kết thúc tại ngày i)
            window_df = df.iloc[max(0, i - train_window - 20): i + 1].copy().reset_index(drop=True)
            
            # ---- Technical Analysis ----
            ta_signal_val = 0  # -2..+2
            ta_confidence = 50
            try:
                if use_ta and len(window_df) >= min_data_for_ta:
                    ta_result = self.engine.analyze(window_df, symbol)
                    sig_map = {'MUA MẠNH': 2, 'MUA': 1, 'GIỮ': 0, 'BÁN': -1, 'BÁN MẠNH': -2}
                    ta_signal_val = sig_map.get(ta_result.signal.value, 0)
                    ta_confidence = ta_result.confidence
            except Exception:
                pass
            
            # ---- ML Prediction (walk-forward) ----
            ml_signal_val = 0
            ml_confidence = 0
            if ml_predictor_bt and len(window_df) >= train_window:
                try:
                    # Train trên đến ngày i-1, predict ngày i
                    train_df = window_df.iloc[:-1].copy()
                    ml_predictor_bt.train(train_df, symbol)
                    ml_pred = ml_predictor_bt.predict(window_df, symbol)
                    if ml_pred:
                        ml_map = {'MUA': 1, 'GIỮ': 0, 'BÁN': -1}
                        ml_signal_val = ml_map.get(ml_pred['ml_signal'], 0)
                        ml_confidence = ml_pred['ml_confidence']
                except Exception:
                    pass
            
            # ---- Combined Score (giống hệ thống live) ----
            if use_ta and use_ml and ml_predictor_bt:
                # TA + ML (weights in private config) (không có sentiment/fundamental trong backtest)
                _bw = _private_weights('backtest_ta_ml', ('ta', 'ml'))
                combined_score = ta_signal_val * 30 * _bw['ta'] + ml_signal_val * 60 * _bw['ml']
            elif use_ta:
                combined_score = ta_signal_val * 30
            elif use_ml and ml_predictor_bt:
                combined_score = ml_signal_val * 60
            else:
                combined_score = 0
            
            # Quyết định tín hiệu
            if combined_score >= 25:
                action = 'MUA MẠNH'
            elif combined_score >= 10:
                action = 'MUA'
            elif combined_score <= -25:
                action = 'BÁN MẠNH'
            elif combined_score <= -10:
                action = 'BÁN'
            else:
                action = 'GIỮ'
            
            # ---- Position Management ----
            # Check Stop Loss / Take Profit nếu đang giữ
            if position > 0 and entry_price > 0:
                pnl_pct = (current_price / entry_price - 1) * 100
                
                if pnl_pct <= -stop_loss_pct:
                    # STOP LOSS
                    sell_value = position * current_price
                    commission = sell_value * commission_pct / 100
                    cash += sell_value - commission
                    
                    trades.append({
                        'type': 'STOP LOSS',
                        'date': current_date,
                        'price': current_price,
                        'shares': position,
                        'pnl_pct': round(pnl_pct, 2),
                        'pnl_value': round(sell_value - position * entry_price - commission, 0),
                        'commission': round(commission, 0)
                    })
                    position = 0
                    entry_price = 0
                    entry_date = None
                    
                elif pnl_pct >= take_profit_pct:
                    # TAKE PROFIT
                    sell_value = position * current_price
                    commission = sell_value * commission_pct / 100
                    cash += sell_value - commission
                    
                    trades.append({
                        'type': 'TAKE PROFIT',
                        'date': current_date,
                        'price': current_price,
                        'shares': position,
                        'pnl_pct': round(pnl_pct, 2),
                        'pnl_value': round(sell_value - position * entry_price - commission, 0),
                        'commission': round(commission, 0)
                    })
                    position = 0
                    entry_price = 0
                    entry_date = None
            
            # Execute signals
            if 'MUA' in action and position == 0:
                # MUA - dùng toàn bộ vốn còn lại
                max_shares = int(cash / (current_price * (1 + commission_pct / 100)))
                # Làm tròn xuống lô 100
                max_shares = (max_shares // 100) * 100
                
                if max_shares >= 100:
                    buy_value = max_shares * current_price
                    commission = buy_value * commission_pct / 100
                    cash -= buy_value + commission
                    position = max_shares
                    entry_price = current_price
                    entry_date = current_date
                    
                    trades.append({
                        'type': 'MUA',
                        'date': current_date,
                        'price': current_price,
                        'shares': max_shares,
                        'pnl_pct': 0,
                        'pnl_value': 0,
                        'commission': round(commission, 0)
                    })
                    
            elif 'BÁN' in action and position > 0:
                # BÁN - bán toàn bộ
                sell_value = position * current_price
                commission = sell_value * commission_pct / 100
                pnl_pct = (current_price / entry_price - 1) * 100
                cash += sell_value - commission
                
                trades.append({
                    'type': 'BÁN',
                    'date': current_date,
                    'price': current_price,
                    'shares': position,
                    'pnl_pct': round(pnl_pct, 2),
                    'pnl_value': round(sell_value - position * entry_price - commission, 0),
                    'commission': round(commission, 0)
                })
                position = 0
                entry_price = 0
                entry_date = None
            
            # Tính equity hôm nay
            equity = cash + position * current_price
            
            signals_log.append({
                'date': current_date,
                'price': current_price,
                'ta_signal': ta_signal_val,
                'ml_signal': ml_signal_val,
                'combined': round(combined_score, 1),
                'action': action,
                'position': position,
                'equity': round(equity, 0)
            })
            
            daily_equity.append({
                'date': current_date,
                'equity': round(equity, 0),
                'price': current_price
            })
        
        # ============================================================
        #  Tổng kết
        # ============================================================
        final_equity = cash + position * float(df['close'].iloc[-1])
        
        # Buy & Hold benchmark
        bh_shares = int(initial_capital / (float(df['close'].iloc[start_idx]) * (1 + commission_pct / 100)))
        bh_shares = (bh_shares // 100) * 100
        bh_cost = bh_shares * float(df['close'].iloc[start_idx]) * (1 + commission_pct / 100)
        bh_final = (initial_capital - bh_cost) + bh_shares * float(df['close'].iloc[-1])
        bh_return = (bh_final / initial_capital - 1) * 100
        
        strategy_return = (final_equity / initial_capital - 1) * 100
        
        # Win / loss trades
        sell_trades = [t for t in trades if t['type'] in ('BÁN', 'TAKE PROFIT', 'STOP LOSS')]
        winning_trades = [t for t in sell_trades if t['pnl_pct'] > 0]
        losing_trades = [t for t in sell_trades if t['pnl_pct'] < 0]
        
        win_rate = len(winning_trades) / len(sell_trades) * 100 if sell_trades else 0
        avg_win = np.mean([t['pnl_pct'] for t in winning_trades]) if winning_trades else 0
        avg_loss = np.mean([t['pnl_pct'] for t in losing_trades]) if losing_trades else 0
        
        # Max drawdown
        equity_series = [e['equity'] for e in daily_equity]
        peak = equity_series[0]
        max_dd = 0
        for eq in equity_series:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        
        # Profit factor  
        total_wins = sum(t['pnl_value'] for t in winning_trades) if winning_trades else 0
        total_losses = abs(sum(t['pnl_value'] for t in losing_trades)) if losing_trades else 1
        profit_factor = total_wins / total_losses if total_losses > 0 else 0
        
        # Total commission
        total_commission = sum(t['commission'] for t in trades)
        
        # Sharpe ratio (annualized)
        if len(equity_series) > 1:
            returns = pd.Series(equity_series).pct_change().dropna()
            sharpe = (returns.mean() / returns.std()) * np.sqrt(252) if returns.std() > 0 else 0
        else:
            sharpe = 0
        
        # Period
        test_start = signals_log[0]['date'] if signals_log else ''
        test_end = signals_log[-1]['date'] if signals_log else ''
        test_days = len(signals_log)
        
        result = {
            'symbol': symbol,
            'period': f"{test_start} → {test_end}",
            'test_days': test_days,
            'initial_capital': initial_capital,
            'final_equity': round(final_equity, 0),
            
            # Returns
            'strategy_return_pct': round(strategy_return, 2),
            'buyhold_return_pct': round(bh_return, 2),
            'alpha': round(strategy_return - bh_return, 2),
            
            # Risk metrics
            'max_drawdown_pct': round(max_dd, 2),
            'sharpe_ratio': round(sharpe, 2),
            'profit_factor': round(profit_factor, 2),
            
            # Trade stats
            'total_trades': len(sell_trades),
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'win_rate_pct': round(win_rate, 1),
            'avg_win_pct': round(avg_win, 2),
            'avg_loss_pct': round(avg_loss, 2),
            'total_commission': round(total_commission, 0),
            
            # Details
            'trades': trades[-30:],  # Last 30 trades
            'equity_curve': daily_equity[::max(1, len(daily_equity) // 100)],  # Sample ~100 points
            'signals': signals_log[-50:],  # Last 50 signals
            
            # Config  
            'config': {
                'use_ta': use_ta,
                'use_ml': use_ml,
                'train_window': train_window,
                'stop_loss_pct': stop_loss_pct,
                'take_profit_pct': take_profit_pct,
                'commission_pct': commission_pct,
            },
            
            # Position still open?
            'open_position': {
                'shares': position,
                'entry_price': entry_price,
                'entry_date': entry_date,
                'unrealized_pnl_pct': round((float(df['close'].iloc[-1]) / entry_price - 1) * 100, 2) if position > 0 else 0
            }
        }
        
        return result


    def run_multi_range(self, df: pd.DataFrame, symbol: str,
                        initial_capital: float = 100_000_000,
                        days: int = 180) -> Dict:
        """
        Chạy backtest với nhiều bộ SL/TP hợp lý, trả về bảng so sánh.
        """
        ranges = [
            {'label': 'An toàn',    'sl': 2.0, 'tp': 3.0},
            {'label': 'Cân bằng',   'sl': 3.5, 'tp': 5.0},
            {'label': 'Mạo hiểm',   'sl': 5.0, 'tp': 8.0},
            {'label': 'Swing',      'sl': 7.0, 'tp': 12.0},
        ]
        
        results = []
        best_result = None  # chi tiết cho bộ tốt nhất
        best_alpha = -9999
        
        for r in ranges:
            res = self.run(
                df=df, symbol=symbol,
                initial_capital=initial_capital,
                use_ml=True, use_ta=True,
                stop_loss_pct=r['sl'],
                take_profit_pct=r['tp'],
            )
            if 'error' in res:
                results.append({
                    'label': r['label'], 'sl': r['sl'], 'tp': r['tp'],
                    'error': res['error']
                })
                continue
            
            summary = {
                'label': r['label'],
                'sl': r['sl'],
                'tp': r['tp'],
                'strategy_return_pct': res['strategy_return_pct'],
                'buyhold_return_pct': res['buyhold_return_pct'],
                'alpha': res['alpha'],
                'win_rate_pct': res['win_rate_pct'],
                'total_trades': res['total_trades'],
                'max_drawdown_pct': res['max_drawdown_pct'],
                'sharpe_ratio': res['sharpe_ratio'],
                'profit_factor': res['profit_factor'],
                'final_equity': res['final_equity'],
            }
            results.append(summary)
            
            if res['alpha'] > best_alpha:
                best_alpha = res['alpha']
                best_result = res
                best_result['label'] = r['label']
                best_result['sl'] = r['sl']
                best_result['tp'] = r['tp']
        
        return {
            'symbol': symbol,
            'initial_capital': initial_capital,
            'ranges': results,
            'best': best_result,
        }


# Singleton
backtest_engine = BacktestEngine()
