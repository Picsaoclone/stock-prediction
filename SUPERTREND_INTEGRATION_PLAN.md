# 📊 KẾ HOẠCH TÍCH HỢP CHIẾN LƯỢC "VÙNG XANH - HỒNG"

**Nguồn:** TradingView Pine Script - Indicator "Thehungstock"  
**Mục tiêu:** Tích hợp chiến lược Supertrend + Bollinger Bands vào hệ thống Stock Prediction App

---

## 🎯 TỔNG QUAN CHIẾN LƯỢC

### **Concept: Vùng Xanh - Vùng Hồng**

```
┌─────────────────────────────────────────────────────┐
│  VÙNG XANH (GREEN ZONE)        │  VÙNG HỒNG (PINK ZONE)      │
├─────────────────────────────────────────────────────┤
│  ✅ Xu hướng TĂNG              │  ❌ Xu hướng GIẢM            │
│  📈 Nên MUA                    │  📉 Nên BÁN hoặc chờ         │
│  🟢 Bollinger Band màu xanh    │  🔴 Bollinger Band màu hồng  │
│  💰 Entry: Low của tín hiệu    │  💰 Entry: High của tín hiệu │
│  🛡️ Stop Loss: Supertrend Up   │  🛡️ Stop Loss: Supertrend Dn │
│  🎯 Target: +25%               │  🎯 Target: -20%             │
└─────────────────────────────────────────────────────┘
```

---

## 📦 CÁC THÀNH PHẦN CẦN TÍCH HỢP

### ✅ **1. Supertrend Engine** (ĐÃ TẠO)

**File:** `stock_prediction_app/supertrend_engine.py`

**Chức năng:**
- Tính toán Supertrend indicator (ATR-based)
- Xác định xu hướng: Vùng XANH (tăng) / HỒNG (giảm)
- Phát hiện tín hiệu MUA/BÁN
- Tính toán Entry, Stop Loss, Take Profit
- Bollinger Bands cho vùng màu

**Parameters:**
```python
atr_period = 10      # Chu kỳ ATR (default)
multiplier = 3.0     # Hệ số nhân ATR (default)
bb_length = 20       # Bollinger Bands length
bb_std = 2.0         # Bollinger Bands standard deviation
```

---

### 🔧 **2. Flask API Endpoints** (CẦN TẠO)

**Endpoint 1:** `/api/supertrend/<symbol>`
```json
GET /api/supertrend/VCB

Response:
{
  "symbol": "VCB",
  "zone": "XANH",
  "zone_label": "VÙNG XANH MUA",
  "signal": "BUY",
  "entry_price": 95500,
  "current_price": 98200,
  "stop_loss": 92000,
  "take_profit": 119375,
  "pnl_percent": 2.83,
  "support_resistance": 92000,
  "signal_date": "2026-06-25",
  "bollinger_bands": {
    "upper": 100000,
    "middle": 96000,
    "lower": 92000
  }
}
```

**Endpoint 2:** `/api/supertrend/scan`
```json
POST /api/supertrend/scan
Body: {
  "symbols": ["VCB", "VHM", "HPG", "FPT"],
  "atr_period": 10,
  "multiplier": 3.0
}

Response:
{
  "results": [
    {
      "symbol": "VCB",
      "zone": "XANH",
      "signal": "BUY",
      "pnl_percent": 2.83,
      ...
    },
    ...
  ],
  "summary": {
    "total": 4,
    "green_zone": 3,
    "pink_zone": 1
  }
}
```

**Endpoint 3:** `/api/supertrend/chart/<symbol>`
```json
GET /api/supertrend/chart/VCB?days=100

Response:
{
  "symbol": "VCB",
  "data": [
    {
      "time": "2026-06-01",
      "open": 95000,
      "high": 96000,
      "low": 94500,
      "close": 95500,
      "supertrend_up": 92000,
      "supertrend_dn": 99000,
      "trend": 1,
      "signal": null,
      "bb_upper": 98000,
      "bb_middle": 95000,
      "bb_lower": 92000
    },
    ...
  ]
}
```

---

### 🎨 **3. Frontend Components** (CẦN TẠO)

#### **Component A: Dashboard Card "Vùng Xanh/Hồng"**

```html
┌──────────────────────────────────────────┐
│             VCB                          │
│  ┌────────────────────────────────────┐  │
│  │      VÙNG XANH MUA                 │  │ ← Background: Green gradient
│  ├─────────────────┬──────────────────┤  │
│  │ Ngày Mua        │ 25/06/2026       │  │
│  │ Đang lãi        │ +2.83%           │  │
│  │ Mục tiêu        │ 119,375          │  │
│  │ Hỗ trợ          │ 92,000           │  │
│  └─────────────────┴──────────────────┘  │
└──────────────────────────────────────────┘
```

**HTML Template:**
```html
<div class="supertrend-card" data-zone="{{ zone }}">
  <div class="card-header">
    <h3>{{ symbol }}</h3>
  </div>
  <div class="card-body zone-{{ zone|lower }}">
    <div class="zone-label">
      VÙNG {{ zone }} {{ 'MUA' if zone == 'XANH' else 'BÁN' }}
    </div>
    <div class="info-grid">
      <div class="info-row">
        <span>{{ 'Ngày Mua' if zone == 'XANH' else 'Ngày Bán' }}</span>
        <span>{{ signal_date }}</span>
      </div>
      <div class="info-row">
        <span>{{ 'Đang lãi' if pnl > 0 else 'Đang lỗ' }}</span>
        <span class="{{ 'profit' if pnl > 0 else 'loss' }}">
          {{ pnl_percent|round(2) }}%
        </span>
      </div>
      <div class="info-row">
        <span>Mục tiêu</span>
        <span>{{ take_profit|format_number }}</span>
      </div>
      <div class="info-row">
        <span>{{ 'Hỗ trợ' if zone == 'XANH' else 'Kháng cự' }}</span>
        <span>{{ support_resistance|format_number }}</span>
      </div>
    </div>
  </div>
</div>
```

**CSS:**
```css
.zone-xanh {
  background: linear-gradient(135deg, 
    rgba(111, 242, 164, 0.3), 
    rgba(0, 255, 0, 0.1));
  border-left: 4px solid #00ff00;
}

.zone-hong {
  background: linear-gradient(135deg, 
    rgba(252, 216, 237, 0.3), 
    rgba(255, 0, 234, 0.1));
  border-left: 4px solid #ff00ea;
}
```

#### **Component B: Chart với Supertrend Overlay**

Sử dụng **Chart.js** hoặc **Plotly.js** để vẽ:
- Candlestick chart
- Bollinger Bands (fill màu xanh/hồng)
- Supertrend lines (hỗ trợ/kháng cự)
- Buy/Sell markers (arrows)

```javascript
// Plotly config
const data = [
  // Candlestick
  {
    type: 'candlestick',
    x: dates,
    open: opens,
    high: highs,
    low: lows,
    close: closes,
    name: 'Price'
  },
  // Bollinger Bands with color fill
  {
    type: 'scatter',
    x: dates,
    y: bb_upper,
    fill: 'tonexty',
    fillcolor: zone_color, // Green or Pink
    line: { width: 0 },
    name: 'BB Upper'
  },
  {
    type: 'scatter',
    x: dates,
    y: bb_lower,
    name: 'BB Lower'
  },
  // Supertrend Support/Resistance
  {
    type: 'scatter',
    x: dates,
    y: supertrend_line,
    mode: 'lines',
    line: { color: trend_color, width: 2 },
    name: 'Supertrend'
  },
  // Buy/Sell signals
  {
    type: 'scatter',
    x: buy_dates,
    y: buy_prices,
    mode: 'markers+text',
    marker: { color: 'green', size: 12, symbol: 'triangle-up' },
    text: 'MUA',
    textposition: 'bottom',
    name: 'Buy Signal'
  }
];
```

#### **Component C: Scanner Table "Vùng Xanh/Hồng"**

```html
┌──────────────────────────────────────────────────────────────┐
│  MÃ   │  VÙNG  │  TÍN HIỆU │  ENTRY   │  HIỆN TẠI │  LÃI/LỖ │
├──────────────────────────────────────────────────────────────┤
│ VCB   │ 🟢 XANH │  MUA      │  95,500  │  98,200   │ +2.83%  │
│ VHM   │ 🟢 XANH │  MUA      │  45,000  │  46,500   │ +3.33%  │
│ HPG   │ 🔴 HỒNG │  BÁN      │  28,500  │  27,800   │ +2.46%  │
│ FPT   │ 🟢 XANH │  -        │  -       │  130,000  │  -      │
└──────────────────────────────────────────────────────────────┘
```

Có filter:
- 🟢 Chỉ xem Vùng Xanh
- 🔴 Chỉ xem Vùng Hồng
- 📈 Có tín hiệu MUA
- 📉 Có tín hiệu BÁN

---

### ⚙️ **4. Settings/Configuration** (CẦN TẠO)

**User Settings Page:**
```html
┌─────────────────────────────────────────┐
│  ⚙️ CÀI ĐẶT CHIẾN LƯỢC VÙNG XANH-HỒNG  │
├─────────────────────────────────────────┤
│  ATR Period:       [10]   ←→            │
│  Multiplier:       [3.0]  ←→            │
│  BB Length:        [20]   ←→            │
│  BB Std Dev:       [2.0]  ←→            │
│  Take Profit:      [25%]  ←→            │
│                                          │
│  [Lưu cài đặt]   [Khôi phục mặc định]  │
└─────────────────────────────────────────┘
```

Lưu trong:
- **Browser LocalStorage** (client-side)
- **User JSON** (`users_data.json`) với field mới:
```json
{
  "username": "user123",
  "supertrend_settings": {
    "atr_period": 10,
    "multiplier": 3.0,
    "bb_length": 20,
    "bb_std": 2.0,
    "take_profit_pct": 25
  }
}
```

---

### 📧 **5. Alert System** (CẦN TẠO)

**Email Alerts khi:**
- 📬 Có tín hiệu MUA mới (Vùng chuyển sang XANH)
- 📬 Có tín hiệu BÁN mới (Vùng chuyển sang HỒNG)
- 📬 Giá chạm Stop Loss
- 📬 Giá chạm Take Profit

**Implementation:**
```python
# alert_engine.py
from supertrend_engine import SupertrendEngine
import smtplib
from email.mime.text import MIMEText

def check_and_alert(symbol, user_email, user_watchlist):
    """Check for signals and send alerts"""
    # Get data
    df = loader.get_historical_data(symbol, days=100)
    
    # Analyze
    analysis = get_supertrend_analysis(symbol, df)
    
    # Check for new signal
    if analysis['signal'] == 'BUY':
        send_email(
            user_email,
            subject=f"🟢 TÍN HIỆU MUA: {symbol}",
            body=f"""
            Vùng XANH xuất hiện cho {symbol}
            
            Entry: {analysis['entry_price']}
            Stop Loss: {analysis['stop_loss']}
            Take Profit: {analysis['take_profit']}
            """
        )
```

**Cron Job / Background Task:**
- Chạy mỗi 15 phút trong giờ giao dịch
- Quét tất cả mã trong watchlist của user
- Gửi email nếu có tín hiệu mới

---

### 📱 **6. Mobile-Responsive Design** (CẦN CẢI TIẾN)

Đảm bảo Dashboard "Vùng Xanh-Hồng" responsive:
```css
/* Desktop */
.supertrend-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 20px;
}

/* Tablet */
@media (max-width: 768px) {
  .supertrend-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

/* Mobile */
@media (max-width: 480px) {
  .supertrend-grid {
    grid-template-columns: 1fr;
  }
}
```

---

## 🚀 KẾ HOẠCH TRIỂN KHAI

### **Phase 1: Backend Core** (1-2 ngày)
- [x] ✅ Tạo `supertrend_engine.py` với logic tính toán
- [ ] 🔄 Thêm API endpoints vào `app.py`:
  - `/api/supertrend/<symbol>`
  - `/api/supertrend/scan`
  - `/api/supertrend/chart/<symbol>`
- [ ] 🔄 Test API với VCB, VHM, HPG

### **Phase 2: Frontend Basic** (2-3 ngày)
- [ ] 🔄 Tạo Dashboard Card component
- [ ] 🔄 Tạo Scanner Table
- [ ] 🔄 Tích hợp vào homepage
- [ ] 🔄 CSS styling (vùng xanh/hồng)

### **Phase 3: Charts & Visualization** (2-3 ngày)
- [ ] 🔄 Bollinger Bands với màu fill
- [ ] 🔄 Supertrend lines overlay
- [ ] 🔄 Buy/Sell signal markers
- [ ] 🔄 Interactive tooltips

### **Phase 4: Advanced Features** (3-4 ngày)
- [ ] 🔄 User settings page
- [ ] 🔄 Alert system (email/push)
- [ ] 🔄 Watchlist integration
- [ ] 🔄 Backtest results

### **Phase 5: Optimization** (1-2 ngày)
- [ ] 🔄 Cache mechanism
- [ ] 🔄 Mobile responsive
- [ ] 🔄 Performance optimization
- [ ] 🔄 Error handling

---

## 📊 SO SÁNH VỚI HỆ THỐNG HIỆN TẠI

| Feature | Hiện tại | Với Supertrend | Cải thiện |
|---------|----------|----------------|-----------|
| **Tín hiệu giao dịch** | ML prediction | Supertrend (proven) | ✅ Rõ ràng hơn |
| **Entry/Exit** | Mơ hồ | Entry/SL/TP cụ thể | ✅ Chính xác |
| **Xu hướng** | Không rõ | Vùng Xanh/Hồng | ✅ Trực quan |
| **Stop Loss** | Không có | Tự động tính | ✅ Quản lý rủi ro |
| **Dashboard** | Complex | Đơn giản, màu sắc | ✅ User-friendly |
| **Backtesting** | Có | Cần tích hợp | ⏳ Pending |

---

## 💡 LỢI ÍCH CHO USER

### ✅ **Trader mới:**
- Không cần hiểu phức tạp → Chỉ cần xem "Vùng XANH" hay "HỒNG"
- Có Entry/SL/TP rõ ràng → Không phải đoán
- Dashboard trực quan → Dễ theo dõi

### ✅ **Trader có kinh nghiệm:**
- Tùy chỉnh parameters (ATR, Multiplier)
- Backtest với settings khác nhau
- Combine với fundamental analysis

### ✅ **Portfolio Manager:**
- Scanner quét toàn bộ watchlist
- Alert tự động
- Track multiple positions

---

## 🔧 CODE INTEGRATION EXAMPLE

### **app.py - Thêm API Endpoint**
```python
from supertrend_engine import get_supertrend_analysis

@app.route('/api/supertrend/<symbol>', methods=['GET'])
def supertrend_analysis(symbol):
    """Phân tích Supertrend cho 1 mã"""
    try:
        # Get parameters
        atr_period = request.args.get('atr_period', 10, type=int)
        multiplier = request.args.get('multiplier', 3.0, type=float)
        days = request.args.get('days', 100, type=int)
        
        # Load data
        df = data_loader.get_historical_data(symbol, days=days)
        
        # Analyze
        result = get_supertrend_analysis(symbol, df, atr_period, multiplier)
        
        return jsonify({
            'success': True,
            'data': result
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
```

### **Frontend - Fetch & Display**
```javascript
// Fetch Supertrend data
async function loadSupertrendData(symbol) {
  const response = await fetch(`/api/supertrend/${symbol}`);
  const data = await response.json();
  
  if (data.success) {
    displaySupertrendCard(data.data);
  }
}

function displaySupertrendCard(analysis) {
  const zoneClass = analysis.zone.toLowerCase();
  const zoneLabel = analysis.zone === 'XANH' ? 'MUA' : 'BÁN';
  
  const html = `
    <div class="supertrend-card zone-${zoneClass}">
      <h3>${analysis.symbol}</h3>
      <div class="zone-badge">VÙNG ${analysis.zone} ${zoneLabel}</div>
      <div class="info-grid">
        <div>Entry: ${analysis.entry_price}</div>
        <div>Current: ${analysis.current_price}</div>
        <div class="${analysis.pnl_percent > 0 ? 'profit' : 'loss'}">
          P&L: ${analysis.pnl_percent}%
        </div>
        <div>Target: ${analysis.take_profit}</div>
      </div>
    </div>
  `;
  
  document.getElementById('supertrend-container').innerHTML = html;
}
```

---

## 📚 TÀI LIỆU THAM KHẢO

1. **Supertrend Indicator:**
   - https://www.investopedia.com/supertrend-indicator
   - Pine Script documentation: https://www.tradingview.com/pine-script-docs/

2. **Bollinger Bands:**
   - https://www.investopedia.com/terms/b/bollingerbands.asp

3. **ATR (Average True Range):**
   - https://www.investopedia.com/terms/a/atr.asp

---

## ✅ CHECKLIST HOÀN THIỆN

### **Backend:**
- [x] Module `supertrend_engine.py`
- [ ] API endpoints trong `app.py`
- [ ] Unit tests cho SupertrendEngine
- [ ] Cache mechanism
- [ ] Error handling

### **Frontend:**
- [ ] Dashboard Card component
- [ ] Scanner Table component
- [ ] Chart với Supertrend overlay
- [ ] Settings page
- [ ] Mobile responsive

### **Features:**
- [ ] Real-time alerts
- [ ] Watchlist integration
- [ ] Backtest module
- [ ] Portfolio tracking
- [ ] Export reports (PDF/Excel)

### **Documentation:**
- [ ] User guide (Vietnamese)
- [ ] API documentation
- [ ] Video tutorial
- [ ] FAQ section

---

## 🎯 MỤC TIÊU CUỐI CÙNG

> **"Mỗi user mở app lên là biết ngay nên MUA hay BÁN, Entry bao nhiêu, SL/TP ở đâu - Không cần suy nghĩ!"**

🟢 **VÙNG XANH** = Nên nắm giữ hoặc mua thêm  
🔴 **VÙNG HỒNG** = Nên thoát hoặc chờ  

Simple. Clear. Effective.

---

**Created:** 2026-07-02  
**Status:** Planning Phase  
**Priority:** HIGH (Big Update Feature)
