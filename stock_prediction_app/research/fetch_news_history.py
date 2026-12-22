"""
Download historical company headlines (title + publish time) from CafeF's public
per-symbol news list, for the point-in-time news module of the recommendation study.

    python research/fetch_news_history.py --out ../data/news_history --since 2025-03-01

Only titles, timestamps and links are stored (no article bodies). Requests are
throttled (default 1 request every 1.5 s) and existing files are skipped.
"""
from __future__ import annotations

import argparse
import csv
import html
import os
import re
import time
from datetime import datetime

import requests

URL = ("https://cafef.vn/du-lieu/Ajax/Events_RelatedNews_New.aspx?symbol={sym}&floorID=0&configID=0"
       "&PageIndex={page}&PageSize=30&Type=2")
ITEM = re.compile(r'<span class="timeTitle">\s*([0-9/: ]+)\s*</span>.*?<a[^>]*href="([^"]+)"[^>]*title="([^"]*)"',
                  re.S)
DEFAULT_SYMBOLS = "HPG,SHB,FPT,SSI,VIC,VHM,MBB,VIX,STB,MWG,VCB,VPB,CTG,MSN,HDB,LPB,DGC"


def fetch_symbol(sym: str, since: datetime, delay: float, session: requests.Session) -> list[dict]:
    rows, seen = [], set()
    for page in range(1, 400):
        r = session.get(URL.format(sym=sym, page=page), timeout=20)
        r.raise_for_status()
        items = ITEM.findall(r.text)
        if not items:
            break
        oldest = None
        for ts, href, title in items:
            dt = datetime.strptime(ts.strip(), "%d/%m/%Y %H:%M")
            oldest = dt if oldest is None else min(oldest, dt)
            key = (dt, title)
            if key in seen:
                continue
            seen.add(key)
            rows.append({"publish_time": dt.isoformat(), "title": html.unescape(title).strip(),
                         "url": "https://cafef.vn" + href.split("?")[0], "source": "cafef"})
        time.sleep(delay)
        if oldest is not None and oldest < since:
            break
    return [r for r in rows if r["publish_time"] >= since.isoformat()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--symbols", default=DEFAULT_SYMBOLS)
    ap.add_argument("--since", default="2025-03-01")
    ap.add_argument("--delay", type=float, default=1.5)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    since = datetime.fromisoformat(args.since)
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (research script; low request rate)"
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    for k, sym in enumerate(symbols, 1):
        path = os.path.join(args.out, f"{sym}.csv")
        if os.path.exists(path):
            print(f"[{k}/{len(symbols)}] {sym}: exists, skipped", flush=True)
            continue
        try:
            rows = fetch_symbol(sym, since, args.delay, session)
        except Exception as e:  # keep going; a missing file is visible in the study output
            print(f"[{k}/{len(symbols)}] {sym}: ERROR {e}", flush=True)
            continue
        rows.sort(key=lambda r: r["publish_time"])
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["publish_time", "title", "url", "source"])
            w.writeheader()
            w.writerows(rows)
        first = rows[0]["publish_time"][:10] if rows else "-"
        last = rows[-1]["publish_time"][:10] if rows else "-"
        print(f"[{k}/{len(symbols)}] {sym}: {len(rows)} headlines, {first} .. {last}", flush=True)


if __name__ == "__main__":
    main()
