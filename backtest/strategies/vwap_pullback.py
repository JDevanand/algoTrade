from datetime import time

import pandas as pd

from .base import after, atr_stop, signals, strategy


@strategy(
    key="vwap_pullback",
    name="VWAP pullback",
    summary="Buy dips to VWAP when the session is trending up (sell rallies to VWAP when trending down).",
    rules=[
        "Long: EMA21 and close above VWAP, the bar's low tags VWAP (within 0.05%) and closes green.",
        "Short: mirror image below VWAP.",
        "From 09:30. Stop 1.5 x ATR(14), target 1.5R, time stop 30 minutes.",
    ],
    params={"vwap_tolerance_pct": 0.05, "stop_atr": 1.5, "target_r": 1.5, "time_stop_min": 30},
    order=20,
)
def vwap_pullback(df: pd.DataFrame) -> pd.DataFrame:
    tol = df["vwap"] * 0.0005
    above = (df["ema21"] > df["vwap"]) & (df["close"] > df["vwap"])
    below = (df["ema21"] < df["vwap"]) & (df["close"] < df["vwap"])
    long_ = above & (df["low"] <= df["vwap"] + tol) & (df["close"] > df["open"])
    short = below & (df["high"] >= df["vwap"] - tol) & (df["close"] < df["open"])
    ok = after(df, time(9, 30))
    out = pd.DataFrame(index=df.index)
    out["signal"] = signals(df.index, long_ & ok, short & ok)
    out["stop_dist"] = atr_stop(df, 1.5)
    out["target_dist"] = out["stop_dist"] * 1.5
    out.attrs["max_bars"] = 30
    return out
