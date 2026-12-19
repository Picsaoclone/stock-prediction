"""
Test script to measure vnstock API speed and diagnose slowness
"""
import time
import sys
from datetime import datetime

print("=" * 70)
print("🔍 VNSTOCK API SPEED TEST - Chẩn đoán tốc độ API")
print("=" * 70)
print()

# Test 1: Import speed
print("📦 Test 1: Import speed")
start = time.time()
try:
    from vnstock import Quote
    print(f"   ✅ vnstock imported in {time.time() - start:.2f}s")
except Exception as e:
    print(f"   ❌ Error importing vnstock: {e}")
    sys.exit(1)

# Test 2: Khởi tạo Quote object
print("\n🏗️  Test 2: Quote initialization")
test_symbols = ['VCB', 'VHM', 'FPT']

for symbol in test_symbols:
    start = time.time()
    try:
        quote = Quote(symbol=symbol, source='VCI')
        elapsed = time.time() - start
        print(f"   Quote({symbol}, VCI): {elapsed:.2f}s")
    except Exception as e:
        print(f"   ❌ Error with {symbol}: {e}")

# Test 3: API call speed (history)
print("\n📊 Test 3: API call speed - history()")
test_configs = [
    ('VCB', 'VCI', 30),
    ('VCB', 'VCI', 60),
    ('VCB', 'KBS', 30),
]

for symbol, source, days in test_configs:
    start = time.time()
    try:
        quote = Quote(symbol=symbol, source=source)
        end_date = datetime.now()
        from datetime import timedelta
        start_date = end_date - timedelta(days=days)
        
        df = quote.history(
            start=start_date.strftime('%Y-%m-%d'),
            end=end_date.strftime('%Y-%m-%d'),
            interval='1D'
        )
        
        elapsed = time.time() - start
        rows = len(df) if df is not None else 0
        
        if elapsed > 5:
            status = "🐌 CHẬM"
        elif elapsed > 2:
            status = "⚠️ HƠI CHẬM"
        else:
            status = "✅ ÔN"
        
        print(f"   {status} {symbol} ({source}, {days}d): {elapsed:.2f}s ({rows} rows)")
        
    except Exception as e:
        elapsed = time.time() - start
        print(f"   ❌ ERROR {symbol} ({source}, {days}d): {elapsed:.2f}s - {e}")

# Test 4: Multiple stocks sequentially
print("\n🔄 Test 4: Sequential calls (3 stocks)")
start_total = time.time()
symbols = ['VCB', 'VHM', 'FPT']

for symbol in symbols:
    start = time.time()
    try:
        quote = Quote(symbol=symbol, source='VCI')
        df = quote.history(
            start=(datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d'),
            end=datetime.now().strftime('%Y-%m-%d'),
            interval='1D'
        )
        elapsed = time.time() - start
        print(f"   {symbol}: {elapsed:.2f}s")
    except Exception as e:
        print(f"   {symbol}: ERROR - {e}")

total_elapsed = time.time() - start_total
print(f"   📌 Total time: {total_elapsed:.2f}s")
print(f"   📊 Average: {total_elapsed/len(symbols):.2f}s per stock")

# Test 5: Parallel calls
print("\n⚡ Test 5: Parallel calls (3 stocks)")
from concurrent.futures import ThreadPoolExecutor, as_completed

def fetch_stock(symbol):
    start = time.time()
    try:
        quote = Quote(symbol=symbol, source='VCI')
        df = quote.history(
            start=(datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d'),
            end=datetime.now().strftime('%Y-%m-%d'),
            interval='1D'
        )
        elapsed = time.time() - start
        return symbol, elapsed, True
    except Exception as e:
        elapsed = time.time() - start
        return symbol, elapsed, False

start_total = time.time()
with ThreadPoolExecutor(max_workers=3) as executor:
    futures = [executor.submit(fetch_stock, symbol) for symbol in symbols]
    
    for future in as_completed(futures):
        symbol, elapsed, success = future.result()
        status = "✅" if success else "❌"
        print(f"   {status} {symbol}: {elapsed:.2f}s")

total_elapsed = time.time() - start_total
print(f"   📌 Total time (parallel): {total_elapsed:.2f}s")
print(f"   🚀 Speedup: {(total_elapsed):.2f}s vs sequential")

# Summary
print("\n" + "=" * 70)
print("📋 SUMMARY - Tóm tắt")
print("=" * 70)
print("""
CHUẨN ĐOÁN:
- Nếu API calls > 5s: VCI server đang chậm → Thử KBS source hoặc cache
- Nếu API calls 2-5s: Bình thường → Dùng parallel + cache
- Nếu API calls < 2s: Tốt → Có thể tăng số lượng mã

GIẢI PHÁP:
1. ✅ Cache 30 phút (đã implement)
2. ✅ Parallel processing (đã implement)
3. ⚠️ Thử đổi source: VCI → KBS
4. ⚠️ Giảm số mã: 12 → 5-6 mã
5. ⚠️ Giảm dữ liệu: 60 → 30 ngày
""")
print("=" * 70)
