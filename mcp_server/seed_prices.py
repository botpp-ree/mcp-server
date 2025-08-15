# mcp_server/seed_prices.py
"""
Fetch latest and historical closes from Yahoo Finance and store into the local SQLite DB.
Exports:
- fetch_latest_close_for_tickers(tickers) -> dict[ticker -> (price, timestamp)]
- fetch_historical_for_ticker(ticker, period, interval) -> list[(price, timestamp)]
- store_prices(price_map) -> persists mapping into DB
"""

import os
import logging
from datetime import datetime, timezone
import math
import argparse

import yfinance as yf
import pandas as pd

from .db import SessionLocal, StockPrice, init_db

# Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# local cache to avoid AppData issues (Windows)
CACHE_DIR = os.path.join(os.path.dirname(__file__), "yfinance_cache")
os.makedirs(CACHE_DIR, exist_ok=True)
try:
    yf.set_tz_cache_location(CACHE_DIR)
except Exception:
    pass

DEFAULT_TICKERS = ["AAPL", "MSFT", "GOOG", "AMZN", "TSLA", "META", "INTC", "AMD", "NVDA", "BABA"]

def is_valid_price(v):
    try:
        if v is None:
            return False
        fv = float(v)
        return not math.isnan(fv) and math.isfinite(fv)
    except Exception:
        return False

def fetch_latest_close_for_tickers(tickers):
    tickers = [t.upper() for t in tickers]
    logger.info("Fetching latest closes for: %s", ", ".join(tickers))

    try:
        df = yf.download(
            tickers,
            period="2d",
            interval="1d",
            auto_adjust=False,
            threads=True,
            group_by="ticker",
            progress=False,
        )
    except Exception as e:
        logger.warning("yfinance.download failed: %s", e)
        df = None

    results = {}
    for t in tickers:
        price = None
        ts = datetime.now(timezone.utc)

        try:
            if isinstance(df, pd.DataFrame) and t in df.columns.get_level_values(0):
                sub = df[t]
                if "Close" in sub.columns:
                    close_series = sub["Close"].dropna()
                    if not close_series.empty:
                        price = float(close_series.iloc[-1])
                        ts = close_series.index[-1].to_pydatetime()
            elif isinstance(df, pd.DataFrame) and "Close" in df.columns:
                close_series = df["Close"].dropna()
                if not close_series.empty:
                    price = float(close_series.iloc[-1])
                    ts = close_series.index[-1].to_pydatetime()
        except Exception:
            price = None

        if not is_valid_price(price):
            try:
                tkr = yf.Ticker(t)
                hist = tkr.history(period="2d", interval="1d")
                if isinstance(hist, pd.DataFrame) and "Close" in hist.columns:
                    close_series = hist["Close"].dropna()
                    if not close_series.empty:
                        price = float(close_series.iloc[-1])
                        ts = close_series.index[-1].to_pydatetime()
            except Exception as e:
                logger.debug("Ticker.history fallback failed for %s: %s", t, e)

        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)

        if is_valid_price(price):
            results[t] = (float(price), ts)
            logger.info("Fetched %s -> %s", t, price)
        else:
            logger.warning("No valid price for %s; skipping.", t)

    return results

def fetch_historical_for_ticker(ticker, period="1mo", interval="1d"):
    """
    Fetch historical prices for a ticker.
    Returns list of (price, timestamp)
    """
    ticker = ticker.upper()
    logger.info("Fetching historical prices for %s (%s, %s)", ticker, period, interval)

    try:
        hist = yf.Ticker(ticker).history(period=period, interval=interval)
    except Exception as e:
        logger.error("Failed to fetch history for %s: %s", ticker, e)
        return []

    results = []
    if isinstance(hist, pd.DataFrame) and "Close" in hist.columns:
        for ts, row in hist.iterrows():
            price = row["Close"]
            if is_valid_price(price):
                dt = ts.to_pydatetime()
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                results.append((float(price), dt))

    logger.info("Fetched %d historical points for %s", len(results), ticker)
    return results

def store_prices(price_map):
    """
    price_map: dict of ticker -> (price:float, timestamp:datetime)
    Inserts rows into stock_prices table. Skips invalid entries.
    """
    if not price_map:
        logger.info("No prices to store.")
        return 0

    init_db()
    db = SessionLocal()
    inserted = 0
    try:
        for ticker, (price, ts) in price_map.items():
            if not is_valid_price(price):
                logger.warning("Skipping invalid price for %s: %r", ticker, price)
                continue
            if ts is None:
                ts = datetime.now(timezone.utc)
            entry = StockPrice(ticker=ticker, price=float(price), timestamp=ts)
            db.add(entry)
            inserted += 1
            logger.info("Inserting new ticker %s: %s @ %s", ticker, price, ts.isoformat())

        if inserted:
            db.commit()
            logger.info("Database updated successfully. Inserted rows: %d", inserted)
        else:
            logger.info("No rows inserted.")
        return inserted
    except Exception:
        db.rollback()
        logger.exception("Failed to store prices")
        raise
    finally:
        db.close()

# CLI convenience
def _parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--tickers", nargs="+", help="Space separated tickers")
    p.add_argument("--tickers-file", help="File with one ticker per line")
    p.add_argument("--historical", action="store_true", help="Fetch and store historical data instead of latest")
    p.add_argument("--period", default="1mo", help="Historical period (default: 1mo)")
    p.add_argument("--interval", default="1d", help="Historical interval (default: 1d)")
    return p.parse_args()

def _main():
    args = _parse_args()
    if args.tickers_file:
        if not os.path.exists(args.tickers_file):
            logger.error("Tickers file not found: %s", args.tickers_file)
            return
        with open(args.tickers_file, "r", encoding="utf-8") as fh:
            tickers = [l.strip().upper() for l in fh if l.strip()]
    elif args.tickers:
        tickers = [t.strip().upper() for t in args.tickers]
    else:
        tickers = DEFAULT_TICKERS

    if args.historical:
        total = 0
        for t in tickers:
            hist_points = fetch_historical_for_ticker(t, period=args.period, interval=args.interval)
            pm = {f"{t}_{i}": (p, ts) for i, (p, ts) in enumerate(hist_points)}
            total += store_prices(pm)
        logger.info("Inserted total %d historical rows", total)
    else:
        pm = fetch_latest_close_for_tickers(tickers)
        store_prices(pm)

if __name__ == "__main__":
    _main()
