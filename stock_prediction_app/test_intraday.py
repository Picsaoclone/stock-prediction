"""
Test intraday data từ KBS vs VCI
"""
from datetime import datetime
import time

print("=" * 70)
print("🔍 TEST INTRADAY DATA - KBS vs VCI")
print("=" * 70)
print()

# Test với vnstock_data (premium)
print("📦 Test 1: Import vnstock_data")
try:
    from vnstock_data import Quote as QuotePremium
    print("   ✅ vnstock_data imported")
except ImportError as e:
    print(f"   ❌ vnstock_data not available: {e}")
    print("   Trying vnstock (free)...")
    try:
        from vnstock import Quote as QuotePremium
        print("   ✅ vnstock imported (free version)")
    except Exception as e2:
        print(f"   ❌ Cannot import: {e2}")
        exit(1)

# Test symbols
symbols = ['VHM', 'VCB', 'FPT']
sources = ['KBS', 'VCI']
intervals = ['1m', '5m', '15m']

print("\n⏰ Lưu ý: Intraday data CHỈ có trong giờ giao dịch (9:00-15:00)")
current_hour = datetime.now().hour
if current_hour < 9 or current_hour >= 15:
    print(f"   ⚠️ Hiện tại: {datetime.now().strftime('%H:%M')} - NGOÀI giờ giao dịch")
    print("   → Có thể không có dữ liệu intraday")
else:
    print(f"   ✅ Hiện tại: {datetime.now().strftime('%H:%M')} - TRONG giờ giao dịch")

print("\n📊 Test 2: Intraday data từ KBS vs VCI")
print("-" * 70)

today = datetime.now().strftime("%Y-%m-%d")

for symbol in symbols:
    print(f"\n🔹 Testing {symbol}:")
    
    for source in sources:
        print(f"   Source: {source}")
        
        for interval in intervals:
            start = time.time()
            try:
                quote = QuotePremium(symbol=symbol, source=source)
                df = quote.history(
                    start=today,
                    end=today,
                    interval=interval
                )
                
                elapsed = time.time() - start
                
                if df is not None and len(df) > 0:
                    print(f"      ✅ {interval}: {len(df)} candles ({elapsed:.2f}s)")
                    # Show first few rows
                    if len(df) <= 3:
                        print(f"         Times: {df['time'].tolist() if 'time' in df.columns else 'N/A'}")
                else:
                    print(f"      ⚠️ {interval}: NO DATA ({elapsed:.2f}s)")
                    
            except Exception as e:
                elapsed = time.time() - start
                error_msg = str(e)[:80]  # Truncate long errors
                print(f"      ❌ {interval}: ERROR ({elapsed:.2f}s) - {error_msg}")

print("\n" + "=" * 70)
print("📋 KẾT LUẬN:")
print("=" * 70)
print("""
INTRADAY DATA YÊU CẦU:
1. ✅ Phải trong giờ giao dịch (9:00-15:00 GMT+7)
2. ✅ Phải dùng vnstock_data (premium) hoặc vnstock với source hỗ trợ
3. ✅ KBS có thể không hỗ trợ intraday, VCI thường tốt hơn

GIẢI PHÁP:
- Nếu KBS không có intraday → Dùng VCI cho intraday
- Nếu ngoài giờ giao dịch → Dùng daily data thay thế
- Code đã có fallback: KBS fail → VCI
""")
print("=" * 70)
