
# SmartInvest – Company Research Database

This directory stores structured company research data used by SmartInvest and SmartInvest-AI.

## Data organisation

Each company has two separate files:

- `profiles/TICKER.json` — qualitative company research: business overview, products, business segments (descriptive only), geographical presence, selected leadership, competitors, group businesses, strengths, risks and major developments.
- `TICKER.json` — structured financial and market data: financial statements, segment revenue, ratios, shareholding, market data, technical indicators and events.

Example: `profiles/RELIANCE.json` contains the qualitative profile, while `RELIANCE.json` contains financial and market datasets.

## Update frequency

- Prices and market data: follow the market-data refresh schedule.
- Financial statements and segment revenue: update after quarterly and annual results.
- Shareholding: update after each quarterly shareholding filing.
- Company profiles: review when there is a material change to the business, leadership, products, competitors or strategy.
- Corporate announcements and events: add as they are released and verified.

## Data quality rules

- Use official company filings, exchange disclosures and other credible primary sources wherever possible.
- Record reporting periods and whether figures are standalone or consolidated for financial data.
- Include source URLs and the date last updated.
- Do not guess missing values; use `null` or an empty array where appropriate.
- Distinguish direct, indirect and adjacent competitors.
- Do not duplicate financial ratios in the qualitative profile. The ratios section in each company data file is maintained separately.
- Validate JSON before merging changes.

## Initial coverage

The first stage focuses on NIFTY 50 companies, with the objective of expanding coverage to other NSE-listed companies.

## Publication and review

The 50 symbols in data/universe.json were checked against the Nifty Indices
constituent CSV on 23 December 2026. coverage.json maps each ticker to its ISIN
and indicates whether reports/TICKER.json exists. Keep the original pilot and
ratio files separate. The research panel reads profiles and reports only.

For each review, check the legal name and ISIN against the exchange, then verify
each business line with an issuer filing. Use secondary references as starting
points. Record the source URL and review date, label interpretations, and keep
unconfirmed items empty. Verify competitor overlap within the specified line.
The first 49 additions are introductory, not full diligence. Review leadership,
geography and ownership after each filing. Do not infer a holding from a brand.

Append reported periods to reports/TICKER.json without overwriting earlier data.
Use statements with period, basis (Standalone or Consolidated), source and crore
(a map of named amounts in INR crore). Distinguish gross revenue from operating
revenue. Check the units and scope against the original report. Keep amendments
as separate dated records. The Reliance pilot supplies the initial Q2, ownership
and annual entries. Holdings use period, promoter, public and source. Never
derive institutional ownership from the total public percentage.

Refresh Nifty company filings runs daily at 19:17 IST. It reads the NSE
Online_announcements, Financial_Results and Shareholding_Pattern RSS feeds,
matches normalised full company names and archives dated notices. Feeds are
rolling windows and may miss announcements. The financial feed reports filing
metadata only. A missing feed fails the run without removing history. Review
Actions failures and rerun after recovery. If publishing fails after a successful
commit, dispatch Update SmartInvest. Check branch permissions before enabling
automated writes. No credentials are needed in browser code.

Run python scripts/validate_company_profiles.py, node scripts/check_research.cjs
and python -m unittest discover -s tests. After the expanded build, copy this
directory to site/data/company-research and check the generated pages with
node scripts/check_research.cjs site/index.html site/heatmap.html site/previews/order-ticket.html.

## Market-wide coverage

The authored profiles above and the exchange records have different coverage.
For the active NSE equities in the same mainboard and SME CSV snapshot used by
SmartInvest, scripts/nse_research.py publishes nse-index.json and nse/SYMBOL.json
during the expanded build. It excludes archived symbols. A security is not
necessarily a distinct issuer. Rights entitlements and different share classes
retain their own identifiers. Reused tickers must match the curated ISIN.

The listing files are the source of names, ISINs, series and listing dates.
Price changes compare recorded closes, without a dividend adjustment, over 1,
20, 60 and 252 observations when available. A comparison needs at least three
other listings with matching start and end dates and the same classification.
It uses their median change, excluding the selected symbol. Examples are
alphabetical and do not imply direct competition. A short or stale history
cannot be used to infer zero price movement.

reference.json contains supplementary fields by ISIN checked on 2026-12-23.
The industry column uses the Nifty Total Market constituent CSV matched by
symbol and ISIN. Elsewhere the existing heatmap sector is used when available.
Other descriptive fields are community-maintained Wikidata facts (CC0), linked
by entity in each record. These are secondary references, not filings. For
updates, check P946 (ISIN) and the NSE ticker, or a unique legal name, against
the current issuer. Verify business activities (P452), products (P1056),
headquarters (P159) and founders (P112) before changing the reference file.
Do not map a founding date to a legal incorporation date or a sector to a
specific product. Retain the original profile when adding supplementary data.

Refresh NSE company filings now matches unique normalised exchange names across
both boards. It retains the original curated reports and archives additional
NSE notices by ISIN in exchange.json. The interface loads only the requested
security and shows a limited recent window. Feed gaps are not evidence of no
disclosures. The calendar, price feeds and ratio calculations are unchanged.

After copying the research directory into the expanded site, run
python scripts/nse_research.py and node scripts/check_research.cjs site/index.html --nse-check.
