# 🚀 Deploy Stock App lên VPS 139.180.188.15

## 📋 Thông tin VPS

```
IP: 139.180.188.15
Username: root (hoặc user được cung cấp)
Password: [Nhà cung cấp gửi qua email]
```

---

## 🔐 BƯỚC 1: Kết nối SSH đến VPS

### Từ Windows PowerShell:

```powershell
# Mở PowerShell và chạy:
ssh root@139.180.188.15

# Nhập password khi được hỏi
# Nếu hiển thị "Are you sure you want to continue connecting?" → Gõ "yes"
```

**Lưu ý:** Nếu chưa có SSH trên Windows:
- Windows 10/11: SSH có sẵn
- Windows cũ hơn: Download [PuTTY](https://www.putty.org/)

### Hoặc dùng PuTTY:
1. Mở PuTTY
2. Host Name: `139.180.188.15`
3. Port: `22`
4. Click "Open" → Nhập username `root` → Nhập password

---

## ⚙️ BƯỚC 2: Setup VPS lần đầu

```bash
# 1. Update hệ thống
apt update && apt upgrade -y

# 2. Install tools cần thiết
apt install -y python3 python3-pip python3-venv nginx git curl htop nano

# 3. Tạo user mới (không dùng root)
adduser vnstock
# Nhập password cho user vnstock (VD: vnstock123)
# Enter qua các câu hỏi khác

# 4. Cấp quyền sudo cho user
usermod -aG sudo vnstock

# 5. Chuyển sang user mới
su - vnstock
```

---

## 📦 BƯỚC 3: Upload Code lên VPS

### Cách 1: Dùng Git (Nhanh nhất)

#### 3.1. Tạo GitHub Repository

**Từ Windows:**

```powershell
# Vào folder app
cd "C:\Users\Vinh\Downloads\Chứng khoán ảo\stock_prediction_app"

# Tạo .gitignore
@"
__pycache__/
*.pyc
*.pyo
.env
venv/
.venv/
cache/
*.log
test_*.py
"@ | Out-File -FilePath .gitignore -Encoding utf8

# Tạo requirements.txt
.\.venv\Scripts\pip.exe freeze > requirements.txt

# Init Git
git init
git add .
git commit -m "Initial commit"

# Đẩy lên GitHub (tạo repo trước tại github.com)
git remote add origin https://github.com/YOUR_USERNAME/stock-app.git
git branch -M main
git push -u origin main
```

#### 3.2. Clone về VPS

**Trên VPS (SSH):**

```bash
cd ~
git clone https://github.com/YOUR_USERNAME/stock-app.git
cd stock-app
```

### Cách 2: Upload trực tiếp (Dùng WinSCP)

1. **Download WinSCP**: https://winscp.net/eng/download.php
2. **Kết nối:**
   - Protocol: SFTP
   - Host: `139.180.188.15`
   - Port: `22`
   - Username: `vnstock`
   - Password: `vnstock123` (hoặc password bạn đã tạo)
3. **Upload:**
   - Left panel: `C:\Users\Vinh\Downloads\Chứng khoán ảo\stock_prediction_app`
   - Right panel: `/home/vnstock/stock-app`
   - Drag & drop toàn bộ files

---

## 🐍 BƯỚC 4: Setup Python Environment

**Trên VPS:**

```bash
cd ~/stock-app

# Tạo virtual environment
python3 -m venv venv

# Activate
source venv/bin/activate

# Upgrade pip
pip install --upgrade pip

# Install dependencies
pip install flask flask-cors pymongo google-genai vnstock pandas numpy python-dotenv requests

# Hoặc nếu có requirements.txt:
pip install -r requirements.txt
```

---

## 🔐 BƯỚC 5: Setup Environment Variables

```bash
cd ~/stock-app

# Tạo file .env
nano .env
```

**Nhập vào (Ctrl+O để save, Ctrl+X để thoát):**

```env
# MongoDB
MONGODB_URI=mongodb+srv://username:password@cluster.mongodb.net/stock_db

# Gemini AI
GEMINI_API_KEY=your_gemini_api_key_here

# Flask
FLASK_ENV=production
PORT=5000

# Data source
DATA_SOURCE=KBS
```

---

## 🧪 BƯỚC 6: Test chạy thử

```bash
cd ~/stock-app
source venv/bin/activate

# Chạy Flask
python app.py
```

**Test từ Windows PowerShell:**

```powershell
# Test API
Invoke-WebRequest -Uri "http://139.180.188.15:5000" -TimeoutSec 5
```

Nếu OK, nhấn Ctrl+C trên VPS để dừng.

---

## 🚀 BƯỚC 7: Setup Gunicorn (Production)

```bash
cd ~/stock-app
source venv/bin/activate

# Install Gunicorn
pip install gunicorn

# Test Gunicorn
gunicorn --bind 0.0.0.0:5000 --workers 2 app:app

# Nếu OK, nhấn Ctrl+C
```

### Tạo Systemd Service

```bash
# Tạo service file
sudo nano /etc/systemd/system/stock-app.service
```

**Nội dung file:**

```ini
[Unit]
Description=Stock Prediction Flask App
After=network.target

[Service]
Type=notify
User=vnstock
WorkingDirectory=/home/vnstock/stock-app
Environment="PATH=/home/vnstock/stock-app/venv/bin"
ExecStart=/home/vnstock/stock-app/venv/bin/gunicorn --workers 2 --timeout 120 --bind 0.0.0.0:5000 app:app
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

**Kích hoạt service:**

```bash
# Reload systemd
sudo systemctl daemon-reload

# Enable (tự động chạy khi reboot)
sudo systemctl enable stock-app

# Start
sudo systemctl start stock-app

# Check status
sudo systemctl status stock-app

# Xem logs
sudo journalctl -u stock-app -f
```

---

## 🌐 BƯỚC 8: Setup Nginx

```bash
# Tạo Nginx config
sudo nano /etc/nginx/sites-available/stock-app
```

**Nội dung:**

```nginx
server {
    listen 80;
    server_name 139.180.188.15;

    # Tăng buffer size
    client_max_body_size 10M;
    
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Tăng timeout cho API chậm
        proxy_connect_timeout 120s;
        proxy_send_timeout 120s;
        proxy_read_timeout 120s;
    }

    # Static files (nếu có)
    location /static {
        alias /home/vnstock/stock-app/static;
        expires 30d;
    }
}
```

**Kích hoạt:**

```bash
# Link config
sudo ln -s /etc/nginx/sites-available/stock-app /etc/nginx/sites-enabled/

# Xóa default
sudo rm /etc/nginx/sites-enabled/default

# Test config
sudo nginx -t

# Restart Nginx
sudo systemctl restart nginx
```

---

## 🔥 BƯỚC 9: Setup Firewall

```bash
# Enable firewall
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable

# Check status
sudo ufw status
```

---

## ✅ BƯỚC 10: Truy cập Website

Mở trình duyệt và vào:

```
http://139.180.188.15
```

Hoặc test API:

```powershell
# Test từ Windows
Invoke-WebRequest -Uri "http://139.180.188.15/api/recommendations/HOSE"
```

---

## 🔄 Update Code (Sau này)

**Cách 1: Dùng Git**

```bash
cd ~/stock-app

# Stop service
sudo systemctl stop stock-app

# Pull latest code
git pull origin main

# Activate venv
source venv/bin/activate

# Update dependencies (nếu cần)
pip install -r requirements.txt

# Restart
sudo systemctl start stock-app
```

**Cách 2: Upload bằng WinSCP**

```bash
# Trên VPS - Stop service
sudo systemctl stop stock-app

# Upload files bằng WinSCP
# Sau đó restart

sudo systemctl start stock-app
```

---

## 📊 Monitoring Commands

```bash
# Check app status
sudo systemctl status stock-app

# Xem logs realtime
sudo journalctl -u stock-app -f

# Xem 100 dòng logs cuối
sudo journalctl -u stock-app -n 100

# Check port 5000
sudo netstat -tulpn | grep 5000

# Check resources
htop

# Check disk
df -h

# Check memory
free -h
```

---

## 🐛 Troubleshooting

### App không start

```bash
# Xem logs chi tiết
sudo journalctl -u stock-app -n 100

# Kiểm tra Flask chạy trực tiếp
cd ~/stock-app
source venv/bin/activate
python app.py
```

### Nginx 502 Bad Gateway

```bash
# Check Flask đang chạy
sudo systemctl status stock-app

# Check port 5000
sudo netstat -tulpn | grep 5000

# Xem Nginx logs
sudo tail -f /var/log/nginx/error.log
```

### Import error

```bash
cd ~/stock-app
source venv/bin/activate

# Reinstall dependencies
pip install --upgrade pip
pip install -r requirements.txt

# Restart
sudo systemctl restart stock-app
```

---

## 🔒 Security Tips

### 1. Đổi SSH Port (Optional)

```bash
sudo nano /etc/ssh/sshd_config
# Tìm dòng: Port 22
# Đổi thành: Port 2222

sudo systemctl restart sshd

# Mở port mới trong firewall
sudo ufw allow 2222/tcp

# Kết nối SSH sau này:
# ssh vnstock@139.180.188.15 -p 2222
```

### 2. Disable Root Login

```bash
sudo nano /etc/ssh/sshd_config
# Tìm: PermitRootLogin yes
# Đổi: PermitRootLogin no

sudo systemctl restart sshd
```

### 3. Setup Fail2Ban

```bash
sudo apt install -y fail2ban
sudo systemctl enable fail2ban
sudo systemctl start fail2ban
```

---

## 📞 Quick Commands Cheatsheet

```bash
# Start/Stop/Restart
sudo systemctl start stock-app
sudo systemctl stop stock-app
sudo systemctl restart stock-app

# Logs
sudo journalctl -u stock-app -f

# Nginx
sudo systemctl restart nginx
sudo nginx -t

# Update code
cd ~/stock-app
git pull
sudo systemctl restart stock-app
```

---

## 🎯 Tóm tắt

Sau khi hoàn thành:

✅ Website: `http://139.180.188.15`  
✅ API: `http://139.180.188.15/api/recommendations/HOSE`  
✅ Auto-start khi reboot VPS  
✅ Logs tại: `sudo journalctl -u stock-app -f`

**Chi phí:** Nếu VPS 2GB RAM → ~$6-10/tháng (150k-250k VNĐ)
