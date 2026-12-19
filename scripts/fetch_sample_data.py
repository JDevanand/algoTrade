"""Fetch a stock's price history from Yahoo Finance into sample_data/.

Saves <NAME>_1m.csv (1-minute bars, last ~30 days) and <NAME>_1h.csv
(1-hour bars, last ~2 years). NSE is assumed when no suffix is given.

Usage: python scripts/fetch_sample_data.py [--ticker ICICIBANK.NS] [--out sample_data]
Requires: pip install yfinance
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backtest.fetch import fetch  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ticker", default="ICICIBANK.NS")
    p.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "sample_data"))
    args = p.parse_args()
    for line in fetch(args.ticker, Path(args.out)):
        print(line)


if __name__ == "__main__":
    main()
