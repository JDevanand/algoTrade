"""Run scalping strategies on the sample data and write results JSON for the app.

Usage:
    python -m backtest.run_backtests --list                     # show saved strategies
    python -m backtest.run_backtests                            # run all of them
    python -m backtest.run_backtests --strategy vwap_pullback   # run one by name
    python -m backtest.run_backtests --strategy orb --strategy ema_vwap
    python -m backtest.run_backtests --strategy orb --only      # app shows just these

Running named strategies updates only those tabs in the results file and keeps
the other strategies' results, unless --only is given.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .data import ROOT, load_hourly, load_intraday, resample
from .engine import EngineConfig, run
from .metrics import summarize, trades_frame
from .strategies import FILTER_MODES, PRIMARY_MODE, add_features, all_strategies, apply_trend_filter, get
from .trend import attach_trend, hourly_trend, monthly_trend, weekly_trend

# Entry charts to test, in minutes. Each run uses the ones that are whole
# multiples of the stock's finest bar size (1-minute data: 1/3/5, 5-minute: 5/15).
CANDIDATE_TIMEFRAMES = (1, 3, 5, 15)
MAX_TIMEFRAMES = 3


def timeframes_for(bar_minutes: int) -> list[int]:
    tfs = [t for t in CANDIDATE_TIMEFRAMES if t >= bar_minutes and t % bar_minutes == 0]
    return tfs[:MAX_TIMEFRAMES]


def _ts(t) -> int:
    """Chart time: IST wall-clock as a UTC epoch, so charts show IST times."""
    t = pd.Timestamp(t)
    return int(t.tz_localize(None).timestamp())


def _trade_rows(trades) -> list[dict]:
    rows = []
    for t in trades:
        rows.append(
            {
                "side": "LONG" if t.side == 1 else "SHORT",
                "entry_time": t.entry_time.strftime("%Y-%m-%d %H:%M"),
                "exit_time": t.exit_time.strftime("%Y-%m-%d %H:%M"),
                "entry_ts": _ts(t.entry_time),
                "exit_ts": _ts(t.exit_time),
                "entry_price": t.entry_price,
                "exit_price": t.exit_price,
                "stop": t.stop,
                "target": t.target,
                "qty": t.qty,
                "pnl": t.pnl,
                "r": t.r_multiple,
                "costs": t.costs,
                "exit_reason": t.exit_reason,
                "trend": t.trend,
            }
        )
    return rows


def _equity(trades, capital: float, start_ts: int) -> list[dict]:
    eq = capital
    pts = [{"time": start_ts, "value": round(eq, 2)}]
    for t in trades:
        eq += t.pnl
        ts = _ts(t.exit_time)
        if pts and pts[-1]["time"] >= ts:
            ts = pts[-1]["time"] + 1
        pts.append({"time": ts, "value": round(eq, 2)})
    return pts


def _daily(trades, days) -> list[dict]:
    tf = trades_frame(trades)
    if tf.empty:
        s = pd.Series(0.0, index=days)
    else:
        s = tf.groupby(pd.to_datetime(tf.exit_time).dt.date).pnl.sum().reindex(days, fill_value=0.0)
    return [{"date": str(d), "pnl": round(float(v), 2)} for d, v in s.items()]


def _trend_context(minute: pd.DataFrame, hourly: pd.DataFrame) -> dict:
    lbl = {1: "UP", -1: "DOWN", 0: "NEUTRAL"}
    days = []
    for d, g in minute.groupby(minute.index.date):
        h = g["trend_h"].value_counts(normalize=True)
        days.append(
            {
                "date": str(d),
                "hourly_up_pct": round(float(h.get(1, 0) * 100), 1),
                "hourly_down_pct": round(float(h.get(-1, 0) * 100), 1),
                "weekly": lbl[int(g["trend_w"].iloc[-1])],
                "monthly": lbl[int(g["trend_m"].iloc[-1])],
                "open": float(g["open"].iloc[0]),
                "close": float(g["close"].iloc[-1]),
            }
        )

    def series(df, close_col, ema_col, state_col, n):
        df = df.dropna(subset=[ema_col]).tail(n)
        return [
            {"date": i.strftime("%Y-%m-%d"), "close": round(float(r[close_col]), 2),
             "ema": round(float(r[ema_col]), 2), "state": lbl[int(r[state_col])]}
            for i, r in df.iterrows()
        ]

    w = weekly_trend(hourly)
    m = monthly_trend(hourly)
    hc = hourly_trend(hourly).join(hourly["close"])
    hc = hc[hc.index >= minute.index[0].normalize() - pd.Timedelta(days=10)]
    return {
        "days": days,
        "weekly": series(w, "w_close", "w_ema10", "trend_w", 40),
        "monthly": series(m, "m_close", "m_ema6", "trend_m", 24),
        "hourly": [
            {"time": _ts(i), "close": round(float(r["close"]), 2), "ema20": round(float(r["h_ema20"]), 2),
             "ema50": round(float(r["h_ema50"]), 2), "state": lbl[int(r["trend_h"])]}
            for i, r in hc.iterrows()
        ],
        "rules": {
            "hourly": "UP when close > EMA20 > EMA50, DOWN when close < EMA20 < EMA50, else NEUTRAL.",
            "weekly": "UP when weekly close > EMA10 and EMA10 is rising, DOWN for the mirror case.",
            "monthly": "UP when monthly close > EMA6, DOWN when below.",
            "timing": "Weekly and monthly states switch only after the week/month has closed, so no look-ahead.",
        },
    }


def run_backtest(symbol: str, selected=None, log=print) -> dict:
    """Backtest ``selected`` strategies (default: all) on ``symbol``; return the results dict."""
    selected = selected or all_strategies()
    cfg = EngineConfig()
    minute = load_intraday(symbol)
    bar_minutes = minute.attrs["bar_minutes"]
    timeframes = timeframes_for(bar_minutes)
    hourly = load_hourly(symbol)

    frames = {}
    for tf in timeframes:
        bars = minute if tf == bar_minutes else resample(minute, f"{tf}min")
        frames[tf] = add_features(attach_trend(bars, hourly))
    df = frames[bar_minutes]
    days = sorted(set(df.index.date))
    start_ts = _ts(df.index[0])

    first_open, last_close = float(df["open"].iloc[0]), float(df["close"].iloc[-1])
    bh_ret = (last_close / first_open - 1) * 100

    strategies = [
        {"key": s.key, "name": s.name, "summary": s.summary, "rules": s.rules, "params": s.params, "runs": {}}
        for s in selected
    ]
    for tf, fdf in frames.items():
        for s, out in zip(selected, strategies):
            raw = s.fn(fdf)
            # Time stops are defined in minutes; convert to bars of this timeframe.
            attrs = {"max_bars": max(2, raw.attrs["max_bars"] // tf)}
            runs = {"raw_setups": {"long": int((raw["signal"] == 1).sum()), "short": int((raw["signal"] == -1).sum())}}
            for mode in FILTER_MODES:
                sig = apply_trend_filter(fdf, raw, mode)
                bt = fdf[["open", "high", "low", "close", "trend_h", "trend_w", "trend_m"]].join(sig)
                bt.attrs = attrs
                trades = run(bt, cfg)
                runs[mode] = {
                    "metrics": summarize(trades, cfg.capital, days),
                    "equity": _equity(trades, cfg.capital, start_ts),
                    "daily": _daily(trades, days),
                    "trades": _trade_rows(trades),
                }
            out["runs"][str(tf)] = runs
            m = runs[PRIMARY_MODE]["metrics"]
            log(f"{tf}m {s.name:33s} trades={m['trades']:4d} net={m['net_pnl']:>10,.0f} "
                  f"win%={m['win_rate']:5.1f} PF={m['profit_factor']}")

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "symbol": symbol,
        "exchange": "NSE",
        "bar_minutes": bar_minutes,
        "timeframes": [str(t) for t in timeframes],
        "primary_timeframe": str(bar_minutes),
        "period": {"start": str(days[0]), "end": str(days[-1]), "trading_days": len(days), "bars": len(df)},
        "config": cfg.to_dict(),
        "filter_modes": FILTER_MODES,
        "primary_mode": PRIMARY_MODE,
        "benchmark": {"buy_hold_return_pct": round(bh_ret, 3), "first_open": first_open, "last_close": last_close},
        "trend": _trend_context(df, hourly),
        "candles": {
            str(tf): [
                [_ts(i), round(r.open, 2), round(r.high, 2), round(r.low, 2), round(r.close, 2), int(r.volume),
                 round(float(r.vwap), 2)]
                for i, r in f[["open", "high", "low", "close", "volume", "vwap"]].iterrows()
            ]
            for tf, f in frames.items()
        },
        "strategies": strategies,
    }
    return result


def main(argv=None) -> Path:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="ICICIBANK")
    ap.add_argument("--out", default=str(ROOT / "frontend" / "public" / "data" / "results.json"))
    ap.add_argument("--strategy", "-s", action="append", metavar="KEY",
                    help="strategy key to run (repeatable); default: all saved strategies")
    ap.add_argument("--only", action="store_true",
                    help="write only the strategies run now, dropping others from the results file")
    ap.add_argument("--list", action="store_true", help="list saved strategies and exit")
    args = ap.parse_args(argv)

    if args.list:
        for st in all_strategies():
            print(f"{st.key:20s} {st.name}")
        return None
    try:
        selected = [get(k) for k in args.strategy] if args.strategy else all_strategies()
    except KeyError as e:
        ap.error(e.args[0])

    result = run_backtest(args.symbol, selected)
    strategies = result["strategies"]
    out = Path(args.out)
    if args.strategy and not args.only and out.exists():
        # Keep earlier results for strategies not run this time, if they came
        # from the same symbol and period.
        old = json.loads(out.read_text())
        if old.get("symbol") == result["symbol"] and old.get("period") == result["period"]:
            fresh = {x["key"] for x in strategies}
            kept = [x for x in old.get("strategies", []) if x["key"] not in fresh]
            order = {st.key: i for i, st in enumerate(all_strategies())}
            result["strategies"] = sorted(kept + strategies, key=lambda x: order.get(x["key"], 10**6))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, separators=(",", ":")))
    print(f"Wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return out


if __name__ == "__main__":
    main()
