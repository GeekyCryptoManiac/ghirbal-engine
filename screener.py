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
    CONTESTED_CATEGORY = "CONTESTED_CATEGORY" # business activity matches a category with real screening activity but no high-consensus classical/AAOIFI grounding and materially divergent treatment across standards (weapons/defense, tobacco) -- NOT a confident FAIL, a real basis for QUESTIONABLE; see SHARIAH_METHODOLOGY_NOTES.md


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

# Business Activity uses TWO independent auto-detection signals (SIC code,
# keyword), on top of the pre-existing manual-override path above
# (sector/prohibited_revenue_pct set directly by a caller who's already done
# qualitative research). Either signal firing is sufficient to trigger its
# tier -- they don't need to agree, since each catches cases the other
# misses (see notes below and DATA_PROVENANCE.md for the verification
# behind every entry).
#
# These signals are also split into TWO TIERS, not one flat "prohibited"
# bucket:
#   CORE_PROHIBITED    -- high scholarly consensus, direct classical/AAOIFI
#                         grounding (conventional banking, conventional
#                         insurance, alcohol, gambling, adult entertainment,
#                         pork). A match here is a confident FilterResult.FAIL.
#   CONTESTED_CATEGORY -- real screening activity exists, but treatment
#                         diverges materially across standards, with no
#                         direct classical textual grounding the way core
#                         prohibitions have (weapons/defense, tobacco). A
#                         match here is FilterResult.CONTESTED_CATEGORY --
#                         NOT a confident FAIL -- see SHARIAH_METHODOLOGY_NOTES.md
#                         Section 2 for the reasoning and sourcing.
#
# SIC codes verified against SEC's official SIC code list
# (https://www.sec.gov/info/edgar/siccodes.htm) AND against real companies'
# actual assigned SIC codes -- not assumed. Every code below was confirmed to
# (a) exist on SEC's official list and (b) be the real SIC of at least one
# company in that category. Codes that exist but are also used by clearly
# permissible companies (see notes) are deliberately EXCLUDED, since a shared
# code would make SIC an unreliable signal for that category.
CORE_PROHIBITED_SIC = {
    "conventional_banking": {
        "sic_codes": {"6021", "6022", "6029", "6035", "6036"},
        "notes": "Verified against JPM (6021), BAC (6021), WFC (6021) -- see "
                 "DECISION_LOG.md 'Sector, not just Shariah standard...'.",
    },
    "conventional_insurance": {
        "sic_codes": {"6311", "6321", "6324", "6331", "6351", "6361", "6399", "6411"},
        "notes": "SEC's Office of Finance insurance block (6300s). Verified "
                 "against PGR (6331) and BRK-B (6331). 6411 (Insurance Agents, "
                 "Brokers & Service) is included as insurance-industry, though "
                 "it covers distribution/brokerage rather than underwriting -- "
                 "a boundary case worth revisiting, not a verified-clean fit "
                 "like the others.",
    },
    "alcohol": {
        "sic_codes": {"2082"},
        "notes": "2082 'Malt Beverages' verified against SAM (Boston Beer). "
                 "SIC 2080 'Beverages' was investigated and DELIBERATELY "
                 "EXCLUDED: Coca-Cola (KO), PepsiCo (PEP), and Keurig Dr "
                 "Pepper (KDP) all use 2080 too, alongside real alcohol "
                 "companies (STZ, BF-B, DEO) -- it's a generic beverage "
                 "category, not alcohol-specific, and would false-positive "
                 "non-alcoholic beverage makers. SIC codes for wine/spirits "
                 "specifically (commonly cited as 2084/2085) do not appear "
                 "to be codes SEC actually assigns to any current registrant "
                 "-- STZ, BF-B, and DEO all resolve to 2080, not a dedicated "
                 "wine/spirits code. Wine and spirits producers are NOT "
                 "reliably distinguishable from soft-drink makers via SIC "
                 "alone; the keyword layer below is required to catch them.",
    },
    "gambling": {
        "sic_codes": set(),
        "notes": "No dedicated gambling/casino SIC code exists. Verified: "
                 "MGM, LVS (Las Vegas Sands), WYNN, and BYD (Boyd Gaming) all "
                 "resolve to SIC 7011 'Hotels & Motels' -- the same generic "
                 "code used by ordinary non-gambling hotel chains (Hyatt/H, "
                 "Hilton/HLT are also 7011). Including 7011 would "
                 "false-positive every hotel company. Gambling/casino "
                 "detection relies ENTIRELY on the keyword layer below.",
    },
    "adult_entertainment": {
        "sic_codes": set(),
        "notes": "No dedicated SIC code found. Motion-picture/theater codes "
                 "(7812, 7822, 7829, 7830, 7841) are generic and shared with "
                 "mainstream studios/theater chains -- not adult-content-"
                 "specific. Not reliably separable at the SIC level; reported "
                 "here rather than forcing an inaccurate mapping, same "
                 "caution as pork_products below.",
    },
    "pork_products": {
        "sic_codes": set(),
        "notes": "Not cleanly separable at the SIC level. Meat-processing "
                 "codes (2011 Meat Packing Plants, 2013 Sausages & Other "
                 "Prepared Meat Products, 2015 Poultry Slaughtering and "
                 "Processing) cover all meat/poultry types (beef, pork, "
                 "poultry) without distinguishing pork specifically -- "
                 "verified directly: Smithfield Foods (SFD, the largest US "
                 "pork producer) and Hormel (HRL, beef/turkey/chicken as "
                 "well as pork) share the identical SIC 2011. No pork-"
                 "specific SIC code exists in SEC's list. Reported as a gap "
                 "rather than forced into an inaccurate mapping.",
    },
    "conventional_financial_services": {
        "sic_codes": set(),
        "notes": "No dedicated SIC code identified for interest-based "
                 "lending/credit-card issuers as distinct from banks proper; "
                 "relies on the keyword layer below (this category, and its "
                 "'credit services' keyword, existed in the original "
                 "pre-two-signal design but was dropped by omission during "
                 "the SIC/keyword restructure -- restored here).",
    },
}

# CONTESTED_CATEGORY: real screening activity, but NOT high-consensus like
# the above -- see SHARIAH_METHODOLOGY_NOTES.md Section 2 for the full
# reasoning (AAOIFI's own text doesn't explicitly name weapons/defense in
# Standard 21's business-activity criteria the way it names banking/
# insurance/alcohol/gambling; DJIM excludes weapons manufacturing outright;
# Zoya treats it as a secondary/discouraged flag rather than an outright
# disqualifier; tobacco sits similarly -- widely treated as prohibited in
# practice, but resting more on general harm/health principles than the
# same direct textual grounding as riba/gharar-based exclusions).
CONTESTED_CATEGORY_SIC = {
    "weapons_and_defense": {
        "sic_codes": {"3480", "3760", "3812"},
        "notes": "3480 'Ordnance & Accessories' verified against Sturm Ruger "
                 "(RGR, civilian firearms). 3760 'Guided Missiles & Space "
                 "Vehicles & Parts' verified against Lockheed Martin (LMT) -- "
                 "note this code also covers pure space/satellite makers with "
                 "no missile business, an over-inclusion risk not fully ruled "
                 "out here. 3812 'Search, Detection, Navigation, Guidance, "
                 "Aeronautical Systems' verified against Northrop Grumman "
                 "(NOC). Diversified defense primes are NOT reliably caught by "
                 "SIC: RTX (Raytheon Technologies) resolves to 3724 'Aircraft "
                 "Engines & Engine Parts' and General Dynamics (GD) to 3730 "
                 "'Ship & Boat Building & Repairing' -- both codes are shared "
                 "with purely civilian aerospace/marine manufacturers and are "
                 "deliberately excluded here, meaning SIC alone significantly "
                 "under-catches diversified defense conglomerates; only "
                 "relatively pure-play ordnance/missile/detection-systems "
                 "makers are caught by this SIC set. Boeing (BA) resolves to "
                 "3721 'Aircraft', also excluded for the same civilian-share "
                 "reason -- so BA relies entirely on the keyword layer below "
                 "to be caught at all.",
    },
    "tobacco": {
        "sic_codes": {"2100", "2111"},
        "notes": "2111 'Cigarettes' verified against Philip Morris "
                 "International (PM), Altria (MO), and British American "
                 "Tobacco (BTI) -- all three resolve to 2111. 2100 'Tobacco "
                 "Products' (the broader parent category) verified against "
                 "Turning Point Brands (TPB, rolling papers/smokeless "
                 "tobacco) -- confirmed as a real assignable code, not just "
                 "a category header. Universal Corp (UVV, leaf tobacco "
                 "merchant) was checked and found to use SIC 5150 "
                 "'Wholesale-Farm Product Raw Materials' instead -- too "
                 "generic/shared with non-tobacco agricultural wholesalers "
                 "to include.",
    },
}

# SECONDARY signal for both tiers: a moderate, curated keyword list checked
# against Yahoo's raw sector/industry strings (normalized -- see
# _normalize_label below). Deliberately NOT exhaustive/auto-generated --
# each entry here was checked against real companies' actual Yahoo labels
# before inclusion, and terms that looked plausible but risked false
# positives were rejected (see notes).
CORE_PROHIBITED_KEYWORDS = {
    "conventional_banking": ["bank", "banking"],
    "conventional_insurance": ["insur"],  # matches insurance/insurer/insurers
    "conventional_financial_services": ["credit services"],  # restored, see CORE_PROHIBITED_SIC note above
    "alcohol": ["brew", "winer", "distill", "spirit", "liquor", "alcohol"],
    # "gaming" deliberately EXCLUDED: verified that EA, Take-Two (TTWO), and
    # Roblox (RBLX) -- all video game publishers, not gambling -- share
    # Yahoo's "electronic gaming & multimedia" label, which contains
    # "gaming" as a substring. "casino" is more precise and fixes MGM's
    # actual label ("resorts & casinos") without that false-positive risk.
    #
    # KNOWN TRADE-OFF, not hidden: Yahoo's "resorts & casinos" label is
    # shared at the industry-bucket level, not per-company -- Marriott
    # Vacations (VAC) and Hilton Grand Vacations (HGV), pure timeshare
    # companies with no casino operations, use the identical label as MGM/
    # WYNN/LVS/BYD, so they will ALSO match "casino" here and FAIL Business
    # Activity incorrectly. This wasn't in the 18-ticker validation set, so
    # it doesn't show up in that re-run, but it's a real, confirmed
    # consequence of this fix -- see DATA_PROVENANCE.md.
    "gambling": ["casino", "gambling"],
    "adult_entertainment": ["adult entertainment", "adult film"],
}

CONTESTED_CATEGORY_KEYWORDS = {
    "weapons_and_defense": ["firearm", "ammunition", "weapons", "defense", "aerospace defense"],
    "tobacco": ["tobacco", "cigarette"],
}


def _normalize_label(s: Optional[str]) -> str:
    """Lowercase and strip punctuation/dash/underscore variants so keyword
    matching isn't defeated by e.g. an em-dash vs. a plain hyphen (the exact
    STZ/MGM miss this two-signal redesign fixes)."""
    s = (s or "").lower()
    for ch in "—–-_&,./":
        s = s.replace(ch, " ")
    return " ".join(s.split())


def _match_sic(sic_code: Optional[str], sic_ranges: dict):
    """Returns the matched category name if sic_code is in one of the given
    ranges, else None."""
    if not sic_code:
        return None
    for category, info in sic_ranges.items():
        if sic_code in info["sic_codes"]:
            return category
    return None


def _match_keyword(sector_raw: str, industry_raw: str, keyword_map: dict):
    """Returns the matched category name if the normalized sector/industry
    strings contain a keyword from the given map, else None."""
    combined = _normalize_label(sector_raw) + " " + _normalize_label(industry_raw)
    for category, keywords in keyword_map.items():
        for kw in keywords:
            if _normalize_label(kw) in combined:
                return category
    return None


@dataclass
class BusinessActivity:
    sector: str
    primary_business: str
    involves_prohibited: bool
    prohibited_revenue_pct: float = 0.0  # % of total revenue from prohibited activity
    notes: str = ""
    # Raw inputs for the two auto-detection signals -- optional/blank by
    # default so existing callers (e.g. test_screener_offline.py, which
    # already knows involves_prohibited/prohibited_revenue_pct from manual
    # research) are unaffected; sic_code=None and industry_raw="" simply
    # never match anything in PROHIBITED_SIC_RANGES/PROHIBITED_KEYWORDS.
    sic_code: Optional[str] = None
    sic_description: Optional[str] = None
    industry_raw: str = ""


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
        # Four independent checks. The first two are the original manual-
        # override path (a caller who's already done qualitative research
        # on this specific company), left byte-for-byte unchanged for
        # backward compatibility. The CORE_PROHIBITED SIC/keyword checks
        # are new and produce a confident FAIL, same as the manual path.
        # The CONTESTED_CATEGORY SIC/keyword checks are also new but
        # deliberately produce a DIFFERENT, non-FAIL status -- see
        # SHARIAH_METHODOLOGY_NOTES.md Section 2 for why weapons/defense
        # and tobacco are treated as a flag for the user's own judgment
        # rather than a resolved compliance determination.
        core_sic_match = _match_sic(business_activity.sic_code, CORE_PROHIBITED_SIC)
        core_keyword_match = _match_keyword(business_activity.sector, business_activity.industry_raw, CORE_PROHIBITED_KEYWORDS)
        contested_sic_match = _match_sic(business_activity.sic_code, CONTESTED_CATEGORY_SIC)
        contested_keyword_match = _match_keyword(business_activity.sector, business_activity.industry_raw, CONTESTED_CATEGORY_KEYWORDS)

        if business_activity.sector.lower().replace(" ", "_") in PROHIBITED_SECTORS and \
           business_activity.prohibited_revenue_pct >= 50:
            ba_result = FilterResult.FAIL
            ba_detail = f"Primary business is in a prohibited sector ({business_activity.sector})."
        elif business_activity.prohibited_revenue_pct > self.business_activity_threshold * 100:
            ba_result = FilterResult.FAIL
            ba_detail = (f"Incidental prohibited-activity revenue "
                         f"({business_activity.prohibited_revenue_pct:.1f}%) exceeds "
                         f"{self.business_activity_threshold:.0%} threshold.")
        elif core_sic_match:
            ba_result = FilterResult.FAIL
            ba_detail = (f"SIC code {business_activity.sic_code} "
                         f"({business_activity.sic_description or 'no description'}) "
                         f"matches CORE prohibited category '{core_sic_match}'.")
        elif core_keyword_match:
            ba_result = FilterResult.FAIL
            ba_detail = (f"Yahoo sector/industry label matches CORE prohibited category "
                         f"'{core_keyword_match}' via keyword check.")
        elif contested_sic_match or contested_keyword_match:
            matched_category = contested_sic_match or contested_keyword_match
            signal_desc = (
                f"SIC code {business_activity.sic_code} ({business_activity.sic_description or 'no description'})"
                if contested_sic_match else "Yahoo sector/industry label (keyword check)"
            )
            ba_result = FilterResult.CONTESTED_CATEGORY
            ba_detail = (
                f"{signal_desc} matches contested category '{matched_category}'. "
                "This activity is treated as prohibited by some Shariah screening "
                "standards (e.g. DJIM's blanket exclusion) but not unambiguously by "
                "AAOIFI's own core text, and other screening tools (e.g. Zoya) treat "
                "it as a secondary/discouraged concern rather than an outright "
                "disqualification. Presented here so you can apply your own judgment "
                "-- NOT a resolved compliance verdict. See SHARIAH_METHODOLOGY_NOTES.md "
                "Section 2."
            )
        else:
            ba_result = FilterResult.PASS
            ba_detail = business_activity.notes or "Core business activity is permissible."

        # Always surface the raw classification inputs, regardless of
        # outcome, so a human reviewing results can sanity-check the
        # classification itself -- not just trust the verdict.
        ba_detail = (
            f"{ba_detail} [SIC {business_activity.sic_code or 'N/A'} "
            f"({business_activity.sic_description or 'unknown'}); "
            f"Yahoo industry: \"{business_activity.industry_raw or 'unknown'}\"]"
        )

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
        # regardless of INSUFFICIENT_DATA/LOW_CONFIDENCE/CONTESTED_CATEGORY
        # elsewhere -- a company that's decisively non-compliant on one
        # filter doesn't become merely "questionable" because a different,
        # unrelated filter's data is missing, its estimate is uncertain, or
        # its business activity touches a contested (not core-prohibited)
        # category. QUESTIONABLE is reserved for: nothing has failed
        # outright, but at least one applicable filter's data genuinely
        # couldn't be fetched, rests on a low-confidence estimate, or
        # touches a contested category the user needs to weigh themselves
        # -- CONTESTED_CATEGORY is deliberately NOT a NON_COMPLIANT trigger
        # on its own, since it isn't a confident compliance determination.
        applicable = [f for f in filters if f.result != FilterResult.NOT_APPLICABLE]
        uncertain_statuses = (FilterResult.INSUFFICIENT_DATA, FilterResult.LOW_CONFIDENCE, FilterResult.CONTESTED_CATEGORY)
        if any(f.result == FilterResult.FAIL for f in applicable):
            verdict = Verdict.NON_COMPLIANT
            failed = [f.name for f in applicable if f.result == FilterResult.FAIL]
            summary = f"Fails: {', '.join(failed)}."
        elif any(f.result in uncertain_statuses for f in applicable):
            verdict = Verdict.QUESTIONABLE
            uncertain = [f.name for f in applicable if f.result in uncertain_statuses]
            summary = f"Insufficient data, low-confidence estimate, or contested category for: {', '.join(uncertain)} — flagged for manual review."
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
