"""Lightweight validator for News matching (ticker/alias + industry fallback).

This script intentionally avoids any price history / VCI calls that can hang.

Usage:
  python stock_prediction_app/validate_news_matching.py
  python stock_prediction_app/validate_news_matching.py --symbols HPG,MBB,HCM,VND,VHM
  python stock_prediction_app/validate_news_matching.py --hours 168
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
import sys
from datetime import datetime

from vnstock_news_service import fetch_latest_rss


@contextlib.contextmanager
def _suppress_output():
    old_out, old_err = sys.stdout, sys.stderr
    try:
        sys.stdout = io.StringIO()
        sys.stderr = io.StringIO()
        yield
    finally:
        sys.stdout, sys.stderr = old_out, old_err


with _suppress_output():
    # Import helpers from app without noisy startup prints.
    import app as stock_app  # type: ignore


def _symbol_match(symbol: str, article: dict) -> bool:
    try:
        sym = (symbol or "").upper().strip()
        if not sym or not isinstance(article, dict):
            return False

        title = str(article.get("title") or "")
        desc = str(article.get("short_description") or article.get("summary") or "")
        content = str(article.get("content") or "")
        text_upper = f"{title}\n{desc}\n{content}".upper()

        ticker_hit = bool(re.search(rf"\b{re.escape(sym)}\b", text_upper))
        text_norm = ""
        if ticker_hit:
            if sym not in getattr(stock_app, "_AMBIGUOUS_TICKERS", set()):
                return True
            text_norm = stock_app._normalize_text_for_match(f"{title} {desc} {content}")
            if stock_app._ticker_context_is_likely_stock(sym, text_upper, text_norm):
                return True

        meta = stock_app._get_company_meta(sym)
        aliases_norm = list(meta.get("aliases_norm") or [])
        if not aliases_norm:
            return False

        if not text_norm:
            text_norm = stock_app._normalize_text_for_match(f"{title} {desc} {content}")
        if not text_norm:
            return False
        padded = f" {text_norm} "
        sym_norm = sym.lower()

        for a in aliases_norm:
            if not a or a == sym_norm:
                continue
            if " " in a:
                if a in text_norm:
                    return True
            else:
                if f" {a} " in padded:
                    return True
        return False
    except Exception:
        return False


def _guess_article_industry(article: dict) -> str:
    try:
        raw = article.get("industry") or article.get("ai_industry") or ""
        raw = str(raw or "").strip()
    except Exception:
        raw = ""

    if raw:
        return stock_app._normalize_industry_label(raw)

    try:
        t = str(article.get("title") or "")
        d = str(article.get("short_description") or article.get("summary") or "")
        c = str(article.get("content") or "")
        txt = stock_app._normalize_text_for_match(f"{t} {d} {c}")
    except Exception:
        txt = ""

    if not txt:
        return ""

    if any(k in txt for k in ("ngan hang", "bank", "lai suat", "tin dung")):
        return "Ngân hàng"
    if any(k in txt for k in ("chung khoan", "ctck", "moi gioi", "margin")):
        return "Chứng khoán"
    if any(k in txt for k in ("bat dong san", "bds", "can ho", "du an")):
        return "Bất động sản"
    if any(k in txt for k in ("thep", "steel", "ton", "hoa phat", "hoa sen")):
        return "Thép"
    if any(k in txt for k in ("dau", "khi", "oil", "gas", "xang")):
        return "Dầu khí"
    if any(k in txt for k in ("nang luong", "dien", "power", "energy")):
        return "Điện - Năng lượng"
    if any(k in txt for k in ("ban le", "retail")):
        return "Bán lẻ"
    if any(k in txt for k in ("cong nghe", "phan mem", "software", "it")):
        return "Công nghệ"
    return ""


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--symbols", default="HPG,MBB,HCM,VND,VCB,VHM,FPT", help="Comma-separated tickers")
    p.add_argument("--hours", type=int, default=168, help="Max age hours for RSS")
    p.add_argument("--max", type=int, default=120, help="Max total articles")
    args = p.parse_args()

    symbols = [s.strip().upper() for s in str(args.symbols).split(",") if s.strip()]

    sites = [
        "vnexpress",
        "vietstock",
        "vneconomy",
        "dantri",
        "vietnamnet",
        "nguoiquansat",
        "cafebiz",
        "znews",
        "24h",
        "tuoitre",
        "thanhnien",
        "nld",
        "plo",
        "nhandan",
        "tienphong",
        "thoibaotaichinhvietnam",
        "petrotimes",
    ]

    res = fetch_latest_rss(
        sites=sites,
        limit_per_site=6,
        max_total=int(args.max),
        stock_only=True,
        max_age_hours=int(args.hours),
        include_macro=True,
    )

    articles = list(res.articles or [])
    print(f"News available: {bool(res.available)} | message: {res.message}")
    print(f"Articles fetched: {len(articles)} | cutoff: {args.hours}h | time: {datetime.now().isoformat(timespec='seconds')}")
    print("-")

    for sym in symbols:
        meta = stock_app._get_company_meta(sym) or {}
        sym_ind = str(meta.get("industry") or "").strip()

        direct = [a for a in articles if isinstance(a, dict) and _symbol_match(sym, a)]
        industry = []
        if sym_ind and not direct:
            for a in articles:
                if not isinstance(a, dict):
                    continue
                ai = _guess_article_industry(a)
                if ai and ai == sym_ind:
                    industry.append(a)

        print(f"{sym}: industry='{sym_ind}' | direct={len(direct)} | industry={len(industry)} | aliases={len(meta.get('aliases_norm') or [])}")
        sample = (direct or industry)[:3]
        for a in sample:
            title = str(a.get("title") or "")[:140]
            src = str(a.get("source") or "")[:18]
            ind = str(a.get("industry") or a.get("ai_industry") or "")[:18]
            print(f"  - {title} ({src}) [{ind}]")
        print("-")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
