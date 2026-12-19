"""
Flask Web Application - Server chính cho ứng dụng dự đoán chứng khoán
Bao gồm hệ thống đăng ký/đăng nhập và portfolio cá nhân
Hỗ trợ deploy lên Vercel với Supabase database
"""

from flask import Flask, render_template, jsonify, request
from flask_cors import CORS
from datetime import datetime, timedelta
import os
import sys
import secrets
import pandas as pd

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv not installed, use system environment variables

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _load_private_weights_fn():
    """Blend weights are kept out of the repository; see
    stock_prediction_app/scoring/private_weights.py for where they are read from."""
    import importlib.util
    _p = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      'stock_prediction_app', 'scoring', 'private_weights.py')
    _spec = importlib.util.spec_from_file_location('_private_weights_mod', _p)
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    return _mod.get_weights


_private_weights = _load_private_weights_fn()

from prediction_engine import PredictionEngine, Signal
from stock_data_loader import StockDataLoader
from price_zones_engine import price_zones_engine
from database import db

# Import Company để lấy sự kiện - prefer vnstock_data
VNSTOCK_COMPANY_AVAILABLE = False
try:
    from vnstock_data import Company
    VNSTOCK_COMPANY_AVAILABLE = True
    print("✅ vnstock_data Company đã sẵn sàng")
except (ImportError, SystemExit, Exception):
    try:
        from vnstock import Company
        VNSTOCK_COMPANY_AVAILABLE = True
        print("✅ vnstock Company đã sẵn sàng")
    except (ImportError, SystemExit, Exception):
        print("⚠️ vnstock Company không khả dụng, tính năng sự kiện sẽ bị hạn chế")

# Import vnstock_news for news trending
VNSTOCK_NEWS_AVAILABLE = False
try:
    import vnstock_news
    VNSTOCK_NEWS_AVAILABLE = True
    print("✅ vnstock_news đã sẵn sàng")
except (ImportError, SystemExit, Exception) as e:
    print(f"⚠️ vnstock_news không khả dụng: {e}")

# === ChatGPT Integration (thay thế Gemini) ===
from sentiment_analysis import sentiment_analyzer, CHATGPT_AVAILABLE
from ml_prediction import ml_predictor, SKLEARN_AVAILABLE
from fundamental_analysis import fundamental_analyzer, FINANCE_AVAILABLE
from backtest_engine import backtest_engine

# Backward compatibility
GEMINI_AVAILABLE = CHATGPT_AVAILABLE
gemini_client = None  # Deprecated - sử dụng sentiment_analyzer.client

print(f"\n🧠 AI Modules Status:")
print(f"   ChatGPT (Sentiment): {'✅ Sẵn sàng' if CHATGPT_AVAILABLE else '⚠️ Chưa có API key (thêm OPENAI_API_KEY vào .env)'}")
print(f"   ML Prediction: {'✅ Sẵn sàng' if SKLEARN_AVAILABLE else '⚠️ Cần cài scikit-learn'}")
print(f"   Fundamental Analysis: {'✅ Sẵn sàng' if FINANCE_AVAILABLE else '⚠️ vnstock Finance không khả dụng'}")

app = Flask(__name__)
CORS(app)

# Session storage - fallback cho local dev (production dùng MongoDB sessions trong db)
sessions = {}

# Initialize components
engine = PredictionEngine()
data_loader = StockDataLoader(source="KBS", use_premium=True)  # KBS: nguồn chính (nhanh, ổn định). VCI là fallback (price_depth, intraday khi cần).

# Cache để tránh gọi API quá nhiều (tăng thời gian để tránh rate limit)
_cache = {
    'market_overview': None,
    'market_overview_time': None,
    'top_stocks': None,
    'top_stocks_time': None,
    'ai_analysis': {},  # Cache AI analysis
    'recommendations': {},  # Cache recommendations by exchange
    'cache_duration': 21600  # 6 tiếng - sentiment là daily, không cần refresh thường xuyên
}

# Background refresh tracking (tránh chạy refresh song song nhiều lần)
_bg_refresh_running = set()  # set of exchange codes currently being refreshed in background


def get_portfolio_ai_recommendation(symbol: str, indicators: dict, profit_pct: float) -> str:
    """Phân tích AI với ChatGPT (GPT-4.5 mini) hoặc trả về phân tích kỹ thuật"""
    
    # Check cache
    cache_key = f"{symbol}_{datetime.now().strftime('%Y%m%d%H')}"
    if cache_key in _cache['ai_analysis']:
        return _cache['ai_analysis'][cache_key]
    
    # Sử dụng ChatGPT qua sentiment_analyzer
    analysis = sentiment_analyzer.get_ai_recommendation(symbol, indicators, profit_pct)
    
    if analysis:
        _cache['ai_analysis'][cache_key] = analysis
        return analysis
    
    # Fallback to rule-based analysis
    return None


def get_cache(key):
    """Lấy dữ liệu từ cache nếu còn hạn"""
    if _cache[key] is None:
        return None
    time_key = f'{key}_time'
    if _cache[time_key] is None:
        return None
    if datetime.now() - _cache[time_key] > timedelta(seconds=_cache['cache_duration']):
        return None
    return _cache[key]


def set_cache(key, value):
    """Lưu dữ liệu vào cache"""
    _cache[key] = value
    _cache[f'{key}_time'] = datetime.now()


@app.route('/')
def index():
    """Trang chủ"""
    return render_template('index.html')


@app.route('/api/health')
def health_check():
    """Health check endpoint cho Render/Railway"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'version': '1.0.0'
    })


@app.route('/api/analyze/<symbol>')
def analyze_stock(symbol: str):
    """
    Phân tích một mã chứng khoán
    
    Args:
        symbol: Mã chứng khoán (VD: VCB, FPT)
    
    Returns:
        JSON với kết quả phân tích
    """
    try:
        symbol = symbol.upper().strip()
        
        if not symbol or len(symbol) > 10:
            return jsonify({'error': 'Mã chứng khoán không hợp lệ'}), 400
        
        # Lấy user_id từ session token (nếu có)
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token) if session_token else None
        
        # Lấy dữ liệu lịch sử
        df = data_loader.get_stock_history(symbol, days=100)
        
        if df is None or len(df) < 50:
            return jsonify({'error': f'Không đủ dữ liệu cho mã {symbol}'}), 404
        
        # Phân tích
        result = engine.analyze(df, symbol)
        
        # Lấy giá hiện tại từ dữ liệu gần nhất
        current_price = 0
        if len(df) > 0:
            try:
                # Lấy giá đóng cửa gần nhất
                if 'close' in df.columns:
                    current_price = float(df['close'].iloc[-1])
                elif 'price' in df.columns:
                    current_price = float(df['price'].iloc[-1])
                # Nếu giá < 1000, có thể là đơn vị nghìn đồng, nhân với 1000
                if current_price > 0 and current_price < 1000:
                    current_price = current_price * 1000
            except Exception as e:
                print(f"Error getting current price: {e}")
                current_price = 0
        
        # Lấy khuyến nghị cá nhân hóa dựa trên portfolio của user
        prediction_data = {
            'signal': result.signal.value,
            'confidence': result.confidence
        }
        personalized = get_personalized_recommendations(user_id, prediction_data, symbol)
        
        # === NEW: ML Prediction ===
        ml_result = None
        try:
            ml_result = ml_predictor.predict(df, symbol)
        except Exception as e:
            print(f"⚠️ ML prediction error for {symbol}: {e}")
        
        # === NEW: Sentiment Analysis ===
        sentiment_result = None
        try:
            price_context = {
                'current_price': current_price,
                'rsi': result.indicators.get('rsi', {}).get('value'),
                'volume_ratio': result.indicators.get('volume', {}).get('ratio'),
                'change_1d': round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0,
                'change_5d': round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0,
            }
            sentiment_result = sentiment_analyzer.analyze_sentiment(symbol, price_context)
        except Exception as e:
            print(f"⚠️ Sentiment analysis error for {symbol}: {e}")
        
        # === NEW: Fundamental Analysis ===
        fundamental_result = None
        try:
            fundamental_result = fundamental_analyzer.analyze(symbol, current_price)
        except Exception as e:
            print(f"⚠️ Fundamental analysis error for {symbol}: {e}")
        
        # === COMBINED SCORE (Technical + ML + Sentiment + Fundamental; weights in private config) ===
        combined_score = result.predicted_change  # Default: technical only
        confidence_boost = 0
        
        # Technical score (normalized from signal)
        tech_score_map = {'MUA MẠNH': 80, 'MUA': 40, 'GIỮ': 0, 'BÁN': -40, 'BÁN MẠNH': -80}
        tech_score = tech_score_map.get(result.signal.value, 0)
        
        if ml_result:
            ml_score_map = {'MUA': 60, 'GIỮ': 0, 'BÁN': -60}
            ml_score = ml_score_map.get(ml_result.get('ml_signal', 'GIỮ'), 0)
            
            _lw = _private_weights('legacy_combined', ('technical', 'ml', 'sentiment', 'fundamental'))
            combined_raw = (tech_score * _lw['technical'] + ml_score * _lw['ml'])
            
            if sentiment_result:
                combined_raw += sentiment_result.get('sentiment_score', 0) * _lw['sentiment']
            
            if fundamental_result and fundamental_result.get('fundamental_score', 0) != 0:
                combined_raw += fundamental_result['fundamental_score'] * _lw['fundamental']
            else:
                # Redistribute fundamental weight to technical
                _nw = _private_weights('legacy_no_fundamental', ('technical', 'ml', 'sentiment'))
                combined_raw = (tech_score * _nw['technical'] + ml_score * _nw['ml'])
                if sentiment_result:
                    combined_raw += sentiment_result.get('sentiment_score', 0) * _nw['sentiment']
            
            # Nếu ML đồng thuận với Technical → tăng confidence
            if (tech_score > 0 and ml_score > 0) or (tech_score < 0 and ml_score < 0):
                confidence_boost = 5
        
        # Format response
        response_data = {
            'symbol': result.symbol,
            'signal': result.signal.value,
            'confidence': min(99, result.confidence + confidence_boost),
            'trend_direction': result.trend_direction,
            'predicted_change': result.predicted_change,
            'risk_level': result.risk_level,
            'reasons': result.reasons,
            'indicators': result.indicators,
            'timestamp': result.timestamp.strftime('%H:%M %d/%m/%Y'),
            'current_price': current_price,
            'personalized': personalized,
            # NEW: Enhanced analysis modules
            'ml_prediction': ml_result,
            'sentiment': sentiment_result,
            'fundamental': fundamental_result,
            'analysis_modules': {
                'technical': True,
                'ml': ml_result is not None,
                'sentiment': sentiment_result is not None,
                'fundamental': fundamental_result is not None
            }
        }
        
        return jsonify(response_data)
        
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        print(f"Error analyzing {symbol}: {e}")
        return jsonify({'error': 'Có lỗi xảy ra khi phân tích. Vui lòng thử lại.'}), 500


@app.route('/api/market-overview')
def market_overview():
    """
    Tổng quan thị trường từ VN30
    
    Returns:
        JSON với thông tin tổng quan thị trường
    """
    # Kiểm tra cache trước
    cached = get_cache('market_overview')
    if cached:
        print("📊 Lấy market overview từ cache")
        return jsonify(cached)
    
    try:
        # Lấy danh sách VN30 (giới hạn 12 mã để tránh rate limit 20 req/phút)
        vn30_symbols = data_loader.get_vn30_stocks()[:12]
        print(f"📊 Đang lấy dữ liệu cho {len(vn30_symbols)} mã VN30...")
        
        # Lấy dữ liệu (giảm xuống 60 ngày)
        stocks_data = data_loader.get_multiple_stocks(vn30_symbols, days=60)
        
        if not stocks_data:
            return jsonify({
                'market_trend': 'KHÔNG XÁC ĐỊNH',
                'market_signal': 'Không có dữ liệu',
                'bullish_stocks': 0,
                'bearish_stocks': 0,
                'neutral_stocks': 0,
                'bullish_percent': 0,
                'bearish_percent': 0
            })
        
        # Phân tích tổng quan
        overview = engine.get_market_overview(stocks_data)
        
        # Lưu vào cache
        set_cache('market_overview', overview)
        print(f"✅ Đã phân tích {len(stocks_data)} mã VN30")
        
        return jsonify(overview)
        
    except Exception as e:
        print(f"Error getting market overview: {e}")
        return jsonify({
            'market_trend': 'LỖI',
            'market_signal': 'Không thể tải dữ liệu',
            'bullish_stocks': 0,
            'bearish_stocks': 0,
            'neutral_stocks': 0
        }), 500


@app.route('/api/top-stocks')
def top_stocks():
    """
    Danh sách top cổ phiếu được khuyến nghị (40 mã phổ biến)
    
    Returns:
        JSON với danh sách top stocks và khuyến nghị
    """
    # Kiểm tra cache trước
    cached = get_cache('top_stocks')
    if cached:
        print("📊 Lấy top stocks từ cache")
        return jsonify(cached)
    
    try:
        # Sử dụng danh sách top stocks phổ biến (10 mã để tránh rate limit)
        top_symbols = data_loader.TOP_STOCKS[:10]
        print(f"📊 Đang lấy dữ liệu cho {len(top_symbols)} top stocks...")
        
        # Lấy dữ liệu (giảm xuống 60 ngày)
        stocks_data = data_loader.get_multiple_stocks(top_symbols, days=60)
        
        results = []
        for symbol, df in stocks_data.items():
            try:
                result = engine.analyze(df, symbol)
                # Get current price from the latest data
                current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
                results.append({
                    'symbol': symbol,
                    'signal': result.signal.value,
                    'confidence': result.confidence,
                    'trend': result.trend_direction,
                    'predicted_change': result.predicted_change,
                    'current_price': current_price
                })
            except Exception as e:
                print(f"Error analyzing {symbol}: {e}")
                continue
        
        # Sắp xếp theo confidence
        results.sort(key=lambda x: x['confidence'], reverse=True)
        
        response = {'stocks': results}
        set_cache('top_stocks', response)
        print(f"✅ Đã phân tích {len(results)} top stocks")
        
        return jsonify(response)
        
    except Exception as e:
        print(f"Error getting top stocks: {e}")
        return jsonify({'stocks': []}), 500


@app.route('/api/all-symbols')
def all_symbols():
    """
    Lấy danh sách TẤT CẢ mã chứng khoán (1500+ mã)
    
    Returns:
        JSON với danh sách tất cả mã
    """
    try:
        df = data_loader.get_all_symbols()
        if df is not None and len(df) > 0:
            return jsonify({
                'total': len(df),
                'symbols': df.to_dict(orient='records')
            })
        return jsonify({'total': 0, 'symbols': []})
    except Exception as e:
        print(f"Error getting all symbols: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/symbols-by-exchange')
def symbols_by_exchange():
    """
    Lấy danh sách mã theo sàn giao dịch
    
    Query params:
        exchange: 'HOSE', 'HNX', 'UPCOM' (optional)
    
    Returns:
        JSON với danh sách mã theo sàn
    """
    try:
        exchange = request.args.get('exchange', None)
        df = data_loader.get_symbols_by_exchange(exchange)
        if df is not None and len(df) > 0:
            return jsonify({
                'exchange': exchange or 'ALL',
                'total': len(df),
                'symbols': df.to_dict(orient='records')
            })
        return jsonify({'exchange': exchange or 'ALL', 'total': 0, 'symbols': []})
    except Exception as e:
        print(f"Error getting symbols by exchange: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/symbols-by-group/<group>')
def symbols_by_group(group: str):
    """
    Lấy danh sách mã theo nhóm
    
    Args:
        group: 'VN30', 'VN100', 'VNMIDCAP', 'VNSMALLCAP', 'HOSE', 'HNX', 'UPCOM', 'ETF'
    
    Returns:
        JSON với danh sách mã trong nhóm
    """
    try:
        symbols = data_loader.get_symbols_by_group(group.upper())
        return jsonify({
            'group': group.upper(),
            'total': len(symbols),
            'symbols': symbols
        })
    except Exception as e:
        print(f"Error getting symbols by group: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/search')
def search_symbol():
    """
    Tìm kiếm mã chứng khoán
    
    Query params:
        q: Từ khóa tìm kiếm
    
    Returns:
        JSON với danh sách mã phù hợp
    """
    try:
        keyword = request.args.get('q', '')
        if not keyword or len(keyword) < 1:
            return jsonify({'results': []})
        
        results = data_loader.search_symbol(keyword)
        return jsonify({'results': results})
    except Exception as e:
        print(f"Error searching: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/price-board')
def price_board():
    """
    Bảng giá realtime
    
    Returns:
        JSON với bảng giá hiện tại
    """
    try:
        symbols = request.args.get('symbols', 'VCB,VIC,VHM,HPG,FPT').split(',')
        symbols = [s.strip().upper() for s in symbols][:20]  # Giới hạn 20 mã
        
        board = data_loader.get_price_board(symbols)
        
        if board is None:
            return jsonify({'error': 'Không thể lấy bảng giá'}), 500
        
        return jsonify({
            'data': board.to_dict(orient='records'),
            'timestamp': datetime.now().strftime('%H:%M:%S %d/%m/%Y')
        })
        
    except Exception as e:
        print(f"Error getting price board: {e}")
        return jsonify({'error': str(e)}), 500


# ======================
# HELPER FUNCTIONS
# ======================

def get_user_id_from_session(session_token: str):
    """Lấy user_id từ session token - ưu tiên DB sessions cho multi-worker"""
    if not session_token:
        return None
    
    # Thử lấy từ database trước (cho multi-worker environments)
    db_user_id = db.get_session(session_token)
    if db_user_id:
        return db_user_id
    
    # Fallback: memory sessions (cho local dev)
    return sessions.get(session_token)


def create_session(user_id: str) -> str:
    """Tạo session token mới và lưu vào database"""
    token = secrets.token_hex(32)
    
    # Lưu vào database (cho multi-worker sync)
    db.create_session(user_id, token)
    
    # Cũng lưu vào memory (fallback)
    sessions[token] = user_id
    return token


def get_personalized_recommendations(user_id: str, prediction: dict, symbol: str) -> dict:
    """Đưa ra khuyến nghị cá nhân hóa dựa trên portfolio của user"""
    if not user_id:
        return {
            'has_position': False,
            'recommendation': 'Đăng nhập để nhận khuyến nghị cá nhân',
            'action_text': 'Vui lòng đăng nhập để theo dõi danh mục của bạn'
        }
    
    item = db.find_stock(user_id, symbol)
    
    if not item:
        signal = prediction.get('signal', '')
        confidence = prediction.get('confidence', 0)
        
        if 'MUA MẠNH' in signal and confidence >= 70:
            rec = 'KHUYẾN NGHỊ MUA'
        elif 'MUA' in signal and confidence >= 60:
            rec = 'CÓ THỂ MUA'
        elif 'BÁN' in signal:
            rec = 'KHÔNG NÊN MUA'
        else:
            rec = 'CHỜ ĐỢI'
        
        return {
            'has_position': False,
            'recommendation': rec,
            'action_text': 'Bạn chưa sở hữu cổ phiếu này'
        }
    
    # User đã có cổ phiếu này
    current_price = item['buy_price']
    try:
        df = data_loader.get_stock_history(symbol, days=5)
        if df is not None and len(df) > 0:
            current_price = float(df['close'].iloc[-1])
    except:
        pass
    
    profit_loss_percent = ((current_price - item['buy_price']) / item['buy_price'] * 100)
    signal = prediction.get('signal', '')
    confidence = prediction.get('confidence', 0)
    
    # Khuyến nghị dựa trên tình trạng lãi/lỗ
    if profit_loss_percent > 0:
        if 'BÁN MẠNH' in signal:
            rec = 'CHỐT LỜI NGAY'
        elif 'BÁN' in signal:
            rec = 'CÂN NHẮC CHỐT LỜI'
        elif profit_loss_percent >= 20:
            rec = 'ĐÃ LÃI TỐT - CÓ THỂ CHỐT MỘT PHẦN'
        elif 'MUA' in signal:
            rec = 'GIỮ VÀ CÓ THỂ MUA THÊM'
        else:
            rec = 'TIẾP TỤC GIỮ'
        status = f"Đang lãi {profit_loss_percent:.1f}%"
    else:
        if 'MUA MẠNH' in signal and confidence >= 70:
            rec = 'CƠ HỘI MUA THÊM GIẢM GIÁ TB'
        elif 'MUA' in signal:
            rec = 'CÓ THỂ TRUNG BÌNH GIÁ'
        elif 'BÁN MẠNH' in signal:
            rec = 'CẮT LỖ ĐỂ BẢO TOÀN VỐN'
        elif 'BÁN' in signal and profit_loss_percent < -15:
            rec = 'CÂN NHẮC CẮT LỖ'
        else:
            rec = 'CHỜ ĐỢI - ĐANG TRONG VÙNG LỖ'
        status = f"Đang lỗ {abs(profit_loss_percent):.1f}%"
    
    return {
        'has_position': True,
        'quantity': item['quantity'],
        'buy_price': item['buy_price'],
        'current_price': current_price,
        'profit_loss_percent': round(profit_loss_percent, 2),
        'invested_value': round(item['quantity'] * item['buy_price'], 0),
        'current_value': round(item['quantity'] * current_price, 0),
        'recommendation': rec,
        'action_text': f"{status}. {rec}"
    }


# ======================
# AUTHENTICATION ROUTES
# ======================

@app.route('/api/auth/register', methods=['POST'])
def register():
    """Đăng ký tài khoản mới"""
    try:
        data = request.get_json()
        result = db.create_user(
            username=data['username'],
            password=data['password'],
            display_name=data.get('display_name')
        )
        
        if result['success']:
            # Tạo session token
            session_token = create_session(result['user_id'])
            result['session_token'] = session_token
        
        return jsonify(result)
    except Exception as e:
        print(f"Error registering: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/auth/login', methods=['POST'])
def login():
    """Đăng nhập"""
    try:
        data = request.get_json()
        result = db.verify_user(
            username=data['username'],
            password=data['password']
        )
        
        if result['success']:
            # Tạo session token
            session_token = create_session(result['user_id'])
            result['session_token'] = session_token
        
        return jsonify(result)
    except Exception as e:
        print(f"Error logging in: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/auth/logout', methods=['POST'])
def logout():
    """Đăng xuất"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if session_token in sessions:
            del sessions[session_token]
        return jsonify({'success': True, 'message': 'Đã đăng xuất'})
    except Exception as e:
        print(f"Error logging out: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/auth/validate')
def validate_session():
    """Kiểm tra session còn hợp lệ không"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if user_id:
            user = db.get_user_by_id(user_id)
            if user:
                return jsonify({
                    'valid': True,
                    'user_id': user['id'],
                    'username': user['username'],
                    'display_name': user['display_name']
                })
        
        return jsonify({'valid': False})
    except Exception as e:
        print(f"Error validating session: {e}")
        return jsonify({'valid': False}), 500


# ======================
# PORTFOLIO ROUTES
# ======================

def get_portfolio_summary(user_id: str, include_analysis: bool = True):
    """Tính toán tổng quan portfolio với phân tích và khuyến nghị"""
    portfolio = db.get_portfolio(user_id)
    
    if not portfolio:
        return {
            'items': [],
            'total_invested': 0,
            'total_current_value': 0,
            'total_profit_loss': 0,
            'total_profit_loss_percent': 0,
            'stocks_count': 0,
            'recommendations': []
        }
    
    items = []
    total_invested = 0
    total_current_value = 0
    recommendations = []
    
    for item in portfolio:
        current_price = item['buy_price']  # Default nếu không lấy được giá
        signal = None
        signal_text = ''
        recommendation = ''
        confidence = 0
        
        try:
            df = data_loader.get_stock_history(item['symbol'], days=90)
            if df is not None and len(df) >= 20:  # Cần ít nhất 20 ngày dữ liệu
                current_price = float(df['close'].iloc[-1])
                
                # Phân tích nếu cần
                if include_analysis:
                    try:
                        result = engine.analyze(df, item['symbol'])
                        signal = result.signal.value
                        signal_text = signal
                        confidence = result.confidence
                        indicators = result.indicators or {}
                        
                        # Tạo khuyến nghị dựa trên tín hiệu và lãi/lỗ
                        profit_pct = ((current_price - item['buy_price']) / item['buy_price'] * 100)
                        
                        # Thử lấy phân tích AI trước
                        ai_analysis = get_portfolio_ai_recommendation(item['symbol'], indicators, profit_pct)
                        
                        if ai_analysis:
                            recommendation = ai_analysis
                        else:
                            # Fallback: phân tích dựa trên luật
                            if 'MUA MẠNH' in signal:
                                recommendation = '💪 Giữ/Mua thêm - Tín hiệu rất tích cực'
                            elif 'MUA' in signal:
                                if profit_pct > 20:
                                    recommendation = '📈 Cân nhắc chốt lời một phần, giữ core'
                                else:
                                    recommendation = '✅ Giữ - Xu hướng tốt'
                            elif 'BÁN MẠNH' in signal:
                                if profit_pct > 0:
                                    recommendation = '⚠️ Nên chốt lời ngay - Tín hiệu rất tiêu cực'
                                else:
                                    recommendation = '🚨 Cắt lỗ - Tín hiệu rất tiêu cực'
                            elif 'BÁN' in signal:
                                if profit_pct > 15:
                                    recommendation = '💰 Chốt lời - Đã có lãi tốt'
                                elif profit_pct < -10:
                                    recommendation = '⚠️ Cân nhắc cắt lỗ'
                                else:
                                    recommendation = '👀 Theo dõi sát - Có thể giảm'
                            else:  # TRUNG LẬP
                                if profit_pct > 30:
                                    recommendation = '💰 Có thể chốt lời một phần'
                                elif profit_pct < -15:
                                    recommendation = '⏳ Chờ tín hiệu rõ hơn hoặc cắt lỗ'
                                else:
                                    recommendation = '⏸️ Giữ nguyên - Chờ tín hiệu'
                            
                            # Thêm chi tiết chỉ báo
                            rsi_data = indicators.get('rsi', {})
                            rsi_val = rsi_data.get('value') if isinstance(rsi_data, dict) else None
                            if rsi_val:
                                if rsi_val < 30:
                                    recommendation += f' | RSI={rsi_val:.0f} (quá bán)'
                                elif rsi_val > 70:
                                    recommendation += f' | RSI={rsi_val:.0f} (quá mua)'
                                else:
                                    recommendation += f' | RSI={rsi_val:.0f}'
                        
                        # Thêm vào danh sách khuyến nghị quan trọng
                        if 'BÁN' in signal or profit_pct < -15 or profit_pct > 30:
                            recommendations.append({
                                'symbol': item['symbol'],
                                'signal': signal,
                                'profit_pct': round(profit_pct, 2),
                                'recommendation': recommendation,  # Không cắt ngắn - frontend sẽ xử lý
                                'priority': 'high' if 'BÁN MẠNH' in signal or profit_pct < -20 else 'medium'
                            })
                    except Exception as e:
                        print(f"Error analyzing {item['symbol']}: {e}")
                        import traceback
                        traceback.print_exc()
                        recommendation = '⏳ Đang cập nhật phân tích...'
            elif df is not None and len(df) > 0:
                current_price = float(df['close'].iloc[-1])
                recommendation = '📊 Chưa đủ dữ liệu lịch sử để phân tích'
            else:
                recommendation = '⚠️ Không lấy được dữ liệu giá'
        except Exception as e:
            print(f"Error getting data for {item['symbol']}: {e}")
            recommendation = '❓ Không thể phân tích'
        
        invested = item['quantity'] * item['buy_price']
        current_value = item['quantity'] * current_price
        profit_loss = current_value - invested
        profit_loss_percent = (profit_loss / invested * 100) if invested > 0 else 0
        
        items.append({
            'symbol': item['symbol'],
            'quantity': item['quantity'],
            'buy_price': item['buy_price'],
            'buy_date': item.get('buy_date', ''),
            'current_price': current_price,
            'invested': round(invested, 0),
            'current_value': round(current_value, 0),
            'profit_loss': round(profit_loss, 0),
            'profit_loss_percent': round(profit_loss_percent, 2),
            'notes': item.get('notes', ''),
            'signal': signal_text,
            'confidence': confidence,
            'recommendation': recommendation
        })
        
        total_invested += invested
        total_current_value += current_value
    
    total_profit_loss = total_current_value - total_invested
    total_profit_loss_percent = (total_profit_loss / total_invested * 100) if total_invested > 0 else 0
    
    # Sắp xếp khuyến nghị theo độ ưu tiên
    recommendations.sort(key=lambda x: (0 if x['priority'] == 'high' else 1, x['profit_pct']))
    
    return {
        'items': items,
        'total_invested': round(total_invested, 0),
        'total_current_value': round(total_current_value, 0),
        'total_profit_loss': round(total_profit_loss, 0),
        'total_profit_loss_percent': round(total_profit_loss_percent, 2),
        'stocks_count': len(items),
        'recommendations': recommendations[:5]  # Top 5 khuyến nghị quan trọng
    }


@app.route('/api/portfolio')
def get_portfolio():
    """Lấy danh mục đầu tư của người dùng đã đăng nhập"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'error': 'Vui lòng đăng nhập để xem danh mục'}), 401
        
        summary = get_portfolio_summary(user_id)
        return jsonify(summary)
    except Exception as e:
        print(f"Error getting portfolio: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/portfolio/add', methods=['POST'])
def add_to_portfolio():
    """Thêm cổ phiếu vào danh mục của user đã đăng nhập"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'success': False, 'message': 'Vui lòng đăng nhập để thêm cổ phiếu'}), 401
        
        data = request.get_json()
        result = db.add_stock(
            user_id=user_id,
            symbol=data['symbol'],
            quantity=int(data['quantity']),
            buy_price=float(data['buy_price']),
            buy_date=data.get('buy_date'),
            notes=data.get('notes', '')
        )
        return jsonify(result)
    except Exception as e:
        print(f"Error adding to portfolio: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/portfolio/remove', methods=['POST'])
def remove_from_portfolio():
    """Xóa cổ phiếu khỏi danh mục của user đã đăng nhập"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'success': False, 'message': 'Vui lòng đăng nhập để xóa cổ phiếu'}), 401
        
        data = request.get_json()
        result = db.remove_stock(
            user_id=user_id,
            symbol=data['symbol'],
            quantity=data.get('quantity')
        )
        return jsonify(result)
    except Exception as e:
        print(f"Error removing from portfolio: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/portfolio/analysis')
def portfolio_analysis():
    """Phân tích danh mục cá nhân của user"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'error': 'Vui lòng đăng nhập để xem phân tích'}), 401
        
        # Phân tích từng cổ phiếu trong portfolio
        portfolio = db.get_portfolio(user_id)
        if not portfolio:
            return jsonify({
                'status': 'empty',
                'message': 'Danh mục trống. Hãy thêm cổ phiếu để nhận phân tích.',
                'items': []
            })
        
        items = []
        bullish_count = 0
        bearish_count = 0
        
        for item in portfolio:
            try:
                df = data_loader.get_stock_history(item['symbol'], days=60)
                if df is None or len(df) < 30:
                    continue
                
                result = engine.analyze(df, item['symbol'])
                current_price = float(df['close'].iloc[-1])
                profit_loss_percent = ((current_price - item['buy_price']) / item['buy_price'] * 100)
                
                # Đếm tín hiệu
                if 'MUA' in result.signal.value:
                    bullish_count += 1
                elif 'BÁN' in result.signal.value:
                    bearish_count += 1
                
                items.append({
                    'symbol': item['symbol'],
                    'quantity': item['quantity'],
                    'buy_price': item['buy_price'],
                    'current_price': current_price,
                    'profit_loss_percent': round(profit_loss_percent, 2),
                    'signal': result.signal.value,
                    'confidence': result.confidence
                })
            except Exception as e:
                print(f"Error analyzing {item['symbol']}: {e}")
                continue
        
        # Tạo tổng quan
        if bearish_count > bullish_count:
            overall_status = 'warning'
            overall_message = f'⚠️ Có {bearish_count} cổ phiếu cần chú ý'
        elif bullish_count > len(items) // 2:
            overall_status = 'positive'
            overall_message = f'✅ Danh mục tích cực - {bullish_count}/{len(items)} CP có tín hiệu tốt'
        else:
            overall_status = 'neutral'
            overall_message = 'Danh mục ổn định - tiếp tục theo dõi'
        
        return jsonify({
            'status': overall_status,
            'message': overall_message,
            'bullish_count': bullish_count,
            'bearish_count': bearish_count,
            'items': items
        })
    except Exception as e:
        print(f"Error analyzing portfolio: {e}")
        return jsonify({'error': str(e)}), 500


# ======================
# EVENTS & DIVIDENDS API
# ======================

@app.route('/api/events/<symbol>')
def get_stock_events(symbol: str):
    """Lấy sự kiện của một mã cổ phiếu"""
    try:
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        symbol = symbol.upper().strip()
        events = []
        
        # Thử VCI trước (có dữ liệu events đầy đủ hơn)
        try:
            company = Company(source='VCI', symbol=symbol)
            df = company.events()
            
            if df is not None and not df.empty:
                for _, row in df.iterrows():
                    event = {
                        'symbol': symbol,
                        'title': str(row.get('event_title', '')),
                        'type': str(row.get('event_list_name', '')),
                        'public_date': str(row.get('public_date', '')),
                        'record_date': str(row.get('record_date', '')),
                        'exright_date': str(row.get('exright_date', '')),
                        'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                        'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None
                    }
                    events.append(event)
        except Exception as e:
            print(f"VCI events error for {symbol}: {e}")
            # Fallback to KBS
            try:
                company = Company(source='KBS', symbol=symbol)
                df = company.events()
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        event = {
                            'symbol': symbol,
                            'title': str(row.get('event_title', '')),
                            'type': str(row.get('event_list_name', '')),
                            'public_date': str(row.get('public_date', '')),
                            'record_date': str(row.get('record_date', '')),
                            'exright_date': str(row.get('exright_date', '')),
                            'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                            'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None
                        }
                        events.append(event)
            except Exception as e2:
                print(f"KBS events error for {symbol}: {e2}")
        
        return jsonify({
            'symbol': symbol,
            'events': events,
            'total': len(events)
        })
    except Exception as e:
        print(f"Error getting events: {e}")
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/portfolio/events')
def get_portfolio_events():
    """Lấy sự kiện sắp tới cho các cổ phiếu trong danh mục"""
    try:
        session_token = request.headers.get('Authorization', '').replace('Bearer ', '')
        user_id = get_user_id_from_session(session_token)
        
        if not user_id:
            return jsonify({'error': 'Vui lòng đăng nhập'}), 401
        
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        portfolio = db.get_portfolio(user_id)
        all_events = []
        today = datetime.now().date()
        three_years_ago = today.replace(year=today.year - 3)  # Chỉ lấy 3 năm gần nhất
        
        for item in portfolio:
            symbol = item['symbol']
            try:
                company = Company(source='VCI', symbol=symbol)
                df = company.events()
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        # Parse dates
                        record_date_str = str(row.get('record_date', ''))
                        exright_date_str = str(row.get('exright_date', ''))
                        
                        # Kiểm tra ngày hết quyền hoặc ngày ghi danh
                        is_valid = False
                        days_until = None
                        event_date = None
                        
                        for date_str in [exright_date_str, record_date_str]:
                            if date_str and date_str != 'nan' and date_str != 'None':
                                try:
                                    # Try different date formats
                                    for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y']:
                                        try:
                                            event_date = datetime.strptime(date_str, fmt).date()
                                            days_until = (event_date - today).days
                                            # Chỉ lấy events trong 3 năm gần nhất
                                            if event_date >= three_years_ago:
                                                is_valid = True
                                            break
                                        except:
                                            continue
                                    if event_date:
                                        break
                                except:
                                    pass
                        
                        event_type = str(row.get('event_list_name', ''))
                        # Chỉ lấy sự kiện quan trọng và trong 3 năm gần nhất
                        important_types = ['cổ tức', 'dividend', 'chia', 'thưởng', 'phát hành', 'tăng vốn']
                        is_important = any(t in event_type.lower() for t in important_types)
                        
                        if is_valid and is_important:
                            event = {
                                'symbol': symbol,
                                'title': str(row.get('event_title', '')),
                                'type': event_type,
                                'public_date': str(row.get('public_date', '')),
                                'record_date': record_date_str,
                                'exright_date': exright_date_str,
                                'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                                'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None,
                                'days_until': days_until,
                                'quantity': item['quantity']
                            }
                            all_events.append(event)
            except Exception as e:
                print(f"Error getting events for {symbol}: {e}")
                continue
        
        # Sắp xếp theo ngày gần nhất với hôm nay (tuyệt đối)
        all_events.sort(key=lambda x: abs(x.get('days_until')) if x.get('days_until') is not None else 9999)
        
        # Lọc sự kiện sắp tới (trong tương lai) và đã qua gần đây
        upcoming = [e for e in all_events if e.get('days_until') is not None and e.get('days_until', -999) >= 0]
        recent = [e for e in all_events if e.get('days_until') is not None and e.get('days_until', 0) < 0]
        
        # Sort upcoming: gần nhất trước (0, 1, 2...)
        upcoming.sort(key=lambda x: x.get('days_until', 9999))
        
        # Sort recent: gần nhất trước (-1, -2, -3...)
        recent.sort(key=lambda x: x.get('days_until', -9999), reverse=True)
        
        return jsonify({
            'events': all_events,
            'upcoming': upcoming[:20],  # Top 20 sắp tới
            'recent': recent[:10],      # Top 10 vừa qua
            'total': len(all_events)
        })
    except Exception as e:
        print(f"Error getting portfolio events: {e}")
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/dividend-news')
def get_dividend_news():
    """Lấy tin tức cổ tức trong 30 ngày (quá khứ + tương lai) cho TẤT CẢ cổ phiếu"""
    try:
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        # Lấy top 50 cổ phiếu thanh khoản cao
        all_symbols = data_loader.TOP_STOCKS[:50]  # Top 50 stocks
        all_events = []
        today = datetime.now().date()
        thirty_days_ago = today - timedelta(days=30)
        thirty_days_later = today + timedelta(days=30)
        
        for symbol in all_symbols:
            try:
                company = Company(source='VCI', symbol=symbol)
                df = company.events()
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        event_type = str(row.get('event_list_name', ''))
                        if 'cổ tức' in event_type.lower() or 'dividend' in event_type.lower():
                            exright_date_str = str(row.get('exright_date', ''))
                            event_date = None
                            
                            # Parse date
                            for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y']:
                                try:
                                    event_date = datetime.strptime(exright_date_str, fmt).date()
                                    break
                                except:
                                    continue
                            
                            # Filter: only events within 30 days window
                            if event_date and thirty_days_ago <= event_date <= thirty_days_later:
                                days_until = (event_date - today).days
                                
                                event = {
                                    'symbol': symbol,
                                    'title': str(row.get('event_title', ''))[:100],
                                    'type': event_type,
                                    'exright_date': exright_date_str,
                                    'record_date': str(row.get('record_date', '')),
                                    'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                                    'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None,
                                    'days_until': days_until,
                                    'event_date': event_date.strftime('%Y-%m-%d'),
                                    'news_summary': None  # Will be filled if vnstock_news available
                                }
                                all_events.append(event)
            except Exception as e:
                print(f"Error getting dividend for {symbol}: {e}")
                continue
        
        # Sort by date (nearest first)
        all_events.sort(key=lambda x: abs(x.get('days_until', 9999)))
        
        # Try to fetch news summaries if vnstock_news available
        if VNSTOCK_NEWS_AVAILABLE and len(all_events) > 0:
            try:
                crawler = NewsCrawler()
                for event in all_events[:10]:  # Only for top 10 events
                    try:
                        # Search news about dividend for this symbol
                        query = f"{event['symbol']} cổ tức"
                        news_results = crawler.search(query, limit=2)  # Get top 2 articles
                        
                        if news_results and len(news_results) > 0:
                            # Aggregate news titles
                            news_titles = [n.get('title', '') for n in news_results[:2]]
                            event['news_summary'] = ' | '.join(news_titles)[:200]
                    except:
                        pass
            except Exception as e:
                print(f"Error fetching news: {e}")
        
        return jsonify({
            'events': all_events,
            'total': len(all_events),
            'period': '30 days'
        })
    except Exception as e:
        print(f"Error getting dividend news: {e}")
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/dividend-calendar')
def get_dividend_calendar():
    """Lấy lịch cổ tức của các mã phổ biến (VN30) - chỉ lấy 3 năm gần nhất"""
    try:
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        # Danh sách mã VN30 phổ biến
        popular_symbols = ['VCB', 'BID', 'TCB', 'VHM', 'VIC', 'HPG', 'FPT', 'MBB', 'MSN', 'VNM']
        all_events = []
        today = datetime.now().date()
        three_years_ago = today.replace(year=today.year - 3)  # Chỉ lấy 3 năm gần nhất
        
        for symbol in popular_symbols:
            try:
                company = Company(source='VCI', symbol=symbol)
                df = company.events()
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        event_type = str(row.get('event_list_name', ''))
                        # Chỉ lấy sự kiện cổ tức
                        if 'cổ tức' in event_type.lower() or 'dividend' in event_type.lower():
                            exright_date_str = str(row.get('exright_date', ''))
                            public_date_str = str(row.get('public_date', ''))
                            days_until = None
                            event_date = None
                            
                            # Try to parse exright_date first, then public_date
                            for date_str in [exright_date_str, public_date_str]:
                                if date_str and date_str not in ['nan', 'None', '']:
                                    for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y']:
                                        try:
                                            event_date = datetime.strptime(date_str, fmt).date()
                                            days_until = (event_date - today).days
                                            break
                                        except:
                                            continue
                                    if event_date:
                                        break
                            
                            # Chỉ lấy events trong 3 năm gần nhất
                            if event_date and event_date < three_years_ago:
                                continue
                            
                            event = {
                                'symbol': symbol,
                                'title': str(row.get('event_title', ''))[:100],
                                'type': event_type,
                                'exright_date': exright_date_str,
                                'record_date': str(row.get('record_date', '')),
                                'public_date': public_date_str,
                                'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                                'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None,
                                'days_until': days_until,
                                'event_date': event_date.strftime('%Y-%m-%d') if event_date else None
                            }
                            all_events.append(event)
            except Exception as e:
                print(f"Error getting dividend for {symbol}: {e}")
                continue
        
        # Sắp xếp theo ngày gần nhất (sự kiện có ngày gần hôm nay nhất lên trước)
        all_events.sort(key=lambda x: abs(x.get('days_until') or 9999))
        
        # Lọc sự kiện
        upcoming = [e for e in all_events if e.get('days_until') is not None and e.get('days_until', 9999) >= 0]
        recent = [e for e in all_events if e.get('days_until') is not None and e.get('days_until', 0) < 0]
        
        # Sắp xếp upcoming theo thứ tự gần nhất (days_until tăng dần: 0, 1, 2...)
        upcoming.sort(key=lambda x: x.get('days_until', 9999))
        
        # Sắp xếp recent theo thứ tự gần nhất (days_until giảm dần: -1, -2, -3...)
        recent.sort(key=lambda x: x.get('days_until', -9999), reverse=True)
        
        return jsonify({
            'upcoming': upcoming[:15],  # Sự kiện sắp tới
            'recent': recent[:10],       # Sự kiện đã qua gần nhất
            'all': all_events[:50],
            'total': len(all_events)
        })
    except Exception as e:
        print(f"Error getting dividend calendar: {e}")
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/dividend-news-detailed')
def get_dividend_news_detailed():
    """Lấy tin tức cổ tức 30 ngày gần đây với news crawling (nếu có vnstock_news)"""
    try:
        if not VNSTOCK_COMPANY_AVAILABLE:
            return jsonify({'events': [], 'message': 'Tính năng không khả dụng'})
        
        # Lấy danh sách tất cả mã phổ biến (VN30 + top stocks + more)
        popular_symbols = data_loader.TOP_STOCKS[:150]  # Top 150 stocks for comprehensive coverage
        all_dividend_news = []
        today = datetime.now().date()
        thirty_days_ago = today - timedelta(days=30)
        thirty_days_future = today + timedelta(days=30)
        
        for symbol in popular_symbols:
            try:
                company = Company(source='VCI', symbol=symbol)
                df = company.events()
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        event_type = str(row.get('event_list_name', ''))
                        # Chỉ lấy sự kiện cổ tức
                        if 'cổ tức' in event_type.lower() or 'dividend' in event_type.lower():
                            exright_date_str = str(row.get('exright_date', ''))
                            public_date_str = str(row.get('public_date', ''))
                            event_date = None
                            
                            # Parse date
                            for date_str in [exright_date_str, public_date_str]:
                                if date_str and date_str not in ['nan', 'None', '']:
                                    for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y']:
                                        try:
                                            event_date = datetime.strptime(date_str, fmt).date()
                                            break
                                        except:
                                            continue
                                    if event_date:
                                        break
                            
                            # Chỉ lấy events trong khoảng 30 ngày trước và sau
                            if event_date and (thirty_days_ago <= event_date <= thirty_days_future):
                                days_until = (event_date - today).days
                                
                                # Note: vnstock_news không hỗ trợ crawl news trực tiếp
                                # Chỉ cung cấp trending analysis
                                news_summary = None
                                news_source = None
                                
                                event = {
                                    'symbol': symbol,
                                    'title': str(row.get('event_title', ''))[:150],
                                    'type': event_type,
                                    'exright_date': exright_date_str,
                                    'record_date': str(row.get('record_date', '')),
                                    'public_date': public_date_str,
                                    'ratio': float(row.get('ratio', 0)) if pd.notna(row.get('ratio')) else None,
                                    'value': float(row.get('value', 0)) if pd.notna(row.get('value')) else None,
                                    'days_until': days_until,
                                    'event_date': event_date.strftime('%Y-%m-%d'),
                                    'news_summary': news_summary,
                                    'news_source': news_source,
                                    'is_upcoming': days_until >= 0
                                }
                                all_dividend_news.append(event)
            except Exception as e:
                print(f"Error getting dividend news for {symbol}: {e}")
                continue
        
        # Sắp xếp theo ngày gần nhất (tuyệt đối)
        all_dividend_news.sort(key=lambda x: abs(x.get('days_until', 9999)))
        
        return jsonify({
            'events': all_dividend_news,
            'total': len(all_dividend_news),
            'date_range': {
                'from': thirty_days_ago.strftime('%Y-%m-%d'),
                'to': thirty_days_future.strftime('%Y-%m-%d')
            }
        })
    except Exception as e:
        print(f"Error getting dividend news: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'events': [], 'error': str(e)})


@app.route('/api/market-overview')
def get_market_overview():
    """Market overview - phân tích tổng quan thị trường theo sàn"""
    try:
        # Get exchange parameter (default VN30)
        exchange = request.args.get('exchange', 'VN30').upper()
        print(f"📊 Market overview request for {exchange}")
        
        # Get symbols for this exchange
        symbols = data_loader.get_symbols_by_exchange(exchange)
        print(f"📊 Found {len(symbols) if symbols else 0} symbols for {exchange}: {symbols[:5] if symbols else []}")
        
        if not symbols:
            return jsonify({
                'market_signal': 'TRUNG LẬP',
                'market_trend': 'CHƯA RÕ', 
                'bullish_stocks': 0,
                'neutral_stocks': 0,
                'bearish_stocks': 0,
                'exchange': exchange,
                'message': f'Không có dữ liệu cho sàn {exchange}'
            })
        
        # Limit to top 20 for performance
        symbols = symbols[:20]
        print(f"📊 Analyzing {len(symbols)} symbols for {exchange}")
        
        bullish_count = 0
        neutral_count = 0 
        bearish_count = 0
        total_analyzed = 0
        
        for symbol in symbols:
            try:
                df = data_loader.get_stock_history(symbol, days=60)
                if df is None or len(df) < 30:
                    continue
                
                result = engine.analyze(df, symbol)
                total_analyzed += 1
                
                signal = result.signal.value
                if 'MUA' in signal:
                    bullish_count += 1
                elif 'BÁN' in signal:
                    bearish_count += 1
                else:
                    neutral_count += 1
                
                # Debug first few symbols
                if total_analyzed <= 3:
                    print(f"  {symbol}: {signal} (conf: {result.confidence}%)")
                    
            except Exception as e:
                print(f"Error analyzing {symbol} for market overview: {e}")
                continue
        
        print(f"📊 {exchange} analysis: {bullish_count} MUA, {neutral_count} GIỮ, {bearish_count} BÁN (total: {total_analyzed})")
        
        if total_analyzed == 0:
            return jsonify({
                'market_signal': 'TRUNG LẬP',
                'market_trend': 'CHƯA RÕ',
                'bullish_stocks': 0,
                'neutral_stocks': 0,
                'bearish_stocks': 0,
                'exchange': exchange
            })
        
        # Determine market signal
        bullish_pct = (bullish_count / total_analyzed) * 100
        bearish_pct = (bearish_count / total_analyzed) * 100
        
        if bullish_pct >= 50:
            market_signal = "Nên MUA"
            market_trend = "TĂNG"
        elif bearish_pct >= 50:
            market_signal = "Nên BÁN"  
            market_trend = "GIẢM"
        elif bullish_pct >= 35:
            market_signal = "Thận trọng MUA"
            market_trend = "TĂNG"
        elif bearish_pct >= 35:
            market_signal = "Thận trọng BÁN"
            market_trend = "GIẢM"
        else:
            market_signal = "TRUNG LẬP"
            market_trend = "ĐI NGANG"
        
        result = {
            'market_signal': market_signal,
            'market_trend': market_trend,
            'bullish_stocks': bullish_count,
            'neutral_stocks': neutral_count,
            'bearish_stocks': bearish_count,
            'exchange': exchange,
            'total_analyzed': total_analyzed,
            'bullish_pct': round(bullish_pct, 1),
            'bearish_pct': round(bearish_pct, 1)
        }
        
        print(f"📊 {exchange} final: {market_signal} ({bullish_pct:.1f}% MUA, {bearish_pct:.1f}% BÁN)")
        
        return jsonify(result)
        
    except Exception as e:
        print(f"Error getting market overview: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'market_signal': 'LỖI',
            'market_trend': 'CHƯA RÕ', 
            'bullish_stocks': 0,
            'neutral_stocks': 0,
            'bearish_stocks': 0,
            'error': str(e)
        }), 500


def _combine_scores(phase1_results, sentiment_results, fundamental_results):
    """Combine Tech+ML+Sentiment+Fundamental into final recommendations list."""
    recommendations = []
    for sym, r in phase1_results.items():
        tech = r['tech_result']
        ml = r['ml_result']
        sent = sentiment_results.get(sym)
        fund = fundamental_results.get(sym)
        current_price = r['current_price']
        
        tech_score_map = {'MUA MẠNH': 80, 'MUA': 40, 'GIỮ': 0, 'BÁN': -40, 'BÁN MẠNH': -80}
        tech_score = tech_score_map.get(tech.signal.value, 0)
        ml_score = 0
        if ml:
            ml_score_map = {'MUA': 60, 'GIỮ': 0, 'BÁN': -60}
            ml_score = ml_score_map.get(ml.get('ml_signal', 'GIỮ'), 0)
        sent_score = sent.get('sentiment_score', 0) if sent else 0
        fund_score = fund.get('fundamental_score', 0) if fund else 0
        
        if fund and fund_score != 0:
            _lw = _private_weights('legacy_combined', ('technical', 'ml', 'sentiment', 'fundamental'))
            combined_raw = (tech_score * _lw['technical'] + ml_score * _lw['ml'] + sent_score * _lw['sentiment'] + fund_score * _lw['fundamental'])
        elif ml:
            _nw = _private_weights('legacy_no_fundamental', ('technical', 'ml', 'sentiment'))
            combined_raw = (tech_score * _nw['technical'] + ml_score * _nw['ml'] + sent_score * _nw['sentiment'])
        else:
            _tw = _private_weights('legacy_tech_sentiment', ('technical', 'sentiment'))
            combined_raw = (tech_score * _tw['technical'] + sent_score * _tw['sentiment'])
        
        if combined_raw >= 50:
            combined_signal = 'MUA MẠNH'
        elif combined_raw >= 20:
            combined_signal = 'MUA'
        elif combined_raw >= -20:
            combined_signal = 'GIỮ'
        elif combined_raw >= -50:
            combined_signal = 'BÁN'
        else:
            combined_signal = 'BÁN MẠNH'
        
        confidence = min(95, max(30, int(abs(combined_raw))))
        trend = tech.trend if hasattr(tech, 'trend') else 'N/A'
        predicted_change = tech.predicted_change if hasattr(tech, 'predicted_change') else 0
        profit_potential = round((tech.target_price - current_price) / current_price * 100, 1) if current_price > 0 and hasattr(tech, 'target_price') and tech.target_price else predicted_change
        
        # Modules detail
        modules_agree = sum([
            1 if tech_score > 0 else 0,
            1 if ml_score > 0 else 0,
            1 if sent_score > 0 else 0,
            1 if fund_score > 0 else 0,
        ])
        modules_count = sum([1, 1 if ml else 0, 1 if sent else 0, 1 if fund else 0])
        
        rec = {
            'symbol': sym,
            'signal': combined_signal,
            'combined_score': round(combined_raw, 1),
            'confidence': confidence,
            'current_price': current_price,
            'entry_point': getattr(tech, 'entry_point', current_price),
            'target_price': getattr(tech, 'target_price', 0),
            'stop_loss': getattr(tech, 'stop_loss', 0),
            'profit_potential': profit_potential,
            'trend': trend,
            'predicted_change': predicted_change,
            'modules_agree': modules_agree,
            'modules_count': modules_count,
            'modules': {
                'technical': {'signal': tech.signal.value, 'confidence': tech.confidence, 'score': tech_score} if tech else None,
                'ml': {'signal': ml.get('ml_signal'), 'confidence': ml.get('confidence', 0), 'score': ml_score} if ml else None,
                'sentiment': {'label': sent.get('sentiment_label', 'N/A'), 'score': sent_score} if sent else None,
                'fundamental': {'signal': fund.get('fundamental_signal', 'N/A'), 'score': fund_score} if fund else None,
            },
            'change_1d': r.get('change_1d', 0),
            'change_5d': r.get('change_5d', 0),
        }
        recommendations.append(rec)
    
    recommendations.sort(key=lambda x: x.get('combined_score', 0), reverse=True)
    return recommendations


def _build_recommendations(exchange: str):
    """Nội bộ: chạy full 4-module analysis (Tech+ML+Fundamental+Sentiment) và lưu vào cache.
    Thường được gọi từ background thread, KHÔNG block HTTP request."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    cache_key = f"recommendations_{exchange}"
    print(f"\n[BG] {'='*55}")
    print(f"[BG] 🔄 Background rebuild for {exchange}")
    print(f"[BG] {'='*55}")

    top_stocks = {
        'VN30': ['VCB', 'VHM', 'FPT', 'HPG', 'MSN', 'GAS'],
        'HOSE': ['VCB', 'VHM', 'FPT', 'HPG', 'VIC'],
        'HNX': ['SHB', 'PVS', 'CEO', 'VCS', 'TNG'],
        'UPCOM': ['VGT', 'SAN', 'ALT', 'MEC', 'HTP']
    }
    symbols = top_stocks.get(exchange, top_stocks['VN30'])

    def analyze_tech_ml(symbol):
        try:
            df = data_loader.get_stock_history(symbol, days=180)
            if df is None or len(df) < 50:
                return None
            result = engine.analyze(df, symbol)
            current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
            ml_result = None
            try:
                ml_result = ml_predictor.predict(df, symbol)
            except Exception:
                pass
            change_1d = round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0
            change_5d = round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0
            return {'symbol': symbol, 'df': df, 'tech_result': result, 'current_price': current_price, 'ml_result': ml_result, 'change_1d': change_1d, 'change_5d': change_5d}
        except Exception as e:
            print(f"[BG] Tech+ML error {symbol}: {e}")
            return None

    phase1_results = {}
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(analyze_tech_ml, s): s for s in symbols}
        for future in as_completed(futures):
            sym = futures[future]
            try:
                r = future.result(timeout=30)
                if r:
                    phase1_results[sym] = r
            except Exception as e:
                print(f"[BG] {sym}: {e}")

    if not phase1_results:
        print(f"[BG] No phase1 results for {exchange}, aborting")
        _bg_refresh_running.discard(exchange)
        return

    fundamental_results = {}
    def analyze_fundamental(symbol, current_price):
        try:
            return fundamental_analyzer.analyze(symbol, current_price)
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=3) as executor:
        fund_futures = {executor.submit(analyze_fundamental, sym, r['current_price']): sym for sym, r in phase1_results.items()}
        for future in as_completed(fund_futures):
            sym = fund_futures[future]
            try:
                fund_r = future.result(timeout=15)
                if fund_r:
                    fundamental_results[sym] = fund_r
            except Exception:
                pass

    # Sentiment: sequential + rate-limited — fine since this runs in background
    sentiment_results = {}
    for sym, r in phase1_results.items():
        try:
            price_context = {
                'current_price': r['current_price'],
                'rsi': r['tech_result'].indicators.get('rsi', {}).get('value'),
                'volume_ratio': r['tech_result'].indicators.get('volume', {}).get('ratio'),
                'change_1d': r['change_1d'],
                'change_5d': r['change_5d'],
            }
            sent_r = sentiment_analyzer.analyze_sentiment(sym, price_context)
            if sent_r:
                sentiment_results[sym] = sent_r
        except Exception as e:
            print(f"[BG] Sentiment error {sym}: {e}")

    recommendations = _combine_scores(phase1_results, sentiment_results, fundamental_results)
    result_data = {
        'exchange': exchange,
        'total_analyzed': len(recommendations),
        'buy':  [r for r in recommendations if 'MUA' in r.get('signal', '')],
        'sell': [r for r in recommendations if 'BÁN' in r.get('signal', '')],
        'hold': [r for r in recommendations if r.get('signal', '') == 'GIỮ'],
        'all':  recommendations,
        'cached': False,
        'generated_at': datetime.now().isoformat(),
        'modules': {'technical': True, 'ml': True, 'sentiment': bool(sentiment_results), 'fundamental': bool(fundamental_results)}
    }
    _cache['recommendations'][cache_key] = (result_data, datetime.now())
    _bg_refresh_running.discard(exchange)
    print(f"[BG] ✅ Cache updated for {exchange} ({len(recommendations)} stocks)")


def _fast_recommendations(exchange: str) -> dict:
    """Đường nhanh: chỉ Tech+ML+Fundamental (không Sentiment).
    Dùng khi user chưa có cache nào cả — trả nhanh trong vài giây."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    top_stocks = {
        'VN30': ['VCB', 'VHM', 'FPT', 'HPG', 'MSN', 'GAS'],
        'HOSE': ['VCB', 'VHM', 'FPT', 'HPG', 'VIC'],
        'HNX': ['SHB', 'PVS', 'CEO', 'VCS', 'TNG'],
        'UPCOM': ['VGT', 'SAN', 'ALT', 'MEC', 'HTP']
    }
    symbols = top_stocks.get(exchange, top_stocks['VN30'])
    print(f"⚡ [FAST] Tech+ML+Fundamental cho {exchange} ({len(symbols)} mã)...")

    def analyze_fast(symbol):
        try:
            df = data_loader.get_stock_history(symbol, days=180)
            if df is None or len(df) < 50:
                return None
            result = engine.analyze(df, symbol)
            current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
            ml_result = None
            try:
                ml_result = ml_predictor.predict(df, symbol)
            except Exception:
                pass
            change_1d = round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0
            change_5d = round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0
            return {'symbol': symbol, 'df': df, 'tech_result': result, 'current_price': current_price, 'ml_result': ml_result, 'change_1d': change_1d, 'change_5d': change_5d}
        except Exception as e:
            print(f"[FAST] error {symbol}: {e}")
            return None

    phase1_results = {}
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {executor.submit(analyze_fast, s): s for s in symbols}
        for future in as_completed(futures):
            sym = futures[future]
            try:
                r = future.result(timeout=25)
                if r:
                    phase1_results[sym] = r
            except Exception:
                pass

    fundamental_results = {}
    def get_fund(symbol, price):
        try:
            return fundamental_analyzer.analyze(symbol, price)
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=3) as executor:
        fund_futures = {executor.submit(get_fund, sym, r['current_price']): sym for sym, r in phase1_results.items()}
        for future in as_completed(fund_futures):
            sym = fund_futures[future]
            try:
                fr = future.result(timeout=10)
                if fr:
                    fundamental_results[sym] = fr
            except Exception:
                pass

    recommendations = _combine_scores(phase1_results, {}, fundamental_results)
    return {
        'exchange': exchange,
        'total_analyzed': len(recommendations),
        'buy':  [r for r in recommendations if 'MUA' in r.get('signal', '')],
        'sell': [r for r in recommendations if 'BÁN' in r.get('signal', '')],
        'hold': [r for r in recommendations if r.get('signal', '') == 'GIỮ'],
        'all':  recommendations,
        'cached': False,
        'fast_mode': True,
        'generated_at': datetime.now().isoformat(),
        'modules': {'technical': True, 'ml': True, 'sentiment': False, 'fundamental': bool(fundamental_results)}
    }


@app.route('/api/recommendations/<exchange>')
def get_recommendations_by_exchange(exchange):
    """Lấy khuyến nghị theo sàn — Stale-while-revalidate.
    - Có cache: trả ngay + refresh background nếu > 1h cũ
    - Không có cache: chạy fast mode (Tech+ML+Fundamental, không Sentiment) + bắt đầu background full"""
    import threading
    
    try:
        exchange = exchange.upper()
        print(f"\n{'='*60}")
        print(f"🎯 REQUEST: GET /api/recommendations/{exchange}")
        print(f"{'='*60}")
        
        cache_key = f"recommendations_{exchange}"
        STALE_THRESHOLD = 3600  # 1 giờ → sau 1h refresh background
        
        if cache_key in _cache['recommendations']:
            cached_data, cached_time = _cache['recommendations'][cache_key]
            age_seconds = (datetime.now() - cached_time).total_seconds()
            print(f"✅ Cache hit for {exchange} (age: {int(age_seconds)}s) → return immediately")
            
            if age_seconds > STALE_THRESHOLD and exchange not in _bg_refresh_running:
                _bg_refresh_running.add(exchange)
                print(f"🔄 Triggering background refresh for {exchange}...")
                t = threading.Thread(target=_build_recommendations, args=(exchange,), daemon=True)
                t.start()
            
            return jsonify({**cached_data, 'cached': True, 'cache_age_seconds': int(age_seconds)})
        
        # No cache at all → run fast mode (Tech+ML+Fundamental, no Sentiment) to respond quickly
        # kick off background full analysis at the same time
        print(f"⚡ No cache → fast mode + background full analysis for {exchange}")
        if exchange not in _bg_refresh_running:
            _bg_refresh_running.add(exchange)
            t = threading.Thread(target=_build_recommendations, args=(exchange,), daemon=True)
            t.start()

        fast_data = _fast_recommendations(exchange)
        # Store fast result as temporary cache (will be overwritten by background full analysis)
        _cache['recommendations'][cache_key] = (fast_data, datetime.now() - timedelta(seconds=STALE_THRESHOLD + 1))
        return jsonify(fast_data)

    except Exception as e:
        print(f"❌ Error getting recommendations for {exchange}: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500
        
@app.route('/api/exchanges')
def get_exchanges():
    """Lấy danh sách sàn và cổ phiếu theo sàn"""
    try:
        # Get all symbols
        all_symbols = data_loader.get_all_symbols()
        
        if all_symbols is None or len(all_symbols) == 0:
            # Fallback to predefined lists
            return jsonify({
                'exchanges': [
                    {'code': 'VN30', 'name': 'VN30', 'count': 30},
                    {'code': 'HOSE', 'name': 'HOSE', 'count': 200},
                    {'code': 'HNX', 'name': 'HNX', 'count': 150},
                    {'code': 'UPCOM', 'name': 'UPCOM', 'count': 800}
                ]
            })
        
        # Group by exchange
        exchanges_data = []
        
        # VN30 (special index)
        vn30_df = data_loader.get_symbols_by_exchange('VN30')
        if vn30_df is not None and not vn30_df.empty:
            vn30_symbols = vn30_df['symbol'].tolist() if 'symbol' in vn30_df.columns else []
        else:
            vn30_symbols = data_loader.VN30_SYMBOLS
        exchanges_data.append({
            'code': 'VN30',
            'name': 'VN30 Index',
            'count': len(vn30_symbols),
            'symbols': vn30_symbols[:12]  # Top 12 for recommendations
        })
        
        # HOSE
        hose_df = data_loader.get_symbols_by_exchange('HOSE')
        if hose_df is not None and not hose_df.empty:
            hose_symbols = hose_df['symbol'].tolist() if 'symbol' in hose_df.columns else []
        else:
            hose_symbols = []
        exchanges_data.append({
            'code': 'HOSE',
            'name': 'HOSE',
            'count': len(hose_symbols),
            'symbols': hose_symbols[:12]  # Top 12
        })
        
        # HNX
        hnx_df = data_loader.get_symbols_by_exchange('HNX')
        if hnx_df is not None and not hnx_df.empty:
            hnx_symbols = hnx_df['symbol'].tolist() if 'symbol' in hnx_df.columns else []
        else:
            hnx_symbols = []
        exchanges_data.append({
            'code': 'HNX',
            'name': 'HNX',
            'count': len(hnx_symbols),
            'symbols': hnx_symbols[:12]
        })
        
        # UPCOM
        upcom_df = data_loader.get_symbols_by_exchange('UPCOM')
        if upcom_df is not None and not upcom_df.empty:
            upcom_symbols = upcom_df['symbol'].tolist() if 'symbol' in upcom_df.columns else []
        else:
            upcom_symbols = []
        exchanges_data.append({
            'code': 'UPCOM',
            'name': 'UPCOM',
            'count': len(upcom_symbols),
            'symbols': upcom_symbols[:12]
        })
        
        return jsonify({'exchanges': exchanges_data})
    except Exception as e:
        print(f"Error getting exchanges: {e}")
        # Fallback
        return jsonify({
            'exchanges': [
                {'code': 'VN30', 'name': 'VN30', 'count': 30, 'symbols': data_loader.VN30_SYMBOLS[:12]},
                {'code': 'HOSE', 'name': 'HOSE', 'count': 200, 'symbols': data_loader.TOP_STOCKS[:12]},
                {'code': 'HNX', 'name': 'HNX', 'count': 150, 'symbols': []},
                {'code': 'UPCOM', 'name': 'UPCOM', 'count': 800, 'symbols': []}
            ]
        })


# Error handlers
@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'Không tìm thấy trang'}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({'error': 'Lỗi server'}), 500


# ==================== PREMIUM API ENDPOINTS ====================

@app.route('/api/stock/<symbol>/intraday')
def get_intraday(symbol):
    """Lấy dữ liệu intraday (premium)"""
    try:
        interval = request.args.get('interval', '5m')
        df = data_loader.get_intraday_data(symbol.upper(), interval)
        
        if df is not None and len(df) > 0:
            return jsonify({
                'symbol': symbol.upper(),
                'interval': interval,
                'data': df.to_dict('records'),
                'count': len(df)
            })
        else:
            return jsonify({'error': 'Không có dữ liệu intraday'}), 404
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stock/<symbol>/price-zones')
def get_price_zones(symbol):
    """Lấy vùng giá mua/bán (premium)"""
    try:
        # Lấy dữ liệu lịch sử
        df = data_loader.get_stock_history(symbol.upper(), days=100)
        
        if df is None or len(df) < 50:
            return jsonify({'error': 'Không đủ dữ liệu để phân tích'}), 404
        
        # Phân tích vùng giá
        zones = price_zones_engine.analyze_price_zones(df)
        
        # Lấy thêm price depth nếu có
        depth = data_loader.get_price_depth(symbol.upper())
        if depth:
            zones['price_depth'] = depth
        
        # Trading stats API hiện không hoạt động, bỏ qua
        # stats = data_loader.get_trading_stats(symbol.upper())
        # if stats:
        #     zones['trading_stats'] = stats
        
        return jsonify({
            'symbol': symbol.upper(),
            'timestamp': datetime.now().isoformat(),
            **zones
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stock/<symbol>/depth')
def get_depth(symbol):
    """Lấy độ sâu thị trường (premium)"""
    try:
        depth = data_loader.get_price_depth(symbol.upper())
        
        if depth and ('bid' in depth or 'ask' in depth):
            return jsonify({
                'symbol': symbol.upper(),
                'timestamp': datetime.now().isoformat(),
                'bid': depth.get('bid', []),
                'ask': depth.get('ask', [])
            })
        else:
            return jsonify({'error': 'Không có dữ liệu price depth'}), 404
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stock/<symbol>/ai-analysis')
def get_ai_analysis(symbol):
    """Đánh giá tổng quan bằng AI cho người mới"""
    try:
        # Lấy dữ liệu từ các endpoints khác
        df = data_loader.get_stock_history(symbol.upper(), days=100)
        if df is None or len(df) < 50:
            return jsonify({'error': 'Không đủ dữ liệu'}), 404
        
        zones = price_zones_engine.analyze_price_zones(df)
        depth = data_loader.get_price_depth(symbol.upper())
        
        # Tạo prompt cho Gemini
        current_price = zones.get('current_price', 0)
        recommendation = zones.get('recommendation', 'HOLD')
        zone_types = [z['type'] for z in zones.get('zones', [])]
        
        prompt = f"""
Phân tích {symbol} (Giá: {current_price:,.0f}đ) - NGẮN GỌN:

1. Tín hiệu: {recommendation}
2. Nên làm gì + lý do (1 dòng)
3. Mức giá quan trọng (hỗ trợ/kháng cự)
4. Rủi ro chính (1 dòng)

Viết tối đa 50 từ, không dùng emoji, súc tích.
"""
        
        if gemini_client:
            try:
                response = gemini_client.models.generate_content(
                    model='gemini-3-flash-preview',
                    contents=prompt
                )
                analysis = response.text.strip()
            except Exception as e:
                print(f"Gemini error: {e}")
                analysis = f"""{symbol} - Giá {current_price:,.0f}đ

Khuyến nghị: {recommendation}

Xem phân tích kỹ thuật ở tab khác để quyết định.
Lưu ý: Chỉ đầu tư tiền nhàn rỗi."""
        else:
            analysis = "Gemini AI chưa được cấu hình"
        
        return jsonify({
            'symbol': symbol.upper(),
            'timestamp': datetime.now().isoformat(),
            'analysis': analysis
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ==================== NEWS API ENDPOINTS ====================

@app.route('/api/news/finance')
def get_finance_news():
    """Lấy tin tức chứng khoán mới nhất"""
    try:
        from news_crawler import news_crawler
        
        limit = int(request.args.get('limit', 6))
        articles = news_crawler.get_finance_news(limit=limit)
        
        return jsonify({
            'success': True,
            'category': 'finance',
            'total': len(articles),
            'articles': articles
        })
    except Exception as e:
        print(f"Error fetching finance news: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e),
            'articles': []
        }), 500


@app.route('/api/news/realestate')
def get_realestate_news():
    """Lấy tin tức bất động sản mới nhất"""
    try:
        from news_crawler import news_crawler
        
        limit = int(request.args.get('limit', 6))
        articles = news_crawler.get_realestate_news(limit=limit)
        
        return jsonify({
            'success': True,
            'category': 'realestate',
            'total': len(articles),
            'articles': articles
        })
    except Exception as e:
        print(f"Error fetching realestate news: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e),
            'articles': []
        }), 500


@app.route('/api/news/all')
def get_all_news():
    """Lấy cả tin tức chứng khoán và bất động sản"""
    try:
        from news_crawler import news_crawler
        
        finance_limit = int(request.args.get('finance_limit', 6))
        realestate_limit = int(request.args.get('realestate_limit', 6))
        
        news_data = news_crawler.get_all_news(
            finance_limit=finance_limit,
            realestate_limit=realestate_limit
        )
        
        return jsonify({
            'success': True,
            'finance': news_data['finance'],
            'realestate': news_data['realestate'],
            'total': len(news_data['finance']) + len(news_data['realestate'])
        })
    except Exception as e:
        print(f"Error fetching all news: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e),
            'finance': [],
            'realestate': []
        }), 500


# =====================================================
# NEW API ENDPOINTS: ML, Sentiment, Fundamental
# =====================================================

@app.route('/api/ml-predict/<symbol>')
def ml_predict(symbol: str):
    """ML Prediction cho một mã cổ phiếu"""
    try:
        symbol = symbol.upper().strip()
        df = data_loader.get_stock_history(symbol, days=200)  # ML cần nhiều data hơn
        
        if df is None or len(df) < 100:
            return jsonify({'error': f'Cần ít nhất 100 ngày dữ liệu cho ML (có {len(df) if df is not None else 0})'}), 400
        
        # Train & predict
        result = ml_predictor.predict(df, symbol)
        
        if result is None:
            return jsonify({'error': 'ML prediction thất bại. Kiểm tra scikit-learn đã cài đặt chưa.'}), 500
        
        return jsonify({
            'symbol': symbol,
            **result,
            'timestamp': datetime.now().strftime('%H:%M %d/%m/%Y')
        })
        
    except Exception as e:
        print(f"❌ ML predict error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/sentiment/<symbol>')
def get_sentiment(symbol: str):
    """Sentiment Analysis cho một mã cổ phiếu"""
    try:
        symbol = symbol.upper().strip()
        
        # Get basic price data for context
        price_data = None
        try:
            df = data_loader.get_stock_history(symbol, days=20)
            if df is not None and len(df) >= 5:
                price_data = {
                    'current_price': float(df['close'].iloc[-1]),
                    'change_1d': round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2),
                    'change_5d': round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2),
                    'rsi': None,  # Will be computed by analyzer if needed
                    'volume_ratio': round(float(df['volume'].iloc[-1]) / float(df['volume'].tail(20).mean()), 2)
                }
        except:
            pass
        
        result = sentiment_analyzer.analyze_sentiment(symbol, price_data)
        
        return jsonify({
            'symbol': symbol,
            **result,
            'chatgpt_available': CHATGPT_AVAILABLE
        })
        
    except Exception as e:
        print(f"❌ Sentiment error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/fundamental/<symbol>')
def get_fundamental(symbol: str):
    """Fundamental Analysis cho một mã cổ phiếu"""
    try:
        symbol = symbol.upper().strip()
        
        # Get current price
        current_price = None
        try:
            df = data_loader.get_stock_history(symbol, days=5)
            if df is not None and len(df) > 0:
                current_price = float(df['close'].iloc[-1])
        except:
            pass
        
        result = fundamental_analyzer.analyze(symbol, current_price)
        
        if result is None:
            return jsonify({'error': f'Không có dữ liệu tài chính cho {symbol}'}), 404
        
        return jsonify({
            'symbol': symbol,
            **result
        })
        
    except Exception as e:
        print(f"❌ Fundamental error for {symbol}: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/full-analysis/<symbol>')
def full_analysis(symbol: str):
    """
    Phân tích TOÀN DIỆN: Technical + ML + Sentiment + Fundamental
    Kết hợp tất cả 4 module để đưa ra khuyến nghị cuối cùng
    """
    try:
        symbol = symbol.upper().strip()
        
        # 1. Get price data
        df = data_loader.get_stock_history(symbol, days=200)
        if df is None or len(df) < 50:
            return jsonify({'error': f'Không đủ dữ liệu cho {symbol}'}), 404
        
        current_price = float(df['close'].iloc[-1]) if len(df) > 0 else 0
        
        # 2. Technical Analysis
        tech_result = engine.analyze(df, symbol)
        tech_score_map = {'MUA MẠNH': 80, 'MUA': 40, 'GIỮ': 0, 'BÁN': -40, 'BÁN MẠNH': -80}
        tech_score = tech_score_map.get(tech_result.signal.value, 0)
        
        # 3. ML Prediction (async-safe)
        ml_result = None
        ml_score = 0
        try:
            ml_result = ml_predictor.predict(df, symbol)
            if ml_result:
                ml_score_map = {'MUA': 60, 'GIỮ': 0, 'BÁN': -60}
                ml_score = ml_score_map.get(ml_result.get('ml_signal', 'GIỮ'), 0)
        except Exception as e:
            print(f"⚠️ ML: {e}")
        
        # 4. Sentiment Analysis
        sentiment_result = None
        sentiment_score = 0
        try:
            price_context = {
                'current_price': current_price,
                'rsi': tech_result.indicators.get('rsi', {}).get('value'),
                'volume_ratio': tech_result.indicators.get('volume', {}).get('ratio'),
                'change_1d': round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0,
                'change_5d': round(((df['close'].iloc[-1] / df['close'].iloc[-5]) - 1) * 100, 2) if len(df) >= 5 else 0,
            }
            sentiment_result = sentiment_analyzer.analyze_sentiment(symbol, price_context)
            if sentiment_result:
                sentiment_score = sentiment_result.get('sentiment_score', 0)
        except Exception as e:
            print(f"⚠️ Sentiment: {e}")
        
        # 5. Fundamental Analysis
        fundamental_result = None
        fundamental_score = 0
        try:
            fundamental_result = fundamental_analyzer.analyze(symbol, current_price)
            if fundamental_result:
                fundamental_score = fundamental_result.get('fundamental_score', 0)
        except Exception as e:
            print(f"⚠️ Fundamental: {e}")
        
        # === COMBINED SCORING ===
        # Technical + ML + Sentiment + Fundamental (weights in private config)
        weights = _private_weights('legacy_combined', ('technical', 'ml', 'sentiment', 'fundamental'))
        
        combined_score = tech_score * weights['technical']
        active_modules = ['technical']
        
        if ml_result:
            combined_score += ml_score * weights['ml']
            active_modules.append('ml')
        else:
            # Redistribute ML weight to technical
            combined_score += tech_score * weights['ml']
        
        if sentiment_result:
            combined_score += sentiment_score * weights['sentiment']
            active_modules.append('sentiment')
        
        if fundamental_result and fundamental_score != 0:
            combined_score += fundamental_score * weights['fundamental']
            active_modules.append('fundamental')
        
        # Determine final signal
        if combined_score >= 50:
            final_signal = "MUA MẠNH"
        elif combined_score >= 20:
            final_signal = "MUA"
        elif combined_score <= -50:
            final_signal = "BÁN MẠNH"
        elif combined_score <= -20:
            final_signal = "BÁN"
        else:
            final_signal = "GIỮ"
        
        # Consensus analysis
        signals = [tech_result.signal.value]
        if ml_result:
            signals.append(ml_result.get('ml_signal', 'GIỮ'))
        if sentiment_result:
            sig_map = {'TÍCH CỰC': 'MUA', 'TIÊU CỰC': 'BÁN', 'TRUNG LẬP': 'GIỮ'}
            signals.append(sig_map.get(sentiment_result.get('sentiment_label', ''), 'GIỮ'))
        if fundamental_result:
            signals.append(fundamental_result.get('fundamental_signal', 'GIỮ'))
        
        buy_count = sum(1 for s in signals if 'MUA' in s)
        sell_count = sum(1 for s in signals if 'BÁN' in s)
        
        if buy_count >= 3:
            consensus = "ĐỒNG THUẬN MUA MẠNH"
        elif buy_count >= 2:
            consensus = "ĐỒNG THUẬN MUA"
        elif sell_count >= 3:
            consensus = "ĐỒNG THUẬN BÁN MẠNH"
        elif sell_count >= 2:
            consensus = "ĐỒNG THUẬN BÁN"
        else:
            consensus = "CHƯA ĐỒNG THUẬN"
        
        return jsonify({
            'symbol': symbol,
            'current_price': current_price,
            'final_signal': final_signal,
            'combined_score': round(combined_score, 1),
            'consensus': consensus,
            'active_modules': active_modules,
            'weights': weights,
            'technical': {
                'signal': tech_result.signal.value,
                'confidence': tech_result.confidence,
                'score': tech_score,
                'predicted_change': tech_result.predicted_change,
                'risk_level': tech_result.risk_level,
                'indicators': tech_result.indicators,
                'reasons': tech_result.reasons
            },
            'ml_prediction': ml_result,
            'sentiment': sentiment_result,
            'fundamental': fundamental_result,
            'timestamp': datetime.now().strftime('%H:%M %d/%m/%Y')
        })
        
    except Exception as e:
        print(f"❌ Full analysis error for {symbol}: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/set-openai-key', methods=['POST'])
def set_openai_key():
    """Cập nhật OpenAI API key (cho ChatGPT)"""
    try:
        data = request.get_json()
        api_key = data.get('api_key', '').strip()
        
        if not api_key or not api_key.startswith('sk-'):
            return jsonify({'error': 'API key không hợp lệ. Key phải bắt đầu bằng sk-'}), 400
        
        success = sentiment_analyzer.update_api_key(api_key)
        
        if success:
            return jsonify({
                'success': True,
                'message': 'ChatGPT API key đã được cập nhật thành công',
                'model': sentiment_analyzer.model,
                'chatgpt_available': True
            })
        else:
            return jsonify({'error': 'Không thể cập nhật API key'}), 500
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/ai-status')
def ai_status():
    """Kiểm tra trạng thái các AI modules"""
    return jsonify({
        'chatgpt': {
            'available': CHATGPT_AVAILABLE,
            'model': sentiment_analyzer.model,
            'has_key': bool(os.environ.get('OPENAI_API_KEY', ''))
        },
        'ml_prediction': {
            'available': SKLEARN_AVAILABLE,
            'trained_models': list(ml_predictor.models.keys()) if SKLEARN_AVAILABLE else []
        },
        'fundamental': {
            'available': FINANCE_AVAILABLE,
            'source': fundamental_analyzer.source
        },
        'modules_active': {
            'technical': True,
            'ml': SKLEARN_AVAILABLE,
            'sentiment': CHATGPT_AVAILABLE,
            'fundamental': FINANCE_AVAILABLE
        }
    })


# =====================================================
# AI CHATBOT - Gợi ý mã đánh trong ngày
# =====================================================

@app.route('/api/chatbot/daily-picks', methods=['GET'])
def chatbot_daily_picks():
    """
    AI Chatbot: Gợi ý TOP mã nên đánh trong ngày hôm nay
    Kết hợp Technical + ML + Sentiment + Fundamental
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    try:
        # Check cache (cache 30 phút)
        cache_key = f"daily_picks_{datetime.now().strftime('%Y%m%d%H')}"
        if cache_key in _cache.get('daily_picks', {}):
            cached = _cache['daily_picks'][cache_key]
            return jsonify({**cached, 'cached': True})
        
        # Phân tích top 15 mã phổ biến nhất
        candidates = ['VCB', 'FPT', 'HPG', 'TCB', 'MBB', 'VHM', 'VIC', 'MSN', 
                       'ACB', 'VPB', 'SSI', 'GAS', 'HDB', 'STB', 'VNM']
        
        print(f"\n🤖 AI Chatbot: Đang phân tích {len(candidates)} mã cho gợi ý ngày...")
        
        results = []
        
        # Lấy realtime board data 1 lần cho tất cả mã (KBS free, batch call)
        # → có percent_change chính xác từ sàn + bid/ask 3 mức
        print("📊 Lấy realtime board data (KBS price_board)...")
        board_map = {}
        try:
            board_map = data_loader.get_realtime_board_data(candidates)
        except Exception as _be:
            print(f"⚠️ Board data lỗi: {_be}")
        
        def analyze_candidate(symbol):
            """Phân tích nhanh 1 mã"""
            try:
                df = data_loader.get_stock_history(symbol, days=100)
                if df is None or len(df) < 50:
                    return None
                
                # Technical
                tech = engine.analyze(df, symbol)
                tech_score_map = {'MUA MẠNH': 90, 'MUA': 50, 'GIỮ': 0, 'BÁN': -50, 'BÁN MẠNH': -90}
                tech_score = tech_score_map.get(tech.signal.value, 0)
                
                current_price = float(df['close'].iloc[-1])
                
                # Ưu tiên dùng realtime percent_change từ price_board (KBS)
                # Fallback về tính từ lịch sử khi board không có dữ liệu
                board = board_map.get(symbol, {})
                if board and board.get('change_1d', 0) != 0:
                    change_1d = board['change_1d']
                else:
                    # Fallback: tính từ lịch sử, bỏ qua rows trùng giá (ngày nghỉ)
                    td = df[df['volume'] > 0].copy() if 'volume' in df.columns else df
                    if len(td) < 2: td = df
                    closes = td['close'].values[::-1]
                    last_c = closes[0] if len(closes) > 0 else 0
                    prev_c = next((c for c in closes[1:] if c != last_c), None)
                    change_1d = round(((last_c / prev_c) - 1) * 100, 2) if prev_c else 0
                
                # change_5d: tính từ lịch sử (price_board không có 5-day change)
                td = df[df['volume'] > 0].copy() if 'volume' in df.columns else df
                if len(td) < 2: td = df
                change_5d = round(((td['close'].iloc[-1] / td['close'].iloc[-5]) - 1) * 100, 2) if len(td) >= 5 else 0
                
                # ML
                ml_score = 0
                ml_result = None
                try:
                    ml_result = ml_predictor.predict(df, symbol)
                    if ml_result:
                        ml_map = {'MUA': 60, 'GIỮ': 0, 'BÁN': -60}
                        ml_score = ml_map.get(ml_result.get('ml_signal', 'GIỮ'), 0)
                except:
                    pass
                
                # Combined score (technical + ML + momentum; weights in private config)
                momentum_score = min(50, max(-50, change_5d * 10))
                _dp = _private_weights('daily_pick', ('technical', 'ml', 'momentum'))
                total_score = tech_score * _dp['technical'] + ml_score * _dp['ml'] + momentum_score * _dp['momentum']
                
                return {
                    'symbol': symbol,
                    'current_price': current_price,
                    'change_1d': change_1d,
                    'change_5d': change_5d,
                    'signal': tech.signal.value,
                    'confidence': tech.confidence,
                    'predicted_change': tech.predicted_change,
                    'risk_level': tech.risk_level,
                    'ml_signal': ml_result.get('ml_signal', 'N/A') if ml_result else 'N/A',
                    'ml_confidence': ml_result.get('ml_confidence', 0) if ml_result else 0,
                    'total_score': round(total_score, 1),
                    'rsi': tech.indicators.get('rsi', {}).get('value', 'N/A'),
                    'volume_ratio': tech.indicators.get('volume', {}).get('ratio', 1),
                    'reasons': tech.reasons[:3]
                }
            except Exception as e:
                print(f"  ⚠️ {symbol}: {e}")
                return None
        
        # Parallel analysis
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(analyze_candidate, s): s for s in candidates}
            for future in as_completed(futures):
                result = future.result(timeout=20)
                if result:
                    results.append(result)
        
        # Sort by total_score
        results.sort(key=lambda x: x['total_score'], reverse=True)
        
        # Categorize
        buy_picks = [r for r in results if r['total_score'] >= 20]
        watch_picks = [r for r in results if -20 < r['total_score'] < 20]
        avoid_picks = [r for r in results if r['total_score'] <= -20]
        
        # Build AI summary with ChatGPT
        ai_summary = ""
        if CHATGPT_AVAILABLE and sentiment_analyzer.client:
            try:
                top3 = results[:3]
                bottom3 = results[-3:] if len(results) >= 3 else []
                
                picks_text = "\n".join([
                    f"- {r['symbol']}: Score={r['total_score']}, Signal={r['signal']}, RSI={r['rsi']}, Change5d={r['change_5d']}%"
                    for r in results[:8]
                ])
                
                prompt = f"""Hôm nay là {datetime.now().strftime('%d/%m/%Y')} (thứ {['Hai','Ba','Tư','Năm','Sáu','Bảy','CN'][datetime.now().weekday()]}).

Kết quả phân tích {len(results)} mã chứng khoán VN:
{picks_text}

Dựa trên dữ liệu trên, hãy đưa ra gợi ý ngắn gọn cho nhà đầu tư trong ngày hôm nay:
1. TOP 3 mã nên MUA và lý do (1 dòng mỗi mã)
2. Mã nên TRÁNH và lý do
3. Nhận định thị trường chung hôm nay (1-2 câu)

Viết bằng tiếng Việt, ngắn gọn, chuyên nghiệp. Không emoji."""

                response = sentiment_analyzer.client.chat.completions.create(
                    model=sentiment_analyzer.model,
                    messages=[
                        {"role": "system", "content": "Bạn là chuyên gia tư vấn chứng khoán Việt Nam. Đưa ra gợi ý ngắn gọn, rõ ràng."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.4,
                    max_tokens=500
                )
                ai_summary = response.choices[0].message.content.strip()
                print(f"✅ AI Summary generated")
            except Exception as e:
                print(f"⚠️ AI Summary error: {e}")
                ai_summary = "Không thể tạo tóm tắt AI. Vui lòng tham khảo dữ liệu phân tích bên dưới."
        else:
            # Build rule-based summary
            if buy_picks:
                top = buy_picks[0]
                ai_summary = f"Gợi ý hôm nay {datetime.now().strftime('%d/%m/%Y')}:\n"
                ai_summary += f"TOP 1: {top['symbol']} - {top['signal']} (Confidence: {top['confidence']}%, RSI: {top['rsi']})\n"
                if len(buy_picks) > 1:
                    ai_summary += f"TOP 2: {buy_picks[1]['symbol']} - {buy_picks[1]['signal']}\n"
                if avoid_picks:
                    ai_summary += f"Cẩn thận: {avoid_picks[-1]['symbol']} - Score thấp ({avoid_picks[-1]['total_score']})"
            else:
                ai_summary = f"Thị trường {datetime.now().strftime('%d/%m/%Y')} có xu hướng đi ngang. Nên GIỮ hoặc THEO DÕI, chưa nên mua mới."
        
        response_data = {
            'date': datetime.now().strftime('%d/%m/%Y'),
            'total_analyzed': len(results),
            'ai_summary': ai_summary,
            'buy_picks': buy_picks[:5],
            'watch_list': watch_picks[:5],
            'avoid_list': avoid_picks[:3],
            'all_results': results,
            'cached': False,
            'timestamp': datetime.now().strftime('%H:%M %d/%m/%Y')
        }
        
        # Cache
        if 'daily_picks' not in _cache:
            _cache['daily_picks'] = {}
        _cache['daily_picks'][cache_key] = response_data
        
        return jsonify(response_data)
        
    except Exception as e:
        error_str = str(e)
        print(f"❌ Daily picks error: {error_str}")
        import traceback
        traceback.print_exc()
        
        # Handle 429 rate limit
        if '429' in error_str and ('rate_limit' in error_str.lower() or 'per day' in error_str.lower()):
            return jsonify({
                'error': 'Đã hết giới hạn ChatGPT hôm nay (200 câu/ngày). Vui lòng thử lại vào ngày mai.',
            }), 200
        
        return jsonify({'error': str(e)}), 500


@app.route('/api/chatbot/ask', methods=['POST'])
def chatbot_ask():
    """
    AI Chatbot: Trả lời câu hỏi về chứng khoán
    Body: {"message": "Nên mua VCB không?"}
    """
    if not CHATGPT_AVAILABLE or not sentiment_analyzer.client:
        return jsonify({
            'error': 'ChatGPT chưa sẵn sàng. Vui lòng thêm OPENAI_API_KEY vào .env',
            'reply': 'Tôi cần API key ChatGPT để hoạt động. Vui lòng cấu hình OPENAI_API_KEY.'
        }), 400
    
    try:
        data = request.get_json()
        user_message = data.get('message', '').strip()
        
        if not user_message:
            return jsonify({'error': 'Tin nhắn trống'}), 400
        
        if len(user_message) > 500:
            return jsonify({'error': 'Tin nhắn quá dài (tối đa 500 ký tự)'}), 400
        
        # Detect if user asks about a specific stock
        import re
        stock_pattern = re.findall(r'\b([A-Z]{3})\b', user_message.upper())
        
        # Build context with real data if stock is mentioned
        stock_context = ""
        if stock_pattern:
            for symbol in stock_pattern[:3]:  # Max 3 stocks
                try:
                    df = data_loader.get_stock_history(symbol, days=60)
                    if df is not None and len(df) >= 50:
                        tech = engine.analyze(df, symbol)
                        price = float(df['close'].iloc[-1])
                        change = round(((df['close'].iloc[-1] / df['close'].iloc[-2]) - 1) * 100, 2) if len(df) >= 2 else 0
                        
                        stock_context += f"\n[Dữ liệu {symbol}]: Giá={price:,.0f}, Thay đổi 1 ngày={change}%, "
                        stock_context += f"Tín hiệu={tech.signal.value}, Confidence={tech.confidence}%, "
                        stock_context += f"RSI={tech.indicators.get('rsi',{}).get('value','N/A')}, "
                        stock_context += f"Dự đoán={tech.predicted_change}%, "
                        stock_context += f"Rủi ro={tech.risk_level}"
                except:
                    pass
        
        system_prompt = f"""Bạn là AI trợ lý tư vấn chứng khoán Việt Nam của btggroups.
Ngày hôm nay: {datetime.now().strftime('%d/%m/%Y')}

Quy tắc:
- Trả lời bằng tiếng Việt, ngắn gọn, chuyên nghiệp
- Dựa trên dữ liệu thực nếu có
- Luôn nhắc nhở đây là tham khảo, không phải lời khuyên đầu tư chính thức
- Nếu được hỏi về mã cụ thể, phân tích dựa trên chỉ báo kỹ thuật
- Giữ câu trả lời ngắn (dưới 200 từ)
{stock_context}"""
        
        response = sentiment_analyzer.client.chat.completions.create(
            model=sentiment_analyzer.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ],
            temperature=0.5,
            max_tokens=400
        )
        
        reply = response.choices[0].message.content.strip()
        
        return jsonify({
            'reply': reply,
            'stocks_mentioned': stock_pattern[:3] if stock_pattern else [],
            'has_data': bool(stock_context),
            'model': sentiment_analyzer.model,
            'timestamp': datetime.now().strftime('%H:%M')
        })
        
    except Exception as e:
        error_str = str(e)
        print(f"❌ Chatbot error: {error_str}")
        
        # Handle 429 rate limit - return friendly message
        if '429' in error_str and ('rate_limit' in error_str.lower() or 'per day' in error_str.lower() or 'RPD' in error_str):
            return jsonify({
                'reply': '⚠️ Đã hết giới hạn ChatGPT hôm nay (200 câu/ngày). Vui lòng thử lại vào ngày mai hoặc nâng cấp tài khoản OpenAI.',
                'error': 'rate_limit_exceeded'
            }), 200  # Return 200 so frontend shows the message normally
        
        return jsonify({
            'error': error_str,
            'reply': 'Xin lỗi, tôi gặp lỗi khi xử lý. Vui lòng thử lại.'
        }), 500


# ==========================================
# BACKTEST API
# ==========================================

@app.route('/api/backtest/<symbol>')
def api_backtest(symbol):
    """Chạy backtest cho một mã cổ phiếu"""
    try:
        symbol = symbol.upper()
        days = int(request.args.get('days', 180))
        use_ml = request.args.get('ml', '1') == '1'
        use_ta = request.args.get('ta', '1') == '1'
        stop_loss = float(request.args.get('sl', 3.5))
        take_profit = float(request.args.get('tp', 5.0))
        capital = float(request.args.get('capital', 100_000_000))
        mode = request.args.get('mode', 'single')  # 'single' hoặc 'multi'
        
        print(f"\n{'='*60}")
        print(f"📊 BACKTEST: {symbol} | {days} ngày | mode={mode}")
        print(f"{'='*60}")
        
        # Lấy data
        df = data_loader.get_stock_history(symbol, days=days + 50)
        if df is None or len(df) < 80:
            return jsonify({'error': f'Không đủ dữ liệu cho {symbol} ({len(df) if df is not None else 0} ngày)'}), 400
        
        if mode == 'multi':
            # Multi-range mode: chạy 4 bộ SL/TP hợp lý
            result = backtest_engine.run_multi_range(
                df=df, symbol=symbol,
                initial_capital=capital, days=days,
            )
            if result.get('best'):
                b = result['best']
                print(f"✅ Best range: {b.get('label')} SL={b.get('sl')}% TP={b.get('tp')}% | Alpha={b.get('alpha')}%")
            return jsonify(result)
        else:
            # Single mode
            result = backtest_engine.run(
                df=df, symbol=symbol,
                initial_capital=capital,
                use_ml=use_ml, use_ta=use_ta,
                stop_loss_pct=stop_loss, take_profit_pct=take_profit,
            )
            if 'error' in result:
                return jsonify(result), 400
            print(f"✅ Backtest {symbol}: Return={result['strategy_return_pct']}% | B&H={result['buyhold_return_pct']}% | Alpha={result['alpha']}%")
            return jsonify(result)
        
    except Exception as e:
        print(f"❌ Backtest error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    # Get port from environment or default to 5000
    port = int(os.environ.get('PORT', 5000))
    
    print(f"""
    ╔═══════════════════════════════════════════════════════════════╗
    ║                                                               ║
    ║   🎯 DỰ ĐOÁN CHỨNG KHOÁN VIỆT NAM (PREMIUM + AI EDITION)       ║
    ║   ─────────────────────────────────────────────────────────   ║
    ║   Server đang chạy tại: http://localhost:{port}                 ║
    ║   ✅ Technical Analysis: 7 chỉ báo kỹ thuật                  ║
    ║   ✅ ML Prediction: Random Forest + Gradient Boosting        ║
    ║   ✅ Sentiment Analysis: ChatGPT (GPT-4.5 mini)             ║
    ║   ✅ Fundamental Analysis: P/E, EPS, ROE, ROA, P/B          ║
    ║   ✅ vnstock_data Premium: Intraday + Price Depth            ║
    ║                                                               ║
    ║   API Endpoints mới:                                          ║
    ║   /api/full-analysis/<symbol> - Phân tích toàn diện          ║
    ║   /api/ml-predict/<symbol> - ML Prediction                   ║
    ║   /api/sentiment/<symbol> - Sentiment Analysis               ║
    ║   /api/fundamental/<symbol> - Fundamental Analysis           ║
    ║   /api/ai-status - Trạng thái AI modules                     ║
    ║   /api/set-openai-key - Cập nhật ChatGPT API key             ║
    ║                                                               ║
    ║   Nhấn Ctrl+C để dừng server                                  ║
    ║                                                               ║
    ╚═══════════════════════════════════════════════════════════════╝
    """)
    
    app.run(host='0.0.0.0', port=port, debug=False)
