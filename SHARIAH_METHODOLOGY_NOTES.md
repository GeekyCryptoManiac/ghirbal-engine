# Shariah Methodology Notes

This document is written for a Shariah-knowledgeable reviewer, not a
software developer. It explains, in plain terms, how this engine handles
one specific and important source of uncertainty — incomplete company
financial disclosures — and where it currently falls short. It is meant to
be the starting point for scholarly review of these specific choices, not a
finished, self-certifying methodology statement.

The technical detail behind everything summarized here lives in
[DATA_PROVENANCE.md](DATA_PROVENANCE.md) (what data was checked, and
against which company filings) and [DECISION_LOG.md](DECISION_LOG.md) (why
each choice was made, in the order it was made). This document is the
plain-language layer above both.

---

## 1. Which version of AAOIFI Standard 21 does this engine follow?

AAOIFI Standard No. 21 originally screened a stock on five effective
dimensions:

1. **Business activity** (qualitative) — the company's core business must
   not be in a prohibited sector.
2. **Debt ratio** — interest-bearing debt ≤ 30% of market capitalization.
3. **Liquidity ratio** — interest-bearing deposits/securities ≤ 30% of
   market capitalization.
4. **Non-permissible income ratio** — non-compliant income ≤ 5% of total
   income (the basis for dividend purification, but originally also a
   pass/fail gate in its own right).
5. **Tangible-asset minimum (tradability)** — a floor on illiquid/tangible
   assets, below which AAOIFI treats the shares as tradable only at par
   value, not market price.

AAOIFI's later **Standard 59 (Sale of Debt)** formally **removed the
tangible-asset/tradability minimum** from the screening criteria. The
stated reasoning: this requirement structurally disadvantaged
service-sector companies that hold few tangible assets by the nature of
their business model (software, consulting, asset-light services), not
because of any actual impropriety in how they operate. A company can be
fully halal in its business activity and financial ratios while simply
not owning much physical property, plant, or equipment — Standard 59
treats penalizing that as an artifact of the filter's design, not a
meaningful Shariah signal.

**Ghirbal Engine deliberately follows the PRE-Standard-59 version of
AAOIFI on this specific point** — it keeps the tradability filter rather
than dropping it. The reasoning: the tangible-asset requirement remains a
meaningful, conservative safeguard against a stock functioning as a pure
cash/receivables instrument in substance, and dropping it would make this
engine less rigorous than several competing screeners' stated
methodology — being at least as conservative as existing tools was an
explicit goal of this project. This is a deliberate choice to keep an
older, stricter AAOIFI position, not an oversight or a failure to track
AAOIFI's current text.

**Two additional decisions surfaced alongside this one:**

**(a) Non-permissible-income ratio gate — now implemented, with
confidence-aware handling for estimated figures.** The engine now applies
the ≤5%-of-total-income threshold as its own pass/fail filter
("Non-Permissible Income Ratio"), not only as an input to the dividend
purification percentage — this ratio is present as a screening gate in
**both** the original and the current AAOIFI Standard 21, and its earlier
absence as a real gate was a genuine gap, not a stylistic choice.

Because this ratio's numerator (non-compliant income) is sometimes a
**reported** figure and sometimes an **estimated** one (see Section 3), the
filter treats the two differently near the threshold:

- **Reported figures are evaluated at face value** — PASS (≤5%) or FAIL
  (>5%), regardless of how close to 5% the value lands. A company's own
  filed figure isn't second-guessed just because it's near a round number.
- **Estimated figures get a symmetric ±2-point confidence band around the
  5% threshold (3%–7%).** Inside that band, the filter returns
  **LOW_CONFIDENCE** rather than a confident PASS or FAIL, and the overall
  verdict becomes QUESTIONABLE (unless something else independently fails
  outright). Outside the band — comfortably below 3% or above 7% — an
  estimated figure can still produce a confident PASS or FAIL; only the
  near-threshold zone is treated as genuinely uncertain.

**Why symmetric, and why on both sides of the threshold:** an estimate's
margin of error doesn't know which direction the truth actually lies in.
A ratio estimated at 4% could really be 2% (comfortably compliant) or 6%
(non-compliant) — the uncertainty cuts both ways, so the engine can't
confidently assert either a false PASS just below the line or a false FAIL
just above it. Symmetric bands around the threshold, rather than only
flagging uncertainty on the "might actually fail" side, reflect that the
estimate itself isn't precise in either direction, not just conservative in
one direction (contrast this with the *conservative-direction* principle in
Section 4, which applies to how the estimate is initially computed, not to
how confidently a computed value should be trusted afterward).

**This ±2-point band is a provisional starting value, not a rigorously
derived one.** It has not been calibrated against how far a real Tier 2
securities-based estimate actually tends to diverge from a company's
subsequently reported figure, because too few companies currently have
both an estimated and a reported figure to compare directly (see
`DATA_PROVENANCE.md`). It should be revisited — tightened or widened — once
enough estimated-vs-reported pairs exist to check empirically whether ±2
points is too generous, too narrow, or roughly right.

**(b) The Receivables Ratio filter is not, and never was, part of AAOIFI
Standard 21 in any version.** It is adapted from the **MSCI Islamic Index
Series** methodology, which includes its own accounts-receivable-plus-cash
ratio as part of its screening criteria. The engine keeps this filter — it
is a reasonable additional safeguard — but it should be labeled honestly as
**"Receivables Ratio (MSCI-derived, not AAOIFI)"** rather than implied as
an AAOIFI-native criterion. Presenting it as AAOIFI without qualification
would misrepresent which standard actually requires it.

**A note on sourcing:** this synthesis is based on secondary academic and
industry sources describing AAOIFI Standard 21 and Standard 59, not the
primary AAOIFI standard text itself (which is paywalled/access-restricted).
This is exactly the kind of claim that should be verified against the
primary AAOIFI text, or by a Shariah reviewer with direct access to it,
before being treated as final — see Section 6 below.

---

## 2. Core-prohibited vs. contested-category business activities

The Business Activity filter treats prohibited sectors as **two tiers, not
one flat list** — because the underlying scholarly and practitioner
consensus behind them is not actually uniform, and presenting them as
equally settled would misrepresent that.

**Core prohibited** (conventional banking, conventional insurance, alcohol,
gambling, adult entertainment, pork-related production): these rest on
direct, high-consensus classical grounding — riba (interest) for banking,
gharar (excessive uncertainty) for conventional insurance, and explicit
textual prohibitions for alcohol, gambling, and pork. Every major
Shariah-compliant screening methodology this project has reviewed (AAOIFI,
DJIM, MSCI, Malaysia's SAC, FTSE — see `ENGINE_DOCUMENTATION.md` Section 3)
excludes these outright, without meaningful disagreement on whether they
belong on the list at all (only on the *thresholds* applied around them).
A match here produces a confident `FAIL`.

**Contested category** (weapons/defense, tobacco): real screening activity
exists around both, but the treatment diverges materially across sources,
and neither rests on the same direct textual grounding as the core list
above:

- **AAOIFI's own Standard 21 business-activity criteria, per the secondary
  sources this project has reviewed, do not explicitly name weapons or
  defense manufacturing** the way they explicitly name banking, insurance,
  alcohol, and gambling. This is a claim about what secondary sources
  *describe* AAOIFI as saying, not a direct reading of AAOIFI's primary
  text (paywalled, as noted in Section 1) — flagged for the same
  verification a Shariah reviewer should apply throughout this document.
- **DJIM (Dow Jones Islamic Market)** is described in the sources reviewed
  as applying a blanket exclusion to weapons/defense manufacturing —
  treating it as a core exclusion, not a contested one, from DJIM's own
  perspective.
- **Zoya** (a widely-used consumer Shariah-screening app) is reported to
  treat weapons/defense and tobacco as a **secondary or discouraged**
  concern — surfaced to the user as a flag worth knowing about, rather
  than an automatic disqualification the way conventional banking is.
- **Tobacco** sits similarly: widely treated as impermissible in practice
  across many screening services, but the reasoning commonly cited rests
  more on general harm-avoidance principles (Islamic legal maxims around
  avoiding harm to oneself and others) than the same direct riba/gharar-
  style textual prohibition underlying the core list.

In short: real practitioners and real screening tools disagree with each
other on whether weapons/defense and tobacco belong in the same bucket as
conventional banking — which is a genuinely different situation from the
core list, where the disagreement is only ever about thresholds, never
about whether the category belongs on the list.

**What this means in the engine's output:** a company whose SIC code or
Yahoo industry label matches the contested category (`weapons_and_defense`
or `tobacco`) gets a `CONTESTED_CATEGORY` filter result, not `FAIL` — and
the overall verdict routes to `QUESTIONABLE`, not `NON_COMPLIANT`, unless
something else independently fails. This is a deliberate choice to
**present the flag rather than resolve it** — the engine is not equipped
to adjudicate a live disagreement between DJIM's blanket exclusion and
Zoya's secondary-concern treatment, so it surfaces the classification (SIC
code, description, and matched keyword) and leaves the compliance judgment
to the user, exactly as a scholar or a user with a specific standard's
requirements in mind would want to apply their own threshold here rather
than have one silently assumed for them.

**Real example surfaced during validation:** Boeing (BA) is a primarily
civilian aircraft manufacturer (SIC 3721 "Aircraft," not one of the
pure-play ordnance/missile SIC codes in `CORE_PROHIBITED_SIC`/
`CONTESTED_CATEGORY_SIC` — see `DATA_PROVENANCE.md`), but Yahoo's industry
label for it is `"aerospace & defense"`, which matches the contested
`"defense"` keyword. The engine reports `CONTESTED_CATEGORY`, not `FAIL` —
correctly reflecting that Boeing's defense segment is real and worth
knowing about, without asserting a confident disqualification for a
company whose business is predominantly civilian aviation.

---

## 3. What "estimated" vs. "reported" means for a given verdict

For every stock this engine screens, one of the inputs is **non-compliant
income** — mainly interest income — which must be identified so that the
correct proportion of any dividend received can be purified (donated) per
AAOIFI Standard No. 21.

Some companies report this figure clearly and directly in their financial
filings. When they do, the engine uses that reported number as-is — this is
labeled internally as **"Tier 1."**

Many companies, however, do not report this figure at all, or stopped
reporting it in a form the engine can find. In those cases, the engine
**estimates** the figure from related information that *is* reported (for
example, the size of a company's short-term securities holdings, which
generate interest). This is labeled **"Tier 2"** or **"Tier 3"** depending on
how indirect the estimate is. If no reasonable estimate is possible at all,
the engine flags the result as **"Tier 4" — insufficient data** rather than
guessing.

**Why this distinction matters for interpreting a verdict:** a "compliant"
result built on Tier 1 data reflects what the company actually disclosed. A
"compliant" result built on Tier 2 or 3 data reflects the engine's estimate
of what the company likely earned in non-compliant income, which carries
more uncertainty than a disclosed figure. Neither is fabricated — the
estimation methods are documented and, per the principle below, deliberately
biased toward *not* understating non-compliance — but a reviewer evaluating
whether the tool's verdicts are trustworthy should weight Tier 1 results
differently from Tier 2/3 ones, and should know which tier produced any
given verdict before relying on it for a real purification decision.

## 4. Why a conservative-leaning estimate, and the reasoning behind that direction

When the engine must estimate rather than use a reported figure, it is
deliberately designed to **round toward treating more income as
non-compliant, not less**, whenever there's genuine uncertainty about the
true figure.

The reasoning: the cost of being wrong is not symmetric.

- If the engine **underestimates** non-compliant income, a user may
  purify (donate) too little. The unpurified remainder is income that
  Islamically should not have been retained — a real Shariah shortfall on
  the user's part, caused by the tool's estimate, that the user has no way
  of detecting since they trusted the figure the tool gave them.
- If the engine **overestimates** non-compliant income, a user donates
  more than was strictly necessary. This is a real cost — money leaves the
  user's pocket that didn't strictly need to — but it is not a religious
  failure. Excess charity is not sinful in the way retaining tainted income
  is.

Given that asymmetry, the engine treats "when genuinely unsure, estimate
higher" as the safer default direction whenever a reported figure isn't
available. This is a judgment call about how to handle uncertainty, not a
claim that the estimate is accurate — a scholar reviewing this should feel
free to challenge whether this is the right default, or whether a different
convention (e.g., flagging for manual review more aggressively rather than
estimating at all) would be more appropriate for a given use case.

## 5. Explicitly named gaps NOT covered by the current estimate

The engine's non-compliant-income estimation currently only accounts for
interest/investment income visible through the specific data sources and
tag types it checks. The following income types are **known to exist in
principle for some companies** but are **not currently detected, estimated,
or included in any tier** — meaning they are silently absent from the
engine's non-compliant-income figure entirely, not conservatively estimated:

- **Equity-method investment income** — income a company recognizes from
  minority-stake investments in other entities, which may themselves hold
  interest-bearing assets or engage in non-compliant activity. The engine
  does not currently attempt to look through to what a given equity-method
  investee actually does.
- **Finance-lease interest income** — interest income embedded in
  finance-lease arrangements a company is a lessor under. Where checked
  during this project's research, this appeared as an *expense*-side tag
  for the companies reviewed, but the possibility of a lessor-side
  interest-income equivalent has not been ruled out for other companies.
- **Interest embedded in blended "other income (expense), net" lines** —
  some companies report interest/investment income only as one unlabeled
  component inside a broader catch-all income-statement line, with no
  separately disclosed breakdown. Where this blended line is the *only*
  disclosure available, the engine either falls back to a lower estimation
  tier using a different (balance-sheet-based) approach, or flags
  insufficient data — it does not currently attempt to extract an interest
  component from a blended figure.
- **Related-party loan interest** — interest income a company earns on
  loans made to related parties (e.g., officers, affiliates, joint
  ventures), which is generally disclosed, if at all, only in footnotes
  rather than structured, machine-readable data.

**These are flagged here deliberately as known limitations requiring manual
review, not gaps that should be assumed to be immaterial or silently
absorbed into the automated figure.** A user or reviewer relying on this
tool for a specific investment decision, particularly involving a company
with material minority-stake holdings, lessor financing activity, or
related-party lending, should treat the automated non-compliant-income
figure as incomplete for that company and seek the underlying filing detail
directly.

## 6. Invitation for scholarly review

This document exists specifically to invite correction. The choices
described above — what counts as "conservative," whether overestimation is
in fact the right default in every case, whether the four-tier system
represents a reasonable line between "estimate" and "flag as unknown," and
whether the named gaps in Section 5 are the right ones to prioritize
closing first — were made by someone building the software, not by a
Shariah scholar reviewing it.

If you are reviewing this methodology and disagree with any specific
choice — the tiering structure, the conservative-direction principle, the
prioritization of gaps, or anything else — please open a GitHub Issue on
this repository describing the concern. The goal of this project is to
represent Shariah screening methodology accurately and defensibly, not to
defend whatever the current implementation happens to do. Concrete
disagreements, even ones that require rethinking a tier's approach
entirely, are the most useful kind of feedback this document can receive.
