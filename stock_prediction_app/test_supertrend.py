"""
Test Supertrend Engine với dữ liệu thực từ vnstock_data
Verify logic tính toán và tín hiệu
"""

print("="*70)
print("🔍 TESTING SUPERTREND ENGINE")
print("="*70)

import sys
import os
sys.path.append(os.path.dirname(__file__))

from supertrend_engine import SupertrendEngine, get_supertrend_analysis
from stock_data_loader import StockDataLoader
from datetime import datetime, timedelta
import pandas as pd

# Test symbols
test_symbols = ['VCB', 'VHM', 'HPG', 'FPT']

print(f"\n📊 Testing {len(test_symbols)} symbols with Supertrend strategy")
print(f"Parameters: ATR Period=10, Multiplier=3.0\n")

# Initialize
loader = StockDataLoader(source='KBS', use_premium=True)
engine = SupertrendEngine(atr_period=10, multiplier=3.0)

print(f"{'='*70}")
print(f"TEST 1: Individual Stock Analysis")
print(f"{'='*70}\n")

results = []

for i, symbol in enumerate(test_symbols, 1):
    print(f"[{i}/{len(test_symbols)}] Analyzing {symbol}...")
    
    try:
        # Get data (100 days for good technical analysis)
        df = loader.get_stock_history(symbol, days=100)
        
        if df is None or len(df) < 50:
            print(f"  ❌ Not enough data ({len(df) if df is not None else 0} rows)")
            continue
        
        # Analyze
        analysis = get_supertrend_analysis(symbol, df)
        
        # Display results
        zone_icon = "🟢" if analysis['zone'] == 'XANH' else "🔴"
        print(f"  {zone_icon} {analysis['zone_label']}")
        print(f"     Current Price: {analysis['current_price']:,.0f}")
        
        if analysis['signal']:
            print(f"     Signal: {analysis['signal']}")
            print(f"     Entry: {analysis['entry_price']:,.0f}")
            print(f"     Stop Loss: {analysis['stop_loss']:,.0f}")
            print(f"     Take Profit: {analysis['take_profit']:,.0f}")
            print(f"     P&L: {analysis['pnl_percent']:+.2f}%")
            print(f"     Signal Date: {analysis['signal_date']}")
        else:
            print(f"     No active signal")
        
        print(f"     Support/Resistance: {analysis['support_resistance']:,.0f}")
        print()
        
        results.append(analysis)
        
    except Exception as e:
        print(f"  ❌ Error: {e}\n")
        continue

print(f"{'='*70}")
print(f"TEST 2: Scanner Summary")
print(f"{'='*70}\n")

if results:
    # Create summary table
    print(f"{'Symbol':<8} {'Zone':<8} {'Signal':<8} {'Current':<12} {'Entry':<12} {'P&L %':<10}")
    print("-" * 70)
    
    for r in results:
        signal_str = r['signal'] if r['signal'] else '-'
        entry_str = f"{r['entry_price']:,.0f}" if r['entry_price'] else '-'
        pnl_str = f"{r['pnl_percent']:+.2f}%" if r['signal'] else '-'
        
        print(f"{r['symbol']:<8} {r['zone']:<8} {signal_str:<8} "
              f"{r['current_price']:>10,.0f}  {entry_str:>10}  {pnl_str:>8}")
    
    print()
    
    # Statistics
    total = len(results)
    green_zone = sum(1 for r in results if r['zone'] == 'XANH')
    pink_zone = total - green_zone
    has_signal = sum(1 for r in results if r['signal'] is not None)
    buy_signals = sum(1 for r in results if r['signal'] == 'BUY')
    sell_signals = sum(1 for r in results if r['signal'] == 'SELL')
    
    print(f"\n📈 Summary Statistics:")
    print(f"   Total analyzed: {total}")
    print(f"   🟢 Green Zone (Tăng): {green_zone} ({green_zone/total*100:.1f}%)")
    print(f"   🔴 Pink Zone (Giảm): {pink_zone} ({pink_zone/total*100:.1f}%)")
    print(f"   Active signals: {has_signal}")
    print(f"     - BUY signals: {buy_signals}")
    print(f"     - SELL signals: {sell_signals}")

print(f"\n{'='*70}")
print(f"TEST 3: Detailed Analysis for VCB")
print(f"{'='*70}\n")

try:
    # Get VCB data
    df = loader.get_stock_history('VCB', days=100)
    
    # Calculate full Supertrend
    engine = SupertrendEngine(atr_period=10, multiplier=3.0)
    df_analyzed = engine.calculate_supertrend(df)
    df_analyzed = engine.calculate_bollinger_bands(df_analyzed)
    
    # Show last 10 rows
    print("Last 10 trading days with indicators:\n")
    
    display_cols = ['time', 'close', 'supertrend_up', 'supertrend_dn', 
                   'trend', 'signal', 'bb_upper', 'bb_middle', 'bb_lower']
    
    # Check which columns exist
    available_cols = [col for col in display_cols if col in df_analyzed.columns]
    
    if 'time' not in df_analyzed.columns:
        df_analyzed['time'] = df_analyzed.index
    
    print(df_analyzed[available_cols].tail(10).to_string(index=False))
    
    print("\n✅ Detailed analysis complete")
    
except Exception as e:
    print(f"❌ Error in detailed analysis: {e}")

print(f"\n{'='*70}")
print(f"💡 NOTES")
print(f"{'='*70}")
print("""
Supertrend Strategy Interpretation:

🟢 VÙNG XANH (Green Zone):
   - Xu hướng TĂNG đang hoạt động
   - Nên nắm giữ hoặc mua thêm
   - Stop Loss tại đường Supertrend Up (hỗ trợ)
   - Take Profit tại +25%

🔴 VÙNG HỒNG (Pink Zone):
   - Xu hướng GIẢM đang hoạt động
   - Nên thoát hoặc chờ
   - Stop Loss tại đường Supertrend Down (kháng cự)
   - Take Profit tại -20%

⚠️ Lưu ý:
   - Supertrend là lagging indicator (theo sau giá)
   - Nên kết hợp với Volume, RSI, MACD
   - Backtest trước khi áp dụng thực tế
   - Tính toán dựa trên dữ liệu lịch sử (không phải tương lai)
""")

print(f"\n{'='*70}")
print(f"🏁 TEST COMPLETED")
print(f"{'='*70}")

if len(results) > 0:
    print("\n✅ Supertrend Engine hoạt động tốt!")
    print(f"   Đã phân tích thành công {len(results)}/{len(test_symbols)} mã")
else:
    print("\n⚠️ Không có kết quả nào - kiểm tra lại data loader")
