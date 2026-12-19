"""Download 1-minute and 1-hour bars from Yahoo Finance into sample_data/.

Yahoo Finance keeps about 30 days of 1-minute bars (8 days per request) and
about 2 years of 1-hour bars.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from .data import SAMPLE_DIR


def _fetch_1m(ticker, days: int = 29) -> pd.DataFrame:
    end = dt.datetime.now(dt.timezone.utc)
    chunk_start = end - dt.timedelta(days=days)
    frames = []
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


def _fetch_1h(ticker, days: int = 729) -> pd.DataFrame:
    end = dt.datetime.now(dt.timezone.utc)
    return ticker.history(start=end - dt.timedelta(days=days), end=end, interval="1h", auto_adjust=False)


def _save(df: pd.DataFrame, path: Path) -> str:
    df = df.drop(columns=[c for c in ("Dividends", "Stock Splits", "Capital Gains") if c in df.columns])
    df.index.name = "Datetime"
    df.to_csv(path, float_format="%.2f")
    return f"{path.name}: {len(df)} rows, {df.index.min()} -> {df.index.max()}"


def normalize_ticker(text: str) -> tuple[str, str]:
    """'icicibank' -> ('ICICIBANK.NS', 'ICICIBANK'). Defaults to NSE."""
    t = text.strip().upper()
    if not t or not all(c.isalnum() or c in ".-&_" for c in t):
        raise ValueError(f"Not a valid ticker: {text!r}")
    if "." not in t:
        t += ".NS"
    return t, t.split(".")[0]


def fetch(ticker: str, out: Path = SAMPLE_DIR) -> list[str]:
    import yfinance as yf

    yahoo, name = normalize_ticker(ticker)
    out = out / name  # each stock gets its own folder: sample_data/<SYMBOL>/
    out.mkdir(parents=True, exist_ok=True)
    t = yf.Ticker(yahoo)
    m, h = _fetch_1m(t), _fetch_1h(t)
    if m.empty or h.empty:
        raise RuntimeError(f"Yahoo Finance returned no intraday data for {yahoo}")
    return [_save(m, out / f"{name}_1m.csv"), _save(h, out / f"{name}_1h.csv")]
