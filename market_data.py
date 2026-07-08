"""
halal_engine.market_data
==========================
Fetches the pieces EDGAR doesn't carry: live/recent market capitalization
and trailing annual dividend per share, via yfinance. Also surfaces
sector/industry classification as a starting point for the business
activity screen (still needs the manual/curated override list below,
since GICS/Yahoo sector labels are too coarse to catch things like "20%
of this conglomerate's revenue is a conventional insurance subsidiary").

NETWORK NOTE: same caveat as edgar_fetcher.py -- this sandbox blocks
query1/query2.finance.yahoo.com, so this is written-but-unexecuted here.
Run it in an environment with normal internet access.
"""

import yfinance as yf

# Starting point for automatic business-activity flagging. This is
# deliberately conservative and small -- treat it as a first-pass filter
# that still needs the qualitative review your research emphasizes,
# not a replacement for it.
PROHIBITED_SECTOR_KEYWORDS = {
    "banks": "conventional_banking",
    "insurance": "conventional_insurance",
    "beverages—wineries & distilleries": "alcohol",
    "gambling": "gambling",
    "tobacco": "tobacco",
    "credit services": "conventional_financial_services",
}


def fetch_market_data(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    info = t.info  # dict of company overview data

    market_cap = info.get("marketCap")
    dividend_rate = info.get("dividendRate")  # trailing annual dividend/share, USD
    sector = (info.get("sector") or "").lower()
    industry = (info.get("industry") or "").lower()
    long_name = info.get("longName", ticker)

    flagged_sector = None
    for keyword, prohibited_label in PROHIBITED_SECTOR_KEYWORDS.items():
        if keyword in industry or keyword in sector:
            flagged_sector = prohibited_label
            break

    return {
        "company_name": long_name,
        "market_cap": market_cap,
        "annual_dividend_per_share": dividend_rate or 0.0,
        "sector_raw": sector,
        "industry_raw": industry,
        "flagged_prohibited_sector": flagged_sector,
        "business_summary": info.get("longBusinessSummary", ""),
    }


if __name__ == "__main__":
    # Smoke test -- requires real network access to Yahoo Finance.
    for ticker in ["AAPL", "MSFT", "JPM"]:
        print(ticker, fetch_market_data(ticker))
