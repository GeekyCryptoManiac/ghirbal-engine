# Decision Log

Dated entries recording major project decisions and the reasoning behind
them, kept separate from [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) so the
plan stays focused on what's next rather than accumulating justification
for what's already settled. Newest entries at the top.

---

## 2026-07-08 — Tiered non-compliant-income estimation

**Context.** While validating `edgar_fetcher.py` against real SEC EDGAR data
for AAPL, MSFT, and JPM (Phase 1 of the development plan), the
`non_compliant_income` field came back `None` for AAPL even after fixing an
unrelated `USER_AGENT` issue. Digging into why surfaced a pattern bigger than
a single missing tag: XBRL tag availability and staleness for interest/
investment income varies by company and, within a company, decays over
time — and it doesn't decay on any shared schedule. AAPL's dedicated
interest-income tag (`InvestmentIncomeInterestAndDividend`) stopped being
reported after FY2023; MSFT's equivalent tag stopped over a decade earlier
(2013), with a different, still-live tag (`InvestmentIncomeNet`) covering
the same concept instead; JPM's banking-specific interest-income tags
(`InterestIncomeOperating`, `InvestmentIncomeInterest`) are current and rich,
but represent a total and a subcomponent that must not be summed together.
See [DATA_PROVENANCE.md](DATA_PROVENANCE.md) for the full tag-by-tag record.

**Alternatives considered and rejected.**
- **Silent zero-default when the tag is missing** (what the code effectively
  did before this investigation — `raw.get("non_compliant_income") or 0.0`
  in `build_financial_data()`). Rejected because a `0.0` is indistinguishable
  from "this company genuinely has no non-compliant income," which is a
  false claim of full compliance on that specific measure. A screening tool
  whose purpose is Shariah compliance cannot silently launder a data gap
  into a compliance signal.
- **Blanket insufficient-data flagging whenever the ideal tag is missing.**
  Rejected because, per the tag audit, this would fire on nearly every
  non-financial ticker — dedicated interest-income tags going stale appears
  to be the norm for large tech companies, not an exception. Flagging
  everything as insufficient would make the tool unusable for the majority
  of the S&P 500-style universe it's meant to screen, defeating its purpose
  just as thoroughly as silent zeroing would.

**Decision.** Adopt a four-tier estimation system for `non_compliant_income`:
1. **Tier 1 — reported, gross.** Use a verified, currently-reported tag
   directly (JPM: `InterestIncomeOperating`; MSFT: `InvestmentIncomeNet`).
2. **Tier 2 — securities-only estimate.** Where no live income tag exists but
   a current securities-balance tag does (AAPL: `MarketableSecuritiesCurrent`),
   estimate income from that balance.
3. **Tier 3 — blended estimate.** Where no clean securities-only breakdown
   exists either, estimate from a blended cash + securities balance.
4. **Tier 4 — insufficient data.** Where none of the above apply, flag
   explicitly rather than defaulting to any numeric value.

**Guiding principle for all estimation tiers.** Where a real reported figure
isn't available and the engine must estimate, it errs toward the
religiously conservative direction: **overestimate non-compliant income
rather than underestimate it.** The asymmetry in consequences is the reason —
under-purifying risks a user retaining income that should have been given
to charity (a Shariah failure on the user's behalf, caused by the tool's
underestimate), while over-purifying only costs excess charity beyond what
was strictly required (a cost, but not a religious failure). Every Tier 2/3
estimation method implemented under this decision should be checked against
this principle specifically: does it round toward including more as
non-compliant when genuinely uncertain, not less? See
[SHARIAH_METHODOLOGY_NOTES.md](SHARIAH_METHODOLOGY_NOTES.md) for the
fiqh-facing explanation of this choice, and for the explicit list of gaps
(equity-method income, finance-lease interest, blended "other income, net"
lines, related-party loan interest) that this system does not yet attempt
to estimate at all and instead should route to manual review.
