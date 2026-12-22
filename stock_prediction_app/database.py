"""
Database Manager - Hỗ trợ Local JSON, Supabase, và MongoDB
Tự động chọn storage dựa trên environment variables
"""

import os
import json
import re
import time

from security import (hash_password, verify_password, validate_new_password,
                      default_role, VALID_ROLES)
import secrets
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict

# Load `.env` deterministically so DB selection works regardless of working directory.
try:
    from pathlib import Path
    from dotenv import load_dotenv

    _this_dir = Path(__file__).resolve().parent
    _repo_root = _this_dir.parent

    load_dotenv(dotenv_path=_this_dir / '.env', override=False)
    load_dotenv(dotenv_path=_repo_root / '.env', override=False)
except ImportError:
    pass

# Check environment for database selection
SUPABASE_URL = os.environ.get('SUPABASE_URL')
SUPABASE_KEY = os.environ.get('SUPABASE_KEY')
MONGODB_URI = os.environ.get('MONGODB_URI')

SESSION_TTL_SECONDS = int(float(os.environ.get('SESSION_TTL_HOURS', '24')) * 3600)

# Priority: MongoDB > Supabase > Local JSON
USE_MONGODB = bool(MONGODB_URI)
USE_SUPABASE = bool(SUPABASE_URL and SUPABASE_KEY) and not USE_MONGODB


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


@dataclass
class PortfolioItem:
    """Một cổ phiếu trong danh mục"""
    symbol: str
    quantity: int
    buy_price: float
    buy_date: str
    notes: str = ""
    
    def to_dict(self):
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: dict):
        return cls(**data)


class DatabaseManager:
    """
    Quản lý database - tự động chọn MongoDB, Supabase, hoặc Local JSON
    Priority: MongoDB > Supabase > Local JSON
    """
    
    def __init__(self):
        self.use_mongodb = USE_MONGODB
        self.use_supabase = USE_SUPABASE
        self.mongo_adapter = None
        
        if self.use_mongodb:
            print("🍃 Sử dụng MongoDB Atlas")
            self._init_mongodb()
        elif self.use_supabase:
            print("☁️ Sử dụng Supabase Database")
            self._init_supabase()
        else:
            print("📁 Sử dụng Local JSON Storage")
            self._init_local()
    
    def _init_mongodb(self):
        """Khởi tạo MongoDB client"""
        try:
            from database_mongo import get_mongo_db
            self.mongo_adapter = get_mongo_db()
            if self.mongo_adapter.db is None:
                print("⚠️ MongoDB không kết nối được. Chuyển sang Local JSON.")
                self.use_mongodb = False
                self._init_local()
        except ImportError as e:
            print(f"⚠️ Lỗi import MongoDB: {e}. Chuyển sang Local JSON.")
            self.use_mongodb = False
            self._init_local()
    
    def _init_supabase(self):
        """Khởi tạo Supabase client"""
        try:
            from supabase import create_client
            self.supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
        except ImportError:
            print("⚠️ Supabase không được cài đặt. Chuyển sang Local JSON.")
            self.use_supabase = False
            self._init_local()
    
    def _init_local(self):
        """Khởi tạo local storage"""
        self.data_dir = os.path.dirname(os.path.abspath(__file__))
        self.users_file = os.path.join(self.data_dir, 'users_data.json')
        self.portfolios_file = os.path.join(self.data_dir, 'portfolios_data.json')
        
        # Load data
        self.users = self._load_json(self.users_file, {})
        self.portfolios = self._load_json(self.portfolios_file, {})
    
    def _load_json(self, filepath: str, default) -> dict:
        """Load JSON file"""
        try:
            if os.path.exists(filepath):
                with open(filepath, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            print(f"⚠️ Lỗi đọc {filepath}: {e}")
        return default
    
    def _save_json(self, filepath: str, data: dict):
        """Save JSON file"""
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"❌ Lỗi lưu {filepath}: {e}")
    
    # ==================
    # USER METHODS
    # ==================
    
    def create_user(self, username: str, password: str, display_name: str = None) -> Dict:
        """Tạo user mới"""
        username = username.lower().strip()
        
        # Validate
        if not re.fullmatch(r'[a-z0-9_.]{3,32}', username):
            return {'success': False, 'message': 'Tên đăng nhập 3-32 ký tự, chỉ gồm chữ, số, "_" hoặc "."'}
        password_error = validate_new_password(password)
        if password_error:
            return {'success': False, 'message': password_error}
        
        # MongoDB
        if self.use_mongodb and self.mongo_adapter:
            result = self.mongo_adapter.register_user(username, password, "")
            if result['success']:
                return {
                    'success': True,
                    'message': 'Đăng ký thành công!',
                    'user_id': result['user_id'],
                    'username': username,
                    'display_name': display_name or username
                }
            return result
        
        # Check exists
        if self._get_user_by_username(username):
            return {'success': False, 'message': 'Tên đăng nhập đã tồn tại'}
        
        # Create user
        user_id = secrets.token_hex(8)
        password_hash = hash_password(password)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        user_data = {
            'id': user_id,
            'username': username,
            'password_hash': password_hash,
            'role': default_role(),
            'display_name': display_name or username,
            'created_at': now,
            'last_login': now
        }
        
        if self.use_supabase:
            try:
                self.supabase.table('users').insert(user_data).execute()
            except Exception as e:
                return {'success': False, 'message': f'Lỗi database: {e}'}
        else:
            self.users[user_id] = user_data
            self._save_json(self.users_file, self.users)
        
        return {
            'success': True,
            'message': 'Đăng ký thành công!',
            'user_id': user_id,
            'username': username,
            'display_name': user_data['display_name']
        }
    
    def verify_user(self, username: str, password: str) -> Dict:
        """Xác thực đăng nhập"""
        username = username.lower().strip()
        
        # MongoDB
        if self.use_mongodb and self.mongo_adapter:
            result = self.mongo_adapter.login_user(username, password)
            if result['success']:
                return {
                    'success': True,
                    'message': f'Chào mừng {result["username"]}!',
                    'user_id': result['user_id'],
                    'username': result['username'],
                    'display_name': result['username']
                }
            return result
        
        user = self._get_user_by_username(username)
        ok, needs_upgrade = verify_password(password, (user or {}).get('password_hash', ''))
        if not user or not ok:
            return {'success': False, 'message': 'Tên đăng nhập hoặc mật khẩu không đúng'}
        
        # Update last login (+ transparently upgrade legacy SHA-256 hashes)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        update = {'last_login': now}
        if needs_upgrade:
            update['password_hash'] = hash_password(password)
        if self.use_supabase:
            self.supabase.table('users').update(update).eq('id', user['id']).execute()
        else:
            self.users[user['id']].update(update)
            self._save_json(self.users_file, self.users)
        
        return {
            'success': True,
            'message': f'Chào mừng {user["display_name"]}!',
            'user_id': user['id'],
            'username': user['username'],
            'display_name': user['display_name'],
            'role': user.get('role') or default_role()
        }
    
    def _get_user_by_username(self, username: str) -> Optional[Dict]:
        """Tìm user theo username"""
        if self.use_mongodb and self.mongo_adapter:
            # MongoDB không cần hàm này - xử lý trong login_user/register_user
            return None
        if self.use_supabase:
            try:
                result = self.supabase.table('users').select('*').eq('username', username).execute()
                return result.data[0] if result.data else None
            except:
                return None
        else:
            if not hasattr(self, 'users'):
                return None
            for user in self.users.values():
                if user['username'] == username:
                    return user
            return None
    
    def get_user_by_id(self, user_id: str) -> Optional[Dict]:
        """Tìm user theo ID"""
        if self.use_mongodb and self.mongo_adapter:
            try:
                user = self.mongo_adapter.get_user(user_id)
                if not user:
                    return None
                return {'id': user['user_id'], 'username': user['username'],
                        'display_name': user['username'], 'role': user.get('role')}
            except Exception:
                return None
        if self.use_supabase:
            try:
                result = self.supabase.table('users').select('*').eq('id', user_id).execute()
                return result.data[0] if result.data else None
            except:
                return None
        else:
            if not hasattr(self, 'users'):
                return None
            return self.users.get(user_id)
    
    # ==================
    # PORTFOLIO METHODS
    # ==================
    
    def get_portfolio(self, user_id: str) -> List[Dict]:
        """Lấy danh mục của user"""
        if self.use_mongodb and self.mongo_adapter:
            return self.mongo_adapter.get_portfolio(user_id)
        elif self.use_supabase:
            try:
                result = self.supabase.table('portfolios').select('*').eq('user_id', user_id).execute()
                return result.data or []
            except:
                return []
        else:
            return self.portfolios.get(user_id, [])
    
    def add_stock(self, user_id: str, symbol: str, quantity: int, 
                  buy_price: float, buy_date: str = None, notes: str = "") -> Dict:
        """Thêm cổ phiếu vào danh mục"""
        symbol = symbol.upper().strip()
        buy_date = buy_date or datetime.now().strftime("%Y-%m-%d")
        
        if self.use_mongodb and self.mongo_adapter:
            return self.mongo_adapter.add_stock(user_id, symbol, quantity, buy_price, buy_date, notes)
        elif self.use_supabase:
            # Check if exists
            existing = self.supabase.table('portfolios').select('*')\
                .eq('user_id', user_id).eq('symbol', symbol).execute()
            
            if existing.data:
                # Update existing
                old = existing.data[0]
                total_cost = old['quantity'] * old['buy_price'] + quantity * buy_price
                total_qty = old['quantity'] + quantity
                avg_price = round(total_cost / total_qty, 2)
                
                self.supabase.table('portfolios').update({
                    'quantity': total_qty,
                    'buy_price': avg_price,
                    'notes': notes or old['notes']
                }).eq('id', old['id']).execute()
                
                return {'success': True, 'message': f'Đã cập nhật {symbol}: {total_qty} CP, giá TB: {avg_price}'}
            else:
                # Insert new
                self.supabase.table('portfolios').insert({
                    'user_id': user_id,
                    'symbol': symbol,
                    'quantity': quantity,
                    'buy_price': buy_price,
                    'buy_date': buy_date,
                    'notes': notes
                }).execute()
                return {'success': True, 'message': f'Đã thêm {quantity} CP {symbol} giá {buy_price}'}
        else:
            if user_id not in self.portfolios:
                self.portfolios[user_id] = []
            
            portfolio = self.portfolios[user_id]
            
            # Check if exists
            existing = next((p for p in portfolio if p['symbol'] == symbol), None)
            if existing:
                total_cost = existing['quantity'] * existing['buy_price'] + quantity * buy_price
                total_qty = existing['quantity'] + quantity
                existing['buy_price'] = round(total_cost / total_qty, 2)
                existing['quantity'] = total_qty
                if notes:
                    existing['notes'] = notes
                self._save_json(self.portfolios_file, self.portfolios)
                return {'success': True, 'message': f'Đã cập nhật {symbol}: {total_qty} CP, giá TB: {existing["buy_price"]}'}
            else:
                portfolio.append({
                    'symbol': symbol,
                    'quantity': quantity,
                    'buy_price': buy_price,
                    'buy_date': buy_date,
                    'notes': notes
                })
                self._save_json(self.portfolios_file, self.portfolios)
                return {'success': True, 'message': f'Đã thêm {quantity} CP {symbol} giá {buy_price}'}
    
    def remove_stock(self, user_id: str, symbol: str, quantity: int = None) -> Dict:
        """Xóa cổ phiếu khỏi danh mục"""
        symbol = symbol.upper().strip()
        
        if self.use_mongodb and self.mongo_adapter:
            return self.mongo_adapter.remove_stock(user_id, symbol)
        elif self.use_supabase:
            existing = self.supabase.table('portfolios').select('*')\
                .eq('user_id', user_id).eq('symbol', symbol).execute()
            
            if not existing.data:
                return {'success': False, 'message': f'Không tìm thấy {symbol} trong danh mục'}
            
            item = existing.data[0]
            if quantity is None or quantity >= item['quantity']:
                self.supabase.table('portfolios').delete().eq('id', item['id']).execute()
                return {'success': True, 'message': f'Đã xóa {symbol} khỏi danh mục'}
            else:
                self.supabase.table('portfolios').update({
                    'quantity': item['quantity'] - quantity
                }).eq('id', item['id']).execute()
                return {'success': True, 'message': f'Đã bán {quantity} CP {symbol}'}
        else:
            if user_id not in self.portfolios:
                return {'success': False, 'message': f'Không tìm thấy {symbol} trong danh mục'}
            
            portfolio = self.portfolios[user_id]
            item = next((p for p in portfolio if p['symbol'] == symbol), None)
            
            if not item:
                return {'success': False, 'message': f'Không tìm thấy {symbol} trong danh mục'}
            
            if quantity is None or quantity >= item['quantity']:
                portfolio.remove(item)
                self._save_json(self.portfolios_file, self.portfolios)
                return {'success': True, 'message': f'Đã xóa {symbol} khỏi danh mục'}
            else:
                item['quantity'] -= quantity
                self._save_json(self.portfolios_file, self.portfolios)
                return {'success': True, 'message': f'Đã bán {quantity} CP {symbol}'}
    
    def find_stock(self, user_id: str, symbol: str) -> Optional[Dict]:
        """Tìm cổ phiếu trong danh mục"""
        symbol = symbol.upper().strip()
        portfolio = self.get_portfolio(user_id)
        return next((p for p in portfolio if p['symbol'] == symbol), None)
    
    # ==================
    # SESSION METHODS (for multi-worker support)
    # ==================
    
    def create_session(self, user_id: str, token: str) -> bool:
        """Tạo session mới và lưu vào database"""
        # MongoDB - lưu sessions vào DB để sync giữa các workers
        if self.use_mongodb and self.mongo_adapter is not None:
            return self.mongo_adapter.create_session(user_id, token)
        
        # Fallback: lưu vào memory (không tốt cho multi-worker), có hạn dùng
        if not hasattr(self, '_sessions'):
            self._sessions = {}
        self._sessions[token] = (user_id, time.time() + SESSION_TTL_SECONDS)
        return True
    
    def get_session(self, token: str) -> Optional[str]:
        """Lấy user_id từ session token"""
        if not token:
            return None
        
        # MongoDB
        if self.use_mongodb and self.mongo_adapter is not None:
            return self.mongo_adapter.get_session(token)
        
        # Fallback: memory (hết hạn sau SESSION_TTL_HOURS)
        if hasattr(self, '_sessions'):
            entry = self._sessions.get(token)
            if not entry:
                return None
            user_id, expires_at = entry
            if time.time() > expires_at:
                self._sessions.pop(token, None)
                return None
            return user_id
        return None
    
    def delete_session(self, token: str) -> bool:
        """Xóa session (logout)"""
        # MongoDB
        if self.use_mongodb and self.mongo_adapter is not None:
            return self.mongo_adapter.delete_session(token)
        
        # Fallback: memory
        if hasattr(self, '_sessions') and token in self._sessions:
            del self._sessions[token]
            return True
        return False

    # ==================
    # ROLE MANAGEMENT (RBAC)
    # ==================

    def set_user_role(self, username: str, role: str) -> Dict:
        """Gán role (viewer/analyst/admin) cho một tài khoản."""
        username = (username or '').lower().strip()
        if role not in VALID_ROLES:
            return {'success': False, 'message': f'Role không hợp lệ: {role}'}
        if self.use_mongodb and self.mongo_adapter:
            ok = self.mongo_adapter.set_user_role(username, role)
        elif self.use_supabase:
            try:
                res = self.supabase.table('users').update({'role': role}).eq('username', username).execute()
                ok = bool(res.data)
            except Exception:
                ok = False
        else:
            user = self._get_user_by_username(username)
            ok = bool(user)
            if ok:
                self.users[user['id']]['role'] = role
                self._save_json(self.users_file, self.users)
        if not ok:
            return {'success': False, 'message': f'Không tìm thấy tài khoản {username}'}
        return {'success': True, 'username': username, 'role': role}

    def list_users(self) -> List[Dict]:
        """Danh sách tài khoản (không bao gồm password hash)."""
        if self.use_mongodb and self.mongo_adapter:
            return self.mongo_adapter.list_users()
        if self.use_supabase:
            try:
                res = self.supabase.table('users').select('id,username,role,created_at').execute()
                return res.data or []
            except Exception:
                return []
        return [{'id': u['id'], 'username': u['username'], 'role': u.get('role') or default_role(),
                 'created_at': u.get('created_at', '')} for u in self.users.values()]


# Singleton instance
db = DatabaseManager()
