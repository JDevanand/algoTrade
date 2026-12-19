# Sample data

ICICI Bank (NSE: `ICICIBANK.NS`) price bars from Yahoo Finance, fetched with yfinance 1.0
(`scripts/fetch_sample_data.py`). Times are IST (UTC+05:30).

| File | Bars | Range |
|---|---|---|
| `ICICIBANK_1m.csv` | 1-minute | 2026-11-20 to 2026-12-18 (20 trading days, 7,113 bars) |
| `ICICIBANK_1h.csv` | 1-hour | 2024-12-20 to 2026-12-18 (2 years, 3,416 bars) |

Columns: `Datetime, Open, High, Low, Close, Adj Close, Volume`.

Yahoo Finance only keeps about 30 days of 1-minute history and about 2 years of 1-hour
history, so two years of 1-minute bars would need a broker API (for example ICICI Direct Breeze).
The first bar of each file can show `Volume` 0 because it starts mid-bar.

Refresh with:

```
pip install yfinance pandas
python scripts/fetch_sample_data.py
```
