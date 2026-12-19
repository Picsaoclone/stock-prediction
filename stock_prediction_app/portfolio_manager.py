"""
Portfolio Manager - Quản lý danh mục đầu tư cá nhân cho nhiều người dùng
Mỗi người dùng có danh mục riêng biệt sau khi đăng nhập
"""

import json
import os
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional
from stock_data_loader import StockDataLoader


@dataclass
class PortfolioItem:
    """Một cổ phiếu trong danh mục"""
    symbol: str           # Mã cổ phiếu
    quantity: int         # Số lượng cổ phiếu
    buy_price: float      # Giá mua trung bình
    buy_date: str         # Ngày mua (YYYY-MM-DD)
    notes: str = ""       # Ghi chú
    
    def to_dict(self):
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: dict):
        return cls(**data)


class PortfolioManager:
    """
    Quản lý danh mục đầu tư cá nhân cho NHIỀU người dùng
    - Mỗi user_id có portfolio riêng biệt
    - Lưu trữ local bằng JSON
    - Tính toán lãi/lỗ realtime
    - Đưa ra khuyến nghị cá nhân hóa
    """
    
    def __init__(self, data_file: str = None):
        if data_file is None:
            data_file = os.path.join(os.path.dirname(__file__), 'portfolios_data.json')
        self.data_file = data_file
        self.data_loader = StockDataLoader(source="KBS")
        # portfolios: Dict[user_id, List[PortfolioItem]]
        self.portfolios: Dict[str, List[PortfolioItem]] = {}
        self._load_portfolios()
    
    def _load_portfolios(self):
        """Load tất cả portfolios từ file JSON"""
        try:
            if os.path.exists(self.data_file):
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for user_id, items in data.items():
                        self.portfolios[user_id] = [PortfolioItem.from_dict(item) for item in items]
                total_items = sum(len(p) for p in self.portfolios.values())
                print(f"📁 Đã load {total_items} cổ phiếu từ {len(self.portfolios)} danh mục người dùng")
        except Exception as e:
            print(f"⚠️ Lỗi load portfolios: {e}")
            self.portfolios = {}
    
    def _save_portfolios(self):
        """Lưu tất cả portfolios vào file JSON"""
        try:
            with open(self.data_file, 'w', encoding='utf-8') as f:
                data = {}
                for user_id, items in self.portfolios.items():
                    data[user_id] = [item.to_dict() for item in items]
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"❌ Lỗi lưu portfolios: {e}")
    
    def _get_user_portfolio(self, user_id: str) -> List[PortfolioItem]:
        """Lấy portfolio của một user cụ thể"""
        if user_id not in self.portfolios:
            self.portfolios[user_id] = []
        return self.portfolios[user_id]
    
    def add_stock(self, user_id: str, symbol: str, quantity: int, buy_price: float, 
                  buy_date: str = None, notes: str = "") -> Dict:
        """Thêm cổ phiếu vào danh mục của user"""
        symbol = symbol.upper().strip()
        if buy_date is None:
            buy_date = datetime.now().strftime("%Y-%m-%d")
        
        portfolio = self._get_user_portfolio(user_id)
        
        # Kiểm tra xem đã có cổ phiếu này chưa
        existing = self._find_stock(user_id, symbol)
        if existing:
            # Tính giá trung bình nếu đã có
            total_cost = existing.quantity * existing.buy_price + quantity * buy_price
            total_quantity = existing.quantity + quantity
            existing.buy_price = round(total_cost / total_quantity, 2)
            existing.quantity = total_quantity
            if notes:
                existing.notes = notes
            self._save_portfolios()
            return {
                'success': True,
                'message': f'Đã cập nhật {symbol}: {total_quantity} cổ phiếu, giá TB: {existing.buy_price}',
                'item': existing.to_dict()
            }
        
        # Thêm mới
        item = PortfolioItem(
            symbol=symbol,
            quantity=quantity,
            buy_price=buy_price,
            buy_date=buy_date,
            notes=notes
        )
        portfolio.append(item)
        self._save_portfolios()
        
        return {
            'success': True,
            'message': f'Đã thêm {quantity} cổ phiếu {symbol} với giá {buy_price}',
            'item': item.to_dict()
        }
    
    def remove_stock(self, user_id: str, symbol: str, quantity: int = None) -> Dict:
        """Xóa hoặc giảm số lượng cổ phiếu của user"""
        symbol = symbol.upper().strip()
        item = self._find_stock(user_id, symbol)
        
        if not item:
            return {'success': False, 'message': f'Không tìm thấy {symbol} trong danh mục'}
        
        portfolio = self._get_user_portfolio(user_id)
        
        if quantity is None or quantity >= item.quantity:
            portfolio.remove(item)
            self._save_portfolios()
            return {'success': True, 'message': f'Đã xóa {symbol} khỏi danh mục'}
        
        item.quantity -= quantity
        self._save_portfolios()
        return {'success': True, 'message': f'Đã bán {quantity} cổ phiếu {symbol}, còn lại {item.quantity}'}
    
    def _find_stock(self, user_id: str, symbol: str) -> Optional[PortfolioItem]:
        """Tìm cổ phiếu trong danh mục của user"""
        portfolio = self._get_user_portfolio(user_id)
        for item in portfolio:
            if item.symbol == symbol.upper():
                return item
        return None
    
    def get_portfolio_summary(self, user_id: str) -> Dict:
        """Lấy tổng quan danh mục của user với giá hiện tại và lãi/lỗ"""
        portfolio = self._get_user_portfolio(user_id)
        
        if not portfolio:
            return {
                'items': [],
                'total_invested': 0,
                'total_current_value': 0,
                'total_profit_loss': 0,
                'total_profit_loss_percent': 0,
                'stocks_count': 0
            }
        
        items = []
        total_invested = 0
        total_current_value = 0
        
        for item in portfolio:
            current_price = self._get_current_price(item.symbol)
            if current_price is None:
                current_price = item.buy_price
            
            invested = item.quantity * item.buy_price
            current_value = item.quantity * current_price
            profit_loss = current_value - invested
            profit_loss_percent = (profit_loss / invested * 100) if invested > 0 else 0
            
            items.append({
                'symbol': item.symbol,
                'quantity': item.quantity,
                'buy_price': item.buy_price,
                'buy_date': item.buy_date,
                'current_price': current_price,
                'invested': round(invested, 0),
                'current_value': round(current_value, 0),
                'profit_loss': round(profit_loss, 0),
                'profit_loss_percent': round(profit_loss_percent, 2),
                'notes': item.notes
            })
            
            total_invested += invested
            total_current_value += current_value
        
        total_profit_loss = total_current_value - total_invested
        total_profit_loss_percent = (total_profit_loss / total_invested * 100) if total_invested > 0 else 0
        
        return {
            'items': items,
            'total_invested': round(total_invested, 0),
            'total_current_value': round(total_current_value, 0),
            'total_profit_loss': round(total_profit_loss, 0),
            'total_profit_loss_percent': round(total_profit_loss_percent, 2),
            'stocks_count': len(items)
        }
    
    def _get_current_price(self, symbol: str) -> Optional[float]:
        """Lấy giá hiện tại của cổ phiếu"""
        try:
            df = self.data_loader.get_stock_history(symbol, days=5)
            if df is not None and len(df) > 0:
                return float(df['close'].iloc[-1])
        except Exception as e:
            print(f"⚠️ Lỗi lấy giá {symbol}: {e}")
        return None
    
    def get_personalized_recommendations(self, user_id: str, prediction_result: Dict, symbol: str) -> Dict:
        """Đưa ra khuyến nghị cá nhân hóa dựa trên portfolio của user"""
        item = self._find_stock(user_id, symbol) if user_id else None
        
        if not item:
            return {
                'has_position': False,
                'recommendation': self._get_new_buy_recommendation(prediction_result),
                'action_text': 'Bạn chưa sở hữu cổ phiếu này'
            }
        
        current_price = self._get_current_price(symbol)
        if current_price is None:
            current_price = item.buy_price
        
        profit_loss_percent = ((current_price - item.buy_price) / item.buy_price * 100)
        
        return {
            'has_position': True,
            'quantity': item.quantity,
            'buy_price': item.buy_price,
            'current_price': current_price,
            'profit_loss_percent': round(profit_loss_percent, 2),
            'invested_value': round(item.quantity * item.buy_price, 0),
            'current_value': round(item.quantity * current_price, 0),
            'recommendation': self._get_position_recommendation(prediction_result, profit_loss_percent),
            'action_text': self._get_action_text(prediction_result, profit_loss_percent)
        }
    
    def _get_new_buy_recommendation(self, prediction: Dict) -> str:
        """Khuyến nghị cho cổ phiếu chưa mua"""
        signal = prediction.get('signal', '')
        confidence = prediction.get('confidence', 0)
        
        if 'MUA MẠNH' in signal and confidence >= 70:
            return 'KHUYẾN NGHỊ MUA'
        elif 'MUA' in signal and confidence >= 60:
            return 'CÓ THỂ MUA'
        elif 'BÁN' in signal:
            return 'KHÔNG NÊN MUA'
        else:
            return 'CHỜ ĐỢI'
    
    def _get_position_recommendation(self, prediction: Dict, profit_loss_percent: float) -> str:
        """Khuyến nghị cho cổ phiếu đã mua"""
        signal = prediction.get('signal', '')
        confidence = prediction.get('confidence', 0)
        
        if profit_loss_percent > 0:
            if 'BÁN MẠNH' in signal:
                return 'CHỐT LỜI NGAY'
            elif 'BÁN' in signal:
                return 'CÂN NHẮC CHỐT LỜI'
            elif profit_loss_percent >= 20:
                return 'ĐÃ LÃI TỐT - CÓ THỂ CHỐT MỘT PHẦN'
            elif 'MUA' in signal:
                return 'GIỮ VÀ CÓ THỂ MUA THÊM'
            else:
                return 'TIẾP TỤC GIỮ'
        else:
            if 'MUA MẠNH' in signal and confidence >= 70:
                return 'CƠ HỘI MUA THÊM GIẢM GIÁ TB'
            elif 'MUA' in signal:
                return 'CÓ THỂ TRUNG BÌNH GIÁ'
            elif 'BÁN MẠNH' in signal:
                return 'CẮT LỖ ĐỂ BẢO TOÀN VỐN'
            elif 'BÁN' in signal and profit_loss_percent < -15:
                return 'CÂN NHẮC CẮT LỖ'
            else:
                return 'CHỜ ĐỢI - ĐANG TRONG VÙNG LỖ'
    
    def _get_action_text(self, prediction: Dict, profit_loss_percent: float) -> str:
        """Tạo text mô tả hành động chi tiết"""
        signal = prediction.get('signal', '')
        
        if profit_loss_percent > 0:
            status = f"Đang lãi {profit_loss_percent:.1f}%"
        else:
            status = f"Đang lỗ {abs(profit_loss_percent):.1f}%"
        
        if 'MUA MẠNH' in signal:
            action = "Xu hướng tích cực, có thể tích lũy thêm"
        elif 'MUA' in signal:
            action = "Tín hiệu tốt, giữ vị thế"
        elif 'BÁN MẠNH' in signal:
            action = "Cảnh báo rủi ro cao, nên giảm vị thế"
        elif 'BÁN' in signal:
            action = "Xu hướng tiêu cực, cân nhắc chốt lời/cắt lỗ"
        else:
            action = "Thị trường đi ngang, chờ tín hiệu rõ ràng hơn"
        
        return f"{status}. {action}"
    
    def get_all_user_stocks(self, user_id: str) -> List[str]:
        """Lấy danh sách tất cả mã cổ phiếu của user"""
        portfolio = self._get_user_portfolio(user_id)
        return [item.symbol for item in portfolio]
    
    def get_portfolio_analysis(self, user_id: str) -> Dict:
        """
        Phân tích tổng quan danh mục của user
        Bao gồm khuyến nghị cho từng cổ phiếu đã mua
        """
        from prediction_engine import PredictionEngine
        
        portfolio = self._get_user_portfolio(user_id)
        if not portfolio:
            return {
                'status': 'empty',
                'message': 'Danh mục trống. Hãy thêm cổ phiếu để nhận phân tích cá nhân.',
                'items': []
            }
        
        engine = PredictionEngine()
        items = []
        bullish_count = 0
        bearish_count = 0
        
        for item in portfolio:
            try:
                # Lấy dữ liệu và phân tích
                df = self.data_loader.get_stock_history(item.symbol, days=60)
                if df is None or len(df) < 30:
                    continue
                
                result = engine.analyze(df, item.symbol)
                current_price = float(df['close'].iloc[-1])
                profit_loss_percent = ((current_price - item.buy_price) / item.buy_price * 100)
                
                prediction_data = {
                    'signal': result.signal.value,
                    'confidence': result.confidence
                }
                recommendation = self._get_position_recommendation(prediction_data, profit_loss_percent)
                
                # Đếm số cổ phiếu tích cực/tiêu cực
                if 'MUA' in result.signal.value:
                    bullish_count += 1
                elif 'BÁN' in result.signal.value:
                    bearish_count += 1
                
                items.append({
                    'symbol': item.symbol,
                    'quantity': item.quantity,
                    'buy_price': item.buy_price,
                    'current_price': current_price,
                    'profit_loss_percent': round(profit_loss_percent, 2),
                    'signal': result.signal.value,
                    'confidence': result.confidence,
                    'recommendation': recommendation,
                    'priority': self._get_priority(recommendation)
                })
            except Exception as e:
                print(f"⚠️ Lỗi phân tích {item.symbol}: {e}")
                continue
        
        # Sắp xếp theo priority (cần hành động trước)
        items.sort(key=lambda x: x['priority'])
        
        # Tạo tổng quan
        if bearish_count > bullish_count:
            overall_status = 'warning'
            overall_message = f'⚠️ Có {bearish_count} cổ phiếu cần chú ý - nên xem xét giảm vị thế'
        elif bullish_count > len(items) // 2:
            overall_status = 'positive'
            overall_message = f'✅ Danh mục tích cực - {bullish_count}/{len(items)} cổ phiếu có tín hiệu tốt'
        else:
            overall_status = 'neutral'
            overall_message = 'Danh mục ổn định - tiếp tục theo dõi'
        
        return {
            'status': overall_status,
            'message': overall_message,
            'bullish_count': bullish_count,
            'bearish_count': bearish_count,
            'neutral_count': len(items) - bullish_count - bearish_count,
            'items': items
        }
    
    def _get_priority(self, recommendation: str) -> int:
        """Xác định độ ưu tiên hành động (1 = cần hành động ngay)"""
        priorities = {
            'CHỐT LỜI NGAY': 1,
            'CẮT LỖ ĐỂ BẢO TOÀN VỐN': 1,
            'CÂN NHẮC CHỐT LỜI': 2,
            'CÂN NHẮC CẮT LỖ': 2,
            'ĐÃ LÃI TỐT - CÓ THỂ CHỐT MỘT PHẦN': 3,
            'CƠ HỘI MUA THÊM GIẢM GIÁ TB': 4,
            'CÓ THỂ TRUNG BÌNH GIÁ': 4,
            'GIỮ VÀ CÓ THỂ MUA THÊM': 5,
            'TIẾP TỤC GIỮ': 6,
            'CHỜ ĐỢI - ĐANG TRONG VÙNG LỖ': 7
        }
        return priorities.get(recommendation, 10)


# Singleton instance
portfolio_manager = PortfolioManager()
