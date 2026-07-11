"""
halal_engine.market_data
==========================
Fetches the pieces EDGAR doesn't carry: live/recent market capitalization
and trailing annual dividend per share, via yfinance. Also surfaces raw
sector/industry classification strings as an input to the business
activity screen.

This module deliberately does NOT classify anything itself -- it returns
raw sector_raw/industry_raw strings only. The actual prohibited-sector
detection (SIC-code check + keyword check against these raw strings) lives
in screener.py (PROHIBITED_SIC_RANGES / PROHIBITED_KEYWORDS), alongside the
rest of the AAOIFI screening logic, so classification isn't split across
two files. This module used to do its own keyword matching directly; that
logic moved to screener.py so it could be combined with the SIC-code
signal in one place -- see DECISION_LOG.md.

NETWORK NOTE: same caveat as edgar_fetcher.py -- this sandbox blocks
query1/query2.finance.yahoo.com, so this is written-but-unexecuted here.
Run it in an environment with normal internet access.
"""

import yfinance as yf


def fetch_market_data(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    info = t.info  # dict of company overview data

    market_cap = info.get("marketCap")
    dividend_rate = info.get("dividendRate")  # trailing annual dividend/share, USD
    sector = (info.get("sector") or "").lower()
    industry = (info.get("industry") or "").lower()
    long_name = info.get("longName", ticker)

    return {
        "company_name": long_name,
        "market_cap": market_cap,
        "annual_dividend_per_share": dividend_rate or 0.0,
        "sector_raw": sector,
        "industry_raw": industry,
        "business_summary": info.get("longBusinessSummary", ""),
    }


if __name__ == "__main__":
    # Smoke test -- requires real network access to Yahoo Finance.
    for ticker in ["AAPL", "MSFT", "JPM"]:
        print(ticker, fetch_market_data(ticker))
