# Halal Stock Screening Engine — Documentation

**Status as of this document:** Core AAOIFI screening logic built and validated
offline against illustrative reference figures. Real data pipeline (SEC EDGAR +
Yahoo Finance) written but not yet executed live. Chrome extension not yet
started. No other Shariah standard implemented yet.

This document exists so that when multi-standard support becomes the next
phase, there's a written record of *why* the current engine looks the way it
does, and what changes are needed rather than re-deriving it from scratch.

---

## 1. What exists right now

`screener.py` implements **one** screening methodology — primarily AAOIFI
Shariah Standard No. 21, with one filter adapted from a different standard
— as five binary pass/fail filters plus one continuous purification
percentage. **The provenance of each filter is not uniformly AAOIFI** — see
[SHARIAH_METHODOLOGY_NOTES.md](SHARIAH_METHODOLOGY_NOTES.md) Section 1 for
the full detail behind the notes below, including why this engine follows
a *pre*-Standard-59 version of AAOIFI on tradability, and why the
non-permissible-income ratio isn't yet a real pass/fail gate.

| Filter | Formula | Threshold used | Provenance |
|---|---|---|---|
| Business activity | qualitative + incidental revenue % | prohibited revenue < 5% | AAOIFI |
| Debt ratio | interest-bearing debt / market cap | ≤ 30% | AAOIFI |
| Liquidity ratio | (cash + interest-bearing securities) / market cap | ≤ 30% | AAOIFI |
| Receivables ratio | accounts receivable / market cap | ≤ 30% | MSCI, relabeled — not an AAOIFI filter |
| Tradability | illiquid/tangible assets / total assets | ≥ 30% | AAOIFI, pre-SS59 (removed by Standard 59; kept here deliberately) |
| *(not a filter)* Purification | non-compliant income / total revenue | applied to dividend, always | AAOIFI — not yet implemented as a quantitative pass/fail gate (required addition, see decision log) |

A stock fails outright if **any single filter** fails — there's no weighting
or averaging. This is intentional and matches how AAOIFI-based screeners
generally work, but it's worth stating plainly because it's the first thing
that will look "shallow" next to a more nuanced system: a company that fails
the debt ratio by 0.1% is treated identically to one at 80% debt.

## 2. Explicit limitations of the current engine — named honestly

Naming these now, before they're forgotten under "it works":

1. **Single standard.** Only AAOIFI Standard No. 21 is implemented. See
   Section 3 — this is one of at least five methodologies in active
   institutional use, and they disagree with each other, sometimes
   significantly.
2. **Binary filters, no severity.** A stock either passes or fails each
   ratio — there's no notion of "comfortably compliant" vs. "borderline."
   Academic literature on this (see citation below) explicitly criticizes
   this as a coarse representation: a firm at 29.9% debt and one at 10%
   are treated identically, while one at 30.1% is treated like one at 80%.
3. **Market cap denominator is a spot value.** AAOIFI and most standards
   intend a trailing 12- or 24-month average market cap, which smooths
   out day-to-day price noise. The current engine takes whatever market
   cap is fetched at run time.
4. **Business activity screening is a first-pass automated flag**, not a
   qualitative read of revenue segments. It currently only catches
   obvious cases (a labeled "bank" or "insurance" sector) — it will not
   catch a conglomerate with a small non-compliant subsidiary buried in
   its filings.
5. **Illiquid assets is an approximation**, and more generally, XBRL
   tag-mapping reliability varies by field and by company — see
   [DATA_PROVENANCE.md](DATA_PROVENANCE.md) for the field-by-field record of
   what's been verified, what's estimated, and why.
6. **US-only data coverage** right now (SEC EDGAR + Yahoo Finance). No
   Singapore/SGX data pipeline yet.
7. **Validated against a small real-data set so far, with known gaps
   documented rather than resolved.** AAPL, MSFT, and JPM have been run
   against live SEC EDGAR data; this surfaced real tag-mapping gaps
   (notably for `non_compliant_income` and `shares_outstanding`) that are
   now tracked in [DATA_PROVENANCE.md](DATA_PROVENANCE.md), with the
   reasoning behind how the engine handles them in
   [DECISION_LOG.md](DECISION_LOG.md). The Phase 1 validation set (15–20
   tickers per the development plan) has not yet been run in full.

None of these are wrong to have shipped with — they're a reasonable v1 scope.
The point of writing them down is so "should we add X" questions later have
an honest baseline to compare against, instead of everyone assuming the
engine is more sophisticated than it is.

## 3. The other standards — what's actually different between them

This is the part worth understanding *before* trying to add a second
standard, because the differences aren't just "different percentage
thresholds" — some standards use a completely different **denominator**,
which changes what data you need to fetch, not just what number you compare
it against.

| Standard | Financial ratio denominator | Threshold(s) | Business activity approach |
|---|---|---|---|
| **AAOIFI Standard No. 21** (current engine) | Market capitalization | 30% (debt, liquidity, receivables), 30% illiquid-asset floor | Binary prohibited-sector list + 5% incidental revenue |
| **Dow Jones Islamic Market (DJIM)**, now S&P DJI | Trailing 24-month average market cap | 33% for debt, cash+securities, and receivables | Six named haram sectors (alcohol, pork, conventional finance, gambling/entertainment, tobacco, weapons) |
| **MSCI Islamic Index Series** | **Total assets** (not market cap) | Uniform 33.33% cap on all three ratios (debt/assets, cash+securities/assets, receivables+cash/assets); non-permissible income ≤ 5% of revenue | Similar sector exclusions to DJIM |
| **Securities Commission Malaysia (SAC)** | Total assets, using **total income** as the revenue-side denominator (revised 2024) | As of the SAC's 2025 resolution: a **single 5% business-activity benchmark** (a two-tier 5%/20% system was used from 2013–2025); separate 33% financial ratio benchmarks for cash/assets and debt/assets | Notably excludes Islamic-compliant cash/debt (sukuk, Islamic accounts) explicitly from the numerator — a distinction AAOIFI doesn't make as cleanly |
| **FTSE Shariah Global Equity Index Series** | Broadly similar structure to DJIM/AAOIFI | ~33% ratios, 5% non-permissible income | Uses Yasaar's screening methodology, reviewed quarterly |

A few things worth sitting with from this table:

- **AAOIFI and DJIM use market cap; MSCI and Malaysia's SAC use total
  assets.** These produce genuinely different verdicts for the same
  company, not just marginally different ones — a company with a huge
  market cap relative to its balance sheet (a high-growth tech stock, say)
  looks very different under a market-cap denominator than an assets
  denominator.
- **Malaysia's methodology has moved multiple times** (four-tier benchmark
  → two-tier 5%/20% in 2012 → single 5% benchmark taking effect for
  fiscal years ending after 31 December 2025). Any "Malaysia SAC" profile
  needs a version/effective-date field, not a fixed constant — this is
  the one most relevant to a Singapore-facing tool given regional
  influence, and it's a moving target.
- **Malaysia's SAC is meaningfully more lenient than AAOIFI/DJIM/MSCI** —
  scholars have specifically debated the SAC's now-removed 20% tolerance
  band as too permissive compared to the 5% ceiling used almost
  everywhere else. This means the same stock can legitimately be
  "Shariah-compliant" in Malaysia and "non-compliant" under AAOIFI —
  that's not a bug in either system, it's a genuine difference in
  scholarly interpretation, and the product needs to represent that
  honestly rather than picking a winner.
- Academic critique of the binary pass/fail approach used by *all* of
  these standards exists and is worth reading before designing a
  "confidence score" feature: see *"Beyond Binary Screens: A Continuous
  Shariah Compliance Index for Asset Pricing and Portfolio Design"*
  (2025) for the argument that a continuous compliance index would be
  more informative than any single threshold-based verdict.

## 4. The architectural implication — what to change *before* adding standard #2

The current `HalalScreener` class hardcodes the assumption that every
ratio's denominator is market cap. Adding MSCI or Malaysia's SAC isn't just
"pass in different threshold numbers" — it requires the engine to support:

1. **A `StandardProfile` concept** — each standard defines its own
   denominator choice (market cap vs. total assets), its own thresholds,
   its own business-activity benchmark structure (some are single-tier,
   Malaysia's was multi-tier), and its own effective-date range if the
   standard has been revised over time.
2. **A financial data layer that fetches *both* denominators** — since
   AAOIFI/DJIM need market cap and MSCI/SAC need total assets, the fetcher
   needs to supply both regardless of which standard is being applied,
   rather than fetching only what one standard needs.
3. **A multi-verdict result shape** — a `ScreeningResult` should be able to
   carry "compliant under AAOIFI, non-compliant under MSCI" simultaneously,
   rather than assuming one true answer. This is a product decision as much
   as a technical one: do you show users one verdict (which one?), or a
   comparison across standards?

None of this needs to be built now — the point of writing it down is so that
when the time comes, the engine gets refactored around a `StandardProfile`
abstraction deliberately, instead of accumulating if/else branches for each
new standard bolted onto the AAOIFI-shaped code that exists today.

## 5. Roadmap

- **Phase 1 (done):** AAOIFI-only engine logic, validated offline.
- **Phase 2 (current):** Wire real data (SEC EDGAR + Yahoo Finance),
  validate against known US tickers, cross-check against published
  verdicts from existing screeners.
- **Phase 3:** Chrome extension MVP (manifest + content script + minimal
  backend), US stocks only, AAOIFI only.
- **Phase 4:** Refactor engine around `StandardProfile` abstraction (Section
  4) *before* adding a second standard, not after.
- **Phase 5:** Add a second standard — MSCI is the cleanest second choice
  technically (well-documented, stable thresholds), while Malaysia's SAC
  methodology is the most relevant one for a Southeast Asia-facing tool
  but is a moving target and needs the effective-date handling above.
- **Phase 6 (open):** Singapore/SGX data pipeline, if and when that
  becomes the priority again.

## 6. Open questions, deliberately left unanswered for now

- When two standards disagree on the same stock, does the product show
  one primary verdict with the other as a footnote, or present them as
  equally valid alternatives?
- Is there a default standard, or does the user pick one on first use?
- Does purification math change meaningfully across standards, or is the
  tazkiyah calculation itself fairly standard-agnostic? (Initial read:
  the *inputs* — what counts as non-compliant income — could differ
  slightly, but the mechanism of "% of revenue × dividend" appears
  consistent across the standards reviewed here. Worth confirming
  directly against each standard's own text before assuming this.)
