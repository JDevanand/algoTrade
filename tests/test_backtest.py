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


def test_strategies_registered_by_name():
    from backtest.strategies import REGISTRY, get

    assert {"ema_vwap", "vwap_pullback", "rsi_pullback", "orb", "bb_squeeze"} <= set(REGISTRY)
    assert "my_strategy" not in REGISTRY  # the template file is not loaded
    with pytest.raises(KeyError):
        get("does_not_exist")


def test_run_one_strategy_keeps_others(tmp_path):
    import json

    from backtest.run_backtests import main

    out = tmp_path / "results.json"
    main(["--out", str(out)])
    main(["--out", str(out), "--strategy", "orb"])
    keys = [s["key"] for s in json.loads(out.read_text())["strategies"]]
    assert keys == ["ema_vwap", "vwap_pullback", "rsi_pullback", "orb", "bb_squeeze"]
    main(["--out", str(out), "--strategy", "orb", "--only"])
    assert [s["key"] for s in json.loads(out.read_text())["strategies"]] == ["orb"]


def test_server_session_lifecycle(tmp_path, monkeypatch):
    import re

    from backtest import server

    monkeypatch.setattr(server, "RUNS_DIR", tmp_path)
    meta = server.create_session("ICICIBANK", ["orb"])
    assert re.fullmatch(r"BT-\d{8}-\d{6}-[0-9a-f]{4}", meta["session_id"])
    assert meta["created_at"].endswith("+05:30") and meta["status"] == "queued"
    done = server.run_session(meta["session_id"])
    assert done["status"] == "done" and done["summary"][0]["key"] == "orb"
    assert (tmp_path / meta["session_id"] / "results.json").exists()
    assert server.list_sessions()[0]["session_id"] == meta["session_id"]
    with pytest.raises(ValueError):
        server.create_session("NOPE", ["orb"])
    with pytest.raises(KeyError):
        server.create_session("ICICIBANK", ["nope"])


def test_stock_in_subfolder_with_5min_bars():
    from backtest.data import available_symbols, load_intraday
    from backtest.run_backtests import run_backtest, timeframes_for

    stocks = {s["symbol"]: s for s in available_symbols()}
    assert stocks["HDFCBANK"]["bar_minutes"] == 5 and stocks["ICICIBANK"]["bar_minutes"] == 1
    assert timeframes_for(1) == [1, 3, 5] and timeframes_for(5) == [5, 15]
    df = load_intraday("HDFCBANK")
    assert (df["available_at"] - df.index).iloc[0].total_seconds() == 300
    from backtest.strategies import get

    res = run_backtest("HDFCBANK", [get("orb")], log=lambda *_: None)
    assert res["bar_minutes"] == 5 and res["timeframes"] == ["5", "15"]
