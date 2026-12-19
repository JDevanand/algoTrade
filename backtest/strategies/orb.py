from datetime import time

import numpy as np
import pandas as pd

from .base import between, signals, strategy


@strategy(
    key="orb",
    name="Opening range breakout (15 min)",
    summary="Trade the first break of the 09:15-09:30 range, which often sets the day's direction.",
    rules=[
        "Range: high and low of 09:15-09:29. Entries 09:30-11:30, first breakout of the day only.",
        "Long on a close above the range high, short on a close below the range low.",
        "Stop at the range midpoint (bounded to 1-3 x ATR), target 2R, time stop 60 minutes.",
    ],
    params={"range_minutes": 15, "entry_until": "11:30", "target_r": 2.0, "time_stop_min": 60},
    order=40,
)
def orb(df: pd.DataFrame) -> pd.DataFrame:
    day = pd.Series(df.index.date, index=df.index)
    in_or = between(df, time(9, 15), time(9, 29, 59))
    or_high = df["high"].where(in_or).groupby(day).transform("max")
    or_low = df["low"].where(in_or).groupby(day).transform("min")
    window = between(df, time(9, 30), time(11, 30))
    long_ = window & (df["close"] > or_high) & (df["close"].shift() <= or_high)
    short = window & (df["close"] < or_low) & (df["close"].shift() >= or_low)
    raw = signals(df.index, long_, short)
    first = raw.ne(0) & raw.ne(0).groupby(day).cumsum().eq(1)  # first breakout of the day only
    mid = (or_high + or_low) / 2
    stop = (df["close"] - mid).abs().clip(lower=df["atr"], upper=df["atr"] * 3)
    out = pd.DataFrame(index=df.index)
    out["signal"] = raw.where(first, 0)
    out["stop_dist"] = np.maximum(stop, df["close"] * 0.0005)
    out["target_dist"] = out["stop_dist"] * 2.0
    out.attrs["max_bars"] = 60
    return out
