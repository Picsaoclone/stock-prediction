"""
User Authentication - Hệ thống đăng ký và đăng nhập (module cũ, giữ lại để tương thích).
Ứng dụng Flask hiện dùng database.DatabaseManager; hashing dùng chung security.py.
"""

import json
import os
from security import hash_password, verify_password
import secrets
from datetime import datetime
from typing import Dict, Optional
from dataclasses import dataclass, asdict


@dataclass
class User:
    """Thông tin người dùng"""
    id: str
    username: str
    password_hash: str
    display_name: str
    created_at: str
    last_login: str = ""
    
    def to_dict(self):
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: dict):
        return cls(**data)


class UserAuth:
    """
    Quản lý đăng ký và đăng nhập người dùng
    - Lưu trữ local bằng JSON
    - Password được hash bằng PBKDF2-HMAC-SHA256 có salt (security.py)
    - Mỗi user có ID riêng để liên kết với portfolio
    """
    
    def __init__(self, data_file: str = None):
        if data_file is None:
            data_file = os.path.join(os.path.dirname(__file__), 'users_data.json')
        self.data_file = data_file
        self.users: Dict[str, User] = {}
        self.sessions: Dict[str, str] = {}  # session_token -> user_id
        self._load_users()
    
    def _load_users(self):
        """Load users từ file JSON"""
        try:
            if os.path.exists(self.data_file):
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.users = {uid: User.from_dict(user) for uid, user in data.items()}
                print(f"👤 Đã load {len(self.users)} người dùng")
        except Exception as e:
            print(f"⚠️ Lỗi load users: {e}")
            self.users = {}
    
    def _save_users(self):
        """Lưu users vào file JSON"""
        try:
            with open(self.data_file, 'w', encoding='utf-8') as f:
                data = {uid: user.to_dict() for uid, user in self.users.items()}
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"❌ Lỗi lưu users: {e}")
    
    def _hash_password(self, password: str) -> str:
        """Salted PBKDF2-HMAC-SHA256"""
        return hash_password(password)
    
    def _generate_user_id(self) -> str:
        """Tạo user ID ngẫu nhiên"""
        return secrets.token_hex(8)
    
    def _generate_session_token(self) -> str:
        """Tạo session token"""
        return secrets.token_hex(32)
    
    def register(self, username: str, password: str, display_name: str = None) -> Dict:
        """
        Đăng ký tài khoản mới
        
        Args:
            username: Tên đăng nhập (unique)
            password: Mật khẩu
            display_name: Tên hiển thị
            
        Returns:
            Dict với thông tin kết quả
        """
        username = username.lower().strip()
        
        # Validate
        if len(username) < 3:
            return {'success': False, 'message': 'Tên đăng nhập phải có ít nhất 3 ký tự'}
        
        if len(password) < 4:
            return {'success': False, 'message': 'Mật khẩu phải có ít nhất 4 ký tự'}
        
        # Check username tồn tại
        for user in self.users.values():
            if user.username == username:
                return {'success': False, 'message': 'Tên đăng nhập đã tồn tại'}
        
        # Tạo user mới
        user_id = self._generate_user_id()
        user = User(
            id=user_id,
            username=username,
            password_hash=self._hash_password(password),
            display_name=display_name or username,
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )
        
        self.users[user_id] = user
        self._save_users()
        
        # Tự động đăng nhập sau khi đăng ký
        session_token = self._generate_session_token()
        self.sessions[session_token] = user_id
        
        return {
            'success': True,
            'message': 'Đăng ký thành công!',
            'user_id': user_id,
            'username': username,
            'display_name': user.display_name,
            'session_token': session_token
        }
    
    def login(self, username: str, password: str) -> Dict:
        """
        Đăng nhập
        
        Args:
            username: Tên đăng nhập
            password: Mật khẩu
            
        Returns:
            Dict với session token nếu thành công
        """
        username = username.lower().strip()
        
        for user in self.users.values():
            ok, needs_upgrade = verify_password(password, user.password_hash) if user.username == username else (False, False)
            if ok:
                if needs_upgrade:
                    user.password_hash = self._hash_password(password)
                # Cập nhật last login
                user.last_login = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self._save_users()
                
                # Tạo session
                session_token = self._generate_session_token()
                self.sessions[session_token] = user.id
                
                return {
                    'success': True,
                    'message': f'Chào mừng {user.display_name}!',
                    'user_id': user.id,
                    'username': user.username,
                    'display_name': user.display_name,
                    'session_token': session_token
                }
        
        return {'success': False, 'message': 'Tên đăng nhập hoặc mật khẩu không đúng'}
    
    def logout(self, session_token: str) -> Dict:
        """Đăng xuất"""
        if session_token in self.sessions:
            del self.sessions[session_token]
            return {'success': True, 'message': 'Đã đăng xuất'}
        return {'success': False, 'message': 'Session không hợp lệ'}
    
    def get_user_by_session(self, session_token: str) -> Optional[User]:
        """Lấy user từ session token"""
        if session_token in self.sessions:
            user_id = self.sessions[session_token]
            return self.users.get(user_id)
        return None
    
    def get_user_id_by_session(self, session_token: str) -> Optional[str]:
        """Lấy user_id từ session token"""
        return self.sessions.get(session_token)
    
    def validate_session(self, session_token: str) -> Dict:
        """Kiểm tra session còn hợp lệ không"""
        user = self.get_user_by_session(session_token)
        if user:
            return {
                'valid': True,
                'user_id': user.id,
                'username': user.username,
                'display_name': user.display_name
            }
        return {'valid': False}


# Singleton instance
user_auth = UserAuth()
