"""Test script để check API có trả về data HOSE không"""
import sys
sys.path.insert(0, '.')

from vnstock import Listing

# Test với VCI source (default)
print("=" * 60)
print("TEST API SYMBOLS BY EXCHANGE - VCI Source")
print("=" * 60)

try:
    listing = Listing(source='VCI')
    df = listing.symbols_by_exchange()
    
    if df is None or len(df) == 0:
        print("❌ API không trả về data!")
    else:
        print(f"✅ API trả về {len(df)} rows")
        print(f"\n📋 Columns: {df.columns.tolist()}")
        print(f"\n📊 First 5 rows:\n{df.head()}")
        
        # Check exchanges
        if 'exchange' in df.columns:
            exchanges = df['exchange'].unique()
            print(f"\n🏢 Exchanges found: {exchanges}")
            
            for ex in ['HOSE', 'HNX', 'UPCOM']:
                count = len(df[df['exchange'] == ex])
                print(f"  - {ex}: {count} stocks")
                if count > 0:
                    # Show first 10 symbols
                    ex_df = df[df['exchange'] == ex]
                    # Find symbol column
                    symbol_col = None
                    for col in ['ticker', 'symbol', 'code', 'organCode']:
                        if col in df.columns:
                            symbol_col = col
                            break
                    if symbol_col:
                        symbols = ex_df[symbol_col].tolist()[:10]
                        print(f"    First 10: {symbols}")
        else:
            print("⚠️ Không có column 'exchange'")
            
except Exception as e:
    print(f"❌ Error: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 60)
