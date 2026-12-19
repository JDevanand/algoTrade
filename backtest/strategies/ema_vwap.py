from .base import after, atr_stop, signals, strategy
import pandas as pd


@strategy(
    key="ema_vwap",
    name="EMA 9/21 + VWAP momentum",
    summary="Ride short intraday momentum bursts when the fast EMA crosses the slow EMA on the right side of VWAP.",
    rules=[
        "Long: EMA9 crosses above EMA21, close above session VWAP, volume above its 20-bar average.",
        "Short: mirror image below VWAP.",
        "Stop 1.5 x ATR(14), target 1.5R; exit early on the opposite cross or after 30 minutes.",
    ],
    params={"ema_fast": 9, "ema_slow": 21, "atr": 14, "stop_atr": 1.5, "target_r": 1.5, "time_stop_min": 30},
    order=10,
)
def ema_vwap(df: pd.DataFrame) -> pd.DataFrame:
    up = (df["ema9"] > df["ema21"]) & (df["ema9"].shift() <= df["ema21"].shift())
    dn = (df["ema9"] < df["ema21"]) & (df["ema9"].shift() >= df["ema21"].shift())
    vol_ok = df["volume"] > df["vol_sma20"]
    ok = after(df)
    out = pd.DataFrame(index=df.index)
    out["signal"] = signals(df.index, up & (df["close"] > df["vwap"]) & vol_ok & ok,
                            dn & (df["close"] < df["vwap"]) & vol_ok & ok)
    out["stop_dist"] = atr_stop(df, 1.5)
    out["target_dist"] = out["stop_dist"] * 1.5
    out["exit_long"] = dn
    out["exit_short"] = up
    out.attrs["max_bars"] = 30
    return out
