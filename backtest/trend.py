"""Multi-timeframe trend: hourly, weekly and monthly direction.

Each timeframe gets a state of +1 (up), -1 (down) or 0 (no clear trend):

* Hourly  : up when close > EMA20 > EMA50, down when close < EMA20 < EMA50.
* Weekly  : up when close > EMA10 and EMA10 is rising, down for the mirror case.
* Monthly : up when close > EMA6, down when close < EMA6.

Weekly and monthly bars are built from the hourly file (2 years of history).
A higher-timeframe state is attached to a 1-minute bar only once the
higher-timeframe bar that produced it has *closed*, so there is no look-ahead:
during the week of 8 Dec the weekly trend is the one confirmed on 5 Dec.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import resample
from .indicators import ema


def _state(up: pd.Series, down: pd.Series) -> pd.Series:
    return pd.Series(np.select([up, down], [1, -1], 0), index=up.index)


def hourly_trend(h: pd.DataFrame) -> pd.DataFrame:
    e20, e50 = ema(h["close"], 20), ema(h["close"], 50)
    st = _state((h["close"] > e20) & (e20 > e50), (h["close"] < e20) & (e20 < e50))
    return pd.DataFrame({"available_at": h["available_at"], "trend_h": st, "h_ema20": e20, "h_ema50": e50})


def weekly_trend(h: pd.DataFrame) -> pd.DataFrame:
    w = resample(h, "W-FRI")
    e10 = ema(w["close"], 10)
    rising = e10 > e10.shift()
    st = _state((w["close"] > e10) & rising, (w["close"] < e10) & ~rising & e10.notna())
    return pd.DataFrame({"available_at": w["available_at"], "trend_w": st, "w_close": w["close"], "w_ema10": e10})


def monthly_trend(h: pd.DataFrame) -> pd.DataFrame:
    m = resample(h, "ME")
    e6 = ema(m["close"], 6)
    st = _state(m["close"] > e6, m["close"] < e6)
    return pd.DataFrame({"available_at": m["available_at"], "trend_m": st, "m_close": m["close"], "m_ema6": e6})


def attach_trend(minute: pd.DataFrame, hourly: pd.DataFrame) -> pd.DataFrame:
    """Add trend_h / trend_w / trend_m columns to 1-minute bars without look-ahead.

    A 1-minute bar's signal is evaluated at its close (``available_at``); it may
    use any higher-timeframe bar whose ``available_at`` is at or before that.
    Weekly and monthly bars are only "available" once the period is over, so a
    still-forming week never leaks into the signal.
    """
    out = minute.copy()
    key = out[["available_at"]].reset_index()
    frames = {
        "h": hourly_trend(hourly),
        "w": _complete_periods(weekly_trend(hourly), "W-FRI"),
        "m": _complete_periods(monthly_trend(hourly), "ME"),
    }
    for tf in frames.values():
        tf = tf.dropna(subset=["available_at"]).sort_values("available_at").reset_index(drop=True)
        key = pd.merge_asof(key.sort_values("available_at"), tf, on="available_at", direction="backward")
    key = key.set_index("Datetime").sort_index()
    for col in key.columns:
        if col not in ("available_at",):
            out[col] = key[col]
    for c in ("trend_h", "trend_w", "trend_m"):
        out[c] = out[c].fillna(0).astype(int)
    return out


def _complete_periods(tf: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Move each period's availability to the end of its calendar period.

    The last hourly bar of a week closes Friday 15:30, which is the true end of
    that week's trading. But the latest (still-forming) week or month in the
    file would otherwise look "complete" at its last bar, so availability is
    pushed to the calendar period end: Friday 15:30 for weeks, the last
    calendar day 15:30 for months.
    """
    tf = tf.copy()
    period_end = pd.Series(tf.index.normalize() + pd.Timedelta(hours=15, minutes=30), index=tf.index)
    tf["available_at"] = tf["available_at"].where(tf["available_at"] >= period_end, period_end)
    return tf
