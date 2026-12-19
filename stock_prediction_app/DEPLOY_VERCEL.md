# 🚀 Hướng dẫn Deploy lên Vercel

## Bước 1: Tạo Database trên Supabase (MIỄN PHÍ)

### 1.1 Đăng ký Supabase
1. Truy cập https://supabase.com
2. Nhấn **Start your project** → Đăng nhập bằng GitHub
3. Tạo project mới (chọn region Singapore cho nhanh)

### 1.2 Tạo Tables
Vào **SQL Editor** và chạy:

```sql
-- Table users
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    last_login TIMESTAMP
);

-- Table portfolios
CREATE TABLE portfolios (
    id SERIAL PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    symbol TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    buy_price DECIMAL(10,2) NOT NULL,
    buy_date DATE,
    notes TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Index để tìm nhanh
CREATE INDEX idx_portfolios_user_id ON portfolios(user_id);
CREATE INDEX idx_portfolios_symbol ON portfolios(symbol);
```

### 1.3 Lấy API Keys
1. Vào **Settings** → **API**
2. Copy:
   - **Project URL**: `https://xxxxx.supabase.co`
   - **anon public key**: `eyJhbGciOiJIUzI1NiIs...`

---

## Bước 2: Push code lên GitHub

```bash
# Trong folder stock_prediction_app
git init
git add .
git commit -m "Stock prediction app"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/stock-prediction.git
git push -u origin main
```

---

## Bước 3: Deploy lên Vercel

### 3.1 Kết nối với Vercel
1. Truy cập https://vercel.com
2. Đăng nhập bằng GitHub
3. Nhấn **Add New** → **Project**
4. Import repository từ GitHub

### 3.2 Cấu hình Environment Variables
Trong Vercel Dashboard → **Settings** → **Environment Variables**, thêm:

| Key | Value |
|-----|-------|
| `SUPABASE_URL` | `https://xxxxx.supabase.co` |
| `SUPABASE_KEY` | `eyJhbGciOiJIUzI1NiIs...` |

### 3.3 Deploy
Nhấn **Deploy** và chờ 1-2 phút!

---

## Cấu trúc file cho Vercel

```
stock_prediction_app/
├── app.py              # Main Flask app
├── database.py         # Database abstraction (Supabase/Local)
├── prediction_engine.py
├── stock_data_loader.py
├── requirements.txt    # Dependencies
├── vercel.json         # Vercel config
└── templates/
    └── index.html
```

---

## ⚠️ Lưu ý quan trọng

### Session trên Vercel
- Vercel là **serverless** nên session trong memory sẽ mất sau mỗi request
- Giải pháp:
  1. Lưu session token vào localStorage (đã làm)
  2. Validate session bằng cách check user trong database

### Rate Limit vnstock
- vnstock API có rate limit
- Trên Vercel, mỗi request là instance mới nên không cache được
- Cân nhắc dùng Vercel Edge Config hoặc Redis để cache

### Giới hạn miễn phí
| Service | Free Tier |
|---------|-----------|
| Vercel | 100GB bandwidth/month |
| Supabase | 500MB database, 2GB storage |

---

## 🔧 Troubleshooting

### Lỗi "Module not found"
- Kiểm tra `requirements.txt` đã có đủ packages chưa

### Lỗi "Cannot connect to Supabase"
- Kiểm tra environment variables trong Vercel
- Đảm bảo SUPABASE_URL có `https://`

### Lỗi 500 khi analyze stock
- vnstock có thể bị rate limit
- Thử lại sau vài giây

---

## 📱 Test local với Supabase

Trước khi deploy, bạn có thể test local:

```bash
# Set environment variables
set SUPABASE_URL=https://xxxxx.supabase.co
set SUPABASE_KEY=eyJhbGciOiJIUzI1NiIs...

# Chạy app
python app.py
```

Mở http://localhost:5000 để test!
