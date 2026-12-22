"""
MongoDB Database Adapter
Sử dụng cho deployment lên Railway + MongoDB Atlas
"""

from pymongo import MongoClient
from datetime import datetime
from typing import Optional, List, Dict
import os

from security import hash_password, verify_password, default_role, VALID_ROLES


class MongoDBAdapter:
    """MongoDB adapter thay thế cho Local JSON storage"""
    
    def __init__(self):
        self.uri = os.environ.get('MONGODB_URI', '')
        self.client = None
        self.db = None
        
        if self.uri:
            try:
                # Fix SSL issues on some platforms
                import ssl
                # Certificate validation stays ON unless explicitly disabled for a
                # broken local CA store (MONGODB_TLS_ALLOW_INVALID=1, dev only).
                allow_invalid = str(os.environ.get('MONGODB_TLS_ALLOW_INVALID', '0')).lower() in {'1', 'true', 'yes'}
                self.client = MongoClient(
                    self.uri,
                    serverSelectionTimeoutMS=5000,
                    tls=True,
                    tlsAllowInvalidCertificates=allow_invalid
                )
                self.db = self.client.stock_prediction
                # Test connection
                self.client.admin.command('ping')
                print("✅ Kết nối MongoDB Atlas thành công")
            except Exception as e:
                print(f"❌ Lỗi kết nối MongoDB: {e}")
                self.client = None
                self.db = None
        else:
            print("⚠️ MONGODB_URI chưa được cấu hình")
    
    def _hash_password(self, password: str) -> str:
        """Salted PBKDF2-HMAC-SHA256 (xem security.hash_password)."""
        return hash_password(password)
    
    # ==================== USER MANAGEMENT ====================
    
    def register_user(self, username: str, password: str, email: str = "") -> dict:
        """Đăng ký user mới"""
        if self.db is None:
            return {'success': False, 'message': 'Database không khả dụng'}
        
        try:
            # Kiểm tra username đã tồn tại
            if self.db.users.find_one({'username': username}):
                return {'success': False, 'message': 'Tên đăng nhập đã tồn tại'}
            
            # Tạo user mới
            user_id = f"user_{datetime.now().strftime('%Y%m%d%H%M%S')}_{username}"
            user_doc = {
                'user_id': user_id,
                'username': username,
                'password_hash': self._hash_password(password),
                'email': email,
                'role': default_role(),
                'created_at': datetime.now(),
                'last_login': None
            }
            
            self.db.users.insert_one(user_doc)
            return {'success': True, 'message': 'Đăng ký thành công', 'user_id': user_id}
            
        except Exception as e:
            return {'success': False, 'message': f'Lỗi: {str(e)}'}
    
    def login_user(self, username: str, password: str) -> dict:
        """Đăng nhập và trả về thông tin user"""
        if self.db is None:
            return {'success': False, 'message': 'Database không khả dụng'}
        
        try:
            user = self.db.users.find_one({'username': username})
            ok, needs_upgrade = verify_password(password, (user or {}).get('password_hash', ''))
            if not user or not ok:
                return {'success': False, 'message': 'Sai tên đăng nhập hoặc mật khẩu'}

            update = {'last_login': datetime.now()}
            if needs_upgrade:
                # Legacy unsalted SHA-256 -> PBKDF2 on first successful login
                update['password_hash'] = self._hash_password(password)
            self.db.users.update_one({'_id': user['_id']}, {'$set': update})

            return {
                'success': True,
                'user_id': user['user_id'],
                'username': user['username'],
                'role': user.get('role') or default_role(),
                'message': 'Đăng nhập thành công'
            }
            
        except Exception as e:
            return {'success': False, 'message': f'Lỗi: {str(e)}'}
    
    def get_user(self, user_id: str) -> Optional[dict]:
        """Lấy thông tin user"""
        if self.db is None:
            return None
        
        user = self.db.users.find_one({'user_id': user_id})
        if user:
            return {
                'user_id': user['user_id'],
                'username': user['username'],
                'email': user.get('email', ''),
                'role': user.get('role') or default_role(),
                'created_at': user.get('created_at')
            }
        return None

    def set_user_role(self, username: str, role: str) -> bool:
        if self.db is None or role not in VALID_ROLES:
            return False
        result = self.db.users.update_one({'username': username}, {'$set': {'role': role}})
        return result.matched_count > 0

    def list_users(self) -> List[dict]:
        if self.db is None:
            return []
        return [{'id': u['user_id'], 'username': u['username'], 'role': u.get('role') or default_role(),
                 'created_at': str(u.get('created_at') or '')}
                for u in self.db.users.find({}, {'password_hash': 0})]
    
    # ==================== PORTFOLIO MANAGEMENT ====================
    
    def get_portfolio(self, user_id: str) -> List[dict]:
        """Lấy danh mục đầu tư của user"""
        if self.db is None:
            return []
        
        try:
            portfolio = self.db.portfolios.find_one({'user_id': user_id})
            if portfolio:
                return portfolio.get('stocks', [])
            return []
        except Exception as e:
            print(f"Error getting portfolio: {e}")
            return []
    
    def add_stock(self, user_id: str, symbol: str, quantity: int, 
                  buy_price: float, buy_date: str = None, notes: str = "") -> dict:
        """Thêm cổ phiếu vào danh mục"""
        if self.db is None:
            return {'success': False, 'message': 'Database không khả dụng'}
        
        try:
            symbol = symbol.upper().strip()
            
            # Tìm hoặc tạo portfolio
            portfolio = self.db.portfolios.find_one({'user_id': user_id})
            
            new_stock = {
                'symbol': symbol,
                'quantity': quantity,
                'buy_price': buy_price,
                'buy_date': buy_date or datetime.now().strftime('%Y-%m-%d'),
                'notes': notes,
                'added_at': datetime.now()
            }
            
            if portfolio:
                # Kiểm tra đã có mã này chưa
                stocks = portfolio.get('stocks', [])
                existing_idx = next((i for i, s in enumerate(stocks) if s['symbol'] == symbol), None)
                
                if existing_idx is not None:
                    # Cập nhật (tính giá trung bình)
                    old = stocks[existing_idx]
                    total_qty = old['quantity'] + quantity
                    avg_price = (old['quantity'] * old['buy_price'] + quantity * buy_price) / total_qty
                    stocks[existing_idx] = {
                        **old,
                        'quantity': total_qty,
                        'buy_price': round(avg_price, 2),
                        'updated_at': datetime.now()
                    }
                else:
                    stocks.append(new_stock)
                
                self.db.portfolios.update_one(
                    {'user_id': user_id},
                    {'$set': {'stocks': stocks, 'updated_at': datetime.now()}}
                )
            else:
                # Tạo portfolio mới
                self.db.portfolios.insert_one({
                    'user_id': user_id,
                    'stocks': [new_stock],
                    'created_at': datetime.now(),
                    'updated_at': datetime.now()
                })
            
            return {'success': True, 'message': f'Đã thêm {symbol} vào danh mục'}
            
        except Exception as e:
            return {'success': False, 'message': f'Lỗi: {str(e)}'}
    
    def remove_stock(self, user_id: str, symbol: str) -> dict:
        """Xóa cổ phiếu khỏi danh mục"""
        if self.db is None:
            return {'success': False, 'message': 'Database không khả dụng'}
        
        try:
            symbol = symbol.upper().strip()
            
            result = self.db.portfolios.update_one(
                {'user_id': user_id},
                {'$pull': {'stocks': {'symbol': symbol}}}
            )
            
            if result.modified_count > 0:
                return {'success': True, 'message': f'Đã xóa {symbol} khỏi danh mục'}
            else:
                return {'success': False, 'message': f'Không tìm thấy {symbol} trong danh mục'}
                
        except Exception as e:
            return {'success': False, 'message': f'Lỗi: {str(e)}'}
    
    def update_stock(self, user_id: str, symbol: str, quantity: int = None, 
                     buy_price: float = None, notes: str = None) -> dict:
        """Cập nhật thông tin cổ phiếu"""
        if self.db is None:
            return {'success': False, 'message': 'Database không khả dụng'}
        
        try:
            symbol = symbol.upper().strip()
            portfolio = self.db.portfolios.find_one({'user_id': user_id})
            
            if not portfolio:
                return {'success': False, 'message': 'Chưa có danh mục'}
            
            stocks = portfolio.get('stocks', [])
            for stock in stocks:
                if stock['symbol'] == symbol:
                    if quantity is not None:
                        stock['quantity'] = quantity
                    if buy_price is not None:
                        stock['buy_price'] = buy_price
                    if notes is not None:
                        stock['notes'] = notes
                    stock['updated_at'] = datetime.now()
                    break
            else:
                return {'success': False, 'message': f'Không tìm thấy {symbol}'}
            
            self.db.portfolios.update_one(
                {'user_id': user_id},
                {'$set': {'stocks': stocks, 'updated_at': datetime.now()}}
            )
            
            return {'success': True, 'message': f'Đã cập nhật {symbol}'}
            
        except Exception as e:
            return {'success': False, 'message': f'Lỗi: {str(e)}'}
    
    # ==================== SESSION MANAGEMENT ====================
    
    def create_session(self, user_id: str, token: str, expires_hours: int = 24) -> bool:
        """Tạo session mới"""
        if self.db is None:
            return False
        
        try:
            from datetime import timedelta
            expires_at = datetime.now() + timedelta(hours=expires_hours)
            
            self.db.sessions.update_one(
                {'token': token},
                {'$set': {
                    'user_id': user_id,
                    'token': token,
                    'created_at': datetime.now(),
                    'expires_at': expires_at
                }},
                upsert=True
            )
            return True
        except:
            return False
    
    def get_session(self, token: str) -> Optional[str]:
        """Lấy user_id từ session token"""
        if self.db is None:
            return None
        
        try:
            session = self.db.sessions.find_one({
                'token': token,
                'expires_at': {'$gt': datetime.now()}
            })
            return session['user_id'] if session else None
        except:
            return None
    
    def delete_session(self, token: str) -> bool:
        """Xóa session (logout)"""
        if self.db is None:
            return False
        
        try:
            self.db.sessions.delete_one({'token': token})
            return True
        except:
            return False
    
    def cleanup_expired_sessions(self):
        """Xóa các session đã hết hạn"""
        if self.db is None:
            return
        
        try:
            self.db.sessions.delete_many({
                'expires_at': {'$lt': datetime.now()}
            })
        except:
            pass


# Singleton instance
_mongo_db = None

def get_mongo_db() -> MongoDBAdapter:
    """Get singleton MongoDB adapter"""
    global _mongo_db
    if _mongo_db is None:
        _mongo_db = MongoDBAdapter()
    return _mongo_db
