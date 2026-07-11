# Data Provenance

This document records, per fetched field, exactly which XBRL concept(s) or
data-source fields the engine pulls from, how confident we are in that
mapping, and what was verified directly against source filings (rather than
assumed from tag names alone).

It exists because XBRL tagging is not standardized across companies or
sectors — the same economic concept is often reported under different tag
names, in different namespaces, with different units, and some tags simply
go stale (companies stop reporting them) without any replacement appearing
under an obviously-related name. See [DECISION_LOG.md](DECISION_LOG.md) for
the reasoning behind how the engine handles this uncertainty.

**Tier legend** (used throughout):
- **Tier 1** — reported directly by the company under a verified tag; no
  estimation involved.
- **Tier 2** — estimated from a related but not identical reported figure
  (e.g. a securities balance used to estimate the income it generates).
- **Tier 3** — estimated from a blended/aggregate figure when no
  narrower breakdown is available.
- **Tier 4** — insufficient data; no reasonable estimate attempted.

**A note on "not yet audited" below:** that status is about *tag-mapping
accuracy* — whether the right XBRL concept is being pulled for a given
field — and is distinct from a separate systemic bug (now fixed, see
[DECISION_LOG.md](DECISION_LOG.md)) where `build_financial_data()` used to
silently convert *any* missing field to `0.0`, indistinguishable from a
real reported zero. That masking is fixed project-wide as of this writing
for every field in `FinancialData` — "not yet audited" fields below may
still have the *wrong* tag, but a genuinely missing value will now
correctly surface as `INSUFFICIENT_DATA` in the screening output rather
than a silent false `0.0`.

---

## Business Activity classification (SIC + keyword, two-signal)

**Status: fixed — was single-signal (Yahoo keyword only) and missed two
real prohibited-sector companies in an 18-ticker validation pass.**
STZ (Constellation Brands, an alcohol producer) and MGM (MGM Resorts, a
casino operator) both passed Business Activity — STZ's Yahoo label
`"beverages - brewers"` didn't match the hardcoded
`"beverages—wineries & distilleries"` (em-dash vs. plain hyphen), and
MGM's `"resorts & casinos"` didn't match the only casino-related keyword,
`"gambling"`. Both companies' overall verdicts only landed NON_COMPLIANT by
coincidence (an unrelated Debt Ratio failure) — a cleaner-balance-sheet
alcohol or gambling company would have passed entirely undetected.

**Fix: SIC code (primary signal) + curated keyword list (secondary
signal), either firing is sufficient to trigger its tier.** Every SIC code
below was verified two ways: (1) confirmed present on SEC's official SIC
reference (https://www.sec.gov/info/edgar/siccodes.htm), and (2) confirmed
as the *actual* SIC code of at least one real company in that category —
not assumed from the general SIC code's name alone.

**As of a later revision, these signals also split into two tiers** — see
[SHARIAH_METHODOLOGY_NOTES.md](SHARIAH_METHODOLOGY_NOTES.md) Section 2 for
the full reasoning. `weapons_and_defense` moved out of the FAIL-producing
core list into a separate `CONTESTED_CATEGORY` tier (produces
`FilterResult.CONTESTED_CATEGORY`, routes the verdict to `QUESTIONABLE`,
not `NON_COMPLIANT`), and `tobacco` was added to that same contested tier
(it had a keyword entry in the very first, pre-two-signal design but was
dropped by omission during the SIC/keyword restructure, and is restored
here in the contested tier rather than the core one). A previously-dropped
`conventional_financial_services` keyword (`"credit services"`) was also
restored to the core tier during this pass, for the same reason.

**CORE_PROHIBITED** (confident `FAIL` on a match):

| Category | SIC codes included | Verified against | Codes considered and REJECTED (with reason) |
|---|---|---|---|
| `conventional_banking` | 6021, 6022, 6029, 6035, 6036 | JPM, BAC, WFC (all 6021) | — |
| `conventional_insurance` | 6311, 6321, 6324, 6331, 6351, 6361, 6399, 6411 | PGR, BRK-B (both 6331) | 6411 (Insurance Agents, Brokers & Service) included but flagged as a boundary case — brokerage/distribution, not underwriting |
| `alcohol` | 2082 (Malt Beverages) | SAM/Boston Beer | **2080 "Beverages" REJECTED**: Coca-Cola (KO), PepsiCo (PEP), Keurig Dr Pepper (KDP) all use 2080 too — it's generic, not alcohol-specific. STZ, BF-B (Brown-Forman), and DEO (Diageo) all resolve to 2080, not a dedicated wine/spirits code — SEC does not appear to assign a distinguishable wine/spirits SIC to any current registrant, so wine/spirits producers are only caught by the keyword layer, not SIC |
| `gambling` | *(none)* | — | **7011 "Hotels & Motels" REJECTED**: MGM, LVS, WYNN, and BYD (Boyd Gaming) all resolve to 7011 — the same code ordinary non-gambling hotel chains use (Hyatt/H, Hilton/HLT are also 7011). No dedicated gambling/casino SIC code exists at all; detection relies entirely on the keyword layer |
| `adult_entertainment` | *(none)* | — | Motion-picture/theater codes (7812, 7822, 7829, 7830, 7841) are generic, shared with mainstream studios/theaters — not separable at the SIC level |
| `pork_products` | *(none)* | — | Meat-processing codes (2011 Meat Packing Plants, 2013 Sausages & Other Prepared Meat Products, 2015 Poultry Slaughtering and Processing) cover all meat/poultry types without distinguishing pork; verified directly against Smithfield Foods (SFD, the largest US pork producer, SIC 2011) and Hormel (HRL, beef/turkey/chicken as well as pork, also SIC 2011) sharing the identical code — not separable at the SIC level |
| `conventional_financial_services` | *(none)* | — | No dedicated SIC code identified distinct from banks proper; relies on the `"credit services"` keyword only |

**CONTESTED_CATEGORY** (produces `CONTESTED_CATEGORY`, not `FAIL` — routes
to `QUESTIONABLE`, see `SHARIAH_METHODOLOGY_NOTES.md` Section 2 for why):

| Category | SIC codes included | Verified against | Codes considered and REJECTED (with reason) |
|---|---|---|---|
| `weapons_and_defense` | 3480, 3760, 3812 | RGR/Sturm Ruger (3480), LMT/Lockheed Martin (3760), NOC/Northrop Grumman (3812) | **3724 "Aircraft Engines" and 3730 "Ship & Boat Building" REJECTED**: RTX (Raytheon Technologies) uses 3724, General Dynamics (GD) uses 3730 — both codes shared with purely civilian manufacturers, so diversified defense primes are NOT reliably caught by SIC at all. Boeing (BA) uses 3721 "Aircraft" — also excluded, also shared with civilian aerospace |
| `tobacco` | 2100 (Tobacco Products), 2111 (Cigarettes) | PM, MO, BTI (all 2111); TPB/Turning Point Brands (2100) | Universal Corp (UVV, leaf tobacco merchant) checked and found to use SIC 5150 "Wholesale-Farm Product Raw Materials" instead — too generic/shared with non-tobacco agricultural wholesalers to include |

**Confirmed via this restructure that Boeing (BA, SIC 3721 "Aircraft") is
correctly NOT caught by SIC in either tier** — its Yahoo label,
`"aerospace & defense"`, is what catches it, via the contested-tier
keyword `"defense"`. Result: `CONTESTED_CATEGORY`, routing BA's overall
verdict to `QUESTIONABLE` — not a confident `FAIL`, reflecting that
Boeing's business is predominantly civilian aviation with a real but
partial defense segment, exactly the kind of case this tier exists for.

**Keyword layer**: normalized (lowercase, dashes/underscores/punctuation
stripped) so an em-dash vs. plain-hyphen mismatch like the original STZ
miss can't recur. `"gaming"` was considered for the gambling category and
**explicitly rejected**: EA, Take-Two (TTWO), and Roblox (RBLX) — all video
game publishers, not gambling — share Yahoo's `"electronic gaming &
multimedia"` label, which contains `"gaming"` as a substring. `"casino"` is
more precise and fixes MGM's actual label without that false-positive risk.

**Known trade-off, not hidden:** Yahoo's `"resorts & casinos"` label is
shared at the industry-bucket level, not per-company. Marriott Vacations
(VAC, SIC 6531) and Hilton Grand Vacations (HGV, SIC 7000) — pure timeshare
companies with no casino operations — use the identical Yahoo label as
MGM/WYNN/LVS/BYD, so they will also match `"casino"` and FAIL Business
Activity incorrectly. Neither ticker was in the 18-ticker validation set,
so this doesn't show up there, but it's a real, confirmed consequence of
the fix, discovered while verifying the "casino" keyword rather than
assumed — SIC doesn't help distinguish them either (VAC/HGV's SIC codes
aren't in the gambling set, which is empty regardless).

**Filter output now always includes raw SIC code, SIC description, and raw
Yahoo industry string** in the Business Activity detail text, pass or
fail, so results can be sanity-checked against the classification itself.

---

## `shares_outstanding`

**Status: fixed.** The original `CONCEPT_MAP` looked for
`CommonStockSharesOutstanding` / `CommonStockSharesIssued` in the `us-gaap`
namespace. Neither tag carries this concept for any of the three companies
checked (AAPL, MSFT, JPM) — it doesn't exist under `us-gaap` at all for this
purpose.

The correct tag is **`dei:EntityCommonStockSharesOutstanding`** — note the
`dei` (Document and Entity Information) namespace, not `us-gaap`, and it's
reported in **`shares`** units, not `USD`. This was confirmed consistent
across all three companies:

| Company | Tag | Namespace | Unit | Latest value found |
|---|---|---|---|---|
| AAPL | `EntityCommonStockSharesOutstanding` | `dei` | shares | 2026-04-17 |
| MSFT | `EntityCommonStockSharesOutstanding` | `dei` | shares | 2026-04-23 |
| JPM | `EntityCommonStockSharesOutstanding` | `dei` | shares | 2026-03-31 |

**Implication for `edgar_fetcher.py`:** `_latest_value()` currently hardcodes
both the namespace (`us-gaap`) and the unit type (`USD`) it searches. This
field needs its own lookup path that checks the `dei` namespace and reads
`shares`-unit entries, since the generic `us-gaap`/`USD` walk will never find
it no matter what tag names are added to the fallback list.

---

## `non_compliant_income`

**Status: partially resolved — tiered approach required, not a single fallback list.**

Tag availability and staleness for this field vary enormously by company and
sector, and staleness is company-specific rather than following a single
industry-wide cutoff date (see [DECISION_LOG.md](DECISION_LOG.md) for why a
tiered estimation system was adopted instead of one universal tag list).

| Company | Tag used | Tier | Verified against | Notes |
|---|---|---|---|---|
| JPM | `InterestIncomeOperating` | 1 (reported, gross) | 10-K Consolidated Statement of Income + R113 note ("Interest Income and Interest Expense (Details)") | `InvestmentIncomeInterest` is a subcomponent already folded into this total ($28,032M of $193,341M FY2025) — do NOT sum, would double-count by ~$18–28B/year. |
| MSFT | `InvestmentIncomeNet` | 1 (reported, gross) | 10-K R48 note ("Components of Other Income (Expense), Net") | "Net" is standard US-GAAP taxonomy naming, not netted against expense — verified dollar-for-dollar against the "Interest and dividends income" line across 3 fiscal years. |
| AAPL | none — estimated via `MarketableSecuritiesCurrent` | 2 (securities-only estimate) | N/A — no live tag exists | `InvestmentIncomeInterestAndDividend` stale since FY2023 ($3.75B last value), no live substitute found after a full-taxonomy sweep. |

**Other candidates investigated and rejected:**
- `InterestIncomeExpenseNet` (JPM) — rejected as the primary tag because it's
  *net* interest income (interest income minus interest expense on JPM's own
  liabilities), which understates gross non-compliant income for
  purification purposes. `InterestIncomeOperating` (the gross figure) is
  correct instead.
- `OtherNonoperatingIncomeExpense` (AAPL/MSFT catch-all) — considered as a
  broader substitute when dedicated interest-income tags go stale, but for
  AAPL specifically it stops updating at the exact same FY2023 cutoff as
  `InvestmentIncomeInterestAndDividend`, so it doesn't buy any additional
  recency. It also blends non-interest items (FX remeasurement, equity-method
  gains/losses, etc.), making it noisier even where it is current.

**Confidence band around the 5% Non-Permissible Income Ratio threshold
(estimated figures only):** since this field's Tier 2/3 estimates carry
more uncertainty than a reported figure, the screening filter that gates
on `non_compliant_income / total_revenue` (see
[SHARIAH_METHODOLOGY_NOTES.md](SHARIAH_METHODOLOGY_NOTES.md) Section 1)
treats a computed ratio between **3%–7%** (a symmetric ±2 points around
the 5% threshold) as `LOW_CONFIDENCE` rather than a confident PASS/FAIL,
specifically when the figure came from an estimate rather than a reported
number. Reported figures are never subject to this band — they're
evaluated at face value regardless of proximity to 5%.

**This ±2-point width is a provisional starting value, not empirically
derived.** It hasn't been calibrated against actual estimate-vs-reported
divergence, because too few companies currently have *both* an estimated
figure (from a prior period, say) and a subsequently reported one to
compare directly — AAPL is presently the only company in this project's
research where the estimation path has even been exercised. Once more
companies pass through Tier 2/3 estimation, or once a company's estimated
figure can be checked against a later reported one for the same fiscal
year, this band should be revisited: it may be too generous (masking real
estimate error) or too narrow (flagging LOW_CONFIDENCE more often than the
estimate's true precision warrants).

---

## `total_debt`

**Status: fixed for AAPL/MSFT — was silently capturing only non-current
long-term debt.** The original `CONCEPT_MAP` treated its 5-tag list as a
*fallback* (first match wins), so for both companies the first hit
(`LongTermDebtNoncurrent`) short-circuited the rest — commercial paper and
the current portion of long-term debt were silently dropped, understating
total debt.

| Company | Tags summed | Tier | Verified against | Notes |
|---|---|---|---|---|
| AAPL | `LongTermDebtNoncurrent` ($78,328M) + `LongTermDebtCurrent` ($12,350M) + `CommercialPaper` ($7,979M) = **$98,657M** | 1 (reported, summed) | FY2025 10-K (all three tags, all as of 2025-09-27) | `LongTermDebt` ($90,678M) exists but is a combined current+noncurrent total — excluded to avoid double-counting the current portion. |
| MSFT | `LongTermDebtNoncurrent` ($40,152M) + `LongTermDebtCurrent` ($2,999M) + `CommercialPaper` ($0) = **$43,151M** | 1 (reported, summed) | FY2025 10-K (all as of 2025-06-30) | Same `LongTermDebt` ($43,151M) combined-total trap confirmed here too — excluded for the same reason. |

`CONCEPT_MAP["total_debt"]` now uses `"mode": "sum"`: `LongTermDebtNoncurrent`,
`LongTermDebtCurrent`, `CommercialPaper`, `DebtCurrent`, `ShortTermBorrowings`
(the last two as fallback-style alternates for companies that don't use the
`LongTermDebtCurrent` name — not yet seen in AAPL/MSFT/JPM, kept from the
original list). `LongTermDebt` is deliberately excluded, see above.

JPM's debt figure is untouched by this fix (already resolved via the same
now-summed concepts, all real components rather than a combined total) —
the deposits-as-debt question for banks remains a separate, unresolved
methodology question, not addressed here.

## `cash_and_interest_bearing_securities`

**Status: fixed for AAPL/MSFT — was silently capturing only cash,
missing all interest-bearing securities.** Same root cause as
`total_debt`: the original fallback list's first match
(`CashAndCashEquivalentsAtCarryingValue`) short-circuited before reaching
any securities tag, so the liquidity ratio was computed off cash alone.

| Company | Tags summed | Tier | Verified against | Notes |
|---|---|---|---|---|
| AAPL | `CashAndCashEquivalentsAtCarryingValue` ($35,934M) + `MarketableSecuritiesCurrent` ($18,763M) + `MarketableSecuritiesNoncurrent` ($77,723M) = **$132,420M** | 1 (reported, summed) | FY2025 10-K (all as of 2025-09-27) | Clean — all three components from the same filing/date. |
| MSFT | `CashAndCashEquivalentsAtCarryingValue` ($30,242M) + `ShortTermInvestments` ($64,323M) + `LongTermInvestments` ($15,405M) = **$109,970M** | 1 (reported, summed) | FY2025 10-K (all as of 2025-06-30) | **Differs from an earlier external cross-check (Gemini), which put this figure around $128,265M using `LongTermInvestments` ≈ $33,700M.** Verified directly against MSFT's raw company facts: $33,683M is real, but it's MSFT's **Q3 FY2026** balance (as of 2026-03-31) — three quarters *after* the FY2025 10-K everything else here is dated from. The correct, period-consistent value for a coherent as-of-one-date balance sheet snapshot is $15,405M (FY2025 10-K, as of 2025-06-30). Using the newer, mismatched-period figure would have quietly mixed two different reporting dates into a single ratio. **This is a concrete reminder that an external AI-generated cross-check is a trigger to investigate further, not a ground-truth value to copy directly** — the same lesson as the 33.33%-vs-30% tradability-threshold error caught earlier (see `DECISION_LOG.md`). |

`CONCEPT_MAP["cash_and_interest_bearing_securities"]` now uses `"mode":
"sum"`: `CashAndCashEquivalentsAtCarryingValue`, `MarketableSecuritiesCurrent`,
`MarketableSecuritiesNoncurrent`, `ShortTermInvestments`, `LongTermInvestments`.
`CashCashEquivalentsAndShortTermInvestments` is deliberately excluded — it's
a combined cash+short-term-investments tag (MSFT reports it) that would
double-count against the atomic components above.

**A separate, un-actioned observation surfaced by this fix:** the
engine's `_latest_entry()` helper prefers the most recent **10-K** entry
over a more recent 10-Q whenever any 10-K entry exists at all for a
concept — a reasonable default for duration/flow facts (you generally want
a full fiscal year of revenue, not a partial quarter), but arguably wrong
for instant/balance-sheet facts like `LongTermInvestments`, where a more
recent quarterly snapshot is a *more current*, not less complete,
data point. This wasn't changed as part of this fix (out of scope — the
task here was the sum-vs-fallback bug, not the form-preference logic), but
it's worth a dedicated look before this codebase leans further on
balance-sheet figures.

**JPM's cash/securities figure is untouched by this fix.** Its own,
separate staleness issue remains unresolved:
`CashAndCashEquivalentsAtCarryingValue` is **stale since 2018-12-31 for
JPM** — JPM's live equivalent appears to be `CashAndDueFromBanks`
(narrower) or `CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents`
(broader, includes restricted cash), neither of which has been formally
verified against JPM's face financials yet. Placeholder pending a
dedicated audit pass.

## `accounts_receivable`

**Status: not yet audited for non-financials.** Current `CONCEPT_MAP`
fallback list: `AccountsReceivableNetCurrent`, `ReceivablesNetCurrent`. No
verification pass run yet for AAPL/MSFT specifically.

**AAPL — reported, not fixed, methodology question flagged:** the current
tag (`AccountsReceivableNetCurrent`, $39,777M FY2025) captures only
"Accounts receivable, net" — trade receivables owed by customers. AAPL
separately reports `NontradeReceivablesCurrent` ($33,180M FY2025), its
"Vendor non-trade receivables" line (amounts owed by manufacturing/supply
partners, not customers) — confirmed to exist as its own real tag, not
currently included anywhere. **This is deliberately left unchanged pending
a decision, not treated as a bug**: whether AAOIFI's receivables ratio
concept is meant to capture *all* amounts owed to the company (in which
case non-trade receivables should be summed in, roughly doubling AAPL's
reported receivables figure) or specifically *trade* receivables from
customers (in which case the current tag is already correct) looks like a
genuine methodology question, not a data-fetching gap — flagged here for a
decision before any code change.

**Depository institutions (banks): explicitly `not_applicable`, by design.**
Banks don't report `AccountsReceivableNetCurrent`/`ReceivablesNetCurrent`
the way non-financials do — there's no equivalent concept in the same
sense. Rather than let this surface as a silent `None` (which previously
caused `illiquid_assets` to be slightly overstated for JPM, and caused the
Receivables Ratio *screening filter* to silently show a false 0.00% pass),
the `depository_institution` sector profile (see
[DECISION_LOG.md](DECISION_LOG.md) "Sector, not just Shariah standard...")
now marks this field `not_applicable` explicitly, and the Receivables Ratio
filter reports `INSUFFICIENT_DATA` with a clear explanation rather than a
false pass or a silent zero.

**Open question, deliberately not answered here:** does AAOIFI's
receivables ratio filter meaningfully apply to depository institutions at
all? Non-financials use this ratio as a liquidity/quality-of-assets proxy;
banks' balance sheets are structured entirely differently (loans and
deposits, not trade receivables), so it's unclear whether "not applicable"
is the right permanent answer or whether banks need an entirely different,
bank-specific filter in this ratio's place. This may be as much a fiqh
question (does AAOIFI standard No. 21 intend this filter to apply to banks,
given banks are excluded from compliance on business-activity grounds
anyway?) as a data-availability one. Surfaced here for scholarly input, not
resolved unilaterally in code.

**Still pending:** a dedicated audit pass for non-financials (AAPL, MSFT),
alongside `total_debt` below.

## `total_assets`

**Status: not yet audited**, though low-risk — `Assets` is a single,
near-universal tag with no known ambiguity encountered so far in this
project's research. Worth a quick confirmation pass rather than a full
audit.

## `illiquid_assets`

**Status: not yet audited.** This is not a single reported XBRL concept —
`edgar_fetcher.py` derives it as `total_assets - (cash_and_interest_bearing_securities + accounts_receivable)`,
mirroring AAOIFI's own definition. Since it's a derived figure, its accuracy
is entirely dependent on the two input fields above being correctly mapped
first (`cash_and_interest_bearing_securities`, `accounts_receivable`) — no
separate tag-mapping audit is applicable here, but it should be
spot-checked against a few real 10-Ks once those two dependencies are
confirmed.

## `total_revenue`

**Status: not yet audited for non-financials** (AAPL, MSFT). Current
`CONCEPT_MAP` fallback list: `RevenueFromContractWithCustomerExcludingAssessedTax`,
`Revenues`, `SalesRevenueNet`. Likely lower-risk than `non_compliant_income`
for non-financials given revenue reporting is generally more standardized
than income-statement subcomponents, but not yet confirmed.

**Depository institutions (banks): confirmed broken, now fixed via sector
profile.** JPM's `Revenues` tag resolves to $182,447M, verified against
JPM's actual 10-K Consolidated Statement of Income to be **"Total net
revenue"** — already netted against JPM's own interest expense. This was
being divided into `non_compliant_income` (a *gross*, pre-netting figure),
producing a purification percentage over 100%. The `depository_institution`
sector profile now reconstructs a true gross revenue figure instead:
`NoninterestIncome` ($87,004M FY2025, verified == "Noninterest revenue")
`+ InterestIncomeOperating` ($193,341M FY2025, verified == "Total interest
income") `= $280,345M`. See
[DECISION_LOG.md](DECISION_LOG.md) "Sector, not just Shariah standard..."
for the full reasoning.
