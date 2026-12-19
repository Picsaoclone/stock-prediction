"""
Sentiment Analysis Module
Phân tích tin tức & sentiment bằng ChatGPT (GPT-4.5 mini)
Kết hợp vnstock_news để crawl tin tức + AI phân tích
"""

import os
import json
import time
from datetime import datetime, timedelta
from typing import Dict, Optional, List
import re

# ChatGPT Integration
CHATGPT_AVAILABLE = False
openai_client = None

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
    print("✅ openai library đã sẵn sàng")
except ImportError:
    OPENAI_AVAILABLE = False
    print("⚠️ openai chưa cài đặt. Chạy: pip install openai")

# vnstock_news: KHÔNG import ở top-level để tránh mount virtual filesystem
# trước khi OpenAI client khởi tạo (gây Permission denied trên virtual_file.log)
# → lazy import bên trong _get_news_for_symbol() khi thực sự cần dùng
VNSTOCK_NEWS_AVAILABLE = True  # assumed True, sẽ set False nếu import thất bại lúc dùng


class SentimentAnalyzer:
    """
    Phân tích sentiment tin tức chứng khoán bằng ChatGPT
    
    Features:
    - Crawl tin tức từ vnstock_news
    - Phân tích sentiment bằng GPT-4.5 mini
    - Scoring: -100 (rất tiêu cực) đến +100 (rất tích cực)
    - Cache kết quả 1 giờ
    """
    
    def __init__(self):
        self.client = None
        self.model = "gpt-4.1-mini"  # GPT-4.5 mini - rẻ và nhanh
        self._cache = {}  # Cache sentiment results
        self._cache_duration = 86400  # 24 giờ (tiết kiệm RPD - 200 req/day)

        # Cache riêng cho phân loại tác động tin tức (theo bài viết)
        self._news_impact_cache = {}  # key -> {'data': {...}, 'cached_at': datetime}
        self._news_impact_cache_duration = 86400  # 24 giờ
        self._last_api_call = 0.0  # Rate limiting
        self._min_call_interval = 22.0  # Tối thiểu 22 giây giữa các lần gọi API (free tier: 3 RPM)
        self._daily_call_count = 0     # Đếm số lần gọi trong ngày
        # Daily quota guard (OPTIONAL): mặc định TẮT để không tự chặn ở mức 180.
        # Bật lại nếu cần: OPENAI_ENFORCE_DAILY_QUOTA=1 và có thể set OPENAI_DAILY_LIMIT.
        self._enforce_daily_quota = str(os.environ.get('OPENAI_ENFORCE_DAILY_QUOTA', '0')).strip().lower() in {'1', 'true', 'yes'}
        try:
            self._daily_limit = int(os.environ.get('OPENAI_DAILY_LIMIT', '1000000'))
        except Exception:
            self._daily_limit = 1000000
        self._daily_reset_date = datetime.now().date()  # Reset counter mỗi ngày
        self._quota_exhausted = False  # Flag khi hết quota ngày
        self._setup_client()

    def _rate_limit_sleep_if_needed(self):
        """Rate limiting: chờ nếu gọi API quá nhanh."""
        now = time.time()
        wait = self._min_call_interval - (now - self._last_api_call)
        if wait > 0:
            time.sleep(wait)
        self._last_api_call = time.time()

    def _reset_daily_quota_if_needed(self):
        """Reset daily counter nếu sang ngày mới."""
        today = datetime.now().date()
        if today != self._daily_reset_date:
            self._daily_call_count = 0
            self._daily_reset_date = today
            self._quota_exhausted = False

    def _news_cache_key(self, article: Dict) -> str:
        url = str(article.get('url') or '').strip()
        title = str(article.get('title') or '').strip().lower()
        source = str(article.get('source') or article.get('site') or '').strip().lower()
        pub = str(article.get('publish_time') or article.get('published_at') or article.get('time') or '').strip()
        if url:
            return f"news::{source}::{url}"
        return f"news::{source}::{title}::{pub}"

    def classify_news_impacts(self, articles: List[Dict], max_items: int = 24) -> List[Dict]:
        """Đánh giá tin có ảnh hưởng tới chứng khoán hay không và ảnh hưởng thế nào.

        - Trả về danh sách articles đã được gắn thêm:
          ai_relevant (bool), ai_direction ('positive'|'negative'|'mixed'|'neutral'|'unclear'),
          ai_strength ('high'|'medium'|'low'), ai_horizon ('intraday'|'1-3d'|'1-2w'|'longer'),
          ai_confidence (0-1), ai_reason (str)

        Lưu ý: hàm này tôn trọng rate limit + daily quota hiện có.
        """

        if not articles:
            return []

        # Chỉ phân tích tối đa N bài để tránh tốn quota
        work_items = list(articles)[: max(0, int(max_items))]

        self._reset_daily_quota_if_needed()

        if not CHATGPT_AVAILABLE or self.client is None:
            return work_items
        if self._quota_exhausted:
            return work_items
        if self._enforce_daily_quota and (self._daily_call_count >= self._daily_limit):
            return work_items

        now_dt = datetime.now()

        # Fill from cache first
        pending = []  # list of (idx, article)
        for idx, article in enumerate(work_items):
            key = self._news_cache_key(article)
            cached = self._news_impact_cache.get(key)
            if cached:
                elapsed = (now_dt - cached['cached_at']).total_seconds()
                if elapsed < self._news_impact_cache_duration:
                    try:
                        article.update(cached['data'])
                        continue
                    except Exception:
                        pass
            pending.append((idx, article))

        if not pending:
            return work_items

        # Batch requests
        batch_size = 10
        for start in range(0, len(pending), batch_size):
            if self._quota_exhausted:
                break
            if self._enforce_daily_quota and (self._daily_call_count >= self._daily_limit):
                break

            batch = pending[start:start + batch_size]

            items = []
            for local_id, (idx, article) in enumerate(batch):
                title = str(article.get('title') or '').strip()
                source = str(article.get('source') or article.get('site') or '').strip()
                summary = str(article.get('short_description') or article.get('summary') or article.get('content') or '').strip()
                summary = re.sub(r"\s+", " ", summary)[:280]
                pub = str(article.get('publish_time') or article.get('published_at') or article.get('time') or '').strip()
                items.append({
                    'id': local_id,
                    'title': title[:220],
                    'source': source[:50],
                    'published': pub[:40],
                    'summary': summary,
                })

            prompt = f"""Bạn là chuyên gia phân tích thị trường chứng khoán Việt Nam.

Nhiệm vụ: với từng bản tin dưới đây, đánh giá xem nó có ảnh hưởng tới thị trường/cổ phiếu hay không và ảnh hưởng thế nào.

Trả về CHÍNH XÁC JSON array (không markdown, không giải thích thêm). Mỗi phần tử:
{{
  \"id\": <số>,
  \"relevant\": <true|false>,
  \"direction\": \"positive\"|\"negative\"|\"mixed\"|\"neutral\"|\"unclear\",
  \"strength\": \"high\"|\"medium\"|\"low\",
  \"horizon\": \"intraday\"|\"1-3d\"|\"1-2w\"|\"longer\",
  \"confidence\": <số từ 0 đến 1>,
  \"reason\": <chuỗi ngắn tiếng Việt, tối đa 160 ký tự>
}}

Quy tắc:
- relevant=false nếu tin giải trí/đời sống/mẹo vặt/xe cộ/công nghệ tiêu dùng không liên quan thị trường.
- Tin chính trị/chiến tranh/chính sách vĩ mô có thể relevant=true nếu có khả năng tác động lãi suất, tỷ giá, dầu/commodity, rủi ro, dòng vốn.
- Nếu chỉ là tin tổng hợp xã hội chung chung, để relevant=false.

Danh sách tin:
{json.dumps(items, ensure_ascii=False)}"""

            try:
                self._rate_limit_sleep_if_needed()
                self._daily_call_count += 1

                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": "Trả lời chính xác JSON array, không markdown."},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.2,
                    max_tokens=900,
                )

                text = (response.choices[0].message.content or '').strip()
                if text.startswith('```'):
                    text = re.sub(r'^```\w*\n?', '', text)
                    text = re.sub(r'\n?```$', '', text)

                parsed = json.loads(text)
                if not isinstance(parsed, list):
                    continue

                by_id = {}
                for obj in parsed:
                    try:
                        obj_id = int(obj.get('id'))
                        by_id[obj_id] = obj
                    except Exception:
                        continue

                for local_id, (idx, article) in enumerate(batch):
                    obj = by_id.get(local_id)
                    if not isinstance(obj, dict):
                        continue

                    ai_data = {
                        'ai_relevant': bool(obj.get('relevant', False)),
                        'ai_direction': str(obj.get('direction') or 'unclear'),
                        'ai_strength': str(obj.get('strength') or 'low'),
                        'ai_horizon': str(obj.get('horizon') or '1-3d'),
                        'ai_confidence': float(obj.get('confidence') or 0.0),
                        'ai_reason': str(obj.get('reason') or '').strip()[:180],
                        'ai_model': self.model,
                    }
                    article.update(ai_data)

                    key = self._news_cache_key(article)
                    self._news_impact_cache[key] = {'data': ai_data, 'cached_at': datetime.now()}

            except json.JSONDecodeError:
                continue
            except Exception as e:
                error_str = str(e)
                if '429' in error_str and ('per day' in error_str or 'RPD' in error_str or 'requests per day' in error_str):
                    self._quota_exhausted = True
                continue

        return work_items
    
    def _setup_client(self):
        """Khởi tạo OpenAI client.
        Được gọi SAU khi module load xong (vnstock_news chưa được import)
        nên không còn bị ảnh hưởng bởi virtual filesystem.
        """
        global CHATGPT_AVAILABLE, openai_client

        # Load .env nếu chưa load (chạy độc lập không qua app.py)
        # Lưu ý: working directory khi chạy Flask có thể khác nhau, nên cần load theo đường dẫn file.
        try:
            from pathlib import Path
            from dotenv import load_dotenv

            _this_dir = Path(__file__).resolve().parent
            _repo_root = _this_dir.parent

            # Prefer stock_prediction_app/.env if present.
            load_dotenv(dotenv_path=_this_dir / '.env', override=False)
            load_dotenv(dotenv_path=_repo_root / '.env', override=False)
        except ImportError:
            pass

        api_key = os.environ.get('OPENAI_API_KEY', '').strip()

        if not OPENAI_AVAILABLE:
            return
        if not api_key:
            print("⚠️ OPENAI_API_KEY chưa được cấu hình")
            print("   Để dùng Sentiment Analysis, thêm vào .env: OPENAI_API_KEY=sk-your-key")
            return

        try:
            self.client = OpenAI(api_key=api_key)
            openai_client = self.client
            CHATGPT_AVAILABLE = True
            print(f"✅ ChatGPT ({self.model}) đã sẵn sàng cho Sentiment Analysis")
        except Exception as e:
            print(f"❌ Lỗi khởi tạo ChatGPT: {e}")
            CHATGPT_AVAILABLE = False
        
    def update_api_key(self, api_key: str):
        """Cập nhật API key (cho phép set sau khi khởi tạo)"""
        global CHATGPT_AVAILABLE, openai_client
        
        if not OPENAI_AVAILABLE:
            return False
        
        try:
            os.environ['OPENAI_API_KEY'] = api_key
            self.client = OpenAI(api_key=api_key)
            openai_client = self.client
            CHATGPT_AVAILABLE = True
            print(f"✅ ChatGPT API key đã được cập nhật")
            return True
        except Exception as e:
            print(f"❌ Lỗi cập nhật API key: {e}")
            return False
    
    def _get_news(self, symbol: str, days: int = 7) -> List[Dict]:
        """
        Lấy tin tức liên quan đến mã cổ phiếu
        
        Args:
            symbol: Mã cổ phiếu
            days: Số ngày lấy tin
            
        Returns:
            List các tin tức
        """
        news_list = []
        global VNSTOCK_NEWS_AVAILABLE  # cần để set False nếu VFS lỗi
        
        # Try vnstock_news first (lazy import — không import ở top-level)
        if VNSTOCK_NEWS_AVAILABLE:
            try:
                # Crawl từ nhiều nguồn
                sources = []
                try:
                    from vnstock_news import VnDirect, VnExpress
                    sources.extend([
                        ('VnDirect', VnDirect),
                        ('VnExpress', VnExpress),
                    ])
                except Exception:
                    pass

                # CafeF class may not exist in some vnstock_news versions
                try:
                    from vnstock_news import CafeF
                    sources.insert(0, ('CafeF', CafeF))
                except Exception:
                    pass

                if not sources:
                    raise RuntimeError("vnstock_news sources unavailable")
                
                for source_name, SourceClass in sources:
                    try:
                        crawler = SourceClass()
                        articles = crawler.search(keyword=symbol, limit=5)
                        if articles is not None and len(articles) > 0:
                            for _, row in articles.iterrows():
                                news_list.append({
                                    'title': str(row.get('title', '')),
                                    'summary': str(row.get('summary', row.get('description', '')))[:200],
                                    'source': source_name,
                                    'date': str(row.get('date', row.get('published', '')))
                                })
                    except Exception as e:
                        print(f"⚠️ Lỗi crawl tin từ {source_name}: {e}")
                        continue
                        
            except (PermissionError, OSError) as e:
                # vnstock_news mount VFS gây lỗi → tắt hẳn, không retry
                VNSTOCK_NEWS_AVAILABLE = False
                print(f"⚠️ vnstock_news không khả dụng (VFS conflict) — bỏ qua crawl tin tức")
            except Exception as e:
                print(f"⚠️ vnstock_news crawl error: {e}")
        
        # Nếu không có tin, tạo context từ tên mã
        if not news_list:
            # Fallback: Dùng thông tin cơ bản
            company_names = {
                'VCB': 'Vietcombank', 'BID': 'BIDV', 'CTG': 'VietinBank',
                'TCB': 'Techcombank', 'MBB': 'MB Bank', 'ACB': 'ACB',
                'VPB': 'VPBank', 'HDB': 'HDBank', 'STB': 'Sacombank',
                'FPT': 'FPT Corporation', 'VIC': 'Vingroup', 'VHM': 'Vinhomes',
                'HPG': 'Hoa Phat Group', 'MSN': 'Masan Group', 'VNM': 'Vinamilk',
                'GAS': 'PV Gas', 'PLX': 'Petrolimex', 'SAB': 'Sabeco',
                'SSI': 'SSI Securities', 'MWG': 'The Gioi Di Dong',
                'VRE': 'Vincom Retail', 'NVL': 'Novaland', 'GVR': 'Vietnam Rubber',
                'POW': 'PetroVietnam Power', 'VJC': 'VietJet Air',
                'SHB': 'SHB', 'PVS': 'PV Drilling', 'CEO': 'CEO Group'
            }
            company = company_names.get(symbol.upper(), symbol)
            news_list.append({
                'title': f'Thông tin giao dịch {company} ({symbol})',
                'summary': f'Phân tích xu hướng giao dịch cổ phiếu {symbol} trên sàn chứng khoán Việt Nam',
                'source': 'system',
                'date': datetime.now().strftime('%Y-%m-%d')
            })
        
        return news_list[:10]  # Max 10 tin
    
    def analyze_sentiment(self, symbol: str, price_data: dict = None) -> Optional[Dict]:
        """
        Phân tích sentiment cho một mã cổ phiếu
        
        Args:
            symbol: Mã cổ phiếu
            price_data: Dữ liệu giá hiện tại (optional, dùng để enrich prompt)
            
        Returns:
            Dict với sentiment score và analysis
        """
        # Allow turning sentiment off completely via env flag.
        if str(os.environ.get('DISABLE_SENTIMENT', '0')).strip().lower() in {'1', 'true', 'yes'}:
            return self._fallback_sentiment(symbol, price_data)

        # Reset daily counter nếu sang ngày mới
        today = datetime.now().date()
        if today != self._daily_reset_date:
            self._daily_call_count = 0
            self._daily_reset_date = today
            self._quota_exhausted = False
            print(f"🔄 Daily API counter reset cho ngày {today}")

        # Check cache (cache_key theo ngày, không theo giờ - tiết kiệm RPD)
        cache_key = f"{symbol}_{datetime.now().strftime('%Y%m%d')}"
        if cache_key in self._cache:
            cached = self._cache[cache_key]
            elapsed = (datetime.now() - cached['cached_at']).total_seconds()
            if elapsed < self._cache_duration:
                return cached['data']

        if not CHATGPT_AVAILABLE or self.client is None:
            return self._fallback_sentiment(symbol, price_data)

        # Kiểm tra quota ngày
        if self._quota_exhausted:
            return self._fallback_sentiment(symbol, price_data)

        if self._enforce_daily_quota and (self._daily_call_count >= self._daily_limit):
            return self._fallback_sentiment(symbol, price_data)

        # Rate limiting: chờ nếu gọi API quá nhanh (3 RPM)
        now = time.time()
        wait = self._min_call_interval - (now - self._last_api_call)
        if wait > 0:
            print(f"⏳ [{symbol}] Rate limit: chờ {wait:.1f}s...")
            time.sleep(wait)
        self._last_api_call = time.time()

        try:
            # Get news
            news_list = self._get_news(symbol)
            
            # Build prompt
            news_text = "\n".join([
                f"- [{n['source']}] {n['title']}: {n['summary']}"
                for n in news_list[:5]
            ])
            
            price_context = ""
            if price_data:
                price_context = f"""
Dữ liệu giá:
- Giá hiện tại: {price_data.get('current_price', 'N/A')}
- Thay đổi 1 ngày: {price_data.get('change_1d', 'N/A')}%
- Thay đổi 5 ngày: {price_data.get('change_5d', 'N/A')}%
- RSI: {price_data.get('rsi', 'N/A')}
- Volume ratio: {price_data.get('volume_ratio', 'N/A')}x
"""
            
            prompt = f"""Phân tích sentiment cho cổ phiếu {symbol} trên sàn chứng khoán Việt Nam.

Tin tức gần đây:
{news_text}

{price_context}

Trả lời CHÍNH XÁC theo format JSON (không markdown, không giải thích thêm):
{{
    "sentiment_score": <số từ -100 đến 100>,
    "sentiment_label": "<TÍCH CỰC|TIÊU CỰC|TRUNG LẬP>",
    "key_factors": ["<yếu tố 1>", "<yếu tố 2>", "<yếu tố 3>"],
    "news_impact": "<CAO|TRUNG BÌNH|THẤP>",
    "short_term_outlook": "<mô tả ngắn gọn triển vọng 1-2 tuần>",
    "recommendation": "<MUA|BÁN|GIỮ|THEO DÕI>"
}}

Quy tắc chấm điểm:
- 60 đến 100: Rất tích cực (tin tốt mạnh, tăng trưởng)
- 20 đến 59: Tích cực nhẹ
- -19 đến 19: Trung lập
- -59 đến -20: Tiêu cực nhẹ
- -100 đến -60: Rất tiêu cực (tin xấu nặng, rủi ro cao)"""

            self._daily_call_count += 1
            print(f"📊 [{symbol}] API call #{self._daily_call_count}/{self._daily_limit} hôm nay")
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "Bạn là chuyên gia phân tích chứng khoán Việt Nam. Trả lời chính xác JSON, không thêm markdown."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=500
            )

            result_text = response.choices[0].message.content.strip()
            
            # Parse JSON (handle potential markdown wrapping)
            if result_text.startswith('```'):
                result_text = re.sub(r'^```\w*\n?', '', result_text)
                result_text = re.sub(r'\n?```$', '', result_text)
            
            result = json.loads(result_text)
            
            # Validate & normalize
            sentiment_data = {
                'sentiment_score': max(-100, min(100, int(result.get('sentiment_score', 0)))),
                'sentiment_label': result.get('sentiment_label', 'TRUNG LẬP'),
                'key_factors': result.get('key_factors', [])[:5],
                'news_impact': result.get('news_impact', 'TRUNG BÌNH'),
                'short_term_outlook': result.get('short_term_outlook', 'Chưa rõ'),
                'recommendation': result.get('recommendation', 'THEO DÕI'),
                'news_count': len(news_list),
                'source': 'ChatGPT',
                'model': self.model,
                'analyzed_at': datetime.now().isoformat()
            }
            
            # Cache result
            self._cache[cache_key] = {
                'data': sentiment_data,
                'cached_at': datetime.now()
            }
            
            print(f"✅ Sentiment analysis for {symbol}: {sentiment_data['sentiment_label']} ({sentiment_data['sentiment_score']})")
            return sentiment_data
            
        except json.JSONDecodeError as e:
            print(f"⚠️ JSON parse error for {symbol}: {e}")
            return self._fallback_sentiment(symbol, price_data)
        except Exception as e:
            error_str = str(e)
            print(f"❌ Sentiment analysis error for {symbol}: {e}")
            # Nếu lỗi RPD (quota ngày), đánh dấu exhausted và không gọi thêm
            if '429' in error_str and ('per day' in error_str or 'RPD' in error_str or 'requests per day' in error_str):
                self._quota_exhausted = True
                print(f"🚫 Hết quota ngày (RPD 200)! Tắt sentiment API. Retry lại vào ngày mai.")
            # Cache fallback để tránh retry liên tục trong 2 giờ
            fallback = self._fallback_sentiment(symbol, price_data)
            fallback['source'] = f'Fallback (API Error: {error_str[:60]})'
            cache_key = f"{symbol}_{datetime.now().strftime('%Y%m%d')}"
            self._cache[cache_key] = {'data': fallback, 'cached_at': datetime.now()}
            return fallback
    
    def _fallback_sentiment(self, symbol: str, price_data: dict = None) -> Dict:
        """
        Fallback: Tính sentiment dựa trên dữ liệu giá (không cần AI)
        """
        score = 0
        factors = []
        
        if price_data:
            # RSI-based sentiment
            rsi = price_data.get('rsi', 50)
            if rsi and rsi != 'N/A':
                rsi = float(rsi)
                if rsi < 30:
                    score += 30
                    factors.append("RSI quá bán - có thể phục hồi")
                elif rsi > 70:
                    score -= 30
                    factors.append("RSI quá mua - có thể điều chỉnh")
                
            # Price change sentiment
            change_5d = price_data.get('change_5d', 0)
            if change_5d and change_5d != 'N/A':
                change_5d = float(change_5d)
                if change_5d > 3:
                    score += 20
                    factors.append(f"Giá tăng {change_5d:.1f}% trong 5 ngày")
                elif change_5d < -3:
                    score -= 20
                    factors.append(f"Giá giảm {change_5d:.1f}% trong 5 ngày")
            
            # Volume sentiment
            vol_ratio = price_data.get('volume_ratio', 1)
            if vol_ratio and vol_ratio != 'N/A':
                vol_ratio = float(vol_ratio)
                if vol_ratio > 2:
                    factors.append(f"Khối lượng cao bất thường ({vol_ratio:.1f}x)")
                    score += 10 if score > 0 else -10  # Xác nhận xu hướng
        
        if not factors:
            factors.append("Không có tin tức đáng chú ý")
        
        # Determine label
        if score >= 20:
            label = "TÍCH CỰC"
        elif score <= -20:
            label = "TIÊU CỰC"
        else:
            label = "TRUNG LẬP"
        
        return {
            'sentiment_score': max(-100, min(100, score)),
            'sentiment_label': label,
            'key_factors': factors,
            'news_impact': 'THẤP',
            'short_term_outlook': 'Cần thêm dữ liệu tin tức để đánh giá chính xác',
            'recommendation': 'THEO DÕI',
            'news_count': 0,
            'source': 'Rule-based (No API key)',
            'model': 'fallback',
            'analyzed_at': datetime.now().isoformat()
        }
    
    def get_ai_recommendation(self, symbol: str, indicators: dict, profit_pct: float = 0) -> Optional[str]:
        """
        Phân tích AI với ChatGPT (thay thế Gemini)
        Dùng cho portfolio AI recommendation
        
        Args:
            symbol: Mã cổ phiếu
            indicators: Chỉ báo kỹ thuật từ prediction engine
            profit_pct: % lãi/lỗ hiện tại
            
        Returns:
            String phân tích hoặc None
        """
        if not CHATGPT_AVAILABLE or self.client is None:
            return None
        
        try:
            # Extract indicator values
            rsi_val = indicators.get('rsi', {}).get('value', 'N/A')
            macd_val = indicators.get('macd', {}).get('macd', 'N/A')
            macd_signal = indicators.get('macd', {}).get('signal', 'N/A')
            bb_position = indicators.get('bollinger', {}).get('position', 'N/A')
            volume_ratio = indicators.get('volume', {}).get('ratio', 'N/A')
            sma_trend = indicators.get('moving_averages', {}).get('status', 'N/A')
            
            prompt = f"""Phân tích {symbol} (Lãi/Lỗ: {profit_pct:.1f}%):

RSI: {rsi_val} | MACD: {macd_val} | BB: {bb_position}% | Volume: {volume_ratio}x | MA: {sma_trend}

Trả lời 3 dòng, không icon:
1. Tín hiệu hiện tại
2. Khuyến nghị (MUA/BÁN/GIỮ) + lý do
3. Mức giá quan trọng

Viết ngắn gọn, không emoji."""

            # Rate limiting: chờ nếu gọi API quá nhanh
            now = time.time()
            wait = self._min_call_interval - (now - self._last_api_call)
            if wait > 0:
                print(f"⏳ Rate limit: chờ {wait:.1f}s trước khi gọi ChatGPT...")
                time.sleep(wait)
            self._last_api_call = time.time()

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "Bạn là chuyên gia phân tích kỹ thuật chứng khoán Việt Nam. Trả lời ngắn gọn, chính xác."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=200
            )
            
            return response.choices[0].message.content.strip()
            
        except Exception as e:
            print(f"❌ ChatGPT AI recommendation error for {symbol}: {e}")
            return None


# Singleton instance
sentiment_analyzer = SentimentAnalyzer()
