"""
fetch_vn_stocks_daily.py
========================
Tải dữ liệu OHLCV daily toàn bộ cổ phiếu niêm yết Việt Nam (2019-2026).
Dùng vnstock (free) + VCI source — không phụ thuộc hệ thống chính.

Output:
  data/daily/<SYMBOL>.csv        — mỗi symbol 1 file
  data/daily_all.parquet         — gộp toàn bộ
  data/fetch_summary.csv         — thống kê lấy được / lỗi

Cách chạy:
  python fetch_vn_stocks_daily.py
  python fetch_vn_stocks_daily.py --workers 8 --source VCI
  python fetch_vn_stocks_daily.py --resume          # bỏ qua symbol đã có file
"""

import os, sys, time, argparse, traceback
from datetime import datetime, date
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

# ── CONFIG ───────────────────────────────────────────────────────────────────
START_DATE   = "2019-01-01"
END_DATE     = date.today().strftime("%Y-%m-%d")
SOURCE       = "VCI"          # VCI nhanh ~1s/symbol, KBS ~6s/symbol
FALLBACK     = "KBS"          # fallback nếu VCI fail
MAX_WORKERS  = 6              # thread pool size (tăng lên 10 nếu mạng tốt)
SLEEP_ON_ERR = 2.0            # giây chờ sau lỗi trước khi retry
RETRY_TIMES  = 2              # số lần retry mỗi symbol
OUT_DIR      = Path(__file__).parent / "data" / "daily"
SUMMARY_FILE = Path(__file__).parent / "data" / "fetch_summary.csv"
MERGED_FILE  = Path(__file__).parent / "data" / "daily_all.parquet"
# ─────────────────────────────────────────────────────────────────────────────

try:
    from vnstock import Quote, Listing
    print("✅ vnstock loaded")
except ImportError:
    print("❌ Cài vnstock trước: pip install vnstock")
    sys.exit(1)


def get_all_symbols() -> list[str]:
    """Lấy toàn bộ mã niêm yết từ 3 sàn HOSE + HNX + UPCOM."""
    print("📋 Đang lấy danh sách mã chứng khoán...")
    all_syms = set()
    for src in [SOURCE, FALLBACK]:
        try:
            listing = Listing(source=src)
            df = listing.all_symbols()
            if df is not None and len(df) > 0:
                col = 'ticker' if 'ticker' in df.columns else ('symbol' if 'symbol' in df.columns else df.columns[0])
                syms = df[col].dropna().astype(str).str.strip().str.upper().tolist()
                # Lọc mã hợp lệ: 3-5 ký tự chữ/số
                syms = [s for s in syms if s.isalnum() and 2 <= len(s) <= 5]
                all_syms.update(syms)
                print(f"  [{src}] {len(syms)} mã → tổng unique: {len(all_syms)}")
                break
        except Exception as e:
            print(f"  [{src}] Lỗi: {e}")
    
    # Bổ sung manual nếu API thiếu
    extra = [
        'VCB','VHM','FPT','HPG','MSN','GAS','MBB','VIC','TCB','ACB',
        'SSI','VPB','HDB','STB','NVL','PDR','VRE','BCM','SAB','PLX',
        'BID','CTG','VNM','DHG','REE','GMD','KDH','VHC','SHB','PVS',
        'CEO','VCS','TNG','SHN','HUT','VGC','DBC','IDC'
    ]
    all_syms.update(extra)
    result = sorted(all_syms)
    print(f"✅ Tổng: {len(result)} mã sẽ được tải\n")
    return result


def fetch_one(symbol: str) -> dict:
    """Tải dữ liệu daily cho 1 symbol, retry nếu lỗi."""
    for attempt in range(RETRY_TIMES):
        for src in [SOURCE, FALLBACK]:
            try:
                q   = Quote(symbol=symbol, source=src)
                df  = q.history(start=START_DATE, end=END_DATE, interval="1D")
                if df is None or len(df) == 0:
                    continue
                # Chuẩn hoá cột
                df.columns = [c.lower() for c in df.columns]
                rename = {'time':'date','open':'open','high':'high','low':'low',
                          'close':'close','volume':'volume'}
                df = df.rename(columns={k:v for k,v in rename.items() if k in df.columns})
                df['symbol'] = symbol
                df['source'] = src
                # Giữ chỉ cột cần thiết
                keep = [c for c in ['date','open','high','low','close','volume','symbol','source'] if c in df.columns]
                df = df[keep].copy()
                df = df.dropna(subset=['close'])
                df = df.sort_values('date').reset_index(drop=True)
                return {'symbol': symbol, 'df': df, 'rows': len(df), 'source': src, 'error': None}
            except Exception as e:
                last_err = str(e)[:120]
        if attempt < RETRY_TIMES - 1:
            time.sleep(SLEEP_ON_ERR)
    return {'symbol': symbol, 'df': None, 'rows': 0, 'source': None, 'error': last_err}


def main(args):
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    symbols = get_all_symbols()

    # Resume: skip symbols đã có file
    if args.resume:
        existing = {f.stem for f in OUT_DIR.glob("*.csv")}
        before   = len(symbols)
        symbols  = [s for s in symbols if s not in existing]
        print(f"⏩ Resume mode: bỏ qua {before - len(symbols)} mã đã có, còn {len(symbols)} mã\n")

    total    = len(symbols)
    success  = 0
    failed   = 0
    summary  = []
    all_dfs  = []

    print(f"🚀 Bắt đầu tải {total} mã | workers={args.workers} | {START_DATE} → {END_DATE}")
    print(f"   Source: {SOURCE} (fallback: {FALLBACK})")
    print("─" * 65)

    t0 = time.time()

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(fetch_one, sym): sym for sym in symbols}
        done    = 0
        for future in as_completed(futures):
            sym    = futures[future]
            done  += 1
            result = future.result()

            if result['df'] is not None and result['rows'] > 0:
                success += 1
                df       = result['df']
                # Lưu CSV riêng
                out_path = OUT_DIR / f"{sym}.csv"
                df.to_csv(out_path, index=False)
                all_dfs.append(df)
                summary.append({'symbol': sym, 'rows': result['rows'],
                                 'source': result['source'], 'status': 'OK', 'error': ''})
                # Progress mỗi 50 mã
                if done % 50 == 0 or done == total:
                    elapsed = time.time() - t0
                    rate    = done / elapsed
                    eta     = (total - done) / rate if rate > 0 else 0
                    print(f"  [{done}/{total}] ✅ {sym:6s} {result['rows']:4d} rows "
                          f"| OK:{success} FAIL:{failed} "
                          f"| {rate:.1f} sym/s | ETA {eta/60:.1f}m")
                else:
                    print(f"  [{done}/{total}] ✅ {sym:6s} {result['rows']:4d} rows ({result['source']})")
            else:
                failed += 1
                summary.append({'symbol': sym, 'rows': 0, 'source': '',
                                 'status': 'FAIL', 'error': result['error']})
                print(f"  [{done}/{total}] ❌ {sym:6s} — {result['error']}")

    elapsed = time.time() - t0
    print("\n" + "═" * 65)
    print(f"✅ Hoàn thành: {success}/{total} mã ({failed} lỗi) trong {elapsed/60:.1f} phút")

    # Lưu summary
    summary_df = pd.DataFrame(summary)
    SUMMARY_FILE.parent.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(SUMMARY_FILE, index=False, encoding='utf-8-sig')
    print(f"📄 Summary: {SUMMARY_FILE}")

    # Gộp tất cả vào 1 parquet
    if all_dfs:
        print(f"🔗 Đang gộp {len(all_dfs)} DataFrames...")
        merged = pd.concat(all_dfs, ignore_index=True)
        merged.to_parquet(MERGED_FILE, index=False)
        size_mb = MERGED_FILE.stat().st_size / 1024 / 1024
        print(f"💾 Đã lưu: {MERGED_FILE} ({size_mb:.1f} MB, {len(merged):,} rows)")

    # Thống kê nhanh
    if not summary_df.empty:
        ok_df = summary_df[summary_df['status'] == 'OK']
        if not ok_df.empty:
            print(f"\n📊 Thống kê:")
            print(f"   Trung bình: {ok_df['rows'].mean():.0f} rows/mã")
            print(f"   Min: {ok_df['rows'].min()} rows ({ok_df.loc[ok_df['rows'].idxmin(), 'symbol']})")
            print(f"   Max: {ok_df['rows'].max()} rows ({ok_df.loc[ok_df['rows'].idxmax(), 'symbol']})")
            print(f"   Mã lỗi: {list(summary_df[summary_df['status']=='FAIL']['symbol'])[:20]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tải OHLCV daily toàn bộ CK Việt Nam 2019-2026")
    parser.add_argument("--workers", type=int, default=MAX_WORKERS, help="Số threads song song")
    parser.add_argument("--source",  type=str, default=SOURCE,      help="VCI hoặc KBS")
    parser.add_argument("--resume",  action="store_true",           help="Bỏ qua mã đã có CSV")
    args = parser.parse_args()
    SOURCE = args.source.upper()
    main(args)
