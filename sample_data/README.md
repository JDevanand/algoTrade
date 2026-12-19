# Sample data

NSE price bars from Yahoo Finance, fetched with yfinance 1.0
(`scripts/fetch_sample_data.py`). NSE stock times are IST (UTC+05:30).

| File | Bars | Range |
|---|---|---|
| `ICICIBANK_1m.csv` | 1-minute | 2026-11-20 to 2026-12-18 (20 trading days, 7,113 bars) |
| `ICICIBANK_1h.csv` | 1-hour | 2024-12-20 to 2026-12-18 (2 years, 3,416 bars) |
| `HDFCBANK/HDFCBANK_5m.csv` | 5-minute | 2026-10-21 to 2026-12-18 (41 trading days, 2,975 bars) |
| `HDFCBANK/HDFCBANK_1h.csv` | 1-hour | 2024-12-20 to 2026-12-18 (2 years, 3,414 bars) |
| `EURUSD/EURUSD_5m.csv` | 5-minute | 2026-10-21 to 2026-12-18 (12,064 bars) |
| `EURUSD/EURUSD_1h.csv` | 1-hour | 2024-12-20 to 2026-12-18 (2 years, 12,281 bars) |
| `AUDUSD/AUDUSD_5m.csv` | 5-minute | 2026-10-21 to 2026-12-18 (12,097 bars) |
| `AUDUSD/AUDUSD_1h.csv` | 1-hour | 2024-12-20 to 2026-12-18 (2 years, 12,350 bars) |

Forex pairs (Yahoo `EURUSD=X`, `AUDUSD=X`) trade 24 hours a day, Monday to Friday. Their files are in
**UTC**, prices have 5 decimals, and `Volume` is always 0 because Yahoo has no forex volume.

Columns: `Datetime, Open, High, Low, Close, Adj Close, Volume`.

Yahoo Finance only keeps about 30 days of 1-minute history, about 60 days of 5-minute history
and about 2 years of 1-hour history, so two years of 1- or 5-minute bars would need a broker API (for example ICICI Direct Breeze).
The first bar of each file can show `Volume` 0 because it starts mid-bar.

Refresh with:

```
pip install yfinance pandas
python scripts/fetch_sample_data.py
python scripts/fetch_sample_data.py --ticker HDFCBANK.NS --intervals 5m,1h --subfolder
python scripts/fetch_sample_data.py --ticker EURUSD=X --intervals 5m,1h --subfolder
python scripts/fetch_sample_data.py --ticker AUDUSD=X --intervals 5m,1h --subfolder
```

The backtest app lists every stock that has a `<SYMBOL>_1h.csv` file and an intraday file
(`_1m`, `_2m`, `_5m` or `_15m`), either directly in this folder or in `<SYMBOL>/`. It backtests
on the finest intraday file it finds: 1-minute for ICICI Bank, 5-minute for HDFC Bank.
