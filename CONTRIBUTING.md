# Contributing

This is a free, open, non-commercial project — contributions, forks, and
questions are all welcome.

## Repo layout

| File | Purpose |
|---|---|
| `screener.py` | Core AAOIFI screening engine. No network calls. |
| `edgar_fetcher.py` | Pulls fundamentals from SEC EDGAR's free XBRL API. |
| `market_data.py` | Pulls market cap/dividends from Yahoo Finance via `yfinance`. |
| `run_screen.py` | End-to-end pipeline — the file you actually run. |
| `test_screener_offline.py` | Validates engine logic with no network needed. |
| `README.md` | Setup and usage. |
| `ENGINE_DOCUMENTATION.md` | Current scope, known limitations, and the multi-standard roadmap. |
| `DEVELOPMENT_PLAN.md` | Phase-by-phase build plan with step-level detail. |

## Running the tests

No network access needed for this one:

```bash
python test_screener_offline.py
```

This validates the AAOIFI filter logic against hand-built reference figures
and should always pass — if it doesn't, something in `screener.py` broke.

## Before proposing a change

- If you're changing `screener.py`'s filter logic, check it against
  `ENGINE_DOCUMENTATION.md` Section 1 (current thresholds) and Section 3
  (how other standards differ) — some "improvements" might actually be a
  different standard's methodology, not a bug fix to AAOIFI's.
- If you're adding a new data source or fixing an XBRL mapping issue, add a
  note to the validation log referenced in `DEVELOPMENT_PLAN.md` Phase 1.

## Questions or disagreements about methodology

Open a GitHub Issue. Genuine scholarly disagreements between standards are
expected and fine — the goal is to represent them accurately, not to pick a
winner.
