"""
halal_engine.run_screen
=========================
End-to-end pipeline: ticker(s) -> EDGAR fundamentals + Yahoo market data
-> HalalScreener verdict. This is the file you actually run.

Run in an environment with normal internet access:
    python run_screen.py AAPL MSFT JPM XOM

For each ticker it:
  1. Looks up CIK, pulls XBRL fundamentals from SEC EDGAR (including SIC code)
  2. Pulls market cap + dividend/share + raw sector/industry from Yahoo Finance
  3. Runs the AAOIFI screening engine, which does its own SIC + keyword
     business-activity detection (see screener.py PROHIBITED_SIC_RANGES /
     PROHIBITED_KEYWORDS)
  4. Prints the full breakdown

Business activity auto-detection (SIC code + Yahoo sector/industry keyword
match) is a first-pass signal, not a qualitative determination -- a
company can still slip through if its SIC code and Yahoo label are both
generic/ambiguous (see DATA_PROVENANCE.md for confirmed gaps: insurers,
REITs, broker-dealers currently fall outside the depository-institution-
style sector profiles). involves_prohibited/prohibited_revenue_pct are left
at their defaults here (no incidental-revenue percentage can be auto-derived
from public sector/industry labels) -- set them explicitly if you've done
qualitative research finding a specific incidental-revenue percentage for a
mixed-activity company.
"""

import sys

from screener import HalalScreener, BusinessActivity
from edgar_fetcher import get_ticker_to_cik_map, fetch_financial_data, build_financial_data, EdgarFetchError
from market_data import fetch_market_data


def screen_ticker(ticker: str, ticker_cik_map: dict, screener: HalalScreener):
    try:
        edgar_raw = fetch_financial_data(ticker, ticker_cik_map)
    except EdgarFetchError as e:
        print(f"[{ticker}] EDGAR fetch failed: {e}")
        return None

    market = fetch_market_data(ticker)

    if not market.get("market_cap"):
        print(f"[{ticker}] No market cap available -- skipping (can't compute ratios).")
        return None

    financial_data = build_financial_data(
        edgar_raw,
        market_cap=market["market_cap"],
        annual_dividend_per_share=market["annual_dividend_per_share"],
    )

    business_activity = BusinessActivity(
        sector=market["sector_raw"] or "unclassified",
        primary_business=market["industry_raw"] or "unknown",
        involves_prohibited=False,
        prohibited_revenue_pct=0.0,
        notes="Auto-flagged via SIC code + Yahoo sector/industry -- verify manually for mixed-activity companies.",
        sic_code=edgar_raw.get("sic_code"),
        sic_description=edgar_raw.get("sic_description"),
        industry_raw=market["industry_raw"] or "",
    )

    company_name = edgar_raw.get("company_name") or market.get("company_name") or ticker
    return screener.screen_stock(ticker, company_name, business_activity, financial_data)


def main(tickers):
    screener = HalalScreener()
    print("Loading SEC ticker -> CIK map (one-time)...")
    ticker_cik_map = get_ticker_to_cik_map()

    results = []
    for ticker in tickers:
        result = screen_ticker(ticker, ticker_cik_map, screener)
        if result:
            print(result)
            results.append(result)

    print(f"\n\nScreened {len(results)}/{len(tickers)} tickers successfully.")
    return results


if __name__ == "__main__":
    tickers = sys.argv[1:] or ["AAPL", "MSFT", "JPM"]
    main(tickers)
