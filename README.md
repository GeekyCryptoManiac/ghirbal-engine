# Halal Stock Screening Engine (AAOIFI Standard No. 21)

A from-scratch, free/open screening engine that applies all five AAOIFI
compliance filters (not the commonly-cited three) plus mandatory dividend
purification, using free public data sources.

## Files

| File | Purpose |
|---|---|
| `screener.py` | Core engine. Pure logic, no network calls. |
| `edgar_fetcher.py` | Pulls fundamentals (debt, cash, receivables, assets, revenue, interest income, shares outstanding) from SEC EDGAR's free XBRL API. |
| `market_data.py` | Pulls market cap, dividend/share, and sector/industry from Yahoo Finance via `yfinance`. |
| `run_screen.py` | End-to-end pipeline you actually run: `python run_screen.py AAPL MSFT JPM` |
| `test_screener_offline.py` | Validates the engine's filter logic against hand-built reference figures — no network needed. |

## The Five Filters

1. **Business Activity** — primary business must not be in a prohibited
   sector (conventional banking/insurance, alcohol, gambling, tobacco,
   pork, adult entertainment); incidental prohibited revenue must be <5%.
2. **Debt Ratio** — interest-bearing debt / market cap <= 30%.
3. **Liquidity Ratio** — (cash + interest-bearing securities) / market
   cap <= 30%.
4. **Receivables Ratio** — accounts receivable / market cap <= 30%.
   *(This and #5 are the two filters most platforms skip.)*
5. **Tradability** — illiquid/tangible assets must be >= 30% of total
   assets, or AAOIFI treats the shares as tradable only at par value,
   not market price.

Plus: **dividend purification** — regardless of overall verdict, the
proportion of income from non-compliant sources (mainly interest income)
must be donated from any dividend received.

All thresholds are constructor parameters on `HalalScreener`, not
hardcoded — different Shariah boards interpret exact cutoffs (30% vs
33%) differently, so tune these against your own AAOIFI research rather
than trusting the defaults blindly.

## What's proven vs. what's still being validated

**Proven, offline:** the engine logic itself. Run
`python test_screener_offline.py` — it screens four illustrative
companies (clean tech co, conventional bank, debt-heavy energy co,
cash-shell) against hand-entered reference figures and produces correct
pass/fail/verdict/purification math for each. This validates the AAOIFI
logic is implemented correctly.

**Validated against a small real-data set so far:** `edgar_fetcher.py` has
been run against live SEC EDGAR data for AAPL, MSFT, and JPM. This
surfaced real XBRL tag-mapping gaps — see
[DATA_PROVENANCE.md](DATA_PROVENANCE.md) for exactly what's been verified
per field, and [DECISION_LOG.md](DECISION_LOG.md) for how the engine
handles the gaps it found. The full Phase 1 validation set (15–20 tickers,
per `DEVELOPMENT_PLAN.md`) has not yet been run.

## To run it for real

```bash
pip install requests yfinance
python edgar_fetcher.py      # smoke test EDGAR alone
python market_data.py        # smoke test Yahoo Finance alone
python run_screen.py AAPL MSFT JPM XOM   # full pipeline
```

Before running `edgar_fetcher.py`, edit the `USER_AGENT` constant — SEC
EDGAR requires a real identifying string + contact email or it will
reject requests with a 403.

## Known rough edges to expect on first real run

- **XBRL tagging isn't perfectly standardized** across companies — see
  [DATA_PROVENANCE.md](DATA_PROVENANCE.md) for the field-by-field record of
  what's been verified so far.
- **Illiquid assets is approximated** as total assets minus liquid
  components, since there's no single XBRL tag for it — reasonable as a
  first pass, worth spot-checking against a few 10-Ks by hand.
- **Business activity screening is only a first-pass auto-flag** from
  Yahoo's sector/industry labels. It will correctly catch obvious cases
  (a bank, an insurer) but will miss mixed-activity companies (e.g. a
  conglomerate with a small conventional-finance subsidiary) — this is
  exactly where your qualitative research judgment stays essential, not
  a place to trust automation blindly.
- **Market cap denominator** here is a spot value; the stricter AAOIFI
  interpretation uses a 12- or 36-month average. Easy to add once you
  decide which convention to commit to.
