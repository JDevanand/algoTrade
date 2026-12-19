import pandas as pd

from .base import after, atr_stop, signals, strategy


@strategy(
    key="rsi_pullback",
    name="RSI(3) pullback",
    summary="Fade very short-term exhaustion in the direction of the bigger trend (Connors-style RSI scalp).",
    rules=[
        "Long: RSI(3) hooks back above 15 from below while price is above EMA50.",
        "Short: RSI(3) hooks back below 85 from above while price is below EMA50.",
        "Stop 1.5 x ATR(14), target 1R; exit when RSI(3) reaches the other extreme or after 15 minutes.",
    ],
    params={"rsi_period": 3, "oversold": 15, "overbought": 85, "stop_atr": 1.5, "target_r": 1.0, "time_stop_min": 15},
    order=30,
)
def rsi_pullback(df: pd.DataFrame) -> pd.DataFrame:
    r, rp = df["rsi3"], df["rsi3"].shift()
    ok = after(df)
    long_ = (rp < 15) & (r >= 15) & (df["close"] > df["ema50"]) & ok
    short = (rp > 85) & (r <= 85) & (df["close"] < df["ema50"]) & ok
    out = pd.DataFrame(index=df.index)
    out["signal"] = signals(df.index, long_, short)
    out["stop_dist"] = atr_stop(df, 1.5)
    out["target_dist"] = out["stop_dist"] * 1.0
    out["exit_long"] = r > 80
    out["exit_short"] = r < 20
    out.attrs["max_bars"] = 15
    return out
