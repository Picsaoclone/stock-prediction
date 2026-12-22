"""
Backtest Engine v2 - Hệ thống backtest chuyên nghiệp
Walk-forward TA + ML trên dữ liệu lịch sử Việt Nam

Cải tiến:
  - Trailing Stop Loss
  - ML retrain mỗi 5 ngày (tiết kiệm thời gian)
  - Force-close mở position cuối kỳ
  - Equity curve song song B&H benchmark
  - Trade pair tracking (entry → exit)
  - Commission cả 2 phía trong PnL
  - Cooldown sau khi bán (tránh whipsaw)
  - Metrics: Sortino, Calmar, Max Consecutive Losses, Avg Holding Period

Giao thức đánh giá (v3):
  - Tín hiệu tính tại giá đóng cửa ngày i bằng dữ liệu <= i; lệnh khớp tại giá
    đóng cửa ngày i (same-close fill, giả định đơn giản hoá được nêu trong báo cáo).
  - Stop-loss/take-profit kiểm tra bằng low/high trong ngày, khớp đúng mức giá SL/TP.
  - ML: train trên cửa sổ train_window (mặc định 200 phiên), nhãn 5 ngày bị purge
    ở cuối cửa sổ + embargo_days mẫu, retrain mỗi ml_retrain_every phiên.
  - Lỗi train ML được đếm và trả về trong 'ml_diagnostics' (không nuốt im lặng).
  - signal_provider: callable(window_df, i) -> action, cho phép backtest bất kỳ bộ
    tín hiệu nào (vd. điểm khuyến nghị thống nhất) với CÙNG một engine khớp lệnh.
"""
import logging

logger = logging.getLogger(__name__)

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
    Walk-forward backtest hệ thống dự đoán tín hiệu TA + ML.

    Chiến lược:
    - MUA MẠNH / MUA → Long
    - BÁN MẠNH / BÁN → Thoát
    - GIỮ → Giữ nguyên vị thế
    """

    def __init__(self):
        self.engine = PredictionEngine() if ENGINE_AVAILABLE else None

    # ----------------------------------------------------------
    #  CORE BACKTEST
    # ----------------------------------------------------------
    def run(self, df: pd.DataFrame, symbol: str,
            initial_capital: float = 100_000_000,
            commission_pct: float = 0.15,
            train_window: int = 200,
            min_data_for_ta: int = 50,
            use_ml: bool = True,
            use_ta: bool = True,
            stop_loss_pct: float = 3.5,
            take_profit_pct: float = 5.0,
            trailing_stop_pct: float = 0.0,
            cooldown_days: int = 2,
            ml_retrain_every: int = 5,
            embargo_days: int = 5,
            signal_provider=None,
            min_hold_days: int = 0,
            trailing_atr_mult: float = 0.0,
            atr_period: int = 14) -> Dict:
        """
        Chạy backtest walk-forward.

        Args:
            df               : DataFrame [time, open, high, low, close, volume]
            symbol           : Mã cổ phiếu
            initial_capital  : Vốn ban đầu (VND)
            commission_pct   : Phí giao dịch mỗi chiều (%)
            train_window     : Số ngày train ML
            min_data_for_ta  : Số ngày tối thiểu cho TA
            use_ml           : Có dùng ML không
            use_ta           : Có dùng TA không
            stop_loss_pct    : % cắt lỗ (0 = tắt)
            take_profit_pct  : % chốt lời (0 = tắt)
            trailing_stop_pct: % trailing stop (0 = tắt)
            cooldown_days    : Số ngày chờ sau khi bán
            ml_retrain_every : Retrain ML mỗi N ngày
            embargo_days     : Số mẫu có nhãn bị bỏ thêm ở cuối cửa sổ train
            signal_provider  : callable(window_df, i) -> action ('MUA MẠNH'/'MUA'/
                               'GIỮ'/'BÁN'/'BÁN MẠNH'); nếu có thì bỏ qua TA/ML nội bộ
            min_hold_days    : Số phiên tối thiểu giữ vị thế trước khi được bán (T+ settlement,
                               0 = tắt). Lệnh dừng chạm trong thời gian khóa được khớp ở phiên
                               đầu tiên được phép bán, tại min(giá dừng, giá mở cửa).
            trailing_atr_mult: Trailing stop theo ATR (chandelier): đỉnh cao nhất từ lúc mua
                               - k x ATR(atr_period) của phiên trước (0 = tắt)
            atr_period       : Số phiên tính ATR (SMA của True Range)

        Returns:
            Dict kết quả backtest
        """
        if not ENGINE_AVAILABLE:
            return {'error': 'prediction_engine / ml_prediction không khả dụng'}

        df = df.copy().sort_values('time').reset_index(drop=True)

        min_required = train_window + 20
        if len(df) < min_required:
            return {'error': f'Cần ít nhất {min_required} ngày dữ liệu, chỉ có {len(df)}'}

        # ============================================================
        #  Walk-forward loop
        # ============================================================
        trades: List[Dict] = []
        trade_pairs: List[Dict] = []       # entry → exit pairs
        daily_equity: List[Dict] = []
        signals_log: List[Dict] = []

        cash = initial_capital
        position = 0          # số cổ phiếu
        entry_price = 0.0
        entry_date = None
        entry_commission = 0.0
        peak_price = 0.0      # for trailing stop
        days_since_sell = 999  # cooldown counter
        entry_idx = -1         # bar index of the open position's entry (min-hold rule)

        atr_series = None
        if trailing_atr_mult > 0:
            prev_close = df['close'].shift(1)
            tr = pd.concat([df['high'] - df['low'], (df['high'] - prev_close).abs(),
                            (df['low'] - prev_close).abs()], axis=1).max(axis=1)
            atr_series = tr.rolling(atr_period).mean()

        start_idx = max(train_window, min_data_for_ta)

        if signal_provider is not None:
            use_ta = use_ml = False
        ml_predictor_bt = MLPredictor() if (SKLEARN_AVAILABLE and use_ml) else None
        ml_train_attempts = 0
        ml_train_failures = 0
        ml_last_error = None
        ml_train_samples = []
        ml_trained_at = -999   # last bar index where ML was trained
        last_ml_signal_val = 0
        last_ml_confidence = 0

        # B&H benchmark tracking
        bh_entry_price = float(df['close'].iloc[start_idx])
        bh_shares = int(initial_capital / (bh_entry_price * (1 + commission_pct / 100)))
        bh_shares = (bh_shares // 100) * 100
        bh_cash = initial_capital - bh_shares * bh_entry_price * (1 + commission_pct / 100)

        for i in range(start_idx, len(df)):
            current_date = str(df['time'].iloc[i])[:10]
            current_price = float(df['close'].iloc[i])
            current_high = float(df['high'].iloc[i])
            current_low = float(df['low'].iloc[i])

            # Slice window cho phân tích
            window_df = df.iloc[max(0, i - train_window - 20): i + 1].copy().reset_index(drop=True)

            # ---- Technical Analysis ----
            ta_signal_val = 0   # -2 .. +2
            ta_confidence = 50
            try:
                if use_ta and len(window_df) >= min_data_for_ta:
                    ta_result = self.engine.analyze(window_df, symbol)
                    sig_map = {'MUA MẠNH': 2, 'MUA': 1, 'GIỮ': 0, 'BÁN': -1, 'BÁN MẠNH': -2}
                    ta_signal_val = sig_map.get(ta_result.signal.value, 0)
                    ta_confidence = ta_result.confidence
            except Exception:
                pass

            # ---- ML Prediction (retrain mỗi N ngày) ----
            ml_signal_val = last_ml_signal_val
            ml_confidence = last_ml_confidence
            if ml_predictor_bt and len(window_df) >= train_window:
                need_retrain = (i - ml_trained_at) >= ml_retrain_every
                if need_retrain:
                    ml_train_attempts += 1
                    try:
                        train_df = window_df.iloc[:-1].copy()
                        train_res = ml_predictor_bt.train(train_df, symbol, embargo_days=embargo_days)
                        if 'error' in train_res:
                            raise RuntimeError(train_res['error'])
                        ml_train_samples.append(train_res.get('n_samples', 0))
                        ml_trained_at = i
                    except Exception as e:
                        ml_train_failures += 1
                        ml_last_error = str(e)
                        if ml_train_failures == 1:
                            logger.warning("ML training failed for %s at %s: %s", symbol, current_date, e)
                try:
                    ml_pred = ml_predictor_bt.predict(window_df, symbol)
                    if ml_pred:
                        ml_map = {'MUA': 1, 'GIỮ': 0, 'BÁN': -1}
                        ml_signal_val = ml_map.get(ml_pred['ml_signal'], 0)
                        ml_confidence = ml_pred['ml_confidence']
                        last_ml_signal_val = ml_signal_val
                        last_ml_confidence = ml_confidence
                except Exception:
                    pass

            # ---- Combined Score ----
            if signal_provider is not None:
                combined_score = 0
            elif use_ta and use_ml and ml_predictor_bt:
                _bw = _private_weights('backtest_ta_ml', ('ta', 'ml'))
                combined_score = ta_signal_val * 30 * _bw['ta'] + ml_signal_val * 60 * _bw['ml']
            elif use_ta:
                combined_score = ta_signal_val * 30
            elif use_ml and ml_predictor_bt:
                combined_score = ml_signal_val * 60
            else:
                combined_score = 0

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

            if signal_provider is not None:
                try:
                    action = signal_provider(window_df, i) or 'GIỮ'
                except Exception as e:
                    logger.warning("signal_provider failed for %s at %s: %s", symbol, current_date, e)
                    action = 'GIỮ'

            # ---- Position Management ----
            exit_reason = None
            current_price_exit = current_price  # default

            can_exit = position > 0 and (min_hold_days <= 0 or i - entry_idx >= min_hold_days)
            current_open = float(df['open'].iloc[i]) if 'open' in df.columns else current_price
            if not current_open or current_open != current_open:  # missing/NaN open
                current_open = current_price

            if position > 0 and entry_price > 0:
                pnl_pct = (current_price / entry_price - 1) * 100
                gap_fill = min_hold_days > 0  # stops may have been hit while locked
                prev_peak = peak_price

                # Update trailing stop peak
                if current_high > peak_price:
                    peak_price = current_high

                # Check Stop Loss (dùng low intraday cho thực tế hơn)
                intraday_dd = (current_low / entry_price - 1) * 100
                if not can_exit:
                    pass
                elif stop_loss_pct > 0 and intraday_dd <= -stop_loss_pct:
                    exit_reason = 'STOP LOSS'
                    current_price_exit = entry_price * (1 - stop_loss_pct / 100)
                    if gap_fill:
                        current_price_exit = min(current_price_exit, current_open)
                elif take_profit_pct > 0 and pnl_pct >= take_profit_pct:
                    exit_reason = 'TAKE PROFIT'
                    current_price_exit = entry_price * (1 + take_profit_pct / 100)
                elif trailing_stop_pct > 0 and peak_price > 0:
                    trail_stop_price = peak_price * (1 - trailing_stop_pct / 100)
                    if current_low <= trail_stop_price:
                        exit_reason = 'TRAILING STOP'
                        current_price_exit = trail_stop_price
                        if gap_fill:
                            current_price_exit = min(current_price_exit, current_open)
                if exit_reason is None and can_exit and atr_series is not None and prev_peak > 0:
                    atr_prev = atr_series.iloc[i - 1] if i > 0 else float('nan')
                    if atr_prev == atr_prev:  # not NaN
                        atr_stop = prev_peak - trailing_atr_mult * float(atr_prev)
                        if current_low <= atr_stop:
                            exit_reason = 'ATR TRAILING STOP'
                            current_price_exit = min(atr_stop, current_open)

                if exit_reason:
                    sell_value = position * current_price_exit
                    sell_commission = sell_value * commission_pct / 100
                    cash += sell_value - sell_commission
                    actual_pnl = sell_value - position * entry_price - entry_commission - sell_commission

                    trades.append({
                        'type': exit_reason,
                        'date': current_date,
                        'price': round(current_price_exit, 0),
                        'shares': position,
                        'pnl_pct': round((current_price_exit / entry_price - 1) * 100, 2),
                        'pnl_value': round(actual_pnl, 0),
                        'commission': round(sell_commission, 0)
                    })
                    trade_pairs.append({
                        'entry_date': entry_date,
                        'exit_date': current_date,
                        'entry_price': round(entry_price, 0),
                        'exit_price': round(current_price_exit, 0),
                        'shares': position,
                        'pnl_pct': round((current_price_exit / entry_price - 1) * 100, 2),
                        'pnl_value': round(actual_pnl, 0),
                        'exit_reason': exit_reason,
                        'holding_days': len([s for s in signals_log if s.get('position', 0) > 0 and s['date'] >= entry_date]),
                    })
                    position = 0
                    entry_price = 0
                    entry_date = None
                    entry_commission = 0
                    peak_price = 0
                    days_since_sell = 0

            # ---- Execute signals (respect cooldown) ----
            days_since_sell += 1

            if 'MUA' in action and position == 0 and days_since_sell > cooldown_days and exit_reason is None:
                max_shares = int(cash / (current_price * (1 + commission_pct / 100)))
                max_shares = (max_shares // 100) * 100

                if max_shares >= 100:
                    buy_value = max_shares * current_price
                    buy_commission = buy_value * commission_pct / 100
                    cash -= buy_value + buy_commission
                    position = max_shares
                    entry_price = current_price
                    entry_date = current_date
                    entry_commission = buy_commission
                    peak_price = current_price
                    entry_idx = i

                    trades.append({
                        'type': 'MUA',
                        'date': current_date,
                        'price': round(current_price, 0),
                        'shares': max_shares,
                        'pnl_pct': 0,
                        'pnl_value': 0,
                        'commission': round(buy_commission, 0)
                    })

            elif 'BÁN' in action and position > 0 and exit_reason is None and can_exit:
                sell_value = position * current_price
                sell_commission = sell_value * commission_pct / 100
                actual_pnl = sell_value - position * entry_price - entry_commission - sell_commission
                pnl_pct = (current_price / entry_price - 1) * 100
                cash += sell_value - sell_commission

                trades.append({
                    'type': 'BÁN',
                    'date': current_date,
                    'price': round(current_price, 0),
                    'shares': position,
                    'pnl_pct': round(pnl_pct, 2),
                    'pnl_value': round(actual_pnl, 0),
                    'commission': round(sell_commission, 0)
                })
                trade_pairs.append({
                    'entry_date': entry_date,
                    'exit_date': current_date,
                    'entry_price': round(entry_price, 0),
                    'exit_price': round(current_price, 0),
                    'shares': position,
                    'pnl_pct': round(pnl_pct, 2),
                    'pnl_value': round(actual_pnl, 0),
                    'exit_reason': 'SIGNAL',
                    'holding_days': len([s for s in signals_log if s.get('position', 0) > 0 and s['date'] >= entry_date]),
                })
                position = 0
                entry_price = 0
                entry_date = None
                entry_commission = 0
                peak_price = 0
                days_since_sell = 0

            # Record equity
            equity = cash + position * current_price
            bh_equity = bh_cash + bh_shares * current_price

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
                'bh_equity': round(bh_equity, 0),
                'price': current_price
            })

        # ============================================================
        #  Force-close open position at end of test
        # ============================================================
        final_price = float(df['close'].iloc[-1])
        if position > 0:
            sell_value = position * final_price
            sell_commission = sell_value * commission_pct / 100
            actual_pnl = sell_value - position * entry_price - entry_commission - sell_commission
            pnl_pct_final = (final_price / entry_price - 1) * 100
            cash += sell_value - sell_commission

            trades.append({
                'type': 'FORCE CLOSE',
                'date': str(df['time'].iloc[-1])[:10],
                'price': round(final_price, 0),
                'shares': position,
                'pnl_pct': round(pnl_pct_final, 2),
                'pnl_value': round(actual_pnl, 0),
                'commission': round(sell_commission, 0)
            })
            trade_pairs.append({
                'entry_date': entry_date,
                'exit_date': str(df['time'].iloc[-1])[:10],
                'entry_price': round(entry_price, 0),
                'exit_price': round(final_price, 0),
                'shares': position,
                'pnl_pct': round(pnl_pct_final, 2),
                'pnl_value': round(actual_pnl, 0),
                'exit_reason': 'END OF TEST',
                'holding_days': len([s for s in signals_log if s.get('position', 0) > 0 and s['date'] >= (entry_date or '')]),
            })
            position = 0

        # ============================================================
        #  Statistics
        # ============================================================
        final_equity = cash
        strategy_return = (final_equity / initial_capital - 1) * 100

        # B&H benchmark (also close at end with commission)
        bh_sell_commission = bh_shares * final_price * commission_pct / 100
        bh_final = bh_cash + bh_shares * final_price - bh_sell_commission
        bh_return = (bh_final / initial_capital - 1) * 100

        # Trade stats
        sell_trades = [t for t in trades if t['type'] != 'MUA']   # every exit type, incl. ATR trailing
        winning_trades = [t for t in sell_trades if t['pnl_pct'] > 0]
        losing_trades = [t for t in sell_trades if t['pnl_pct'] < 0]
        breakeven_trades = [t for t in sell_trades if t['pnl_pct'] == 0]

        win_rate = len(winning_trades) / len(sell_trades) * 100 if sell_trades else 0
        avg_win = np.mean([t['pnl_pct'] for t in winning_trades]) if winning_trades else 0
        avg_loss = np.mean([t['pnl_pct'] for t in losing_trades]) if losing_trades else 0

        # Max drawdown
        equity_series = [e['equity'] for e in daily_equity]
        peak_eq = equity_series[0] if equity_series else initial_capital
        max_dd = 0
        max_dd_start = ''
        max_dd_end = ''
        current_dd_start = daily_equity[0]['date'] if daily_equity else ''
        for idx_eq, eq in enumerate(equity_series):
            if eq > peak_eq:
                peak_eq = eq
                current_dd_start = daily_equity[idx_eq]['date']
            dd = (peak_eq - eq) / peak_eq * 100
            if dd > max_dd:
                max_dd = dd
                max_dd_start = current_dd_start
                max_dd_end = daily_equity[idx_eq]['date']

        # Profit factor
        total_wins = sum(t['pnl_value'] for t in winning_trades) if winning_trades else 0
        total_losses = abs(sum(t['pnl_value'] for t in losing_trades)) if losing_trades else 0
        profit_factor = round(total_wins / total_losses, 2) if total_losses > 0 else (999.0 if total_wins > 0 else 0)

        # Total commission
        total_commission = sum(t['commission'] for t in trades)

        # Sharpe ratio (annualized, risk-free = 0)
        returns = None
        if len(equity_series) > 1:
            returns = pd.Series(equity_series).pct_change().dropna()
            sharpe = (returns.mean() / returns.std()) * np.sqrt(252) if returns.std() > 0 else 0
        else:
            sharpe = 0

        # Sortino ratio (only downside volatility)
        if returns is not None and len(returns) > 0:
            neg_returns = returns[returns < 0]
            downside_std = neg_returns.std() if len(neg_returns) > 0 else 0
            sortino = (returns.mean() / downside_std) * np.sqrt(252) if downside_std > 0 else 0
        else:
            sortino = 0

        # Calmar ratio (return / max drawdown)
        calmar = round(strategy_return / max_dd, 2) if max_dd > 0 else 0

        # Max consecutive losses
        max_consec_loss = 0
        current_consec = 0
        for t in sell_trades:
            if t['pnl_pct'] < 0:
                current_consec += 1
                max_consec_loss = max(max_consec_loss, current_consec)
            else:
                current_consec = 0

        # Average holding period
        holding_periods = [tp['holding_days'] for tp in trade_pairs if tp['holding_days'] > 0]
        avg_holding = np.mean(holding_periods) if holding_periods else 0

        # Signal distribution
        signal_counts = {'MUA MẠNH': 0, 'MUA': 0, 'GIỮ': 0, 'BÁN': 0, 'BÁN MẠNH': 0}
        for s in signals_log:
            signal_counts[s['action']] = signal_counts.get(s['action'], 0) + 1

        # Exposure % (days in market)
        days_in_market = len([s for s in signals_log if s['position'] > 0])
        exposure_pct = round(days_in_market / len(signals_log) * 100, 1) if signals_log else 0

        # Period
        test_start = signals_log[0]['date'] if signals_log else ''
        test_end = signals_log[-1]['date'] if signals_log else ''
        test_days = len(signals_log)

        # Equity curve: sample ~120 points, always include first+last
        if len(daily_equity) > 120:
            step = max(1, len(daily_equity) // 120)
            sampled = daily_equity[::step]
            if sampled[-1] != daily_equity[-1]:
                sampled.append(daily_equity[-1])
        else:
            sampled = daily_equity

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
            'max_dd_period': f"{max_dd_start} → {max_dd_end}" if max_dd_start else '',
            'sharpe_ratio': round(sharpe, 2),
            'sortino_ratio': round(sortino, 2),
            'calmar_ratio': calmar,
            'profit_factor': profit_factor,

            # Trade stats
            'total_trades': len(sell_trades),
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'breakeven_trades': len(breakeven_trades),
            'win_rate_pct': round(win_rate, 1),
            'avg_win_pct': round(avg_win, 2),
            'avg_loss_pct': round(avg_loss, 2),
            'max_consecutive_losses': max_consec_loss,
            'avg_holding_days': round(avg_holding, 1),
            'total_commission': round(total_commission, 0),
            'exposure_pct': exposure_pct,

            # Signal distribution
            'signal_distribution': signal_counts,

            # Details
            'trades': trades[-50:],
            'trade_pairs': trade_pairs[-30:],
            'equity_curve': sampled,
            'signals': signals_log[-50:],

            # Config
            'config': {
                'use_ta': use_ta,
                'use_ml': use_ml,
                'train_window': train_window,
                'stop_loss_pct': stop_loss_pct,
                'take_profit_pct': take_profit_pct,
                'trailing_stop_pct': trailing_stop_pct,
                'commission_pct': commission_pct,
                'cooldown_days': cooldown_days,
                'min_hold_days': min_hold_days,
                'trailing_atr_mult': trailing_atr_mult,
                'atr_period': atr_period,
                'ml_retrain_every': ml_retrain_every,
                'embargo_days': embargo_days,
                'signal_provider': getattr(signal_provider, '__name__', None) if signal_provider else None,
            },

            # ML diagnostics: a "TA + ML" run whose ML never trained is reported, not hidden
            'ml_diagnostics': {
                'enabled': bool(ml_predictor_bt),
                'train_attempts': ml_train_attempts,
                'train_failures': ml_train_failures,
                'avg_train_samples': round(float(np.mean(ml_train_samples)), 1) if ml_train_samples else 0,
                'last_error': ml_last_error,
                'ml_effective': bool(ml_predictor_bt) and ml_train_attempts > ml_train_failures,
            },
        }
        if ml_predictor_bt and ml_train_attempts and ml_train_failures == ml_train_attempts:
            result['warnings'] = [f'ML không train được lần nào ({ml_last_error}); kết quả thực chất là TA-only.']

        return result

    # ----------------------------------------------------------
    #  MULTI-RANGE MODE
    # ----------------------------------------------------------
    def run_multi_range(self, df: pd.DataFrame, symbol: str,
                        initial_capital: float = 100_000_000,
                        days: int = 365) -> Dict:
        """
        Chạy backtest nhiều bộ SL/TP, bao gồm trailing stop.
        """
        ranges = [
            {'label': 'An toàn',     'sl': 2.0, 'tp': 3.0,  'trail': 0},
            {'label': 'Cân bằng',    'sl': 3.5, 'tp': 5.0,  'trail': 0},
            {'label': 'Mạo hiểm',    'sl': 5.0, 'tp': 8.0,  'trail': 0},
            {'label': 'Swing',       'sl': 7.0, 'tp': 12.0, 'trail': 0},
            {'label': 'Trailing 5%', 'sl': 5.0, 'tp': 0,    'trail': 5.0},
            {'label': 'Không SL/TP', 'sl': 0,   'tp': 0,    'trail': 0},
        ]

        results = []
        best_result = None
        best_sharpe = -9999

        for r in ranges:
            res = self.run(
                df=df, symbol=symbol,
                initial_capital=initial_capital,
                use_ml=True, use_ta=True,
                stop_loss_pct=r['sl'],
                take_profit_pct=r['tp'],
                trailing_stop_pct=r.get('trail', 0),
            )
            if 'error' in res:
                results.append({
                    'label': r['label'], 'sl': r['sl'], 'tp': r['tp'],
                    'trail': r.get('trail', 0), 'error': res['error']
                })
                continue

            summary = {
                'label': r['label'],
                'sl': r['sl'],
                'tp': r['tp'],
                'trail': r.get('trail', 0),
                'strategy_return_pct': res['strategy_return_pct'],
                'buyhold_return_pct': res['buyhold_return_pct'],
                'alpha': res['alpha'],
                'win_rate_pct': res['win_rate_pct'],
                'total_trades': res['total_trades'],
                'max_drawdown_pct': res['max_drawdown_pct'],
                'sharpe_ratio': res['sharpe_ratio'],
                'sortino_ratio': res['sortino_ratio'],
                'profit_factor': res['profit_factor'],
                'final_equity': res['final_equity'],
                'exposure_pct': res['exposure_pct'],
                'avg_holding_days': res['avg_holding_days'],
            }
            results.append(summary)

            # Pick best by sharpe ratio (better risk-adjusted metric than alpha)
            score = res['sharpe_ratio'] if res['total_trades'] > 0 else -9999
            if score > best_sharpe:
                best_sharpe = score
                best_result = res
                best_result['label'] = r['label']
                best_result['sl'] = r['sl']
                best_result['tp'] = r['tp']
                best_result['trail'] = r.get('trail', 0)

        # If no scenario had trades, pick the one with best return
        if best_result is None:
            for r_data, r_cfg in zip(results, ranges):
                if 'error' not in r_data:
                    best_result = self.run(
                        df=df, symbol=symbol,
                        initial_capital=initial_capital,
                        use_ml=True, use_ta=True,
                        stop_loss_pct=r_cfg['sl'],
                        take_profit_pct=r_cfg['tp'],
                        trailing_stop_pct=r_cfg.get('trail', 0),
                    )
                    best_result['label'] = r_cfg['label']
                    best_result['sl'] = r_cfg['sl']
                    best_result['tp'] = r_cfg['tp']
                    best_result['trail'] = r_cfg.get('trail', 0)
                    break

        return {
            'symbol': symbol,
            'initial_capital': initial_capital,
            'ranges': results,
            'best': best_result,
        }


# Singleton
backtest_engine = BacktestEngine()
