# Expanded NSE data sync

The expanded NSE data job uses the official mainboard and SME stock lists for symbols and Yahoo Finance for daily OHLCV prices. Its schedule is 5:40 p.m. and 8:40 p.m. IST on weekdays. The second run picks up stocks still missing prices for the target day. GitHub Actions can start a scheduled run later than its nominated time.

The first run collects history in batches. Each completed symbol is saved separately. Later runs check the oldest cached results first, refresh the recent portion of existing histories, and stop on a Yahoo Finance rate limit. The next scheduled run resumes from the saved data. The Actions summary reports the number of stocks with prices, those Yahoo checked without returning any history, and those awaiting a first result. The dates inside a stock's history are its actual dates, which can differ from the refresh target.

The expanded job writes to its own cache. The live Pages site still uses the existing Nifty 50 data workflow. Each job can run independently. The committed NSE CSV snapshots are a fallback for the listing request on a new runner.

## Run the same sync from VS Code

Open the repository in VS Code and run these commands in its terminal with Python 3.12.

```powershell
python -m pip install -r requirements-nse.txt
python -u sync_all_nse.py
```

For a quick check, run `python -u sync_all_nse.py --symbols YESBANK SUZLON`. For just the stock list, run `python sync_all_nse.py --catalogue-only`. The catalogue and downloaded histories are stored in `.nse-cache/`.
