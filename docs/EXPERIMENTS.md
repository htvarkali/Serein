# Experiments

Every model experiment, written down before it runs, with its result, including
failures. All runs are development runs: train 2021-22, calibrate 2023, scored on
the odd ISO weeks of 2023. The 2024-25 test seasons are never built or read.

Acceptance rule for a model change (all on numbers produced the same day):

1. Primary: RMSE vs. the current model per lead, day-block bootstrap (1000
   resamples). The 95% interval of RMSE(new) - RMSE(current) lies entirely below 0
   at lead 1 or lead 2, and no lead is worse with its interval entirely above 0.
2. Not worse: hidden-monitor RMSE (`--holdout-sites 0.2 --no-gbm`), smoke-day RMSE,
   USG CSI.
3. 90% interval coverage stays within 0.88-0.92.
4. Inner fold (train 2021, score 2022) also improves.

A change reaches `main` only with a line `ACCEPTANCE: PASS <run tags>`; otherwise
the record says `ACCEPTANCE: FAIL <reason>` and no model code is merged.

## 2026-11-23 B-15: peaks under-predicted at days 2-3

Current model (dev run `dev` on code 7334216, 2026-11-23): on site-days that turned
out at or above 35.5 µg/m³, the median forecast is a median 91% / 76% / 55% / 29% of
the observed value at leads 0-3. The shortfall grows with lead.

### Try 1: point forecast from the predictive mean (no retraining)

Hypothesis: RMSE is minimized by the mean, and the median of a right-skewed
distribution sits below it, so part of the peak shortfall could be the choice of
the median as the point forecast. Change: point = expm1(mu + k * s^2 / 2), with
mu = log1p(median) and s from the calibrated 90% range in log space (a log-normal
reading of the quantiles), k = 0.5 or 1. Evaluated on the saved dev predictions.

Result (RMSE current -> new, 95% interval of the difference):

| Lead | k = 0.5 | k = 1 |
|---|---|---|
| 0 | 4.362 -> 4.364 (-0.05, +0.05) | 4.362 -> 4.402 (-0.06, +0.14) |
| 1 | 7.776 -> 7.818 (-0.19, +0.32) | 7.776 -> 8.187 (-0.06, +0.95) |
| 2 | 9.721 -> 9.743 (-0.25, +0.42) | 9.721 -> 10.054 (-0.26, +1.17) |
| 3 | 11.584 -> 11.740 (-0.11, +0.51) | 11.584 -> 12.146 (-0.04, +1.36) |

Worse at every lead. The 6x smoke-day weight (B-13) already moves the median up,
so the shortfall at days 2-3 is not a median-versus-mean effect.
ACCEPTANCE: FAIL no lead improves; point-forecast rule unchanged.

### Try 2: larger smoke-day loss weight for leads 2 and 3

Hypothesis: one weight (6x) for every lead is a compromise. At days 2-3 the model
has fewer smoke inputs (HRRR stops at lead 1, AQM at lead 2), so the loss pulls it
toward clean air harder there. Raising the smoke-day weight for leads 2 and later
only (`--smoke-weight-late 12`, leads 0-1 stay at 6) should raise the day-2 and
day-3 peak capture. Expected cost: some false alarms on clean days. It passes only
if the acceptance rule above holds, which needs RMSE to improve at lead 2, not
only peak capture.

Result (run `b15_late12` vs. `dev`, same tables and seeds; RMSE new - current with
95% day-bootstrap interval):

| Lead | RMSE current -> new | Interval | Smoke-day RMSE | Peak ratio | USG CSI |
|---|---|---|---|---|---|
| 0 | 4.362 -> 4.543 | (-0.02, +0.41) | 6.33 -> 6.59 | 0.91 -> 0.91 | 0.665 -> 0.665 |
| 1 | 7.776 -> 8.053 | (-0.03, +0.61) | 11.04 -> 11.40 | 0.76 -> 0.76 | 0.515 -> 0.496 |
| 2 | 9.721 -> 9.952 | (+0.00, +0.62) | 13.83 -> 14.17 | 0.55 -> 0.61 | 0.435 -> 0.405 |
| 3 | 11.584 -> 11.884 | (-0.17, +1.02) | 16.71 -> 17.18 | 0.29 -> 0.36 | 0.273 -> 0.271 |

Peak capture rose at days 2-3 as expected, but RMSE got worse at every lead (lead 2
with its interval entirely above 0) and warnings got slightly worse. Leads 0-1 also
moved although their weight did not change, because all leads share one network.
90% coverage stayed 0.89-0.91. The hidden-monitor and inner-fold runs were stopped
once the primary test failed. The `--smoke-weight-late` option is not merged.
ACCEPTANCE: FAIL b15_late12: lead 2 RMSE worse with the interval above 0; no lead better.

B-15 stays open. Remaining options: 2020 as extra training data (needs the 2020
download, no HRRR smoke that year), or new inputs for days 2-3 (HRRR runs to 48 h,
but the tables only use leads 0-1).

## 2026-11-23 B-16: fire growth input

Background: the 2026-11-02 ablation (3 seeds) showed that dropping the fire inputs
made RMSE worse at every lead (4.45 / 7.85 / 9.71 / 11.33 with fires vs.
4.64 / 8.19 / 9.85 / 11.52 without), so the "drop fire inputs to simplify" option
is not taken.

### Try 1: FRP from the previous day (`build-table --fire-growth`)

Hypothesis: the existing fire inputs only say how much fire there was in the 24 h
before issue. Smoke arriving at days 1-3 depends on whether nearby fires are
growing or dying down. Adding the FRP within
250 km from 24-48 h before issue (`frp_prev24_250`, same HMS VIIRS/MODIS points and
availability rule as the existing `frp_*` inputs; missing when that day's fire file
is absent) lets the model see growth. Expected: lower RMSE at leads 1-2 on smoke
days, little change on clean days. Tables `train_b16`, `calibrate_b16` (and the inner
fold `train_y2021_b16`, `calibrate_y2022_b16`) are the provided tables plus this one
column; the run tag is `b16_growth`.

Result, dev (run `b16_growth` vs. `dev`, same rows and seeds; tables identical except
the new column, checked column by column):

| Lead | RMSE current -> new | Interval | Smoke-day RMSE | USG CSI |
|---|---|---|---|---|
| 0 | 4.362 -> 4.440 | (-0.02, +0.20) | 6.33 -> 6.44 | 0.665 -> 0.667 |
| 1 | 7.776 -> 7.978 | (-0.07, +0.49) | 11.04 -> 11.32 | 0.515 -> 0.517 |
| 2 | 9.721 -> 9.714 | (-0.12, +0.13) | 13.83 -> 13.82 | 0.435 -> 0.438 |
| 3 | 11.584 -> 11.482 | (-0.60, +0.41) | 16.71 -> 16.57 | 0.273 -> 0.296 |

Inner fold (train 2021, score 2022; `inner_b16_growth` vs. `inner_base`):

| Lead | RMSE current -> new | Interval |
|---|---|---|
| 0 | 4.040 -> 4.317 | (+0.01, +0.56) |
| 1 | 6.463 -> 6.578 | (-0.01, +0.26) |
| 2 | 8.034 -> 8.028 | (-0.14, +0.14) |
| 3 | 10.439 -> 10.688 | (+0.10, +0.43) |

No lead improved on dev, and on the inner fold leads 0 and 3 got worse with their
intervals above 0. The day-3 warning gain on dev did not repeat on the inner fold
(0.119 -> 0.115). 90% coverage stayed 0.89-0.91. The `--fire-growth` option is not
merged. Hidden-monitor run not made because the primary test failed.
ACCEPTANCE: FAIL b16_growth, inner_b16_growth: no lead better; inner fold worse at leads 0 and 3.

B-16 stays open. One untested explanation is that a single day-over-day FRP change is too noisy; a
plume-age or transport input (HRRR smoke beyond lead 1, HMS plume history) is the
remaining idea.

### Try 2: the forecast hours that exist for a partly covered day (`build-table --partial-days`)

Hypothesis: the 12z HRRR run ends 48 h after 12z, about 6 hours into local day 2,
and the 12z AQM run ends about 6 hours into day 3. The daily features need at least
12 hours, so those hours are thrown away and day 2 has no HRRR smoke input and day 3
no AQM input. Adding the mean of the hours that do exist (`hrrr_smoke_first_L2`,
`aqm_first_L3`, at least 3 hours, otherwise missing; same runs and availability as the
existing inputs, no new download) gives the model official smoke information for the
overnight start of day 2 and day 3. Expected: lower RMSE at lead 2, maybe lead 3; no
change at leads 0-1. Tags `b16_partial` (dev) and `inner_b16_partial` (2021/2022).

Result, dev (`b16_partial` vs. `dev`) and inner fold (`inner_b16_partial` vs. `inner_base`):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.453 | (+0.01, +0.19) | 4.040 -> 4.063 | (-0.11, +0.13) |
| 1 | 7.776 -> 8.051 | (-0.19, +0.86) | 6.463 -> 6.532 | (-0.12, +0.27) |
| 2 | 9.721 -> 9.630 | (-0.47, +0.21) | 8.034 -> 7.905 | (-0.31, +0.06) |
| 3 | 11.584 -> 11.342 | (-0.50, -0.07) | 10.439 -> 10.476 | (-0.18, +0.31) |

Day 3 improved on dev with the interval below 0, and day 2 moved the right way on
both folds without reaching significance, but day 0 got worse on dev with its
interval above 0, so the rule fails. Leads 0-1 change although their inputs did not,
because all leads share one network. USG CSI rose at leads 2-3 on both folds
(dev 0.435 -> 0.448 and 0.273 -> 0.306; inner 0.230 -> 0.251 and 0.119 -> 0.126).
The `--partial-days` option is not merged.
ACCEPTANCE: FAIL b16_partial, inner_b16_partial: lead 0 worse on dev with the interval above 0; lead 2 not significant.

Possible follow-up (not run): feed the partial-day inputs only to the lead 2-3
outputs, so leads 0-1 cannot drift.

## 2026-11-23 B-15: 2020 as extra training data

Hypothesis: the model has seen two training seasons (2021-22). 2020 was one of the
worst Western smoke seasons on record (the September 2020 fires), so it adds many
heavy-smoke days, which is what the model under-forecasts at days 2-3. HRRR-Smoke
fields are missing or labelled differently in 2020 and AQM was v5 (48 h); the model
already treats missing inputs as missing. Training on 2020-22 (calibration 2023
unchanged) should raise the day 2-3 peak capture and lower smoke-day RMSE. Tags
`b15_2020` (train 2020-22, dev) and `inner_b15_2020` (train 2020-21, score 2022).

Result, dev (`b15_2020` vs. `dev`) and inner fold (`inner_b15_2020` vs. `inner_base`):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.542 | (-0.02, +0.36) | 4.040 -> 4.076 | (-0.11, +0.17) |
| 1 | 7.776 -> 8.068 | (-0.12, +0.83) | 6.463 -> 6.356 | (-0.33, +0.12) |
| 2 | 9.721 -> 9.586 | (-0.47, +0.20) | 8.034 -> 8.185 | (-0.18, +0.49) |
| 3 | 11.584 -> 11.464 | (-0.64, +0.40) | 10.439 -> 10.020 | (-0.91, +0.13) |

No lead changed significantly on either fold, and leads 1 and 2 moved in opposite
directions on the two folds. Day-3 peak capture rose on both (0.29 -> 0.36 and
0.24 -> 0.36) and day-1 USG CSI rose on both (0.515 -> 0.539; 0.388 -> 0.488), but
the rule is decided on RMSE. 90% coverage stayed 0.89-0.91. 2020 is not added to
training. The 2020 caches stay in the development worktree only.
ACCEPTANCE: FAIL b15_2020, inner_b15_2020: no lead better with its interval below 0.

B-15 stays open; every listed option has now been tried once.

## 2026-11-23 Phase 1 product ideas (diagnostics; no model change)

### Blending forecasters (not built)

Question: does a fixed weighted average of SmokeCast with the boosted-tree model,
NOAA's best, persistence and the no-graph model beat SmokeCast alone? Cross-fitted on
the dev predictions: weights fit on alternate pairs of scoring weeks, applied to the
other half, convex weights (nonnegative, sum to 1). Result: worse at every lead
(for example SmokeCast + trees: lead 1 RMSE 7.776 -> 8.547, interval +0.05 to +1.53;
lead 2 9.721 -> 10.840, +0.15 to +1.94). NOAA and persistence got weight near 0; the
trees got about 0.4 in one half and hurt in the other, because the two halves contain
different smoke episodes. Not built.

### Warning probabilities and a sensitivity dial (built as outputs only)

The backtest now saves `smokecast_prob_L<lead>`, P(daily PM2.5 >= 35.5), and writes
`warn_dial.csv`: hit rate and false alarms on the scoring rows for the CSI-best cut-off
and for cut-offs chosen on calibration rows to reach an 80% or 90% hit rate. Dev 2023:
the 80% and 90% settings collapse to cut-offs near 0.01 at leads 1-3 (false-alarm ratio
about 0.98), so a more sensitive dial is not useful beyond day 0; at day 0 the 90%
setting catches 90% of unhealthy site-days with a false-alarm ratio of 0.35 (vs. 78%
and 0.18 at the CSI-best cut-off). The CSI-best rule stays the default.

Reliability on dev 2023 (lead 1): Brier 0.0095 vs. 0.0175 for always predicting the
base rate. Probabilities are too high in the middle: forecasts near 0.39 verified 0.16,
near 0.59 verified 0.39, near 0.81 verified 0.64; near 0.95 verified 0.95. Lead 2 is
similar. Recalibrating them on calibration rows is the next step.

### Low-confidence flag (diagnostic)

Flag = the 10% of site-days with the widest 90% interval (log scale). Dev 2023 lead 1:
mean absolute error 10.6 on flagged rows vs. 1.8 on the rest, 39% of all error on 10%
of rows; lead 2: 13.1 vs. 2.1, 41%. Inner fold 2022: 9.3 vs. 1.8 (36%) and 12.6 vs. 2.4
(37%). Within the same forecast level (quintiles of the point forecast), flagged rows
still have 1.2-5x the error of the rest on both folds, so the flag is not only a proxy
for smoky days. Disagreement between SmokeCast and NOAA's best is a weaker flag (28-29%
of error on dev). The interval-width flag will be used in the product, with its
threshold taken from calibration rows.

### Recalibrated warning probabilities (accepted as an output change)

Isotonic regression from the raw P(PM2.5 >= 35.5) to the event frequency on calibration
rows only (`smokecast_probcal_L<lead>`); point forecasts, intervals and the warning
cut-off are unchanged. Brier score, raw -> recalibrated, with the 95% day-bootstrap
interval of the difference:

| Lead | Dev 2023 | Interval | Inner 2022 | Interval |
|---|---|---|---|---|
| 0 | 0.0053 -> 0.0048 | (-0.0008, -0.0002) | 0.0059 -> 0.0048 | (-0.0014, -0.0007) |
| 1 | 0.0095 -> 0.0081 | (-0.0018, -0.0008) | 0.0091 -> 0.0078 | (-0.0019, -0.0008) |
| 2 | 0.0118 -> 0.0102 | (-0.0027, -0.0004) | 0.0144 -> 0.0105 | (-0.0053, -0.0026) |
| 3 | 0.0153 -> 0.0136 | (-0.0032, -0.0002) | 0.0212 -> 0.0148 | (-0.0090, -0.0041) |

Reliability, lead 1 dev: stated 0.40 verified 0.34, 0.57 verified 0.52, 0.83 verified
0.69 (raw: 0.39/0.16, 0.59/0.39, 0.81/0.64). Better at every lead on both folds. Note:
this rule (Brier interval below 0 at every lead on both folds) was written after the
first dev run, so the result is reported as development evidence; the final test
scores both versions.
PROBABILITY ACCEPTANCE: PASS dev, inner_base (Brier); RMSE unchanged by construction.

### Blending, second look (2026-11-23, after a literature review)

The literature explains the first result: estimated combination weights often lose to
the best single forecaster when the effective sample is small (the "forecast
combination puzzle"; Smith and Wallis 2009, doi:10.1111/j.1468-0084.2008.00541.x;
Claeskens et al. 2016, doi:10.1016/j.ijforecast.2015.12.005). Here the effective sample
is a handful of smoke episodes, and the members share inputs: SmokeCast and the boosted
trees have error correlations of 0.79, 0.90, 0.91 and 0.92 at leads 0-3 (dev 2023).
NOAA's forecasts and persistence are already SmokeCast inputs, which is why they get
weight near 0.

More variants, all cross-fitted or tuned on another season, all compared with
SmokeCast alone on dev 2023 (RMSE change, 95% day-bootstrap interval):

| Variant | Lead 1 | Lead 2 |
|---|---|---|
| Equal weights, SmokeCast + trees | +0.32 (-0.16, +0.82) | +0.39 (-0.27, +0.91) |
| Convex weights in log space | +0.67 (-0.07, +1.44) | +0.63 (-0.14, +1.28) |
| Separate weights on smoke / no-smoke days (with NOAA) | +0.79 (+0.03, +1.59) | +1.29 (+0.14, +2.25) |
| Online exponentially weighted aggregation (Mallet et al. 2009, doi:10.1029/2008JD009978), learning rate chosen on 2022, weights from past errors only | +0.34 (-0.03, +0.83) | +0.97 (+0.04, +1.74) |

None is better at any lead. Blending is closed for this model; the 5-seed ensemble
inside SmokeCast is already an equal-weight combination.

## 2026-11-23 New information: GOES-West satellite smoke haze (AOD)

Hypothesis: every failed attempt so far reused the same information (NOAA forecasts,
monitors, fire detections, HMS plumes). GOES-West measures aerosol optical depth over
the whole West every few minutes, including places with no monitor, so it adds
independent evidence of smoke that is present now and upwind. Inputs: mean and max of
quality-0 AOD within about 10 km of each monitor over the first scan of each hour
14-17 UTC on the issue day (before the 18:30 UTC issue time), plus how many hours had
a clear view (`build-table --goes-aod`; GOES-17 through 2023-01-03, GOES-18 after).
Expected: lower RMSE at leads 0-1 on smoke days and at hidden monitors; possibly lead 2.
Same acceptance rule; tags `goes_aod` (dev) and `inner_goes_aod` (2021/2022).

Not possible: NASA's GEOS-FP forecasts as an independent forecast input. Its public
forecast archive holds only 2026 (checked 2026-11-23), so 2021-2025 cannot be trained
or tested.

Result. Point AOD covered 63% of site-days (clouds, early-morning sun angle; 4 of 459
days had no scans). It tracks smoke: median AOD 0.06 under no HMS smoke, 0.08 light,
0.16 medium, 0.41 heavy; Spearman 0.29 with morning PM2.5 and 0.19 with next-day PM2.5.

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval | Hidden monitors (dev) |
|---|---|---|---|---|---|
| 0 | 4.362 -> 4.278 | (-0.24, +0.04) | 4.040 -> 4.028 | (-0.13, +0.10) | 6.92 -> 6.72 |
| 1 | 7.776 -> 8.021 | (-0.22, +0.81) | 6.463 -> 6.457 | (-0.14, +0.15) | 8.39 -> 8.51 |
| 2 | 9.721 -> 9.994 | (-0.06, +0.61) | 8.034 -> 8.157 | (-0.05, +0.32) | 9.90 -> 10.26 |
| 3 | 11.584 -> 11.401 | (-0.46, +0.10) | 10.439 -> 10.672 | (+0.04, +0.41) | 11.38 -> 11.50 |

Satellite haze helps only the same-day forecast (lead 0, not significant) and does
not help the forecast days, also not at hidden monitors. Lead 3 is worse on the inner
fold with its interval above 0. Not merged; the extraction code is kept on branch
`conrad/goes-aod` for possible same-day use.
ACCEPTANCE: FAIL goes_aod, inner_goes_aod: no lead 1-2 gain; inner lead 3 worse.

### Day-3-only use of the partial-day inputs (closed without a new run)

Using `b16_partial` only for the lead-3 forecast: dev 2023 lead 3 RMSE 11.584 -> 11.342
(interval -0.50 to -0.07), but the inner fold did not repeat it (10.439 -> 10.476,
-0.18 to +0.31). The acceptance rule also needs a lead 1 or lead 2 gain, which a
lead-3-only change cannot give. Closed.

## 2026-11-24 B-16: smoke-cover history at the site (`build-table --plume-history`)

Hypothesis: the model sees only yesterday's HMS smoke map (`hms_prev`). A plume that
has sat over a site for several days is aged, regional smoke that tends to stay for
days, while a plume seen for the first time yesterday is often a passing one. How long
the site has been under smoke is a simple stand-in for plume age that HRRR does not
give. Change: two inputs, the HMS density at the site 2 and 3 days before the issue day
(`hms_prev2`, `hms_prev3`, same polygons and rule as `hms_prev`: 0-3, missing when that
day's map is absent). These maps are older than the one already used, so no new
availability question. Expected: lower RMSE at leads 1-2 on smoke days, little change
on clean days. Tables `train_plume`, `calibrate_plume` (inner fold `train_y2021_plume`,
`calibrate_y2022_plume`); tags `base_20261124` and `b16_plume` (dev),
`inner_base_20261124` and `inner_b16_plume` (inner fold).

Baseline check: `base_20261124` (today's code, provided tables) reproduces `dev` exactly
(4.362 / 7.776 / 9.721 / 11.584). The new tables equal the provided ones in every other
column, row for row; the new columns are missing only on the first issue days of each
season (no May maps).

Result, dev (`b16_plume` vs. `base_20261124`) and inner fold (`inner_b16_plume` vs.
`inner_base_20261124`); RMSE new - current with the 95% day-bootstrap interval:

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.368 | (-0.17, +0.14) | 4.040 -> 4.220 | (-0.00, +0.34) |
| 1 | 7.776 -> 7.899 | (-0.22, +0.47) | 6.463 -> 6.546 | (-0.05, +0.22) |
| 2 | 9.721 -> 9.586 | (-0.27, +0.04) | 8.034 -> 8.064 | (-0.07, +0.14) |
| 3 | 11.584 -> 11.365 | (-0.60, +0.11) | 10.439 -> 10.570 | (-0.01, +0.28) |

Dev smoke-day RMSE (HMS smoke over the site yesterday): 6.33 -> 6.33, 11.04 -> 11.24,
13.83 -> 13.60, 16.71 -> 16.40. USG CSI from `metrics.csv` (dev): 0.656 -> 0.666,
0.535 -> 0.512, 0.435 -> 0.446, 0.287 -> 0.300. 90% coverage stayed 0.89-0.91 on both
folds. Days 2-3 moved the right way on dev but not significantly, and the inner fold
was worse at every lead, so the dev gain does not repeat. The `--plume-history` option
is not merged. Hidden-monitor run not made because the primary test failed.
ACCEPTANCE: FAIL b16_plume, inner_b16_plume: no lead better with its interval below 0; inner fold worse at every lead.

B-16 stays open. Three new-input tries (fire growth, partial forecast days, smoke-cover
history) have now each moved days 2-3 slightly on dev without repeating on 2022. With
two training seasons the model may not be able to use a weak extra signal; a real
transport input (for example HRRR smoke beyond 48 h, which the archive does not have)
would be needed.

## 2026-11-26 B-15: train the point forecast on the scored error (`backtest --point-weight`)

Hypothesis: the model is trained only with the quantile loss in log space, but it is
scored on RMSE in µg/m³. In log space a forecast of 40 for an observed 120 costs about
as much as 4 for 12, so the loss barely sees what makes RMSE large: the missed peaks,
which grow with lead (day 2-3 forecasts reach a median 55% / 29% of the observed peak).
Try 1 above only moved the output after training; this change puts the scored error
into training. Change: add to the loss a Huber term on the median in µg/m³,
`point_weight * huber((expm1(median) - expm1(y)) / 35.5, delta 1)`, unweighted and averaged
over the same rows as the quantile loss (also used for early stopping). The quantile
loss, the 6x smoke-day weight and everything else stay the same. One value is set in
advance, `--point-weight 1` (the term is then about a quarter of the validation loss,
about 0.10); default 0 is the current model. Expected: lower RMSE at leads 1-3, mostly
on smoke days, with some cost in log-space quantile skill on clean days; the conformal
step keeps the 90% coverage near 0.90. Tags `base_20261126` and `b15_point1` (dev),
`inner_base_20261126` and `inner_b15_point1` (train 2021, score 2022), same tables and
seeds; hidden-monitor run `b15_point1_holdout` vs. `dev_holdout` only if the primary
test passes.

Baseline check: `base_20261126` reproduces `base_20261124` exactly at every lead.

Result, dev (`b15_point1` vs. `base_20261126`) and inner fold (`inner_b15_point1` vs.
`inner_base_20261126`); RMSE new - current with the 95% day-bootstrap interval:

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.451 | (+0.02, +0.16) | 4.040 -> 4.310 | (+0.02, +0.49) |
| 1 | 7.776 -> 8.013 | (-0.12, +0.73) | 6.463 -> 6.631 | (-0.03, +0.37) |
| 2 | 9.721 -> 9.793 | (-0.27, +0.32) | 8.034 -> 7.985 | (-0.34, +0.25) |
| 3 | 11.584 -> 11.517 | (-0.58, +0.24) | 10.439 -> 10.208 | (-0.56, +0.06) |

Smoke-day RMSE (HMS smoke over the site yesterday), dev: 6.33 -> 6.46, 11.04 -> 11.43,
13.83 -> 13.93, 16.71 -> 16.65; inner: 6.14 -> 6.52, 9.82 -> 10.10, 11.62 -> 11.54,
16.16 -> 15.78. USG CSI, dev: 0.656 -> 0.665, 0.535 -> 0.514, 0.435 -> 0.435,
0.287 -> 0.263. 90% coverage stayed 0.89-0.91 on both folds. Day 3 moved the right way
on both folds without reaching significance; day 0 got worse on both with its interval
above 0, and days 1-2 did not improve. Training on the error in µg/m³ does not fix the
peak shortfall any better than the larger smoke-day weight did. The `--point-weight`
option is not merged. Hidden-monitor run not made because the primary test failed.
ACCEPTANCE: FAIL b15_point1, inner_b15_point1: lead 0 worse on both folds with the interval above 0; no lead 1-2 gain.

B-15 stays open. Four approaches that pull the median toward peaks (mean-style point,
larger late smoke weight, 2020 data, µg/m³ loss term) all trade day 0-1 accuracy for a
small, non-significant day 3 gain. With all leads sharing one network, a change aimed
at days 2-3 leaks into days 0-1; a separate day 2-3 output head is the remaining idea.

## 2026-11-27 B-15: a separate network for days 2-3 (`backtest --late-net 2`)

Hypothesis: one network makes all four forecasts, so days 0-1 (which lean on today's
monitor readings and HRRR smoke) and days 2-3 (which have to lean on AQM, weather and
the larger smoke picture) compete for the same hidden units and the same early-stopping
epoch. Every earlier day 2-3 change also moved days 0-1. Change: for each of the 5
seeds, train a second network of the same size and settings whose loss and early
stopping use only leads 2-3; leads 0-1 come from the current network, unchanged, and
leads 2-3 from the new one. Conformal calibration, warning cut-offs and probabilities
are then fitted as now on the combined forecast. Leads 0-1 are identical to the current
model by construction (checked by comparing the predictions). Expected: lower RMSE at
lead 2, perhaps lead 3, mostly on smoke days.

Two variants, both fixed now, before any run:

- V1 `b15_late` / `inner_b15_late`: the provided tables, the same inputs for both networks.
- V2 `b15_latep` / `inner_b15_latep`: the `b16p` tables (provided tables plus the
  partial-day inputs `hrrr_smoke_first_L2`, `aqm_first_L3` of B-16 try 2); those two
  inputs go only to the day 2-3 network, so the day 0-1 network still sees exactly the
  current inputs. In B-16 try 2 they moved lead 2 the right way on both folds but also
  moved lead 0 through the shared network; here they cannot.

How it is run (written before the variant runs, after the baselines took 30 minutes
each on a shared GPU): the day 0-1 network is the current model with the same seeds,
so it is not trained again. Each variant run trains only the day 2-3 network
(`backtest --train-leads 2,3`), and the combined forecast takes leads 0-1 from the
baseline run and leads 2-3 from the variant run. Conformal offsets, warning cut-offs and
the recalibrated probabilities are all fitted per lead, so this gives the same numbers as
one run that trains both networks.

Baselines `base_20261127` and `inner_base_20261127` (today's code, provided tables).
Same acceptance rule; with two variants a pass must hold on both folds, and the
hidden-monitor run (`--holdout-sites 0.2 --no-gbm`) is made only for a variant that
passes the primary test.

Baseline check: `base_20261127` and `inner_base_20261127` reproduce `base_20261126` and
`inner_base_20261126` exactly (every SmokeCast column, all 32,725 rows of each). All
variant runs are on code cdb22ea (kept on branch `conrad/b15-late-net`).

Result (combined forecast vs. current; RMSE with the 95% day-bootstrap interval of
new - current; leads 0-1 are identical, difference exactly 0, so only leads 2-3 are shown):

| Variant | Fold | Lead 2 RMSE | Interval | Lead 3 RMSE | Interval |
|---|---|---|---|---|---|
| V1 same inputs | dev | 9.721 -> 9.850 | (-0.09, +0.34) | 11.584 -> 11.461 | (-0.33, +0.08) |
| V1 same inputs | inner | 8.034 -> 8.037 | (-0.16, +0.18) | 10.439 -> 10.540 | (-0.03, +0.23) |
| V2 partial-day inputs | dev | 9.721 -> 9.886 | (-0.29, +0.74) | 11.584 -> 11.328 | (-0.61, +0.08) |
| V2 partial-day inputs | inner | 8.034 -> 8.048 | (-0.12, +0.17) | 10.439 -> 10.309 | (-0.34, +0.11) |

Smoke-day RMSE at lead 2 got worse in all four (dev 13.83 -> 14.05 and 14.16; inner
11.62 -> 11.67 and 11.79). USG CSI moved by at most 0.015 either way. 90% coverage stayed
0.89-0.92. V2 moved day 3 the right way on both folds (not significant); V1 did not
repeat across folds.

What this shows: a network trained only for days 2-3 is not better at day 2 than the
shared one, and slightly worse on smoke days. Learning days 0-1 at the same time helps
the day-2 forecast, so the shared network is not what holds day 2 back, and splitting it
off removes the leak into days 0-1 without giving a day-2 gain. The option is not merged.
Hidden-monitor run not made because the primary test failed.
ACCEPTANCE: FAIL b15_late, inner_b15_late, b15_latep, inner_b15_latep: no lead 1-2 gain; lead 2 not better on either fold.

B-15 stays open. Five approaches have now failed; the day 2-3 peak shortfall looks
limited by what the inputs say about smoke two and three days ahead, not by how the
model is trained. The only untried route is new information for those days.

## 2026-11-29 B-15: a fitted linear correction of the point forecast (`backtest --point-recal`)

Hypothesis: every B-15 try so far changed the inputs or the training, and each one
moved days 0-1 through the shared network. Try 1 moved the point forecast after
training, but by a fixed rule (a log-normal mean) that was not fitted to anything and
moved every forecast up. A forecast that is too flat at days 2-3 (missed peaks, small
forecasts slightly too high) is fixed for RMSE by the least-squares line from forecast
to observation, which the calibration weeks can estimate. Change: for each lead
separately, fit `y = a + b * median` by ordinary least squares in µg/m³ on the conformal
calibration rows (the same rows and the same hidden-monitor exclusion as the interval
calibration; even weeks in dev mode), and report `max(0, a + b * median)` as the point
forecast. Intervals, probabilities, warnings and the conformal step are not changed, so
coverage and USG CSI are unchanged by construction; only the point forecast and its
RMSE move. Each lead has its own line, so a lead where no correction is needed stays
close to `a = 0, b = 1`. Expected: slope above 1 at leads 2-3 and a lower RMSE at lead 2
(perhaps 3), little change at leads 0-1. Risk: the even and odd weeks of 2023 contain
different smoke episodes, so a slope driven by a few peaks may not carry over.

Fixed before any run: one variant only (OLS, no clipping of `a` or `b`). Baselines
`base_20261129` and `inner_base_20261129` (today's code, provided tables); new runs
`b15_recal` and `inner_b15_recal` (same tables and seeds), all with `--no-gbm
--no-ablation`. Because the trained networks are identical, the new runs must reproduce
the baselines' medians exactly before the correction (checked). Hidden-monitor runs
(`b15_recal_holdout` vs. `base_20261129_holdout`, `--holdout-sites 0.2 --no-gbm`) only if
the primary test passes on both folds. Same acceptance rule as at the top.

Checks. `base_20261129` and `inner_base_20261129` reproduce `base_20261128` and
`inner_base_20261128` exactly (every SmokeCast column, all 32,725 rows). The new runs
(code 4906a73) have identical intervals and probabilities to the baselines, and their
point forecast equals `max(0, a + b * baseline median)` on every row, so the networks
are the same and only the correction differs.

Fitted lines (a, b) per lead 0-3, dev (even weeks of 2023): (-0.24, 1.04), (-0.18, 1.08),
(+1.01, 0.94), (+0.83, 1.02); inner (even weeks of 2022): (+1.13, 0.90), (-0.04, 1.09),
(+0.10, 1.02), (+1.56, 0.84). The slopes are all within 0.84-1.09 and not consistently
above 1 at days 2-3 (expected above 1): conditional on the forecast, the model is not
too flat. The peak shortfall is a shortfall conditional on the observation, which a
monotone correction of a reasonable forecast cannot remove.

Result, dev (`b15_recal` vs. `base_20261129`) and inner fold (`inner_b15_recal` vs.
`inner_base_20261129`); RMSE new - current with the 95% day-bootstrap interval:

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.373 | (-0.06, +0.08) | 4.040 -> 4.209 | (-0.02, +0.35) |
| 1 | 7.776 -> 7.737 | (-0.19, +0.14) | 6.463 -> 6.555 | (-0.04, +0.26) |
| 2 | 9.721 -> 9.769 | (-0.10, +0.15) | 8.034 -> 8.097 | (+0.02, +0.11) |
| 3 | 11.584 -> 11.561 | (-0.12, +0.11) | 10.439 -> 10.031 | (-0.65, -0.21) |

Smoke-day RMSE, dev: 6.33 / 11.04 / 13.83 / 16.71 -> 6.34 / 10.94 / 13.92 / 16.70; inner:
6.14 / 9.82 / 11.62 / 16.16 -> 6.40 / 9.95 / 11.72 / 15.50. 90% coverage unchanged by
construction (dev 0.89-0.91, inner 0.89-0.91). USG CSI of the point forecast's category
(the `smokecast` row of `metrics.csv`; the warning rule itself is unchanged) moved by at
most 0.02 either way. The only clear change is the inner-fold day 3, where a slope of
0.84 shrinks the forecast; it is not repeated on dev and is outside the primary
criterion. Not merged; the option and its tests are kept on branch
`conrad/b15-point-recal-code` (4906a73). Hidden-monitor run not made because the primary
test failed.
ACCEPTANCE: FAIL b15_recal, inner_b15_recal: no lead 1-2 gain on dev; inner lead 2 worse with the interval above 0.

B-15 stays open. Seven approaches have now failed. This one adds a diagnostic: the
forecast is already close to calibrated in the least-squares sense on both folds
(slopes near 1), so a fixed post-processing step has little to gain, and the peak
shortfall at days 2-3 needs new information about those days.

## 2026-11-23 W-13: hour-by-hour accuracy (evaluation, no model change)

Full results in `docs/HOURLY_ACCURACY.md`. The Serein-scaled hourly field beats NOAA's raw
hourly AQM on days 0-2 (2023) and 0-1 (2022), but a flat line at SmokeCast's daily median is
as accurate or better, and neither NOAA's hourly shape nor a learned per-monitor daily rhythm
predicts which hours of a day are worst (within-day correlations 0.04-0.30). The daily-rhythm
idea was tried after seeing the first result and did not help (profile vs. flat within
+/-0.1 µg/m³). Consequence for the product: present the daily level as the tested forecast
and do not give hour-specific advice from the hourly pattern.

## 2026-11-25 B-8: temporary fire monitors (free replacement for PurpleAir)

Why: B-8 asked whether extra sensors help, but PurpleAir history costs money and the
project uses free data only. The USDA Forest Service AirFire archive publishes the
hourly PM2.5 of temporary fire monitors (E-BAMs reported through WRCC and AIRSIS) on a
public S3 bucket with no key. Their IDs (for example `MMCA81013`) are not in the
AirNow hourly files Serein reads, so they are new information, and they are placed
next to active fires, where the peaks are missed (B-15). In the West study area,
June-October, 74 (2021), 51 (2022) and 69 (2023) monitors more than 5 km from any
Serein monitor reported at least 24 hours; 20% of their 2021 hours were 35.5 µg/m³
or higher.

Hypothesis: recent readings of nearby fire monitors lower RMSE at leads 1-2,
mostly on smoke days, and help hidden monitors.

Inputs (`build-table --fire-monitors`, `serein.features.fire_monitors`), fixed before
the first run: monitors within 150 km that reported in the 24 h before the AirNow
cutoff; count, distance to the nearest (300 km if none), inverse-distance means of
their last-6 h and last-24 h means (weights stop growing inside 10 km), their 24 h
maximum, and the 24 h maximum of monitors upwind (within 60 degrees of where the
issue-time HRRR wind comes from). Readings outside 0-1500 µg/m³ are dropped. The
monitors are inputs only: no new targets, scoring stays on the same EPA rows.

Caveat: these are AirFire's quality-controlled yearly files, not the raw real-time
feed, so a real-time forecast could have seen a few readings that were later removed.
Readings are used only up to the AirNow cutoff (newest hour starting 16:00 UTC).

Runs (same code, same day): baselines `b8_base`, `b8_base_holdout`, `inner_b8_base`;
new `b8_tmon`, `b8_tmon_holdout`, `inner_b8_tmon`. Same acceptance rule.

Result. Fire monitors were within 150 km on 37-42% of monitor-days and 38-57% of
smoke-yesterday monitor-days. The rebuilt tables match the old ones in every existing
column; only the six `tmon_` columns differ. The baseline reproduced the job's
2026-11-25 run exactly.

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval | Hidden monitors (dev) |
|---|---|---|---|---|---|
| 0 | 4.362 -> 4.519 | (-0.01, +0.32) | 4.040 -> 4.351 | (+0.01, +0.56) | 6.92 -> 6.69 |
| 1 | 7.776 -> 7.932 | (-0.18, +0.49) | 6.463 -> 6.655 | (-0.02, +0.42) | 8.39 -> 8.37 |
| 2 | 9.721 -> 9.935 | (-0.16, +0.53) | 8.034 -> 7.849 | (-0.43, +0.05) | 9.90 -> 10.03 |
| 3 | 11.584 -> 11.418 | (-0.45, +0.01) | 10.439 -> 10.652 | (+0.08, +0.39) | 11.38 -> 11.54 |

Smoke-day RMSE is worse at leads 0-2 (11.04 -> 11.25 at lead 1), USG CSI drops at
lead 1 (0.535 -> 0.505), coverage stays within 0.89-0.91. The extra readings do not
help the forecast days. The same pattern as GOES haze and the FRP inputs: information
about smoke that is already present is mostly in the EPA monitors and NOAA's runs,
and six more inputs on a third of the rows add noise. Not merged; the loader and the
features are kept on branch `b8-fire-monitors`. Not tried: the monitors as graph
nodes (needs HRRR and AQM extracted at their locations) or as extra training targets.
ACCEPTANCE: FAIL b8_tmon, inner_b8_tmon: no lead 1-2 gain; inner leads 0 and 3 worse.

## 2026-11-25 Ensemble size: 10 seeds instead of 5 (`--seeds 10`)

Hypothesis: the differences between runs in the records above are often 0.2-0.5
µg/m³ at leads 1-3, which is the size of the effects being tested, so part of the
forecast error is the randomness of training. Averaging 10 networks instead of 5
should lower RMSE a little at every lead, most at days 2-3. No input or setting
changes; seeds 0-9 include the current seeds 0-4. Cost: twice the training time
for each model update; the daily forecast stays seconds. Tags `ens10`,
`ens10_holdout`, `inner_ens10` against `b8_base`, `b8_base_holdout`,
`inner_b8_base` (same code, same day). Same acceptance rule.

## 2026-11-25 CAMS: an independent forecast model as input (`build-table --cams`)

Hypothesis: every input so far comes from NOAA's models or from observations, and
the misses are at days 2-3, where HRRR has ended and AQM is the only model. ECMWF's
CAMS global forecast is built separately (its own emissions, satellite fire
assimilation and weather) and runs to 5 days, so it adds independent information
exactly there. Expected: lower RMSE at leads 2-3 and possibly 1, mostly on smoke days.

Inputs, fixed before the first run: the CAMS 00 UTC run of the issue day (ECMWF
guarantees it by 10:00 UTC, 8.5 h before the 18:30 UTC issue time), PM2.5 at the
nearest 0.4 degree cell, 3-hourly steps 0-96 h, local-day mean and max for leads 0-3
(`cams_mean_L*`, `cams_max_L*`; day 3 has 6 of its 8 steps, at least 6 required).

Caveats: CAMS is upgraded every year or so (dates not checked here), so a version
change can sit between the training and scoring seasons; the inner fold is a second
season pair. CAMS files come from the free Copernicus
Atmosphere Data Store account. Tags `cams`, `cams_holdout`, `inner_cams` against the
same-day baselines. Same acceptance rule.

Result (10 seeds vs. 5, same code and day):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval | Hidden monitors (dev) |
|---|---|---|---|---|---|
| 0 | 4.362 -> 4.401 | (-0.03, +0.10) | 4.040 -> 4.126 | (-0.05, +0.20) | 6.92 -> 6.96 |
| 1 | 7.776 -> 7.808 | (-0.13, +0.23) | 6.463 -> 6.599 | (+0.01, +0.30) | 8.39 -> 8.46 |
| 2 | 9.721 -> 9.681 | (-0.11, +0.05) | 8.034 -> 8.182 | (+0.06, +0.26) | 9.90 -> 9.93 |
| 3 | 11.584 -> 11.510 | (-0.15, +0.06) | 10.439 -> 10.699 | (+0.13, +0.41) | 11.38 -> 11.37 |

The dev changes are small and their intervals straddle 0, as expected from averaging.
The inner fold is worse at leads 1-3 with intervals above 0: adding seeds 5-9 moved
the one-season model away from the truth, so more averaging is not a reliable gain
here (not investigated further). Coverage and USG CSI unchanged. Five seeds stay.
ACCEPTANCE: FAIL ens10, inner_ens10: no lead better; inner leads 1-3 worse.

## 2026-11-25 B-8 try 2: fire monitors as input-only graph nodes (`--aux-kinds tmon`)

Hypothesis: as six summary inputs (try 1) the fire monitors added noise, but the
graph can weigh each neighbor by its distance, direction and the wind, which a fixed
summary cannot. As graph nodes they should help where a fire monitor is upwind of an
EPA monitor, at leads 0-2.

Design, fixed before the first run: the 352 AirFire deployments in the study area in
2021-2023 become nodes of kind `tmon` (`serein add-monitor-nodes`). Each EPA monitor
keeps its current 10 EPA neighbors and also receives one-way edges from its 5 nearest
fire monitors within 150 km; fire monitors receive nothing, have no targets and are
never calibrated or scored, so scoring stays on the same EPA rows. Their readings use
the AirNow cutoff; their NOAA inputs (HRRR, AQM) come from the nearest 0.25 degree
grid cell (median 9 km, at most 16 km away), because HRRR and AQM were never
extracted at their sites. On days a monitor is not deployed its node has the NOAA
inputs but no readings. Runs use `--no-gbm` (the trees are not part of the rule). Tags `gn`,
`gn_holdout`, `inner_gn` against the same-day baselines.

Result. 352 extra nodes, 1,671 extra edges (graph 777 nodes, 5,921 edges). With no
extra kinds the changed code reproduces the baseline exactly (`gn_regress`, RMSE equal
to 4 decimals at every lead), and the EPA rows of the new tables equal the old ones.

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval | Hidden monitors (dev) |
|---|---|---|---|---|---|
| 0 | 4.362 -> 4.400 | (-0.04, +0.14) | 4.040 -> 4.193 | (-0.03, +0.30) | 6.92 -> 6.98 |
| 1 | 7.776 -> 7.828 | (-0.08, +0.20) | 6.463 -> 6.500 | (-0.04, +0.10) | 8.39 -> 8.50 |
| 2 | 9.721 -> 9.778 | (-0.20, +0.37) | 8.034 -> 8.127 | (-0.01, +0.18) | 9.90 -> 10.14 |
| 3 | 11.584 -> 11.537 | (-0.31, +0.16) | 10.439 -> 10.690 | (+0.15, +0.35) | 11.38 -> 11.34 |

USG CSI rises slightly at leads 2-3 (0.435 -> 0.449, 0.287 -> 0.311) and coverage is
unchanged, but RMSE does not improve anywhere and the inner fold is worse at lead 3.
Both ways of using the fire monitors (summary inputs and graph nodes) fail, so B-8 is
answered for the free sensors available: extra temporary monitors do not improve this
model. Code kept on branch `gn-fire-monitors`, not merged.
ACCEPTANCE: FAIL gn, inner_gn: no lead better; inner lead 3 worse.

## 2026-11-28 B-15: the CAMS run (pre-registered 2026-11-25, above)

Task B-15. The CAMS test pre-registered on 2026-11-25 was never run: only 8 of the
15 month files had been downloaded and the feature code stayed on an unmerged
branch. This session applies that code unchanged (`build-table --cams`, inputs
`cams_mean_L0-3`, `cams_max_L0-3`, log-scaled like the other model inputs),
downloads the missing months (2022-09, 2022-10, 2023-06 to 2023-10) and runs it.

Hypothesis (unchanged): CAMS is a forecast model built separately from NOAA's, and
it runs to 4 days, so it adds information about days 2-3, where HRRR has ended and
AQM is the only model. Five B-15 tries that changed only how the model is trained
failed; this one adds new information. Expected: lower RMSE at lead 2 (perhaps 3,
and lead 1), mostly on smoke days; little change at lead 0.

Fixed before any run: tables `train_cams`, `calibrate_cams` (dev) and
`train_y2021_cams`, `calibrate_y2022_cams` (inner fold), built with `--cams` and
otherwise the same arguments as the provided tables; the rebuilt tables must equal
the provided ones in every column except the 8 new ones. Runs `cams`,
`inner_cams` against `base_20261128`, `inner_base_20261128` (today's code, provided
tables), all with `--no-gbm --no-ablation`. The hidden-monitor runs (`cams_holdout`
against `base_20261128_holdout`, `--holdout-sites 0.2 --no-gbm`) are made only if
the primary test passes on both folds. Same acceptance rule as at the top.

Checks. All 15 month files present (2021-06 to 2023-10). The four rebuilt tables equal
the provided ones in every existing column and row; the 8 CAMS columns have no missing
values (the day-3 rule of 6 of 8 steps is always met). Baselines `base_20261128` and
`inner_base_20261128` reproduce `base_20261127` and `inner_base_20261127` exactly
(every SmokeCast column, all 32,725 rows). CAMS runs on committed code 5a2a739.
Raw CAMS daily mean alone on the dev rows: RMSE 11.1 / 12.9 / 13.5 / 13.7 at leads 0-3
(noaa_best 10.1 / 11.0 / 12.3 / 15.5; correlation with the observed mean 0.56, 0.35,
0.26, 0.22).

Result V1, all 8 CAMS inputs (RMSE current -> new, 95% day-bootstrap interval of new - current):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.452 | (-0.03, +0.22) | 4.040 -> 3.934 | (-0.20, -0.02) |
| 1 | 7.776 -> 8.061 | (-0.12, +0.75) | 6.463 -> 6.389 | (-0.23, +0.09) |
| 2 | 9.721 -> 9.950 | (-0.33, +0.67) | 8.034 -> 7.684 | (-0.54, -0.15) |
| 3 | 11.584 -> 11.191 | (-0.81, +0.02) | 10.439 -> 9.791 | (-1.01, -0.32) |

Smoke-day RMSE: dev worse at leads 0-2 (lead 2 13.83 -> 14.21), better at lead 3
(16.71 -> 16.09); inner better at every lead (lead 2 11.62 -> 11.03, lead 3 16.16 ->
15.12). USG CSI: dev 0.656 / 0.535 / 0.435 / 0.287 -> 0.678 / 0.523 / 0.424 / 0.313;
inner 0.673 / 0.459 / 0.230 / 0.120 -> 0.674 / 0.450 / 0.244 / 0.116. 90% coverage
0.89-0.91 in all four runs.

The two folds disagree. Scored on 2022, CAMS helps at days 0, 2 and 3 with intervals
below 0, the first B-15 try to do that; scored on the 2023 dev weeks it is worse at
days 0-2 and better only at day 3. The primary test (dev lead 1 or 2 better) fails.
Hidden-monitor run not made (primary failed, as fixed above).
ACCEPTANCE: FAIL cams, inner_cams: dev leads 1-2 not better (worse, intervals straddle 0); only the inner fold improves.

### V2, written after seeing V1 and before running it

Chosen after V1, so it is a second look and is labelled that way. V1 helped most at
day 3 on both folds and hurt days 0-1 on dev, and the raw CAMS skill is lowest relative
to NOAA at days 0-1. V2 keeps only `cams_mean_L2` and `cams_mean_L3` (drops the 6
others with `--drop cams_max_,cams_mean_L0,cams_mean_L1`): fewer inputs, and none for
days NOAA already covers well. Expected: day 3 gain kept, days 0-1 back to the current
model, possibly a day 2 gain. Same tables, same baselines, same rule; tags `cams2`,
`inner_cams2`. This is the last CAMS variant run today whatever it shows.

Result V2, only `cams_mean_L2` and `cams_mean_L3` (code 824cc0c, same tables, 67 inputs):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.828 | (+0.03, +0.84) | 4.040 -> 4.160 | (-0.05, +0.26) |
| 1 | 7.776 -> 8.200 | (-0.15, +1.06) | 6.463 -> 6.474 | (-0.12, +0.16) |
| 2 | 9.721 -> 9.862 | (-0.32, +0.47) | 8.034 -> 7.793 | (-0.46, -0.00) |
| 3 | 11.584 -> 11.092 | (-0.88, -0.12) | 10.439 -> 9.795 | (-1.01, -0.32) |

Smoke-day RMSE: dev 6.33 / 11.04 / 13.83 / 16.71 -> 7.07 / 11.73 / 14.06 / 15.94;
inner 6.14 / 9.82 / 11.62 / 16.16 -> 6.33 / 9.82 / 11.21 / 15.18. USG CSI dev
0.668 / 0.522 / 0.437 / 0.306, inner 0.661 / 0.444 / 0.240 / 0.114. Coverage 0.89-0.90.
Removing the day 0-1 inputs did not protect days 0-1: in the shared network the day
2-3 inputs still moved them, and on dev lead 0 is now worse with its interval above 0.
ACCEPTANCE: FAIL cams2, inner_cams2: dev lead 0 worse (interval above 0); dev leads 1-2 not better.

What this shows. CAMS is the first input that improves day 3 on both folds (dev 11.58
-> 11.19 and 11.09; inner 10.44 -> 9.79 in both variants; three of the four intervals
below 0), and on the 2022 fold it also helps day 2. But day 3 is outside the primary
criterion (section 6, metric 5), and on the 2023 dev weeks CAMS makes days 0-2
slightly worse. CAMS raw skill at day 3 beats NOAA's chain (13.7 vs. 15.5), which fits:
at day 3 NOAA's chain is mostly persistence. Not merged. Code (`build-table --cams`,
the point extraction and its tests) kept on branch `conrad/b15-cams` (5a2a739).

Not tried, for the team to weigh: CAMS used only by a separate day-3 network (the
`--late-net` code on `conrad/b15-late-net`), so days 0-2 stay exactly as now. That would
be a day-3-only gain, which the primary criterion does not count; whether a secondary
day-3 improvement is worth a model change before the freeze is a team decision.
Caveat in any case: CAMS was upgraded during 2021-2023 and again later (versions not
checked here), so a test-season version change is possible, as with AQM.

## 2026-11-30 D-4: a 3-hour posting delay on fire detections (`fire_lag_hours: 3`)

Task D-4 preparation (freeze checklist item 1, code review 2026-11-27 item 1). Not a
model improvement and not judged by the acceptance rule: it measures option B of the
checklist so the team can choose between option A (state in section 3 that no posting
delay is modeled) and option B (model a 3-hour delay) with numbers in hand. Nothing
in `configs/` changes on this branch; the delay is set only in a scratch copy of the
config used to build the tables.

Hypothesis: the effect is small. The fire inputs move development RMSE by 1-4% when
removed entirely (`docs/METHODS.md`). A 3-hour delay removes only detections made
from 15:30 to 18:30 UTC on the issue day (mostly the morning Terra MODIS and some
VIIRS passes over the West), and the window still covers the 21 hours before. Expected:
dev and inner-fold RMSE change by less than 0.1 µg/m³ at every lead with day-bootstrap
intervals that include 0; coverage stays within 0.88-0.92; hidden-monitor RMSE about
unchanged.

Fixed before any run: tables `train_firelag3`, `calibrate_firelag3` (dev) and
`train_y2021_firelag3`, `calibrate_y2022_firelag3` (inner fold), built with the same
arguments as the provided tables and `fire_lag_hours: 3`; they must equal the provided
tables in every column except the fire inputs. Runs `firelag3`, `inner_firelag3` against
`base_20261130`, `inner_base_20261130` (today's code, provided tables), all with
`--no-gbm --no-ablation`; hidden-monitor runs `firelag3_holdout` against
`base_20261130_holdout` (`--holdout-sites 0.2 --no-gbm --no-ablation`). All are reported
whatever they show.

Checks. The four rebuilt tables have the same rows and columns as the provided ones;
only the five fire inputs differ (`frp_50`, `frp_100`, `frp_250`, `frp_upwind_250`,
`fire_dist_km`; for example `frp_250` on 41% of training rows, with almost the same
season mean, because the 24-hour window now runs from 27 h to 3 h before issue and
gains the detections at its start that it loses at its end). Baselines `base_20261130`
and `inner_base_20261130` reproduce `base_20261129` and `inner_base_20261129` exactly
at every lead; `base_20261130_holdout` reproduces the 2026-11-27 hidden-monitor numbers
(6.99 / 8.53 / 10.05 / 11.52). All runs on committed code 4fac219.

Result (RMSE current -> 3-hour delay, 95% day-bootstrap interval of the difference):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval | Hidden monitors (dev) |
|---|---|---|---|---|---|
| 0 | 4.362 -> 4.500 | (-0.04, +0.29) | 4.040 -> 4.038 | (-0.08, +0.06) | 6.99 -> 6.94 |
| 1 | 7.776 -> 7.895 | (-0.05, +0.30) | 6.463 -> 6.478 | (-0.03, +0.05) | 8.53 -> 8.47 |
| 2 | 9.721 -> 9.589 | (-0.33, +0.04) | 8.034 -> 8.060 | (-0.03, +0.08) | 10.05 -> 10.01 |
| 3 | 11.584 -> 11.353 | (-0.42, -0.09) | 10.439 -> 10.713 | (+0.16, +0.40) | 11.52 -> 11.33 |

Smoke-day RMSE, dev: 6.33 / 11.04 / 13.83 / 16.71 -> 6.55 / 11.23 / 13.63 / 16.36;
inner: 6.14 / 9.82 / 11.62 / 16.16 -> 6.12 / 9.84 / 11.71 / 16.64. USG CSI dev
0.656 / 0.535 / 0.435 / 0.287 -> 0.665 / 0.537 / 0.462 / 0.322; inner 0.673 / 0.459 /
0.230 / 0.120 -> 0.679 / 0.467 / 0.228 / 0.112. 90% coverage 0.89-0.91 in every run.

The hypothesis held only in part. No lead moves the same way on both folds: at day 3
the delay is better on dev (interval below 0) and worse on the inner fold (interval
above 0), and days 0-1 are slightly worse on dev with intervals that include 0. The
changes (up to 0.27 µg/m³) are larger than expected, but they are the size of the
shifts other small input changes produced in this record (for example the GOES and
fire-monitor tries), which also flipped sign between folds. So a 3-hour delay changes
which network training finds, not how much the fire inputs can tell it: there is no
evidence that the missing posting delay makes the development results look better
than a live forecast would be. For the D-4 decision: option B costs about 25 minutes
of computer time here (four table builds, three backtests), not a day, and changes the
headline dev numbers by at most about 0.2 µg/m³ in either direction; option A needs no
rerun. Which one to take is still the team's decision; `configs/west_us.yaml` is
unchanged.
ACCEPTANCE: not a model change (measurement for the D-4 fire-detection decision; no configs or model code changed).

## 2026-12-01 B-16: smoke upwind of the monitor (`build-table --hms-upwind`)

Task B-16 (smoke-transport features HRRR lacks). Hypothesis: the model sees yesterday's
HMS smoke only at the monitor itself (`hms_prev`), and through the graph at the 10
nearest monitors. Much Western smoke starts over forest and range land with no monitor,
and the earlier B-16 tries all described the site's own past (FRP growth, smoke-cover
history) or smoke already at monitors (fire monitors, GOES haze at sites). An observed
plume that sits upwind, where nobody measures, is smoke on its way: the analyst-drawn
HMS map sees it even where HRRR's own fire emissions or plume rise are wrong. Change:
two inputs from the same HMS map as `hms_prev` (so no new availability question), the
max density 0-3 at points upwind of the monitor along the HRRR 10 m wind at issue time
(`wind_now_u10`, `wind_now_v10`, already an input): `hms_up_near` at 50 and 100 km,
`hms_up_far` at 200 and 300 km, each on three rays (straight upwind and 30 degrees to
either side); missing when the map is missing or the wind is not known. Expected: lower
RMSE at leads 1-2, mostly on smoke days, little change at lead 0 (today's readings
already show what has arrived). Risk: the 10 m wind at one hour is a rough guide to
where smoke aloft comes from over the next 1-2 days, and the earlier input tries moved
by 0.1-0.3 µg/m³ with the sign flipping between folds.

Fixed before any run: one variant only, these two inputs. Tables `train_upwind`,
`calibrate_upwind` (dev) and `train_y2021_upwind`, `calibrate_y2022_upwind` (inner
fold), built with `--hms-upwind` and otherwise the same arguments as the provided
tables; they must equal the provided tables in every other column, row for row. Runs
`b16_upwind`, `inner_b16_upwind` against `base_20261201`, `inner_base_20261201` (today's
code, provided tables), all with `--no-gbm --no-ablation`. The hidden-monitor runs
(`b16_upwind_holdout` against `base_20261201_holdout`, `--holdout-sites 0.2 --no-gbm
--no-ablation`) only if the primary test passes on both folds. Same acceptance rule as at
the top.

Checks. `base_20261201` and `inner_base_20261201` reproduce `base_20261130` and
`inner_base_20261130` exactly (every SmokeCast column, all 32,725 rows). The four new
tables equal the provided ones in every existing column and row; only `hms_up_near` and
`hms_up_far` are added, missing on 0.65% of rows. Upwind smoke (near ring) is present on
44% of training rows (HMS smoke at the site: 40%). On training rows with no smoke at the
site yesterday, the next-day mean PM2.5 rises with upwind density (6.3 / 7.9 / 9.3 / 12.6
µg/m³ for near-ring density 0-3), but only about 4,400 of those 77,000 rows have upwind
smoke, and over all rows the new inputs track the target about as `hms_prev` does
(Spearman with the day-1 mean 0.35 near, 0.34 far, 0.34 `hms_prev`). Variant runs on
code 603589d (kept on branch `conrad/b16-upwind-smoke-code`).

Result, dev (`b16_upwind` vs. `base_20261201`) and inner fold (`inner_b16_upwind` vs.
`inner_base_20261201`); RMSE new - current with the 95% day-bootstrap interval:

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.356 | (-0.17, +0.17) | 4.040 -> 4.280 | (+0.03, +0.44) |
| 1 | 7.776 -> 7.842 | (-0.06, +0.17) | 6.463 -> 6.604 | (-0.05, +0.37) |
| 2 | 9.721 -> 9.845 | (-0.25, +0.58) | 8.034 -> 8.273 | (+0.08, +0.42) |
| 3 | 11.584 -> 11.480 | (-0.33, +0.02) | 10.439 -> 10.948 | (+0.29, +0.78) |

Smoke-day RMSE (HMS smoke over the site yesterday), dev: 6.33 / 11.04 / 13.83 / 16.71 ->
6.31 / 11.15 / 14.03 / 16.56; inner: 6.14 / 9.82 / 11.62 / 16.16 -> 6.57 / 10.08 / 12.17 /
17.04. USG CSI, dev: 0.656 / 0.535 / 0.435 / 0.287 -> 0.670 / 0.522 / 0.447 / 0.301; inner:
0.673 / 0.459 / 0.230 / 0.120 -> 0.664 / 0.456 / 0.230 / 0.120. 90% coverage 0.89-0.91 in
all four runs.

The hypothesis is not supported. On dev no lead changes significantly and days 1-2 move
the wrong way; on the 2022 inner fold the model is worse at days 0, 2 and 3 with
intervals above 0 and worse on smoke days at every lead. Upwind smoke on yesterday's map
is mostly smoke that the neighboring monitors, HRRR and AQM already carry, and the few
rows where it is new (smoke upwind, none at the site) are not enough for the network to
learn from in two seasons. Not merged. Hidden-monitor run not made because the primary
test failed.
ACCEPTANCE: FAIL b16_upwind, inner_b16_upwind: no lead better on dev; inner fold worse at leads 0, 2 and 3 with the interval above 0.

B-16 stays open. Four new-input tries (fire growth, partial forecast days, smoke-cover
history, upwind smoke) now agree: smoke information from observations the model already
draws on, reshaped as new inputs, does not help with two training seasons. The only
input that has helped on both folds is an independent forecast (CAMS, B-15, day 3 only).

## 2026-12-03 B-16: drop the fire inputs (`backtest --drop frp_,fire_dist`)

Task B-16, the "drop fire inputs to simplify" option, tested under the acceptance rule
for the first time. The only evidence so far is the 2026-11-01 ablation (3 seeds, dev
fold only, no intervals, code before the 6x smoke weight and the Nov 4-27 fixes):
removing fires gave RMSE 4.64 / 8.19 / 9.85 / 11.52 (+4 / +4 / +1 / +2%). Option A of
the D-4 freeze checklist quotes that 1-4% as the upper bound on the fire-timing
question (detections used up to issue time with no posting delay), so the number also
matters for D-4.

Change: SmokeCast without its five fire inputs (`frp_50`, `frp_100`, `frp_250`,
`frp_upwind_250`, `fire_dist_km`; `--drop frp_,fire_dist`, the same prefixes as
`scripts/run_ablations.sh`). No code or table change. Hypothesis: on today's code (5
seeds, smoke weight 6, HRRR-Smoke and AQM already built on the same satellite fire
detections, HMS plume map and neighbors as inputs) the fire inputs add little. Expected:
every lead within about 2% of the current model with intervals crossing 0 at leads 1-2,
perhaps slightly worse at lead 0. An improvement is possible only if the five noisy
inputs overfit two training seasons. If no lead is better, the rule says FAIL and
nothing is merged; the numbers still give the team a current, two-fold bound for D-4
item 1.

Fixed before any run: baselines `base_20261203`, `inner_base_20261203` (today's code,
provided tables `train`/`calibrate` and `train_y2021`/`calibrate_y2022`), new runs
`b16_nofire`, `inner_b16_nofire` on the same tables, all with `--no-gbm --no-ablation`.
Because the D-4 bound also concerns places without a sensor, the hidden-monitor pair
(`base_20261203_holdout`, `b16_nofire_holdout`, `--holdout-sites 0.2 --no-gbm
--no-ablation`) runs whatever the primary test shows. One variant only. Same
acceptance rule as at the top.

Checks. `base_20261203` and `inner_base_20261203` reproduce `base_20261201` and
`inner_base_20261201` exactly (every SmokeCast column, all 32,725 rows). The log of
every `b16_nofire` run says `ablation: dropped input groups ['frp_', 'fire_dist']`. The
hidden-monitor rows were rebuilt from the saved `node_ids` with the backtest's own draw
(seed 1234, 85 of 425 monitors); their RMSE equals the run's `unseen_sites` row exactly
(6.993 / 8.528 / 10.048 / 11.522, the same as `dev_holdout_prepfix` on 2026-11-27). Runs
on code d769357.

Result (RMSE current -> without fire inputs; 95% day-bootstrap interval of new - current;
hidden monitors: paired on the 85 hidden monitors only):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval | Hidden RMSE | Hidden interval |
|---|---|---|---|---|---|---|
| 0 | 4.362 -> 4.410 | (-0.10, +0.24) | 4.040 -> 4.300 | (-0.01, +0.50) | 6.993 -> 7.113 | (+0.01, +0.21) |
| 1 | 7.776 -> 8.020 | (-0.27, +0.80) | 6.463 -> 6.691 | (+0.04, +0.40) | 8.528 -> 8.748 | (-0.06, +0.50) |
| 2 | 9.721 -> 9.868 | (-0.21, +0.61) | 8.034 -> 8.075 | (-0.09, +0.18) | 10.048 -> 10.267 | (-0.09, +0.47) |
| 3 | 11.584 -> 11.669 | (-0.31, +0.48) | 10.439 -> 10.636 | (+0.03, +0.37) | 11.522 -> 11.520 | (-0.33, +0.32) |

Smoke-day RMSE, dev: 6.33 / 11.04 / 13.83 / 16.71 -> 6.38 / 11.39 / 14.05 / 16.88; inner:
6.14 / 9.82 / 11.62 / 16.16 -> 6.51 / 10.19 / 11.72 / 16.51. USG CSI, dev: 0.656 /
0.535 / 0.435 / 0.287 -> 0.665 / 0.500 / 0.444 / 0.276; inner: 0.673 / 0.459 / 0.230 /
0.120 -> 0.691 / 0.419 / 0.243 / 0.120. 90% coverage 0.89-0.91 in the four dev and inner
runs; at hidden monitors 0.88-0.92 with and without fires.

The hypothesis is half right. The fire inputs are small, as expected, but they are not
removable: without them RMSE is higher at 11 of the 12 lead-fold cells (hidden monitors
at day 3 unchanged), by 0.7-3% on dev, 0.5-6% on the inner fold and 0-3% at hidden
monitors, and the inner fold (days 1 and 3) and hidden monitors (day 0) are worse with
intervals above 0. Day-1 USG CSI drops on both folds (0.535 -> 0.500, 0.459 -> 0.419).
This agrees in sign and size with the 2026-11-01 ablation (+1-4%) on today's code,
with intervals, on two folds. No model change; the fire inputs stay.
ACCEPTANCE: FAIL b16_nofire, inner_b16_nofire, b16_nofire_holdout: no lead better; inner leads 1 and 3 and hidden lead 0 worse with the interval above 0.

For D-4 item 1 (fire detections used up to issue time with no posting delay): removing
every fire input costs at most about 3% on dev, 6% on the inner fold and 3% at hidden
monitors, so whatever the backtest gains from seeing detections a little early is
smaller than that. The freeze checklist's option A sentence now quotes these numbers
instead of the 2026-11-01 ablation. Measured with the 2026-11-30 three-hour-delay runs
(recorded above), the timing effect itself moved RMSE by
up to about 0.3 µg/m³ either way (day 3: dev 11.58 -> 11.35, inner
10.44 -> 10.71).

## 2026-12-04 B-15: CAMS inputs for a separate day 2-3 network (`--train-leads 2,3` on the CAMS tables)

Task B-15. The open question left by the 2026-11-28 CAMS record ("Not tried, for the team
to weigh"). Two earlier results are combined here. CAMS (ECMWF's independent forecast,
which runs to 4 days) is the only new input that improved day 3 on both folds, and on the
2022 inner fold it also improved day 2 (8.03 -> 7.68, interval below 0); but in the shared
network it moved the 2023 dev days 0-2 the wrong way. The separate day 2-3 network of
2026-11-27 (`--train-leads 2,3`) keeps days 0-1 exactly as now, by construction.

Hypothesis: giving the CAMS inputs only to a network trained for days 2-3 keeps the CAMS
gain at days 2-3 while days 0-1 cannot drift. Expected: day 3 better on both folds (as in
both CAMS variants), day 2 better on the inner fold and about unchanged on dev; days 0-1
identical. Honest prior: the primary test needs dev lead 1 or 2 better with its interval
below 0, and neither CAMS in the shared network (dev lead 2 +0.23) nor the separate network
alone (dev lead 2 +0.13) moved dev day 2 the right way, so a pass is unlikely; the run is
still worth making because it answers the question the team was asked to weigh.

Fixed before any run (one variant only):

- Code: today's main plus the `--train-leads` option from branch `conrad/b15-late-net`
  (cdb22ea, unchanged) and `cams_` added to the log-scaled input prefixes, as on branch
  `conrad/b15-cams` (5a2a739). Neither changes a run that uses the provided tables
  without `--train-leads`.
- Tables: the CAMS tables built on 2026-11-28 with `build-table --cams` (code 5a2a739):
  `train_cams`, `calibrate_cams` (dev) and `train_y2021_cams`, `calibrate_y2022_cams`
  (inner fold). They equal the provided tables in every column except the 8 CAMS inputs
  (checked on 2026-11-28; the row and column check is repeated today).
- Baselines `base_20261204`, `inner_base_20261204` (today's code, provided tables); they
  must reproduce `base_20261203` and `inner_base_20261203` exactly.
- Variant runs `b15_latecams`, `inner_b15_latecams`: `--train-leads 2,3` on the CAMS
  tables, all 8 CAMS inputs. All runs `--no-gbm --no-ablation`, seeds 0-4.
- Combined forecast: leads 0-1 from the baseline, leads 2-3 from the variant run, as in
  the 2026-11-27 record (conformal offsets, warning cut-offs and probabilities are all
  fitted per lead, so this equals one run that trains both networks).
- Hidden-monitor runs (`base_20261204_holdout`, `b15_latecams_holdout`, `--holdout-sites
  0.2 --no-gbm --no-ablation`, the latter with `--train-leads 2,3`) only if the primary
  test passes on both folds. Same acceptance rule as at the top.

Checks. `base_20261204` and `inner_base_20261204` reproduce `base_20261203` and
`inner_base_20261203` exactly (every SmokeCast column, all 32,725 rows). The four CAMS
tables equal the provided ones in every other column and row; the 8 CAMS inputs have no
missing values. Both variant runs (code dfa00b2) log `loss and early stopping use leads
[2, 3] only` and 73 inputs (65 + 8). Leads 0-1 of the combined forecast are the baseline's,
so their difference is exactly 0 and their coverage, CSI and smoke-day RMSE are unchanged.

Result (combined forecast vs. current; RMSE new - current with the 95% day-bootstrap
interval, 1000 resamples; leads 0-1 identical):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 2 | 9.721 -> 9.702 | (-0.34, +0.33) | 8.034 -> 7.891 | (-0.34, +0.05) |
| 3 | 11.584 -> 11.023 | (-1.09, +0.16) | 10.439 -> 9.710 | (-1.11, -0.34) |

Smoke-day RMSE (HMS smoke over the site yesterday), dev 13.83 / 16.71 -> 13.78 / 15.79,
inner 11.62 / 16.16 -> 11.35 / 15.02 at leads 2 / 3. USG CSI of the point forecast's
category (`smokecast` row of `metrics.csv`), dev 0.435 / 0.287 -> 0.457 / 0.325, inner
0.230 / 0.120 -> 0.260 / 0.147. 90% coverage at leads 2-3: dev 0.901 / 0.909 -> 0.894 /
0.902, inner 0.896 / 0.893 -> 0.902 / 0.897.

The hypothesis held in direction but the primary test fails. This is the best CAMS
result so far and the first B-15 try that moves day 2 the right way on both folds
with days 0-1 untouched, but neither day-2 interval lies below 0 (dev -0.02, inner -0.14).
Day 3 improves by 5% (dev) and 7% (inner), with the inner interval below 0, and smoke-day
RMSE and CSI improve at days 2-3 on both folds. Compared with CAMS in the shared network
(dev lead 2 9.95, lead 3 11.19), isolating it removes the dev day 0-2 harm and gives a
larger day 3 gain. Not merged. Hidden-monitor runs not made (primary test failed, as fixed
above). The run code is kept on branch `conrad/b15-late-cams-code` (dfa00b2).
ACCEPTANCE: FAIL b15_latecams, inner_b15_latecams: no lead 1-2 better with its interval below 0 (lead 2 -0.02 and -0.14, intervals straddle 0).

For the team (a decision, not made here): under the pre-registered rule this cannot
enter the frozen model. If the team values a day-3 gain that repeats on both folds, this
is the strongest candidate on record, but adopting it would need (1) a protocol decision
before Dec 17 that a day-3 gain counts, (2) the CAMS download and `build-table --cams`
merged, also for the live forecast, and (3) a check of CAMS upgrades between the training
and test seasons (not checked here), the same risk as the AQM v7 change.

## 2026-12-05 B-15: a memory of the past 3 days (`backtest --history 4`)

Task B-15. The `--history` option has been in the code since 2026-11-08 (B-18 in
`scripts/run_scale_suite.sh`: each sensor first reads its inputs of the last K days
with a small recurrent layer, a GRU, before message passing; masked and hidden sensors
have their past readings hidden too). It was never scored under the acceptance rule
and no result is written down anywhere, so this is its first recorded test.

Hypothesis: today the network sees one day of inputs. The day 2-3 misses are where the
forecast needs to know whether smoke is building or clearing: three days of rising
readings, AQM running high all week, or fires growing. Earlier tries added that kind of
information as hand-made summaries (FRP growth, HMS cover 2-3 days back) and failed; a
memory lets the network learn its own summary of the same past inputs. Expected: lower
RMSE at leads 2-3 (perhaps 1), mostly on smoke days; little change at lead 0. Honest
prior: the hand-made versions did not repeat on the 2022 fold, so a pass is unlikely,
but the option is already built and costs nothing to answer.

Fixed before any run (one variant only, K = 4, the value in the scale suite):

- Code: today's main (no model code changes; the run only adds `--history 4`). Past
  days are inputs only, never targets, and come from both loaded seasons; the first
  days of each season have no past days and see them as missing.
- Tables: the provided ones (`train`, `calibrate` for dev; `train_y2021`,
  `calibrate_y2022` for the inner fold).
- Baselines `base_20261205`, `inner_base_20261205` (today's code); they must reproduce
  `base_20261204` and `inner_base_20261204` exactly.
- Variant runs `b15_hist4`, `inner_b15_hist4`. All runs `--no-gbm --no-ablation`,
  seeds 0-4, all other settings default.
- Hidden-monitor pair (`base_20261205_holdout`, `b15_hist4_holdout`, `--holdout-sites
  0.2 --no-gbm --no-ablation`) only if the primary test passes on both folds. Same
  acceptance rule as at the top.

Checks. `base_20261205` and `inner_base_20261205` reproduce `base_20261204` and
`inner_base_20261204` exactly (every SmokeCast column, all 32,725 rows). All four runs
used code ceba194 (today's main plus the `test_run_settings` import fix; the
pre-registration commit after it changed only docs). Both variant runs log `history: each
sensor reads its last 4 days of inputs` and the same 65 inputs as the baseline.

Result (RMSE current -> new, 95% day-bootstrap interval of new - current, 1000 resamples):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.395 | (-0.11, +0.20) | 4.040 -> 4.448 | (+0.10, +0.69) |
| 1 | 7.776 -> 8.209 | (-0.15, +1.20) | 6.463 -> 6.712 | (+0.07, +0.42) |
| 2 | 9.721 -> 10.036 | (-0.39, +0.96) | 8.034 -> 8.088 | (-0.17, +0.30) |
| 3 | 11.584 -> 11.857 | (-0.39, +0.86) | 10.439 -> 10.388 | (-0.28, +0.18) |

Smoke-day RMSE (HMS smoke over the site yesterday): dev 6.33 / 11.04 / 13.83 / 16.71 ->
6.37 / 11.77 / 14.38 / 17.22; inner 6.14 / 9.82 / 11.62 / 16.16 -> 6.87 / 10.23 / 11.69
/ 16.07. USG CSI: dev 0.656 / 0.535 / 0.435 / 0.287 -> 0.695 / 0.527 / 0.364 / 0.252;
inner 0.673 / 0.459 / 0.230 / 0.120 -> 0.681 / 0.440 / 0.220 / 0.113. 90% coverage
0.89-0.91 in all four runs.

The hypothesis is not supported. The memory makes dev worse at every lead (intervals
straddle 0) and the 2022 inner fold worse at days 0 and 1 with intervals above 0; only
inner day 3 moves the right way, by 0.05, well inside its interval. Day-2 warnings get
worse on dev (CSI 0.435 -> 0.364). The same pattern as the hand-made past-day inputs
(FRP growth, HMS cover history): the information about the last few days is already in
today's inputs (yesterday's mean, the morning readings, NOAA's runs), and the extra
recurrent layer mostly adds variance on two training seasons. Hidden-monitor runs not
made (primary test failed, as fixed above). No code to keep: `--history` stays in main
at its default of 1, unchanged.
ACCEPTANCE: FAIL b15_hist4, inner_b15_hist4: no lead better; inner leads 0-1 worse with intervals above 0.

## 2026-12-06 Records of 2026-11-30 to 2026-12-04 added to main (no new runs)

The four records dated 2026-11-30 (D-4 fire posting delay), 2026-12-01 (B-16 upwind
smoke), 2026-12-03 (B-16 without fire inputs) and 2026-12-04 (B-15 CAMS for a separate
day 2-3 network) were written and committed on their own branches (`conrad/d4-fire-lag`,
`conrad/b16-upwind-smoke`, `conrad/b16-drop-fires`, `conrad/b15-late-cams`) but never
reached main, so main's record skipped from 2026-11-28 to 2026-12-05. They are copied
here unchanged, in date order, except that the 2026-12-03 record now points to the
2026-11-30 record above instead of to its branch. The freeze checklist gets both of
their edits (option A quotes the 2026-12-03 numbers; option B gives the measured cost and
effect of the 3-hour delay). No model code comes with them; the code for each try stays
on the branch its record names.

Check, made today from the saved run outputs in the development worktree (no run
repeated): every RMSE, smoke-day RMSE, USG CSI and coverage number in the four tables
equals the run's `metrics.csv`, and the hidden-monitor numbers equal its `unseen_sites`
rows. The day-bootstrap intervals were recomputed with `scripts/compare_runs.py` for
`firelag3`, `inner_firelag3` and `b15_latecams`; they agree with the recorded ones to
within 0.02 µg/m³ (a different bootstrap draw), and no interval changes side of 0.
ACCEPTANCE: not a model change (records of earlier runs; no code or configs changed).

## 2026-12-07 B-15: start day 3 from AQM's day 2 (`backtest --carry-aqm`)

Task B-15. The network predicts a correction to a base forecast (`Prep.base`): AQM's
daily mean where AQM has one, otherwise yesterday's observed mean. The 12z AQM run has
no full day 3, so the day-3 base is always yesterday's reading, a value 4 days older
than the target day. Under the 48-hour AQMv5 (to 2021-07-19) day 2 falls back the same
way. On the 2021-22 training table only (no dev rows looked at), AQM's day-2 mean is a
better day-3 guess than yesterday's mean (RMSE 15.0 vs. 17.1 µg/m³, log1p RMSE 0.635
vs. 0.685; on days that turned out at or above 35.5 it reaches a median 38% of the
observed value vs. 34%), and AQM's day-1 mean is a better day-2 guess than yesterday's
(13.6 vs. 16.3).

Hypothesis: the network sees `aqm_mean_L2` as an input already, but a correction that
must undo a 4-day-old starting point is harder to learn than a small one, and masked
and hidden monitors (whose base comes from neighbors) start from the same stale value.
Starting a lead without AQM from AQM's previous day (one day only, never carried twice;
the neighbor base for unsensed places follows the same rule) should lower day-3 RMSE
and raise day-3 peak capture. Expected: lead 3 better, lead 2 slightly (shared network,
and 2021 v5 training rows), leads 0-1 about unchanged. Honest prior: under the rule
the primary test needs lead 1 or 2, so this probably fails the rule even if day 3
improves, like the 2026-12-04 CAMS try.

Fixed before any run (one variant only):

- Code: today's main plus the opt-in `--carry-aqm` (default off; at the default
  `Prep.base` and `neighbor_base` give the same values as before, tested in
  `tests/test_carry_aqm.py`). Committed with this pre-registration as 86da54a on
  branch `conrad/b15-carry-aqm-code`, before any run.
- Tables: the provided ones (`train`, `calibrate` dev; `train_y2021`, `calibrate_y2022`
  inner fold).
- Baselines `base_20261207`, `inner_base_20261207` (today's code, flag off); they must
  reproduce `base_20261205` and `inner_base_20261205` exactly.
- Variant runs `b15_carry`, `inner_b15_carry`. All runs `--no-gbm --no-ablation`, seeds
  0-4, all other settings default.
- Hidden-monitor pair (`base_20261207_holdout`, `b15_carry_holdout`, `--holdout-sites
  0.2 --no-gbm --no-ablation`) only if the primary test passes on both folds. Same
  acceptance rule as at the top.

Checks. All four runs used code 86da54a (clean). `base_20261207` and
`inner_base_20261207` reproduce `base_20261205` and `inner_base_20261205` exactly (all
20 SmokeCast columns, all 32,725 rows). Both variant runs log the `--carry-aqm` base
rule and the same 65 inputs as the baseline.

Result (RMSE current -> new, 95% day-bootstrap interval of new - current, 1000
resamples, `scripts/compare_runs.py`):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.418 | (-0.08, +0.23) | 4.040 -> 4.212 | (-0.04, +0.34) |
| 1 | 7.776 -> 7.988 | (-0.09, +0.53) | 6.463 -> 6.464 | (-0.07, +0.09) |
| 2 | 9.721 -> 9.863 | (+0.003, +0.27) | 8.034 -> 7.924 | (-0.23, -0.0004) |
| 3 | 11.584 -> 11.552 | (-0.28, +0.20) | 10.439 -> 10.185 | (-0.47, -0.05) |

Smoke-day RMSE (HMS smoke over the site yesterday): dev 6.33 / 11.04 / 13.83 / 16.71 ->
6.40 / 11.31 / 14.03 / 16.71; inner 6.14 / 9.82 / 11.62 / 16.16 -> 6.45 / 9.82 / 11.45 /
15.54. USG CSI: dev 0.656 / 0.535 / 0.435 / 0.287 -> 0.668 / 0.507 / 0.435 / 0.301;
inner 0.673 / 0.459 / 0.230 / 0.120 -> 0.673 / 0.450 / 0.247 / 0.129. Peak capture
(median forecast / observed on days at or above 35.5), day 3: dev 0.29 -> 0.30, inner
0.24 -> 0.24. 90% coverage 0.89-0.91 in all four runs.

The hypothesis is not supported on the development weeks. On the 2022 inner fold it
works as expected (day 2 better by 1%, interval just below 0; day 3 better by 2.4%,
interval below 0; smoke-day RMSE and day 2-3 CSI better), but on the 2023 dev weeks day
3 barely moves (-0.03, interval straddles 0) and day 2 is worse with its interval
entirely above 0, so the rule fails twice. Days 0-1 also move on both folds although
their base is unchanged, because all leads share one network. The training-table
diagnostic (AQM day 2 beats yesterday's mean as a day-3 guess) does not carry over: the
network already reads `aqm_mean_L2`, so moving the starting point mostly changes what
it must learn, not what it knows. This is the second B-15 try (after CAMS for days 2-3,
2026-12-04) that helps day 3 on one fold only. Hidden-monitor runs not made (primary
test failed, as fixed above). The code stays on branch `conrad/b15-carry-aqm-code`; main
is unchanged.
ACCEPTANCE: FAIL b15_carry, inner_b15_carry: no dev lead 1-2 better; dev lead 2 worse with its interval above 0 (+0.003, +0.27).

## 2026-12-08 B-15: each lead keeps its own best epoch (`backtest --lead-stop`)

Record only. The code and its tests (`tests/test_lead_stop.py`) are on branch
`conrad/b15-lead-stop-code` (8c44923 for V1, 3dda528 for V2), each committed with its
pre-registration before the runs; main has none of it.

Task B-15. One network forecasts all four leads, and training keeps the weights of the
single epoch with the lowest validation loss summed over all leads (even ISO weeks of
the calibration season, patience 30). Days 0-1 have the most rows that are easy to fit
(AQM and HRRR are inputs) and dominate that sum, so the chosen epoch is the one that
suits them; days 2-3 may be best at an earlier epoch (less fitted to the two training
seasons) or a later one. Earlier tries that changed the network or the loss moved every
lead because the whole training run changed; the separate day 2-3 network (2026-11-27)
had its own stopping epoch but also its own weights and training noise.

Hypothesis: with the training steps unchanged, letting each lead take the weights of the
epoch where its own validation loss is lowest lowers day 2 RMSE (and perhaps day 3)
without touching what the model learns. Because the seed, batches and schedule stay the
same, the runs differ only in which saved weights forecast each lead, so the comparison
has no retraining noise and small real changes can show. Expected: at most a few
percent at days 2-3, days 0-1 about unchanged. Honest prior: the per-lead validation
loss on one season is noisy, and choosing four epochs on it may only fit that noise, in
which case dev and the inner fold will disagree.

Fixed before any run (one variant only):

- Code: today's main plus the opt-in `--lead-stop` (default off). Per lead, the
  validation loss uses the training loss's weighting (smoke days 6x). Training continues
  until no lead has improved for 30 epochs (the same patience), so the lead whose best
  epoch is latest sets the length. The training steps are the default ones
  (`tests/test_lead_stop.py` checks the batch losses are identical and that each lead is
  forecast from its own weights). Not exported: with the flag the run is scored but
  writes no model files for maps or live use; a PASS would need export support before
  any merge.
- Tables: the provided ones (`train`, `calibrate` dev; `train_y2021`, `calibrate_y2022`
  inner fold).
- Baselines `base_20261208`, `inner_base_20261208` (today's code, flag off); they must
  reproduce `base_20261207` and `inner_base_20261207` exactly.
- Variant runs `b15_leadstop`, `inner_b15_leadstop`. All runs `--no-gbm --no-ablation`,
  seeds 0-4, all other settings default.
- Hidden-monitor pair (`base_20261208_holdout`, `b15_leadstop_holdout`,
  `--holdout-sites 0.2 --no-gbm --no-ablation`) only if the primary test passes on both
  folds. Same acceptance rule as at the top.

Checks. All four runs used code 8c44923 (clean). `base_20261208` and
`inner_base_20261208` (run on b2f0708, today's main) reproduce `base_20261207` and
`inner_base_20261207` exactly (all 20 SmokeCast columns, all 32,725 rows), and a third
run on 8c44923 with the flag off (`base_20261208_code`) reproduces `base_20261208`
exactly, so moving the training loop into a helper changed nothing. Best epoch by lead
(leads 0-3) in the five dev members: [62, 23, 23, 36], [55, 42, 27, 28], [43, 43, 16,
16], [99, 64, 8, 19], [46, 32, 13, 31]; inner fold: [61, 11, 3, 14], [41, 11, 11, 11],
[72, 19, 19, 24], [67, 6, 7, 11], [52, 6, 14, 8]. The baseline's single stopping epoch
(the stop minus the patience of 30) was 31-55 on dev and 5-19 on the inner fold, so days
2-3 do prefer earlier weights than day 0, as guessed.

Result (RMSE current -> new, 95% day-bootstrap interval of new - current, 1000
resamples, `scripts/compare_runs.py`):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.404 | (-0.06, +0.18) | 4.040 -> 3.951 | (-0.27, +0.07) |
| 1 | 7.776 -> 7.725 | (-0.17, +0.07) | 6.463 -> 6.533 | (-0.01, +0.16) |
| 2 | 9.721 -> 9.617 | (-0.31, +0.08) | 8.034 -> 7.862 | (-0.28, -0.08) |
| 3 | 11.584 -> 11.515 | (-0.40, +0.39) | 10.439 -> 10.626 | (+0.08, +0.30) |

Smoke-day RMSE (HMS smoke over the site yesterday): dev 6.33 / 11.04 / 13.83 / 16.71 ->
6.41 / 10.96 / 13.66 / 16.63; inner 6.14 / 9.82 / 11.62 / 16.16 -> 6.12 / 9.93 / 11.34
/ 16.47. USG CSI: dev 0.656 / 0.535 / 0.435 / 0.287 -> 0.663 / 0.541 / 0.428 / 0.314;
inner 0.673 / 0.459 / 0.230 / 0.120 -> 0.652 / 0.459 / 0.255 / 0.121. 90% coverage
0.89-0.91 in all four runs.

The hypothesis is partly supported and fails the rule. Day 2 improves on both folds
(dev -1.1%, interval straddles 0; inner -2.1%, interval below 0), the first B-15 try
with day 2 better on both folds. But no dev lead 1-2 interval lies below 0, and inner
day 3 is worse with its interval above 0 (inner day 3 chose epochs 8-24 on a noisy
per-lead loss). Days 0-1 move in opposite directions on the two folds. Hidden-monitor
runs not made (primary test failed, as fixed above). The code stays on branch
`conrad/b15-lead-stop-code`; main is unchanged.
ACCEPTANCE: FAIL b15_leadstop, inner_b15_leadstop: no dev lead 1-2 interval below 0 (lead 2 -0.31 to +0.08); inner lead 3 worse with its interval above 0 (+0.08, +0.30).

### V2, written after seeing V1 and before running it: pooled stopping epochs (`--lead-groups "0,1;2,3"`)

V1 found that days 2-3 prefer earlier weights, and day 2 improved on both folds, but
each lead chose its epoch on its own validation loss, and inner day 3 (epochs 8-24)
got worse. One season of validation rows per lead is a noisy basis for a choice.
Hypothesis: choosing one epoch for days 0-1 on their pooled validation loss and one for
days 2-3 on theirs keeps the day 2-3 gain from earlier weights while halving the number
of choices and pooling the rows each choice rests on, so inner day 3 should no longer
get worse and days 0-1 should stay close to the current single epoch. Caveat written
now: this variant was designed after seeing V1's numbers on both folds, so a pass is
weaker evidence than a first try and the final test is the only clean check.

Fixed before any run (one variant only): code = V1's code plus `--lead-groups` (pooled
validation loss = summed loss over the group's targets divided by their count; the
training steps are unchanged), committed with this text before the run. Runs
`b15_leadgrp`, `inner_b15_leadgrp` against the same baselines `base_20261208`,
`inner_base_20261208`; all `--no-gbm --no-ablation`, seeds 0-4. Hidden-monitor pair
(`base_20261208_holdout`, `b15_leadgrp_holdout`) only if the primary test passes on
both folds. Same acceptance rule.

Checks. Both runs used code 3dda528 (clean) and log one epoch per group. Best epoch by
lead in the five dev members: [43, 43, 36, 36], [44, 44, 27, 27], [43, 43, 16, 16],
[64, 64, 13, 13], [32, 32, 13, 13]; inner fold: [32, 32, 7, 7], [11, 11, 11, 11], [19,
19, 12, 12], [29, 29, 11, 11], [52, 52, 8, 8].

Result (RMSE current -> new, 95% day-bootstrap interval of new - current, 1000
resamples, `scripts/compare_runs.py`; same baselines as V1):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.500 | (-0.05, +0.31) | 4.040 -> 3.915 | (-0.27, +0.02) |
| 1 | 7.776 -> 7.823 | (-0.07, +0.17) | 6.463 -> 6.674 | (-0.01, +0.51) |
| 2 | 9.721 -> 9.708 | (-0.10, +0.08) | 8.034 -> 8.060 | (-0.08, +0.14) |
| 3 | 11.584 -> 11.487 | (-0.34, +0.24) | 10.439 -> 10.875 | (+0.25, +0.67) |

Smoke-day RMSE: dev 6.33 / 11.04 / 13.83 / 16.71 -> 6.55 / 11.12 / 13.82 / 16.60; inner
6.14 / 9.82 / 11.62 / 16.16 -> 6.02 / 10.15 / 11.64 / 16.85. USG CSI: dev 0.668 / 0.533
/ 0.437 / 0.299; inner 0.671 / 0.413 / 0.235 / 0.117 (baselines as in V1). 90% coverage
0.89-0.91 in both runs.

The V2 hypothesis is not supported: pooling made things worse, not better. Day 2 loses
V1's gain on both folds, inner day 3 is worse by 4% with its interval above 0 (the
pooled day 2-3 epoch, 7-12, is earlier still), and inner day 1 is worse by 3%. What the
two versions show together: the validation weeks of one season do not choose a better
epoch for days 2-3 than the shared one in a way that holds on the other fold; the day-2
gain of V1 was within the noise of that choice. Hidden-monitor runs not made. Lead stop
is closed for B-15; the code stays on branch `conrad/b15-lead-stop-code`, main is
unchanged.
ACCEPTANCE: FAIL b15_leadgrp, inner_b15_leadgrp: no lead better on dev; inner lead 3 worse with its interval above 0 (+0.25, +0.67).

## 2026-12-09 B-16: long-range message edges (`backtest --far-sectors 8`)

Record only. The code and its tests (`tests/test_far_edges.py`) are on branch
`conrad/b16-far-edges-code` (b2a1bfd), committed with the text below as its
pre-registration before any run; main has none of it.

Task B-16 (smoke-transport information HRRR lacks).

What the graph can see today. Each monitor listens to its 10 nearest monitors within
300 km. Measured on the 425 West monitors of the training table: the farthest of those
10 neighbors is a median 72 km away (10th-90th percentile 35-123 km), so after the two
message-passing layers a monitor hears from about 150 km at most. Smoke moves 300-800 km
in a day at common transport winds, so the readings, NOAA forecasts and fire inputs of
the monitors that smoke will cross on its way to a site in 2-3 days are mostly outside
what the network can see. Earlier B-16 tries added hand-made upwind features (HMS smoke
50-300 km upwind, 2026-12-01; fire inputs within 250 km); none let the network read
the full input vector of a distant monitor, with the wind on that edge.

Change (opt-in, default off, so the default run is unchanged): `--far-sectors 8` adds,
for each monitor, one extra incoming edge from the nearest monitor in each of 8 compass
sectors (45 degrees each) between 250 and 800 km away, skipping pairs already linked.
On the West monitors this adds 2,354 edges to the 4,250 near ones (3-8 per monitor,
median 6; far-edge distance median 266 km, 10th-90th percentile 252-379 km), so two
layers reach about 500 km. Edge features use the existing formula (distance over
300 km, log distance, bearing) and the existing wind terms, so attention can tell far
from near edges and upwind from downwind. Only message passing uses the far edges: the
neighbor-based base forecast (masked sensors, hidden monitors) and the trees keep the
near graph. With the flag the run is scored but writes no model export, because
inference builds the near graph only; a PASS would need export support before merging.
Tests: `tests/test_far_edges.py`.

Hypothesis: with distant monitors' inputs in view, days 2-3 improve (the lead-time
range where transport from 250-800 km matters), day 1 a little, day 0 about unchanged.
Expected size: a few percent at days 2-3 if any. Honest prior: modest. The upwind HMS
feature failed, AQM and CAMS already model transport, and more edges add attention
noise on two training seasons; dev and the inner fold have disagreed on most small
input changes in this record.

Fixed before any run (one variant only, no tuning of the band or sector count):

- Code: today's main plus `--far-sectors` (b2a1bfd).
- Tables: the provided ones (`train`, `calibrate` dev; `train_y2021`,
  `calibrate_y2022` inner fold).
- Baselines `base_20261209`, `inner_base_20261209` on b2a1bfd with the flag off;
  they must reproduce `base_20261208` and `inner_base_20261208` exactly.
- Variant runs `b16_far`, `inner_b16_far` with `--far-sectors 8`. All runs
  `--no-gbm --no-ablation`, seeds 0-4, every other setting default.
- Hidden-monitor pair (`base_20261209_holdout`, `b16_far_holdout`, `--holdout-sites 0.2
  --no-gbm --no-ablation`) only if the primary test passes on both folds.
- Same acceptance rule as at the top of this file; comparison with
  `scripts/compare_runs.py` (day-block bootstrap, 1000 resamples).

Checks. All four runs used code b2a1bfd (clean). `base_20261209` and
`inner_base_20261209` reproduce `base_20261208` and `inner_base_20261208` exactly (all
20 SmokeCast columns, all 32,725 rows), so the flag-off path is unchanged. The variant
logs show 2,354 far edges added (message graph 6,604 edges) and the model export skipped.

Result (RMSE current -> new, 95% day-bootstrap interval of new - current, 1000
resamples, `scripts/compare_runs.py`):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval |
|---|---|---|---|---|
| 0 | 4.362 -> 4.590 | (-0.03, +0.47) | 4.040 -> 4.030 | (-0.14, +0.09) |
| 1 | 7.776 -> 7.941 | (-0.09, +0.38) | 6.463 -> 6.525 | (-0.05, +0.19) |
| 2 | 9.721 -> 9.923 | (-0.40, +0.92) | 8.034 -> 8.127 | (-0.06, +0.25) |
| 3 | 11.584 -> 11.639 | (-0.48, +0.43) | 10.439 -> 10.737 | (-0.02, +0.58) |

Smoke-day RMSE (HMS smoke over the site yesterday): dev 6.33 / 11.04 / 13.83 / 16.71 ->
6.67 / 11.23 / 14.12 / 16.81; inner 6.14 / 9.82 / 11.62 / 16.16 -> 6.18 / 9.93 / 11.85
/ 16.69. USG CSI: dev 0.656 / 0.535 / 0.435 / 0.287 -> 0.689 / 0.519 / 0.423 / 0.277;
inner 0.673 / 0.459 / 0.230 / 0.120 -> 0.672 / 0.451 / 0.225 / 0.108. Median forecast as
a share of the observed value on site-days at or above 35.5 µg/m³, dev: 0.91 / 0.76 /
0.55 / 0.29 -> 0.89 / 0.75 / 0.51 / 0.27. 90% coverage 0.89-0.91 in all four runs.

The hypothesis is not supported. RMSE is higher at 7 of the 8 lead-fold cells (the
eighth, inner day 0, is 0.01 lower), with every interval straddling 0, and days 2-3,
where the far edges were meant to help, are among the worst (dev day 2 +2.1%, inner day
3 +2.9%). Peak capture at days 2-3 fell on dev instead of rising. Only dev day-0 USG
CSI improved. Reading: the distant monitors' inputs do not tell the network more about
smoke 2-3 days ahead than the NOAA forecasts and local readings it already has, and
the extra edges add attention noise on two training seasons, the same pattern as the
hand-made upwind features (2026-12-01). Hidden-monitor runs not made (primary test
failed, as fixed above). The code stays on branch `conrad/b16-far-edges-code`; main is
unchanged.
ACCEPTANCE: FAIL b16_far, inner_b16_far: no lead better with its interval below 0; worse at 7 of 8 lead-fold cells (dev day 2 +0.20, inner day 3 +0.30, intervals straddle 0).

## 2026-12-10 B-15 and B-16: how far the scores move when only the training seeds change

Measurement, not a model change: no code, configs or tables change.

Why. Every B-15 and B-16 try so far failed, and the folds often disagreed. Two records
hint that part of the movement is training noise rather than the change: 10 seeds
instead of 5 (2026-11-25, same model) made inner days 1-3 worse with intervals above 0,
and `--carry-aqm` (2026-12-07) moved dev day 2 with its interval above 0 although only
day 3's base forecast changed. The acceptance rule's interval resamples days of the
scoring season but keeps the trained models fixed, so it does not include the spread
between two trainings of the same model with different random seeds. This run measures
that spread directly.

Design, fixed before any run:

- Code: today's main (d0072ec), the provided tables (`train`, `calibrate` dev;
  `train_y2021`, `calibrate_y2022` inner fold), all runs `--no-gbm --no-ablation`,
  5 seeds, every other setting default.
- Baselines `base_20261210`, `inner_base_20261210` (seeds 0-4); they must reproduce
  `base_20261209` and `inner_base_20261209` exactly.
- Null runs, the same model with other seeds: `null_s5`, `inner_null_s5` (`--seed 5`,
  seeds 5-9) and `null_s10`, `inner_null_s10` (`--seed 10`, seeds 10-14).
- Compare with `scripts/compare_runs.py` (day-block bootstrap, 1000 resamples): each
  null run against the baseline, and `null_s10` against `null_s5`, on both folds.
  That is 3 pairs x 4 leads x 2 folds = 24 lead-fold cells of a change that does
  nothing.

Expectation. If the day bootstrap covered all the noise, about 1 in 20 cells would
have an interval clear of 0. Reading fixed in advance: if 3 or more of the 24 cells
have an interval clear of 0, or any pair would have passed or failed the acceptance
rule's primary test on its own, the rule's interval understates the uncertainty and
earlier one-fold "worse with interval above 0" results of a similar size may be seed
noise. The spread of the three ensembles' RMSE per lead is reported as the seed-noise
band to read earlier results against.

Checks. All runs used code d18b43f (main d0072ec plus the pre-registration text; no
code difference), clean. `inner_base_20261210` reproduces `inner_base_20261209` exactly
(all 20 SmokeCast columns). `base_20261210` does not reproduce `base_20261209`: the
provided dev tables `table_train` and `table_calibrate` were rewritten on 2026-12-09 at
19:30, after that run, and are now identical, frame for frame, to `table_train_firelag3`
and `table_calibrate_firelag3` (the 3-hour fire posting delay of 2026-11-30, option B of
the freeze checklist); the main clone's `configs/west_us.yaml` has an uncommitted
`fire_lag_hours: 3`. `base_20261210` is bit-identical to the 2026-11-30 run `firelag3`.
The committed config still says 0. So the dev numbers here are on the fire-lag-3 tables
and do not match the 4.36 / 7.78 / 9.72 / 11.58 of earlier records; the inner-fold
tables are unchanged. For a null comparison this does not matter, since every dev run
here uses the same tables. Added after seeing the pre-registered results (labelled as
such): two more seed sets, `null_s15` / `inner_null_s15` (seeds 15-19) and `null_s20`
/ `inner_null_s20` (seeds 20-24), to test whether seeds 0-4 are a lucky draw.

Result, pre-registered pairs (RMSE, 95% day-bootstrap interval of the difference, same
scoring rows as `scripts/compare_runs.py`; the `null_s5` dev intervals checked against
that script):

| Fold | Pair | Lead 0 | Lead 1 | Lead 2 | Lead 3 |
|---|---|---|---|---|---|
| dev | s5 vs s0 | 4.500 -> 4.481 (-0.13, +0.08) | 7.895 -> 7.944 (-0.19, +0.33) | 9.589 -> 9.813 (-0.03, +0.52) | 11.353 -> 11.554 (-0.005, +0.50) |
| dev | s10 vs s0 | 4.500 -> 4.481 (-0.11, +0.09) | 7.895 -> 8.096 (+0.03, +0.41) | 9.589 -> 9.867 (+0.05, +0.49) | 11.353 -> 11.605 (+0.07, +0.45) |
| dev | s10 vs s5 | 4.481 -> 4.481 (-0.10, +0.10) | 7.944 -> 8.096 (+0.02, +0.29) | 9.813 -> 9.867 (-0.11, +0.25) | 11.554 -> 11.605 (-0.17, +0.19) |
| inner | s5 vs s0 | 4.040 -> 4.331 (+0.02, +0.52) | 6.463 -> 6.866 (+0.10, +0.80) | 8.034 -> 8.429 (+0.19, +0.65) | 10.439 -> 11.118 (+0.37, +1.06) |
| inner | s10 vs s0 | 4.040 -> 4.107 (-0.04, +0.21) | 6.463 -> 6.611 (+0.003, +0.33) | 8.034 -> 8.398 (+0.12, +0.67) | 10.439 -> 10.716 (+0.09, +0.49) |
| inner | s10 vs s5 | 4.331 -> 4.107 (-0.48, +0.04) | 6.866 -> 6.611 (-0.50, -0.05) | 8.429 -> 8.398 (-0.14, +0.08) | 11.118 -> 10.716 (-0.65, -0.22) |

13 of the 24 cells have an interval clear of 0 (about 1 expected if the interval held
all the noise), and `s10 vs s5` on the inner fold would pass the primary test (lead 1
below 0, no lead above 0). By the reading fixed in advance, the rule's interval
understates the uncertainty.

All five seed sets (the two added ones included), RMSE per lead (lowest to highest,
spread as a share of the mean, standard deviation across the five ensembles):

| Lead | Dev | Inner |
|---|---|---|
| 0 | 4.48-4.60 (2.6%, sd 0.05) | 4.04-4.33 (6.9%, sd 0.13) |
| 1 | 7.90-8.10 (2.5%, sd 0.09) | 6.39-6.87 (7.3%, sd 0.19) |
| 2 | 9.59-9.87 (2.9%, sd 0.12) | 7.74-8.43 (8.5%, sd 0.32) |
| 3 | 11.35-11.62 (2.3%, sd 0.11) | 9.87-11.12 (11.9%, sd 0.48) |

Over all 10 pairs of the five seed sets (80 lead-fold cells), 34 intervals are clear of
0. Read with either set as "new", 9 of the 20 orderings would pass the primary test on
at least one fold, and one of them on both: seeds 0-4 as "new" against seeds 10-14 (dev
lead 1 (-0.41, -0.03) and lead 2 (-0.49, -0.05); inner lead 1 (-0.33, -0.003) and lead 2
(-0.67, -0.12); no lead worse on either fold). Coverage stayed 0.89-0.91 in all ten runs.
On dev, seeds 0-4 give the lowest RMSE of the five at days 1-3; on the inner fold seeds
15-19 and 20-24 beat them at days 2-3, so seeds 0-4 are not a lucky draw everywhere.
They are the seeds earlier settings were chosen with on the dev weeks, which may explain
the dev ordering; not tested.

What this means for the B-15 and B-16 record. With one 5-seed ensemble per arm, the
difference between two runs of the same model has a standard deviation of about 0.07-0.17
µg/m³ on dev and 0.18-0.67 on the inner fold (sqrt(2) times the sd above), and the
day-bootstrap interval does not include it. Most earlier tries moved RMSE by 1-4%,
inside this band, so their "worse with interval above 0" failures on one fold (for
example `--lead-stop` inner day 3 (+0.08, +0.30), one epoch per lead group inner day 3
(+0.25, +0.67)) are not
evidence that the change hurts, and equally none of them showed a gain larger than the
noise at days 1-2. The one earlier lead-level gain larger than the whole dev seed spread
(0.26) is CAMS at day 3 on dev (11.58 -> 11.19 and 11.09, runs `cams` and `cams2`,
2026-11-28; the inner-fold
gain is inside the inner spread); day 3 does not count in the primary test.

Suggestion for the team, not applied (the acceptance rule and protocol are Aadi's and
the team's to change): score each arm of a model comparison with at least three seed
sets (15 seeds, trained as three separate 5-seed runs), and count a lead as better only
when the mean difference is below 0 and larger than about twice the seed-to-seed sd of a
difference, or bootstrap days and seed sets together. Before the final test, it may also
be worth saying in the protocol that the final model's seeds 0-4 were fixed in advance,
and that a different seed draw moves dev RMSE by about 2-3%.

The provided dev tables now carry a 3-hour fire delay that the committed config does
not; whoever rebuilt them should either commit the config change with its change-log
row (freeze checklist item 1, option B) or rebuild the tables from the committed config.
Not changed here.
ACCEPTANCE: not a model change (measurement of training-seed noise; no code, configs or tables changed).

## 2026-12-11 B-15: average each member's weights over recent training steps (`backtest --ema 0.99`)

Written before any run.

Why. The 2026-12-10 record found that a 5-seed ensemble's dev RMSE moves 2-3% (inner
fold 7-12%) when only the training seeds change. Each member stops early: on the
2026-12-09 baseline the best epochs were about 31-55 on dev and 5-19 on the inner fold
(the stop epoch minus the patience of 30), when the cosine learning rate is still close
to its 2e-3 start. The weights kept are one snapshot of a noisy optimisation path, so
part of each member's error is variance from that snapshot. Days 2-3 have the weakest
inputs, so their forecasts lean most on what the network learned and should be hit
hardest by that variance.

Change. `--ema D` (default 0 = off, today's model): after every optimiser step, keep an
exponential moving average of the weights, `ema = D * ema + (1 - D) * weights`. Early
stopping scores the averaged weights on the validation days, and the averaged weights
of the best epoch are the member that is kept and exported. One value, chosen before
any run: D = 0.99, an average over about the last 100 steps (about 2.6 epochs on dev,
38 steps per epoch; about 5 epochs on the inner fold, 19 steps per epoch). Nothing else
changes; with D = 0 the training loop is the current one.

Expectation. RMSE lower at every lead by 1-3%, most at days 2-3, and a smaller spread
between seed sets. Risk: averaged weights lag the raw ones, so the stopping epoch moves
and the gain may be smaller than the seed noise.

Design, fixed now. All runs `--no-gbm --no-ablation --seeds 5`, provided tables
(`train`, `calibrate` dev; `train_y2021`, `calibrate_y2022` inner fold), code of this
branch.

- Baselines on today's code: `base_20261211` / `inner_base_20261211` (seeds 0-4), which
  must reproduce `base_20261210` / `inner_base_20261210`, plus the same with `--seed 5`
  (`base_s5_20261211`, `inner_base_s5_20261211`) and `--seed 10` (`base_s10_20261211`,
  `inner_base_s10_20261211`).
- New: `ema99`, `ema99_s5`, `ema99_s10` and the `inner_` versions, same seeds.
- Hidden monitors: `holdout_base_20261211` and `holdout_ema99`
  (`--holdout-sites 0.2 --no-gbm --no-ablation`).
- Primary test exactly as the acceptance rule: `ema99` vs `base_20261211` with
  `scripts/compare_runs.py` (1000 day-block resamples) on dev, and the inner fold
  pair must also improve.
- Stricter condition added because of the 2026-12-10 seed noise (fixed now, not after
  the results): a lead that passes the primary test counts only if the new arm is also
  lower at that lead in each of the three paired seed sets on both folds, and the
  mean of the three paired differences is below 0 on both folds. No lead may be
  higher in the mean of the three pairs on both folds by more than twice the
  2026-12-10 seed sd of a difference (dev 0.07-0.17, inner 0.18-0.67 µg/m³ by lead).
- Also reported: hidden-monitor RMSE, smoke-day RMSE, USG CSI, 90% coverage, and the
  spread of the three seed sets in each arm.

Checks. All 14 runs used code efdbead (this pre-registration plus the `--ema` option and
its test), clean; that commit is kept on branch `conrad/b15-ema-code`, not on main.
`base_20261211` and `inner_base_20261211` reproduce `base_20261210` and
`inner_base_20261210` exactly (all 20 SmokeCast columns), so `--ema 0` is the current
model. The dev tables are still the fire-lag-3 versions noted on 2026-12-10; every dev
run here uses the same ones. Early stopping with the averaged weights: dev members
stopped at epochs 48-66 (baseline 61-85), inner members at 43-46 (baseline 35-49).

Result (RMSE, base -> new, 95% day-bootstrap interval of new - base, West EPA
monitor-days, same rows as `scripts/compare_runs.py`):

| Fold | Seeds | Lead 0 | Lead 1 | Lead 2 | Lead 3 |
|---|---|---|---|---|---|
| dev | 0-4 | 4.500 -> 4.467 (-0.18, +0.07) | 7.895 -> 8.055 (-0.02, +0.36) | 9.589 -> 9.693 (-0.05, +0.26) | 11.353 -> 11.366 (-0.08, +0.12) |
| dev | 5-9 | 4.481 -> 4.488 (-0.05, +0.06) | 7.944 -> 7.961 (-0.04, +0.08) | 9.813 -> 9.808 (-0.12, +0.07) | 11.554 -> 11.451 (-0.27, +0.02) |
| dev | 10-14 | 4.481 -> 4.606 (-0.03, +0.30) | 8.096 -> 8.150 (-0.10, +0.17) | 9.867 -> 9.767 (-0.31, +0.07) | 11.605 -> 11.383 (-0.48, -0.01) |
| inner | 0-4 | 4.040 -> 4.686 (+0.18, +1.09) | 6.463 -> 6.616 (-0.09, +0.37) | 8.034 -> 7.951 (-0.26, +0.08) | 10.439 -> 10.104 (-0.56, -0.15) |
| inner | 5-9 | 4.331 -> 4.525 (-0.00, +0.37) | 6.866 -> 6.665 (-0.63, +0.13) | 8.429 -> 8.200 (-0.47, -0.02) | 11.118 -> 10.514 (-1.00, -0.30) |
| inner | 10-14 | 4.107 -> 4.471 (+0.02, +0.72) | 6.611 -> 6.697 (-0.13, +0.27) | 8.398 -> 8.168 (-0.51, +0.02) | 10.716 -> 10.418 (-0.49, -0.14) |
| hidden (dev) | 0-4 | 5.072 -> 5.089 (-0.05, +0.08) | 7.957 -> 8.086 (-0.10, +0.31) | 9.643 -> 9.731 (-0.18, +0.32) | 11.335 -> 11.281 (-0.28, +0.13) |

Mean of the three paired differences: dev +0.03 / +0.08 / +0.00 / -0.10, inner
+0.40 / +0.01 / -0.18 / -0.41 at leads 0-3.

Primary test (seeds 0-4): no dev lead 1-2 interval below 0 (both above 0 in the point
estimate), so it fails; the inner fold is worse at day 0 with its interval above 0
(+0.18, +1.09). Smoke-day RMSE moves like the all-day RMSE (dev day 1 11.23 -> 11.47).
USG CSI on dev is lower at days 1-3 with seeds 0-4 (0.537 -> 0.523, 0.462 -> 0.433,
0.322 -> 0.296). 90% coverage 0.89-0.91 in every run. Hidden monitors: not better
(days 1-2 higher, intervals straddle 0).

What it shows, beyond the fail. (1) Day 3 is lower in 5 of 6 pairs and in all three
inner pairs with intervals below 0 (mean -0.41 inner, -0.10 dev); inner day 2 is lower
in all three pairs (mean -0.18). The pattern holds across seed sets, so it is likely
real, but day 3 is outside the primary test and the dev days 1-2 show nothing. (2) Day 0
gets worse, clearly on the inner fold (+0.19 to +0.65 in every pair): an average over
the last ~100 steps blurs the sharpest, most input-driven forecast. (3) The spread
between the three seed sets (highest minus lowest RMSE) is smaller with averaging in 7
of 8 lead-fold cells: dev 0.02 / 0.20 / 0.28 / 0.25 -> 0.14 / 0.19 / 0.12 / 0.09,
inner 0.29 / 0.40 / 0.40 / 0.68 -> 0.22 / 0.08 / 0.25 / 0.41; with three seed sets per
arm this is a rough estimate. Averaging the weights may be worth combining with a
separate day 2-3 network (2026-11-27) so day 0 keeps plain weights; not tried, and it
would need its own pre-registration.
ACCEPTANCE: FAIL ema99, inner_ema99 (with base_20261211, inner_base_20261211; seed sets 5 and 10 and the hidden-monitor pair as above): no dev lead 1-2 better; inner day 0 worse with its interval above 0 (+0.18, +1.09).

## 2026-12-12 B-15: a 25-seed ensemble instead of 5 (`backtest --seeds 25`)

Written before any run of today.

Why. The 2026-12-10 record found that a 5-seed ensemble's RMSE moves 2-3% on dev and
7-12% on the inner fold when only the seeds change. The final test trains once, with
seeds 0-4, so its result carries that luck, good or bad. The 2026-11-25 try of 10 seeds
failed, but it compared one 10-seed ensemble with one 5-seed ensemble that it contains,
which is a comparison of two draws and cannot show the average effect of the size.

Change. `--seeds 25` (seeds 0-24) instead of `--seeds 5`; the option exists, so no code
changes. The quantiles are averaged over members in log space as now. One size, chosen
before any run.

Hypothesis. Averaging removes most of the part of the error that differs between
members. Expected: RMSE lower than a typical 5-seed ensemble by 0.5-1.5% on dev and
2-4% on the inner fold, most at days 2-3, and a spread between ensembles about
sqrt(5) = 2.2 times smaller. It should not change the peak shortfall, which all members
share. Honest prior for the rule itself: probably a fail, because the current seeds 0-4
gave the lowest dev RMSE of the five sets at days 1-3 (known from 2026-12-10), so an
average over many seeds is compared with a lucky draw.

Design, fixed now. Code of main 655ba2b, provided tables (the dev ones are still the
fire-lag-3 versions noted on 2026-12-10), `--no-gbm --no-ablation`, all else default.

- Baselines `base_20261212`, `inner_base_20261212` (seeds 0-4), which must reproduce
  `base_20261211` and `inner_base_20261211` exactly.
- New: `ens25`, `inner_ens25` (seeds 0-24).
- Hidden monitors: `holdout_base_20261212`, `holdout_ens25` (`--holdout-sites 0.2`).
- For the average effect: ten more 5-seed sets per fold, seeds 25-29 to 70-74
  (`sets_s25` ... `sets_s70` and `inner_`), next to the five of 2026-12-10 (seeds 0-24,
  same code and tables). That gives 15 separate 5-seed ensembles and, averaging their
  point forecasts in log space in blocks of five, 3 separate 25-seed ensembles (seeds
  0-24, 25-49, 50-74). The block average for seeds 0-24 must equal `ens25` (checked).
- Primary test: the acceptance rule as it stands, `ens25` vs `base_20261212` and the
  inner pair, `scripts/compare_runs.py`, 1000 day-block resamples. Only this decides
  PASS or FAIL.
- Reported next to it, not part of the rule: per lead and fold, mean and sd of the 15
  small ensembles' RMSE, the 3 large ones' RMSE, and how many of the 15 small ones the
  large ones beat.

Checks. All 26 runs used code 1fae74a (the text above; no code difference from main
655ba2b). `base_20261212` and `inner_base_20261212` reproduce the 2026-12-11 baselines
exactly. The log-space average of the five saved 5-seed forecasts for seeds 0-24 equals
`ens25` / `inner_ens25` to within 0.0003 µg/m³, except on 61 forecasts where one set's
median was cut at 0 (largest gap 0.03), so the same average can be used for seeds 25-49
and 50-74.

Primary test (RMSE 5 -> 25 seeds, 95% day-bootstrap interval of new - current):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval | Hidden monitors (dev) | Hidden interval |
|---|---|---|---|---|---|---|
| 0 | 4.500 -> 4.481 | (-0.11, +0.06) | 4.040 -> 4.143 | (-0.05, +0.22) | 6.940 -> 6.878 | (-0.14, +0.02) |
| 1 | 7.895 -> 7.948 | (-0.08, +0.22) | 6.463 -> 6.505 | (-0.04, +0.13) | 8.469 -> 8.549 | (-0.02, +0.20) |
| 2 | 9.589 -> 9.686 | (-0.08, +0.27) | 8.034 -> 8.004 | (-0.12, +0.07) | 10.006 -> 10.049 | (-0.10, +0.24) |
| 3 | 11.353 -> 11.474 | (+0.005, +0.24) | 10.439 -> 10.367 | (-0.17, +0.02) | 11.333 -> 11.491 | (-0.12, +0.50) |

Smoke-day RMSE: dev 6.55 / 11.23 / 13.63 / 16.36 -> 6.52 / 11.31 / 13.81 / 16.56; inner
6.14 / 9.82 / 11.62 / 16.16 -> 6.33 / 9.90 / 11.64 / 16.06. USG CSI: dev 0.665 / 0.537 /
0.462 / 0.322 -> 0.660 / 0.540 / 0.437 / 0.305; inner 0.673 / 0.459 / 0.230 / 0.120 ->
0.679 / 0.448 / 0.232 / 0.121. 90% coverage 0.89-0.91 in every run. The rule fails: no
dev lead 1-2 interval below 0, and dev day 3 is worse with its interval above 0.

Average effect (15 separate 5-seed ensembles and 3 separate 25-seed ensembles per fold,
seeds 0-74). "Beats" counts how many of the 15 small ensembles have a higher RMSE than
each large one; "rank" is the place of the current seeds 0-4 among the 15 (1 = lowest):

| Fold | Lead | 5 seeds: mean (sd, lowest to highest) | 25 seeds: three ensembles | Change of the mean | Beats, of 15 | Seeds 0-4 rank |
|---|---|---|---|---|---|---|
| dev | 0 | 4.481 (0.076, 4.31-4.60) | 4.481, 4.464, 4.387 | -0.8% | 9, 10, 13 | 9 |
| dev | 1 | 7.964 (0.105, 7.78-8.13) | 7.948, 7.901, 7.909 | -0.6% | 7, 9, 9 | 5 |
| dev | 2 | 9.733 (0.091, 9.59-9.89) | 9.686, 9.671, 9.724 | -0.4% | 8, 10, 7 | 1 |
| dev | 3 | 11.501 (0.096, 11.33-11.63) | 11.474, 11.417, 11.493 | -0.3% | 10, 12, 8 | 2 |
| inner | 0 | 4.194 (0.124, 4.01-4.39) | 4.143, 4.149, 4.127 | -1.3% | 9, 9, 9 | 3 |
| inner | 1 | 6.593 (0.139, 6.39-6.87) | 6.505, 6.556, 6.594 | -0.6% | 10, 9, 7 | 3 |
| inner | 2 | 8.105 (0.214, 7.74-8.43) | 8.004, 8.007, 8.122 | -0.8% | 9, 9, 6 | 8 |
| inner | 3 | 10.467 (0.287, 9.87-11.12) | 10.367, 10.429, 10.383 | -0.7% | 10, 9, 10 | 7 |

Added after seeing these results: averaging all 75 seeds gives 4.437 / 7.911 / 9.687 /
11.455 on dev and 4.132 / 6.546 / 8.037 / 10.385 on the inner fold, hardly lower than 25.

What it shows.

1. The gain from averaging is real but small: 0.3-0.8% on dev and 0.6-1.3% on the inner
   fold, below the 2-4% expected there, and not largest at days 2-3 as expected. A
   forecast averaged in this way is nearly certain to have a lower RMSE than the average
   of its parts, so the size is the finding, not the sign.
2. Training luck is not what holds days 2-3 back. Removing nearly all of it (75 seeds)
   lowers RMSE by 0.4-0.8% there. The median share of the observed value on days at or
   above 35.5 µg/m³ does not move (dev day 2 0.54 and day 3 0.30 with 5 seeds and with
   25), so the members miss the same peaks together.
3. A larger ensemble makes the result less of a draw: the 25-seed RMSEs have an sd of
   0.03-0.05 on dev and 0.01-0.07 on the inner fold, against 0.08-0.11 and 0.12-0.29 for
   5 seeds (three large ensembles per fold, so a rough estimate).
4. Seeds 0-4 are a lucky draw at dev days 2-3 (lowest and second lowest of 15), not at
   the other leads or on the inner fold. A typical 5-seed training scores 1.5% and 1.3%
   higher than they do at those two leads. This is why the larger ensemble looks worse
   there in the primary test, and the published dev numbers for days 2-3 probably share
   some of that luck (they were made with the same seeds on the fire-lag-0 tables, where
   this was not measured).

Five seeds stay under the rule. No setting changes. Whether the final run should use
more seeds to make its single score less dependent on the draw is a team decision
before the freeze; it would change section 6b and needs the rule set aside in the open,
because this try failed it.
ACCEPTANCE: FAIL ens25, inner_ens25 (with base_20261212, inner_base_20261212, holdout_ens25): no dev lead 1-2 better; dev day 3 worse with its interval above 0 (+0.005, +0.24).

## 2026-12-13 B-16: fire inputs from VIIRS only (`build-table --fire-methods VIIRS`)

Written before any table build or training run of today.

Why. While checking which version of the provided tables is in place (see Checks), the
2023 table built with a 3-hour fire posting delay (2026-11-30) turned out to equal the
table without it, up to rounding. The cause is in NOAA's HMS fire files: they carry
MODIS detections from the Terra satellite until 2022-10-09 and none after that. Terra
passes over the West at about 17-20 and 4-7 UTC, so it is nearly the only source of
detections just before the 18:30 UTC issue time. In the June-September months of 2021-22
Terra gives 18-30% of the fire power (FRP) summed over the West; in 2023 it gives 0. So
the network learns the five fire inputs on one satellite mix and is calibrated and scored
on another.

Change. Keep only VIIRS detections (NOAA-20 and Suomi NPP, present in all three years) in
the five fire inputs. Nothing else changes; GOES points were never used.

Hypothesis. The same fire gives a larger FRP sum in training than in 2023, so removing
Terra should make the learned effect of fires fit 2023 slightly better: dev RMSE lower by
0-1% at days 1-3. On the inner fold (train 2021, score 2022) Terra is in both seasons, so
there is no mismatch to remove and a little information is lost: expected 0-1% higher or
no change. Honest prior: a fail. All five fire inputs together are worth 0.5-6% (2026-12-03)
and training seeds alone move RMSE by 2-12% (2026-12-10).

Design, fixed now.

- Tables `train_viirs`, `calibrate_viirs` (dev) and `train_y2021_viirs`,
  `calibrate_y2022_viirs` (inner fold), same arguments as the provided ones plus
  `--fire-methods VIIRS`. They must equal the provided tables except in the five fire
  inputs, and `calibrate_viirs` must equal `calibrate` completely.
- Baselines `base_20261213`, `inner_base_20261213` (seeds 0-4); new `b16_viirs`,
  `inner_b16_viirs`; hidden monitors `holdout_base_20261213`, `holdout_b16_viirs`
  (`--holdout-sites 0.2`). All `--no-gbm --no-ablation`, all else default.
- Primary test: the acceptance rule on these runs, `scripts/compare_runs.py`, 1000
  day-block resamples. Only this decides PASS or FAIL.
- Reported next to it, not part of the rule: the same pair on both folds with seeds 5-9
  and 10-14 (`_s5`, `_s10`), because one seed set cannot show an effect this small.
- One variant only.

Checks. All runs used code fa13845 (the text above plus the build option; the default
path is unchanged). `calibrate_viirs` equals `calibrate` in every column, so on dev only
the training data differ; the other three tables differ only in the five fire inputs
(`frp_250` on 55% of training rows). `base_20261213` reproduces `base_20261209` exactly
(4.362 / 7.776 / 9.721 / 11.584), so the provided tables, rebuilt on 2026-12-12, match
the committed config again (`fire_lag_hours: 0`), and the headline dev numbers hold on
them. The problem noted on 2026-12-10 is gone; the dev runs of 2026-12-10 to 12-12 stay
on the 3-hour-delay tables. `inner_base_20261213` reproduces `inner_base_20261212`
exactly. Six of the `_s5` and `_s10` runs first ran with wrong seeds because of a mistake
in the run script; they were deleted before their scores were read and run again with the
planned seeds (checked in the logs). The six runs of the primary test were not affected.

Primary test (RMSE all fires -> VIIRS only, 95% day-bootstrap interval of new - current;
hidden: the 85 hidden monitors only):

| Lead | Dev RMSE | Dev interval | Inner RMSE | Inner interval | Hidden monitors (dev) | Hidden interval |
|---|---|---|---|---|---|---|
| 0 | 4.362 -> 4.458 | (-0.01, +0.19) | 4.040 -> 4.055 | (-0.07, +0.09) | 6.993 -> 6.934 | (-0.15, +0.03) |
| 1 | 7.776 -> 7.872 | (-0.03, +0.25) | 6.463 -> 6.494 | (-0.02, +0.08) | 8.528 -> 8.364 | (-0.36, -0.003) |
| 2 | 9.721 -> 9.677 | (-0.13, +0.03) | 8.034 -> 7.975 | (-0.12, +0.004) | 10.048 -> 9.889 | (-0.39, +0.12) |
| 3 | 11.584 -> 11.458 | (-0.29, +0.04) | 10.439 -> 10.547 | (+0.04, +0.18) | 11.522 -> 11.433 | (-0.39, +0.32) |

Smoke-day RMSE: dev 6.33 / 11.04 / 13.83 / 16.71 -> 6.49 / 11.20 / 13.75 / 16.51; inner
6.14 / 9.82 / 11.62 / 16.16 -> 6.17 / 9.87 / 11.56 / 16.38. USG CSI: dev 0.656 / 0.535 /
0.435 / 0.287 -> 0.665 / 0.534 / 0.448 / 0.307; inner 0.673 / 0.459 / 0.230 / 0.120 ->
0.678 / 0.470 / 0.235 / 0.116. 90% coverage 0.89-0.91 in every dev and inner run. The rule
fails: no lead 1-2 interval below 0, inner day 3 worse with its interval above 0.

All three seed sets (change of RMSE, new - current; seeds 0-4, 5-9, 10-14):

| Lead | Dev | Dev mean | Inner | Inner mean |
|---|---|---|---|---|
| 0 | +0.10, -0.03, +0.04 | +0.03 | +0.02, +0.05, +0.00 | +0.02 |
| 1 | +0.10, -0.04, +0.03 | +0.03 | +0.03, -0.01, -0.04 | -0.01 |
| 2 | -0.04, -0.04, -0.07 | -0.05 | -0.06, +0.01, -0.13 | -0.06 |
| 3 | -0.13, +0.06, -0.10 | -0.06 | +0.11, +0.02, -0.20 | -0.02 |

What it shows. The change of satellites is real, but it has no measurable cost in
accuracy here: every average change is 0.8% or less, and only day 2 has a fairly steady
sign (lower in 5 of 6 pairs, by 0.5-0.7% on average). The gain is not clearly larger on
dev, where there is a mismatch to remove, than on the inner fold, where there is almost
none, so the reason given for trying it is not supported. Hidden monitors are 0.8-1.9%
lower, from one seed set. The fire inputs stay as they are.

For D-4 item 1 (fire detections used up to issue time). These are facts about the input
files, counted in and around the West (27-54 N, 130-109 W):

1. The detections between 15:30 and 18:30 UTC, the ones a 3-hour delay removes, hold 2.1%
   of the 2021 fire power and 3.2% of the 2022 fire power, and Terra gives more than 99%
   of it. In 2023 they hold under 0.01%.
2. So the 3-hour delay changes no 2023 input (the `calibrate_firelag3` table differs from
   `calibrate` by at most 6e-11). The dev weeks cannot have been helped by fires seen in
   the last 3 hours before issue. The dev differences recorded on 2026-11-30 came only
   from retraining on changed 2021-22 inputs, not from removing early information from the
   scored forecasts. The inner fold (scored on 2022) is the only one that tests that, and
   there days 0-2 moved by 0.03 or less and day 3 by 0.27.
3. The delay does not cover two other differences from a live run: older detections that
   are posted late, and false detections that analysts remove afterwards.
4. Not known: which satellites the 2024-25 files hold. They were not opened. The files
   saved by the live forecast in December 2026 hold NOAA-20 and NOAA-21 and no Suomi NPP,
   so the mix has changed again for live forecasts.

ACCEPTANCE: FAIL b16_viirs, inner_b16_viirs (with base_20261213, inner_base_20261213, holdout_b16_viirs): no dev lead 1-2 better; inner day 3 worse with its interval above 0 (+0.04, +0.18).

### HRRR unit check (code review 2026-11-27, item 2; no model run)

The 10-line check of the code review was run on the 612 cached HRRR files of the
2020-2023 seasons: 0 files have a smoke value above 100,000 µg/m³ (largest 5,543). The
2024-25 caches were not opened. The extraction has stopped on such values since
2026-11-28, but the 2024-25 caches are older than that, so they still need the check
once the protocol is frozen and before they are scored.

## 2026-12-19 D-4: bug fixes in the final scoring steps (no model run)

The 2026-12-14 branch with these changes (`conrad/d4-final-steps-land`) never reached
main, and after Dec 17 only bug fixes go in. Its three bug fixes were put on current main
as "Fix" commits: `persistence_morning` in the Diebold-Mariano family, the hidden
monitors reported alone by `final_report`, and the Northeast table build in step 4. Its
other additions (the step 0 hash check, the "Monitors scored" paragraph in section 2, the
freeze checklist notes) are new rules rather than fixes and were left for the team to
take into the freeze commit if they want them.

Checked today on copies of saved development runs (2023 only):

- `final_report` on `west_us_holdout_base_20261213`: hidden-monitor RMSE 6.993 / 8.528 /
  10.048 / 10.668 (paired with NOAA) against NOAA 10.456 / 11.136 / 11.926 / 14.102,
  the same as the 2026-12-15 record. The redrawn 85 monitors reproduced the run's own
  hidden-monitor scores, and the headline now says the run is secondary.
- `comparison` on `west_us_base_20261213`: `persistence_morning` rows are present at every
  lead; this run has no GBM and no no-graph model, so its family is 24.

ACCEPTANCE: not a model change (scoring-report code and protocol text only; no configs, model code, tables or scored numbers changed).

## 2026-12-21 D-4: archive hashes cover the whole model export (no model run)

Bug: protocol section 7 says the final run's files are hashed so anyone can reproduce the
numbers, but `final_report` hashed `smokecast.pt` without `artifacts.pkl` (the fitted input
scaling and conformal offsets) and without the calibration-row settings
(`warn_cutoffs.json`, `prob_recal.json`, `flag_width.json`). It now hashes every file the
backtest writes into the run folder; a test checks the list against the backtest code.

Checked today on a copy of the saved 2023 development run `west_us_dev` (the only saved run
with GBM and no-graph columns, the shape of the final run): `final_report` gives the same
summary before and after the change (lead 1-2 differences -3.25 (-4.60, -1.75) and
-2.63 (-3.78, -1.48)), with 13 run files plus the table now hashed; `comparison` gives
32 comparisons (8 competitors x 4 leads, `persistence_morning` included); `figures` and
`impact` run without errors. No final or transfer command was run.

ACCEPTANCE: not a model change (report code, its test and protocol text only).

## 2026-12-22 D-4: the transfer test applies the West warning cut-offs (no model run)

Bug: protocol section 2 says the Northeast check uses the West-calibrated warning cut-offs
unchanged, but `run_transfer` never read them. The one-time run would have reported
warnings from the point forecast only (median at or above 35.5 µg/m³), which is not the
warning rule of 6b. On the 2023 West dev weeks the two differ most at day 3: hit rate 0.42
for the point forecast, 0.55 for the rule. It now writes `smokecast_warnrule` rows to
`metrics.csv` from the run's own `warn_cutoffs.json`; everything it wrote before is unchanged.

Checked today without the Northeast data and without the transfer command: the scoring
function was called on the odd ISO weeks of the 2023 West table with the saved run
`west_us_base_20261213`, whose backtest scored the same rows. The warning events, hit rate,
false-alarm ratio and CSI are identical at all 4 leads; row counts are identical, and RMSE,
coverage and the point-forecast warning scores agree within 4e-7.

ACCEPTANCE: not a model change (scoring-report code, its test and protocol text only).

## 2026-12-23 D-4: the HRRR unit check also covers cached files (no model run)

Bug: the ceiling added on 2026-11-28 (100,000 µg/m³ near-surface, 100,000 mg/m² column)
ran only while a field was being extracted. `build-table` reads cached files, so the
2024-25 caches, which are older than the ceiling, would have entered the test table
unchecked unless someone remembered the manual check in the freeze checklist.
`hrrr.load_cycles` now applies the same limits to every cached cycle and names the file.

Checked today on 2020-2023 data only: all 612 cached cycles load (largest smoke value
5,543 µg/m³, largest column 10,048 mg/m²), and the 2023 table rebuilt with this code
equals `table_calibrate` exactly (65,025 rows, 49 columns). The 2024-25 files were not
opened, so whether they pass is not known. Limit of the check: it sees the values at the
monitors, so a wrongly scaled field that stays under the ceiling at all of them would
still pass.

ACCEPTANCE: not a model change (input check, its test and text only).

## 2026-12-24 D-4: the case-study figure stops between seasons (no model run)

Bug: every development run scores one season, but the final run scores two. The case-study
figure of final step 5 drew one line through all its forecasts, so it would have joined
October 2024 to June 2025 with an invented forecast and 90% range. It now stops at the end
of each season.

Checked today on 2023 data only: the predictions of `west_us_dev` were copied into two
made-up seasons and all figures of step 5 were drawn from them. The old code shows the
false line, the new code does not, and the new test fails on the old code. On the
one-season run itself the old and new case-study figures are pixel for pixel the same.

Found at the same time, not changed: a question for the team before the freeze. The
comparison with EPA (`compare_with_epa`, protocol metric 3 and the impact numbers) counts
a SmokeCast warning when the rule of section 6b says so OR when the median forecast is
already at or above 35.5 µg/m³. Section 6b names only the rule. The two differ only at a
lead whose cut-off is above 0.5. On `west_us_dev` that is day 0 alone (cut-off 0.55):

| Day 0, reporting areas (224 events) | Hits | False alarms | CSI |
|---|---|---|---|
| Rule or orange median (the code now) | 174 | 35 | 0.672 |
| Rule alone (the text of 6b) | 172 | 30 | 0.677 |

Days 1-3 are identical, so the published day 1 and day 2 numbers do not depend on it. The
final run tunes its own cut-offs, so a day 1 or day 2 cut-off above 0.5 is possible there.
Either the text or the code should be changed before the freeze, not after the result.

ACCEPTANCE: not a model change (figure code, its test and text only).

## 2026-12-25 D-4: the final-test lock covers a crash and a forced rerun (no experiment)

Bug: the final backtest wrote its test scores first and its lock file last. The step in
between, the EPA comparison, has never read 2024-25 files, so a crash there was possible
and would have left test scores without a lock. A rerun with `--force` also wrote over the
first result, although protocol section 7 says both are reported. The lock now comes just
before the first score, and a forced rerun first moves the earlier folder to
`west_us_final_run1`.

Checked today:

- Three new tests run the final mode on small made-up tables in a temporary folder: a
  crash after the first score, a crash during training, and forced reruns. The first and
  third fail on the old code.
- A development run on the real 2023 weeks (`base_20261225`, no GBM or no-graph model)
  equals `base_20261213` exactly: all 32,725 rows of predictions, the score tables, the
  conformal offsets and the warning settings. It writes no lock.

Limits: the lock belongs to one run name, so a final run under a new `--tag` is not
stopped by it, and `serein transfer` has no lock and writes over an earlier result. Both
still depend on running each step of protocol section 6 once. No final or transfer command
was run on real data.

ACCEPTANCE: not a model change (run-folder handling, its test and text only).

## 2026-12-26 D-4: the transfer test gets the same one-time lock (no experiment)

Bug: the 2026-12-25 record noted that the Northeast transfer command has no lock and writes
over an earlier result, although protocol section 6 says it runs once and section 7 says
both results are reported after a bug fix. It now writes a lock just before its first score
is saved, refuses a second run, and moves the earlier folder aside in a forced one.

Checked today:

- A new test on made-up data: a crash before any score can be started again, a second run
  is refused, a forced rerun that stops early leaves the first result and its lock, and a
  finished forced rerun keeps the first result in `_run1`. The scoring lines of the command
  were not touched.
- The report commands of final step 5 (`final_report`, `comparison`, `impact`) were run on
  the 2023 predictions of `west_us_dev` copied into two made-up seasons, the shape of the
  final test. All finish; the RMSEs and mean loss differences equal the one-season run and
  `final_report` lists both years. `impact` reads the saved EPA table, which has no
  seasons, so for it this checks only that it runs. No bug found there.

Limits: a lock belongs to one output folder, so a transfer run from another West run or
under another `--tag` is not stopped by it. No final or transfer command was run.

ACCEPTANCE: not a model change (run-folder handling, its test and text only).

## 2026-12-27 D-4: which monitors the protocol scores (no experiment)

Bug (text): the protocol says "EPA monitors" and "Northeast US". The points registries hold
every monitor in EPA's AirNow feed inside the region's box, and that feed includes Canadian
and Mexican monitors. Found by reading the final evaluation code path and then listing the
registries; protocol section 2 now describes what is scored. No code changed.

Checked today (registries and saved 2023 development predictions only):

- West: 8 of 425 monitors, 5 on Vancouver Island and 3 in Tijuana and Mexicali. Northeast
  registry: 22 of 176, all in Ontario and Quebec. The monitor ID codes and the U.S. state
  boundaries (more than 2 km outside) pick exactly the same monitors.
- Dev run `base_20261213`, rows where SmokeCast, NOAA and the observation all exist:

| Lead | All monitors: SmokeCast / NOAA | Without the 8: SmokeCast / NOAA | Difference without the 8 (95% interval) |
|---|---|---|---|
| 0 | 4.36 / 10.14 | 4.39 / 10.21 | -5.82 (-8.55, -3.32) |
| 1 | 7.78 / 11.02 | 7.82 / 11.10 | -3.28 (-4.65, -1.77) |
| 2 | 9.72 / 12.35 | 9.77 / 12.44 | -2.67 (-3.87, -1.49) |
| 3 | 11.40 / 15.48 | 11.48 / 15.60 | -4.11 (-7.04, -1.77) |

  The model was not retrained: the 8 monitors are left out of the scoring only.

- Comparison with EPA's forecast, 2023 files: the only area across the border with a
  forecast is Mexicali, which has no observed AQI, and Tijuana has the reverse, so neither
  was scored. In 2024-25 an area with both would be scored; those files were not opened.

Also checked, no change needed: 6 of the 85 hidden monitors have a visible monitor within
0.5 km (3 of them within 0.1 km), so they are not really places without a sensor nearby.
Run `holdout_base_20261213`, hidden monitors, all rows: RMSE 6.99 / 8.53 / 10.05 / 11.52
for all 85, and 6.89 / 8.64 / 10.21 / 11.73 for the 79 without such a neighbor. The metric
does not look better because of them.

Limits: the Northeast table has not been built, so how much its 22 Canadian monitors matter
is not known. No final or transfer command was run and no 2024-25 file was opened.

ACCEPTANCE: not a model change (protocol text and records only).

## 2026-12-28 D-4: which days at the season edges are scored (no experiment)

Bug (text): protocol section 2 said the last issue days of October lose the leads that fall
in November. October 31 itself is never scored either. A Pacific-time day ends at 08:00 UTC
of the next day, and there is no November 1 file, so October 31 has at most 16 hours (17 in
Mountain time) against the 18 that section 4 asks for. Section 2 now says this. No code changed.

Checked today (2021-2023 tables and one saved development run; for 2024-25 file names only):

- Last day with a target: October 30 at every lead in 2021, 2022 and 2023. Issue days with
  a target at leads 0-3: 152 / 151 / 150 / 149 in each season.
- June 1 in each season: 0 monitors with a previous-day reading, 0 with a smoke map, 17 of
  24 recent hours at most. So June 1 has no `persistence`, no lead-3 `noaa_best`, and is
  left out of the smoke-day scores. From June 2 on the smoke map is there.
- Run `base_20261213`: the last scored day is October 30 at leads 1-3 (October 29 at lead 0,
  because October 30 starts an even week). No scored number changes.
- The 2024 and 2025 folders start and end on the same days as 2021-2023 (June 1 to October
  31, plus the May 31 fire file), so the final test has the same edges.

Also checked, no change needed: the comparison with EPA joins monitors to reporting areas by
area and state, and 24 of the 425 West monitors have no state in the registry (they have no
readings in 2021-2023). 11 of them are in an area EPA forecasts, and each of those area names
belongs to one state only in the 2021-2023 forecast files, so the code finds the state and
none is dropped. In 2024-25 a name shared by two states would be skipped with a warning; those
files were not opened.

Limit: nothing here shows how complete the 2024-25 files are inside.

ACCEPTANCE: not a model change (protocol text and records only).

## 2026-12-29 D-4: the transfer test refuses uncommitted code (no experiment)

Bug: the final backtest refuses to score while the code or settings differ from the last
commit. The Northeast transfer command, also a one-time test, only noted "+ uncommitted
changes" in its lock file and went on. It now stops with the same message before it reads
the model or the table, also in a forced rerun.

This can happen in practice: on 2026-12-10 the main clone had an uncommitted settings change.

Checked today:

- A new test on made-up input fails on the old code (it goes on to read its inputs) and
  passes on the new code. The scoring lines of the command were not touched.
- Read again against the protocol, no other bug found: the final backtest and its default
  settings (section 6b), `final_report`, `comparison`, `figures`, `impact` and the live
  scoreboard rules of section 7b. The final commands in the README equal those in section 6.
- By file name only, the main clone has the 30 June 2023 HRRR and AQM files that the
  Northeast table needs. They were not opened.

Limit: the check compares with the last local commit. It cannot see whether that commit was
pushed, and it does not record uncommitted code used earlier to build the feature table.

ACCEPTANCE: not a model change (a run check, its test and text only).

## 2026-12-30 B-9a: map points get the inputs of a place without a sensor (no experiment)

Bug: during training 15% of the sensors are hidden: all their sensor inputs become 0 and the
missing flags become 1. The hidden-monitor test does the same. The map code did not. At a map
point the count of hours read (`obs_n24`) went in as a known 0, and `hrrr_pm_L0`, `hrrr_pm_L1`
(HRRR smoke plus the site's clean-air background) were filled with the average background and
marked as known. `build_inputs` now hides these inputs as training does, also for the past days
of a history model. Monitors are not touched.

Checked today, on saved models only (nothing was trained). The 85 hidden monitors were treated
as map points on the odd weeks of 2023, with the map's own graph, once with the old inputs and
once with the fixed ones. RMSE by lead, and fixed minus old with the day-block interval:

| Run | Old inputs | Fixed inputs | Lead 0 | Lead 1 | Lead 2 | Lead 3 |
|---|---|---|---|---|---|---|
| `holdout_base_20261213` | 7.61 / 8.70 / 10.21 / 11.87 | 7.15 / 8.54 / 10.09 / 11.47 | -0.46 (-0.88, -0.01) | -0.17 (-0.44, 0.12) | -0.12 (-0.36, 0.19) | -0.40 (-1.53, 0.36) |
| `holdout_base_20261211` | 7.59 / 8.66 / 10.11 / 11.73 | 7.15 / 8.49 / 10.06 / 11.31 | -0.44 (-0.88, -0.00) | -0.17 (-0.45, 0.13) | -0.05 (-0.30, 0.21) | -0.41 (-1.66, 0.43) |
| `holdout_ens25` | 7.58 / 8.72 / 10.14 / 12.05 | 7.04 / 8.59 / 10.10 / 11.43 | -0.54 (-1.02, -0.05) | -0.13 (-0.37, 0.10) | -0.04 (-0.17, 0.14) | -0.62 (-2.00, 0.25) |

- Lower at every lead in all three runs, but only lead 0 is clear of 0. The runs share the same
  days and monitors, so they are not three independent tests.
- Coverage of the 90% range goes from 0.91-0.93 to 0.88-0.92. Not everything improves: at
  lead 3 the error on days at or above 35.5 is 1.5 to 3 µg/m³ larger, and the warning CSI goes
  up at some leads and down at others.
- Maps of 2023-07-05, 2023-08-18 and 2023-09-20 (run `base_20261225`, 3,105 grid points): the
  largest change at a monitor is 0. A typical grid point moves by 0.1 to 0.5 µg/m³, and 1% of
  them by more than 10 to 27 on the smoky day. The share of map points flagged as low confidence
  falls at every lead (Aug 18: 71 / 64 / 57 / 50% to 58 / 48 / 47 / 38%), so this bug
  probably added to the high December share in README row W-8 (December was not rerun).

Also checked, no change made: in the Northeast transfer test the monitors do have readings but
no West history, so `hrrr_pm` uses the average West background there too. On the same 85
monitors with their readings kept, hiding it changed RMSE by -0.10 to +0.19 with every interval
across 0, so the transfer code stays as it is.

Limits: the hidden monitors stand closer to other monitors than map points do (median 17 km against
49 km). Maps made
before this fix (the sample forecast in `app/sample/`, the August 2023 example and older live
files on the website) keep the old values.

ACCEPTANCE: not a model change (same trained model, no scored forecast changes).

## 2026-12-31 D-4: the low-confidence width leaves hidden monitors out (no experiment)

Bug: protocol section 6b sets the low-confidence flag on the same calibration rows as the
reported chance of unhealthy air, hidden monitors excluded. In a run with `--holdout-sites`
the code took the width in `flag_width.json` over all monitors, hidden ones too. It now uses the
visible monitors only. This touches step 2 of the final evaluation, and only that one file.

Checked today:

- The extended test on made-up data fails on the old code and passes on the new code.
- The hidden-monitor development run repeated with the fix (`holdout_flagfix`, no graph
  ablation) against `holdout_base_20261213`: `smokecast.pt`, `artifacts.pkl`, `warn_cutoffs.json`,
  `prob_recal.json`, `warn_dial.csv` and `vs_epa_forecast.csv` are identical byte for byte, and all
  forecasts and intervals in both runs differ by 0.

| Lead | Width, old -> new (log scale) | Hidden monitors flagged, old -> new | Visible monitors flagged, old -> new |
|---|---|---|---|
| 0 | 1.200 -> 1.176 | 15.7% -> 17.8% | 11.1% -> 12.2% |
| 1 | 1.521 -> 1.545 | 8.8% -> 7.9% | 14.3% -> 13.2% |
| 2 | 1.783 -> 1.804 | 10.3% -> 9.5% | 13.0% -> 12.2% |
| 3 | 2.259 -> 2.257 | 11.0% -> 11.0% | 10.8% -> 10.8% |

The change is small. No report uses the flag of a hidden-monitor run today; the file is part of
the archive hashes of the final run.

Read again, no other bug found: training, the network, the HRRR and AQM readers, `explain`,
`run_settings` and the equity table. The dates in the live code hold across the new year.

Limits: the width uses every visible calibration row, also the ones without a reading, while the
chance of unhealthy air needs a reading. That is the same in the main run and was left alone.

ACCEPTANCE: not a model change (one settings file of the hidden-monitor run, its test and text).

## 2027-01-01 D-4: a development run cannot write over a final result (no experiment)

Bug: the lock in a final run folder was read only by runs with `--final`. A development run
with the same `--tag` (`final`, `final_holdout` or `final_no_aqm`) wrote over the test scores,
predictions and model there without a word. The lock file stayed, so the final summary would
have labeled the 2023 numbers as the final test. Such a run now stops before it reads any
table and asks for another `--tag`. `--force` does not change that.

Checked today:

- A new test on made-up tables, with and without `--force`: it fails on the old code and
  passes on the new code. Every file of the final folder stays the same byte for byte, and
  a development run under another tag still works.
- No real run was repeated: the change is one check before the tables are read, and the
  training and scoring code is untouched.

Read again, no other bug found: the feature table, the daily means, the AirNow, AQM and HMS
readers, the baselines, the conformal step and the Smoke World export.

Limits: the lock belongs to one folder, so a final run under a tag that section 6 does not
list is still not stopped. `serein.eval.run_settings --force` can still write over the three
settings files of a final run; without `--force` it refuses.

ACCEPTANCE: not a model change (a run check, its test and text only).
