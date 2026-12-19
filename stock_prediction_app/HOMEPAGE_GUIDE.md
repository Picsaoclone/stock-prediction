# 🏠 Hướng Dẫn Trang Chủ BTGGROUPS

## ✅ Đã Hoàn Thành

### 1. **Backend API cho Tin Tức** (`news_crawler.py`)
- ✅ Tích hợp vnstock_news crawler
- ✅ API endpoint `/api/news/finance` - Tin tức chứng khoán
- ✅ API endpoint `/api/news/realestate` - Tin tức bất động sản
- ✅ API endpoint `/api/news/all` - Cả hai loại tin
- ✅ Tự động lọc tin tức theo từ khóa (bất động sản, nhà đất, xây dựng, sửa chữa)
- ✅ Cache và error handling

### 2. **Frontend Trang Chủ** (index.html)
- ✅ Tab "Trang chủ" mới bên cạnh "Dự đoán Chứng khoán" và "Môi giới BĐS"
- ✅ Hero Section với gradient cam-xanh (#F97316 → #3B82F6)
- ✅ Features Section giới thiệu 2 chức năng chính:
  - Dự đoán Chứng khoán (AI + 1736 mã)
  - Môi giới Bất Động Sản (Mua bán, Xây dựng, Sửa chữa)
- ✅ News Section với 2 tab:
  - Tin Chứng khoán (CafeF, VietStock)
  - Tin Bất Động Sản (CafeF, BaoDauTu, PLO)
- ✅ CTA Section với nút đăng ký và hotline
- ✅ Responsive design
- ✅ Loading spinner animation
- ✅ Pulse animation cho badge "HỆ SINH THÁI ĐA NGÀNH"

### 3. **JavaScript Functions**
- ✅ `switchPage('home')` - Chuyển đến trang chủ
- ✅ `loadHomePageNews()` - Tự động tải tin tức khi vào trang chủ
- ✅ `switchNewsTab('finance'/'realestate')` - Chuyển tab tin tức
- ✅ `fetchNews(category)` - Fetch tin tức từ API
- ✅ Error handling và loading states

## 🎨 Design Highlights

### Color Scheme
- **Primary Gradient**: Cam (#F97316) → Xanh dương (#3B82F6)
- **Background**: Dark theme (#0A0A0A) với glass effects
- **Text**: White/Light gray với hierarchy rõ ràng

### Sections
1. **Hero**: 80vh, grid layout, CTA buttons, feature icons
2. **Features**: 2-column grid, hover effects, gradient icons
3. **News**: Tab navigation, news cards với source badges
4. **CTA**: Gradient background, centered layout

### Typography
- **Heading**: 2.5rem - 4rem (responsive)
- **Body**: 1.125rem
- **Small**: 0.875rem
- **Font**: Montserrat (headings), Inter (body)

## 🚀 Cách Sử Dụng

### 1. Cài Đặt Dependencies
```bash
pip install vnstock_news
```

### 2. Khởi Động Server
```bash
cd stock_prediction_app
python app.py
```

### 3. Truy Cập
- Mở trình duyệt: `http://localhost:5000`
- Hoặc qua Ngrok: `https://btggroups.com`

### 4. Điều Hướng
- Click tab **"Trang chủ"** để xem landing page
- Hero section giới thiệu 2 dịch vụ chính
- Features cards với nút "Khám Phá Ngay" / "Tìm Hiểu Thêm"
- News section tự động tải tin tức mới nhất
- Chuyển tab giữa "Tin Chứng khoán" và "Tin Bất Động Sản"

## 📱 Responsive Behavior
- **Desktop**: Grid 2 columns, full layout
- **Tablet**: Grid adapts to minmax(300px, 1fr)
- **Mobile**: Single column, stacked layout
- **Hero images**: Hidden on mobile (display: none)

## 🔧 Customization

### Thay Đổi Số Lượng Tin Tức
```javascript
// In index.html, line ~3200
const response = await fetch(`/api/news/${category}?limit=6`); // Change limit here
```

### Thay Đổi Nguồn Tin
```python
# In news_crawler.py
FINANCE_SITES = ['cafef', 'vietstock', 'baodautu', 'vneconomy']  # Add more sources
REALESTATE_SITES = ['cafef', 'baodautu', 'plo', 'dddn']  # Add more sources
```

### Thay Đổi Màu Gradient
```css
/* In index.html CSS section */
background: linear-gradient(135deg, #F97316 0%, #3B82F6 100%);
/* Change #F97316 (orange) and #3B82F6 (blue) to your colors */
```

## 📊 API Endpoints

### GET `/api/news/finance`
**Query Params:**
- `limit` (default: 6) - Số lượng bài viết

**Response:**
```json
{
  "success": true,
  "category": "finance",
  "total": 6,
  "articles": [
    {
      "url": "https://...",
      "title": "Tiêu đề bài viết",
      "short_description": "Mô tả ngắn...",
      "publish_time": "2025-01-15",
      "source": "cafef"
    }
  ]
}
```

### GET `/api/news/realestate`
**Query Params:**
- `limit` (default: 6)

**Response:** Same structure as finance

### GET `/api/news/all`
**Query Params:**
- `finance_limit` (default: 6)
- `realestate_limit` (default: 6)

**Response:**
```json
{
  "success": true,
  "finance": [...],
  "realestate": [...],
  "total": 12
}
```

## 🐛 Troubleshooting

### Tin tức không tải được
1. Kiểm tra console: `Ctrl+Shift+I` → Console tab
2. Xem lỗi API trong terminal Python
3. Đảm bảo vnstock_news đã cài đặt: `pip install vnstock_news`
4. Kiểm tra internet connection (API cần internet)

### Loading spinner không biến mất
- Reload trang: `Ctrl+F5`
- Xóa cache browser
- Kiểm tra console errors

### CSS không hiển thị đúng
- Hard refresh: `Ctrl+Shift+R`
- Xóa browser cache
- Kiểm tra file index.html đã lưu chưa

## 📝 Notes

- **vnstock_news** cần internet để crawl tin tức
- Tin tức được cache trong Python (không có caching browser-side)
- RSS feeds từ CafeF, VietStock, BaoDauTu, PLO
- Tự động lọc tin BĐS bằng keywords: "bất động sản", "nhà đất", "căn hộ", "xây dựng", "sửa chữa"
- Rate limit: Tuân theo giới hạn của vnstock_news (tránh spam requests)

## 🎯 Next Steps (Optional Enhancements)

1. **Image thumbnails** cho news cards (nếu API trả về)
2. **Pagination** cho tin tức (Load More button)
3. **Search filter** cho tin tức (tìm kiếm theo keyword)
4. **Caching** tin tức trong browser (localStorage)
5. **Animation** khi chuyển trang (fade transitions)
6. **SEO meta tags** cho trang chủ
7. **Social sharing** buttons cho tin tức

## 📞 Support

Nếu có vấn đề, liên hệ:
- Hotline: 1900 888 888
- Email: support@btggroups.com

---

**Phiên bản:** 1.0  
**Cập nhật lần cuối:** February 2026  
**Author:** GitHub Copilot + Vinh
