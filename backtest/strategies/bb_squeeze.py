import pandas as pd

from .base import after, atr_stop, signals, strategy


@strategy(
    key="bb_squeeze",
    name="Bollinger squeeze breakout",
    summary="Enter when volatility expands out of a tight Bollinger squeeze with a volume spike.",
    rules=[
        "Squeeze: band width in the lowest 20% of the last 120 bars, within the last 5 bars.",
        "Long on a close above the upper band with volume > 1.5 x average; short on the lower band.",
        "Stop 1.5 x ATR(14), target 2R; exit on a close back through the middle band or after 30 minutes.",
    ],
    params={"bb_period": 20, "bb_std": 2.0, "squeeze_pct": 20, "stop_atr": 1.5, "target_r": 2.0, "time_stop_min": 30},
    order=50,
)
def bb_squeeze(df: pd.DataFrame) -> pd.DataFrame:
    squeeze = df["bb_width"] <= df["bb_width"].rolling(120).quantile(0.2)
    was_squeezed = squeeze.shift().rolling(5).max().astype(bool)
    vol_ok = df["volume"] > 1.5 * df["vol_sma20"]
    ok = after(df)
    out = pd.DataFrame(index=df.index)
    out["signal"] = signals(df.index, was_squeezed & (df["close"] > df["bb_upper"]) & vol_ok & ok,
                            was_squeezed & (df["close"] < df["bb_lower"]) & vol_ok & ok)
    out["stop_dist"] = atr_stop(df, 1.5)
    out["target_dist"] = out["stop_dist"] * 2.0
    out["exit_long"] = df["close"] < df["bb_mid"]
    out["exit_short"] = df["close"] > df["bb_mid"]
    out.attrs["max_bars"] = 30
    return out
