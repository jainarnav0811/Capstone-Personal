# Holdout comparison with always predicting up

Forecast dates run from 2024-04-18 through 2026-12-08. Each row counts eligible stock-days. Up means the close ten trading sessions later was strictly higher. The comparison uses the same rows for both predictors. Years refer to forecast dates. The first and last years are partial.

The selected trees predicted up on all 31133 observations. The majority class was up (16021 up, 15112 flat or down). Every group tied the always-up benchmark.

## By year

| Year | Observations | Up outcomes | Trees | Always up | Difference (pp) |
|---|---:|---:|---:|---:|---:|
| 2024 | 8050 | 4267 | 53.01% | 53.01% | 0.00 |
| 2025 | 11879 | 6445 | 54.26% | 54.26% | 0.00 |
| 2026 | 11204 | 5309 | 47.38% | 47.38% | 0.00 |

## By stock

| Stock | Observations | Up outcomes | Trees | Always up | Difference (pp) |
|---|---:|---:|---:|---:|---:|
| ADANIENT | 652 | 287 | 44.02% | 44.02% | 0.00 |
| ADANIPORTS | 652 | 335 | 51.38% | 51.38% | 0.00 |
| APOLLOHOSP | 652 | 389 | 59.66% | 59.66% | 0.00 |
| ASIANPAINT | 652 | 321 | 49.23% | 49.23% | 0.00 |
| AXISBANK | 652 | 356 | 54.60% | 54.60% | 0.00 |
| BAJAJ-AUTO | 461 | 247 | 53.58% | 53.58% | 0.00 |
| BAJAJFINSV | 652 | 314 | 48.16% | 48.16% | 0.00 |
| BAJFINANCE | 652 | 328 | 50.31% | 50.31% | 0.00 |
| BEL | 652 | 326 | 50.00% | 50.00% | 0.00 |
| BHARTIARTL | 652 | 365 | 55.98% | 55.98% | 0.00 |
| BSE | 652 | 365 | 55.98% | 55.98% | 0.00 |
| CIPLA | 652 | 334 | 51.23% | 51.23% | 0.00 |
| COALINDIA | 652 | 289 | 44.33% | 44.33% | 0.00 |
| DRREDDY | 652 | 359 | 55.06% | 55.06% | 0.00 |
| EICHERMOT | 652 | 382 | 58.59% | 58.59% | 0.00 |
| ETERNAL | 206 | 135 | 65.53% | 65.53% | 0.00 |
| GRASIM | 652 | 355 | 54.45% | 54.45% | 0.00 |
| HCLTECH | 652 | 354 | 54.29% | 54.29% | 0.00 |
| HDFCBANK | 652 | 324 | 49.69% | 49.69% | 0.00 |
| HDFCLIFE | 652 | 314 | 48.16% | 48.16% | 0.00 |
| HINDALCO | 652 | 363 | 55.67% | 55.67% | 0.00 |
| HINDUNILVR | 652 | 315 | 48.31% | 48.31% | 0.00 |
| ICICIBANK | 652 | 348 | 53.37% | 53.37% | 0.00 |
| INDIGO | 652 | 357 | 54.75% | 54.75% | 0.00 |
| INFY | 652 | 341 | 52.30% | 52.30% | 0.00 |
| ITC | 652 | 290 | 44.48% | 44.48% | 0.00 |
| JIOFIN | 461 | 200 | 43.38% | 43.38% | 0.00 |
| JSWSTEEL | 652 | 379 | 58.13% | 58.13% | 0.00 |
| KOTAKBANK | 652 | 375 | 57.52% | 57.52% | 0.00 |
| LT | 652 | 335 | 51.38% | 51.38% | 0.00 |
| M&M | 399 | 253 | 63.41% | 63.41% | 0.00 |
| MARUTI | 652 | 336 | 51.53% | 51.53% | 0.00 |
| MAXHEALTH | 652 | 332 | 50.92% | 50.92% | 0.00 |
| NESTLEIND | 652 | 319 | 48.93% | 48.93% | 0.00 |
| NTPC | 652 | 300 | 46.01% | 46.01% | 0.00 |
| ONGC | 652 | 286 | 43.87% | 43.87% | 0.00 |
| POWERGRID | 652 | 287 | 44.02% | 44.02% | 0.00 |
| RELIANCE | 652 | 296 | 45.40% | 45.40% | 0.00 |
| SBILIFE | 652 | 346 | 53.07% | 53.07% | 0.00 |
| SBIN | 652 | 369 | 56.60% | 56.60% | 0.00 |
| SHRIRAMFIN | 461 | 251 | 54.45% | 54.45% | 0.00 |
| SUNPHARMA | 652 | 368 | 56.44% | 56.44% | 0.00 |
| TATACONSUM | 652 | 312 | 47.85% | 47.85% | 0.00 |
| TATASTEEL | 652 | 332 | 50.92% | 50.92% | 0.00 |
| TCS | 652 | 288 | 44.17% | 44.17% | 0.00 |
| TECHM | 652 | 360 | 55.21% | 55.21% | 0.00 |
| TITAN | 652 | 351 | 53.83% | 53.83% | 0.00 |
| TMPV | 652 | 259 | 39.72% | 39.72% | 0.00 |
| TRENT | 457 | 251 | 54.92% | 54.92% | 0.00 |
| ULTRACEMCO | 652 | 343 | 52.61% | 52.61% | 0.00 |
