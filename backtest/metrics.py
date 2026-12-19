"""Performance statistics for a list of trades."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .engine import Trade


def trades_frame(trades: list[Trade]) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame(
            columns=["side", "entry_time", "entry_price", "exit_time", "exit_price", "qty", "pnl", "r_multiple", "exit_reason"]
        )
    return pd.DataFrame([t.__dict__ for t in trades])


def summarize(trades: list[Trade], capital: float, days: list) -> dict:
    tf = trades_frame(trades)
    n = len(tf)
    if n == 0:
        return {"trades": 0, "net_pnl": 0.0, "return_pct": 0.0, "win_rate": 0.0, "profit_factor": None,
                "avg_win": 0.0, "avg_loss": 0.0, "expectancy_r": 0.0, "max_drawdown_pct": 0.0,
                "sharpe": None, "avg_hold_min": 0.0, "longs": 0, "shorts": 0, "total_costs": 0.0,
                "best_trade": 0.0, "worst_trade": 0.0, "exit_reasons": {}, "max_consec_losses": 0}
    wins = tf[tf.pnl > 0]
    losses = tf[tf.pnl <= 0]
    gross_win, gross_loss = wins.pnl.sum(), -losses.pnl.sum()
    equity = capital + tf.pnl.cumsum()
    peak = np.maximum.accumulate(np.concatenate([[capital], equity.to_numpy()]))[1:]
    dd = ((equity - peak) / peak).min()
    daily = tf.groupby(pd.to_datetime(tf.exit_time).dt.date).pnl.sum().reindex(days, fill_value=0.0)
    daily_ret = daily / capital
    sharpe = (daily_ret.mean() / daily_ret.std() * math.sqrt(252)) if daily_ret.std() > 0 else None
    hold = (pd.to_datetime(tf.exit_time) - pd.to_datetime(tf.entry_time)).dt.total_seconds() / 60
    streak = best = 0
    for p in tf.pnl:
        streak = streak + 1 if p <= 0 else 0
        best = max(best, streak)
    return {
        "trades": int(n),
        "net_pnl": round(float(tf.pnl.sum()), 2),
        "return_pct": round(float(tf.pnl.sum() / capital * 100), 3),
        "win_rate": round(len(wins) / n * 100, 1),
        "profit_factor": round(float(gross_win / gross_loss), 2) if gross_loss > 0 else None,
        "avg_win": round(float(wins.pnl.mean()), 2) if len(wins) else 0.0,
        "avg_loss": round(float(losses.pnl.mean()), 2) if len(losses) else 0.0,
        "expectancy_r": round(float(tf.r_multiple.mean()), 3),
        "max_drawdown_pct": round(float(dd * 100), 3),
        "sharpe": round(float(sharpe), 2) if sharpe is not None else None,
        "avg_hold_min": round(float(hold.mean()), 1),
        "longs": int((tf.side == 1).sum()),
        "shorts": int((tf.side == -1).sum()),
        "total_costs": round(float(tf.costs.sum()), 2),
        "best_trade": round(float(tf.pnl.max()), 2),
        "worst_trade": round(float(tf.pnl.min()), 2),
        "exit_reasons": {k: int(v) for k, v in tf.exit_reason.value_counts().items()},
        "max_consec_losses": int(best),
    }
