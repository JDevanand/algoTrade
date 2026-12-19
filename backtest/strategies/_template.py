"""Template for a new strategy. Copy this file, don't edit it.

1. Copy to a new file in this folder, e.g. ``backtest/strategies/my_strategy.py``
   (the file name must not start with "_").
2. Change ``key`` to a unique lowercase name, e.g. "my_strategy". This is the
   name you run it by: ``python -m backtest.run_backtests --strategy my_strategy``
3. Write the entry rules in the function. Columns available on ``df``:
   open, high, low, close, volume, vwap, ema9, ema21, ema50, atr, rsi3,
   bb_lower, bb_mid, bb_upper, bb_width, vol_sma20, tod (time of day),
   trend_h, trend_w, trend_m (+1 up, -1 down, 0 neutral).
   Need another indicator? Compute it here from df, or add it to
   ``add_features`` in base.py if several strategies will use it.
4. Rules must only use the current and earlier bars (``.shift()`` to look
   back, never ``.shift(-1)``). The engine fills at the next bar's open.
"""
import pandas as pd

from .base import after, atr_stop, signals, strategy


@strategy(
    key="my_strategy",  # <- unique name used to run it
    name="My strategy",  # <- tab title in the app
    summary="One sentence on the idea.",
    rules=[
        "Long: ...",
        "Short: ...",
        "Stop ..., target ..., time stop ...",
    ],
    params={"stop_atr": 1.5, "target_r": 1.5, "time_stop_min": 30},
)
def my_strategy(df: pd.DataFrame) -> pd.DataFrame:
    long_ = (df["close"] > df["ema21"]) & (df["close"].shift() <= df["ema21"].shift()) & after(df)
    short = (df["close"] < df["ema21"]) & (df["close"].shift() >= df["ema21"].shift()) & after(df)

    out = pd.DataFrame(index=df.index)
    out["signal"] = signals(df.index, long_, short)  # +1 long, -1 short, 0 nothing
    out["stop_dist"] = atr_stop(df, 1.5)  # rupees from entry to stop
    out["target_dist"] = out["stop_dist"] * 1.5  # rupees from entry to target
    # Optional early exits (exit at next bar's open when True):
    # out["exit_long"] = ...
    # out["exit_short"] = ...
    out.attrs["max_bars"] = 30  # time stop in minutes
    return out
