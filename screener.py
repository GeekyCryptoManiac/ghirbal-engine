"""
halal_engine.screener
======================
Core AAOIFI Shariah Standard No. 21 compliance screening engine.

Implements the five screening filters (not the commonly-cited three):
  1. Business Activity Screen
  2. Debt Ratio Screen
  3. Liquidity Ratio Screen (cash + interest-bearing securities)
  4. Receivables Ratio Screen
  5. Tradability Screen (illiquid / tangible asset requirement)

Plus the mandatory dividend purification (tazkiyah) calculation, which is
an obligation on the shareholder regardless of overall compliance verdict
(a company can pass all five filters and still require partial dividend
purification, because "compliant" means minor/incidental non-compliant
income, not zero).

This module contains NO network calls. It is a pure calculator that takes
already-fetched financial figures and applies AAOIFI logic. Data fetching
lives in edgar_fetcher.py and market_data.py.

Thresholds used below are the commonly-applied AAOIFI Standard No. 21
operationalizations used by most institutional screeners. Exact thresholds
are occasionally interpreted differently by different Shariah boards
(e.g. 30% vs 33% for the tradability filter) -- these are exposed as
constructor parameters so they can be tuned/cited against your own
research summary rather than hardcoded as unquestionable truth.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Verdict(str, Enum):
    COMPLIANT = "COMPLIANT"
    NON_COMPLIANT = "NON_COMPLIANT"
    QUESTIONABLE = "QUESTIONABLE"  # data missing / borderline, needs human review


class FilterResult(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


# Prohibited/non-compliant primary business sectors under AAOIFI Standard 21.
# This is a starting taxonomy -- business activity screening for edge cases
# (e.g. a conglomerate with a small conventional insurance subsidiary)
# still needs qualitative judgment, which is why `involves_prohibited` and
# `prohibited_revenue_pct` are separate fields below rather than a single flag.
PROHIBITED_SECTORS = {
    "conventional_banking",
    "conventional_insurance",
    "alcohol",
    "pork_products",
    "gambling",
    "adult_entertainment",
    "weapons_and_defense",  # some boards permit civilian-use weapons; treat as flaggable
    "tobacco",
    "conventional_financial_services",  # interest-based lending, credit cards
}


@dataclass
class BusinessActivity:
    sector: str
    primary_business: str
    involves_prohibited: bool
    prohibited_revenue_pct: float = 0.0  # % of total revenue from prohibited activity
    notes: str = ""


@dataclass
class FinancialData:
    """
    All monetary figures in the same currency/unit (e.g. all in USD, all
    in millions). market_cap should ideally be a 12-month or 36-month
    average per stricter AAOIFI interpretations; a spot value is an
    acceptable simplification for a first pass.
    """
    market_cap: float
    total_debt: float                       # interest-bearing debt (short + long term)
    cash_and_interest_bearing_securities: float
    accounts_receivable: float
    total_assets: float
    illiquid_assets: float                  # tangible/fixed assets (property, plant, equipment, inventory, etc.)
    total_revenue: float
    non_compliant_income: float             # interest income + any incidental prohibited-activity income
    shares_outstanding: float
    annual_dividend_per_share: float = 0.0


@dataclass
class FilterOutcome:
    name: str
    result: FilterResult
    value: Optional[float]
    threshold: Optional[float]
    detail: str


@dataclass
class ScreeningResult:
    ticker: str
    company_name: str
    verdict: Verdict
    filters: list = field(default_factory=list)
    purification_pct: float = 0.0          # % of dividend that must be donated
    purification_amount_per_share: float = 0.0
    summary: str = ""

    def __str__(self):
        lines = [
            f"\n{'='*68}",
            f"{self.ticker} — {self.company_name}",
            f"{'='*68}",
            f"VERDICT: {self.verdict.value}",
            "",
        ]
        for f in self.filters:
            val = f"{f.value:.2%}" if isinstance(f.value, float) else "N/A"
            thr = f"{f.threshold:.2%}" if isinstance(f.threshold, float) else "N/A"
            lines.append(f"  [{f.result.value:>18}] {f.name:<28} value={val:<8} threshold={thr}")
            if f.detail:
                lines.append(f"                       {f.detail}")
        lines.append("")
        lines.append(f"  Dividend purification required: {self.purification_pct:.2%} of dividend income")
        if self.annual_dividend_note():
            lines.append(f"  {self.annual_dividend_note()}")
        lines.append(f"\n  {self.summary}")
        return "\n".join(lines)

    def annual_dividend_note(self):
        if self.purification_amount_per_share:
            return f"  -> Donate ${self.purification_amount_per_share:.4f} per share held (based on declared dividend/share)"
        return ""


class HalalScreener:
    def __init__(
        self,
        debt_ratio_threshold: float = 0.30,
        liquidity_ratio_threshold: float = 0.30,
        receivables_ratio_threshold: float = 0.30,
        tradability_threshold: float = 0.30,   # illiquid assets / total assets, min required
        business_activity_threshold: float = 0.05,
    ):
        self.debt_ratio_threshold = debt_ratio_threshold
        self.liquidity_ratio_threshold = liquidity_ratio_threshold
        self.receivables_ratio_threshold = receivables_ratio_threshold
        self.tradability_threshold = tradability_threshold
        self.business_activity_threshold = business_activity_threshold

    def screen_stock(
        self,
        ticker: str,
        company_name: str,
        business_activity: BusinessActivity,
        financial_data: FinancialData,
    ) -> ScreeningResult:
        filters = []

        # --- Filter 1: Business Activity Screen -----------------------
        if business_activity.sector.lower().replace(" ", "_") in PROHIBITED_SECTORS and \
           business_activity.prohibited_revenue_pct >= 50:
            ba_result = FilterResult.FAIL
            ba_detail = f"Primary business is in a prohibited sector ({business_activity.sector})."
        elif business_activity.prohibited_revenue_pct > self.business_activity_threshold * 100:
            ba_result = FilterResult.FAIL
            ba_detail = (f"Incidental prohibited-activity revenue "
                         f"({business_activity.prohibited_revenue_pct:.1f}%) exceeds "
                         f"{self.business_activity_threshold:.0%} threshold.")
        else:
            ba_result = FilterResult.PASS
            ba_detail = business_activity.notes or "Core business activity is permissible."

        filters.append(FilterOutcome(
            "Business Activity", ba_result,
            business_activity.prohibited_revenue_pct / 100 if business_activity.prohibited_revenue_pct else 0.0,
            self.business_activity_threshold, ba_detail,
        ))

        # --- Filter 2: Debt Ratio --------------------------------------
        debt_ratio = self._safe_div(financial_data.total_debt, financial_data.market_cap)
        filters.append(self._ratio_filter(
            "Debt Ratio", debt_ratio, self.debt_ratio_threshold,
            "interest-bearing debt / market cap",
        ))

        # --- Filter 3: Liquidity Ratio (cash + interest-bearing sec.) --
        liquidity_ratio = self._safe_div(
            financial_data.cash_and_interest_bearing_securities, financial_data.market_cap
        )
        filters.append(self._ratio_filter(
            "Liquidity Ratio", liquidity_ratio, self.liquidity_ratio_threshold,
            "(cash + interest-bearing securities) / market cap",
        ))

        # --- Filter 4: Receivables Ratio (commonly overlooked) ---------
        receivables_ratio = self._safe_div(financial_data.accounts_receivable, financial_data.market_cap)
        filters.append(self._ratio_filter(
            "Receivables Ratio", receivables_ratio, self.receivables_ratio_threshold,
            "accounts receivable / market cap",
        ))

        # --- Filter 5: Tradability Screen (commonly overlooked) --------
        tradability_ratio = self._safe_div(financial_data.illiquid_assets, financial_data.total_assets)
        if tradability_ratio >= self.tradability_threshold:
            trad_result = FilterResult.PASS
            trad_detail = "Sufficient tangible/illiquid assets — shares may be traded at market price."
        else:
            trad_result = FilterResult.FAIL
            trad_detail = ("Company is predominantly liquid assets (cash/receivables) — "
                            "AAOIFI requires trading at par value, not market price, below this threshold.")
        filters.append(FilterOutcome(
            "Tradability", trad_result, tradability_ratio, self.tradability_threshold, trad_detail,
        ))

        # --- Overall verdict ---------------------------------------------
        if any(f.result == FilterResult.INSUFFICIENT_DATA for f in filters):
            verdict = Verdict.QUESTIONABLE
            summary = "Insufficient data to reach a confident verdict — flagged for manual review."
        elif any(f.result == FilterResult.FAIL for f in filters):
            verdict = Verdict.NON_COMPLIANT
            failed = [f.name for f in filters if f.result == FilterResult.FAIL]
            summary = f"Fails: {', '.join(failed)}."
        else:
            verdict = Verdict.COMPLIANT
            summary = "Passes all five AAOIFI screening filters."

        # --- Dividend purification (mandatory regardless of verdict) -----
        purification_pct = self._safe_div(financial_data.non_compliant_income, financial_data.total_revenue)
        purification_amount = purification_pct * financial_data.annual_dividend_per_share

        return ScreeningResult(
            ticker=ticker,
            company_name=company_name,
            verdict=verdict,
            filters=filters,
            purification_pct=purification_pct,
            purification_amount_per_share=purification_amount,
            summary=summary,
        )

    def _ratio_filter(self, name, value, threshold, formula_desc) -> FilterOutcome:
        if value is None:
            return FilterOutcome(name, FilterResult.INSUFFICIENT_DATA, None, threshold,
                                  f"Missing data for {formula_desc}.")
        result = FilterResult.PASS if value <= threshold else FilterResult.FAIL
        detail = f"{formula_desc} = {value:.2%} (threshold: <= {threshold:.0%})"
        return FilterOutcome(name, result, value, threshold, detail)

    @staticmethod
    def _safe_div(numerator, denominator):
        if denominator in (None, 0):
            return None
        return numerator / denominator
