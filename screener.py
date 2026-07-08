"""
halal_engine.screener
======================
Core AAOIFI Shariah Standard No. 21 compliance screening engine.

Implements six screening filters (not all of them AAOIFI-native -- see
SHARIAH_METHODOLOGY_NOTES.md Section 1 for per-filter provenance):
  1. Business Activity Screen (AAOIFI)
  2. Debt Ratio Screen (AAOIFI)
  3. Liquidity Ratio Screen (cash + interest-bearing securities) (AAOIFI)
  4. Receivables Ratio Screen (MSCI-derived, not AAOIFI)
  5. Tradability Screen (illiquid / tangible asset requirement) (AAOIFI, pre-Standard-59)
  6. Non-Permissible Income Ratio Screen (AAOIFI) -- non-compliant income
     / total revenue must be <=5%; this is the same ratio the dividend
     purification calculation below uses, now also gated as a pass/fail
     filter rather than only feeding purification math.

Plus the mandatory dividend purification (tazkiyah) calculation, which is
an obligation on the shareholder regardless of overall compliance verdict
(a company can pass every filter and still require partial dividend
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
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"   # filter applies, but required data couldn't be fetched -- a real basis for QUESTIONABLE
    NOT_APPLICABLE = "NOT_APPLICABLE"         # filter structurally doesn't apply to this company's sector -- excluded entirely from verdict aggregation, never a basis for QUESTIONABLE on its own
    LOW_CONFIDENCE = "LOW_CONFIDENCE"         # data exists and a ratio was computed, but it rests on an ESTIMATED (not reported) figure landing close enough to the threshold that the estimate's margin of error could flip the result -- a real basis for QUESTIONABLE, distinct from INSUFFICIENT_DATA (which means no figure at all)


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
    # market_cap is the one field guaranteed non-None -- run_screen.py skips
    # a ticker entirely rather than call build_financial_data() without it.
    # Every other field is Optional: None means "no data resolved," NOT a
    # real reported zero -- see DECISION_LOG.md.
    market_cap: float
    total_debt: Optional[float]                       # interest-bearing debt (short + long term)
    cash_and_interest_bearing_securities: Optional[float]
    accounts_receivable: Optional[float]
    total_assets: Optional[float]
    illiquid_assets: Optional[float]                  # tangible/fixed assets (property, plant, equipment, inventory, etc.)
    total_revenue: Optional[float]
    non_compliant_income: Optional[float]   # interest income + any incidental prohibited-activity income; None means insufficient data, NOT zero -- see DECISION_LOG.md
    shares_outstanding: Optional[float]
    annual_dividend_per_share: float = 0.0
    # Provenance metadata for non_compliant_income -- see DATA_PROVENANCE.md
    # and DECISION_LOG.md. All optional/None by default so existing callers
    # (e.g. test_screener_offline.py) that don't set them are unaffected.
    non_compliant_income_source: Optional[str] = None   # "reported" | "estimated"
    estimated_basis: Optional[str] = None               # e.g. "securities_only"
    estimated_rate_used: Optional[float] = None
    estimated_rate_source: Optional[str] = None
    estimated_scope_note: Optional[str] = None
    insufficient_data: Optional[list] = None            # e.g. ["non_compliant_income"]
    insufficient_data_reason: Optional[str] = None
    # Whether the Receivables Ratio filter is meaningful for this company's
    # sector. False for depository institutions (see SECTOR_PROFILES in
    # edgar_fetcher.py) -- whether AAOIFI's receivables ratio should even
    # apply to banks is an open question, not resolved by this flag; it
    # only prevents a missing value from silently reading as a 0% pass.
    receivables_applicable: bool = True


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
    purification_pct: Optional[float] = 0.0          # % of dividend that must be donated; None if genuinely uncomputable
    purification_amount_per_share: Optional[float] = 0.0
    summary: str = ""
    # Provenance for purification_pct, carried through from FinancialData so
    # it survives to whatever consumes ScreeningResult (CLI output, a future
    # extension badge, etc.) -- see DATA_PROVENANCE.md / DECISION_LOG.md.
    non_compliant_income_source: Optional[str] = None   # "reported" | "estimated"
    estimated_basis: Optional[str] = None
    estimated_rate_used: Optional[float] = None
    estimated_rate_source: Optional[str] = None
    estimated_scope_note: Optional[str] = None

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
        if self.purification_pct is None:
            lines.append("  Dividend purification: INSUFFICIENT DATA to compute "
                          "(non-compliant income or total revenue missing).")
        else:
            annotation = " [ESTIMATED — see estimated_scope_note / DATA_PROVENANCE.md]" \
                if self.non_compliant_income_source == "estimated" else ""
            lines.append(f"  Dividend purification required: {self.purification_pct:.2%} "
                          f"of dividend income{annotation}")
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
        income_ratio_threshold: float = 0.05,           # AAOIFI non-permissible income ratio gate
        income_ratio_confidence_band: float = 0.02,     # +/- around the threshold; see SHARIAH_METHODOLOGY_NOTES.md for why this is symmetric and provisional
    ):
        self.debt_ratio_threshold = debt_ratio_threshold
        self.liquidity_ratio_threshold = liquidity_ratio_threshold
        self.receivables_ratio_threshold = receivables_ratio_threshold
        self.tradability_threshold = tradability_threshold
        self.business_activity_threshold = business_activity_threshold
        self.income_ratio_threshold = income_ratio_threshold
        self.income_ratio_confidence_band = income_ratio_confidence_band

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
        if not financial_data.receivables_applicable:
            filters.append(FilterOutcome(
                "Receivables Ratio", FilterResult.NOT_APPLICABLE, None,
                self.receivables_ratio_threshold,
                "Not applicable for this sector (e.g. depository institution) -- "
                "structurally excluded from verdict aggregation, not a pass, "
                "fail, or reason for caution. Whether AAOIFI's receivables "
                "ratio should apply to banks at all is an open question -- "
                "see DATA_PROVENANCE.md.",
            ))
        else:
            receivables_ratio = self._safe_div(financial_data.accounts_receivable, financial_data.market_cap)
            filters.append(self._ratio_filter(
                "Receivables Ratio", receivables_ratio, self.receivables_ratio_threshold,
                "accounts receivable / market cap",
            ))

        # --- Filter 5: Tradability Screen (commonly overlooked) --------
        tradability_ratio = self._safe_div(financial_data.illiquid_assets, financial_data.total_assets)
        if tradability_ratio is None:
            filters.append(FilterOutcome(
                "Tradability", FilterResult.INSUFFICIENT_DATA, None, self.tradability_threshold,
                "Missing data for illiquid assets / total assets.",
            ))
        elif tradability_ratio >= self.tradability_threshold:
            filters.append(FilterOutcome(
                "Tradability", FilterResult.PASS, tradability_ratio, self.tradability_threshold,
                "Sufficient tangible/illiquid assets — shares may be traded at market price.",
            ))
        else:
            filters.append(FilterOutcome(
                "Tradability", FilterResult.FAIL, tradability_ratio, self.tradability_threshold,
                "Company is predominantly liquid assets (cash/receivables) — "
                "AAOIFI requires trading at par value, not market price, below this threshold.",
            ))

        # --- Filter 6: Non-Permissible Income Ratio (AAOIFI) -----------
        # Same ratio the purification calculation below uses -- computed
        # once here and reused, so the filter's displayed value and the
        # purification percentage can never silently diverge.
        income_ratio = self._safe_div(financial_data.non_compliant_income, financial_data.total_revenue)
        is_estimated = financial_data.non_compliant_income_source == "estimated"
        band_lo = self.income_ratio_threshold - self.income_ratio_confidence_band
        band_hi = self.income_ratio_threshold + self.income_ratio_confidence_band

        if income_ratio is None:
            # Distinct from LOW_CONFIDENCE below: this means no figure at
            # all (e.g. Tier 4 insufficient_data upstream), not an estimated
            # figure landing near the threshold.
            filters.append(FilterOutcome(
                "Non-Permissible Income Ratio", FilterResult.INSUFFICIENT_DATA, None,
                self.income_ratio_threshold,
                "Missing data for non-compliant income / total revenue.",
            ))
        elif is_estimated and band_lo <= income_ratio <= band_hi:
            filters.append(FilterOutcome(
                "Non-Permissible Income Ratio", FilterResult.LOW_CONFIDENCE, income_ratio,
                self.income_ratio_threshold,
                f"non-compliant income / total revenue = {income_ratio:.2%}, within the "
                f"{band_lo:.0%}-{band_hi:.0%} band around the {self.income_ratio_threshold:.0%} "
                "threshold. This figure is ESTIMATED, not reported, and close enough to the "
                "threshold that the estimate's margin of error could plausibly move the true "
                "value across it in either direction -- verify against the company's actual "
                "financial disclosures before relying on this result.",
            ))
        else:
            result = FilterResult.PASS if income_ratio <= self.income_ratio_threshold else FilterResult.FAIL
            detail = (f"non-compliant income / total revenue = {income_ratio:.2%} "
                      f"(threshold: <= {self.income_ratio_threshold:.0%})")
            if is_estimated:
                detail += (" [Figure is ESTIMATED, but outside the low-confidence band -- "
                           "result treated as confident.]")
            filters.append(FilterOutcome(
                "Non-Permissible Income Ratio", result, income_ratio, self.income_ratio_threshold, detail,
            ))

        # --- Overall verdict ---------------------------------------------
        # NOT_APPLICABLE filters are excluded entirely from aggregation --
        # a bank missing a receivables ratio it was never supposed to have
        # isn't uncertain, it's just filtered on the criteria that do apply
        # to it. A confirmed FAIL among the applicable filters always wins,
        # regardless of INSUFFICIENT_DATA/LOW_CONFIDENCE elsewhere -- a
        # company that's decisively non-compliant on one filter doesn't
        # become merely "questionable" because a different, unrelated
        # filter's data is missing or its estimate is uncertain.
        # QUESTIONABLE is reserved for: nothing has failed, but at least
        # one applicable filter's data genuinely couldn't be fetched, or
        # rests on a low-confidence estimate near its threshold.
        applicable = [f for f in filters if f.result != FilterResult.NOT_APPLICABLE]
        uncertain_statuses = (FilterResult.INSUFFICIENT_DATA, FilterResult.LOW_CONFIDENCE)
        if any(f.result == FilterResult.FAIL for f in applicable):
            verdict = Verdict.NON_COMPLIANT
            failed = [f.name for f in applicable if f.result == FilterResult.FAIL]
            summary = f"Fails: {', '.join(failed)}."
        elif any(f.result in uncertain_statuses for f in applicable):
            verdict = Verdict.QUESTIONABLE
            uncertain = [f.name for f in applicable if f.result in uncertain_statuses]
            summary = f"Insufficient data or low-confidence estimate for: {', '.join(uncertain)} — flagged for manual review."
        else:
            verdict = Verdict.COMPLIANT
            summary = "Passes all six screening filters (see ENGINE_DOCUMENTATION.md for per-filter AAOIFI/MSCI provenance)."

        # --- Dividend purification (mandatory regardless of verdict) -----
        # Reuses income_ratio computed above -- same formula, same value.
        purification_pct = income_ratio
        purification_amount = (
            purification_pct * financial_data.annual_dividend_per_share
            if purification_pct is not None else None
        )

        return ScreeningResult(
            ticker=ticker,
            company_name=company_name,
            verdict=verdict,
            filters=filters,
            purification_pct=purification_pct,
            purification_amount_per_share=purification_amount,
            summary=summary,
            non_compliant_income_source=financial_data.non_compliant_income_source,
            estimated_basis=financial_data.estimated_basis,
            estimated_rate_used=financial_data.estimated_rate_used,
            estimated_rate_source=financial_data.estimated_rate_source,
            estimated_scope_note=financial_data.estimated_scope_note,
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
        # numerator is None whenever a field genuinely couldn't be fetched
        # (see FinancialData docstring / DECISION_LOG.md) -- guarding it
        # here, once, means every ratio filter and the purification calc
        # below correctly reports "missing data" instead of crashing on
        # `None / x`, without needing a None-check duplicated at each
        # call site.
        if numerator is None or denominator in (None, 0):
            return None
        return numerator / denominator
