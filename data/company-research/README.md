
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
