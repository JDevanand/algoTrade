"""Fetch ICICI Bank (NSE: ICICIBANK) price history from Yahoo Finance into sample_data/.

Yahoo Finance limits intraday history:
  - 1-minute bars: last ~30 days, at most 8 days per request
  - 1-hour bars:   last ~730 days (2 years)

So this script saves two files:
  sample_data/ICICIBANK_1m.csv  1-minute bars for the last ~30 days
  sample_data/ICICIBANK_1h.csv  1-hour bars for the last ~2 years

Usage: python scripts/fetch_sample_data.py [--ticker ICICIBANK.NS] [--out sample_data]
Requires: pip install yfinance (or the JDevanand/yfinance--1.0 repo)
"""
import argparse
import datetime as dt
from pathlib import Path

import pandas as pd
import yfinance as yf


def fetch_1m(ticker: yf.Ticker, days: int = 29) -> pd.DataFrame:
    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    frames = []
    chunk_start = start
    while chunk_start < end:
        chunk_end = min(chunk_start + dt.timedelta(days=7), end)
        df = ticker.history(start=chunk_start, end=chunk_end, interval="1m", auto_adjust=False)
        if not df.empty:
            frames.append(df)
        chunk_start = chunk_end
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames)
    return out[~out.index.duplicated(keep="first")].sort_index()


def fetch_1h(ticker: yf.Ticker, days: int = 729) -> pd.DataFrame:
    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    return ticker.history(start=start, end=end, interval="1h", auto_adjust=False)


def save(df: pd.DataFrame, path: Path) -> None:
    df = df.drop(columns=[c for c in ("Dividends", "Stock Splits", "Capital Gains") if c in df.columns])
    df.index.name = "Datetime"
    df.to_csv(path, float_format="%.2f")
    print(f"{path}: {len(df)} rows, {df.index.min()} -> {df.index.max()}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ticker", default="ICICIBANK.NS")
    p.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "sample_data"))
    args = p.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = args.ticker.split(".")[0]
    t = yf.Ticker(args.ticker)
    save(fetch_1m(t), out / f"{name}_1m.csv")
    save(fetch_1h(t), out / f"{name}_1h.csv")


if __name__ == "__main__":
    main()
