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


# Intraday bar sizes we can backtest on, finest first.
INTRADAY_INTERVALS = {"1m": 1, "2m": 2, "5m": 5, "15m": 15}


def _candidates(symbol: str, interval: str) -> list[Path]:
    """A stock's files live either directly in sample_data/ or in sample_data/<SYMBOL>/."""
    name = f"{symbol}_{interval}.csv"
    return [SAMPLE_DIR / symbol / name, SAMPLE_DIR / name]


def find_file(symbol: str, interval: str) -> Path | None:
    return next((p for p in _candidates(symbol, interval) if p.exists()), None)


def intraday_file(symbol: str) -> tuple[Path, int]:
    """The finest intraday file available for ``symbol`` and its bar size in minutes."""
    for interval, minutes in INTRADAY_INTERVALS.items():
        path = find_file(symbol, interval)
        if path:
            return path, minutes
    raise FileNotFoundError(f"No intraday data ({', '.join(INTRADAY_INTERVALS)}) for {symbol} in {SAMPLE_DIR}")


def load_intraday(symbol: str = "ICICIBANK") -> pd.DataFrame:
    """Intraday bars at the finest size available; ``df.attrs['bar_minutes']`` holds that size."""
    path, minutes = intraday_file(symbol)
    df = load_csv(path)
    df["available_at"] = df.index + pd.Timedelta(minutes=minutes)
    df.attrs["bar_minutes"] = minutes
    return df


def load_minute(symbol: str = "ICICIBANK") -> pd.DataFrame:
    """1-minute bars (kept for callers that need exactly 1-minute data)."""
    path = find_file(symbol, "1m")
    if path is None:
        raise FileNotFoundError(f"No 1-minute data for {symbol}")
    df = load_csv(path)
    df["available_at"] = df.index + pd.Timedelta(minutes=1)
    df.attrs["bar_minutes"] = 1
    return df


def load_hourly(symbol: str = "ICICIBANK") -> pd.DataFrame:
    path = find_file(symbol, "1h")
    if path is None:
        raise FileNotFoundError(f"No 1-hour data for {symbol}")
    df = load_csv(path)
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
    """Stocks with an intraday file and a 1-hour file, in sample_data/ or sample_data/<SYMBOL>/."""
    names = set()
    for f in list(SAMPLE_DIR.glob("*_1h.csv")) + list(SAMPLE_DIR.glob("*/*_1h.csv")):
        names.add(f.name[: -len("_1h.csv")])
    out = []
    for name in sorted(names):
        try:
            path, minutes = intraday_file(name)
        except FileNotFoundError:
            continue
        with open(path, encoding="utf-8") as fh:
            rows = [ln for ln in fh.read().splitlines()[1:] if ln.strip()]
        out.append({
            "symbol": name,
            "bar_minutes": minutes,
            "bars": len(rows),
            "start": rows[0][:10] if rows else None,
            "end": rows[-1][:10] if rows else None,
        })
    return out
