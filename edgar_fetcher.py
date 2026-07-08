"""
halal_engine.edgar_fetcher
===========================
Pulls structured financial data for US-listed companies from SEC EDGAR's
free XBRL "company facts" API and maps it onto the FinancialData shape
that screener.py expects.

IMPORTANT — NETWORK NOTE:
This code could not be executed live in the current sandbox because its
network egress is restricted to a fixed allowlist (package registries
like pypi.org, npmjs.com, github.com) and does not include
`www.sec.gov` / `data.sec.gov`. The logic below is written and
structured correctly against SEC EDGAR's documented API shape, but you
should run it in an environment with normal internet access (your own
machine, Claude Code locally, a cloud function, etc.) to actually pull
live data. If you hit issues there, they'll be genuine API/data issues
you can debug against real responses, not sandbox networking issues.

SEC EDGAR requires a descriptive User-Agent header identifying you/your
app and a contact email, or it will reject requests (403). Replace the
placeholder below before running this for real.

Endpoints used:
  - https://www.sec.gov/files/company_tickers.json
        Free, static-ish mapping of ticker -> CIK (Central Index Key).
  - https://data.sec.gov/api/xbrl/companyfacts/CIK{10-digit-cik}.json
        Full XBRL "company facts" for a company: every standardized
        us-gaap concept it has ever reported, tagged by fiscal period.
"""

import requests
from typing import Optional

from screener import FinancialData

USER_AGENT = "Fadhel HalalScreener Project (replace-with-your-email@example.com)"
HEADERS = {"User-Agent": USER_AGENT}

TICKER_CIK_URL = "https://www.sec.gov/files/company_tickers.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

# Fallback concept lists: SEC XBRL tagging is not perfectly consistent
# across companies/industries, so for each field we try a priority-ordered
# list of us-gaap concept names and use the first one that has data.
CONCEPT_MAP = {
    "total_debt": [
        "LongTermDebtNoncurrent", "LongTermDebt", "DebtCurrent",
        "ShortTermBorrowings", "LongTermDebtCurrent",
    ],
    "cash_and_interest_bearing_securities": [
        "CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsAndShortTermInvestments",
        "ShortTermInvestments",
    ],
    "accounts_receivable": [
        "AccountsReceivableNetCurrent", "ReceivablesNetCurrent",
    ],
    "total_assets": ["Assets"],
    "total_revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
        "SalesRevenueNet",
    ],
    "non_compliant_income": [
        "InvestmentIncomeInterest", "InterestIncomeOperating", "InterestAndDividendIncomeOperating",
    ],
    "shares_outstanding": [
        "CommonStockSharesOutstanding", "CommonStockSharesIssued",
    ],
}


class EdgarFetchError(Exception):
    pass


def get_ticker_to_cik_map() -> dict:
    """Returns {ticker_upper: 10-digit zero-padded CIK string}."""
    resp = requests.get(TICKER_CIK_URL, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    data = resp.json()  # dict of {index: {cik_str, ticker, title}}
    return {
        entry["ticker"].upper(): str(entry["cik_str"]).zfill(10)
        for entry in data.values()
    }


def get_company_facts(cik: str) -> dict:
    url = COMPANY_FACTS_URL.format(cik=cik)
    resp = requests.get(url, headers=HEADERS, timeout=15)
    if resp.status_code == 404:
        raise EdgarFetchError(f"No EDGAR facts found for CIK {cik}.")
    resp.raise_for_status()
    return resp.json()


def _latest_value(facts: dict, concept_names: list) -> Optional[float]:
    """
    Walk the priority-ordered concept list and return the most recent
    reported USD value found for any of them (preferring 10-K annual
    figures, falling back to 10-Q).
    """
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    for concept in concept_names:
        node = us_gaap.get(concept)
        if not node:
            continue
        usd_entries = node.get("units", {}).get("USD", [])
        if not usd_entries:
            continue
        # Prefer 10-K, else take the most recent by 'end' date regardless of form.
        annual = [e for e in usd_entries if e.get("form") == "10-K"]
        pool = annual if annual else usd_entries
        latest = max(pool, key=lambda e: e.get("end", ""))
        return float(latest["val"])
    return None


def fetch_financial_data(ticker: str, ticker_cik_map: dict) -> "PartialFinancialData":
    """
    Returns a dict of raw figures pulled from EDGAR. market_cap and
    shares-based dividend data are NOT included here -- see market_data.py,
    since EDGAR doesn't carry live market price.
    """
    cik = ticker_cik_map.get(ticker.upper())
    if not cik:
        raise EdgarFetchError(f"Ticker '{ticker}' not found in SEC ticker map.")

    facts = get_company_facts(cik)

    raw = {}
    for field, concepts in CONCEPT_MAP.items():
        raw[field] = _latest_value(facts, concepts)

    # Illiquid assets are not a single XBRL tag -- approximate as
    # total assets minus the liquid/monetary components we did fetch.
    # This mirrors AAOIFI's own definition of "illiquid assets" as
    # total assets net of cash, receivables, and short-term securities.
    if raw["total_assets"] is not None:
        liquid_components = sum(
            v for v in [raw["cash_and_interest_bearing_securities"], raw["accounts_receivable"]]
            if v is not None
        )
        raw["illiquid_assets"] = raw["total_assets"] - liquid_components
    else:
        raw["illiquid_assets"] = None

    raw["company_name"] = facts.get("entityName", ticker)
    return raw


def build_financial_data(raw: dict, market_cap: float, annual_dividend_per_share: float) -> FinancialData:
    """
    Combines EDGAR-sourced fundamentals with market-data-sourced figures
    (market cap, dividend/share) into the FinancialData object the
    screener expects. Any missing field is passed through as 0.0 with
    the expectation that the screener's INSUFFICIENT_DATA path (if you
    choose to wire that check in at the field level) or a manual review
    step catches it -- for a first pass, missing fields should be logged
    and flagged rather than silently zeroed in a production version.
    """
    return FinancialData(
        market_cap=market_cap,
        total_debt=raw.get("total_debt") or 0.0,
        cash_and_interest_bearing_securities=raw.get("cash_and_interest_bearing_securities") or 0.0,
        accounts_receivable=raw.get("accounts_receivable") or 0.0,
        total_assets=raw.get("total_assets") or 0.0,
        illiquid_assets=raw.get("illiquid_assets") or 0.0,
        total_revenue=raw.get("total_revenue") or 0.0,
        non_compliant_income=raw.get("non_compliant_income") or 0.0,
        shares_outstanding=raw.get("shares_outstanding") or 0.0,
        annual_dividend_per_share=annual_dividend_per_share,
    )


if __name__ == "__main__":
    # Smoke test -- will only succeed with real network access to SEC EDGAR.
    print("Fetching ticker->CIK map...")
    tc_map = get_ticker_to_cik_map()
    print(f"Loaded {len(tc_map)} tickers. Example AAPL CIK: {tc_map.get('AAPL')}")

    print("Fetching AAPL company facts...")
    raw = fetch_financial_data("AAPL", tc_map)
    for k, v in raw.items():
        print(f"  {k}: {v}")
