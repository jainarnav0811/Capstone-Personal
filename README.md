# SmartInvest

An educational Indian stock-market learning, research, and paper-trading lab built for first-time investors — powered by verified NSE closing prices and historical Yahoo Finance data across **~3,247 NSE stocks** (Mainboard + SME).

**Quick Links:**
- **Live Site:** https://jainarnav0811.github.io/SmartInvest-Capstone/
- **Latest Close View:** https://jainarnav0811.github.io/SmartInvest-Capstone/#live
- **Market Heatmap:** https://jainarnav0811.github.io/SmartInvest-Capstone/heatmap.html
- **Verified Close API:** https://raw.githubusercontent.com/jainarnav0811/SmartInvest-Capstone/nse-close-data/nse-close.json
- **Durable Cache Backup:** [GitHub Releases (`nse-cache-latest`)](https://github.com/jainarnav0811/SmartInvest-Capstone/releases/tag/nse-cache-latest)

## Key Features

- **120fps Research Tab (All NSE Stocks):** Full listing-date interactive Canvas2D chart (`1M` → `ALL`, Line/Candles, `SMA 20` / `SMA 50` / `EMA 200`), Parqet company logos, 1-line *At a glance* takeaway, 52W & All-Time range bars, volatility/drawdown/liquidity profile, real-history *What if you invested?* (One-time & Monthly SIP), *Year-by-year returns*, and a customizable **Key ratios** ledger (`+ Add ratio` with search, presets, `?` explanations, and `localStorage` persistence).
- **Live Market Hub:** Watchlists, 3,247-stock interactive closing heatmap, RBI/Oquilia market headlines, and SEBI scam red-flag checklist.
- **Historical Replay & Paper Trading:** Step through NSE history day-by-day with virtual rupees, simulated market-depth execution desk, Forecast Lab, and SMA crossover backtester.
- **Automated Data Hygiene & Backups:** Daily verified NSE bhavcopy publishing starting at 4:30 PM IST (with 7:00 PM IST deadline alerts), reversible export-time filtering of corrupted Yahoo phantom holiday bars (`scripts/bar_hygiene.py`), full coverage & split-jump audits (`scripts/audit_nse_history.py`), rolling `nse-cache-latest` release backups, and resumable trailing fundamentals (`scripts/sync_fundamentals.py`).

## Data Flow

```mermaid
flowchart LR
    A["NSE Official Bhavcopy (4:30 PM+ IST)"] --> B["publish-nse-close.yml"]
    B --> C["nse-close-data branch (ticker & heatmap API)"]
    B --> D["update.yml"]
    E["Yahoo Finance (history & trailing ratios)"] --> F["sync-all-nse.yml"]
    F --> G[".nse-cache + nse-cache-latest Release Backup"]
    G --> H["bar_hygiene.py + export_nse_site.py"]
    D --> H
    H --> I["GitHub Pages (site/ + history/ + fundamentals.json)"]
```

## Where things live

| Folder or file | Purpose |
| --- | --- |
| `app/` | Website source (`SmartInvest.template.html`, `heatmap.html`, `order-ticket.html`). Edit these for UI changes. |
| `data/` | Nifty 50 anchor history, confirmed final session, listing snapshots (`nse-listings/`), adjustments, and heatmap sectors. |
| `scripts/` | Python jobs for NSE/Yahoo sync, phantom-bar hygiene, history auditing, trailing fundamentals, site export, and verification. |
| `tests/` | Unit tests covering sync reliability, bhavcopy parsing, phantom-bar filtering, exports, auditing, and fundamentals. |
| `docs/NSE_DATA.md` | Detailed documentation of price sources, schedules, backups, and audit usage. |
| `.github/workflows/` | GitHub Actions for daily close publishing, expanded sync, RBI headlines, Pages deployment, and PR checks. |
| `CONTRIBUTING.md` | Team branch workflow, ownership split, and protected bot branch rules. |

The generated `site/`, `SmartInvest.html`, and `.nse-cache/` are local outputs. They are ignored by Git and do not need to be committed.

## Everyday work

Work from the repository root in VS Code. See [CONTRIBUTING.md](CONTRIBUTING.md) for the team branch workflow and [docs/NSE_DATA.md](docs/NSE_DATA.md) for sync/build commands. Changes to `app/`, `scripts/`, or `data/` should be reviewed in a pull request before merging into `main`.

```bash
# Run all unit tests
python -m unittest discover -s tests -v

# Build a local Nifty 50 preview (writes SmartInvest.html)
python scripts/build_html.py

# Audit cached NSE history (requires .nse-cache)
python -u scripts/audit_nse_history.py
```

Data branches managed automatically (do not delete or manually edit):
- `nse-close-data` — verified latest NSE closing prices.
- `headlines-data` — automatically refreshed RBI headlines.

The live website is built and published from `main` by **Update SmartInvest**. The expanded NSE price & fundamentals cache is refreshed by **Sync expanded NSE data** and backed up to the rolling `nse-cache-latest` GitHub Release.

## Google sign-in

1. Register a web app in the SmartInvest Firebase project.
2. In Firebase Authentication, enable Google as a sign-in provider and select the project's support email.
3. Under Authentication settings, add jainarnav0811.github.io to Authorized domains. Add your local preview hostname separately if needed.
4. Save the public Firebase web settings as JSON in the GitHub Actions repository variable SMARTINVEST_GOOGLE_AUTH. Use the same environment variable for local builds.
5. Run the **Update SmartInvest** workflow and test sign-in and sign-out on the published site.

<!-- The example below contains Firebase web settings, not OAuth secrets. -->

    {
      "apiKey": "<Firebase web API key>",
      "authDomain": "<project-id>.firebaseapp.com",
      "projectId": "<project-id>",
      "appId": "<Firebase web app ID>"
    }
