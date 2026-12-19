"""Test xem app có chạy được không"""
print("Starting test...")

try:
    from stock_data_loader import data_loader
    print("✅ Data loader OK")
except Exception as e:
    print(f"❌ Data loader error: {e}")

try:
    from price_zones_engine import price_zones_engine
    print("✅ Price zones engine OK")
except Exception as e:
    print(f"❌ Price zones engine error: {e}")

try:
    from flask import Flask
    app = Flask(__name__)
    print("✅ Flask OK")
except Exception as e:
    print(f"❌ Flask error: {e}")

print("\nTest complete!")
