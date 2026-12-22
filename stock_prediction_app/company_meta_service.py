"""
Company Meta Service - Metadata & symbol/article matching, shared across app.py
routes and engines/ modules.

Relocated (not rewritten) from app.py, which previously defined this logic
inline (module-level) plus TWO nested near-duplicates inside route handlers
(_symbol_match, _symbol_match_fast). app.py now imports from here; all three
call sites delegate to match_symbol() instead of keeping separate copies.

This module has no Flask dependency so it is safely importable from engines/
(which cannot import app.py directly without a circular import).
"""

import re
import threading
import time
import unicodedata
from datetime import datetime

# Import Company để lấy metadata công ty - ưu tiên vnstock_data (premium)
VNSTOCK_COMPANY_AVAILABLE = False
try:
    from vnstock_data import Company
    VNSTOCK_COMPANY_AVAILABLE = True
    print("✅ [company_meta_service] vnstock_data Company đã sẵn sàng")
except (ImportError, SystemExit, Exception):
    try:
        from vnstock import Company
        VNSTOCK_COMPANY_AVAILABLE = True
        print("✅ [company_meta_service] vnstock Company đã sẵn sàng")
    except (ImportError, SystemExit, Exception):
        print("⚠️ [company_meta_service] vnstock Company không khả dụng, sector/industry sẽ dùng fallback tĩnh")


_company_meta_lock = threading.Lock()
_company_meta_cache: dict = {}

# Some tickers are common abbreviations/words (easy to false-match in Vietnamese news).
_AMBIGUOUS_TICKERS = {"HCM", "VND", "GAS", "POW"}


def _normalize_text_for_match(value: str) -> str:
    """Normalize Vietnamese text for fuzzy matching (casefold + strip accents + collapse spaces)."""
    try:
        s = str(value or "")
    except Exception:
        s = ""
    s = s.strip().lower()
    if not s:
        return ""
    try:
        s = unicodedata.normalize("NFD", s)
        s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    except Exception:
        pass
    for ch in "\t\r\n./,;:()[]{}\"'“”‘’|+*?!@#$%^&=<>~`":
        s = s.replace(ch, " ")
    s = " ".join(s.split())
    return s


def _normalize_industry_label(raw: str) -> str:
    s = _normalize_text_for_match(raw)
    if not s:
        return ""
    if "ngan hang" in s or "bank" in s:
        return "Ngân hàng"
    if "chung khoan" in s or "ctck" in s or "securities" in s:
        return "Chứng khoán"
    if "bat dong san" in s or "bds" in s or "real estate" in s:
        return "Bất động sản"
    if "thep" in s or "steel" in s:
        return "Thép"
    if "dau" in s or "khi" in s or "oil" in s or "gas" in s:
        return "Dầu khí"
    if "cong nghe" in s or "software" in s or "it" in s or "phan mem" in s:
        return "Công nghệ"
    if "ban le" in s or "retail" in s:
        return "Bán lẻ"
    if "dien" in s or "nang luong" in s or "power" in s or "energy" in s:
        return "Điện - Năng lượng"
    if "vi mo" in s or "macro" in s:
        return "Vĩ mô"
    if "thi truong chung" in s or "thi truong" == s:
        return "Thị trường chung"
    return raw.strip()


def _fallback_industry_by_symbol(symbol: str) -> str:
    symbol = (symbol or "").upper().strip()
    if not symbol:
        return ""
    banks = {"VCB", "BID", "CTG", "TCB", "MBB", "ACB", "VPB", "HDB", "STB", "TPB", "VIB", "LPB", "MSB", "OCB", "EIB", "SHB"}
    real_estate = {"VIC", "VHM", "VRE", "NVL", "KDH", "DXG", "NLG", "HDG", "DIG", "PDR"}
    steel = {"HPG", "HSG", "NKG", "TLH"}
    securities = {"SSI", "VND", "HCM", "VCI", "SHS", "VIX"}
    tech = {"FPT", "CMG", "VGI"}
    # Dầu khí tách riêng khỏi Điện - Năng lượng để khớp SECTOR_LIST (trước đây nhóm Dầu khí luôn rỗng).
    oil_gas = {"GAS", "PLX", "PVD", "PVS", "BSR"}
    energy = {"POW", "PC1", "GEX", "REE"}
    retail = {"MWG", "PNJ", "FRT", "DGW"}
    if symbol in banks:
        return "Ngân hàng"
    if symbol in real_estate:
        return "Bất động sản"
    if symbol in steel:
        return "Thép"
    if symbol in securities:
        return "Chứng khoán"
    if symbol in tech:
        return "Công nghệ"
    if symbol in oil_gas:
        return "Dầu khí"
    if symbol in energy:
        return "Điện - Năng lượng"
    if symbol in retail:
        return "Bán lẻ"
    return ""


def _ticker_context_is_likely_stock(symbol: str, text_upper: str, text_norm: str) -> bool:
    """Heuristic guard to reduce false positives for ambiguous tickers."""
    sym = (symbol or "").upper().strip()
    if not sym:
        return False

    stock_ctx = (
        "co phieu", "chung khoan", "ctck", "ma ", "ma:",
        "hose", "hsx", "hnx", "upcom", "vnindex", "vn index",
    )

    if sym == "HCM":
        if re.search(r"\bTP\.?\s*HCM\b", text_upper):
            return False
        if any(k in text_norm for k in stock_ctx) or ("hsc" in text_norm):
            return True
        if re.search(r"\(\s*HCM\s*\)", text_upper):
            return True
        return False

    if sym == "VND":
        if any(k in text_norm for k in stock_ctx) or ("vndirect" in text_norm) or ("vn direct" in text_norm):
            return True
        if re.search(r"\(\s*VND\s*\)", text_upper):
            return True
        return False

    if sym == "GAS":
        if any(k in text_norm for k in stock_ctx) or ("pv gas" in text_norm) or ("pvgas" in text_norm):
            return True
        if re.search(r"\(\s*GAS\s*\)", text_upper):
            return True
        return False

    if sym == "POW":
        if any(k in text_norm for k in stock_ctx):
            return True
        if re.search(r"\(\s*POW\s*\)", text_upper):
            return True
        return False

    return True


def _get_company_meta(symbol: str) -> dict:
    """Fetch and cache company metadata for alias/industry matching.

    Returns: {symbol, name, short_name, industry, aliases, aliases_norm}
    """
    symbol = (symbol or "").upper().strip()
    if not symbol:
        return {}

    now = time.time()
    with _company_meta_lock:
        cached = _company_meta_cache.get(symbol)
        if cached:
            expires_at, payload = cached
            if expires_at > now:
                return payload

    name = ""
    short_name = ""
    industry = ""
    aliases = [symbol]

    _manual = {
        "HPG": ["Hòa Phát", "Hoa Phat", "Tập đoàn Hòa Phát", "Tap doan Hoa Phat"],
        "VPB": ["VPBank", "Viet Nam Prosperity Bank"],
        "MBB": ["MB", "MBBank", "MB Bank", "Ngân hàng Quân đội"],
        "TCB": ["Techcombank"],
        "VCB": ["Vietcombank"],
        "BID": ["BIDV"],
        "CTG": ["VietinBank"],
        "STB": ["Sacombank"],
        "ACB": ["Asia Commercial Bank"],
        "HDB": ["HDBank"],
        "VHM": ["Vinhomes"],
        "VIC": ["Vingroup"],
        "VRE": ["Vincom Retail"],
        "FPT": ["FPT"],
        "MWG": ["Thế Giới Di Động", "The Gioi Di Dong", "TGDD"],
        "PNJ": ["Phú Nhuận", "Phu Nhuan"],
        "VND": ["VNDirect", "VNDIRECT", "VN Direct"],
        "HCM": ["HSC"],
        "SSI": ["SSI"],
        "VCI": ["Vietcap", "Viet Cap"],
        "NVL": ["Novaland"],
        "KDH": ["Khang Điền", "Khang Dien"],
        "DXG": ["Đất Xanh", "Dat Xanh"],
        "NLG": ["Nam Long"],
        "VNM": ["Vinamilk"],
        "MSN": ["Masan"],
        "SAB": ["Sabeco"],
        "PLX": ["Petrolimex"],
        "GAS": ["PV Gas", "PVGAS"],
        "PVD": ["PV Drilling", "PVDrilling"],
        "PVS": ["PTSC"],
    }
    aliases.extend(_manual.get(symbol, []))

    if VNSTOCK_COMPANY_AVAILABLE:
        try:
            company = Company(source='VCI', symbol=symbol)
            df = company.overview()
            if df is not None and hasattr(df, "empty") and (not df.empty):
                row = None
                try:
                    row = df.iloc[0].to_dict()
                except Exception:
                    row = None
                if isinstance(row, dict):
                    for k in (
                        "company_name", "companyName", "organName", "name", "short_name", "shortName", "brand_name", "brandName",
                        "company_name_vn", "organ_name", "name_vn",
                    ):
                        v = row.get(k)
                        if isinstance(v, str) and v.strip():
                            if not name:
                                name = v.strip()
                            if ("short" in k.lower() or "brand" in k.lower()) and not short_name:
                                short_name = v.strip()
                    for k in (
                        "icbName4", "icbName3", "icbName2", "icbName1",
                        "industry", "industryName", "sector", "sectorName", "icb_name4",
                    ):
                        v = row.get(k)
                        if isinstance(v, str) and v.strip():
                            industry = v.strip()
                            break
        except Exception:
            pass

    if not industry:
        industry = _fallback_industry_by_symbol(symbol)
    industry = _normalize_industry_label(industry) if industry else ""

    if name:
        aliases.append(name)
    if short_name and short_name not in aliases:
        aliases.append(short_name)

    _short_alias_allow = {
        "MBB": {"mb"},
        "HCM": {"hsc"},
        "MWG": {"tgdd"},
    }
    aliases_norm = []
    seen = set()
    for a in aliases:
        n = _normalize_text_for_match(a)
        if not n:
            continue
        if len(n) < 4 and n != symbol.lower():
            if n not in _short_alias_allow.get(symbol, set()):
                continue
        if n in seen:
            continue
        seen.add(n)
        aliases_norm.append(n)

    payload = {
        "symbol": symbol,
        "name": name,
        "short_name": short_name,
        "industry": industry,
        "aliases": aliases,
        "aliases_norm": aliases_norm,
        "cached_at": datetime.now().isoformat(),
    }

    with _company_meta_lock:
        # 7 days TTL
        _company_meta_cache[symbol] = (now + 7 * 24 * 3600, payload)
    return payload


def match_symbol(symbol: str, article: dict) -> bool:
    """Match an article to a symbol by ticker OR company alias/name (normalized).

    Canonical implementation - previously duplicated as app.py's module-level
    _radar_symbol_match and two nested near-copies (_symbol_match,
    _symbol_match_fast) inside route handlers. Those now delegate here.
    """
    try:
        symbol = (symbol or '').upper().strip()
        if not symbol or not isinstance(article, dict):
            return False

        title = str(article.get('title') or '')
        desc = str(article.get('short_description') or article.get('summary') or '')
        content = str(article.get('content') or '')
        text_upper = f"{title}\n{desc}\n{content}".upper()

        ticker_hit = bool(re.search(rf"\b{re.escape(symbol)}\b", text_upper))
        text_norm = ""
        if ticker_hit and (symbol not in _AMBIGUOUS_TICKERS):
            return True

        if ticker_hit and (symbol in _AMBIGUOUS_TICKERS):
            text_norm = _normalize_text_for_match(f"{title} {desc} {content}")
            if _ticker_context_is_likely_stock(symbol, text_upper, text_norm):
                return True

        meta = _get_company_meta(symbol)
        aliases_norm = list(meta.get('aliases_norm') or [])
        if not aliases_norm:
            return False

        if not text_norm:
            text_norm = _normalize_text_for_match(f"{title} {desc} {content}")
        if not text_norm:
            return False

        padded = f" {text_norm} "
        sym_norm = symbol.lower()
        for a in aliases_norm:
            if not a or a == sym_norm:
                continue
            if ' ' in a:
                if a in text_norm:
                    return True
            else:
                if f" {a} " in padded:
                    return True
        return False
    except Exception:
        return False
