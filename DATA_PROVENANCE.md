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

**Status: not yet audited.** Current `CONCEPT_MAP` fallback list:
`AccountsReceivableNetCurrent`, `ReceivablesNetCurrent`. No verification
pass run yet.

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

**Status: not yet audited.** Current `CONCEPT_MAP` fallback list:
`RevenueFromContractWithCustomerExcludingAssessedTax`, `Revenues`,
`SalesRevenueNet`. No verification pass run yet. Likely lower-risk than
`non_compliant_income` given revenue reporting is generally more
standardized than income-statement subcomponents, but not yet confirmed.
