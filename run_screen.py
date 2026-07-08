"""
halal_engine.run_screen
=========================
End-to-end pipeline: ticker(s) -> EDGAR fundamentals + Yahoo market data
-> HalalScreener verdict. This is the file you actually run.

Run in an environment with normal internet access:
    python run_screen.py AAPL MSFT JPM XOM

For each ticker it:
  1. Looks up CIK, pulls XBRL fundamentals from SEC EDGAR
  2. Pulls market cap + dividend/share from Yahoo Finance
  3. Applies a first-pass business activity flag from sector/industry
  4. Runs the AAOIFI screening engine
  5. Prints the full breakdown

Business activity is intentionally left partially manual: if
`flagged_prohibited_sector` comes back set, that's treated as prohibited
revenue >= 50% for the engine (a strong assumption -- worth confirming
per company, not blindly trusting). If unset, prohibited_revenue_pct
defaults to 0, which means genuinely mixed-activity companies (a tech
company with a small conventional-lending arm, say) will slip through
this first pass and need the manual review layer your research already
calls for.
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
        sector=market["flagged_prohibited_sector"] or market["sector_raw"] or "unclassified",
        primary_business=market["industry_raw"] or "unknown",
        involves_prohibited=bool(market["flagged_prohibited_sector"]),
        prohibited_revenue_pct=85.0 if market["flagged_prohibited_sector"] else 0.0,
        notes="Auto-flagged from Yahoo sector/industry -- verify manually for mixed-activity companies.",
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
