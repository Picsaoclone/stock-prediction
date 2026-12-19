from vnstock import *
import pandas as pd

# 1. Lấy dữ liệu lịch sử giá (OHLCV) của mã HPG
# Resolution: '1D' (ngày), '1H' (giờ), '1M' (phút) - AI cần cả ngày và phút
df_history = stock_historical_data(symbol='HPG', 
                                   start_date='2023-01-01', 
                                   end_date='2023-12-31', 
                                   resolution='1D', 
                                   type='stock')

print("--- Lịch sử giá HPG ---")
print(df_history.head())

# 2. Lấy thông tin giao dịch khối ngoại (Quan trọng cho dự đoán)
# Khối ngoại mua ròng thường là tín hiệu tăng uy tín
df_foreign = stock_ls_foreign_trading(symbol='HPG', 
                                      start_date='2023-01-01', 
                                      end_date='2023-12-31')

print("\n--- Giao dịch Khối ngoại ---")
print(df_foreign.head())

# 3. Lấy chỉ số thị trường chung (VNINDEX)
# Mã cổ phiếu lên xuống phụ thuộc 60% vào thị trường chung
df_index = stock_historical_data(symbol='VNINDEX', 
                                 start_date='2023-01-01', 
                                 end_date='2023-12-31', 
                                 resolution='1D', 
                                 type='index')