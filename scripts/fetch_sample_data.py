"""Fetch NSE price history from Yahoo Finance into sample_data/.

Yahoo Finance limits intraday history:
  - 1-minute bars:                  last ~30 days, at most 8 days per request
  - 2/5/15/30/90-minute bars:       last ~60 days
  - 1-hour bars:                    last ~730 days (2 years)

Examples:
  python scripts/fetch_sample_data.py                       # ICICIBANK 1m + 1h -> sample_data/
  python scripts/fetch_sample_data.py --ticker HDFCBANK.NS --intervals 5m,1h --subfolder
                                                            # -> sample_data/HDFCBANK/
  python scripts/fetch_sample_data.py --ticker EURUSD=X --intervals 5m,1h --subfolder
                                                            # forex -> sample_data/EURUSD/

Files are named <SYMBOL>_<interval>.csv. The backtest app only lists stocks with
<SYMBOL>_1m.csv and <SYMBOL>_1h.csv directly in sample_data/.

Requires: pip install yfinance (or the JDevanand/yfinance--1.0 repo)
"""
import argparse
import datetime as dt
from pathlib import Path

import pandas as pd
import yfinance as yf

# Days of history to request per interval, kept just inside Yahoo's limits.
LOOKBACK_DAYS = {"1m": 29, "2m": 59, "5m": 59, "15m": 59, "30m": 59, "90m": 59, "1h": 729}
# Longest span Yahoo serves in one request.
CHUNK_DAYS = {"1m": 7}


def fetch(ticker: yf.Ticker, interval: str) -> pd.DataFrame:
    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=LOOKBACK_DAYS[interval])
    step = dt.timedelta(days=CHUNK_DAYS.get(interval, LOOKBACK_DAYS[interval]))
    frames = []
    chunk_start = start
    while chunk_start < end:
        chunk_end = min(chunk_start + step, end)
        df = ticker.history(start=chunk_start, end=chunk_end, interval=interval, auto_adjust=False)
        if not df.empty:
            frames.append(df)
        chunk_start = chunk_end
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames)
    return out[~out.index.duplicated(keep="first")].sort_index()


def save(df: pd.DataFrame, path: Path, decimals: int) -> None:
    df = df.drop(columns=[c for c in ("Dividends", "Stock Splits", "Capital Gains") if c in df.columns])
    df.index.name = "Datetime"
    df.to_csv(path, float_format=f"%.{decimals}f")
    print(f"{path}: {len(df)} rows, {df.index.min()} -> {df.index.max()}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ticker", default="ICICIBANK.NS")
    p.add_argument("--intervals", default="1m,1h", help=f"comma-separated, from {', '.join(LOOKBACK_DAYS)}")
    p.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "sample_data"))
    p.add_argument("--subfolder", action="store_true", help="save into <out>/<SYMBOL>/")
    args = p.parse_args()

    # "ICICIBANK.NS" -> ICICIBANK, "EURUSD=X" -> EURUSD
    name = args.ticker.split(".")[0].split("=")[0]
    out = Path(args.out) / name if args.subfolder else Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    # Forex (Yahoo "=X" tickers) needs 5 decimals and is saved in UTC; stocks keep exchange time.
    forex = args.ticker.upper().endswith("=X")
    decimals = 5 if forex else 2
    t = yf.Ticker(args.ticker)
    for interval in [i.strip() for i in args.intervals.split(",") if i.strip()]:
        if interval not in LOOKBACK_DAYS:
            p.error(f"unsupported interval {interval!r}")
        df = fetch(t, interval)
        if df.empty:
            raise SystemExit(f"Yahoo Finance returned no {interval} data for {args.ticker}")
        if forex:
            df = df.tz_convert("UTC")
        save(df, out / f"{name}_{interval}.csv", decimals)


if __name__ == "__main__":
    main()
