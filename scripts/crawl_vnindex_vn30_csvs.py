from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Iterable

import pandas as pd


def _maybe_load_dotenv() -> None:
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv()
    except Exception:
        return


def _history_with_retries(quote, *, start: str, end: str, interval: str, max_retries: int = 3):
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            return quote.history(start=start, end=end, interval=interval)
        except Exception as exc:  # pragma: no cover
            last_exc = exc
            if attempt >= max_retries:
                break
            time.sleep(1.25 * attempt)
    assert last_exc is not None
    raise last_exc


def _is_no_data_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    needles = [
        "không tìm thấy dữ liệu",
        "du lieu trong",
        "dữ liệu trống",
        "empty",
        "no data",
    ]
    return any(n in msg for n in needles)


def _fetch_history_with_start_fallback(
    quote,
    *,
    start: str,
    end: str,
    interval: str,
    fallback_starts: list[str],
) -> tuple[pd.DataFrame, str]:
    """Try (start,end) first; if provider says 'no data', retry with later start dates."""

    starts = [start] + [s for s in fallback_starts if s and s != start]
    last_exc: Exception | None = None
    for candidate_start in starts:
        try:
            df = _history_with_retries(quote, start=candidate_start, end=end, interval=interval)
            return df, candidate_start
        except Exception as exc:
            last_exc = exc
            if not _is_no_data_error(exc):
                raise
            continue

    assert last_exc is not None
    raise last_exc


def _format_root_exception(exc: Exception) -> str:
    """Best-effort unwrap for retry wrappers (notably tenacity.RetryError).

    vnstock uses tenacity internally, and our own retry wrapper can surface RetryError,
    which often hides the real underlying cause (e.g., ValueError("Dữ liệu trống...")).
    """

    root_exc: Exception = exc

    # tenacity.RetryError has .last_attempt, and last_attempt.exception() returns the root.
    last_attempt = getattr(exc, "last_attempt", None)
    if last_attempt is not None:
        attempt_exc = getattr(last_attempt, "exception", None)
        if callable(attempt_exc):
            attempt_value = attempt_exc()
            if isinstance(attempt_value, Exception):
                root_exc = attempt_value

    msg = str(root_exc).strip().replace("\n", " ")
    if not msg:
        msg = root_exc.__class__.__name__
    return f"{root_exc.__class__.__name__}: {msg}"


def _ensure_time_column(df: pd.DataFrame) -> pd.DataFrame:
    if "time" in df.columns:
        df = df.copy()
        df["time"] = pd.to_datetime(df["time"], errors="coerce")
    return df


def _to_date_str(series: pd.Series) -> pd.Series:
    dt = pd.to_datetime(series, errors="coerce")
    return dt.dt.date.astype("string")


def _build_ticker_master_kbs(listing) -> pd.DataFrame:
    # KBS provides exchange/type in symbols_by_exchange.
    frames: list[pd.DataFrame] = []
    for ex in ["HOSE", "HNX", "UPCOM"]:
        try:
            frames.append(listing.symbols_by_exchange(exchange=ex, to_df=True))
        except Exception:
            continue

    if not frames:
        raise RuntimeError("Could not build ticker master from symbols_by_exchange()")

    df = pd.concat(frames, ignore_index=True)
    if "symbol" not in df.columns:
        raise RuntimeError("symbols_by_exchange() missing 'symbol'")

    df = df.drop_duplicates(subset=["symbol"]).copy()
    df.rename(
        columns={
            "symbol": "ticker",
            "organ_name": "company_name",
            "type": "asset_type",
        },
        inplace=True,
    )

    for col in ["ticker", "exchange", "company_name", "asset_type"]:
        if col not in df.columns:
            df[col] = ""

    # PDF fields: ticker, exchange, company_name, asset_type, status, keep
    df["status"] = ""
    df["keep"] = 1
    return df[["ticker", "exchange", "company_name", "asset_type", "status", "keep"]]


def _parse_csv_list(value: str) -> list[str]:
    items = [v.strip() for v in value.split(",")]
    return [v for v in items if v]


def _unique_preserve_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _select_symbols_by_industries(
    industries_df: pd.DataFrame,
    *,
    per_industry: int,
    max_industries: int | None,
    min_industry_size: int,
    industry_names: list[str] | None,
) -> tuple[list[str], pd.DataFrame]:
    if per_industry <= 0:
        return [], industries_df

    required_cols = {"symbol", "industry_name"}
    missing = required_cols - set(industries_df.columns)
    if missing:
        raise RuntimeError(f"symbols_by_industries() missing columns: {sorted(list(missing))}")

    df = industries_df.copy()
    df["symbol"] = df["symbol"].astype(str)
    df["industry_name"] = df["industry_name"].astype(str)
    df = df.dropna(subset=["symbol", "industry_name"])

    if industry_names:
        wanted = set(industry_names)
        df = df[df["industry_name"].isin(wanted)]

    # Keep only industries that have enough symbols to satisfy the request.
    counts = df.groupby("industry_name")["symbol"].nunique().sort_values(ascending=False)
    eligible = counts[counts >= max(min_industry_size, per_industry)]
    if len(eligible) == 0:
        raise RuntimeError(
            "No industry has enough symbols for the requested per-industry sample. "
            f"Try lowering --per-industry or --min-industry-size."
        )

    industry_order = list(eligible.index)
    if max_industries is not None:
        industry_order = industry_order[: max_industries]

    selected: list[str] = []
    for ind in industry_order:
        # Deterministic selection: alphabetical by symbol.
        symbols = (
            df.loc[df["industry_name"] == ind, "symbol"]
            .drop_duplicates()
            .sort_values()
            .head(per_industry)
            .tolist()
        )
        selected.extend(symbols)

    selected = _unique_preserve_order(selected)
    sector_map_filtered = df[df["symbol"].isin(selected)].copy()
    return selected, sector_map_filtered


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Crawl vnstock (KBS source) to export exactly 4 CSV files: "
            "raw_stock_ohlcv.csv, ticker_master.csv, ticker_sector_map.csv, raw_market_index.csv. "
            "Scope: configurable stock universe + market indices (default: VNINDEX,VN30)."
        )
    )
    parser.add_argument("--start", default="2010-01-01", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", default=pd.Timestamp.today().strftime("%Y-%m-%d"), help="End date (YYYY-MM-DD)")
    parser.add_argument("--interval", default="1D", help="Timeframe (default: 1D)")
    parser.add_argument("--source", default="kbs", help="Data source adapter (default: kbs)")
    parser.add_argument(
        "--quote-source",
        default="",
        help="Source for Quote.history() (OHLCV). If empty, uses --source. Useful: --source kbs --quote-source vci for 2010→now.",
    )
    parser.add_argument(
        "--out-dir",
        default="data/vnstock_exports",
        help="Output directory (default: data/vnstock_exports)",
    )
    parser.add_argument("--sleep", type=float, default=0.35, help="Sleep seconds between API calls")

    universe = parser.add_argument_group("universe")
    universe.add_argument(
        "--include-vn30",
        action="store_true",
        help="Include VN30 constituents in the stock universe (off by default when using industry sampling)",
    )
    universe.add_argument(
        "--per-industry",
        type=int,
        default=0,
        help="If >0, select this many symbols per industry for a diverse universe (deterministic)",
    )
    universe.add_argument(
        "--max-industries",
        type=int,
        default=12,
        help="Max number of industries to include (only used with --per-industry). Default 12.",
    )
    universe.add_argument(
        "--min-industry-size",
        type=int,
        default=15,
        help="Only use industries that have at least this many symbols available. Default 15.",
    )
    universe.add_argument(
        "--industries",
        default="",
        help="Comma-separated list of industry_name values to restrict selection (optional)",
    )

    indices_group = parser.add_argument_group("indices")
    indices_group.add_argument(
        "--indices",
        default="VNINDEX,VN30",
        help="Comma-separated list of index symbols to export in raw_market_index.csv (default: VNINDEX,VN30)",
    )
    args = parser.parse_args()

    _maybe_load_dotenv()

    from vnstock import Listing, Quote  # imported after dotenv

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    listing = Listing(source=args.source, random_agent=True)
    quote_source = str(args.quote_source).strip().lower() or str(args.source).strip().lower()

    industries_df = listing.symbols_by_industries(to_df=True)
    industry_names = _parse_csv_list(args.industries) if str(args.industries).strip() else None
    industry_symbols, sector_map_for_selected = _select_symbols_by_industries(
        industries_df,
        per_industry=int(args.per_industry),
        max_industries=int(args.max_industries) if args.max_industries is not None else None,
        min_industry_size=int(args.min_industry_size),
        industry_names=industry_names,
    )

    vn30_symbols: list[str] = []
    if args.include_vn30 or (args.per_industry <= 0):
        vn30_symbols_raw = listing.symbols_by_group(group_name="VN30", to_df=False)
        if isinstance(vn30_symbols_raw, pd.Series):
            vn30_symbols = vn30_symbols_raw.dropna().astype(str).tolist()
        elif isinstance(vn30_symbols_raw, list):
            vn30_symbols = [str(x) for x in vn30_symbols_raw if str(x)]
        elif isinstance(vn30_symbols_raw, pd.DataFrame) and "symbol" in vn30_symbols_raw.columns:
            vn30_symbols = vn30_symbols_raw["symbol"].dropna().astype(str).tolist()
        else:
            vn30_symbols = [str(x) for x in list(vn30_symbols_raw)]

    selected_symbols = _unique_preserve_order([*vn30_symbols, *industry_symbols])
    if len(selected_symbols) == 0:
        raise RuntimeError("Selected stock universe is empty; cannot proceed")

    print(f"Selected symbols: {len(selected_symbols)}")
    if len(vn30_symbols) > 0:
        print(f"  - VN30: {len(vn30_symbols)}")
    if len(industry_symbols) > 0:
        print(f"  - Industries sample: {len(industry_symbols)} (per_industry={args.per_industry}, max_industries={args.max_industries})")

    # 1) raw_stock_ohlcv.csv (PDF schema)
    # Fields: date, ticker, open, high, low, close, volume
    stock_frames: list[pd.DataFrame] = []
    fallback_starts = ["2012-01-01", "2014-01-01", "2016-01-01", "2018-01-01", "2020-01-01"]
    for i, symbol in enumerate(selected_symbols, start=1):
        print(f"[{i:02d}/{len(selected_symbols)}] Fetch OHLCV: {symbol}")
        quote = Quote(source=quote_source, symbol=symbol, random_agent=True)
        try:
            df, used_start = _fetch_history_with_start_fallback(
                quote,
                start=args.start,
                end=args.end,
                interval=args.interval,
                fallback_starts=fallback_starts,
            )
        except Exception as exc:
            print(f"  ! Skip {symbol}: {_format_root_exception(exc)[:220]}")
            continue

        df = _ensure_time_column(df)
        if len(df) > 0:
            if "time" not in df.columns:
                raise RuntimeError("Quote.history() missing 'time' column")
            out = df.copy()
            out.insert(0, "ticker", symbol)
            out.insert(0, "date", _to_date_str(out["time"]))
            out = out[["date", "ticker", "open", "high", "low", "close", "volume"]]
            stock_frames.append(out)

        time.sleep(args.sleep)

    raw_stock_ohlcv = pd.concat(stock_frames, ignore_index=True) if stock_frames else pd.DataFrame(
        columns=["date", "ticker", "open", "high", "low", "close", "volume"]
    )
    raw_stock_ohlcv.to_csv(out_dir / "raw_stock_ohlcv.csv", index=False, encoding="utf-8")

    fetched_tickers = sorted(set(raw_stock_ohlcv["ticker"].dropna().astype(str).tolist()))
    if len(fetched_tickers) == 0:
        raise RuntimeError("No stock OHLCV data fetched; cannot build mapping tables")

    # 2) ticker_master.csv (PDF schema)
    # Fields: ticker, exchange, company_name, asset_type, status, keep
    ticker_master_all = _build_ticker_master_kbs(listing)
    ticker_master = ticker_master_all[ticker_master_all["ticker"].isin(fetched_tickers)].copy()
    ticker_master["keep"] = 1
    ticker_master = ticker_master.sort_values(["ticker"]).reset_index(drop=True)
    ticker_master.to_csv(out_dir / "ticker_master.csv", index=False, encoding="utf-8")

    # 3) ticker_sector_map.csv (PDF schema)
    # Fields: ticker, raw_industry, raw_sector, industry_code, standardized_sector, source, keep
    if "symbol" not in industries_df.columns:
        raise RuntimeError("Listing.symbols_by_industries() did not return a 'symbol' column")

    sector_map = industries_df.copy()
    sector_map.rename(columns={"symbol": "ticker", "industry_name": "raw_industry"}, inplace=True)
    if "industry_code" not in sector_map.columns:
        sector_map["industry_code"] = ""
    if "raw_industry" not in sector_map.columns:
        sector_map["raw_industry"] = ""
    sector_map["raw_sector"] = ""
    sector_map["standardized_sector"] = sector_map["raw_industry"].astype(str)
    sector_map["source"] = str(args.source).strip().lower()
    sector_map["keep"] = 1
    ticker_sector_map = sector_map[sector_map["ticker"].astype(str).isin(fetched_tickers)].copy()
    ticker_sector_map = ticker_sector_map[
        ["ticker", "raw_industry", "raw_sector", "industry_code", "standardized_sector", "source", "keep"]
    ]
    ticker_sector_map = ticker_sector_map.drop_duplicates(subset=["ticker"]).sort_values(["ticker"]).reset_index(drop=True)
    ticker_sector_map.to_csv(out_dir / "ticker_sector_map.csv", index=False, encoding="utf-8")

    # 4) raw_market_index.csv (PDF schema)
    # Fields: date, index_symbol, open, high, low, close, volume, source
    indices = _parse_csv_list(str(args.indices))
    index_frames: list[pd.DataFrame] = []
    for index_symbol in indices:
        print(f"Fetch index OHLCV: {index_symbol}")
        quote = Quote(source=quote_source, symbol=index_symbol, random_agent=True)
        try:
            df, used_start = _fetch_history_with_start_fallback(
                quote,
                start=args.start,
                end=args.end,
                interval=args.interval,
                fallback_starts=fallback_starts,
            )
        except Exception as exc:
            print(f"  ! Skip {index_symbol}: {_format_root_exception(exc)[:220]}")
            continue

        df = _ensure_time_column(df)
        if len(df) > 0:
            if "time" not in df.columns:
                raise RuntimeError("Quote.history() missing 'time' column")
            out = df.copy()
            out.insert(0, "index_symbol", index_symbol)
            out.insert(0, "date", _to_date_str(out["time"]))
            out["source"] = quote_source
            out = out[["date", "index_symbol", "open", "high", "low", "close", "volume", "source"]]
            index_frames.append(out)

        time.sleep(args.sleep)

    raw_market_index = pd.concat(index_frames, ignore_index=True) if index_frames else pd.DataFrame(
        columns=["date", "index_symbol", "open", "high", "low", "close", "volume", "source"]
    )
    raw_market_index.to_csv(out_dir / "raw_market_index.csv", index=False, encoding="utf-8")

    print(f"Wrote 4 CSV files to: {out_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
