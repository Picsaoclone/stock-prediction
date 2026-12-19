# 🚀 BIG UPDATE PLAN - HỆ THỐNG VÙNG XANH HỒNG + TIN TỨC

**Version**: 2.0 - Major Restructure  
**Date**: July 2, 2026  
**Status**: Planning Phase  

---

## 📋 TỔNG QUAN

### 🎯 Mục tiêu chính
Xây dựng hệ thống phân tích cổ phiếu hoàn toàn mới dựa trên:
1. **Chiến lược Supertrend "Vùng Xanh - Hồng"** (từ xanh hong.txt)
2. **Phân tích & đánh giá tin tức tự động**
3. **Nhận định sóng ngành** (sector momentum)

### ⚠️ Thay đổi lớn
- ❌ **LOẠI BỎ HOÀN TOÀN**: Hệ thống nhận định cũ (ML prediction, sentiment analysis)
- ❌ **XÓA**: `sentiment_analysis.py`, `ml_prediction.py`, `prediction_engine.py`
- ✅ **GIỮ LẠI**: Cơ sở hạ tầng tin tức (news crawler) - nâng cấp thành đánh giá tin tức
- ✅ **MỚI**: Supertrend engine, News impact scoring, Sector wave analysis

---

## 🎨 CHIẾN LƯỢC "VÙNG XANH - HỒNG" (Core Algorithm)

### 📊 Thành phần kỹ thuật

#### 1. **Supertrend Indicator**
```python
# Parameters
ATR_PERIOD = 10          # Độ dài chu kỳ ATR
MULTIPLIER = 3.0         # Hệ số nhân ATR
SOURCE = "HL2"           # (High + Low) / 2

# Logic
ATR = average_true_range(period=ATR_PERIOD)
UP_BAND = HL2 - (MULTIPLIER * ATR)      # Vùng hỗ trợ
DOWN_BAND = HL2 + (MULTIPLIER * ATR)    # Vùng kháng cự

# Xu hướng
TREND = 1 if (close > UP_BAND) else -1  # 1: Tăng (XANH), -1: Giảm (HỒNG)
```

#### 2. **Bollinger Bands** (Visualization)
```python
# Parameters
BB_LENGTH = 20
BB_STD = 2.0
BB_MA_TYPE = "SMA"       # Có thể chọn: SMA, EMA, WMA, VWMA

# Logic
MIDDLE_BAND = moving_average(close, BB_LENGTH, BB_MA_TYPE)
UPPER_BAND = MIDDLE_BAND + (BB_STD * std_dev)
LOWER_BAND = MIDDLE_BAND - (BB_STD * std_dev)

# Màu nền
BACKGROUND_COLOR = "GREEN" if TREND == 1 else "PINK"
```

#### 3. **Trading Signals**

##### 🟢 TÍN HIỆU MUA (VÙNG XANH)
```
Điều kiện: TREND chuyển từ -1 → 1
Entry Price: LOW của nến tín hiệu
Stop Loss: UP_BAND (cập nhật liên tục theo Supertrend)
Take Profit: Entry * 1.25 (+25%)
```

##### 🔴 TÍN HIỆU BÁN (VÙNG HỒNG)
```
Điều kiện: TREND chuyển từ 1 → -1
Entry Price: HIGH của nến tín hiệu
Stop Loss: DOWN_BAND (cập nhật liên tục)
Take Profit: Entry / 1.25 (-20%)
```

#### 4. **Dashboard Metrics**
```
- Trạng thái: VÙNG XANH MUA / VÙNG HỒNG BÁN
- Giá vào lệnh: [Entry Price]
- Ngày phát sinh tín hiệu: DD/MM/YYYY
- Lãi/lỗ hiện tại: +XX.XX% hoặc -XX.XX%
- Mục tiêu giá: [Take Profit]
- Stop loss động: [Current SL] (cập nhật theo Supertrend)
```

---

## 📰 HỆ THỐNG TIN TỨC MỚI

### ❌ Loại bỏ
- ~~Sentiment Analysis (ChatGPT đánh giá tích cực/tiêu cực/trung lập)~~
- ~~Chỉ số sentiment score đơn thuần~~

### ✅ Thay thế bằng: **News Impact Scoring**

#### 📊 Tiêu chí đánh giá tin tức

1. **Tác động giá (Price Impact)** - Trọng số: cấu hình riêng
   - Tin tích cực: M&A, tăng vốn, hợp đồng lớn, lợi nhuận vượt kỳ vọng
   - Tin tiêu cực: Điều tra, kiện tụng, giảm lợi nhuận, sa thải
   - Mức độ: Cao (3), Trung bình (2), Thấp (1)

2. **Độ tin cậy nguồn (Source Credibility)** - Trọng số: cấu hình riêng
   - Tier 1: Công bố chính thức từ công ty, HOSE, HNX
   - Tier 2: VnExpress, CafeF, Investing, Bloomberg
   - Tier 3: Blog, forum, nguồn không xác thực

3. **Tính thời sự (Recency)** - Trọng số: cấu hình riêng
   - Trong 24h: 100%
   - 1-3 ngày: 70%
   - 3-7 ngày: 40%
   - >7 ngày: 10%

4. **Độ phủ (Coverage)** - Trọng số: cấu hình riêng
   - Số lượng nguồn đưa tin về cùng sự kiện
   - Nhiều nguồn xác nhận → độ tin cậy cao

#### 🔢 Công thức tính News Score
```python
News_Score = (
    Price_Impact * w_price +
    Source_Credibility * w_credibility +
    Recency * w_recency +
    Coverage * w_coverage
    # w_* nạp từ cấu hình riêng (không đưa lên git)
)

# Range: 0-100
# >70: Tin tức rất tích cực
# 50-70: Tin tức tích cực
# 30-50: Trung lập
# 10-30: Tin tức tiêu cực
# <10: Tin tức rất tiêu cực
```

---

## 🌊 NHẬN ĐỊNH SÓNG NGÀNH (Sector Wave Analysis)

### 📊 Concept
Xác định ngành nào đang trong xu hướng mạnh (sóng ngành) để tăng độ chính xác cho tín hiệu mua/bán.

### 🔍 Chỉ số tính toán

#### 1. **Sector Momentum Score**
```python
# Lấy top stocks trong mỗi ngành
sectors = [
    "Ngân hàng", "Chứng khoán", "Bất động sản",
    "Thép", "Dầu khí", "Điện", "CNTT",
    "Bán lẻ", "Thực phẩm", "Hàng tiêu dùng"
]

for sector in sectors:
    # Lấy 10-20 mã đại diện
    stocks = get_sector_stocks(sector)
    
    # Tính % mã đang trong VÙNG XANH
    green_ratio = count(TREND == 1) / total_stocks
    
    # Tính momentum trung bình
    avg_momentum = mean([stock.price_change_5d for stock in stocks])
    
    # Sector Score
    sector_score = (green_ratio * 0.6) + (normalize(avg_momentum) * 0.4)
```

#### 2. **Sector Wave Signal**
```
🟢 SÓNG MẠNH (>70): Ngành đang hot, ưu tiên MUA mã trong ngành này
🟡 TRUNG LẬP (40-70): Theo dõi, chờ breakout
🔴 YẾU (< 40): Tránh mua, cân nhắc BÁN nếu đang hold
```

---

## 🎯 HỆ THỐNG TRỌNG SỐ MỚI

### ❌ LOẠI BỎ hoàn toàn
```python
# XÓA TẤT CẢ
- ML Prediction Score (từ ml_prediction.py)
- Sentiment Analysis Score (từ sentiment_analysis.py)
- Old Fundamental Score (từ fundamental_analysis.py - nếu có)
```

### ✅ BỘ LỌC TRỌNG SỐ MỚI (3 trụ cột)

```python
FINAL_SCORE = (
    Supertrend_Signal * w_supertrend +   # Chiến lược kỹ thuật chính
    News_Impact_Score * w_news +         # Tin tức ảnh hưởng
    Sector_Wave_Score * w_sector         # Sóng ngành
)
# w_* nạp từ config/zone_weights.json (không đưa lên git)
```

#### Chi tiết từng thành phần:

##### 1️⃣ **Supertrend Signal**
```python
if TREND == 1:  # VÙNG XANH
    signal_score = 100
    signal_type = "MUA"
    
    # Bonus điểm nếu mới chuyển sang XANH
    if TREND[1] == -1:
        signal_score += 20  # Fresh signal
    
    # Penalty nếu giá quá xa entry
    distance_from_entry = (current_price - entry_price) / entry_price
    if distance_from_entry > 0.15:  # Đã tăng >15%
        signal_score -= 30  # Giảm điểm vì missed entry

elif TREND == -1:  # VÙNG HỒNG
    signal_score = 0
    signal_type = "BÁN/TRÁNH"

# Normalize to 0-100
supertrend_score = min(100, max(0, signal_score))
```

##### 2️⃣ **News Impact Score**
```python
# Lấy tin tức 7 ngày gần nhất
recent_news = get_news(symbol, days=7)

# Tính weighted average
total_impact = 0
for news in recent_news:
    impact = calculate_news_impact(news)  # 0-100
    recency_weight = get_recency_weight(news.date)
    total_impact += impact * recency_weight

news_score = total_impact / len(recent_news) if recent_news else 50
```

##### 3️⃣ **Sector Wave Score**
```python
# Lấy sector của mã
sector = get_stock_sector(symbol)

# Lấy sector momentum
sector_momentum = calculate_sector_momentum(sector)

# Convert to 0-100
sector_score = sector_momentum * 100
```

#### 🎯 Quyết định cuối cùng

```python
if FINAL_SCORE >= 75:
    recommendation = "MUA MẠNH 🟢🟢🟢"
    confidence = "Rất cao"
    
elif 60 <= FINAL_SCORE < 75:
    recommendation = "MUA 🟢🟢"
    confidence = "Cao"
    
elif 50 <= FINAL_SCORE < 60:
    recommendation = "THEO DÕI 🟡"
    confidence = "Trung bình"
    
elif 35 <= FINAL_SCORE < 50:
    recommendation = "TRÁNH ⚠️"
    confidence = "Thấp"
    
else:  # < 35
    recommendation = "BÁN/THOÁT 🔴🔴"
    confidence = "Rất thấp"
```

---

## 🛠️ TECHNICAL IMPLEMENTATION

### 📁 Cấu trúc file mới

```
stock_prediction_app/
├── app.py                          # Flask app chính (giữ nguyên cấu trúc)
├── stock_data_loader.py            # Giữ nguyên (KBS source)
│
├── engines/                        # MODULE MỚI
│   ├── __init__.py
│   ├── supertrend_engine.py       # ⭐ MỚI - Core strategy
│   ├── news_impact_engine.py      # ⭐ MỚI - News scoring
│   └── sector_wave_engine.py      # ⭐ MỚI - Sector analysis
│
├── analyzers/                      # REFACTOR
│   ├── __init__.py
│   ├── news_crawler.py            # Giữ lại + nâng cấp
│   └── fundamental_analyzer.py    # Giữ lại (backup info)
│
├── scoring/                        # MODULE MỚI
│   ├── __init__.py
│   └── weight_calculator.py       # ⭐ MỚI - Final score calculation
│
├── utils/                          # Utilities
│   ├── __init__.py
│   ├── indicators.py              # ⭐ MỚI - Technical indicators (ATR, BB, MA)
│   └── cache_manager.py           # Cache cho API calls
│
├── DEPRECATED/                     # ❌ Files cũ (backup)
│   ├── sentiment_analysis.py      # XÓA - Không dùng
│   ├── ml_prediction.py           # XÓA - Không dùng
│   └── prediction_engine.py       # XÓA - Không dùng
│
└── tests/                          # Testing
    ├── test_premium_kbs.py         # Đã có
    ├── test_premium_features.py    # Đã có
    ├── test_supertrend.py          # ⭐ MỚI
    ├── test_news_impact.py         # ⭐ MỚI
    └── test_sector_wave.py         # ⭐ MỚI
```

---

## 📝 CHI TIẾT CÁC MODULE MỚI

### 1️⃣ `engines/supertrend_engine.py`

**Chức năng**: Tính toán Supertrend + Bollinger Bands, phát sinh tín hiệu mua/bán

**Input**: 
- DataFrame with OHLCV data
- Parameters: atr_period, multiplier, bb_length, bb_std

**Output**:
```python
{
    "trend": 1 or -1,                    # 1: XANH (MUA), -1: HỒNG (BÁN)
    "signal": "MUA" or "BÁN" or None,    # Tín hiệu mới nếu có
    "entry_price": float,                # Giá vào lệnh
    "stop_loss": float,                  # Stop loss hiện tại (động)
    "take_profit": float,                # Target price
    "current_pnl_pct": float,            # % lãi/lỗ hiện tại
    "signal_date": datetime,             # Ngày phát sinh tín hiệu
    "up_band": float,                    # Supertrend upper
    "down_band": float,                  # Supertrend lower
    "bb_upper": float,                   # Bollinger upper
    "bb_lower": float,                   # Bollinger lower
    "bb_middle": float,                  # Bollinger middle
    "confidence_score": 0-100            # Độ tin cậy tín hiệu
}
```

**Core functions**:
```python
def calculate_atr(high, low, close, period=10)
def calculate_supertrend(df, atr_period=10, multiplier=3.0)
def calculate_bollinger_bands(df, length=20, std=2.0, ma_type="SMA")
def detect_signal_change(df)
def calculate_dynamic_stop_loss(df, trend)
```

---

### 2️⃣ `engines/news_impact_engine.py`

**Chức năng**: Crawl tin tức → Đánh giá tác động → Tính News Impact Score

**Input**:
- symbol: str
- days_back: int (default 7)

**Output**:
```python
{
    "news_score": 0-100,              # Điểm tổng hợp
    "sentiment": "POSITIVE" | "NEGATIVE" | "NEUTRAL",
    "impact_level": "HIGH" | "MEDIUM" | "LOW",
    "news_count": int,                # Số tin tức
    "top_news": [                     # Top 5 tin quan trọng nhất
        {
            "title": str,
            "url": str,
            "date": datetime,
            "source": str,
            "impact_score": 0-100,
            "category": "M&A" | "Financial" | "Legal" | ...
        }
    ],
    "recommendation": str             # "Tin tức hỗ trợ xu hướng tăng" / ...
}
```

**Core functions**:
```python
def crawl_news(symbol, days=7)
def classify_news_category(title, content)
def calculate_price_impact(category, keywords)
def get_source_credibility(source_url)
def calculate_recency_weight(date)
def calculate_coverage_score(news_list)
def aggregate_news_score(news_list)
```

---

### 3️⃣ `engines/sector_wave_engine.py`

**Chức năng**: Phân tích động lực ngành, xác định sóng mạnh/yếu

**Input**:
- sector: str (optional, auto-detect from symbol)
- update_frequency: str (default "1h")

**Output**:
```python
{
    "sector_name": str,               # "Ngân hàng", "Thép", ...
    "sector_score": 0-100,            # Điểm tổng hợp ngành
    "wave_status": "STRONG" | "NEUTRAL" | "WEAK",
    "green_ratio": float,             # % mã trong VÙNG XANH
    "momentum_5d": float,             # Momentum 5 ngày
    "momentum_20d": float,            # Momentum 20 ngày
    "top_performers": [               # Top 5 mã tăng mạnh
        {"symbol": "VCB", "change_5d": 8.5}
    ],
    "bottom_performers": [            # Top 5 mã giảm mạnh
        {"symbol": "ABC", "change_5d": -5.2}
    ],
    "recommendation": str             # "Ưu tiên mua mã trong ngành này" / ...
}
```

**Core functions**:
```python
def get_sector_stocks(sector_name)
def calculate_green_ratio(stock_list)
def calculate_sector_momentum(stock_list, period=5)
def rank_sectors()
def get_stock_sector(symbol)
```

---

### 4️⃣ `scoring/weight_calculator.py`

**Chức năng**: Tổng hợp 3 điểm số → Đưa ra khuyến nghị cuối cùng

**Input**:
```python
{
    "supertrend_result": dict,    # Từ supertrend_engine
    "news_result": dict,          # Từ news_impact_engine
    "sector_result": dict         # Từ sector_wave_engine
}
```

**Output**:
```python
{
    "final_score": 0-100,
    "recommendation": "MUA MẠNH" | "MUA" | "THEO DÕI" | "TRÁNH" | "BÁN",
    "confidence": "Rất cao" | "Cao" | "Trung bình" | "Thấp",
    "breakdown": {
        "supertrend": ...,        # Điểm có trọng số từ Supertrend
        "news": ...,              # Điểm có trọng số từ News
        "sector": ...             # Điểm có trọng số từ Sector
    },
    "reasons": [                  # Lý do dễ hiểu cho user
        "✅ Cổ phiếu đang trong VÙNG XANH (xu hướng tăng)",
        "✅ Tin tức gần đây tích cực (score: 75/100)",
        "⚠️ Ngành đang trong giai đoạn trung lập"
    ],
    "action_items": [             # Hành động cụ thể
        "Mua trong vùng giá: 85,000 - 87,000 VNĐ",
        "Stop loss: 82,500 VNĐ",
        "Target: 106,000 VNĐ (+25%)"
    ]
}
```

---

## 🔄 MIGRATION PLAN

### Phase 1: Xây dựng Core Engines (1-2 tuần)
- [ ] Implement `utils/indicators.py` (ATR, Bollinger Bands, MA)
- [ ] Implement `engines/supertrend_engine.py`
- [ ] Test Supertrend với dữ liệu thực (VCB, HPG, FPT, ACB, VHM)
- [ ] Validate kết quả vs TradingView

### Phase 2: News & Sector Analysis (1 tuần)
- [ ] Refactor `news_crawler.py` → nâng cấp thành `news_impact_engine.py`
- [ ] Implement news classification & scoring
- [ ] Implement `engines/sector_wave_engine.py`
- [ ] Test với các ngành: Ngân hàng, Thép, CNTT

### Phase 3: Scoring System (3-5 ngày)
- [ ] Implement `scoring/weight_calculator.py`
- [ ] Tích hợp 3 engines
- [ ] Fine-tune trọng số (50-30-20)
- [ ] Test end-to-end với 20-30 mã

### Phase 4: Integration vào Flask App (3-5 ngày)
- [ ] Update API endpoints trong `app.py`
- [ ] Deprecate old prediction logic
- [ ] Update frontend để hiển thị:
  - Dashboard "VÙNG XANH - HỒNG"
  - News impact summary
  - Sector wave status
  - Final recommendation

### Phase 5: Testing & Deployment (3-5 ngày)
- [ ] Comprehensive testing
- [ ] Performance optimization
- [ ] Caching strategy cho Sector Wave (update mỗi 1h)
- [ ] Deploy lên production

---

## 📊 API ENDPOINTS MỚI

### 1. GET `/api/supertrend/<symbol>`
```json
{
    "symbol": "VCB",
    "trend": "XANH",
    "signal": "MUA",
    "entry_price": 85500,
    "stop_loss": 82300,
    "take_profit": 106875,
    "current_price": 87200,
    "pnl_pct": 1.99,
    "signal_date": "2026-06-28",
    "chart_data": {
        "dates": [...],
        "prices": [...],
        "up_band": [...],
        "down_band": [...],
        "bb_upper": [...],
        "bb_lower": [...]
    }
}
```

### 2. GET `/api/news-impact/<symbol>`
```json
{
    "symbol": "VCB",
    "news_score": 72,
    "sentiment": "POSITIVE",
    "impact_level": "MEDIUM",
    "news_count": 8,
    "top_news": [...]
}
```

### 3. GET `/api/sector-wave/<sector>` hoặc `/api/sector-wave?symbol=<symbol>`
```json
{
    "sector_name": "Ngân hàng",
    "sector_score": 78,
    "wave_status": "STRONG",
    "green_ratio": 0.85,
    "top_performers": [...]
}
```

### 4. GET `/api/recommendation/<symbol>` (MAIN API)
```json
{
    "symbol": "VCB",
    "final_score": 81,
    "recommendation": "MUA MẠNH",
    "confidence": "Rất cao",
    "breakdown": {
        "supertrend": 50,
        "news": 24,
        "sector": 16
    },
    "reasons": [...],
    "action_items": [...]
}
```

---

## 🎨 FRONTEND UPDATES

### Dashboard mới (Home page)

```
┌─────────────────────────────────────────────────────────────┐
│                 🟢 VÙNG XANH - HỒNG                         │
├─────────────────────────────────────────────────────────────┤
│  Mã CP: [VCB]                                [Search]       │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  📊 TRẠNG THÁI: VÙNG XANH MUA 🟢                            │
│                                                              │
│  Giá hiện tại:     87,200 VNĐ                               │
│  Giá vào lệnh:     85,500 VNĐ  (28/06/2026)                 │
│  Lãi/Lỗ hiện tại:  +1.99% 📈                                │
│  Stop Loss:        82,300 VNĐ (động)                        │
│  Target:           106,875 VNĐ (+25%)                       │
│                                                              │
├─────────────────────────────────────────────────────────────┤
│  📰 TIN TỨC (Score: 72/100) - TÍCH CỰC                      │
│  • [01/07] VCB công bố lợi nhuận Q2 tăng 18% YoY            │
│  • [30/06] Ký hợp đồng đầu tư 500 tỷ vào fintech           │
│                                                              │
├─────────────────────────────────────────────────────────────┤
│  🌊 SÓNG NGÀNH: Ngân hàng (Score: 78/100) - MẠNH 🟢        │
│  • 85% mã ngân hàng trong VÙNG XANH                         │
│  • Momentum 5 ngày: +3.2%                                   │
│                                                              │
├─────────────────────────────────────────────────────────────┤
│  🎯 TỔNG HỢP (Score: 81/100)                                │
│                                                              │
│  [███████████████████████████████████░░░░░]  81%            │
│                                                              │
│  ✅ KHUYẾN NGHỊ: MUA MẠNH 🟢🟢🟢                             │
│  Độ tin cậy: Rất cao                                        │
│                                                              │
│  📝 Lý do:                                                  │
│  ✅ Cổ phiếu đang trong VÙNG XANH (xu hướng tăng)           │
│  ✅ Tin tức gần đây tích cực (score: 72/100)                │
│  ✅ Ngành ngân hàng đang có sóng mạnh (78/100)              │
│                                                              │
│  💡 Hành động:                                              │
│  • Mua trong vùng: 85,000 - 87,000 VNĐ                      │
│  • Stop loss: 82,300 VNĐ                                    │
│  • Target: 106,000 VNĐ (+25%)                               │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## ⚙️ DEPENDENCIES MỚI

### Python packages cần thêm:
```bash
# Cho technical indicators
pip install ta-lib  # hoặc dùng pandas-ta
pip install pandas-ta

# Cho news processing
pip install newspaper3k
pip install beautifulsoup4
pip install requests

# Đã có (kiểm tra)
vnstock_data  # Premium API
vnstock_ta    # Technical analysis
vnstock_news  # News crawler
```

---

## 🧪 TESTING STRATEGY

### Unit Tests
```python
# test_supertrend.py
def test_atr_calculation()
def test_supertrend_trend_detection()
def test_signal_generation()
def test_stop_loss_update()

# test_news_impact.py
def test_news_classification()
def test_impact_scoring()
def test_recency_weight()

# test_sector_wave.py
def test_sector_detection()
def test_green_ratio_calculation()
def test_momentum_calculation()

# test_weight_calculator.py
def test_final_score_calculation()
def test_recommendation_logic()
```

### Integration Tests
```python
def test_end_to_end_recommendation()
def test_api_response_format()
def test_caching_mechanism()
```

### Backtesting
```python
# Kiểm tra hiệu suất chiến lược với dữ liệu lịch sử
def backtest_supertrend(symbol, start_date, end_date)
# Expected: Win rate, Sharpe ratio, Max drawdown
```

---

## 📈 SUCCESS METRICS

### Technical Metrics
- [ ] API response time < 2s cho recommendation endpoint
- [ ] Cache hit rate > 70% cho sector data
- [ ] News crawler thành công > 95%

### Business Metrics
- [ ] Win rate của tín hiệu MUA > 60%
- [ ] Average return khi follow tín hiệu > 10%
- [ ] Max drawdown < 15%

---

## 🚨 RISKS & MITIGATION

### Risk 1: Supertrend false signals
**Mitigation**: Kết hợp với News + Sector score để filter

### Risk 2: News crawler bị block
**Mitigation**: Multiple sources, rotating user agents, cache tin cũ

### Risk 3: Sector data không đủ
**Mitigation**: Fallback về industry group nếu sector nhỏ

### Risk 4: Performance với nhiều mã
**Mitigation**: Caching, async processing, batch API calls

---

## 📅 TIMELINE (Ước tính)

| Phase | Duration | Completion Date |
|-------|----------|----------------|
| Phase 1: Core Engines | 1-2 tuần | ~July 16, 2026 |
| Phase 2: News & Sector | 1 tuần | ~July 23, 2026 |
| Phase 3: Scoring System | 3-5 ngày | ~July 28, 2026 |
| Phase 4: Flask Integration | 3-5 ngày | ~Aug 2, 2026 |
| Phase 5: Testing & Deploy | 3-5 ngày | ~Aug 7, 2026 |

**Total**: ~5-6 tuần

---

## ✅ CHECKLIST

### Trước khi bắt đầu
- [x] Review chiến lược xanh hong.txt
- [x] Validate data sources (KBS tested 100% success)
- [ ] Backup code hiện tại
- [ ] Setup dev branch mới

### Trong quá trình dev
- [ ] Implement technical indicators
- [ ] Implement Supertrend engine
- [ ] Test với dữ liệu thực
- [ ] Implement News Impact engine
- [ ] Implement Sector Wave engine
- [ ] Implement Weight Calculator
- [ ] Integrate vào Flask app
- [ ] Update frontend

### Trước khi deploy
- [ ] Full test suite pass
- [ ] Backtest với data 6 tháng gần nhất
- [ ] Performance optimization
- [ ] Documentation hoàn chỉnh
- [ ] User guide viết xong

---

## 💬 NOTES

### Về Supertrend Parameters
- ATR Period = 10, Multiplier = 3.0 là default từ xanh hong.txt
- Có thể cho phép user tùy chỉnh trong settings
- Khuyến nghị: Backtest với các bộ tham số khác nhau

### Về News Impact
- Cần xây dựng keyword dictionary cho từng category
- Có thể dùng ChatGPT API để phân loại tin tức (optional)
- Ưu tiên nguồn tin chính thức

### Về Sector Wave
- Cần định nghĩa rõ mapping mã → ngành
- Update sector data mỗi 1h để giảm API calls
- Cache trong Redis nếu scale lớn

---

## 🎯 FINAL THOUGHTS

Hệ thống mới này:
- ✅ **Đơn giản hơn**: Loại bỏ ML phức tạp, tập trung vào chiến lược kỹ thuật proven
- ✅ **Trực quan hơn**: VÙNG XANH - HỒNG dễ hiểu cho trader
- ✅ **Thực tế hơn**: Kết hợp tin tức + sóng ngành + kỹ thuật
- ✅ **Có thể backtest**: Kiểm chứng được hiệu quả chiến lược

**Question**: Bạn có muốn điều chỉnh gì trong plan này không? Đặc biệt:
1. Tỷ lệ trọng số 50-30-20 có hợp lý không?
2. Có cần thêm factor nào khác không?
3. Timeline có khả thi không?
