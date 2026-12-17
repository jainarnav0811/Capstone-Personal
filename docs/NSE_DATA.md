# Expanded NSE data sync

The expanded NSE data job uses the official mainboard and SME stock lists for symbols and Yahoo Finance for historical daily OHLCV. The Pages workflow checks every ten minutes. Its IST-aware session check does not poll for today's close before 4:30 p.m. IST; after that, it requests the exact expected trading session from NSE. Weekends and listed market holidays are skipped. If the report is missing or invalid, the run skips the sync and site build, leaving the last confirmed close live; a later scheduled run retries. Once NSE provides a valid report, the workflow saves it, syncs prices, builds the site, deploys to Pages, and verifies the published close and heatmap. A previously published close skips the build. GitHub Actions can start later than the scheduled time.

The first run requests daily prices starting on each stock's official NSE listing date. Each completed symbol is saved separately. Later runs check the oldest cached results first, refresh the recent portion of existing histories, and stop on a Yahoo Finance rate limit. The Actions summary shows which listings have been queried and how many have a bar on their listing date. Yahoo Finance sometimes starts later, skips sessions, or provides no history for a symbol. The exporter includes the available dates without inserting price rows for missing sessions.

For recent gaps before the confirmed closing session, the sync also checks the official NSE cash-market bhavcopy. It matches the listing symbol and series, validates the report date and traded OHLCV values, and adds only dates missing from that symbol's cache. Existing bars are never replaced by bhavcopy data. Yahoo-unresolved symbols remain queued for retry, and the sync summary reports added bars, symbols without matching traded rows, and reports it could not verify.

After a validated close is available, the Pages build publishes it using the saved NSE cache, then refreshes the expanded history. The workflow checks the public close file and heatmap against the build after publication. The newest confirmed report and its corrected replay candles are saved in Git so early or failed refreshes can reuse them. The latest-close page uses the published closing-price data. Per-stock price histories are loaded on demand for research and replay. The replay and saved accounts use the existing replay calendar. The committed NSE CSV snapshots are a fallback for the listing request on a new runner.

## Run the same sync from VS Code

Open the repository in VS Code and run these commands in its terminal with Python 3.12.

```powershell
python -m pip install -r requirements-nse.txt
python -u scripts/sync_all_nse.py
```

For a quick check, run `python -u scripts/sync_all_nse.py --symbols YESBANK SUZLON`. For just the stock list, run `python scripts/sync_all_nse.py --catalogue-only`. The catalogue and downloaded histories are stored in `.nse-cache/`.

To preview the combined site, run `python scripts/build_html.py --all-nse` then `python -m http.server --directory site`, and open `http://localhost:8000/`.
