"""Loading price data and building higher-timeframe bars.

All timestamps are IST (Asia/Kolkata). Yahoo labels each bar by its *open* time,
so every bar here also gets an ``available_at`` column: the moment the bar is
complete and its values can be used without look-ahead.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

IST = "Asia/Kolkata"
MARKET_CLOSE = pd.Timedelta(hours=15, minutes=30)

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_data"


def load_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["Datetime"] = pd.to_datetime(df["Datetime"], utc=True).dt.tz_convert(IST)
    df = df.set_index("Datetime").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df.columns = [c.lower().replace(" ", "_") for c in df.columns]
    return df[["open", "high", "low", "close", "volume"]].astype(float)


def load_minute(symbol: str = "ICICIBANK") -> pd.DataFrame:
    df = load_csv(SAMPLE_DIR / f"{symbol}_1m.csv")
    df["available_at"] = df.index + pd.Timedelta(minutes=1)
    return df


def load_hourly(symbol: str = "ICICIBANK") -> pd.DataFrame:
    df = load_csv(SAMPLE_DIR / f"{symbol}_1h.csv")
    # The last NSE hourly bar (15:15) closes at 15:30, not 16:15.
    session_close = df.index.normalize() + MARKET_CLOSE
    df["available_at"] = (df.index + pd.Timedelta(hours=1)).where(
        df.index + pd.Timedelta(hours=1) <= session_close, session_close
    )
    return df


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Resample OHLCV bars to a calendar period ('W-FRI' weekly, 'ME' monthly).

    A period's values become usable only after its last underlying bar closes,
    so ``available_at`` is the latest ``available_at`` inside the period.
    """
    agg = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
        "available_at": "max",
    }
    out = df.resample(rule).agg(agg).dropna(subset=["close"])
    return out


def available_symbols() -> list[dict]:
    """Stocks that have both 1-minute and 1-hour files in sample_data/."""
    out = []
    for m in sorted(SAMPLE_DIR.glob("*_1m.csv")):
        name = m.name[: -len("_1m.csv")]
        h = SAMPLE_DIR / f"{name}_1h.csv"
        if not h.exists():
            continue
        with open(m, encoding="utf-8") as f:
            lines = f.read().splitlines()
        rows = [ln for ln in lines[1:] if ln.strip()]
        out.append({
            "symbol": name,
            "bars_1m": len(rows),
            "start": rows[0][:10] if rows else None,
            "end": rows[-1][:10] if rows else None,
        })
    return out
