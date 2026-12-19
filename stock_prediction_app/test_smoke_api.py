"""
Smoke Test - Kiểm tra khả năng lấy dữ liệu từ vnstock API
Chạy test đơn giản KHÔNG cần Flask app
"""

import sys
import time
from datetime import datetime, timedelta

# Test vnstock_data premium
print("=" * 70)
print("🔍 SMOKE TEST - VNSTOCK API CONNECTION")
print("=" * 70)

try:
    from vnstock_data import Quote, Listing
    print("✅ vnstock_data import thành công")
    PREMIUM_AVAILABLE = True
except Exception as e:
    print(f"❌ vnstock_data import thất bại: {e}")
    PREMIUM_AVAILABLE = False
    sys.exit(1)

# Test symbols - VN30 mã phổ biến
TEST_SYMBOLS = [
    'ACB', 'BCM', 'BID', 'BVH', 'CTG', 'FPT', 'GAS', 'GVR',
    'HDB', 'HPG', 'MBB', 'MSN', 'VCB', 'VHM', 'VIC', 'VPB'
]

# Test sources
TEST_SOURCES = ['vci', 'kbs']

def test_listing_api(source='vci'):
    """Test Listing API để lấy danh sách mã"""
    print(f"\n{'='*70}")
    print(f"📋 TEST LISTING API - Source: {source.upper()}")
    print(f"{'='*70}")
    
    try:
        listing = Listing(source=source)
        print(f"✅ Listing object created successfully")
        
        # Test 1: Get all symbols
        try:
            all_symbols = listing.all_symbols()
            if all_symbols is not None and len(all_symbols) > 0:
                print(f"✅ all_symbols(): {len(all_symbols)} mã")
            else:
                print(f"⚠️ all_symbols(): Trả về rỗng")
        except Exception as e:
            print(f"❌ all_symbols() thất bại: {type(e).__name__}: {e}")
        
        # Test 2: Get VN30
        try:
            vn30 = listing.symbols_by_group(group='VN30')
            if vn30 is not None and len(vn30) > 0:
                print(f"✅ symbols_by_group('VN30'): {len(vn30)} mã")
            else:
                print(f"⚠️ symbols_by_group('VN30'): Trả về rỗng")
        except Exception as e:
            print(f"❌ symbols_by_group('VN30') thất bại: {type(e).__name__}: {e}")
        
        # Test 3: Get by exchange
        for exchange in ['HOSE', 'HNX']:
            try:
                symbols = listing.symbols_by_exchange(exchange=exchange)
                if symbols is not None and len(symbols) > 0:
                    print(f"✅ symbols_by_exchange('{exchange}'): {len(symbols)} mã")
                else:
                    print(f"⚠️ symbols_by_exchange('{exchange}'): Trả về rỗng")
            except Exception as e:
                print(f"❌ symbols_by_exchange('{exchange}') thất bại: {type(e).__name__}: {e}")
        
        return True
        
    except Exception as e:
        print(f"❌ Listing API thất bại: {type(e).__name__}: {e}")
        return False

def test_quote_api(source='vci', symbols=None, days=30):
    """Test Quote API để lấy dữ liệu giá"""
    if symbols is None:
        symbols = TEST_SYMBOLS[:5]  # Test 5 mã đầu
    
    print(f"\n{'='*70}")
    print(f"📊 TEST QUOTE API - Source: {source.upper()}")
    print(f"Testing {len(symbols)} symbols: {', '.join(symbols)}")
    print(f"{'='*70}")
    
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    results = {
        'success': [],
        'failed': []
    }
    
    for i, symbol in enumerate(symbols, 1):
        print(f"\n[{i}/{len(symbols)}] Testing {symbol}...")
        
        try:
            quote = Quote(source=source, symbol=symbol)
            print(f"  ✓ Quote object created")
            
            # Test history
            try:
                df = quote.history(
                    start=start_date.strftime('%Y-%m-%d'),
                    end=end_date.strftime('%Y-%m-%d'),
                    interval='1D'
                )
                
                if df is not None and len(df) > 0:
                    print(f"  ✅ {symbol}: {len(df)} rows (from {df['time'].min()} to {df['time'].max()})")
                    results['success'].append(symbol)
                else:
                    print(f"  ⚠️ {symbol}: DataFrame rỗng")
                    results['failed'].append((symbol, "Empty DataFrame"))
                    
            except Exception as e:
                error_msg = f"{type(e).__name__}: {str(e)[:100]}"
                print(f"  ❌ {symbol} history() thất bại: {error_msg}")
                results['failed'].append((symbol, error_msg))
            
        except Exception as e:
            error_msg = f"{type(e).__name__}: {str(e)[:100]}"
            print(f"  ❌ {symbol} Quote() thất bại: {error_msg}")
            results['failed'].append((symbol, error_msg))
        
        # Delay giữa các request để tránh rate limit
        if i < len(symbols):
            time.sleep(2)
    
    return results

def test_sequential_vs_burst(source='vci'):
    """Test xem lỗi do rate limit hay do dữ liệu không tồn tại"""
    print(f"\n{'='*70}")
    print(f"⚡ TEST SEQUENTIAL vs BURST MODE - Source: {source.upper()}")
    print(f"{'='*70}")
    
    test_symbols = ['VCB', 'ACB', 'FPT', 'HPG', 'VHM']
    
    # Test 1: Sequential với delay
    print(f"\n🐢 TEST 1: Sequential mode (2s delay giữa các request)")
    print("-" * 70)
    sequential_results = test_quote_api(source=source, symbols=test_symbols, days=10)
    
    print(f"\n📈 SEQUENTIAL RESULTS:")
    print(f"  ✅ Success: {len(sequential_results['success'])} / {len(test_symbols)}")
    print(f"  ❌ Failed: {len(sequential_results['failed'])} / {len(test_symbols)}")
    
    # Wait a bit before burst test
    print(f"\n⏱️ Waiting 10 seconds before burst test...")
    time.sleep(10)
    
    # Test 2: Burst mode (no delay) - would need threading, skip for now
    print(f"\n🚀 TEST 2: Burst mode (SKIPPED - use concurrent test instead)")
    
    return sequential_results

def print_summary(listing_results, quote_results):
    """In tóm tắt kết quả"""
    print(f"\n{'='*70}")
    print(f"📊 SUMMARY - SMOKE TEST RESULTS")
    print(f"{'='*70}")
    
    print(f"\n1️⃣ Listing API:")
    for source, result in listing_results.items():
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"   {source.upper()}: {status}")
    
    print(f"\n2️⃣ Quote API:")
    for source, results in quote_results.items():
        total = len(results['success']) + len(results['failed'])
        success_rate = (len(results['success']) / total * 100) if total > 0 else 0
        print(f"   {source.upper()}: {len(results['success'])}/{total} symbols ({success_rate:.1f}%)")
        
        if results['failed']:
            print(f"\n   Failed symbols on {source.upper()}:")
            for symbol, error in results['failed'][:5]:  # Show first 5 failures
                print(f"     ❌ {symbol}: {error[:80]}")
            if len(results['failed']) > 5:
                print(f"     ... and {len(results['failed']) - 5} more")

def main():
    """Main test runner"""
    print(f"\n⏱️ Start time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    listing_results = {}
    quote_results = {}
    
    # Test each source
    for source in TEST_SOURCES:
        print(f"\n\n{'#'*70}")
        print(f"# TESTING SOURCE: {source.upper()}")
        print(f"{'#'*70}")
        
        # Test Listing API
        listing_results[source] = test_listing_api(source=source)
        
        time.sleep(3)  # Wait between tests
        
        # Test Quote API with sequential mode
        quote_results[source] = test_quote_api(
            source=source, 
            symbols=TEST_SYMBOLS[:8],  # Test first 8 symbols
            days=30
        )
    
    # Print summary
    print_summary(listing_results, quote_results)
    
    print(f"\n⏱️ End time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"\n{'='*70}")
    print("🏁 SMOKE TEST COMPLETED")
    print(f"{'='*70}\n")

if __name__ == "__main__":
    main()
