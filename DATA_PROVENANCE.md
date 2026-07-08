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

---

## `total_debt`

**Status: not yet audited.** Current `CONCEPT_MAP` fallback list:
`LongTermDebtNoncurrent`, `LongTermDebt`, `DebtCurrent`,
`ShortTermBorrowings`, `LongTermDebtCurrent`. No dedicated cross-company
verification pass has been run on this field yet — placeholder pending the
same tiered audit applied to `shares_outstanding` and
`non_compliant_income`.

## `cash_and_interest_bearing_securities`

**Status: not yet audited.** Current `CONCEPT_MAP` fallback list:
`CashAndCashEquivalentsAtCarryingValue`, `CashCashEquivalentsAndShortTermInvestments`,
`ShortTermInvestments`. Partial signal surfaced incidentally during the
`non_compliant_income` recon: `CashAndCashEquivalentsAtCarryingValue` is
current for AAPL/MSFT but **stale since 2018-12-31 for JPM** — JPM's live
equivalent appears to be `CashAndDueFromBanks` (narrower) or
`CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents` (broader,
includes restricted cash), neither of which has been formally verified
against JPM's face financials yet. Placeholder pending a dedicated audit
pass.

## `accounts_receivable`

**Status: not yet audited for non-financials.** Current `CONCEPT_MAP`
fallback list: `AccountsReceivableNetCurrent`, `ReceivablesNetCurrent`. No
verification pass run yet for AAPL/MSFT specifically.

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
