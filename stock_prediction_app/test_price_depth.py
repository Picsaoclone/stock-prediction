"""Test price depth API để check structure"""
import sys
sys.path.insert(0, '.')

from vnstock_data import Quote as QuotePremium
import traceback

print("=" * 60)
print("TEST PRICE DEPTH API - VCI & KBS")
print("=" * 60)

symbols = ['VCB', 'ACB', 'HPG']

for symbol in symbols:
    print(f"\n{'='*60}")
    print(f"Testing {symbol}")
    print('='*60)
    
    for source in ['vci', 'kbs']:
        try:
            print(f"\n--- {source.upper()} ---")
            quote = QuotePremium(symbol=symbol, source=source)
            depth_df = quote.price_depth()
            
            if depth_df is None:
                print(f"❌ API trả về None")
            elif depth_df.empty:
                print(f"⚠️ DataFrame rỗng")
            else:
                print(f"✅ Có {len(depth_df)} rows")
                print(f"Columns: {depth_df.columns.tolist()}")
                print(f"\nFirst 5 rows:\n{depth_df.head()}")
                print(f"\nData types:\n{depth_df.dtypes}")
                
        except Exception as e:
            print(f"❌ Error: {e}")
            traceback.print_exc()

print("\n" + "="*60)
