"""Shared pieces for strategies: the registry, features, helpers, trend filter.

A strategy is a function that takes a DataFrame of bars (with the columns from
``add_features``) and returns a DataFrame with:

* ``signal``      +1 to go long, -1 to go short, 0 for nothing (on bar close)
* ``stop_dist``   stop distance in rupees from the entry price
* ``target_dist`` target distance in rupees from the entry price
* ``exit_long`` / ``exit_short`` (optional) True to exit at the next bar's open
* ``out.attrs["max_bars"]`` (optional) time stop, in *minutes*

Decorate it with ``@strategy(...)`` and it is registered under its key, so
``python -m backtest.run_backtests --strategy <key>`` can run it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time
from typing import Callable

import numpy as np
import pandas as pd

from ..indicators import atr, bollinger, ema, rsi, session_vwap


@dataclass
class Strategy:
    key: str
    name: str
    summary: str
    rules: list[str]
    fn: Callable[[pd.DataFrame], pd.DataFrame]
    params: dict = field(default_factory=dict)
    order: int = 100


REGISTRY: dict[str, Strategy] = {}


def strategy(key: str, name: str, summary: str, rules: list[str], params: dict | None = None, order: int = 100):
    """Register a strategy function under ``key`` (lowercase, no spaces)."""

    def wrap(fn):
        if key in REGISTRY:
            raise ValueError(f"Duplicate strategy key '{key}'")
        if not key.replace("_", "").isalnum() or key != key.lower():
            raise ValueError(f"Strategy key '{key}' must be lowercase letters, digits and underscores")
        REGISTRY[key] = Strategy(key, name, summary, rules, fn, params or {}, order)
        return fn

    return wrap


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Indicators every strategy can use. Add new shared columns here."""
    df = df.copy()
    df["ema9"] = ema(df["close"], 9)
    df["ema21"] = ema(df["close"], 21)
    df["ema50"] = ema(df["close"], 50)
    df["vwap"] = session_vwap(df)
    df["atr"] = atr(df, 14)
    df["rsi3"] = rsi(df["close"], 3)
    lo, mid, up = bollinger(df["close"], 20, 2.0)
    df["bb_lower"], df["bb_mid"], df["bb_upper"] = lo, mid, up
    df["bb_width"] = (up - lo) / mid
    df["vol_sma20"] = df["volume"].rolling(20).mean()
    df["tod"] = df.index.time
    return df


def atr_stop(df: pd.DataFrame, mult: float) -> pd.Series:
    """ATR stop with a floor of 0.05% of price, so quiet minutes don't oversize positions."""
    return np.maximum(df["atr"] * mult, df["close"] * 0.0005)


def after(df: pd.DataFrame, start: time = time(9, 20)) -> pd.Series:
    """True for bars at or after ``start`` (skips the noisy opening minutes)."""
    return pd.Series([t >= start for t in df["tod"]], index=df.index)


def between(df: pd.DataFrame, start: time, end: time) -> pd.Series:
    return pd.Series([start <= t <= end for t in df["tod"]], index=df.index)


def signals(index, long_, short) -> pd.Series:
    """Combine boolean long/short conditions into a +1/-1/0 signal column."""
    return pd.Series(np.select([long_, short], [1, -1], 0), index=index)


FILTER_MODES = {
    "none": "No trend filter",
    "H": "Hourly trend",
    "HW": "Hourly + weekly",
    "HWM": "Hourly + weekly + monthly",
}
PRIMARY_MODE = "HW"


def apply_trend_filter(df: pd.DataFrame, sig: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Keep a setup only when every timeframe in ``mode`` points the same way."""
    out = sig.copy()
    s = out["signal"]
    keep = pd.Series(True, index=df.index)
    if mode != "none":
        if "H" in mode:
            keep &= df["trend_h"] == s
        if "W" in mode:
            keep &= df["trend_w"] == s
        if "M" in mode:
            keep &= df["trend_m"] == s
    out["signal"] = s.where(keep, 0)
    return out
