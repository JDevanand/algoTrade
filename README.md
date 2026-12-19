# algoTrade

Scalping strategy backtests on NSE 1-minute data, with hourly / weekly / monthly
trend confirmation, and a web app to explore the results.

## What's here

| Path | What it is |
|---|---|
| `sample_data/` | ICICI Bank 1-minute (~20 trading days) and HDFC Bank 5-minute (~41 trading days) bars, plus 2 years of 1-hour bars for each |
| `backtest/` | Backtest engine, indicators and multi-timeframe trend filter |
| `backtest/strategies/` | One file per saved strategy, plus `_template.py` for new ones |
| `backtest/server.py` | Local server the app uses to list stocks/strategies and run backtests as sessions |
| `frontend/` | React + Vite app: left pane to run backtests, Overview, Trend, and one tab per strategy |
| `start.bat` / `start.sh` | One-click start: install, build, run the server, open the app |
| `tests/` | Unit tests for fills, stop handling, charges and look-ahead safety |

## Strategies

1. **EMA 9/21 + VWAP momentum**: fast/slow EMA cross on the right side of VWAP with above-average volume.
2. **VWAP pullback**: buy dips that tag VWAP in an up-session (sell rallies in a down-session).
3. **RSI(3) pullback**: fade 1-2 bar exhaustion in the direction of EMA50.
4. **Opening range breakout (15 min)**: first break of the 09:15-09:30 range, entries until 11:30.
5. **Bollinger squeeze breakout**: volatility expansion out of a tight band with a volume spike.

Each strategy is run on 1, 3 and 5-minute entry charts (5 and 15-minute for stocks with 5-minute data) and under four trend filters:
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

## Add your own strategy

1. Copy the template to a new file named after your strategy:
   ```bash
   cp backtest/strategies/_template.py backtest/strategies/my_strategy.py
   ```
2. In the new file, set a unique `key` (lowercase, e.g. `"my_strategy"`), a `name` for the
   app tab, and write the entry, stop and target rules. The template lists every column
   you can use. Any file in `backtest/strategies/` not starting with `_` is loaded automatically.
3. Run it by name and look at it in the app:
   ```bash
   python -m backtest.run_backtests --strategy my_strategy
   cd frontend && npm run dev
   ```
4. Commit the new file so it's saved in the repo for next time.

Running strategies later:

```bash
python -m backtest.run_backtests --list                        # every saved strategy
python -m backtest.run_backtests --strategy my_strategy        # just this one
python -m backtest.run_backtests -s orb -s my_strategy         # several
python -m backtest.run_backtests --strategy my_strategy --only # app shows only this one
python -m backtest.run_backtests                               # all of them
```

Running named strategies refreshes only their tabs and keeps the others' results.

## Run it

### The app (recommended)

Windows: double-click **`start.bat`** in the repo folder (macOS/Linux: `./start.sh`).
It installs the Python and Node packages if needed, builds the app, starts the local
backtest server and opens http://localhost:8000. Keep the window open while you use it.

In the app's left pane:

- **Stocks**: every stock with data in `sample_data/` (or `sample_data/<SYMBOL>/`). Backtests use the
  finest bars available: 1-minute data is tested on 1/3/5-minute charts, 5-minute data on 5/15-minute charts. Type an NSE ticker (e.g. `HDFCBANK`)
  and press **Add** to download its 1-minute and 1-hour data from Yahoo Finance.
- **Strategies**: every strategy in `backtest/strategies/`. A new strategy file shows up
  after **Reload strategy list**, no restart needed.
- **Run backtest**: starts a run and gives it a session id such as
  `BT-20261219-141629-41ac` (IST date and time plus a random suffix).
- **Sessions**: every past run with its session id, date and time (IST) and status.
  Click one to see its results. Runs are saved in `runs/<session id>/` on your PC.

Requirements: Python 3.10+ and Node.js 18+ on PATH.

### Command line

```bash
pip install -r requirements.txt
python -m backtest.run_backtests        # writes frontend/public/data/results.json
python -m pytest -q tests
python -m backtest.server               # API + built app on http://localhost:8000
```

For frontend development run `python -m backtest.server` and, in another terminal,
`cd frontend && npm run dev` (http://localhost:5173, API calls are proxied to the server).
Without the server, the app shows the bundled `results.json` sample.

## Caveat

Twenty trading days of 1-minute data is far too small a sample to prove an edge.
Use these results to check the rules behave as intended, then backtest on a longer
1-minute history (for example from a broker API such as ICICI Direct Breeze) before
trading any of them.
