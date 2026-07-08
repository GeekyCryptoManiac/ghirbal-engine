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

import os
import requests
from typing import Optional

from screener import FinancialData

USER_AGENT = "Daffa Muhammad Daffa Ramadhan muhammaddaffaramadhan1189@gmail.com"
HEADERS = {"User-Agent": USER_AGENT}

TICKER_CIK_URL = "https://www.sec.gov/files/company_tickers.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
FRED_OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"

# Fallback concept lists: SEC XBRL tagging is not perfectly consistent
# across companies/industries, so for each field we try a priority-ordered
# list of concept names and use the first one that has data. Each entry
# also carries the XBRL namespace and unit type to search, since not every
# field lives in "us-gaap" with "USD" units -- see shares_outstanding.
#
# non_compliant_income is NOT in this map. See fetch_non_compliant_income()
# below -- it needs a reported-vs-estimated tiered fallback, not a flat
# concept list. Full research behind every entry here lives in
# DATA_PROVENANCE.md.
CONCEPT_MAP = {
    # total_debt and cash_and_interest_bearing_securities use "mode": "sum"
    # (see fetch_financial_data() below) rather than the fallback/first-
    # match mode every other field uses -- AAOIFI's debt and liquidity
    # ratios are maturity-agnostic: current AND non-current interest-
    # bearing debt both count, same for cash AND all interest-bearing
    # securities regardless of current/non-current classification. Each
    # listed concept is resolved independently, then all non-None results
    # are summed. Verified against AAPL/MSFT 10-Ks -- see DATA_PROVENANCE.md.
    "total_debt": {
        "concepts": [
            "LongTermDebtNoncurrent", "LongTermDebtCurrent", "CommercialPaper",
            "DebtCurrent", "ShortTermBorrowings",
        ],
        "namespace": "us-gaap", "unit": "USD", "mode": "sum",
        # "LongTermDebt" is DELIBERATELY EXCLUDED: verified against both
        # AAPL ($90,678M = $78,328M LongTermDebtNoncurrent + $12,350M
        # LongTermDebtCurrent) and MSFT ($43,151M = $40,152M + $2,999M)
        # that it's already the current+noncurrent combined total, not an
        # additional distinct debt component. Summing it alongside its own
        # components would double-count the current portion.
    },
    "cash_and_interest_bearing_securities": {
        "concepts": [
            "CashAndCashEquivalentsAtCarryingValue", "MarketableSecuritiesCurrent",
            "MarketableSecuritiesNoncurrent", "ShortTermInvestments", "LongTermInvestments",
        ],
        "namespace": "us-gaap", "unit": "USD", "mode": "sum",
        # "CashCashEquivalentsAndShortTermInvestments" is DELIBERATELY
        # EXCLUDED: it's a combined cash+short-term-investments tag (MSFT
        # reports it), which would double-count against the atomic
        # components listed above if summed alongside them.
    },
    "accounts_receivable": {
        "concepts": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"],
        "namespace": "us-gaap", "unit": "USD",
    },
    "total_assets": {
        "concepts": ["Assets"],
        "namespace": "us-gaap", "unit": "USD",
    },
    "total_revenue": {
        "concepts": [
            "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
            "SalesRevenueNet",
        ],
        "namespace": "us-gaap", "unit": "USD",
    },
    "shares_outstanding": {
        # us-gaap has no tag for this concept at all -- confirmed across
        # AAPL/MSFT/JPM (see DATA_PROVENANCE.md). It lives in the "dei"
        # (Document and Entity Information) namespace, in "shares" units.
        "concepts": ["EntityCommonStockSharesOutstanding"],
        "namespace": "dei", "unit": "shares",
    },
}

# Tier 1 for non_compliant_income: verified, currently-reported GROSS tags
# (see DATA_PROVENANCE.md "non_compliant_income" section for how each was
# confirmed against the company's actual filed financial statements).
#
# InvestmentIncomeInterest is DELIBERATELY EXCLUDED from this list. For JPM
# it is a subcomponent already folded into InterestIncomeOperating
# ($28,032M of $193,341M FY2025 "Total interest income") -- summing the two
# would double-count by roughly $18-28B/year. Do not add it back without
# re-reading DATA_PROVENANCE.md first.
NON_COMPLIANT_INCOME_TIER1_CONCEPTS = [
    "InterestIncomeOperating",  # JPM: confirmed == face-financials "Total interest income"
    "InvestmentIncomeNet",      # MSFT: confirmed == "Interest and dividends income" note line
]

# Tier 2 fallback: a reported securities balance used to estimate the
# interest income it likely generated, when no Tier 1 tag resolves.
TIER2_SECURITIES_CONCEPTS = ["MarketableSecuritiesCurrent"]

# Verbatim from SHARIAH_METHODOLOGY_NOTES.md Section 3 -- keep the two
# files in sync if this wording ever changes.
ESTIMATED_SCOPE_NOTE = (
    "This estimate covers only interest/investment income implied by a "
    "reported securities balance. It does NOT include: equity-method "
    "investment income (income from minority-stake investments in other "
    "entities, which may themselves hold interest-bearing assets or engage "
    "in non-compliant activity); finance-lease interest income (interest "
    "income embedded in finance-lease arrangements where the company is a "
    "lessor); or interest embedded in blended \"other income (expense), "
    "net\" lines (some companies report interest/investment income only as "
    "one unlabeled component inside a broader catch-all line, with no "
    "separately disclosed breakdown). These are known gaps requiring "
    "manual review, not amounts silently absorbed into this figure -- see "
    "SHARIAH_METHODOLOGY_NOTES.md Section 3."
)

# Sector profiles: some CONCEPT_MAP assumptions (a single gross-revenue tag,
# a receivables-ratio-equivalent concept) hold for typical non-financial
# filers but break down for depository institutions -- see JPM's purification
# bug in DECISION_LOG.md. This is a SEPARATE axis from the AAOIFI-vs-MSCI-vs-
# SAC standard divergence already documented in ENGINE_DOCUMENTATION.md
# Section 3/4 -- sector drives *tag/denominator* structure regardless of
# which Shariah standard is applied.
#
# SIC codes below are verified against SEC's own official reference
# (https://www.sec.gov/info/edgar/siccodes.htm), not assumed. JPM's actual
# SIC is 6021. Note "6020" is NOT a real SEC SIC code (it doesn't appear on
# the reference list at all) -- 6029 ("Commercial Banks, NEC") is the real
# catch-all, and is used here instead.
SECTOR_PROFILES = {
    "default": {
        "sic_codes": set(),  # matches nothing explicitly; used when no other profile matches
        "revenue_mode": "fallback",       # use CONCEPT_MAP["total_revenue"]["concepts"] as-is
        "revenue_concepts": None,
        "receivables_mode": "fallback",   # use CONCEPT_MAP["accounts_receivable"]["concepts"] as-is
    },
    "depository_institution": {
        "sic_codes": {
            "6021",  # National Commercial Banks (JPM's actual SIC, confirmed)
            "6022",  # State Commercial Banks
            "6029",  # Commercial Banks, NEC
            "6035",  # Savings Institution, Federally Chartered
            "6036",  # Savings Institutions, Not Federally Chartered
        },
        # JPM has no single reported "gross total revenue" tag. Verified
        # against JPM's actual 10-K Consolidated Statement of Income:
        # Noninterest revenue ($87,004M FY2025, == NoninterestIncome) +
        # Interest income ($193,341M FY2025, == InterestIncomeOperating,
        # already fetched separately as non_compliant_income) - Interest
        # expense ($97,898M) = Total net revenue ($182,447M) -- confirming
        # NoninterestIncome + InterestIncomeOperating reconstructs the true
        # GROSS pre-interest-expense-netting revenue figure ($280,345M),
        # consistent with the gross non_compliant_income numerator instead
        # of dividing it by the net-of-expense "Revenues" tag (the bug).
        "revenue_mode": "sum",
        "revenue_concepts": ["NoninterestIncome", "InterestIncomeOperating"],
        # Open question, NOT resolved here: does AAOIFI's receivables ratio
        # filter meaningfully apply to depository institutions at all, or
        # does it need its own bank-specific treatment? This may be a fiqh
        # question as much as a data one -- see DATA_PROVENANCE.md.
        "receivables_mode": "not_applicable",
        "receivables_concepts": None,
    },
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


def get_sic_code(cik: str) -> dict:
    """
    Returns {"sic": "6021", "sic_description": "National Commercial Banks"}
    from SEC's company submissions endpoint -- used to select a sector
    profile from SECTOR_PROFILES.
    """
    url = SUBMISSIONS_URL.format(cik=cik)
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    return {"sic": data.get("sic"), "sic_description": data.get("sicDescription")}


def get_sector_profile(sic_code: Optional[str]) -> dict:
    """Returns the matching SECTOR_PROFILES entry (with its name attached), or "default"."""
    for name, profile in SECTOR_PROFILES.items():
        if name != "default" and sic_code in profile["sic_codes"]:
            return {"name": name, **profile}
    return {"name": "default", **SECTOR_PROFILES["default"]}


def _latest_entry(facts: dict, concept_names: list, namespace: str = "us-gaap", unit: str = "USD") -> Optional[dict]:
    """
    Walk the priority-ordered concept list within the given XBRL namespace
    and return the full most recent reported entry for the given unit type
    (preferring 10-K annual figures, falling back to any form).
    """
    ns_facts = facts.get("facts", {}).get(namespace, {})
    for concept in concept_names:
        node = ns_facts.get(concept)
        if not node:
            continue
        entries = node.get("units", {}).get(unit, [])
        if not entries:
            continue
        annual = [e for e in entries if e.get("form") == "10-K"]
        pool = annual if annual else entries
        latest = max(pool, key=lambda e: e.get("end", ""))
        return latest
    return None


def _latest_value(facts: dict, concept_names: list, namespace: str = "us-gaap", unit: str = "USD") -> Optional[float]:
    """Same lookup as _latest_entry(), but returns just the numeric value."""
    entry = _latest_entry(facts, concept_names, namespace, unit)
    return float(entry["val"]) if entry is not None else None


def _fiscal_year_bounds(facts: dict) -> Optional[tuple]:
    """
    Returns (start_date, end_date) strings for the company's most recent
    annual (10-K) fiscal period, derived from the total_revenue concept
    since that's a duration-type fact carrying both dates. Used to average
    the Tier 2 treasury rate over the company's actual fiscal year rather
    than the calendar year.
    """
    cfg = CONCEPT_MAP["total_revenue"]
    entry = _latest_entry(facts, cfg["concepts"], namespace=cfg["namespace"], unit=cfg["unit"])
    if entry and entry.get("start") and entry.get("end"):
        return entry["start"], entry["end"]
    return None


def fetch_average_treasury_rate(start_date: str, end_date: str) -> float:
    """
    Averages FRED's DTB3 series (3-Month Treasury Bill, secondary market
    rate) between start_date and end_date (YYYY-MM-DD strings) -- used as
    a short-term-rate proxy for Tier 2 non_compliant_income estimation.

    Requires a free FRED API key set as the FRED_API_KEY environment
    variable. Get one at https://fred.stlouis.gov/docs/api/api_key.html
    (free, instant signup) -- this is a separate service from SEC EDGAR
    and Yahoo Finance, and is NOT covered by the USER_AGENT header above.
    """
    api_key = os.environ.get("FRED_API_KEY")
    if not api_key:
        raise EdgarFetchError(
            "FRED_API_KEY environment variable is not set. Get a free key at "
            "https://fred.stlouis.gov/docs/api/api_key.html and set it before "
            "estimating non_compliant_income for a company with no directly "
            "reported Tier 1 tag (see README.md)."
        )
    params = {
        "series_id": "DTB3",
        "api_key": api_key,
        "file_type": "json",
        "observation_start": start_date,
        "observation_end": end_date,
    }
    resp = requests.get(FRED_OBSERVATIONS_URL, params=params, timeout=15)
    resp.raise_for_status()
    observations = resp.json().get("observations", [])
    values = [float(o["value"]) for o in observations if o.get("value") not in (None, ".")]
    if not values:
        raise EdgarFetchError(
            f"FRED returned no usable DTB3 observations between {start_date} and {end_date}."
        )
    average_percent = sum(values) / len(values)
    return average_percent / 100.0  # DTB3 is reported as a percent, e.g. 5.25 -> 0.0525


def fetch_non_compliant_income(facts: dict) -> dict:
    """
    Returns non_compliant_income plus provenance metadata, per the tiered
    approach documented in DATA_PROVENANCE.md and DECISION_LOG.md:
      Tier 1 -- directly reported gross tag (JPM, MSFT confirmed so far).
      Tier 2 -- estimated from a reported securities balance x an average
                short-term treasury rate over the company's fiscal year.
      Tier 4 -- insufficient data; explicitly flagged, never defaulted to 0.
    """
    reported = _latest_value(facts, NON_COMPLIANT_INCOME_TIER1_CONCEPTS)
    if reported is not None:
        return {
            "non_compliant_income": reported,
            "non_compliant_income_source": "reported",
        }

    securities_entry = _latest_entry(facts, TIER2_SECURITIES_CONCEPTS)
    fy_bounds = _fiscal_year_bounds(facts)
    if securities_entry is not None and fy_bounds is not None:
        start, end = fy_bounds
        try:
            rate = fetch_average_treasury_rate(start, end)
        except EdgarFetchError as e:
            return {
                "non_compliant_income": None,
                "insufficient_data": ["non_compliant_income"],
                "insufficient_data_reason": str(e),
            }
        estimated = float(securities_entry["val"]) * rate
        return {
            "non_compliant_income": estimated,
            "non_compliant_income_source": "estimated",
            "estimated_basis": "securities_only",
            "estimated_rate_used": rate,
            "estimated_rate_source": f"FRED DTB3, FY{end[:4]} average",
            "estimated_scope_note": ESTIMATED_SCOPE_NOTE,
        }

    return {
        "non_compliant_income": None,
        "insufficient_data": ["non_compliant_income"],
        "insufficient_data_reason": "No Tier 1 reported tag and no Tier 2 securities-balance tag resolved.",
    }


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
    sic_info = get_sic_code(cik)
    profile = get_sector_profile(sic_info.get("sic"))

    raw = {}
    for field, cfg in CONCEPT_MAP.items():
        if cfg.get("mode") == "sum":
            parts = [
                _latest_value(facts, [concept], namespace=cfg["namespace"], unit=cfg["unit"])
                for concept in cfg["concepts"]
            ]
            resolved = [p for p in parts if p is not None]
            raw[field] = sum(resolved) if resolved else None
        else:
            raw[field] = _latest_value(facts, cfg["concepts"], namespace=cfg["namespace"], unit=cfg["unit"])

    raw["sic_code"] = sic_info.get("sic")
    raw["sic_description"] = sic_info.get("sic_description")
    raw["sector_profile"] = profile["name"]

    # Sector-profile overrides -- see SECTOR_PROFILES above and
    # DECISION_LOG.md for why sector, not just Shariah standard, drives
    # tag/denominator structure.
    if profile["revenue_mode"] == "sum":
        parts = [_latest_value(facts, [concept]) for concept in profile["revenue_concepts"]]
        resolved = [p for p in parts if p is not None]
        raw["total_revenue"] = sum(resolved) if resolved else None

    if profile["receivables_mode"] == "not_applicable":
        # Explicitly None, not 0.0 -- a bank's receivables ratio isn't
        # "known to be zero," it's structurally not measured the same way.
        # See DATA_PROVENANCE.md for the open fiqh/data question this raises.
        raw["accounts_receivable"] = None
        raw["accounts_receivable_not_applicable"] = True
    else:
        raw["accounts_receivable_not_applicable"] = False

    raw.update(fetch_non_compliant_income(facts))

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
    screener expects.

    Every numeric field below preserves None for genuinely missing data
    instead of silently defaulting to 0.0. A company that actually reports
    $0 debt (a cash shell, say) has a real reported 0.0 value in its XBRL
    facts; a field that comes back None means no concept resolved at all --
    conflating the two was a systemic bug (see DECISION_LOG.md), since a
    missing value silently read as a false "0% ratio, PASS" for whichever
    filter depended on it. accounts_receivable additionally distinguishes
    NOT_APPLICABLE (sector-structural, e.g. depository institutions -- see
    SECTOR_PROFILES) from a generic fetch failure (a non-bank company where
    the field genuinely couldn't be resolved); every other field maps a
    missing value straight to the screener's INSUFFICIENT_DATA path.
    """
    receivables_not_applicable = bool(raw.get("accounts_receivable_not_applicable"))
    return FinancialData(
        market_cap=market_cap,
        total_debt=raw.get("total_debt"),
        cash_and_interest_bearing_securities=raw.get("cash_and_interest_bearing_securities"),
        accounts_receivable=None if receivables_not_applicable else raw.get("accounts_receivable"),
        total_assets=raw.get("total_assets"),
        illiquid_assets=raw.get("illiquid_assets"),
        total_revenue=raw.get("total_revenue"),
        non_compliant_income=raw.get("non_compliant_income"),
        shares_outstanding=raw.get("shares_outstanding"),
        annual_dividend_per_share=annual_dividend_per_share,
        non_compliant_income_source=raw.get("non_compliant_income_source"),
        estimated_basis=raw.get("estimated_basis"),
        estimated_rate_used=raw.get("estimated_rate_used"),
        estimated_rate_source=raw.get("estimated_rate_source"),
        estimated_scope_note=raw.get("estimated_scope_note"),
        insufficient_data=raw.get("insufficient_data"),
        insufficient_data_reason=raw.get("insufficient_data_reason"),
        receivables_applicable=not receivables_not_applicable,
    )


if __name__ == "__main__":
    # Smoke test -- will only succeed with real network access to SEC EDGAR.
    print("Fetching ticker->CIK map...")
    tc_map = get_ticker_to_cik_map()
    print(f"Loaded {len(tc_map)} tickers. Example AAPL CIK: {tc_map.get('AAPL')}")

    for ticker in ["AAPL", "MSFT", "JPM"]:
        print(f"\nFetching {ticker} company facts...")
        raw = fetch_financial_data(ticker, tc_map)
        for k, v in raw.items():
            print(f"  {k}: {v}")
