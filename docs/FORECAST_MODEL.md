# Forecast Lab · ten-session direction

**No demonstrated directional edge.** The chosen trees called up on every one of 31,133 eligible holdout stock-days. The 16,021 hits (51.4599%) beat the old rule by 2.31 percentage points but exactly matched always predicting up. The calibrated probabilities ranged from 56.52% to 58.81%. None passed the preselected 60% filter. There is no evidence of a reliable 70% hit-rate.

## Frozen holdout

The [per-stock and per-year comparison](FORECAST_HOLDOUT.md) checks the selected model against always predicting up on identical observations. The scorecard shows filtered accuracy only with at least 100 resolved signals and at least 5% coverage. It keeps counts and coverage visible for smaller samples. The research tables below retain raw results for audit.

Forecast dates run from 18 April 2024 through 8 December 2026. The last outcome matured on 22 December 2026. These are pooled stock-days, so 50 eligible stocks on a date contribute 50 observations. The event is strictly higher close ten exchange sessions later. An unchanged close is a negative label. Probabilities above 0.5 predict up.

| Predictor | Hits | Accuracy | ≥60% hits / calls | Coverage | Brier | Log loss | ROC-AUC |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original rule | 15,302 | 49.1504% | 13,059 / 26,621 | 85.507% | .326738 | .890501 | .490352 |
| Standardized logistic | 16,021 | 51.4599% | 2 / 3 | 0.0096% | .254775 | .702865 | .493834 |
| **Boosted trees** | **16,021** | **51.4599%** | — / 0 | 0% | .254596 | .702496 | .489452 |
| Equal blend | 16,021 | 51.4599% | — / 0 | 0% | .254658 | .702624 | .491804 |

Confidence is max(p, 1−p). Each cumulative cell shows hit-rate / coverage. A dash means accuracy is undefined. The rule's heuristic probabilities have no learned calibration.

| Predictor | ≥55% | ≥60% | ≥65% | ≥70% |
|---|---:|---:|---:|---:|
| Rule | 49.15 / 92.83% | 49.06 / 85.51% | 49.16 / 77.59% | 49.19 / 68.95% |
| Logistic | 51.47 / 99.98% | 66.67 / 0.0096% | — / 0% | — / 0% |
| Trees | 51.46 / 100% | — / 0% | — / 0% | — / 0% |
| Blend | 51.46 / 100% | — / 0% | — / 0% | — / 0% |

Two hits among three logistic calls are inconclusive. The selected model's AUC below .50 indicates poor ranking, and even constant 50% probabilities have lower Brier (.25). The historical up frequency fell relative to validation. The Platt slope for trees was negative, compressing and reversing weak raw rankings. Calibration did not resolve that instability.

The selected model scored 4,267/8,050 (53.01%) in partial 2024, 6,445/11,879 (54.26%) in 2025 and 5,309/11,204 (47.38%) in partial 2026. Only 32 of 50 stocks exceeded 50%. TMPV was lowest at 259/652 (39.72%) and ETERNAL highest at 135/206 (65.53%). Those extremes reflect individual up frequencies. Overlapping ten-session outcomes and common market shocks make observations dependent. No significance or profitability claim follows.

## Walk-forward selection

The last quarter of the 2,647-session calendar was reserved before fitting. Each fit ends at least eleven session indices before the first validation decision, leaving ten intervening sessions. All fitting and calibration labels mature strictly before the next decision. The same restriction separates validation from final testing. There is no random shuffling or holdout refit.

| Last training decision | Validation start | Validation end |
|---|---|---|
| 2020-03-26 | 2020-04-16 | 2021-01-21 |
| 2021-01-07 | 2021-01-22 | 2021-11-10 |
| 2021-10-26 | 2021-11-11 | 2022-08-24 |
| 2022-08-08 | 2022-08-25 | 2023-06-12 |
| 2023-05-29 | 2023-06-13 | 2024-04-01 |

The first validation block seeds calibration. For each remaining block a separate logistic sigmoid (C=1) maps each candidate's raw probability to the up frequency using only earlier, matured out-of-fold predictions. Final calibration pools the five out-of-fold blocks. Final base fits use all eligible decisions through 1 April 2024. The following validation comparison covers 37,397 stock-days.

| Predictor | Accuracy | ≥60% accuracy / coverage | Brier | Log loss | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| Rule | 50.93% | 51.15 / 85.67% | .317177 | .868250 | .494429 |
| Logistic | 57.35% | 55.98 / 46.50% | .246715 | .686730 | .474875 |
| Trees | 57.36% | 55.76 / 49.31% | .246851 | .687030 | .478596 |
| Blend | 57.36% | 55.74 / 47.54% | .246701 | .686703 | .476885 |

Selection maximizes validation correct calls. The 28 depth-two gradient boosting trees (learning rate .075, minimum leaf 400, seed 42) tied the equal raw-probability blend at 21,451 hits, so the single model won. L2 logistic regression (C=.001, training-only standardization) had three fewer hits. The original momentum/SMA/RSI benchmark runs the template's own `on()`.

## Data and replay

The standard build aligns the repository's 50-stock snapshot from 1 April 2016, repairs invalid high/low bounds and removes two market-wide placeholder days. No expanded cache was available. The trainer checks single-stock and shared spike reversals with `bar_hygiene.py` and stops on suspicion. It never deletes an earlier observation using a later snapback. A stock needs 252 consecutive positive-volume bars and a real endpoint for evaluation. The market panel uses available histories by date. Original TRENT bars are used for features before the adjustment becomes observable. The target compares prices in consistent adjusted units. The TMPV 40% drop on 14 October 2025 remains in the sample.

This is a fixed present-day universe with historical vendor revisions and possible survivorship bias. Historical constituent vintages and original daily data releases are unavailable. The safeguards apply to calculations on this snapshot and cannot certify point-in-time vendor provenance. Future research informed by these results needs a new unseen test period.

Node and the browser share the same feature kernel. Returns over 3/5/10/20/60/120 sessions use 60-day log volatility scaled by square root of horizon. Inputs include SMA gaps (10/20/50/200), normalized EMA 12–26 spread, Wilder ADX and ATR, 252-bar extremes, RSI 7/14, ROC, stochastic position, realized volatility and ratios, volume z-score and log up/down ratio, gap and range position. Market inputs include equal-weight 20-session return, relative strength, breadth above SMA 20/50 and volatility of daily equal-weight returns. Rolling indicators initialize within the trailing 252 bars.

The static build embeds the JSON in SI_META. The chart uses the original rule before holdout, for insufficient history, outside the panel or with no artifact. Holdout replay accumulates only already resolved outcomes. Latest scores stop at the artifact's last maturity. The illustrative volatility cone is separate from probability calibration and has no verified 80% coverage.

## Reproduce

Use the price snapshot at base commit `d9b86d4`, Python 3.14 and Node 26. From the repository root in an isolated environment run

```sh
python -m pip install numpy==2.5.5 scipy==1.18.1 scikit-learn==1.10.0
python scripts/train_forecast_model.py
python -m unittest discover -s tests -v
python scripts/build_html.py
```

Training dependencies are offline only. The artifact stores exact counts, metrics and all confidence cuts under `cv` and `holdout`. The selected model's `years` and `stocks` arrays contain total, correct, filtered total and filtered correct. Each `sessions` row prefixes those counts with the outcome date.
