# Development Plan — Halal Stock Screening Engine

This plan is phase-gated: each phase has a goal, an ordered set of concrete
steps, a deliverable, and an explicit exit condition. Steps are meant to be
followed roughly in order — later steps often depend on earlier ones working
first. Don't move to the next phase until the exit condition is genuinely
met, not "mostly working."

Effort is sized Small / Medium / Large rather than calendar dates, since this
is spare-time work.

---

## Phase 1 — Validate the engine against real data
**Goal:** Prove the AAOIFI logic produces defensible verdicts on actual US
companies, not just hand-built test cases.

**Steps:**
1. Move the codebase to an environment with real internet access (your own
   machine — the current sandbox blocks `data.sec.gov` and Yahoo Finance).
2. Install dependencies: `pip install requests yfinance`.
3. Edit the `USER_AGENT` constant in `edgar_fetcher.py` with your real name
   and email — SEC EDGAR rejects requests without a genuine identifier.
4. Run `python edgar_fetcher.py` on its own first. This confirms the
   ticker→CIK mapping and a single company's fundamentals fetch correctly,
   before any other moving part is involved.
5. Run `python market_data.py` on its own. Confirms Yahoo market cap and
   dividend data independently.
6. Run `python run_screen.py AAPL` — the smallest full end-to-end test,
   one ticker only.
7. Manually check the raw fetched values against Apple's actual 10-K to
   confirm the XBRL concept mapping is pulling the right line items, not
   just *a* number that happens to parse.
8. Build a 15–20 ticker test set: several obviously-compliant (tech),
   several obviously-non-compliant (banks, insurers), several borderline
   (debt-heavy industrials, cash-rich holding companies).
9. Run the full pipeline on the whole test set.
10. Look up the same tickers on HalalScreener's and/or Halal Terminal's
    free tier, recording their verdicts.
11. Build a validation log: ticker | your verdict | competitor verdict |
    agree? | notes.
12. For every disagreement, determine whether it's a bug (fix it) or a
    genuine methodology difference (document why).
13. Re-run any tickers affected by a fix.
14. Repeat steps 9–13 until every disagreement in the log is explained.

**Deliverable:** A completed validation log for the full test set.

**Exit criteria:** Zero unexplained disagreements remain.

---

## Phase 2 — Open-source scaffolding
**Goal:** Give the project a public home before iterating further.

**Steps:**
1. Decide on a repo name.
2. Create the GitHub repo as public from the start.
3. Choose a license (MIT is the standard choice here) and add a `LICENSE`
   file.
4. Initialize git locally, add `screener.py`, `edgar_fetcher.py`,
   `market_data.py`, `run_screen.py`, `test_screener_offline.py`,
   `README.md`, `ENGINE_DOCUMENTATION.md`, and this file.
5. Add a `.gitignore` (exclude `__pycache__`, `.env`, virtual environment
   folders).
6. Write `CONTRIBUTING.md`: explain the repo layout and how to run the
   offline test suite.
7. Add a GitHub Actions workflow (`.github/workflows/test.yml`) that runs
   `python test_screener_offline.py` on every push and pull request.
8. Push the initial commit and confirm the CI run passes.
9. Add a repo description and topics (e.g. `islamic-finance`,
   `shariah-screening`) for discoverability.
10. Clone the repo fresh into a temp folder and confirm you can run the
    offline test successfully using only the README instructions — this
    catches any setup step you forgot to write down.

**Deliverable:** A live, public repo with passing CI.

**Exit criteria:** Step 10 succeeds with no undocumented steps needed.

---

## Phase 3 — Backend + caching service
**Goal:** Make the pipeline callable over HTTP, with caching so repeat
lookups don't re-run the whole thing.

**Steps:**
1. Pick a serverless host (Cloudflare Workers, Vercel Functions, or AWS
   Lambda) — choose based on setup friction, not features; any works.
2. Set up an account and the CLI tooling for the chosen platform.
3. Write a thin HTTP handler that calls `screen_ticker()` from
   `run_screen.py` and returns its result as JSON.
4. Pick a cache backend native to your hosting choice (Cloudflare KV,
   Vercel KV, or a small hosted Postgres/SQLite table).
5. Implement cache-read: check the cache before running the pipeline.
6. Implement cache-write: store a fresh result with a timestamp after
   computing it.
7. Implement a staleness check: treat cached results older than 7 days as
   a miss.
8. Add error handling for unknown tickers, failed EDGAR fetches, and
   missing market cap — return a clear error response, not a crash.
9. Deploy the function.
10. Test manually: `GET /screen?ticker=AAPL` returns correct JSON.
11. Call the same ticker twice and confirm the second call is served from
    cache (faster, or explicitly marked as a cache hit in the response).

**Deliverable:** A live URL returning screening results as JSON.

**Exit criteria:** Step 11 demonstrably shows caching working, and step 8's
error cases return sensible responses rather than 500s.

---

## Phase 4 — Chrome extension MVP
**Goal:** Get a real badge showing up on a real page.

**Steps:**
1. Create a new folder for the extension code.
2. Write a minimal Manifest V3 `manifest.json`: name, version, host
   permission for `finance.yahoo.com`, and a content script entry.
3. Inspect Yahoo Finance's page structure to find a reliable place to read
   the ticker symbol from the DOM.
4. Write `content.js` to extract the ticker and call your Phase 3 backend
   with it via `fetch()`.
5. Inject a small badge element into the page showing the verdict.
6. Open `chrome://extensions`, enable Developer Mode, and load the folder
   as an unpacked extension.
7. Visit a real stock page and confirm the badge renders correctly.
8. Test across 5 different tickers, including at least one edge case
   (ETF, delisted stock, or a ticker your pipeline doesn't handle well).
9. Add a visible "data unavailable" or loading state for slow/missing
   responses, rather than leaving a blank space or stale badge.
10. Adjust badge styling so it looks intentional next to Yahoo's own UI,
    not visually broken.

**Deliverable:** A working, locally-loaded extension.

**Exit criteria:** Correct badges on 5 real pages, including one graceful
failure case.

---

## Phase 5 — Public launch
**Goal:** Make the tool available to people other than you.

**Steps:**
1. Create a Chrome Web Store developer account (one-time registration fee).
2. Prepare listing assets: icon, screenshots, short and long descriptions.
3. Write a privacy policy stating clearly what data is and isn't collected.
4. Write a simplified public methodology page based on
   `ENGINE_DOCUMENTATION.md`.
5. Submit the extension for Chrome Web Store review.
6. Address any rejection feedback and resubmit if needed.
7. Once approved, share it with your original intended audience.
8. Add a GitHub Issues template for bug reports and feedback.
9. Monitor early feedback and usage for obvious breakage.

**Deliverable:** A published, publicly installable extension.

**Exit criteria:** At least one person outside yourself has installed it
and given feedback.

---

## Phase 6 — Multi-standard refactor
**Goal:** Restructure around a `StandardProfile` abstraction before adding
a second standard — the one deliberate structural jump in this whole plan.

**Steps:**
1. Design the `StandardProfile` shape on paper first: name, denominator
   type (market cap vs. total assets), thresholds, business-activity
   benchmark structure, effective-date range.
2. Refactor `HalalScreener.screen_stock()` to accept a `StandardProfile`
   argument instead of relying on its own constructor defaults.
3. Update `test_screener_offline.py` to pass an explicit AAOIFI profile,
   and confirm results are identical to before the refactor.
4. Extend the data-building step to compute total-assets-relative figures
   alongside the existing market-cap-relative ones.
5. Define an MSCI `StandardProfile` (uniform 33.33% threshold,
   total-assets denominator).
6. Re-run the Phase 1 validation set through both AAOIFI and MSCI
   profiles.
7. Update the backend endpoint to return both standards' verdicts in one
   response.
8. Update the extension badge UI to display multiple standards side by
   side.
9. Add logic to detect and explain *why* two standards disagree
   (denominator or threshold difference) rather than just showing both
   verdicts unexplained.

**Deliverable:** A working two-standard badge, matching the earlier
mockup, with disagreement explanations.

**Exit criteria:** Step 3's confirmation passes — the refactor provably
didn't change Stage-1 behavior.

---

## Phase 7 — Graded scoring (optional, after Phase 6 is solid)
**Goal:** Move from binary pass/fail to severity-aware grading.

**Steps:**
1. Prototype a grading formula on a spreadsheet using real ratio values
   before writing any code.
2. Add a `grade` field to `FilterOutcome`, derived from distance to
   threshold.
3. Implement grading for one filter only (debt ratio) as a proof of
   concept.
4. Manually sanity-check the grades against your own judgment for a
   handful of real companies.
5. Extend grading to the remaining filters once the approach holds up.
6. Decide whether to build the consensus-synthesis view (Stage D from the
   scoring-design discussion), and implement if pursuing it.
7. Update the extension UI to surface grades, not just pass/fail.

**Deliverable:** Graded output visible in the extension for at least one
filter.

**Exit criteria:** A borderline stock visibly reads differently from a
comfortably-compliant one in the UI.

---

## Phase 8 — Open-ended
Singapore/SGX data pipeline, additional standards (DJIM, FTSE), community
contributions. Deliberately unplanned until Phases 1–7 are real.

---

## Cross-cutting practices (ongoing, not phase-specific)
- Record major calls (e.g. "US data first," "non-monetized pivot") and the
  reasoning behind them in [DECISION_LOG.md](DECISION_LOG.md), kept
  separate from this plan.
- Update `ENGINE_DOCUMENTATION.md` at the end of each phase so it reflects
  current reality.
- Treat every "exit criteria" as a real gate, not a formality.
