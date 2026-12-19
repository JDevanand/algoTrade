import pandas as pd
import pytest

from backtest.data import load_hourly, load_minute
from backtest.engine import EngineConfig, round_trip_costs, run
from backtest.trend import attach_trend, weekly_trend


@pytest.fixture(scope="module")
def data():
    return load_minute(), load_hourly()


def test_weekly_trend_has_no_lookahead(data):
    minute, hourly = data
    out = attach_trend(minute, hourly)
    weekly = weekly_trend(hourly)
    # On a Wednesday the weekly state must equal the state of the *previous* week.
    wed = out[out.index.dayofweek == 2].iloc[100]
    prev_week = weekly[weekly.index < wed.name.normalize() - pd.Timedelta(days=2)].iloc[-1]
    assert wed["trend_w"] == prev_week["trend_w"]


def _bars(prices, start="2026-12-01 10:00"):
    idx = pd.date_range(start, periods=len(prices), freq="1min", tz="Asia/Kolkata")
    df = pd.DataFrame({"open": prices, "high": prices, "low": prices, "close": prices}, index=idx)
    df["signal"] = 0
    df["stop_dist"] = 1.0
    df["target_dist"] = 2.0
    return df


def test_entry_fills_next_open_and_hits_target():
    df = _bars([100, 100, 101, 102, 103, 104])
    df.iloc[1, df.columns.get_loc("signal")] = 1
    cfg = EngineConfig(slippage_pct_per_side=0.0)
    (t,) = run(df, cfg)
    assert t.entry_time == df.index[2] and t.entry_price == 101
    assert t.exit_reason == "target" and t.exit_price == 103


def test_stop_wins_when_both_touched():
    df = _bars([100, 100, 100, 100])
    df.loc[df.index[3], ["high", "low"]] = [105, 95]
    df.iloc[1, df.columns.get_loc("signal")] = 1
    (t,) = run(df, EngineConfig(slippage_pct_per_side=0.0))
    assert t.exit_reason == "stop" and t.pnl < 0


def test_costs_reasonable():
    cfg = EngineConfig()
    # Rs 10 lakh round trip: about Rs 350 with brokerage capped at Rs 20/order.
    c = round_trip_costs(cfg, 1_000_000, 1_000_000)
    assert 300 < c < 400
