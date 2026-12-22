# Contributing to SmartInvest

Thanks for contributing to the SmartInvest capstone! Follow these quick guidelines so everyone's work stays clean and never conflicts with the live automated data sync.

## Branch Workflow

1. **Always pull latest `main` before starting new work:**
   ```bash
   git fetch origin
   git checkout team/<your-name>
   git rebase origin/main
   ```
   *(Or create a short-lived feature branch from `origin/main`.)*
2. **Open a Pull Request into `main`** — never push directly to `main`.
3. **Wait for green `PR Checks`** (`.github/workflows/ci.yml`) before merging.

## Branches to Leave Untouched

These branches are managed automatically by GitHub Actions — **do not edit or delete them:**
- `nse-close-data` — verified daily NSE closing price API (`publish-nse-close.yml`)
- `headlines-data` — refreshed RBI press releases (`sync-rbi-headlines.yml`)
- All other teammates' `team/*` branches

Also avoid enabling *"Require a pull request before merging"* without exempting GitHub Actions, because `smartinvest-bot` commits verified daily closes directly to `main`.

## Clean Ownership Split

| Area | Path | Owner / Notes |
| --- | --- | --- |
| Qualitative company profiles | `data/company-research/` | Company overview, ISIN, HQ, products, segments, management, competitors, recent developments |
| Quantitative financial ratios | `scripts/sync_fundamentals.py` → `site/fundamentals.json` | Automated numeric Yahoo Finance trailing ratios only (powers the Research **Key ratios** ledger) |
| Price history & hygiene | `scripts/sync_all_nse.py`, `scripts/bar_hygiene.py`, `scripts/export_nse_site.py` | Daily OHLCV history, reversible phantom-bar filter, `nse-cache-latest` backup |
| Frontend UI | `app/` | `SmartInvest.template.html`, `heatmap.html`, `order-ticket.html` |

## Local Verification Commands

```bash
# Run all Python unit tests
python -m unittest discover -s tests -v

# Audit cached NSE history coverage & jumps (requires .nse-cache)
python -u scripts/audit_nse_history.py

# Build local Nifty 50 preview (writes gitignored SmartInvest.html)
python scripts/build_html.py
```

For full NSE data pipeline details, see [docs/NSE_DATA.md](docs/NSE_DATA.md).
