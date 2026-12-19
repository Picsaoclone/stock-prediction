"""
Fundamental Analysis Module
Phân tích cơ bản doanh nghiệp: P/E, EPS, ROE, ROA, P/B, Debt Ratio
Sử dụng vnstock Finance API (KBS source)
"""

import pandas as pd
import numpy as np
import time
from datetime import datetime, timedelta
from typing import Dict, Optional, List
import os
from scoring.private_weights import get_weights as _private_weights

_FW = _private_weights('fundamental', ('pe', 'roe', 'roa', 'pb', 'eps', 'growth'))

try:
    from tenacity import RetryError
except Exception:  # pragma: no cover
    RetryError = None

try:
    import requests
    _RequestsConnectionError = requests.exceptions.ConnectionError
    _RequestsTimeout = requests.exceptions.Timeout
except Exception:  # pragma: no cover
    _RequestsConnectionError = None
    _RequestsTimeout = None

# Import Finance từ vnstock
FINANCE_AVAILABLE = False
try:
    from vnstock_data import Finance as FinancePremium
    Finance = FinancePremium
    FINANCE_AVAILABLE = True
    print("[OK] vnstock_data Finance ready for Fundamental Analysis")
except (ImportError, SystemExit, Exception):
    try:
        from vnstock import Finance
        FINANCE_AVAILABLE = True
        print("[OK] vnstock Finance ready for Fundamental Analysis")
    except (ImportError, SystemExit, Exception) as e:
        print(f"[WARN] vnstock Finance not available: {e}")


class FundamentalAnalyzer:
    """
    Phân tích cơ bản (Fundamental Analysis)
    
    Chỉ số phân tích:
    - P/E (Price/Earnings): Định giá so với lợi nhuận
    - EPS (Earnings Per Share): Lợi nhuận trên mỗi cổ phiếu
    - ROE (Return on Equity): Hiệu suất vốn chủ sở hữu
    - ROA (Return on Assets): Hiệu suất tổng tài sản
    - P/B (Price/Book): Định giá so với giá trị sổ sách
    - Debt/Equity: Tỷ lệ nợ trên vốn chủ sở hữu
    
    Scoring: -100 (rất xấu) đến +100 (rất tốt)
    """
    
    # Benchmark cho từng ngành (trung bình ngành)
    INDUSTRY_BENCHMARKS = {
        'bank': {'pe': 10, 'pb': 1.5, 'roe': 18, 'roa': 1.5},
        'real_estate': {'pe': 12, 'pb': 1.8, 'roe': 15, 'roa': 5},
        'tech': {'pe': 18, 'pb': 4.0, 'roe': 20, 'roa': 10},
        'consumer': {'pe': 15, 'pb': 3.0, 'roe': 18, 'roa': 8},
        'steel': {'pe': 8, 'pb': 1.2, 'roe': 12, 'roa': 6},
        'energy': {'pe': 10, 'pb': 1.5, 'roe': 15, 'roa': 7},
        'securities': {'pe': 10, 'pb': 1.8, 'roe': 15, 'roa': 5},
        'default': {'pe': 12, 'pb': 2.0, 'roe': 15, 'roa': 7}
    }
    
    # Map symbol -> industry
    SYMBOL_INDUSTRY = {
        # Ngân hàng
        'VCB': 'bank', 'BID': 'bank', 'CTG': 'bank', 'TCB': 'bank',
        'MBB': 'bank', 'ACB': 'bank', 'VPB': 'bank', 'HDB': 'bank',
        'STB': 'bank', 'TPB': 'bank', 'VIB': 'bank', 'LPB': 'bank',
        'MSB': 'bank', 'OCB': 'bank', 'EIB': 'bank', 'SHB': 'bank',
        # Bất động sản
        'VIC': 'real_estate', 'VHM': 'real_estate', 'VRE': 'real_estate',
        'NVL': 'real_estate', 'KDH': 'real_estate', 'DXG': 'real_estate',
        'NLG': 'real_estate', 'HDG': 'real_estate', 'DIG': 'real_estate',
        # Công nghệ
        'FPT': 'tech', 'CMG': 'tech', 'VGI': 'tech',
        # Tiêu dùng
        'VNM': 'consumer', 'MSN': 'consumer', 'SAB': 'consumer',
        'MWG': 'consumer', 'PNJ': 'consumer', 'DGW': 'consumer',
        # Thép
        'HPG': 'steel', 'HSG': 'steel', 'NKG': 'steel',
        # Năng lượng
        'GAS': 'energy', 'PLX': 'energy', 'PVD': 'energy',
        'PVS': 'energy', 'POW': 'energy',
        # Chứng khoán
        'SSI': 'securities', 'VND': 'securities', 'HCM': 'securities',
        'VCI': 'securities', 'SHS': 'securities',
    }
    
    def __init__(self, source: str = "KBS"):
        self.source = source
        self._cache = {}
        self._cache_duration = 3600  # 1 giờ cache (dữ liệu fundamental thay đổi chậm)

    def _sources_to_try(self) -> List[str]:
        # TCBS deprecated; prefer VCI.
        # Mặc định KHÔNG fallback sang KBS để tránh timeout/log spam.
        primary = (self.source or "VCI").upper()
        allow_kbs_fallback = str(os.environ.get('ALLOW_KBS_FALLBACK', '')).strip().lower() in {'1', 'true', 'yes'}
        candidates = [primary]
        if allow_kbs_fallback and 'KBS' not in candidates:
            candidates.append('KBS')
        return candidates

    def _is_transient_fetch_error(self, e: Exception) -> bool:
        if RetryError is not None and isinstance(e, RetryError):
            return True
        if _RequestsConnectionError is not None and isinstance(e, _RequestsConnectionError):
            return True
        if _RequestsTimeout is not None and isinstance(e, _RequestsTimeout):
            return True
        if isinstance(e, (ConnectionError, TimeoutError)):
            return True
        name = type(e).__name__.lower()
        return any(x in name for x in ["connection", "timeout", "temporar", "tls", "ssl", "reset"]) 
    
    def _get_financial_ratios(self, symbol: str) -> Optional[Dict]:
        """
        Lấy các chỉ số tài chính từ vnstock API
        
        Returns:
            Dict với các chỉ số P/E, EPS, ROE, ROA, P/B, etc.
        """
        if not FINANCE_AVAILABLE:
            return None
        
        # Check cache
        cache_key = f"ratios_{symbol}_{datetime.now().strftime('%Y%m%d')}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        
        last_error: Optional[Exception] = None

        for src in self._sources_to_try():
            try:
                finance = Finance(source=src, symbol=symbol.upper())

                def _to_float(v):
                    try:
                        if v is None or (isinstance(v, float) and pd.isna(v)):
                            return None
                        if isinstance(v, str) and not v.strip():
                            return None
                        return float(v)
                    except Exception:
                        return None

                # Try quarter first, then year (some sources/symbols don't have one of them)
                for period in ("quarter", "year"):
                    ratio_df = finance.ratio(period=period)

                    if ratio_df is None or len(ratio_df) == 0:
                        continue

                    ratios = {}

                    # Format A (KBS): item-based rows with period columns
                    if ("item_id" in ratio_df.columns) or ("item" in ratio_df.columns):
                        period_cols = [
                            col
                            for col in ratio_df.columns
                            if col not in ["item", "item_en", "item_id", "unit", "levels", "row_number"]
                        ]
                        if not period_cols:
                            continue

                        latest_col = period_cols[0]  # First period column = most recent
                        item_col = "item_id" if "item_id" in ratio_df.columns else "item"

                        for _, row in ratio_df.iterrows():
                            item_id = str(row.get(item_col, "")).lower().strip()
                            item_name = str(row.get("item", "")).lower().strip()

                            value = _to_float(row.get(latest_col))
                            if value is None:
                                continue

                            if any(x in item_id for x in ["pe", "p/e"]) or "pe" in item_name or "p/e" in item_name:
                                if "trailing" not in item_id and ratios.get("pe") is None:
                                    ratios["pe"] = value
                            elif any(x in item_id for x in ["pb", "p/b"]) or "p/b" in item_name:
                                ratios["pb"] = value
                            elif "roe" in item_id or "roe" in item_name:
                                ratios["roe"] = value
                            elif "roa" in item_id or "roa" in item_name:
                                ratios["roa"] = value
                            elif "eps" in item_id or "eps" in item_name:
                                ratios["eps"] = value
                            elif "beta" in item_id or "beta" in item_name:
                                ratios["beta"] = value
                            elif any(x in item_id for x in ["debt", "nợ"]) or any(
                                x in item_name for x in ["debt", "nợ"]
                            ):
                                if "equity" in item_id or "vốn" in item_name:
                                    ratios["debt_equity"] = value

                        if ratios:
                            ratios["latest_period"] = str(latest_col)

                    # Format B (VCI): row-based wide table (each row = period, columns = ratios)
                    else:
                        row0 = ratio_df.iloc[0].to_dict()
                        ratios["pe"] = _to_float(row0.get("P/E"))
                        ratios["pb"] = _to_float(row0.get("P/B"))
                        ratios["roe"] = _to_float(row0.get("ROE (%)"))
                        ratios["roa"] = _to_float(row0.get("ROA (%)"))
                        ratios["debt_equity"] = _to_float(row0.get("Debt/Equity") or row0.get("Debt to Equity"))
                        ratios["latest_period"] = str(
                            row0.get("report_period")
                            or row0.get("Ratio Year Id")
                            or row0.get("Ratio TTM Id")
                            or ""
                        )
                        # drop keys with None values (except metadata)
                        ratios = {k: v for k, v in ratios.items() if v is not None or k in ("latest_period",)}

                    if ratios and any(k in ratios for k in ("pe", "pb", "roe", "roa")):
                        ratios["source"] = src
                        self._cache[cache_key] = ratios
                        print(
                            f"[OK] Fundamental data for {symbol} ({src}): "
                            f"PE={ratios.get('pe','N/A')}, ROE={ratios.get('roe','N/A')}%, PB={ratios.get('pb','N/A')}"
                        )
                        return ratios

                last_error = None

            except Exception as e:
                last_error = e
                # Transient network/retry failures are common; keep log short and try another source.
                if self._is_transient_fetch_error(e):
                    print(f"[WARN] Fundamental ratios fetch failed for {symbol} via {src} ({type(e).__name__}); trying another source...")
                    time.sleep(0.2)
                    continue
                else:
                    print(f"[WARN] Fundamental ratios error for {symbol} via {src}: {type(e).__name__}: {str(e)[:180]}")
                    continue

        if last_error is not None and not self._is_transient_fetch_error(last_error):
            print(f"[WARN] Fundamental ratios unavailable for {symbol}: {type(last_error).__name__}: {str(last_error)[:180]}")
        else:
            print(f"[WARN] Fundamental ratios unavailable for {symbol} (connection/retry failure)")
        return None
    
    def _get_income_growth(self, symbol: str) -> Optional[Dict]:
        """Lấy tăng trưởng doanh thu & lợi nhuận"""
        if not FINANCE_AVAILABLE:
            return None

        last_error: Optional[Exception] = None
        for src in self._sources_to_try():
            try:
                finance = Finance(source=src, symbol=symbol.upper())
                income_df = finance.income_statement(period="quarter")

                if income_df is None or len(income_df) == 0:
                    last_error = None
                    continue

                if ("item_id" not in income_df.columns) and ("item" not in income_df.columns):
                    # Unknown format (e.g., row-based table) -> skip quietly
                    last_error = None
                    continue

                period_cols = [
                    col
                    for col in income_df.columns
                    if col not in ["item", "item_en", "item_id", "unit", "levels", "row_number"]
                ]

                if len(period_cols) < 2:
                    last_error = None
                    continue

                latest = period_cols[0]
                previous = period_cols[1]

                growth = {}
                item_col = "item_id" if "item_id" in income_df.columns else "item"

                for _, row in income_df.iterrows():
                    item_id = str(row.get(item_col, "")).lower().strip()
                    item_name = str(row.get("item", "")).lower().strip()

                    try:
                        current_val = float(row[latest]) if pd.notna(row[latest]) else None
                        prev_val = float(row[previous]) if pd.notna(row[previous]) else None
                    except (ValueError, TypeError):
                        continue

                    if current_val is None or prev_val is None or prev_val == 0:
                        continue

                    change_pct = ((current_val - prev_val) / abs(prev_val)) * 100

                    if any(x in item_id for x in ["revenue", "doanh_thu"]) or "doanh thu" in item_name:
                        if "net" not in item_id and growth.get("revenue_growth") is None:
                            growth["revenue_growth"] = round(change_pct, 1)
                            growth["revenue_latest"] = current_val

                    elif any(x in item_id for x in ["net_profit", "loi_nhuan_sau_thue"]) or "lợi nhuận sau thuế" in item_name:
                        if growth.get("profit_growth") is None:
                            growth["profit_growth"] = round(change_pct, 1)
                            growth["profit_latest"] = current_val

                return growth if growth else None

            except Exception as e:
                last_error = e
                if self._is_transient_fetch_error(e):
                    print(f"[WARN] Income growth fetch failed for {symbol} via {src} ({type(e).__name__}); skipping...")
                    time.sleep(0.2)
                    continue
                else:
                    print(f"[WARN] Income growth error for {symbol} via {src}: {type(e).__name__}: {str(e)[:180]}")
                    continue

        if last_error is not None and not self._is_transient_fetch_error(last_error):
            print(f"[WARN] Income growth unavailable for {symbol}: {type(last_error).__name__}: {str(last_error)[:180]}")
        return None
    
    def analyze(self, symbol: str, current_price: float = None) -> Optional[Dict]:
        """
        Phân tích cơ bản toàn diện cho mã cổ phiếu
        
        Args:
            symbol: Mã cổ phiếu
            current_price: Giá hiện tại
            
        Returns:
            Dict với fundamental analysis results
        """
        symbol = symbol.upper()
        
        # Check cache
        cache_key = f"fundamental_{symbol}_{datetime.now().strftime('%Y%m%d%H')}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        
        # Get financial ratios
        ratios = self._get_financial_ratios(symbol)
        
        if ratios is None:
            return self._fallback_analysis(symbol)
        
        # Get industry benchmark
        industry = self.SYMBOL_INDUSTRY.get(symbol, 'default')
        benchmark = self.INDUSTRY_BENCHMARKS.get(industry, self.INDUSTRY_BENCHMARKS['default'])
        
        # Get growth data (optional, don't fail if unavailable)
        growth = None
        try:
            growth = self._get_income_growth(symbol)
        except:
            pass
        
        # === SCORING ===
        score = 0
        max_score = 0
        details = []
        
        # 1. P/E Analysis (trọng số: cấu hình riêng)
        pe = ratios.get('pe')
        if pe is not None and pe > 0:
            pe_benchmark = benchmark['pe']
            if pe < pe_benchmark * 0.7:
                pe_score = 2  # Rẻ hơn nhiều so với ngành
                details.append(f"P/E = {pe:.1f} (thấp hơn TB ngành {pe_benchmark}): Định giá hấp dẫn")
            elif pe < pe_benchmark:
                pe_score = 1
                details.append(f"P/E = {pe:.1f} (dưới TB ngành {pe_benchmark}): Giá hợp lý")
            elif pe < pe_benchmark * 1.3:
                pe_score = 0
                details.append(f"P/E = {pe:.1f} (gần TB ngành {pe_benchmark}): Định giá trung bình")
            elif pe < pe_benchmark * 2:
                pe_score = -1
                details.append(f"P/E = {pe:.1f} (cao hơn TB ngành {pe_benchmark}): Hơi đắt")
            else:
                pe_score = -2
                details.append(f"P/E = {pe:.1f} (cao hơn nhiều TB ngành {pe_benchmark}): Đắt")
            score += pe_score * _FW['pe']
            max_score += 2 * _FW['pe']
        
        # 2. ROE Analysis (trọng số: cấu hình riêng)
        roe = ratios.get('roe')
        if roe is not None:
            roe_benchmark = benchmark['roe']
            if roe > roe_benchmark * 1.3:
                roe_score = 2
                details.append(f"ROE = {roe:.1f}% (vượt TB ngành {roe_benchmark}%): Rất hiệu quả")
            elif roe > roe_benchmark:
                roe_score = 1
                details.append(f"ROE = {roe:.1f}% (trên TB ngành {roe_benchmark}%): Tốt")
            elif roe > roe_benchmark * 0.7:
                roe_score = 0
                details.append(f"ROE = {roe:.1f}% (gần TB ngành {roe_benchmark}%): Trung bình")
            elif roe > 0:
                roe_score = -1
                details.append(f"ROE = {roe:.1f}% (dưới TB ngành {roe_benchmark}%): Yếu")
            else:
                roe_score = -2
                details.append(f"ROE = {roe:.1f}% (âm): Hiệu suất kém")
            score += roe_score * _FW['roe']
            max_score += 2 * _FW['roe']
        
        # 3. ROA Analysis (trọng số: cấu hình riêng)
        roa = ratios.get('roa')
        if roa is not None:
            roa_benchmark = benchmark['roa']
            if roa > roa_benchmark * 1.3:
                roa_score = 2
                details.append(f"ROA = {roa:.1f}%: Sử dụng tài sản hiệu quả")
            elif roa > roa_benchmark:
                roa_score = 1
            elif roa > roa_benchmark * 0.5:
                roa_score = 0
            elif roa > 0:
                roa_score = -1
            else:
                roa_score = -2
                details.append(f"ROA = {roa:.1f}%: Sử dụng tài sản kém")
            score += roa_score * _FW['roa']
            max_score += 2 * _FW['roa']
        
        # 4. P/B Analysis (trọng số: cấu hình riêng)
        pb = ratios.get('pb')
        if pb is not None and pb > 0:
            pb_benchmark = benchmark['pb']
            if pb < pb_benchmark * 0.6:
                pb_score = 2
                details.append(f"P/B = {pb:.2f} (rất thấp): Có thể bị định giá thấp")
            elif pb < pb_benchmark:
                pb_score = 1
                details.append(f"P/B = {pb:.2f}: Giá hợp lý so với giá trị sổ sách")
            elif pb < pb_benchmark * 1.5:
                pb_score = 0
            elif pb < pb_benchmark * 2:
                pb_score = -1
            else:
                pb_score = -2
                details.append(f"P/B = {pb:.2f} (cao): Premium cao so với giá trị sổ sách")
            score += pb_score * _FW['pb']
            max_score += 2 * _FW['pb']
        
        # 5. EPS Analysis (trọng số: cấu hình riêng)
        eps = ratios.get('eps')
        if eps is not None:
            if eps > 5000:
                eps_score = 2
                details.append(f"EPS = {eps:,.0f}: Lợi nhuận trên CP cao")
            elif eps > 2000:
                eps_score = 1
                details.append(f"EPS = {eps:,.0f}: Lợi nhuận khá")
            elif eps > 0:
                eps_score = 0
                details.append(f"EPS = {eps:,.0f}: Lợi nhuận trung bình")
            else:
                eps_score = -2
                details.append(f"EPS = {eps:,.0f}: Thua lỗ")
            score += eps_score * _FW['eps']
            max_score += 2 * _FW['eps']
        
        # 6. Growth Analysis (trọng số: cấu hình riêng)
        if growth:
            revenue_growth = growth.get('revenue_growth')
            profit_growth = growth.get('profit_growth')
            
            if profit_growth is not None:
                if profit_growth > 30:
                    growth_score = 2
                    details.append(f"Tăng trưởng LN: {profit_growth:.1f}%: Tăng mạnh")
                elif profit_growth > 10:
                    growth_score = 1
                    details.append(f"Tăng trưởng LN: {profit_growth:.1f}%: Tăng trưởng tốt")
                elif profit_growth > -10:
                    growth_score = 0
                    details.append(f"Tăng trưởng LN: {profit_growth:.1f}%: Ổn định")
                elif profit_growth > -30:
                    growth_score = -1
                    details.append(f"Tăng trưởng LN: {profit_growth:.1f}%: Suy giảm")
                else:
                    growth_score = -2
                    details.append(f"Tăng trưởng LN: {profit_growth:.1f}%: Suy giảm mạnh")
                score += growth_score * _FW['growth']
                max_score += 2 * _FW['growth']
        
        # === CALCULATE FINAL SCORE ===
        if max_score > 0:
            normalized_score = (score / max_score) * 100
        else:
            normalized_score = 0
        
        # Determine signal
        if normalized_score >= 50:
            signal = "MUA MẠNH"
            label = "RẤT TỐT"
        elif normalized_score >= 20:
            signal = "MUA"
            label = "TỐT"
        elif normalized_score >= -20:
            signal = "GIỮ"
            label = "TRUNG BÌNH"
        elif normalized_score >= -50:
            signal = "BÁN"
            label = "YẾU"
        else:
            signal = "BÁN MẠNH"
            label = "RẤT YẾU"
        
        result = {
            'fundamental_score': round(normalized_score, 1),
            'fundamental_signal': signal,
            'fundamental_label': label,
            'industry': industry,
            'ratios': {
                'pe': ratios.get('pe'),
                'pb': ratios.get('pb'),
                'roe': ratios.get('roe'),
                'roa': ratios.get('roa'),
                'eps': ratios.get('eps'),
                'beta': ratios.get('beta'),
                'debt_equity': ratios.get('debt_equity'),
            },
            'growth': growth or {},
            'details': details,
            'benchmark': benchmark,
            'period': ratios.get('latest_period', 'N/A'),
            'analyzed_at': datetime.now().isoformat()
        }
        
        # Cache
        self._cache[cache_key] = result
        
        return result
    
    def _fallback_analysis(self, symbol: str) -> Dict:
        """Fallback khi không có dữ liệu tài chính"""
        return {
            'fundamental_score': 0,
            'fundamental_signal': 'KHÔNG CÓ DỮ LIỆU',
            'fundamental_label': 'N/A',
            'industry': self.SYMBOL_INDUSTRY.get(symbol, 'default'),
            'ratios': {},
            'growth': {},
            'details': ['Không thể lấy dữ liệu tài chính từ API'],
            'benchmark': self.INDUSTRY_BENCHMARKS.get(
                self.SYMBOL_INDUSTRY.get(symbol, 'default'), 
                self.INDUSTRY_BENCHMARKS['default']
            ),
            'period': 'N/A',
            'analyzed_at': datetime.now().isoformat()
        }


# Singleton instance
fundamental_analyzer = FundamentalAnalyzer(source="VCI")
