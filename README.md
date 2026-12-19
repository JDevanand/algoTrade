# algoTrade

Scalping strategy backtests on NSE 1-minute data, with hourly / weekly / monthly
trend confirmation, and a web app to explore the results.

## What's here

| Path | What it is |
|---|---|
| `sample_data/` | ICICI Bank 1-minute (last ~20 trading days) and 1-hour (2 years) bars from Yahoo Finance |
| `backtest/` | Backtest engine, indicators, multi-timeframe trend filter and 5 scalping strategies |
| `frontend/` | React + Vite app: Overview, Trend, and one tab per strategy |
| `tests/` | Unit tests for fills, stop handling, charges and look-ahead safety |

## Strategies

1. **EMA 9/21 + VWAP momentum**: fast/slow EMA cross on the right side of VWAP with above-average volume.
2. **VWAP pullback**: buy dips that tag VWAP in an up-session (sell rallies in a down-session).
3. **RSI(3) pullback**: fade 1-2 bar exhaustion in the direction of EMA50.
4. **Opening range breakout (15 min)**: first break of the 09:15-09:30 range, entries until 11:30.
5. **Bollinger squeeze breakout**: volatility expansion out of a tight band with a volume spike.

Each strategy is run on 1, 3 and 5-minute entry charts and under four trend filters:
none, hourly, hourly + weekly (default), hourly + weekly + monthly. A long is only
taken when the chosen timeframes are UP; a short only when they are DOWN.

| Timeframe | Trend rule |
|---|---|
| Hourly | UP when close > EMA20 > EMA50, DOWN when close < EMA20 < EMA50 |
| Weekly | UP when close > EMA10 and EMA10 rising, DOWN for the mirror case |
| Monthly | UP when close > EMA6, DOWN when below |

Weekly and monthly bars are built from the hourly file and only count once the
week or month has closed, so the filter never looks ahead.

## Backtest assumptions

- Signal on bar close, fill at the next bar's open plus 0.005% slippage.
- Stop and target checked on later bars' high/low; stop wins if both are hit in one bar.
- One position at a time, max 6 trades a day, no entries after 15:00, squared off at 15:20.
- Risk 0.5% of equity per trade on the stop distance, capped at 5x intraday leverage. Capital ₹10,00,000.
- NSE intraday charges: brokerage 0.03% capped at ₹20/order, STT 0.025% on sells,
  exchange 0.00297%, SEBI fee, stamp duty 0.003% on buys, 18% GST.

## Run it

```bash
pip install -r requirements.txt
python -m backtest.run_backtests        # writes frontend/public/data/results.json
python -m pytest -q tests

cd frontend
npm install
npm run dev                             # open http://localhost:5173
```

`frontend/public/data/results.json` is committed, so the app works without re-running
the backtest. Re-run it after changing a strategy or refreshing the sample data.

## Caveat

Twenty trading days of 1-minute data is far too small a sample to prove an edge.
Use these results to check the rules behave as intended, then backtest on a longer
1-minute history (for example from a broker API such as ICICI Direct Breeze) before
trading any of them.
