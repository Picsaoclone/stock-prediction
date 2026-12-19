"""
Quick test VCI speed - 22/02/2026
"""
import time
from datetime import datetime, timedelta

print("🔍 TEST VCI SPEED - 22/02/2026")
print("=" * 60)

# Import
start = time.time()
from vnstock import Quote
print(f"✅ Import vnstock: {time.time() - start:.2f}s")

# Test 3 stocks với VCI
symbols = ['VCB', 'VHM', 'FPT']
print(f"\n📊 Testing {len(symbols)} stocks với VCI source...")

total_start = time.time()
for symbol in symbols:
    start = time.time()
    try:
        quote = Quote(symbol=symbol, source='VCI')
        df = quote.history(
            start=(datetime.now() - timedelta(days=60)).strftime('%Y-%m-%d'),
            end=datetime.now().strftime('%Y-%m-%d'),
            interval='1D'
        )
        elapsed = time.time() - start
        rows = len(df) if df is not None else 0
        
        if elapsed > 10:
            status = "❌ RẤT CHẬM"
        elif elapsed > 3:
            status = "⚠️ CHẬM"
        else:
            status = "✅ TỐT"
        
        print(f"   {status} {symbol}: {elapsed:.2f}s ({rows} rows)")
        
    except Exception as e:
        elapsed = time.time() - start
        print(f"   ❌ {symbol}: ERROR - {elapsed:.2f}s - {str(e)[:50]}")

total = time.time() - total_start
print(f"\n📌 TOTAL: {total:.2f}s")
print(f"📊 Average: {total/len(symbols):.2f}s per stock")

print("\n" + "=" * 60)
if total/len(symbols) > 10:
    print("❌ VCI VẪN CHẬM - Nên dùng KBS")
elif total/len(symbols) > 3:
    print("⚠️ VCI HƠI CHẬM - Cân nhắc KBS hoặc cache")
else:
    print("✅ VCI ỔN - Có thể dùng")
print("=" * 60)
