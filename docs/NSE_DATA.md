# Expanded NSE data sync

The expanded NSE data job uses the official mainboard and SME stock lists for symbols and Yahoo Finance for historical daily OHLCV. GitHub Actions checks every 15 minutes for a completed NSE session missing from the public prices or heatmap. On trading days the first check for that session is scheduled for 4:31 p.m. IST. It tries the official report every two minutes for up to one hour while the file is pending. Later checks continue overnight, and already published sessions skip the build. The latest close and newest historical candle use NSE's final cash-market report. Before 4:30 p.m. IST the sync checks dates before today. If the report is unavailable or cannot be validated, the last confirmed close stays available. GitHub Actions can start later than the scheduled time.

The first run requests daily prices starting on each stock's official NSE listing date. Each completed symbol is saved separately. Later runs check the oldest cached results first, refresh the recent portion of existing histories, and stop on a Yahoo Finance rate limit. The Actions summary shows which listings have been queried and how many have a bar on their listing date. Yahoo Finance sometimes starts later, skips sessions, or provides no history for a symbol. The exporter includes the available dates without inserting price rows for missing sessions.

For recent gaps before the confirmed closing session, the sync also checks the official NSE cash-market bhavcopy. It matches the listing symbol and series, validates the report date and traded OHLCV values, and adds only dates missing from that symbol's cache. Existing bars are never replaced by bhavcopy data. Yahoo-unresolved symbols remain queued for retry, and the sync summary reports added bars, symbols without matching traded rows, and reports it could not verify.

The scheduled Pages build publishes the final close using the saved NSE cache, then refreshes the expanded history. The workflow checks the public close file against the build after publication. The newest confirmed report and its corrected replay candles are saved in Git so early or failed refreshes can reuse them. The latest-close page uses the published closing-price data. Per-stock price histories are loaded on demand for research and replay. The replay and saved accounts use the existing replay calendar. The committed NSE CSV snapshots are a fallback for the listing request on a new runner.

## Run the same sync from VS Code

Open the repository in VS Code and run these commands in its terminal with Python 3.12.

```powershell
python -m pip install -r requirements-nse.txt
python -u scripts/sync_all_nse.py
```

For a quick check, run `python -u scripts/sync_all_nse.py --symbols YESBANK SUZLON`. For just the stock list, run `python scripts/sync_all_nse.py --catalogue-only`. The catalogue and downloaded histories are stored in `.nse-cache/`.

To preview the combined site, run `python scripts/build_html.py --all-nse` then `python -m http.server --directory site`, and open `http://localhost:8000/`.
