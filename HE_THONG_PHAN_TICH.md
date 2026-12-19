# 📊 HỆ THỐNG PHÂN TÍCH & DỰ ĐOÁN CHỨNG KHOÁN

## 🎯 Tổng quan

Hệ thống sử dụng **7 chỉ báo kỹ thuật** kết hợp với **trọng số** để đưa ra khuyến nghị MUA/BÁN/GIỮ.

---

## 📐 CÁC CÔNG THỨC CHỈ BÁO KỸ THUẬT

### 1. RSI (Relative Strength Index) - Trọng số: cấu hình riêng

**Công thức:**
```
RSI = 100 - (100 / (1 + RS))

Trong đó:
RS = Average Gain / Average Loss (14 ngày)
Average Gain = Trung bình các phiên tăng giá
Average Loss = Trung bình các phiên giảm giá
```

**Logic quyết định:**
- **RSI < 30**: 🟢 MUA MẠNH (+2 điểm) - "Quá bán"
- **RSI 30-40**: 🟢 MUA (+1 điểm)
- **RSI 40-60**: ⚪ TRUNG LẬP (0 điểm)
- **RSI 60-70**: 🔴 BÁN (-1 điểm)
- **RSI > 70**: 🔴 BÁN MẠNH (-2 điểm) - "Quá mua"

**Ý nghĩa:**
- RSI thấp → Giá đã giảm nhiều → Có thể hồi phục
- RSI cao → Giá đã tăng nhiều → Có thể điều chỉnh

---

### 2. MACD (Moving Average Convergence Divergence) - Trọng số: cấu hình riêng

**Công thức:**
```
MACD Line = EMA(12) - EMA(26)
Signal Line = EMA(9) của MACD Line
Histogram = MACD Line - Signal Line

EMA = Exponential Moving Average
```

**Logic quyết định:**
- **MACD cắt LÊN Signal**: 🟢 MUA MẠNH (+2) - "Golden Cross"
- **MACD cắt XUỐNG Signal**: 🔴 BÁN MẠNH (-2) - "Death Cross"  
- **MACD > Signal**: 🟢 MUA (+1) - Xu hướng tăng
- **MACD < Signal**: 🔴 BÁN (-1) - Xu hướng giảm

**Ý nghĩa:**
- MACD cắt lên → Momentum tăng mạnh → Tín hiệu mua
- MACD cắt xuống → Momentum giảm → Tín hiệu bán

---

### 3. Bollinger Bands - Trọng số: cấu hình riêng

**Công thức:**
```
Middle Band = SMA(20)
Upper Band = Middle + (2 × Standard Deviation)
Lower Band = Middle - (2 × Standard Deviation)

BB Position = (Giá hiện tại - Lower) / (Upper - Lower) × 100
```

**Logic quyết định:**
- **Giá < Lower Band**: 🟢 MUA MẠNH (+2) - Giá quá thấp
- **BB Position < 20%**: 🟢 MUA (+1) - Gần dải dưới
- **BB Position 20-80%**: ⚪ TRUNG LẬP (0)
- **BB Position > 80%**: 🔴 BÁN (-1) - Gần dải trên
- **Giá > Upper Band**: 🔴 BÁN MẠNH (-2) - Giá quá cao

**Ý nghĩa:**
- Giá ra ngoài dải → Bất thường → Có thể quay về trung bình
- 95% thời gian giá nằm trong dải Bollinger

---

### 4. Stochastic Oscillator - Trọng số: cấu hình riêng

**Công thức:**
```
%K = [(Close - Lowest Low) / (Highest High - Lowest Low)] × 100
%D = SMA(3) của %K

Trong 14 ngày gần nhất
```

**Logic quyết định:**
- **%K < 20 + cắt lên %D**: 🟢 MUA MẠNH (+2)
- **%K < 20**: 🟢 MUA (+1) - Quá bán
- **%K 20-80**: ⚪ TRUNG LẬP (0)
- **%K > 80**: 🔴 BÁN (-1) - Quá mua
- **%K > 80 + cắt xuống %D**: 🔴 BÁN MẠNH (-2)

**Ý nghĩa:**
- Đo vị trí giá đóng cửa so với biên độ cao-thấp
- Stochastic thấp → Giá gần đáy → Có thể tăng

---

### 5. Moving Averages (SMA) - Trọng số: cấu hình riêng

**Công thức:**
```
SMA(n) = (P₁ + P₂ + ... + Pₙ) / n

SMA(20) = Trung bình 20 ngày
SMA(50) = Trung bình 50 ngày
```

**Logic quyết định:**
- **SMA20 cắt LÊN SMA50**: 🟢 MUA MẠNH (+2) - "Golden Cross"
- **SMA20 cắt XUỐNG SMA50**: 🔴 BÁN MẠNH (-2) - "Death Cross"
- **Giá > SMA20 > SMA50**: 🟢 MUA (+1) - Uptrend
- **Giá < SMA20 < SMA50**: 🔴 BÁN (-1) - Downtrend
- **Khác**: ⚪ TRUNG LẬP (0)

**Ý nghĩa:**
- Golden Cross → Xu hướng ngắn hạn vượt dài hạn → Tăng
- Death Cross → Xu hướng ngắn hạn giảm dưới dài hạn → Giảm

---

### 6. Volume Analysis (OBV) - Trọng số: cấu hình riêng

**Công thức:**
```
OBV = Σ (Sign(ΔPrice) × Volume)

Nếu giá tăng: OBV += Volume
Nếu giá giảm: OBV -= Volume
```

**Logic quyết định:**
- **Volume gấp 2× trung bình + giá tăng**: 🟢 MUA MẠNH (+2)
- **Volume gấp 2× trung bình + giá giảm**: 🔴 BÁN MẠNH (-2)
- **Volume gấp 1.5× + giá tăng**: 🟢 MUA (+1)
- **Volume gấp 1.5× + giá giảm**: 🔴 BÁN (-1)
- **Volume bình thường**: ⚪ TRUNG LẬP (0)

**Ý nghĩa:**
- Volume cao + giá tăng → Xác nhận xu hướng tăng
- Volume cao + giá giảm → Xác nhận xu hướng giảm

---

### 7. ADX (Average Directional Index) - Trọng số: cấu hình riêng

**Công thức:**
```
+DM = High(today) - High(yesterday) (nếu > 0)
-DM = Low(yesterday) - Low(today) (nếu > 0)

+DI = (+DM / ATR) × 100
-DI = (-DM / ATR) × 100

DX = |+DI - -DI| / (+DI + -DI) × 100
ADX = SMA(14) của DX
```

**Không cho điểm MUA/BÁN** nhưng đo **cường độ xu hướng:**
- **ADX > 40**: Xu hướng rất mạnh (tin tưởng tín hiệu hơn)
- **ADX 25-40**: Xu hướng đang hình thành
- **ADX < 25**: Thị trường đi ngang (ít tin tưởng tín hiệu)

**Ý nghĩa:**
- ADX cao → Xu hướng rõ ràng → Tín hiệu đáng tin
- ADX thấp → Đi ngang → Nên thận trọng

---

## 🧮 CÔNG THỨC TÍNH ĐIỂM TỔNG HỢP

### Bước 1: Tính điểm có trọng số

```python
Total Score = Σ (Signal × Weight)

Trong đó:
- Signal: -2, -1, 0, +1, +2 (từ 7 chỉ báo)
- Weight: Trọng số của từng chỉ báo

Ví dụ:
RSI = +2 → +2 × 0.15 = 0.30
MACD = +1 → +1 × 0.20 = 0.20
Bollinger = 0 → 0 × 0.10 = 0
... (tổng 7 chỉ báo)
```

### Bước 2: Chuẩn hóa điểm (-100 đến +100)

```python
Max Possible = Σ (2 × Weight) = 2 × 1.0 = 2.0
Normalized Score = (Total Score / Max Possible) × 100

Kết quả: -100 (rất tiêu cực) đến +100 (rất tích cực)
```

### Bước 3: Xác định tín hiệu cuối cùng

```
Score ≥ +60  → 🟢 MUA MẠNH
Score +25 đến +59 → 🟢 MUA
Score -24 đến +24 → ⚪ GIỮ
Score -59 đến -25 → 🔴 BÁN
Score ≤ -60 → 🔴 BÁN MẠNH
```

---

## 📈 CÔNG THỨC DỰ ĐOÁN GIÁ

### 1. Tính ATR (Average True Range) - Đo biến động

```python
TR = Max(High - Low, |High - Close(prev)|, |Low - Close(prev)|)
ATR = SMA(14) của TR
ATR% = (ATR / Giá hiện tại) × 100
```

### 2. Tính Momentum gần đây (5 ngày)

```python
Recent Change = [(Close(today) / Close(-5)) - 1] × 100
```

### 3. Dự đoán % thay đổi (5-10 phiên tới)

**Nếu xu hướng TĂNG:**
```python
Predicted = min(ATR% × 0.5, 3.0%) + (Score / 50)

Giải thích:
- ATR% × 0.5: Dự đoán tăng theo biến động (tối đa 3%)
- Score / 50: Điều chỉnh theo điểm tổng hợp
```

**Nếu xu hướng GIẢM:**
```python
Predicted = max(-ATR% × 0.5, -3.0%) + (Score / 50)
```

**Nếu ĐI NGANG:**
```python
Predicted = Recent Change × 0.3

(Có thể tiếp tục xu hướng ngắn hạn)
```

---

## 🎲 TÍNH CONFIDENCE (Độ tin cậy)

```python
Positive Signals = Số chỉ báo cho tín hiệu MUA (> 0)
Negative Signals = Số chỉ báo cho tín hiệu BÁN (< 0)
Total Signals = 7

Nếu tín hiệu MUA/MUA MẠNH:
    Confidence = (Positive Signals / Total Signals) × 100

Nếu tín hiệu BÁN/BÁN MẠNH:
    Confidence = (Negative Signals / Total Signals) × 100

Nếu GIỮ:
    Neutral Signals = Số chỉ báo trung lập (= 0)
    Confidence = 50 + (Neutral Signals / Total Signals) × 30
```

**Ví dụ:**
- 6/7 chỉ báo cho MUA → Confidence = 85.7%
- 3/7 chỉ báo cho BÁN + 4 trung lập → Confidence = 42.9%

---

## ⚠️ ĐÁNH GIÁ RỦI RO

```python
Volatility = Standard Deviation(Daily Returns) × 100

Nếu Volatility > 3%:
    Risk = "CAO"
Nếu Volatility 1.5-3%:
    Risk = "TRUNG BÌNH"
Nếu Volatility < 1.5%:
    Risk = "THẤP"
```

---

## 🎯 VÍ DỤ THỰC TẾ

### Case: Phân tích mã VCB

**Dữ liệu:**
- Giá hiện tại: 64,400 đ
- RSI: 45 (trung lập)
- MACD cắt lên Signal
- BB Position: 35% (gần dưới)
- Stochastic: 28 (quá bán)
- SMA20 > SMA50, Giá > SMA20
- Volume cao + giá tăng
- ADX: 32 (xu hướng tốt)

**Tính điểm:**
```
RSI (45): 0 × 0.15 = 0
MACD (cắt lên): +2 × 0.20 = 0.40
Bollinger (35%): +1 × 0.10 = 0.10
Stochastic (<30): +1 × 0.10 = 0.10
SMA (uptrend): +1 × 0.20 = 0.20
Volume (cao+tăng): +2 × 0.10 = 0.20
ADX: Không tính điểm

Total = 1.0
Normalized = (1.0 / 2.0) × 100 = +50
```

**Kết quả:**
- ✅ Tín hiệu: **MUA** (Score = +50, trong khoảng 25-59)
- 📊 Confidence: 71% (5/7 chỉ báo tích cực)
- 📈 Dự đoán: Tăng 2.1% trong 5-10 phiên
- ⚠️ Rủi ro: TRUNG BÌNH

---

## 📊 BẢN TỔNG KẾT

| Chỉ báo | Trọng số | Phạm vi | Ý nghĩa chính |
|---------|----------|---------|---------------|
| **RSI** | riêng | 0-100 | Quá mua/quá bán |
| **MACD** | riêng | Crossover | Momentum & xu hướng |
| **Bollinger** | riêng | 3 dải | Biến động giá |
| **Stochastic** | riêng | 0-100 | Vị trí trong biên độ |
| **SMA** | riêng | Crossover | Xu hướng dài hạn |
| **Volume** | riêng | So với TB | Xác nhận tín hiệu |
| **ADX** | riêng | 0-100 | Cường độ xu hướng |

**Điểm mạnh của hệ thống:**
- ✅ Kết hợp nhiều góc nhìn (giá, khối lượng, momentum, xu hướng)
- ✅ Có trọng số cho từng chỉ báo (giá trị lưu trong cấu hình riêng)
- ✅ Có confidence score để đánh giá độ tin cậy
- ✅ Đưa ra dự đoán cụ thể (%, phiên tới)

**Hạn chế:**
- ⚠️ Chỉ dựa trên phân tích kỹ thuật (technical analysis)
- ⚠️ Không xem xét yếu tố cơ bản (fundamental)
- ⚠️ Không xem xét tin tức, sự kiện vĩ mô

---

## 🔄 CẢI THIỆN TRONG TƯƠNG LAI

1. **Machine Learning**: Train model với dữ liệu lịch sử
2. **Sentiment Analysis**: Phân tích tin tức bằng AI
3. **Fundamental Analysis**: Tích hợp P/E, EPS, ROE
4. **Backtesting**: Kiểm tra hiệu quả trên dữ liệu quá khứ
5. **Dynamic Weights**: Điều chỉnh trọng số tự động

---

**Ghi chú:** Hệ thống này là **công cụ hỗ trợ**, không phải lời khuyên đầu tư. Luôn kết hợp với phân tích cơ bản và quản lý rủi ro.
