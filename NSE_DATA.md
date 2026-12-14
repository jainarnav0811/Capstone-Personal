# Expanded NSE data sync

The expanded NSE data job uses the official mainboard and SME stock lists for symbols and Yahoo Finance for historical daily OHLCV. A single weekday refresh is scheduled for 4:00 p.m. IST, followed by the Pages build when the sync succeeds. Both replay and Daily history use NSE's final cash-market report for the newest completed session. Before 4:00 p.m. IST the sync checks dates before today. If the report is unavailable or cannot be validated, the last confirmed close stays available. GitHub Actions can start later than the scheduled time.

The first run requests daily prices starting on each stock's official NSE listing date. Each completed symbol is saved separately. Later runs check the oldest cached results first, refresh the recent portion of existing histories, and stop on a Yahoo Finance rate limit. The Actions summary shows which listings have been queried and how many have a bar on their listing date. Yahoo Finance sometimes starts later, skips sessions, or provides no history for a symbol. The exporter includes the available dates without inserting price rows for missing sessions.

After the expanded job, the existing Pages workflow builds the site from the saved NSE cache. Its regular 5 p.m. IST run is also retained. The newest confirmed report and its corrected replay candles are saved in Git so early or failed refreshes can reuse them. The latest-close page uses the published closing-price data. The site exposes the full daily archive under **Market → Daily history**, with per-stock loading and a date picker. The replay and saved accounts use the existing replay calendar. The committed NSE CSV snapshots are a fallback for the listing request on a new runner.

## Run the same sync from VS Code

Open the repository in VS Code and run these commands in its terminal with Python 3.12.

```powershell
python -m pip install -r requirements-nse.txt
python -u sync_all_nse.py
```

For a quick check, run `python -u sync_all_nse.py --symbols YESBANK SUZLON`. For just the stock list, run `python sync_all_nse.py --catalogue-only`. The catalogue and downloaded histories are stored in `.nse-cache/`.

To preview the combined site, run `python build_html.py --all-nse` then `python -m http.server --directory site`, and open `http://localhost:8000/`.
