"""
Test PREMIUM FEATURES: Intraday & Price Depth
Kiểm tra các tính năng cao cấp của vnstock_data
"""

print("=" * 70)
print("🔍 TESTING PREMIUM FEATURES: INTRADAY & PRICE DEPTH")
print("=" * 70)

from datetime import datetime, time as dt_time
import time

# Check if within trading hours (9:00-15:00 Vietnam time)
now = datetime.now()
vietnam_time = now.time()
is_trading_hours = dt_time(9, 0) <= vietnam_time <= dt_time(15, 0)
is_weekday = now.weekday() < 5  # Monday=0, Sunday=6

print(f"\n⏰ Current time: {now.strftime('%Y-%m-%d %H:%M:%S')}")
print(f"📅 Day: {now.strftime('%A')}")
print(f"🕐 Trading status: {'✅ WITHIN trading hours' if (is_trading_hours and is_weekday) else '⚠️ OUTSIDE trading hours'}")

if not (is_trading_hours and is_weekday):
    print("\n⚠️ Note: Intraday và Price Depth chỉ có dữ liệu trong giờ giao dịch (9:00-15:00, T2-T6)")
    print("   Test sẽ thử lấy dữ liệu gần nhất có sẵn\n")

# Import vnstock_data
try:
    from vnstock_data import Quote
    print("✅ vnstock_data import thành công")
except Exception as e:
    print(f"❌ Import failed: {e}")
    exit(1)

# Test symbols - chọn mã có thanh khoản cao
test_symbols = ['VCB', 'VHM', 'HPG', 'FPT', 'VIC']

print(f"\n{'='*70}")
print(f"📊 TEST 1: INTRADAY DATA (KBS source)")
print(f"Testing {len(test_symbols)} liquid symbols")
print(f"{'='*70}")

intraday_intervals = ['1m', '5m', '15m', '30m', '1h']
intraday_results = {}

for symbol in test_symbols:
    print(f"\n🔹 Testing {symbol}...")
    intraday_results[symbol] = {}
    
    for interval in intraday_intervals:
        try:
            quote = Quote(source='kbs', symbol=symbol)
            
            # Get intraday data
            df = quote.intraday(interval=interval)
            
            if df is not None and len(df) > 0:
                print(f"  ✅ {interval}: {len(df)} rows (latest: {df['time'].iloc[-1] if 'time' in df.columns else 'N/A'})")
                intraday_results[symbol][interval] = {
                    'status': 'SUCCESS',
                    'rows': len(df),
                    'columns': list(df.columns)
                }
            else:
                print(f"  ⚠️ {interval}: Empty (no data for this interval)")
                intraday_results[symbol][interval] = {'status': 'EMPTY', 'rows': 0}
                
        except Exception as e:
            error_msg = f"{type(e).__name__}: {str(e)[:60]}"
            print(f"  ❌ {interval}: {error_msg}")
            intraday_results[symbol][interval] = {'status': 'FAILED', 'error': error_msg}
        
        # Small delay between intervals
        time.sleep(1)
    
    # Delay between symbols
    time.sleep(2)

print(f"\n{'='*70}")
print(f"📊 TEST 2: PRICE DEPTH (KBS source)")
print(f"Testing {len(test_symbols)} symbols")
print(f"{'='*70}")

price_depth_results = {}

for i, symbol in enumerate(test_symbols, 1):
    print(f"\n[{i}/{len(test_symbols)}] Testing {symbol}...")
    
    try:
        quote = Quote(source='kbs', symbol=symbol)
        
        # Get price depth
        depth = quote.price_depth()
        
        if depth is not None:
            print(f"  ✅ SUCCESS")
            
            # Check structure
            if isinstance(depth, dict):
                print(f"     Keys: {list(depth.keys())[:10]}")
                
                # Check for bid/ask data
                if 'bid' in depth or 'ask' in depth or 'Bid' in depth or 'Ask' in depth:
                    print(f"     ✅ Contains bid/ask data")
                    price_depth_results[symbol] = {
                        'status': 'SUCCESS',
                        'type': 'dict',
                        'keys': list(depth.keys())
                    }
                else:
                    print(f"     ⚠️ Structure unclear")
                    price_depth_results[symbol] = {
                        'status': 'SUCCESS_UNCLEAR',
                        'type': 'dict',
                        'keys': list(depth.keys())
                    }
            else:
                print(f"     Type: {type(depth)}")
                price_depth_results[symbol] = {
                    'status': 'SUCCESS',
                    'type': str(type(depth))
                }
        else:
            print(f"  ⚠️ EMPTY: No data returned")
            price_depth_results[symbol] = {'status': 'EMPTY'}
            
    except Exception as e:
        error_msg = f"{type(e).__name__}: {str(e)[:80]}"
        print(f"  ❌ FAILED: {error_msg}")
        price_depth_results[symbol] = {'status': 'FAILED', 'error': error_msg}
    
    # Delay between symbols
    if i < len(test_symbols):
        time.sleep(2)

print(f"\n{'='*70}")
print(f"📊 SUMMARY")
print(f"{'='*70}")

# Intraday summary
print(f"\n1️⃣ INTRADAY DATA:")
total_tests = len(test_symbols) * len(intraday_intervals)
success_count = sum(1 for sym in intraday_results.values() 
                   for result in sym.values() 
                   if result.get('status') == 'SUCCESS')
print(f"   ✅ Success: {success_count}/{total_tests} ({success_count/total_tests*100:.1f}%)")

# Print per-symbol summary
for symbol, intervals in intraday_results.items():
    success = sum(1 for r in intervals.values() if r.get('status') == 'SUCCESS')
    print(f"   {symbol}: {success}/{len(intraday_intervals)} intervals OK")

# Price depth summary
print(f"\n2️⃣ PRICE DEPTH:")
depth_success = sum(1 for r in price_depth_results.values() 
                    if r.get('status') in ['SUCCESS', 'SUCCESS_UNCLEAR'])
print(f"   ✅ Success: {depth_success}/{len(test_symbols)} ({depth_success/len(test_symbols)*100:.1f}%)")

for symbol, result in price_depth_results.items():
    status_icon = "✅" if result.get('status') in ['SUCCESS', 'SUCCESS_UNCLEAR'] else "❌"
    print(f"   {status_icon} {symbol}: {result.get('status', 'UNKNOWN')}")

print(f"\n{'='*70}")
print(f"💡 NOTES")
print(f"{'='*70}")

if not (is_trading_hours and is_weekday):
    print("""
⚠️ Đang ngoài giờ giao dịch:
   - Intraday data có thể chỉ trả về dữ liệu phiên gần nhất
   - Price depth có thể không có dữ liệu real-time
   - Test trong giờ giao dịch (9:00-15:00, T2-T6) để có kết quả chính xác nhất
""")

# Determine overall status
if success_count > 0 or depth_success > 0:
    print("\n✅ Premium features CÓ THỂ SỬ DỤNG")
    if not (is_trading_hours and is_weekday):
        print("   (Test lại trong giờ giao dịch để verify đầy đủ)")
else:
    print("\n⚠️ Premium features có vấn đề - cần kiểm tra thêm")

print(f"\n{'='*70}")
print(f"🏁 TEST COMPLETED")
print(f"{'='*70}")
