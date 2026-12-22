"""
Stock Data Loader - Module tải dữ liệu chứng khoán từ vnstock
Sử dụng dữ liệu thật từ API vnstock
"""

import sys
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

import pandas as pd
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import json
import os
import time

# Import vnstock_data premium FIRST (Silver tier) - preferred on Railway
VNSTOCK_AVAILABLE = False
VNSTOCK_PREMIUM_AVAILABLE = False

try:
    from vnstock_data import Quote as QuotePremium, Trading as TradingPremium, Listing as ListingPremium
    VNSTOCK_PREMIUM_AVAILABLE = True
    VNSTOCK_AVAILABLE = True
    # Use premium classes as default
    Quote = QuotePremium
    Trading = TradingPremium
    Listing = ListingPremium
    print("[OK] vnstock_data (Premium) da san sang")
except (ImportError, SystemExit, Exception) as e:
    print(f"[WARN] vnstock_data khong kha dung: {e}")
    # Fallback to vnstock free (may fail on Railway due to vnai)
    try:
        from vnstock import Quote, Listing, Trading
        VNSTOCK_AVAILABLE = True
        print("[OK] vnstock (Free) da san sang")
    except (ImportError, SystemExit, Exception) as e2:
        print(f"[ERR] vnstock khong kha dung: {e2}")


class StockDataLoader:
    """
    Load dữ liệu chứng khoán từ vnstock API
    Hỗ trợ tất cả mã trên HOSE, HNX, UPCOM (1500+ mã)
    """
    
    # Danh sách mã VN30 phổ biến (fallback nếu không lấy được từ API)
    VN30_SYMBOLS = [
        'ACB', 'BCM', 'BID', 'BVH', 'CTG', 'FPT', 'GAS', 'GVR',
        'HDB', 'HPG', 'MBB', 'MSN', 'MWG', 'PLX', 'POW', 'SAB',
        'SSI', 'STB', 'TCB', 'TPB', 'VCB', 'VHM', 'VIB', 'VIC',
        'VJC', 'VNM', 'VPB', 'VRE'
    ]
    
    # Top stocks được quan tâm nhất (mở rộng)
    TOP_STOCKS = [
        # Ngân hàng
        'VCB', 'BID', 'CTG', 'TCB', 'MBB', 'ACB', 'VPB', 'HDB', 'STB', 'TPB', 'VIB', 'LPB', 'MSB', 'OCB', 'EIB', 'SHB',
        # Bất động sản
        'VIC', 'VHM', 'VRE', 'NVL', 'KDH', 'DXG', 'NLG', 'HDG', 'DIG', 'PDR',
        # Thép & Xây dựng  
        'HPG', 'HSG', 'NKG', 'TLH', 'VCG', 'CTD', 'HBC', 'FCN',
        # Tiêu dùng
        'VNM', 'MSN', 'SAB', 'MWG', 'PNJ', 'DGW', 'FRT',
        # Công nghệ
        'FPT', 'CMG', 'VGI',
        # Năng lượng & Dầu khí
        'GAS', 'PLX', 'PVD', 'PVS', 'BSR', 'POW', 'GEX', 'REE', 'PC1',
        # Hóa chất
        'DGC', 'DPM', 'DCM', 'CSV',
        # Chứng khoán
        'SSI', 'VND', 'HCM', 'VCI', 'SHS', 'VIX',
        # Khác
        'GMD', 'VTP', 'VJC', 'HVN', 'ACV'
    ]
    
    # Cache danh sách tất cả mã
    _all_symbols_cache = None
    _symbols_by_exchange_cache = None
    
    def __init__(self, source: str = "KBS", use_premium: bool = True):
        """
        Khởi tạo data loader với vnstock API
        
        Args:
            source: Nguồn dữ liệu (mặc định 'KBS' - ổn định hơn VCI).
                    KBS source đã được test và hoạt động ổn định với tỉ lệ thành công 100%.
            use_premium: Sử dụng vnstock_data premium nếu có
        """
        self.source = source
        self.use_premium = use_premium and VNSTOCK_PREMIUM_AVAILABLE
        # Vercel serverless is read-only, use /tmp for cache
        if os.environ.get('VERCEL'):
            self.cache_dir = '/tmp/cache'
        else:
            self.cache_dir = os.path.join(os.path.dirname(__file__), 'cache')
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
        except OSError:
            self.cache_dir = '/tmp/cache'
            os.makedirs(self.cache_dir, exist_ok=True)
        print(f"📊 Stock Data Loader khởi tạo với nguồn: {source}")
    
    def get_stock_history(self, symbol: str, days: int = 100, interval: str = "1D") -> Optional[pd.DataFrame]:
        """
        Lấy dữ liệu lịch sử của một mã chứng khoán từ vnstock API
        
        Args:
            symbol: Mã chứng khoán (VD: 'VCB')
            days: Số ngày lấy dữ liệu (mặc định 100 ngày)
            interval: Chu kỳ dữ liệu ('1D', '1W', ...). Mặc định '1D'.
            
        Returns:
            DataFrame với các cột: time, open, high, low, close, volume
        """
        # Mặc định ưu tiên 1 nguồn (VCI). Chỉ fallback sang KBS nếu người dùng bật.
        primary = (self.source or "VCI").upper()
        allow_kbs_fallback = str(os.environ.get('ALLOW_KBS_FALLBACK', '')).strip().lower() in {'1', 'true', 'yes'}
        sources_to_try = [primary]
        if allow_kbs_fallback:
            if primary == 'VCI':
                sources_to_try.append('KBS')
            elif primary == 'KBS':
                sources_to_try.append('VCI')

        end_date = datetime.now()
        start_date = end_date - timedelta(days=days + 50)  # Thêm buffer cho ngày nghỉ

        for src in sources_to_try:
            try:
                quote = Quote(symbol=symbol.upper(), source=src)
                df = quote.history(
                    start=start_date.strftime("%Y-%m-%d"),
                    end=end_date.strftime("%Y-%m-%d"),
                    interval=str(interval or "1D")
                )
                if df is not None and len(df) > 0:
                    df = self._normalize_columns(df)
                    print(f"✅ Đã lấy {len(df)} ngày dữ liệu cho {symbol} từ {src}")
                    return df.tail(days)
                else:
                    print(f"⚠️ Không có dữ liệu {symbol} từ {src}, thử nguồn tiếp theo...")
            except Exception as e:
                print(f"⚠️ Lỗi lấy dữ liệu {symbol} từ {src}: {e}, thử nguồn tiếp theo...")

        print(f"❌ Không lấy được dữ liệu {symbol} từ tất cả nguồn")
        return None

    def get_foreign_and_prop_flow(self, symbol: str, days: int = 90) -> Optional[Dict]:
        """Lấy lịch sử mua/bán ròng khối ngoại + tự doanh (khối nội) nếu có.

        Trả về dict gồm:
          - foreign: {score, net_value_20d, trend_5d, source, rows}
          - prop:    {score, net_value_20d, trend_5d, source, rows}

        Nếu provider không hỗ trợ, trả về None.
        """
        if not VNSTOCK_AVAILABLE:
            return None

        symbol = (symbol or "").upper().strip()
        if not symbol:
            return None

        end_date = datetime.now()
        start_date = end_date - timedelta(days=int(days) + 15)

        # Chỉ dùng VCI cho foreign_trade/prop_trade.
        # (CAFEF có thể log cực lớn; KBS/VND dễ gây dữ liệu lệch/khác schema theo thời điểm)
        allow_kbs_fallback = str(os.environ.get('ALLOW_KBS_FALLBACK', '')).strip().lower() in {'1', 'true', 'yes'}
        sources_to_try = ["VCI"]
        if allow_kbs_fallback and "KBS" not in sources_to_try:
            sources_to_try.append("KBS")

        def _to_float(x):
            try:
                return float(x)
            except Exception:
                return 0.0

        def _extract_net_series(df: pd.DataFrame) -> Optional[pd.Series]:
            if df is None or df.empty:
                return None
            cols = list(df.columns)

            # Common net columns
            for c in (
                # VCI foreign_trade
                "fr_net_value_total",
                "fr_net_value_matched",
                "fr_net_value_deal",
                # VCI prop_trade
                "total_trade_net_value",
                "total_match_trade_net_value",
                "total_deal_trade_net_value",
                # generic
                "fr_net_value",
                "netVal",
                "net_value",
                "net_value_buy_sell",
                "net",
            ):
                if c in cols:
                    try:
                        return df[c].apply(_to_float)
                    except Exception:
                        pass
            # If buy/sell exist, compute net
            buy_cols = [c for c in cols if c in {
                # VCI foreign_trade
                "fr_buy_value_total",
                "fr_buy_value_matched",
                "fr_buy_value_deal",
                # VCI prop_trade
                "total_buy_trade_value",
                "total_match_buy_trade_value",
                "total_deal_buy_trade_value",
                # generic
                "fr_buy_value",
                "buy_value",
                "value_buy",
                "fr_buy_val",
            }]
            sell_cols = [c for c in cols if c in {
                # VCI foreign_trade
                "fr_sell_value_total",
                "fr_sell_value_matched",
                "fr_sell_value_deal",
                # VCI prop_trade
                "total_sell_trade_value",
                "total_match_sell_trade_value",
                "total_deal_sell_trade_value",
                # generic
                "fr_sell_value",
                "sell_value",
                "value_sell",
                "fr_sell_val",
            }]
            if buy_cols and sell_cols:
                try:
                    return df[buy_cols[0]].apply(_to_float) - df[sell_cols[0]].apply(_to_float)
                except Exception:
                    return None
            return None

        def _score_from_series(net: pd.Series) -> Dict:
            # Score in [-80..80] using tanh scaling.
            try:
                net = net.dropna()
            except Exception:
                pass
            if net is None or len(net) < 5:
                return {"score": 0.0, "net_value_20d": 0.0, "trend_5d": 0.0, "rows": int(len(net) if net is not None else 0)}

            net20 = float(net.tail(20).sum())
            net5 = float(net.tail(5).sum())
            # Scale: use median abs net (robust) or fallback.
            try:
                scale = float(net.abs().rolling(20).median().dropna().iloc[-1])
            except Exception:
                scale = float(net.abs().median() or 0.0)
            scale = max(scale, 1e8)  # avoid div by zero

            import math

            score = 80.0 * math.tanh(net20 / (scale * 6.0))
            trend = 80.0 * math.tanh(net5 / (scale * 3.0))
            return {
                "score": round(float(score), 1),
                "net_value_20d": float(net20),
                "trend_5d": round(float(trend), 1),
                "rows": int(len(net)),
            }

        def _fetch_flow(kind: str) -> Optional[Dict]:
            # kind: 'foreign' or 'prop'
            for src in sources_to_try:
                try:
                    trading = Trading(source=src, symbol=symbol)
                    fn = getattr(trading, f"{kind}_trade", None)
                    if not callable(fn):
                        continue
                    # Resolution is daily; keep limit bounded to reduce provider load.
                    lim = min(400, max(60, int(days) + 40))
                    df = fn(
                        start=start_date.strftime("%Y-%m-%d"),
                        end=end_date.strftime("%Y-%m-%d"),
                        limit=lim,
                    )
                    if df is None or getattr(df, "empty", True):
                        continue
                    net = _extract_net_series(df)
                    if net is None:
                        continue
                    scored = _score_from_series(net)
                    scored.update({"source": src, "rows": int(scored.get("rows", 0))})
                    return scored
                except Exception:
                    continue
            return None

        foreign = _fetch_flow("foreign")
        prop = _fetch_flow("prop")

        if not foreign and not prop:
            return None
        return {"foreign": foreign, "prop": prop}
    
    def get_multiple_stocks(self, symbols: List[str], days: int = 100) -> Dict[str, pd.DataFrame]:
        """
        Lấy dữ liệu nhiều mã chứng khoán từ vnstock API
        
        Args:
            symbols: Danh sách mã chứng khoán
            days: Số ngày dữ liệu
            
        Returns:
            Dict mapping symbol -> DataFrame
        """
        result = {}
        for i, symbol in enumerate(symbols):
            df = self.get_stock_history(symbol, days)
            if df is not None and len(df) >= 50:
                result[symbol] = df
            # Nghỉ giữa các request để tránh rate limit (3 giây)
            if i < len(symbols) - 1:
                time.sleep(3)
        return result
    
    def get_vn30_stocks(self) -> List[str]:
        """Lấy danh sách mã VN30 từ vnstock API"""
        try:
            listing = Listing(source=self.source)
            vn30 = listing.symbols_by_group(group='VN30')
            if vn30 is not None and len(vn30) > 0:
                vn30_list = list(vn30)
                print(f"✅ Lấy được {len(vn30_list)} mã VN30")
                return vn30_list
        except Exception as e:
            print(f"⚠️ Lỗi lấy VN30: {e}, sử dụng danh sách mặc định")
        
        return self.VN30_SYMBOLS
    
    def get_all_symbols(self) -> pd.DataFrame:
        """
        Lấy danh sách TẤT CẢ mã chứng khoán niêm yết (1500+ mã)
        
        Returns:
            DataFrame với symbol và organ_name
        """
        if StockDataLoader._all_symbols_cache is not None:
            return StockDataLoader._all_symbols_cache
        
        try:
            listing = Listing(source=self.source)
            all_symbols = listing.all_symbols()
            if all_symbols is not None and len(all_symbols) > 0:
                StockDataLoader._all_symbols_cache = all_symbols
                print(f"✅ Lấy được {len(all_symbols)} mã chứng khoán")
                return all_symbols
        except Exception as e:
            print(f"⚠️ Lỗi lấy danh sách mã: {e}")
        
        return pd.DataFrame({'symbol': self.TOP_STOCKS})
    
    def get_symbols_by_exchange(self, exchange: str = None) -> pd.DataFrame:
        """
        Lấy danh sách mã theo sàn giao dịch
        
        Args:
            exchange: 'HOSE', 'HNX', 'UPCOM' hoặc None (tất cả)
            
        Returns:
            DataFrame với thông tin chi tiết
        """
        if StockDataLoader._symbols_by_exchange_cache is None:
            try:
                listing = Listing(source=self.source)
                df = listing.symbols_by_exchange()
                if df is not None and len(df) > 0:
                    StockDataLoader._symbols_by_exchange_cache = df
                    print(f"✅ Lấy được {len(df)} mã theo sàn")
            except Exception as e:
                print(f"⚠️ Lỗi lấy danh sách theo sàn: {e}")
                return pd.DataFrame()
        
        df = StockDataLoader._symbols_by_exchange_cache
        if df is None:
            return pd.DataFrame()
        
        if exchange:
            return df[df['exchange'] == exchange.upper()]
        return df
    
    def get_symbols_by_group(self, group: str) -> List[str]:
        """
        Lấy danh sách mã theo nhóm
        
        Args:
            group: 'VN30', 'VN100', 'VNMIDCAP', 'VNSMALLCAP', 'HOSE', 'HNX', 'UPCOM', 'ETF'...
            
        Returns:
            List các mã trong nhóm
        """
        try:
            listing = Listing(source=self.source)
            symbols = listing.symbols_by_group(group=group)
            if symbols is not None and len(symbols) > 0:
                result = list(symbols)
                print(f"✅ Lấy được {len(result)} mã trong nhóm {group}")
                return result
        except Exception as e:
            print(f"⚠️ Lỗi lấy nhóm {group}: {e}")
        
        return []
    
    def search_symbol(self, keyword: str) -> List[dict]:
        """
        Tìm kiếm mã chứng khoán theo từ khóa
        
        Args:
            keyword: Từ khóa tìm kiếm (mã hoặc tên công ty)
            
        Returns:
            List các mã phù hợp
        """
        all_symbols = self.get_all_symbols()
        if all_symbols is None or len(all_symbols) == 0:
            return []
        
        keyword = keyword.upper()
        
        # Tìm theo mã
        matches = all_symbols[
            all_symbols['symbol'].str.upper().str.contains(keyword, na=False) |
            all_symbols['organ_name'].str.upper().str.contains(keyword, na=False)
        ]
        
        return matches.head(20).to_dict('records')
    
    def get_price_board(self, symbols: List[str]) -> Optional[pd.DataFrame]:
        """
        Lấy bảng giá realtime từ vnstock API
        
        Args:
            symbols: Danh sách mã chứng khoán
            
        Returns:
            DataFrame với thông tin giá hiện tại
        """
        allow_kbs_fallback = str(os.environ.get('ALLOW_KBS_FALLBACK', '')).strip().lower() in {'1', 'true', 'yes'}
        sources_to_try = ['VCI'] + (['KBS'] if allow_kbs_fallback else [])
        for src in sources_to_try:
            try:
                trading = Trading(source=src)
                board = trading.price_board(symbols_list=symbols)
                if board is not None and not board.empty:
                    print(f"✅ Lấy bảng giá cho {len(symbols)} mã từ {src}")
                    return board
            except Exception as e:
                print(f"⚠️ price_board {src} lỗi: {e}, thử nguồn tiếp theo...")
        print("❌ Lỗi lấy bảng giá từ tất cả nguồn")
        return None

    def get_realtime_board_data(self, symbols: List[str]) -> Dict[str, Dict]:
        """
        Lấy dữ liệu realtime từ price_board: percent_change, close_price, bid/ask (3 levels).
        KBS trả về 28 columns bao gồm percent_change và bid/ask 3 mức (free, không cần premium).
        VCI trả về 77 columns (chi tiết hơn) nhưng thường chậm hơn.
        
        Returns:
            Dict keyed by symbol:
            {
              'VCB': {
                 'change_1d': 0.12,          # percent_change từ reference_price
                 'price_change': 100,         # thay đổi giá tuyệt đối (đồng)
                 'close_price': 84600,        # giá hiện tại / cuối phiên
                 'reference_price': 84500,    # giá tham chiếu (close hôm qua)
                 'open_price': 84500,
                 'high_price': 84800,
                 'low_price': 84200,
                 'total_value': 12345678,
                 'bid': [{'price': 84500, 'volume': 3200}, ...],  # 3 mức bid
                 'ask': [{'price': 84600, 'volume': 1500}, ...],  # 3 mức ask
                 'foreign_buy_volume': 100000,
                 'foreign_sell_volume': 80000,
              }
            }
        """
        result = {}
        if not VNSTOCK_AVAILABLE:
            return result

        allow_kbs_fallback = str(os.environ.get('ALLOW_KBS_FALLBACK', '')).strip().lower() in {'1', 'true', 'yes'}
        sources_to_try = ['VCI'] + (['KBS'] if allow_kbs_fallback else [])
        for source in sources_to_try:
            try:
                trading = Trading(source=source)
                board = trading.price_board(symbols_list=symbols)
                if board is None or board.empty:
                    continue

                for _, row in board.iterrows():
                    symbol = str(row.get('symbol', '')).upper()
                    if not symbol:
                        continue

                    # Percent change: try percent_change (KBS) or pct_change (VCI variants)
                    pct = 0.0
                    for col in ['percent_change', 'pct_change', 'change_percent', 'change_pct']:
                        if col in row and row[col] is not None:
                            try:
                                pct = float(row[col])
                                break
                            except (ValueError, TypeError):
                                pass

                    close = float(row.get('close_price', row.get('match_price', row.get('last_price', 0))) or 0)
                    ref   = float(row.get('reference_price', row.get('ref_price', 0)) or 0)
                    price_change = float(row.get('price_change', row.get('change', 0)) or 0)

                    # Extract bid/ask 3 levels from board (free - no premium needed)
                    bids, asks = [], []
                    for i in range(1, 4):
                        bp = row.get(f'bid_price_{i}')
                        bv = row.get(f'bid_vol_{i}')
                        if bp and bv:
                            try:
                                bids.append({'price': float(bp), 'volume': int(bv)})
                            except (ValueError, TypeError):
                                pass

                        ap = row.get(f'ask_price_{i}')
                        av = row.get(f'ask_vol_{i}')
                        if ap and av:
                            try:
                                asks.append({'price': float(ap), 'volume': int(av)})
                            except (ValueError, TypeError):
                                pass

                    result[symbol] = {
                        'change_1d': round(pct, 2),
                        'price_change': price_change,
                        'close_price': close,
                        'reference_price': ref,
                        'open_price': float(row.get('open_price', 0) or 0),
                        'high_price': float(row.get('high_price', 0) or 0),
                        'low_price': float(row.get('low_price', 0) or 0),
                        'total_value': float(row.get('total_value', 0) or 0),
                        'bid': sorted(bids, key=lambda x: x['price'], reverse=True),
                        'ask': sorted(asks, key=lambda x: x['price']),
                        'foreign_buy_volume': float(row.get('foreign_buy_volume', 0) or 0),
                        'foreign_sell_volume': float(row.get('foreign_sell_volume', 0) or 0),
                        'source': source,
                    }

                if result:
                    print(f"✅ Realtime board: {len(result)} mã từ {source}")
                    return result

            except Exception as e:
                print(f"⚠️ price_board {source} lỗi: {e}")
                continue

        return result
    
    def _normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Chuẩn hóa tên cột DataFrame"""
        column_mapping = {
            'Time': 'time',
            'Open': 'open',
            'High': 'high',
            'Low': 'low',
            'Close': 'close',
            'Volume': 'volume',
            'open_price': 'open',
            'high_price': 'high',
            'low_price': 'low',
            'close_price': 'close',
            'total_volume': 'volume',
            'TradingDate': 'time'
        }
        
        df = df.rename(columns=column_mapping)
        
        # Đảm bảo có đủ cột cần thiết
        required_cols = ['time', 'open', 'high', 'low', 'close', 'volume']
        for col in required_cols:
            if col not in df.columns:
                # Tìm cột tương tự (case insensitive)
                for c in df.columns:
                    if c.lower() == col.lower():
                        df = df.rename(columns={c: col})
                        break
        
        return df[required_cols] if all(c in df.columns for c in required_cols) else df
    
    # ==================== PREMIUM FEATURES ====================
    
    def get_intraday_data(self, symbol: str, interval: str = "5m") -> Optional[pd.DataFrame]:
        """
        Lấy dữ liệu intraday (trong ngày) với vnstock_data premium
        
        Args:
            symbol: Mã chứng khoán
            interval: Khoảng thời gian ('1m', '5m', '15m', '30m', '1H')
            
        Returns:
            DataFrame với dữ liệu theo phút/giờ
        """
        if not self.use_premium:
            print("⚠️ Intraday data cần vnstock_data premium")
            return None
        
        # VCI-only intraday by default. (Bật ALLOW_KBS_FALLBACK=1 nếu muốn fallback.)
        allow_kbs_fallback = str(os.environ.get('ALLOW_KBS_FALLBACK', '')).strip().lower() in {'1', 'true', 'yes'}
        sources_to_try = ['vci'] + (['kbs'] if allow_kbs_fallback else [])
        
        for source in sources_to_try:
            try:
                quote = QuotePremium(symbol=symbol.upper(), source=source)
                
                # Lấy dữ liệu hôm nay
                today = datetime.now().strftime("%Y-%m-%d")
                df = quote.history(
                    start=today,
                    end=today,
                    interval=interval
                )
                
                if df is not None and len(df) > 0:
                    df = self._normalize_columns(df)
                    print(f"✅ Đã lấy {len(df)} candles intraday cho {symbol} ({interval}) từ {source.upper()}")
                    return df
                else:
                    print(f"⚠️ Không có dữ liệu intraday cho {symbol} từ {source.upper()}")
                    
            except Exception as e:
                print(f"❌ Lỗi lấy intraday data {symbol} từ {source.upper()}: {e}")
                # Continue to next source
                continue
        
        # All sources failed
        print(f"❌ Tất cả nguồn đều thất bại cho intraday {symbol}")
        return None
    
    def get_price_depth(self, symbol: str) -> Optional[Dict]:
        """
        Lấy độ sâu thị trường (sổ lệnh bid/ask).
        - Có premium (vnstock_data): dùng quote.price_depth() - 10+ mức
        - Không có premium: fallback lấy 3 mức bid/ask từ price_board
        
        Args:
            symbol: Mã chứng khoán
            
        Returns:
            Dict chứa bid/ask prices và volumes
        """
        if not self.use_premium or not VNSTOCK_PREMIUM_AVAILABLE:
            # Fallback: lấy 3 mức bid/ask từ price_board (KBS free)
            print(f"⚠️ Premium không khả dụng → dùng price_board (3 mức bid/ask) cho {symbol}")
            board_data = self.get_realtime_board_data([symbol])
            if board_data and symbol.upper() in board_data:
                bd = board_data[symbol.upper()]
                return {
                    'bid': bd.get('bid', []),
                    'ask': bd.get('ask', []),
                    'source': f"{bd.get('source','VCI')}_board_fallback",
                    'levels': 3,
                    'note': 'Bảng giá 3 mức (price_board fallback). Cần vnstock_data premium cho sổ lệnh đầy đủ.'
                }
            return None
        
        allow_kbs_fallback = str(os.environ.get('ALLOW_KBS_FALLBACK', '')).strip().lower() in {'1', 'true', 'yes'}
        sources_to_try = ['vci'] + (['kbs'] if allow_kbs_fallback else [])
        
        for source in sources_to_try:
            try:
                quote = QuotePremium(symbol=symbol.upper(), source=source)
                depth_df = quote.price_depth()
                
                if depth_df is not None and not depth_df.empty:
                    print(f"✅ Đã lấy price depth cho {symbol} từ {source.upper()}")
                    
                    # Format thành bid/ask arrays
                    # DataFrame có columns: price, volume, buy_volume, sell_volume
                    result = {
                        'bid': [],  # Lệnh mua
                        'ask': []   # Lệnh bán
                    }
                    
                    for _, row in depth_df.iterrows():
                        price = float(row['price'])
                        buy_vol = float(row.get('buy_volume', 0))
                        sell_vol = float(row.get('sell_volume', 0))
                        
                        if buy_vol > 0:
                            result['bid'].append({
                                'price': price,
                                'volume': int(buy_vol)
                            })
                        
                        if sell_vol > 0:
                            result['ask'].append({
                                'price': price,
                                'volume': int(sell_vol)
                            })
                    
                    # Sort: bid descending (cao xuống thấp), ask ascending (thấp lên cao)
                    result['bid'] = sorted(result['bid'], key=lambda x: x['price'], reverse=True)[:10]
                    result['ask'] = sorted(result['ask'], key=lambda x: x['price'])[:10]
                    
                    return result
                else:
                    print(f"⚠️ Không có price depth từ {source.upper()}")
                    
            except Exception as e:
                print(f"❌ Lỗi lấy price depth {symbol} từ {source.upper()}: {e}")
                continue
        
        # All sources failed
        print(f"❌ Tất cả nguồn đều thất bại cho price depth {symbol}")
        return None
    
    def get_trading_stats(self, symbol: str) -> Optional[Dict]:
        """
        Lấy thống kê giao dịch (bid/ask ratio, pressure) với vnstock_data premium
        
        Args:
            symbol: Mã chứng khoán
            
        Returns:
            Dict chứa thống kê giao dịch
        """
        if not self.use_premium:
            print("⚠️ Trading stats cần vnstock_data premium")
            return None
        
        try:
            trading = TradingPremium(symbol=symbol.upper(), source=self.source.lower())
            stats = trading.side_stats(dropna=True)
            
            if stats is not None:
                print(f"✅ Đã lấy trading stats cho {symbol}")
                return stats
            else:
                return None
                
        except Exception as e:
            print(f"❌ Lỗi lấy trading stats {symbol}: {e}")
            return None
    
    def get_symbols_by_exchange_dict(self) -> dict:
        """
        Lấy danh sách mã theo sàn, trả về dict
        
        Returns:
            Dict với key là exchange code (HOSE, HNX, UPCOM) và value là list symbols
        """
        try:
            df = self.get_symbols_by_exchange()
            if df is None or len(df) == 0:
                print("❌ API không trả về dữ liệu symbols by exchange")
                return None
            
            # Debug: Print actual columns and sample data
            print(f"📋 DataFrame columns: {df.columns.tolist()}")
            print(f"📊 Sample data:\n{df.head(3)}")
            print(f"📊 Unique exchanges: {df['exchange'].unique().tolist() if 'exchange' in df.columns else 'No exchange column'}")
            
            # Try to find the symbol column (could be 'ticker', 'symbol', 'code', etc.)
            symbol_col = None
            for col in ['ticker', 'symbol', 'code', 'organCode']:
                if col in df.columns:
                    symbol_col = col
                    print(f"✅ Sử dụng column '{symbol_col}' cho mã CP")
                    break
            
            if symbol_col is None:
                print(f"❌ Không tìm thấy column symbol trong {df.columns.tolist()}")
                return None
            
            # Check exchange column
            if 'exchange' not in df.columns:
                print(f"❌ Không tìm thấy column 'exchange' trong {df.columns.tolist()}")
                return None
            
            result = {}
            # Map exchange names (API might use 'HSX' instead of 'HOSE')
            exchange_mapping = {
                'HOSE': ['HOSE', 'HSX'],
                'HNX': ['HNX'],
                'UPCOM': ['UPCOM', 'UPC']
            }
            
            for exchange_code in ['HOSE', 'HNX', 'UPCOM']:
                # Try all possible names for this exchange
                all_symbols = []
                for possible_name in exchange_mapping[exchange_code]:
                    exchange_df = df[df['exchange'] == possible_name]
                    if len(exchange_df) > 0:
                        all_symbols.extend(exchange_df[symbol_col].tolist())
                
                if all_symbols:
                    print(f"✅ {exchange_code}: {len(all_symbols)} mã - First 10: {all_symbols[:10]}")
                    result[exchange_code] = all_symbols
                else:
                    print(f"⚠️ {exchange_code}: 0 mã")
                    result[exchange_code] = []
            
            return result
            
        except Exception as e:
            print(f"❌ Lỗi lấy symbols by exchange dict: {e}")
            import traceback
            traceback.print_exc()
            return None


# Singleton instance will be created in app.py
# data_loader = StockDataLoader(source="VCI", use_premium=True)
