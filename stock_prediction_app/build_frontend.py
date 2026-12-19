#!/usr/bin/env python3
"""
Script tách Frontend từ Flask Template
Chạy: python build_frontend.py
"""

import os
import re
import shutil

def build_frontend():
    """Tách index.html từ Flask template và tạo static frontend"""
    
    src_template = 'templates/index.html'
    dest_dir = 'frontend'
    dest_file = os.path.join(dest_dir, 'index.html')
    
    # Tạo thư mục frontend
    os.makedirs(dest_dir, exist_ok=True)
    
    # Đọc template
    with open(src_template, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Thay thế API calls để dùng environment variable
    # Tìm tất cả fetch('/api/...')  và thay bằng fetch(`${API_URL}/api/...`)
    
    # Thêm config script vào đầu body
    config_script = '''
    <script>
        // API Configuration - set this in Vercel environment
        const API_URL = window.API_URL || '';
        
        // Override fetch for API calls
        const originalFetch = window.fetch;
        window.fetch = function(url, options = {}) {
            if (typeof url === 'string' && url.startsWith('/api/')) {
                url = API_URL + url;
            }
            return originalFetch.call(this, url, options);
        };
    </script>
'''
    
    # Chèn config script sau <body>
    content = content.replace('<body>', '<body>' + config_script)
    
    # Ghi file
    with open(dest_file, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print(f"✅ Đã tạo frontend tại: {dest_file}")
    print(f"📝 Cập nhật API_URL trong frontend/vercel.json")
    print(f"🚀 Deploy frontend: cd frontend && vercel")

if __name__ == '__main__':
    build_frontend()
