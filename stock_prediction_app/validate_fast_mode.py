"""One-off validation script for fast-mode recommendation payload.

Usage:
  python validate_fast_mode.py

It prints a compact summary of top picks with module scores.
"""

from __future__ import annotations


def main() -> int:
    import io
    import sys
    import contextlib

    # app import + vnstock_data calls are very noisy; silence them so we can see the final summary.
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
        import app

    exchange = "HOSE"
    with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
        data = app._fast_recommendations(exchange)

    print("exchange:", data.get("exchange"))
    print("fast_mode:", data.get("fast_mode"))
    print("total_analyzed:", data.get("total_analyzed"))

    picks = list(data.get("top_picks") or data.get("buy") or [])
    print("top_picks:", len(picks))

    for r in picks[:8]:
        mods = r.get("modules") or {}
        news = mods.get("news") or {}
        lt = mods.get("long_term") or {}
        fl = mods.get("flow") or {}

        print(
            r.get("symbol"),
            "combined=", r.get("combined_score"),
            "signal=", r.get("signal"),
            "| news", news.get("score"), "cnt", news.get("news_count"),
            "| long", lt.get("score"), "ret", lt.get("return_approx"),
            "| flow", fl.get("score"),
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
