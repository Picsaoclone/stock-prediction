"""
Test KBS source với vnstock FREE (không cần premium)
Kiểm tra xem KBS có hoạt động ổn định không
"""

print("=" * 70)
print("🔍 TESTING KBS SOURCE WITH FREE VNSTOCK")
print("=" * 70)

# Test với vnstock free (không cần premium)
try:
    from vnstock import Quote, Listing
    print("✅ vnstock (free) import thành công")
except Exception as e:
    print(f"❌ Import failed: {e}")
    exit(1)

# Test symbols
test_symbols = ['VCB', 'ACB', 'FPT', 'HPG', 'VHM', 'GAS', 'CTG', 'BID']

print(f"\n{'='*70}")
print(f"📋 TEST 1: Listing API (KBS source)")
print(f"{'='*70}")

try:
    listing = Listing(source='kbs')
    print("✅ Listing object created")
    
    # Test all_symbols
    try:
        all_symbols = listing.all_symbols()
        if all_symbols is not None and len(all_symbols) > 0:
            print(f"✅ all_symbols(): {len(all_symbols)} symbols")
        else:
            print(f"⚠️ all_symbols(): Empty result")
    except Exception as e:
        print(f"❌ all_symbols() failed: {type(e).__name__}: {str(e)[:100]}")
    
    # Test VN30
    try:
        vn30 = listing.symbols_by_group(group='VN30')
        if vn30 is not None and len(vn30) > 0:
            print(f"✅ symbols_by_group('VN30'): {len(vn30)} symbols")
        else:
            print(f"⚠️ symbols_by_group('VN30'): Empty result")
    except Exception as e:
        print(f"❌ symbols_by_group('VN30') failed: {type(e).__name__}: {str(e)[:100]}")
    
    # Test HOSE
    try:
        hose = listing.symbols_by_exchange(exchange='HOSE')
        if hose is not None and len(hose) > 0:
            print(f"✅ symbols_by_exchange('HOSE'): {len(hose)} symbols")
        else:
            print(f"⚠️ symbols_by_exchange('HOSE'): Empty result")
    except Exception as e:
        print(f"❌ symbols_by_exchange('HOSE') failed: {type(e).__name__}: {str(e)[:100]}")
        
except Exception as e:
    print(f"❌ Listing test failed: {type(e).__name__}: {e}")

print(f"\n{'='*70}")
print(f"📊 TEST 2: Quote API (KBS source)")
print(f"Testing {len(test_symbols)} symbols sequentially with 2s delay")
print(f"{'='*70}")

from datetime import datetime, timedelta
import time

end_date = datetime.now()
start_date = end_date - timedelta(days=30)

success_count = 0
failed_count = 0
results = []

for i, symbol in enumerate(test_symbols, 1):
    print(f"\n[{i}/{len(test_symbols)}] Testing {symbol}...")
    
    try:
        quote = Quote(source='kbs', symbol=symbol)
        print(f"  ✓ Quote object created")
        
        # Get history
        df = quote.history(
            start=start_date.strftime('%Y-%m-%d'),
            end=end_date.strftime('%Y-%m-%d'),
            interval='1D'
        )
        
        if df is not None and len(df) > 0:
            print(f"  ✅ SUCCESS: {len(df)} rows")
            success_count += 1
            results.append((symbol, 'SUCCESS', len(df)))
        else:
            print(f"  ⚠️ EMPTY: No data returned")
            failed_count += 1
            results.append((symbol, 'EMPTY', 0))
            
    except Exception as e:
        error_msg = f"{type(e).__name__}: {str(e)[:80]}"
        print(f"  ❌ FAILED: {error_msg}")
        failed_count += 1
        results.append((symbol, 'FAILED', error_msg))
    
    # Delay between requests
    if i < len(test_symbols):
        time.sleep(2)

print(f"\n{'='*70}")
print(f"📊 SUMMARY")
print(f"{'='*70}")

print(f"\n✅ Success: {success_count}/{len(test_symbols)} ({success_count/len(test_symbols)*100:.1f}%)")
print(f"❌ Failed: {failed_count}/{len(test_symbols)} ({failed_count/len(test_symbols)*100:.1f}%)")

print(f"\nDetailed Results:")
for symbol, status, detail in results:
    if status == 'SUCCESS':
        print(f"  ✅ {symbol}: {detail} rows")
    elif status == 'EMPTY':
        print(f"  ⚠️ {symbol}: Empty result")
    else:
        print(f"  ❌ {symbol}: {detail}")

print(f"\n{'='*70}")
print(f"🏁 TEST COMPLETED")
print(f"{'='*70}")

if success_count == len(test_symbols):
    print("\n🎉 ALL TESTS PASSED - KBS source is working perfectly!")
    exit(0)
elif success_count > len(test_symbols) * 0.8:
    print(f"\n⚠️ MOSTLY WORKING - {success_count}/{len(test_symbols)} symbols OK")
    exit(0)
else:
    print(f"\n❌ TESTS FAILED - Only {success_count}/{len(test_symbols)} symbols working")
    exit(1)
