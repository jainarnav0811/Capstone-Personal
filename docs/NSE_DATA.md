# Expanded NSE data sync

The expanded NSE data job uses the official mainboard and SME stock lists for symbols and Yahoo Finance for historical daily OHLCV. Because GitHub Actions `schedule` triggers can be delayed by several hours under load, reliable weekday polling at 4:30 p.m. IST and every 10 minutes thereafter is driven by external `workflow_dispatch` calls (cron-job.org) to **Publish NSE close API**, with the built-in GitHub cron as a backup. Its IST-aware session check does not poll for today's close before 4:30 p.m. IST; after that, it requests the exact expected trading session from NSE. Weekends and listed market holidays are skipped. If the report is missing or invalid, the run leaves the last confirmed close live and the next 10-minute run retries. Once NSE provides a valid report, **Publish NSE close API** updates `nse-close-data` (for the top ticker and Market heatmap), then triggers **Update SmartInvest** via `workflow_run` to sync Yahoo Finance history, save confirmed prices to `main`, rebuild and deploy GitHub Pages (including Trade/Replay histories, fetched with `cache: "no-cache"` and a date query parameter), and verify `latest-close.json` and `heatmap.json`. Git network operations in both workflows use timeouts and retries to recover from transient failures, and a 7:00 p.m. IST deadline check opens or updates a deduplicated GitHub issue (`NSE closing data missing past 7:00 PM IST`) if either the close API or Pages build is still stale, closing it automatically once all surfaces catch up. **Publish NSE close API** also files a per-day failure issue (`Automated NSE close API publish failed`) if its publish job fails.

## Daily listing reconciliation

The publisher refreshes both official listing CSVs for a new session and includes them with the close on `nse-close-data`. Pages uses that same snapshot for prices, research and the heatmap. When NSE listing downloads fail, a saved listing file can keep publication running. The publisher marks the fallback and tries again on the next poll. A listing count decline greater than 5% triggers the same fallback for review.

The build checks the date, closing price and volume for every eligible traded listing. A current date alone cannot pass the live API comparison. The next publisher event can repair a missing Pages quote on the same date. Inactive stocks may retain an older dated price. A report symbol alone does not establish equity eligibility. Confirm the listing and ISIN before investigating a potential rename. No history is spliced across tickers automatically.

## Independent history recovery

The first weekday maintenance slot is 17:30 IST. Additional scheduled slots at 18:00, 18:45, 20:00, 22:00 and 01:00 IST allow recovery independently of a fresh Pages deployment. GitHub may start a slot late. The runner saves `recovery.json` with minimum cooldowns of 15, 30 and 60 minutes after interruptions. A completed session or a cooldown skips further work. A manual dispatch starts a fresh attempt.

The history job applies verified NSE rows before contacting Yahoo. It uses two Yahoo workers initially and one on retries. A rate limit or time budget interruption saves progress with a warning. A fourth interruption fails the job, as do unrelated errors. Tickers returning no usable Yahoo history remain in `retry.json` and are recorded in `unresolved.json` to avoid repeated empty requests within a session. Check those separately from missing official closes. The normal timeline resumes on the next session. Ordinary updates skip Nifty history downloads when the preceding two weeks of expected sessions are present and the official close exists.

The first run requests daily prices starting on each stock's official NSE listing date. Each completed symbol is saved separately. Later runs check the oldest cached results first, refresh the recent portion of existing histories, and stop on a Yahoo Finance rate limit. The Actions summary shows which listings have been queried and how many have a bar on their listing date. Yahoo Finance sometimes starts later, skips sessions, or provides no history for a symbol. The exporter includes the available dates without inserting price rows for missing sessions.

For recent gaps before the confirmed closing session, the sync also checks the official NSE cash-market bhavcopy. It matches the listing symbol and series, validates the report date and traded OHLCV values, and adds only dates missing from that symbol's cache. Earlier cached rows are retained. The current session uses the verified close. Yahoo-unresolved symbols remain queued for retry, and the sync summary reports added bars, symbols without matching traded rows, and reports it could not verify.

After a validated close is available, the Pages build publishes it using the saved NSE cache, then refreshes the expanded history. The workflow checks the public close file and heatmap against the build after publication. The newest confirmed report and its corrected replay candles are saved in Git so early or failed refreshes can reuse them. The latest-close page uses the published closing-price data. Per-stock price histories are loaded on demand for research and replay. The replay and saved accounts use the existing replay calendar. The committed NSE CSV snapshots are a fallback for the listing request on a new runner.

## Audit and durable NSE history backup

Run `python -u scripts/audit_nse_history.py` to review listing-date coverage, stale cached symbols, and daily price jumps exceeding 30% (overnight gaps are reported separately). The audit is read-only: it does not adjust or delete any cached bars. Use `--cache-dir` to select a cache, `--jump-threshold 0.30` to set the fractional move threshold, `--json-out audit.json` to save the complete report, and `--summary-out audit.md` to write the Markdown summary. If `GITHUB_STEP_SUMMARY` is set, the Markdown report is appended there by default. Early-history gaps over one year are listed in full in JSON and capped at 50 entries in Markdown; the sync workflow uploads its JSON audit artifact for 14 days.

Site export reversibly filters confirmed Yahoo single-day spike-and-snap-back artifacts from per-stock history files only. Raw `.nse-cache` histories and confirmed latest closes remain unchanged; the audit classifies filtered phantom spikes separately from remaining splits and large moves.

Run `python -u scripts/sync_fundamentals.py --max-minutes 8` to incrementally refresh Yahoo Finance trailing ratios for active NSE listings. It prioritizes the seeded Nifty 50 symbols, skips entries checked in the last seven days, and saves each completed batch to `.nse-cache/fundamentals.json`; the first full backfill will complete gradually over several scheduled runs. Site builds combine this cache with `data/fundamentals.json` and publish a compact `site/fundamentals.json` for the Research tab's lazy-loaded Key ratios panel. Only numeric ratios are cached or exported; sector is consulted transiently only to suppress debt/equity for financial-services companies and banks. Yahoo ratio values may be missing or delayed; no browser-side Yahoo requests are made.

The sync workflow keeps the fast Actions cache, and also backs up a validated `.nse-cache` archive to the rolling `nse-cache-latest` GitHub Release. Site builds and sync runs try the Actions cache first and restore this release asset only when the cache catalogue is unavailable. The release archive is verified before upload and older assets are pruned only after a new upload has been size-checked, so a failed backup attempt leaves the previous asset in place.

## Run the same sync from VS Code

Open the repository in VS Code and run these commands in its terminal with Python 3.12.

```powershell
python -m pip install -r requirements-nse.txt
python -u scripts/sync_all_nse.py
```

For a quick check, run `python -u scripts/sync_all_nse.py --symbols YESBANK SUZLON`. For just the stock list, run `python scripts/sync_all_nse.py --catalogue-only`. The catalogue and downloaded histories are stored in `.nse-cache/`.

To preview the combined site, run `python scripts/build_html.py --all-nse` then `python -m http.server --directory site`, and open `http://localhost:8000/`.
