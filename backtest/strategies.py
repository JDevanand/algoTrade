"""Scalping strategies on 1-minute bars.

Every strategy emits raw long and short setups on 1-minute bars. The
multi-timeframe trend filter (see ``trend.py``) is applied afterwards by
``apply_trend_filter`` so each strategy can be compared with and without it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time
from typing import Callable

import numpy as np
import pandas as pd

from .indicators import atr, bollinger, ema, rsi, session_vwap


def add_features(df: pd.DataFrame) -> pd.DataFrame:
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
    # The first minutes of a session use yesterday's tail for EMA/ATR; that is
    # fine for indicators but we avoid trading the noisy opening 5 minutes.
    df["tod"] = df.index.time
    return df


def _stop(df: pd.DataFrame, mult: float) -> pd.Series:
    # ATR stop with a floor of 0.05% of price so tiny-range minutes don't
    # produce oversized positions.
    return np.maximum(df["atr"] * mult, df["close"] * 0.0005)


def _after_open(df: pd.DataFrame, start=time(9, 20)) -> pd.Series:
    return pd.Series([t >= start for t in df["tod"]], index=df.index)


def ema_vwap_momentum(df: pd.DataFrame) -> pd.DataFrame:
    up = (df["ema9"] > df["ema21"]) & (df["ema9"].shift() <= df["ema21"].shift())
    dn = (df["ema9"] < df["ema21"]) & (df["ema9"].shift() >= df["ema21"].shift())
    vol_ok = df["volume"] > df["vol_sma20"]
    ok = _after_open(df)
    long_ = up & (df["close"] > df["vwap"]) & vol_ok & ok
    short = dn & (df["close"] < df["vwap"]) & vol_ok & ok
    out = pd.DataFrame(index=df.index)
    out["signal"] = np.select([long_, short], [1, -1], 0)
    out["stop_dist"] = _stop(df, 1.5)
    out["target_dist"] = out["stop_dist"] * 1.5
    out["exit_long"] = dn
    out["exit_short"] = up
    out.attrs["max_bars"] = 30
    return out


def vwap_pullback(df: pd.DataFrame) -> pd.DataFrame:
    tol = df["vwap"] * 0.0005
    above = (df["ema21"] > df["vwap"]) & (df["close"] > df["vwap"])
    below = (df["ema21"] < df["vwap"]) & (df["close"] < df["vwap"])
    long_ = above & (df["low"] <= df["vwap"] + tol) & (df["close"] > df["open"])
    short = below & (df["high"] >= df["vwap"] - tol) & (df["close"] < df["open"])
    ok = _after_open(df, time(9, 30))
    out = pd.DataFrame(index=df.index)
    out["signal"] = np.select([long_ & ok, short & ok], [1, -1], 0)
    out["stop_dist"] = _stop(df, 1.5)
    out["target_dist"] = out["stop_dist"] * 1.5
    out.attrs["max_bars"] = 30
    return out


def rsi_pullback(df: pd.DataFrame) -> pd.DataFrame:
    r, rp = df["rsi3"], df["rsi3"].shift()
    long_ = (rp < 15) & (r >= 15) & (df["close"] > df["ema50"])
    short = (rp > 85) & (r <= 85) & (df["close"] < df["ema50"])
    ok = _after_open(df)
    out = pd.DataFrame(index=df.index)
    out["signal"] = np.select([long_ & ok, short & ok], [1, -1], 0)
    out["stop_dist"] = _stop(df, 1.5)
    out["target_dist"] = out["stop_dist"] * 1.0
    out["exit_long"] = r > 80
    out["exit_short"] = r < 20
    out.attrs["max_bars"] = 15
    return out


def opening_range_breakout(df: pd.DataFrame) -> pd.DataFrame:
    day = pd.Series(df.index.date, index=df.index)
    in_or = pd.Series([time(9, 15) <= t < time(9, 30) for t in df["tod"]], index=df.index)
    or_high = df["high"].where(in_or).groupby(day).transform("max")
    or_low = df["low"].where(in_or).groupby(day).transform("min")
    window = pd.Series([time(9, 30) <= t <= time(11, 30) for t in df["tod"]], index=df.index)
    long_ = window & (df["close"] > or_high) & (df["close"].shift() <= or_high)
    short = window & (df["close"] < or_low) & (df["close"].shift() >= or_low)
    # Only the first breakout each day, in either direction.
    raw = pd.Series(np.select([long_, short], [1, -1], 0), index=df.index)
    first = raw.ne(0) & raw.ne(0).groupby(day).cumsum().eq(1)
    mid = (or_high + or_low) / 2
    stop = (df["close"] - mid).abs().clip(lower=df["atr"], upper=df["atr"] * 3)
    out = pd.DataFrame(index=df.index)
    out["signal"] = raw.where(first, 0)
    out["stop_dist"] = np.maximum(stop, df["close"] * 0.0005)
    out["target_dist"] = out["stop_dist"] * 2.0
    out.attrs["max_bars"] = 60
    return out


def bollinger_squeeze(df: pd.DataFrame) -> pd.DataFrame:
    squeeze = df["bb_width"] <= df["bb_width"].rolling(120).quantile(0.2)
    was_squeezed = squeeze.shift().rolling(5).max().astype(bool)
    vol_ok = df["volume"] > 1.5 * df["vol_sma20"]
    long_ = was_squeezed & (df["close"] > df["bb_upper"]) & vol_ok
    short = was_squeezed & (df["close"] < df["bb_lower"]) & vol_ok
    ok = _after_open(df)
    out = pd.DataFrame(index=df.index)
    out["signal"] = np.select([long_ & ok, short & ok], [1, -1], 0)
    out["stop_dist"] = _stop(df, 1.5)
    out["target_dist"] = out["stop_dist"] * 2.0
    out["exit_long"] = df["close"] < df["bb_mid"]
    out["exit_short"] = df["close"] > df["bb_mid"]
    out.attrs["max_bars"] = 30
    return out


@dataclass
class Strategy:
    key: str
    name: str
    summary: str
    rules: list[str]
    fn: Callable[[pd.DataFrame], pd.DataFrame]
    params: dict = field(default_factory=dict)


STRATEGIES: list[Strategy] = [
    Strategy(
        "ema_vwap",
        "EMA 9/21 + VWAP momentum",
        "Ride short intraday momentum bursts when the fast EMA crosses the slow EMA on the right side of VWAP.",
        [
            "Long: EMA9 crosses above EMA21, close above session VWAP, volume above its 20-bar average.",
            "Short: mirror image below VWAP.",
            "Stop 1.5 x ATR(14), target 1.5R; exit early on the opposite cross or after 30 minutes.",
        ],
        ema_vwap_momentum,
        {"ema_fast": 9, "ema_slow": 21, "atr": 14, "stop_atr": 1.5, "target_r": 1.5, "time_stop_min": 30},
    ),
    Strategy(
        "vwap_pullback",
        "VWAP pullback",
        "Buy dips to VWAP when the session is trending up (sell rallies to VWAP when trending down).",
        [
            "Long: EMA21 and close above VWAP, the bar's low tags VWAP (within 0.05%) and closes green.",
            "Short: mirror image below VWAP.",
            "From 09:30. Stop 1.5 x ATR(14), target 1.5R, time stop 30 minutes.",
        ],
        vwap_pullback,
        {"vwap_tolerance_pct": 0.05, "stop_atr": 1.5, "target_r": 1.5, "time_stop_min": 30},
    ),
    Strategy(
        "rsi_pullback",
        "RSI(3) pullback",
        "Fade very short-term exhaustion in the direction of the bigger trend (Connors-style RSI scalp).",
        [
            "Long: RSI(3) hooks back above 15 from below while price is above EMA50.",
            "Short: RSI(3) hooks back below 85 from above while price is below EMA50.",
            "Stop 1.5 x ATR(14), target 1R; exit when RSI(3) reaches the other extreme or after 15 minutes.",
        ],
        rsi_pullback,
        {"rsi_period": 3, "oversold": 15, "overbought": 85, "stop_atr": 1.5, "target_r": 1.0, "time_stop_min": 15},
    ),
    Strategy(
        "orb",
        "Opening range breakout (15 min)",
        "Trade the first break of the 09:15-09:30 range, which often sets the day's direction.",
        [
            "Range: high and low of 09:15-09:29. Entries 09:30-11:30, first breakout of the day only.",
            "Long on a close above the range high, short on a close below the range low.",
            "Stop at the range midpoint (bounded to 1-3 x ATR), target 2R, time stop 60 minutes.",
        ],
        opening_range_breakout,
        {"range_minutes": 15, "entry_until": "11:30", "target_r": 2.0, "time_stop_min": 60},
    ),
    Strategy(
        "bb_squeeze",
        "Bollinger squeeze breakout",
        "Enter when volatility expands out of a tight Bollinger squeeze with a volume spike.",
        [
            "Squeeze: band width in the lowest 20% of the last 120 minutes, within the last 5 bars.",
            "Long on a close above the upper band with volume > 1.5 x average; short on the lower band.",
            "Stop 1.5 x ATR(14), target 2R; exit on a close back through the middle band or after 30 minutes.",
        ],
        bollinger_squeeze,
        {"bb_period": 20, "bb_std": 2.0, "squeeze_pct": 20, "stop_atr": 1.5, "target_r": 2.0, "time_stop_min": 30},
    ),
]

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
    keep = pd.Series(True, index=df.index)
    s = out["signal"]
    if "H" in mode:
        keep &= df["trend_h"] == s
    if "W" in mode:
        keep &= df["trend_w"] == s
    if "M" in mode:
        keep &= df["trend_m"] == s
    if mode == "none":
        keep[:] = True
    out["signal"] = s.where(keep, 0)
    return out
