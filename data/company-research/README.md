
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
