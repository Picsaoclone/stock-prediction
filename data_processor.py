from vnstock import * # Import toàn bộ hàm từ bản Legacy
import pandas as pd
import numpy as np

# Cấu hình hiển thị
pd.set_option('display.max_columns', None)
pd.set_option('display.width', 1000)

def prepare_training_data(symbol, start_date, end_date):
    print(f"🔄 Đang tải dữ liệu GIÁ cho {symbol}...")

    # 1. LẤY DỮ LIỆU GIÁ (Daily)
    # Lưu ý: Bản Legacy dùng hàm stock_historical_data là đúng rồi
    df_price = stock_historical_data(symbol=symbol, 
                                     start_date=start_date, 
                                     end_date=end_date, 
                                     resolution='1D', type='stock', source='DNSE')
    
    # Kiểm tra nếu không lấy được dữ liệu giá
    if df_price is None or df_price.empty:
        print(f"❌ Không lấy được dữ liệu giá cho {symbol}. Hãy kiểm tra kết nối mạng hoặc nguồn dữ liệu.")
        return None

    df_price['time'] = pd.to_datetime(df_price['time'])
    df_price.set_index('time', inplace=True)

    print(f"🔄 Đang tải dữ liệu TÀI CHÍNH cho {symbol}...")

    # 2. LẤY CHỈ SỐ TÀI CHÍNH (Quarterly)
    # --- SỬA LỖI TẠI ĐÂY ---
    # Thay đổi 'stock_financial_ratio' thành 'financial_ratio' cho đúng bản Legacy
    df_fund = financial_ratio(symbol=symbol, report_range='quarterly', is_all=True)
    
    if df_fund is None or df_fund.empty:
        print(f"⚠️ Không lấy được chỉ số tài chính. Sẽ chỉ dùng dữ liệu giá.")
        return df_price # Trả về giá thôi nếu không có tài chính

    # Chỉ lấy các cột cốt lõi
    # Lưu ý: Tên cột bản cũ có thể khác chút, ta in ra check nếu cần. 
    # Thường là: ticker, quarter, year, priceToEarning, priceToBook, roe
    cols_fund = ['ticker', 'quarter', 'year', 'priceToEarning', 'priceToBook', 'roe']
    
    # Lọc chỉ lấy các cột tồn tại (tránh lỗi nếu thiếu cột)
    existing_cols = [col for col in cols_fund if col in df_fund.columns]
    df_fund = df_fund[existing_cols]

    # Tạo cột period để merge
    df_fund['period'] = df_fund['year'] * 10 + df_fund['quarter']

    # 3. GHÉP DỮ LIỆU
    df_price['year'] = df_price.index.year
    df_price['quarter'] = df_price.index.quarter
    df_price['period'] = df_price['year'] * 10 + df_price['quarter']

    df_final = pd.merge(df_price, df_fund, on='period', how='left')
    df_final.fillna(method='ffill', inplace=True) # Điền dữ liệu thiếu
    
    # Dọn dẹp cột thừa
    df_final.drop(columns=['year_x', 'quarter_x', 'period', 'year_y', 'quarter_y', 'ticker'], inplace=True, errors='ignore')

    return df_final

# --- CHẠY THỬ NGHIỆM ---
symbol = 'HPG' 
try:
    data = prepare_training_data(symbol, '2023-01-01', '2024-02-02')

    if data is not None:
        print(f"\n✅ THÀNH CÔNG! Đã tạo dữ liệu cho {symbol}")
        print(data.tail()) # In 5 dòng cuối xem mới nhất
        
        filename = f'{symbol}_training_data.csv'
        data.to_csv(filename)
        print(f"\n📁 Đã lưu file: {filename}")
    else:
        print("\n❌ Có lỗi: Không tạo được dữ liệu.")

except Exception as e:
    print(f"\n❌ Lỗi không mong muốn: {e}")