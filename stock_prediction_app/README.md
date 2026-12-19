# 🎯 Ứng Dụng Dự Đoán Chứng Khoán Việt Nam

Ứng dụng web đơn giản giúp dự đoán xu hướng và đưa ra khuyến nghị MUA/BÁN/GIỮ cho các mã chứng khoán Việt Nam.

## ✨ Tính năng chính

- **🎯 Dự đoán đơn giản**: Khuyến nghị MUA/BÁN/GIỮ rõ ràng
- **📊 Phân tích kỹ thuật**: Sử dụng 7+ chỉ báo kỹ thuật (RSI, MACD, Bollinger, Stochastic, MA, Volume, ADX)
- **📈 Tổng quan thị trường**: Phân tích tổng thể từ các mã VN30
- **🔍 Tra cứu nhanh**: Nhập mã bất kỳ để phân tích
- **📱 Responsive**: Giao diện thân thiện trên mọi thiết bị
- **🎨 Đơn giản**: Thiết kế dành cho người trung niên, dễ sử dụng

## 📦 Cài đặt

### Bước 1: Cài đặt thư viện

```bash
cd stock_prediction_app
pip install -r requirements.txt
```

### Bước 2: Chạy ứng dụng

```bash
python app.py
```

### Bước 3: Mở trình duyệt

Truy cập: **http://localhost:5000**

## 🖥️ Hướng dẫn sử dụng

### Tra cứu mã cổ phiếu

1. Nhập mã chứng khoán vào ô tìm kiếm (VD: VCB, FPT, VNM)
2. Nhấn nút "Phân Tích" hoặc chọn từ danh sách gợi ý
3. Xem kết quả khuyến nghị

### Hiểu kết quả

| Khuyến nghị | Ý nghĩa |
|-------------|---------|
| **MUA MẠNH** 🟢 | Tín hiệu rất tích cực, nên cân nhắc mua |
| **MUA** 🟢 | Tín hiệu tích cực |
| **GIỮ** 🟡 | Thị trường chưa rõ ràng, nên giữ nguyên |
| **BÁN** 🔴 | Tín hiệu tiêu cực |
| **BÁN MẠNH** 🔴 | Tín hiệu rất tiêu cực, nên cân nhắc bán |

### Các chỉ số quan trọng

- **Độ tin cậy**: Phần trăm chắc chắn của dự đoán (>70% = cao)
- **Xu hướng**: TĂNG / GIẢM / ĐI NGANG
- **Mức rủi ro**: THẤP / TRUNG BÌNH / CAO

## 📊 Các chỉ báo kỹ thuật sử dụng

| Chỉ báo | Mô tả | Tín hiệu |
|---------|-------|----------|
| **RSI** | Relative Strength Index | <30 mua, >70 bán |
| **MACD** | Moving Average Convergence Divergence | Cắt lên = mua, cắt xuống = bán |
| **Bollinger Bands** | Dải biến động giá | Chạm dải dưới = mua, chạm dải trên = bán |
| **Stochastic** | Đo động lượng giá | <20 mua, >80 bán |
| **Moving Averages** | Trung bình động 20/50 ngày | Golden Cross = mua, Death Cross = bán |
| **Volume** | Khối lượng giao dịch | Xác nhận xu hướng |
| **ADX** | Average Directional Index | >25 = xu hướng mạnh |

## ⚠️ Lưu ý quan trọng

> **Disclaimer**: Đây là công cụ hỗ trợ tham khảo dựa trên phân tích kỹ thuật. 
> Không phải là khuyến nghị đầu tư chính thức. Mọi quyết định đầu tư 
> cuối cùng thuộc về bạn. Hãy cân nhắc kỹ và tham khảo thêm các nguồn 
> thông tin khác trước khi đầu tư.

## 🛠️ Cấu trúc dự án

```
stock_prediction_app/
├── app.py                 # Flask web server
├── prediction_engine.py   # Hệ thống phân tích & dự đoán
├── stock_data_loader.py   # Module tải dữ liệu từ vnstock
├── requirements.txt       # Dependencies
├── templates/
│   └── index.html        # Giao diện web responsive
└── cache/                 # Cache dữ liệu (tự tạo)
```

## 🔧 API Endpoints

Danh sách endpoint hiện được trích xuất trực tiếp từ Flask và có thể xem tại:

- **API Documentation:** `http://localhost:5000/api/docs`
- **OpenAPI JSON:** `http://localhost:5000/api/openapi.json`

| Endpoint | Method | Mô tả |
|----------|--------|-------|
| `/` | GET | Trang chủ |
| `/api/analyze/<symbol>` | GET | Phân tích một mã |
| `/api/market-overview` | GET | Tổng quan thị trường |
| `/api/top-stocks` | GET | Top cổ phiếu khuyến nghị |
| `/api/price-board` | GET | Bảng giá realtime |
| `/api/health` | GET | Health check |

## 📝 Ví dụ sử dụng API

```python
import requests

# Phân tích mã VCB
response = requests.get('http://localhost:5000/api/analyze/VCB')
data = response.json()

print(f"Mã: {data['symbol']}")
print(f"Khuyến nghị: {data['signal']}")
print(f"Độ tin cậy: {data['confidence']}%")
print(f"Lý do: {data['reasons']}")
```

## 🚀 Deploy lên server

### Sử dụng Gunicorn (Production)

```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

### Sử dụng Docker

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["gunicorn", "-w", "4", "-b", "0.0.0.0:5000", "app:app"]
```

## 📞 Hỗ trợ

Nếu gặp vấn đề, hãy kiểm tra:
1. Đã cài đặt đầy đủ thư viện chưa
2. Kết nối internet để lấy dữ liệu chứng khoán
3. Port 5000 có đang bị sử dụng không

---

**Powered by vnstock** | Made with ❤️ for Vietnamese investors
