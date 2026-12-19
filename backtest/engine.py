"""Bar-by-bar intraday backtest engine for 1-minute scalping.

Rules that apply to every strategy:

* A signal is computed on a bar's close and filled at the **next bar's open**
  plus slippage. No trade is filled on the bar that produced the signal.
* Stop-loss and target are checked against each later bar's high/low. If both
  are touched in the same minute, the stop is assumed to fill first.
* One position at a time. No new entries after ``last_entry``; an open
  position is squared off at the last close before ``square_off`` (MIS style).
* Position size risks ``risk_per_trade`` of current equity on the stop
  distance, capped at ``max_leverage`` x equity notional.
* Costs follow NSE intraday equity (MIS) charges: brokerage 0.03% capped at
  Rs 20 per order, STT 0.025% on the sell side, exchange 0.00297%, SEBI
  Rs 10/crore, stamp duty 0.003% on the buy side and 18% GST on brokerage +
  exchange + SEBI. Slippage is charged on top of that on both fills.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import time

import numpy as np
import pandas as pd


@dataclass
class EngineConfig:
    capital: float = 1_000_000.0
    risk_per_trade: float = 0.005  # 0.5% of equity at risk per trade
    max_leverage: float = 5.0  # intraday (MIS) margin cap
    brokerage_pct: float = 0.0003
    brokerage_cap: float = 20.0  # Rs per executed order
    stt_sell_pct: float = 0.00025
    exchange_pct: float = 0.0000297
    sebi_pct: float = 0.000001
    stamp_buy_pct: float = 0.00003
    gst_pct: float = 0.18
    slippage_pct_per_side: float = 0.00005  # 0.005%, about one tick on ICICI Bank
    last_entry: time = time(15, 0)
    square_off: time = time(15, 20)
    max_trades_per_day: int = 6

    def to_dict(self) -> dict:
        d = asdict(self)
        d["last_entry"] = self.last_entry.strftime("%H:%M")
        d["square_off"] = self.square_off.strftime("%H:%M")
        return d


def round_trip_costs(cfg: EngineConfig, buy_value: float, sell_value: float) -> float:
    brokerage = min(buy_value * cfg.brokerage_pct, cfg.brokerage_cap) + min(sell_value * cfg.brokerage_pct, cfg.brokerage_cap)
    turnover = buy_value + sell_value
    exchange = turnover * cfg.exchange_pct
    sebi = turnover * cfg.sebi_pct
    gst = (brokerage + exchange + sebi) * cfg.gst_pct
    return brokerage + exchange + sebi + gst + sell_value * cfg.stt_sell_pct + buy_value * cfg.stamp_buy_pct


@dataclass
class Trade:
    side: int
    entry_time: pd.Timestamp
    entry_price: float
    qty: int
    stop: float
    target: float
    exit_time: pd.Timestamp | None = None
    exit_price: float | None = None
    exit_reason: str = ""
    pnl: float = 0.0
    r_multiple: float = 0.0
    costs: float = 0.0
    trend: dict = field(default_factory=dict)


def run(df: pd.DataFrame, cfg: EngineConfig) -> list[Trade]:
    """Simulate trades.

    ``df`` must contain open/high/low/close plus these strategy columns:
    ``signal`` (+1 long, -1 short, 0 none), ``stop_dist`` and ``target_dist``
    (price distances from entry), and optionally ``exit_long`` / ``exit_short``
    (bool, exit at next open). ``df.attrs["max_bars"]`` is a time stop in bars.
    """
    o = df["open"].to_numpy()
    h = df["high"].to_numpy()
    lo = df["low"].to_numpy()
    c = df["close"].to_numpy()
    sig = df["signal"].fillna(0).to_numpy().astype(int)
    sd = df["stop_dist"].to_numpy()
    td = df["target_dist"].to_numpy()
    none = np.zeros(len(df), bool)
    ex_long = df["exit_long"].fillna(False).to_numpy(bool) if "exit_long" in df else none
    ex_short = df["exit_short"].fillna(False).to_numpy(bool) if "exit_short" in df else none
    max_bars = int(df.attrs.get("max_bars", 10**9))
    idx = df.index
    tod = idx.time
    day = idx.date
    trend_cols = [c_ for c_ in ("trend_h", "trend_w", "trend_m") if c_ in df]
    trend_vals = {k: df[k].to_numpy() for k in trend_cols}

    slip = cfg.slippage_pct_per_side
    equity = cfg.capital
    trades: list[Trade] = []
    pos: Trade | None = None
    bars_held = 0
    trades_today: dict = {}

    def close_pos(i: int, price: float, reason: str):
        nonlocal pos, equity
        fill = price * (1 - slip * pos.side)
        gross = (fill - pos.entry_price) * pos.qty * pos.side
        entry_val, exit_val = pos.entry_price * pos.qty, fill * pos.qty
        buy_val, sell_val = (entry_val, exit_val) if pos.side == 1 else (exit_val, entry_val)
        costs = round_trip_costs(cfg, buy_val, sell_val)
        pos.exit_time, pos.exit_price, pos.exit_reason = idx[i], round(fill, 2), reason
        pos.costs = round(costs, 2)
        pos.pnl = round(gross - costs, 2)
        risk = abs(pos.entry_price - pos.stop) * pos.qty
        pos.r_multiple = round(pos.pnl / risk, 3) if risk else 0.0
        equity += pos.pnl
        trades.append(pos)
        pos = None

    n = len(df)
    for i in range(1, n):
        # 1) Manage an open position on this bar.
        if pos is not None:
            bars_held += 1
            if day[i] != day[i - 1]:
                # Should not happen (square-off), but never carry overnight.
                close_pos(i - 1, c[i - 1], "eod")
            elif tod[i] >= cfg.square_off:
                # Broker square-off: exit at the last price before the cut-off.
                # Ignoring bar i also keeps closing-auction prints (e.g. a lone
                # 15:29 bar after a data gap) out of the results.
                close_pos(i - 1, c[i - 1], "eod")
            else:
                hit_stop = lo[i] <= pos.stop if pos.side == 1 else h[i] >= pos.stop
                hit_tgt = h[i] >= pos.target if pos.side == 1 else lo[i] <= pos.target
                if hit_stop:
                    # Gap through the stop fills at the open.
                    px = min(o[i], pos.stop) if pos.side == 1 else max(o[i], pos.stop)
                    close_pos(i, px, "stop")
                elif hit_tgt:
                    px = max(o[i], pos.target) if pos.side == 1 else min(o[i], pos.target)
                    close_pos(i, px, "target")
                elif (ex := (ex_long[i] if pos.side == 1 else ex_short[i])) or bars_held >= max_bars:
                    # Exit decided on this bar's close; fill next open.
                    if i + 1 < n and day[i + 1] == day[i]:
                        close_pos(i + 1, o[i + 1], "signal" if ex else "time")
                    else:
                        close_pos(i, c[i], "eod")
                    continue

        # 2) Look for an entry signalled on bar i, fill at bar i+1 open.
        if pos is None and sig[i] != 0 and i + 1 < n and day[i + 1] == day[i]:
            if tod[i] > cfg.last_entry or trades_today.get(day[i], 0) >= cfg.max_trades_per_day:
                continue
            dist = sd[i]
            if not np.isfinite(dist) or dist <= 0:
                continue
            side = sig[i]
            entry = o[i + 1] * (1 + slip * side)
            qty = int(min(equity * cfg.risk_per_trade / dist, equity * cfg.max_leverage / entry))
            if qty <= 0:
                continue
            pos = Trade(
                side=side,
                entry_time=idx[i + 1],
                entry_price=round(entry, 2),
                qty=qty,
                stop=round(entry - side * dist, 2),
                target=round(entry + side * td[i], 2),
                trend={k.replace("trend_", ""): int(v[i]) for k, v in trend_vals.items()},
            )
            bars_held = 0
            trades_today[day[i]] = trades_today.get(day[i], 0) + 1
            # The fill bar (i+1) is managed on the next loop iteration, so
            # stop/target can trigger after the open of the entry minute.

    if pos is not None:
        close_pos(n - 1, c[n - 1], "eod")
    return trades
