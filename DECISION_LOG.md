# Decision Log

Dated entries recording major project decisions and the reasoning behind
them, kept separate from [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) so the
plan stays focused on what's next rather than accumulating justification
for what's already settled. Newest entries at the top.

---

## 2026-07-11 — Split weapons/defense and tobacco into a CONTESTED_CATEGORY tier, distinct from core prohibitions

**Context.** The previous fix (SIC + keyword two-signal Business Activity)
treated `weapons_and_defense` as just another entry in one flat prohibited
list, alongside conventional banking, insurance, alcohol, and gambling.
Further research into how different Shariah screening standards actually
treat weapons/defense and tobacco found that treatment is genuinely
divergent across sources in a way it isn't for the core list: the
secondary sources reviewed describe AAOIFI's own Standard 21
business-activity criteria as not explicitly naming weapons/defense the
way they explicitly name banking/insurance/alcohol/gambling; DJIM is
described as applying a blanket exclusion; Zoya is reported to treat
weapons/defense and tobacco as a secondary/discouraged concern rather than
an automatic disqualifier. Presenting a live, unsettled disagreement
between screening tools as a confident `FAIL` — identical in kind to
"this company is a conventional bank" — was overclaiming certainty the
underlying sources don't actually support.

**Decision.** Split Business Activity's auto-detection into two
independent tiers instead of one flat prohibited list:

- **CORE_PROHIBITED** (conventional banking, conventional insurance,
  alcohol, gambling, adult entertainment, pork, conventional financial
  services) — high scholarly consensus, direct classical grounding
  (riba, gharar, explicit textual prohibitions). A match produces a
  confident `FilterResult.FAIL`, same as before.
- **CONTESTED_CATEGORY** (weapons/defense, tobacco) — real screening
  activity exists, but treatment diverges materially across standards
  with no equivalent direct textual grounding. A match produces a new,
  distinct `FilterResult.CONTESTED_CATEGORY` — NOT a `FAIL`. The overall
  verdict routes to `QUESTIONABLE` (same lane as `INSUFFICIENT_DATA` and
  `LOW_CONFIDENCE`), never to `NON_COMPLIANT` on its own, unless some
  other filter independently fails. Full reasoning and sourcing caveats
  in `SHARIAH_METHODOLOGY_NOTES.md` Section 2.

**Verified with a real test case, not just a synthetic one.** Boeing (BA)
turned out to be exactly the scenario this tier was built for: its SIC
code (3721, "Aircraft") isn't in either tier's SIC set — shared with
purely civilian aircraft manufacturers — so it isn't caught by SIC at all.
Its Yahoo industry label, `"aerospace & defense"`, matches the new
contested-tier keyword `"defense"`, correctly producing
`CONTESTED_CATEGORY` (verdict `QUESTIONABLE`) rather than a confident
`FAIL` or a silent `PASS` — reflecting that Boeing's business is
predominantly civilian aviation with a real, partial defense segment,
not a company that should be either cleanly excluded or cleanly ignored
on this basis.

**Two housekeeping fixes caught and applied in the same pass, not
originally in scope:** (1) `tobacco` had a keyword entry
(`"tobacco": "tobacco"`) in the very first, pre-two-signal design
(`market_data.py`'s original `PROHIBITED_SECTOR_KEYWORDS`), but was
silently dropped during the SIC/keyword restructure — it's restored here,
in the contested tier, with verified SIC codes (2100, 2111) added on top
of the keyword. (2) `conventional_financial_services` (`"credit
services"` keyword) was dropped the same way and is restored to the core
tier.

Confirmed no regression across all four offline test cases and no
previously-clean ticker (NVDA, JNJ, GOOGL, META) newly flagged; STZ and
MGM continue to correctly `FAIL` via the core tier (unaffected by this
change, since they were never in the contested category); JPM/BAC/WFC
continue to correctly `FAIL` via the core banking SIC mapping.

---

## 2026-07-11 — Business Activity redesigned as two independent signals (SIC + keyword)

**This is a real correctness fix, not a robustness nicety.** An 18-ticker
validation pass found that STZ (Constellation Brands, an actual alcohol
producer) and MGM (MGM Resorts, an actual casino operator) both PASSED
Business Activity under the old single-signal design — a hardcoded Yahoo
keyword dict with exactly one phrase per category
(`"beverages—wineries & distilleries"`, `"gambling"`). STZ's real Yahoo
label, `"beverages - brewers"`, differed only by dash character
(em-dash vs. plain hyphen) and word choice; MGM's, `"resorts & casinos"`,
simply had no matching keyword for casinos at all. Both companies' overall
verdicts only landed NON_COMPLIANT by coincidence, via an unrelated Debt
Ratio failure — a cleaner-balance-sheet company in either prohibited
sector would have been screened as COMPLIANT and shown to a user as
halal, unambiguously wrong.

**Fix:** Business Activity now checks two independent signals, either
sufficient to FAIL: (1) the company's SIC code (already fetched via
`get_sic_code()`, the same mechanism built for the depository-institution
sector profile) against a verified `PROHIBITED_SIC_RANGES` mapping, and (2)
a curated, normalized keyword list against Yahoo's sector/industry
strings. Full mapping, sourcing, and every rejected candidate code/keyword
(with the specific real company that would have been false-positived) is
in `DATA_PROVENANCE.md`.

**Verification surfaced several real SIC ambiguities worth remembering,
not just STZ/MGM:**
- SIC 2080 "Beverages" is shared by Coca-Cola/PepsiCo/Keurig Dr Pepper AND
  Constellation Brands/Diageo — too generic to use for alcohol detection;
  only 2082 "Malt Beverages" is safely alcohol-specific.
- No dedicated gambling/casino SIC code exists at all — MGM, Las Vegas
  Sands, Wynn, and Boyd Gaming all file under 7011 "Hotels & Motels,"
  identical to ordinary hotel chains. Gambling detection relies entirely
  on the keyword layer.
- Diversified defense primes (RTX, General Dynamics) are NOT reliably
  caught by SIC — they file under civilian-shared manufacturing codes
  (aircraft engines, shipbuilding), not defense-specific ones. Only
  relatively pure-play ordnance/missile/detection-systems makers
  (Ruger, Lockheed Martin, Northrop Grumman) have unambiguous SIC codes.
- "gaming" was considered and rejected as a gambling keyword — EA,
  Take-Two, and Roblox (video game publishers) share Yahoo's "electronic
  gaming & multimedia" label. "casino" was used instead, but this has its
  own confirmed trade-off: Marriott Vacations and Hilton Grand Vacations
  (pure timeshare, no gambling) share the identical "resorts & casinos"
  Yahoo label with MGM/Wynn/LVS/Boyd and will also be incorrectly flagged.
  Not in the validation set, so it didn't surface in that run, but it's a
  real, known consequence, not swept under the rug.
- Pork-specific food production and adult entertainment are confirmed not
  separable at the SIC level at all (matches what was anticipated before
  researching) — both remain keyword-only categories with no SIC signal.

**Architectural side effect:** the keyword-matching logic that used to
live in `market_data.py` (`PROHIBITED_SECTOR_KEYWORDS`) moved into
`screener.py`, alongside the new SIC logic and the rest of the AAOIFI
screening rules. `market_data.py` now only returns raw sector/industry
strings; it doesn't classify anything itself. This keeps all Business
Activity classification logic in one place instead of split across two
files, and let the filter's detail text always surface the raw SIC code,
description, and Yahoo industry string regardless of pass/fail, so a
human reviewer can sanity-check the classification itself, not just trust
the verdict.

The pre-existing manual-override path (a caller supplying
`involves_prohibited`/`prohibited_revenue_pct` directly, e.g.
`test_screener_offline.py`'s hand-built illustrative companies) is
unchanged and takes priority over the new auto-detection -- confirmed
zero regressions across all four offline test cases and no previously-
clean ticker (NVDA, COST, JNJ, GOOGL, META) newly flagged.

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
