# Decision Log

Dated entries recording major project decisions and the reasoning behind
them, kept separate from [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) so the
plan stays focused on what's next rather than accumulating justification
for what's already settled. Newest entries at the top.

---

## 2026-07-08 — AAOIFI Standard 21 was amended by Standard 59; three resulting decisions

**Discovery.** Research into how AAOIFI Standard No. 21 has evolved found
that AAOIFI's later **Standard 59 (Sale of Debt)** formally removed the
tangible-asset/tradability minimum from Standard 21's screening criteria —
specifically because it structurally disadvantaged asset-light
service-sector companies (software, consulting) for reasons unrelated to
actual Shariah impropriety. Ghirbal Engine currently implements the
pre-Standard-59 version of AAOIFI, including the tradability filter, and
had not previously documented this as a deliberate version choice rather
than an oversight.

**How this was found.** Two independent AI-generated research summaries on
AAOIFI Standard 21's history were produced and cross-referenced against
each other, then checked against primary/academic secondary sources
directly. **Neither AI summary alone was reliable**: both independently
cited AAOIFI's tradability threshold as **33.33%**, which multiple
cross-referenced sources contradict — AAOIFI itself uses **30%**; 33.33%
is the figure actually associated with MSCI/DJIM/FTSE-style conventions
(consistent with the standard-divergence table already in
`ENGINE_DOCUMENTATION.md` Section 3). This is a concrete example of why
this project treats AI-sourced research as a starting point requiring
independent verification, not a citable conclusion on its own — a wrong
threshold silently believed correct would have been a real methodology
error baked into a "Shariah compliance" claim.

**Three resulting decisions:**

1. **Keep the tradability filter, documented as a deliberate
   pre-Standard-59 choice** — not dropped to match AAOIFI's current text.
   Full reasoning in `SHARIAH_METHODOLOGY_NOTES.md` Section 1.
2. **Add a missing non-permissible-income ratio gate (≤5% of total
   income) as a required fix, not yet implemented.** This ratio exists as
   a pass/fail screening dimension in both the original and current AAOIFI
   Standard 21; the engine currently only uses it for purification math,
   not as its own gate. No user-facing copy should claim full AAOIFI
   Standard 21 compliance until this lands.
3. **Keep the Receivables Ratio filter, but relabel it honestly as
   "Receivables Ratio (MSCI-derived, not AAOIFI)."** It was never part of
   AAOIFI Standard 21 in any version — it's adapted from MSCI's Islamic
   Index Series methodology.

This entry is documentation-only (`SHARIAH_METHODOLOGY_NOTES.md`,
`ENGINE_DOCUMENTATION.md`); `screener.py` and `edgar_fetcher.py` are
unchanged. Decision 2 (the income-ratio gate) and the relabeling in
decision 3 still need implementation — tracked here so they aren't lost
before that work happens.

---

## 2026-07-08 — Split NOT_APPLICABLE from INSUFFICIENT_DATA in filter results

The sector-profile fix (see "Sector, not just Shariah standard..." below)
marked a bank's Receivables Ratio as `INSUFFICIENT_DATA` rather than a
silent 0.00% pass. That was an improvement, but it shared a single status
with genuine data-fetch failures, and `screen_stock()`'s verdict-priority
logic checked that shared status *before* checking for outright `FAIL`s.
The result: JPM, which fails Business Activity and Liquidity Ratio
outright — a clear, decisive double-failure — showed an overall verdict of
`QUESTIONABLE` instead of `NON_COMPLIANT`, because its receivables
not-applicable status accidentally outranked its two real failures. This
was a genuine correctness bug, not just a display nuance: a screening tool
softening a bank's non-compliance into "needs manual review" is the wrong
direction to be wrong in.

Fixed by splitting `FilterResult` into two distinct statuses:
`NOT_APPLICABLE` (the filter structurally doesn't apply to this company's
sector — excluded entirely from verdict aggregation, never a pass, fail, or
reason for caution) and `INSUFFICIENT_DATA` (the filter genuinely applies,
but the data couldn't be fetched — still a real basis for `QUESTIONABLE`).
Verdict aggregation in `screen_stock()` now excludes `NOT_APPLICABLE`
filters before checking for `FAIL`, so a confirmed failure among the
filters that actually apply always wins regardless of what's inapplicable
elsewhere.

---

## 2026-07-08 — Sector, not just Shariah standard, drives tag/denominator structure

**Context.** The first end-to-end `run_screen.py` run for JPM produced a
nonsensical purification figure: 105.97% of dividend income, over 100%. The
root cause traced to `total_revenue`: the `Revenues` XBRL tag resolves for
JPM to $182,447M, which is confirmed against JPM's actual 10-K Consolidated
Statement of Income to be **"Total net revenue"** — Noninterest revenue
plus *net* interest income, i.e. already netted against JPM's own $97,898M
interest expense. Meanwhile `non_compliant_income` (`InterestIncomeOperating`,
correctly gross per the earlier tag audit) is JPM's *gross*, pre-netting
"Total interest income" figure ($193,341M). Dividing a gross numerator by a
net-of-expense denominator is why the ratio broke 100%. Separately, JPM's
Receivables Ratio was silently "passing" at 0.00% because
`accounts_receivable` has no equivalent tag for banks and was defaulting to
0.0 like every other missing field — a false compliance signal on that
filter specifically.

**The broader realization.** This is not a one-off JPM quirk. It's a second,
independent axis of variation the engine needs to track, distinct from the
standard-level denominator divergence already documented in
`ENGINE_DOCUMENTATION.md` (AAOIFI/DJIM using market cap vs. MSCI/Malaysia's
SAC using total assets — a difference in *which standard* is applied).
This one is about *which sector* a company is in, regardless of which
standard's thresholds are used: a bank's financial statements simply don't
carry a single "gross total revenue" line or a receivables-ratio-equivalent
concept the way a non-financial's do. Any Shariah standard applied to a bank
will hit the same tag/denominator mismatches AAOIFI did here.

**Decision.** Introduce a minimal `SECTOR_PROFILES` concept in
`edgar_fetcher.py`, selected via the company's SIC code (fetched from SEC's
submissions endpoint, `get_sic_code()`). Two profiles exist so far:
`"default"` (unchanged behavior for non-financials) and
`"depository_institution"` (matches SIC 6021/6022/6029/6035/6036, verified
against SEC's official SIC reference rather than assumed). The depository
profile reconstructs a true gross revenue figure by summing
`NoninterestIncome` + `InterestIncomeOperating` (verified against JPM's
actual face financials), and marks `accounts_receivable` as structurally
`not_applicable` rather than silently defaulting it to 0.0 or `None`
unflagged.

**Deliberately left open, not decided here:** whether AAOIFI's receivables
ratio filter should apply to depository institutions at all, or needs its
own bank-specific replacement filter entirely — this may be a fiqh question
as much as a data-availability one, and is flagged in
[DATA_PROVENANCE.md](DATA_PROVENANCE.md) for scholarly input rather than
resolved unilaterally in code.

**Architectural implication for later phases.** `SectorProfile` should be
tracked as a second, independent axis alongside the `StandardProfile`
concept already planned for Phase 6 (`ENGINE_DOCUMENTATION.md` Section 4).
The two compose rather than substitute for each other: a bank screened
under AAOIFI needs the sector fix described here; a bank screened under
MSCI will need the *same* sector fix layered on top of MSCI's different
threshold/denominator choices. Future contributors extending either axis
should be aware the other one exists, so this doesn't get rediscovered by
accident the way this session found it.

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
