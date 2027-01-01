# Backtest protocol (pre-registration)

> **Status: DRAFT. Freeze by Dec 17, 2026 (TODO D-4; moved from Dec 7 on 2026-11-23, before any
> test-season scoring, to fit the GOES, hourly and alert upgrades).** Freezing = the commit that
> changes this line to "FROZEN" and is pushed *before* anyone runs
> `serein backtest --final`. The commit hash and time are our timestamp.

Why this matters: if we tune the model while peeking at the test seasons, our
"beats NOAA" result would be fake. Judges and scientists trust a result more
when the rules were written down *before* the answer was known.

## 1. Question

Does SmokeCast forecast the daily-average PM2.5 at EPA monitors 0-3 days ahead
more accurately than (a) NOAA's operational forecasts and (b) EPA's official AQI
forecasts, on wildfire-season days it never trained on?

## 2. Data split (by whole season; never by random rows)

| Split | Seasons (Jun-Oct) | Used for |
|---|---|---|
| Train | 2021, 2022 | fitting model weights |
| Calibrate | 2023 | final run: even ISO weeks for early stopping, odd weeks for conformal calibration and warning cut-offs. Dev mode (no test seasons): even weeks do early stopping, conformal calibration and warning cut-offs, and odd weeks are scored |
| **Test** | **2024, 2025** | **scored once, at the end** |

Region: `configs/west_us.yaml` (CA, OR, WA, NV, ID, west AZ).
Splitting by season matters: neighboring days are nearly identical, so a random
row split would leak tomorrow into training.

Out-of-region check (secondary): June 2023 Canadian-smoke episode in the
Northeast US with the West-trained model (TODO D-6). Since 2023 is a calibration
year for the West, this is a test of spatial transfer, not of time. It uses the
West-calibrated conformal offsets and warning cut-offs unchanged, so its interval
coverage may be off; that is expected and will be reported as it comes out.

**"EPA monitors" means the monitors in EPA's AirNow feed inside the region's box**, and
that feed also carries monitors across the border. 8 of the 425 West monitors are in
Canada (5) or Mexico (3), and 22 of the 176 monitors of the Northeast check are in Ontario
or Quebec. They are used and scored like the others. The comparison with EPA's official
forecast needs a forecast and an observed AQI for the same reporting area; in 2023 no
Canadian or Mexican area had both.

**AQM version.** NOAA's AQM changed from v6 to v7 on 2024-05-14 (`src/serein/data/aqm.py`).
Training (2021-22) saw AQMv5 and v6 and calibration (2023) saw v6, but every test day
(June-October 2024 and 2025) uses AQMv7, a version the model never trained on. We
report the test results for 2024 and 2025 separately as a secondary split, so a shift
caused by the new AQM version, or by one unusual season, is visible.

**Test-season file check (2026-11-23, file names only, no file opened).** Every issue
day of June-October 2024 and 2025 (153 per season) has a file in each of
`raw/airnow/hourly`, `raw/airnow/reportingarea`, `raw/hms`, `raw/hms_fire`,
`interim/west_us/aqm_bc` and `interim/west_us/hrrr`: 0 missing days. A file being
present does not prove every hour inside it is present; missing hours are handled by
the 18-hour completeness rule in section 4.

**Season edges, the same in every season 2021-2025.** There are no November files. A
Pacific-time day ends at 08:00 UTC of the next day, so October 31 has only 16 hours
(17 in Mountain time), fewer than the 18 of section 4, and is never scored: the last
scored day is October 30 at every lead. There are no sensor files or smoke maps for
May 31 either, so forecasts issued on June 1 have no `persistence` and no lead-3
`noaa_best`, and never count as smoke-affected days (section 6, secondary metric 1).

## 3. What a forecast may know ("no peeking")

Issue time **18:30 UTC** daily (11:30 am PDT). Allowed inputs, enforced in
`serein/data/availability.py` and tested in `tests/test_data_parsing.py`:

- EPA hourly PM2.5 for hours starting ≤ 16:00 UTC that day;
- HRRR 12z run of the issue day (posted ≈ 13:55 UTC);
- AQM 12z run of the issue day (posted ≈ 18:03 UTC on AWS);
- HMS smoke polygons of the previous day;
- FIRMS detections in the 24 h before issue time.

Posting times were measured from AWS S3 `LastModified` stamps on 2026-11-01.
Limitation: those stamps were read in 2026, so for 2024-25 files they may show a
later re-upload, not the original posting time. The input that matters most is the
AQM 12z run, which lands about 27 minutes before the 18:30 UTC issue time.
Pre-registered sensitivity: if AQM had been late, the forecast would have had HRRR,
sensors and persistence only. We report that case with the no-AQM ablation
(`--drop aqm_`, dev error +7-14%) next to the main result: section 6, final step 3.

## 4. Target

Local-standard-time calendar-day mean PM2.5 (µg/m³) at each EPA monitor, with at
least 18 valid hours (EPA completeness rule). Lead L = days after the issue day
(L = 0 is "today", the rest of the day).

## 5. Competitors (all scored on identical rows)

| Name | What |
|---|---|
| `persistence` | yesterday's observed daily mean |
| `persistence_morning` | mean of the 6 observed hours ending at the issue-time cutoff (hours starting 11-16 UTC), carried forward; L0-L1 only (added 2026-11-23, before the freeze) |
| `climatology` | site's median over training seasons |
| `hrrr_smoke` | HRRR-Smoke near-surface smoke + the site's clean-day background (L0-L1) |
| `aqm_bc` | NOAA AQM bias-corrected PM2.5 (L0-L2) |
| `noaa_best` | AQM-bc → HRRR+bg → persistence, whichever exists |
| `gbm` | gradient boosting on the same inputs + neighbor averages (no learned graph) |
| `smokecast_nograph` | our network with message passing turned off (ablation) |
| **EPA forecast** | official reporting-area AQI forecast (category scores only) |

Note on EPA: their forecasts are issued late morning-afternoon local time, i.e.
*after* our 18:30 UTC issue time. This favors EPA.

Why `noaa_best` is the primary competitor: it is not a NOAA product but our
availability chain, the best official number that exists at issue time for each
row and lead. To show we are not only beating a chain of our own design, the final
report also gives `aqm_bc` and `hrrr_smoke` alone on the rows where each exists,
with the row count for every competitor at every lead.

Why `persistence_morning`: Berlinghieri et al. (BAMS 2026) found that morning
AirNow persistence matched or beat operational models for day-level decisions.
Yesterday's mean is a weaker naive forecast for "the rest of today", so this
stronger one is added for L0 and L1 before the freeze. Adding it after would not be
allowed.

## 6. Metrics (decided now)

**Primary:** RMSE of daily PM2.5 vs. `noaa_best`, per lead, all site-days, with
95% confidence intervals from a day-block bootstrap (1000 resamples of whole
days). Success = the CI of RMSE(SmokeCast) − RMSE(noaa_best) is entirely below 0
for leads 1 and 2.

**Secondary:**
0. RMSE at monitors hidden from the model entirely (20% of sites, fixed seed 1234;
   `--holdout-sites 0.2`): the "neighborhood without a sensor" case.
1. RMSE on smoke-affected days (HMS plume over the site the day before).
2. USG+ (≥ 35.5 µg/m³) warnings: POD, FAR, CSI.
3. AQI category accuracy vs. the EPA forecast, per reporting area.
4. 90% interval coverage (target 0.88-0.92) and CRPS.

5. Lead 3 has no official NOAA competitor, so it is outside the primary criterion.
   We report it against persistence and climatology as a secondary result.
6. Day-level Diebold-Mariano test of squared errors, SmokeCast vs. each baseline,
   per lead, two-sided, Bartlett calendar-day covariances with the default bandwidth
   q = max(lead - 1, 0), Holm correction across the report
   (`python -m serein.eval.comparison`, formulas in `docs/FORECAST_COMPARISON.md`).
   It is reported next to the bootstrap interval, never in place of it. "Each baseline"
   is every numerical competitor of section 5, `persistence_morning` included, at the 4
   leads (32 comparisons in the final run, counting those a product cannot score because
   it does not reach that lead). Both the plain and the Holm-adjusted p-values are reported.

We report every metric for every lead, including ones where we lose. If the
primary criterion is not met, that is the headline result and the Brief will say so.

### The final evaluation, exactly (each command runs once, after the freeze)

0. Build the test feature table once: `uv run serein build-table --split test`.
1. `uv run serein backtest --final` (main result, all monitors).
2. `uv run serein backtest --final --tag final_holdout --holdout-sites 0.2 --no-gbm`
   (hidden-monitor result; the hidden 20% is fixed by seed 1234, chosen in advance).
3. `uv run serein backtest --final --tag final_no_aqm --drop aqm_ --no-gbm --no-ablation`
   (the "AQM was late" sensitivity of section 3: the same settings trained without the
   AQM inputs; reported next to the main result, never in place of it).
4. Build the Northeast feature table once:
   `uv run serein build-table --config configs/northeast_2023.yaml --split test`, then
   `uv run serein transfer --run west_us_final` (Northeast June 2023, out of region).
5. Then, reading only those saved outputs:
   `uv run python -m serein.eval.final_report outputs/backtest/west_us_final --table data/processed/west_us/table_test.parquet`
   (primary PASS/FAIL, the 2024 vs. 2025 split of section 2, every competitor's row
   counts, SHA-256 hashes), and the same for `west_us_final_holdout` (which adds the
   hidden monitors alone, metric 0) and `west_us_final_no_aqm`. Only `west_us_final`
   decides the primary criterion. Then
   `uv run python -m serein.eval.comparison outputs/backtest/west_us_final --output outputs/backtest/west_us_final/comparison.csv --daily-output outputs/backtest/west_us_final/comparison_daily.csv`
   (Diebold-Mariano test, metric 6),
   `uv run python -m serein.eval.figures outputs/backtest/west_us_final` and
   `uv run python -m serein.eval.impact outputs/backtest/west_us_final`.

That is the whole final evaluation. Steps 1-4 are four runs, written down now, not
four tries at the same question. The summary code (`src/serein/eval/final_report.py`)
was written and tested on development runs before the freeze.

## 6b. Model settings chosen on dev weeks (2026-11-01)

Chosen using ONLY the 2023 calibration season (`scripts/sweep_graph.sh`, logs in
`outputs/logs/sweep_*.log`). Frozen for the final run:

| Setting | Value |
|---|---|
| Hidden size / message-passing layers / heads | 64 / 2 / 4 |
| Dropout / weight decay / learning rate | 0.3 / 1e-3 / 2e-3 (AdamW, cosine) |
| Node masking during training | 15% of sensors per step |
| Ensemble | 5 seeds (0-4), quantiles averaged, then conformal calibration |
| Graph | 10 nearest monitors within 300 km |
| Warning rule | warn if P(≥ 35.5) ≥ cut-off tuned per lead on calibration weeks |
| Reported chance of unhealthy air | raw P(≥ 35.5) mapped per lead by an isotonic fit on the conformal calibration weeks (odd weeks in the final run, even weeks in dev mode, see section 2), hidden monitors excluded (`smokecast_probcal_L<lead>`, `prob_recal.json`); the warning rule above still uses the raw probability (added 2026-11-23) |
| Low-confidence flag | 90% range (log scale) wider than the 90th percentile of the same calibration rows, per lead (`flag_width.json`; added 2026-11-23) |
| Smoke-day loss weight | 6× for observed days ≥ 35.5 µg/m³ (B-13: tested 1, 3, 6; 6 captured most of each peak) |
| Base forecast without own sensor | distance-weighted neighbors' readings (used for masked sensors in training, hidden monitors, map grid) |

Dev-mode results with these settings (scored on odd ISO weeks of 2023; NOT the
test result; rerun 2026-11-23 on current code, see the change log): RMSE
4.4 / 7.8 / 9.7 / 11.6 µg/m³ at leads 0-3 vs. best NOAA 10.1 / 11.0 / 12.3 / 15.5;
at monitors hidden from the model (leave-sites-out, now also hidden from early
stopping, calibration and the fitted preprocessing; rerun 2026-11-27): 7.0 / 8.5 / 10.0 / 11.5 vs. NOAA 10.5 / 11.1 / 11.9 / 14.1.
Morning persistence at lead 0: 7.4 (better than NOAA's 10.1, worse than SmokeCast).
USG warnings vs. EPA's official forecast (reporting areas): hit rate 72% vs. 46% at
day 1 and 62% vs. 37% at day 2.
See `outputs/backtest/west_us_dev/report.md`.

Caveat for the write-up: these settings were picked by looking at dev-week
scores, so dev numbers are slightly optimistic. The test seasons are the honest
number. Interval coverage and the warning hit rate on dev weeks are partly
optimistic in two ways. First, in dev mode the even weeks are used three times (early
stopping, conformal offsets, warning cut-offs) and the odd weeks are scored, so
those settings are not tuned on the scored rows, but they were chosen while the team
looked at odd-week scores. Second, separating issue weeks does not separate target
days: a Sunday lead-1 forecast and a Monday lead-0 forecast share Monday's reading,
so labels near week boundaries appear in both roles ([SPLIT_AUDIT.md](SPLIT_AUDIT.md)).
The 2024-25 test is the only fully out-of-sample estimate of either.

## 7. Allowed after freezing

- Bug fixes that don't change model choices, with a note here explaining them.
- Running the test once. If a bug is found *after* the final run, we fix it,
  re-run, and report **both** results.
- Archiving: right after the final run, `serein.eval.final_report` writes the SHA-256
  of the test feature table, the model export (`smokecast.pt` with its preprocessing and
  conformal offsets in `artifacts.pkl`, and `model.json`), the calibration-row settings
  (`warn_cutoffs.json`, `prob_recal.json`, `flag_width.json`), `predictions.parquet`, the
  saved scores and report, and the lock file to `final_hashes.json`; those hashes go into the change-log row for
  that run, and the files are kept unchanged, so anyone can reproduce the reported
  numbers from the same inputs.

## 7b. Live test (prospective; rules written 2026-11-03, before the first live forecast)

The backtest replays the past. The live test forecasts days that have not happened
yet (`serein live`, run daily at 11:45 AM Pacific by `scripts/run_live.sh`).

- **What is scored:** every EPA monitor-day in the West with a forecast, smoke or not,
  against the same local-day mean PM2.5 target as section 4. Same competitors as
  section 5 (`noaa_best`, `aqm_bc`, persistence, EPA's official forecast), same rows.
- **Primary:** RMSE vs. `noaa_best` per lead, with the day-block bootstrap of section 6.
  The main live window is the **June-October 2027 fire season**. November-May is
  reported separately as off-season: the model never trained on winter days.
- **On time only:** a forecast counts only if it was made within 6 h of the 18:30 UTC
  issue time. A missed day stays missed; it is never filled in afterwards.
- **No edits:** a forecast file is never changed after it is written. Each file's
  SHA-256 is appended to `outputs/live/west_us/forecast_hashes.txt` when it is made.
  Committing that list regularly is what makes the dates checkable by anyone.
- **Model changes:** each forecast records which trained model made it. If the model
  is replaced, the scoreboard is split at that date and both parts are reported.

## 8. Change log

| Date | Change | Why |
|---|---|---|
| 2026-11-01 | First draft | |
| 2026-11-01 | Added 6b (settings chosen on dev weeks); leave-sites-out secondary metric | Graph only helped clearly once regularized; benefit is largest where there is no sensor |
| 2026-11-01 | Smoke-day loss weight 6 | Peaks were under-predicted (59% of true value at day 1 → 72%); overall calibration unchanged |
| 2026-11-01 | Neighbor-based base for places without a sensor | Grid/hidden sites fell back to generic clean air on day 3; hidden-monitor day-3 error 12.9 → 11.5 |
| 2026-11-01 | Code-review bug fixes, dev suite rerun (no settings changed) | (1) `hrrr_pm` carried each site's own clean-air history and is now hidden wherever sensor data is hidden (masking, leave-sites-out, no-sensor ablation); (2) co-located monitors no longer get self-edges; (3) EPA comparison now matches reporting areas by name AND state, inside the study region only; (4) `figures.py` crashed before the calibration chart, improvement map and peak report, so those had not been regenerated since an earlier run. New dev numbers: RMSE 4.5 / 7.9 / 9.8 / 11.4; hidden monitors 6.9 / 8.6 / 10.1 / 11.3; day-1 warnings 71% vs. EPA 46%; day-1 peak capture 78%. Test seasons still untouched |
| 2026-11-02 | Repeatable training (deterministic GPU algorithms), faster code, dev suite rerun (no settings changed) | Two runs of the same code gave different results because the graph step sums messages with GPU atomics in a changing order: the day-2 warning rate moved from 70% to 63%. With `torch.use_deterministic_algorithms` the same seed now gives the identical model (test added), so the one-shot final test can be reproduced exactly. The vectorized CQR, GBM features and warning probabilities gave identical numbers to the old loops. New dev numbers: RMSE 4.5 / 7.9 / 9.7 / 11.4; hidden monitors 7.0 / 8.5 / 10.1 / 11.3; day-1 warnings 71% vs. EPA 46% (81 vs. 98 false alarms); day-2 66% vs. 37%; day-1 peak capture 80%. Test seasons still untouched |
| 2026-11-03 | Added 7b (live test rules), before the first live forecast | Daily prospective forecasts start 2026-11-03; scored like the backtest, on-time forecasts only, hashed when made |
| 2026-11-04 | Input validation and observation features (no settings changed; rows added 2026-11-23 for review item 1) | Commits f9d83ac to 9a39ab0 and the PurpleAir/grid validation series: rolling sensor features are averaged per hour after the availability cutoff (several readings inside one hour no longer count extra), timestamps are normalized to UTC, duplicate or non-finite observations and targets are rejected instead of used, and forecast grids or cached indices that do not match are refused. Scored numbers can move slightly because of the hourly averaging; the 2026-11-23 dev rerun (below) is on code that includes all of it |
| 2026-11-04 | PR #2 (htvarkali): full-ensemble export, shared calibration, missing-HMS handling, EPA areas by state (no settings changed) | The saved inference model held only the first seed although evaluation used 5; now every member is exported and maps, transfer and live use the same quantile average and calibration as the backtest (6b7800f). Forecast quantiles are kept nonnegative and ordered by one shared function; a missing HMS map is "unknown", never "no smoke"; EPA reporting areas are matched by name and state. Graph/no-graph comparisons use equal seed counts |
| 2026-11-06 | Evaluation tools added, scoring unchanged | Paired comparison with day-bootstrap and Diebold-Mariano tests (c93f8aa, now metric 6), Brier and reliability reports, interval and episode diagnostics, development split audits. These read saved predictions; they do not change the primary metric or any model choice |
| 2026-11-07 | Transfer scoring fix and optional context (Kwilier, PRs #3, #6, #9) | Transfer test AQI categories now use the breakpoints in force on each historical day (e3f1e91); this changes how the Northeast check is scored, not the model. Ozone and heat context goes to family plans only and is not a SmokeCast input |
| 2026-11-07 | Fire history features (b947bbe) | Added with availability and coverage checks as an option for experiments; not part of the frozen settings in 6b |
| 2026-11-08 | Live and spatial development evaluation merged (c73c9c0, bd19765, 74972ac) | Adds `serein live` and the kilometer-grid development evaluation; the backtest scoring is unchanged. A failing optional context cache no longer drops the smoke forecast |
| 2026-11-18 | Live forecast bounds fix (e08486c, htvarkali) | Live forecasts now calibrate their intervals with the same shared function as the backtest (`calibrate_quantiles`), and a forecast counts as on time only if it was made after the issue time and within 6 h of it (section 7b). Backtest scoring is unchanged; research scripts now stop on the first failure |
| 2026-11-19 | Hidden monitors are also left out of early stopping, interval calibration and warning tuning (no settings changed) | Leave-sites-out removed hidden monitors' targets from training only, so their readings still chose the stopping epoch and tuned the 90% intervals and warning cut-offs. This answers item 10 of the 2026-11-08 pre-freeze review. The hidden-monitor dev numbers above (7.0 / 8.5 / 10.1 / 11.3) came from the old code and need a rerun |
| 2026-11-22 | Live forecast pinned to its own trained run, `west_us_live_v1`, from the 2026-11-23 forecast (no settings changed) | `serein live` used `west_us_dev`, which every development rerun overwrites, so a rerun would have replaced the live model without notice; that run was also a legacy single-member export. `scripts/run_live.sh` now passes `--run "${SEREIN_LIVE_RUN:-west_us_dev}"`. `west_us_live_v1` was trained on code 565bbba with rebuilt train and calibrate tables (dev mode, test seasons untouched): 5 members, seeds 0-4, model fingerprint `66c772b333a9...`. Dev numbers: RMSE 4.4 / 7.8 / 9.7 / 11.4; 90% coverage 0.89-0.91. Forecasts through 2026-11-22 came from `west_us_dev`; as section 7b says, the live scoreboard is split at 2026-11-23 and both parts are reported. The points registry kept its monitors and gained a state column taken from 2021-2023 AirNow metadata only |
| 2026-11-23 | D-4 preparation from the 2026-11-08 review (no model settings changed) | Change-log rows for Nov 4-18 (item 1); in-sample caveat (2); the exact final commands (3); Diebold-Mariano test written in as metric 6 (4); posting-time limitation and no-AQM sensitivity (5); why `noaa_best` and per-product rows (6); `persistence_morning` competitor for L0-L1, code in `src/serein/models/baselines.py` (7); AQM v7 covers the whole test period, results split 2024 vs. 2025 (8); lead 3 framing (9); test-season files counted by name, 0 missing days (11); what "we lose" looks like (12); Northeast uses West calibration (13); archive hashes (14). Dev and hidden-monitor backtests rerun on code 7334216 with the rebuilt 2026-11-22 tables (figures, map and ablations not rerun): RMSE 4.4 / 7.8 / 9.7 / 11.6; hidden monitors 6.9 / 8.4 / 9.9 / 11.4 (the rerun the 2026-11-19 row asked for); 90% coverage 0.89-0.91. Test seasons still untouched |
| 2026-11-23 | Final evaluation steps made exact; summary code added (no model settings changed) | The no-AQM sensitivity is now its own listed run (`final_no_aqm`) instead of an unstated extra; `src/serein/eval/final_report.py` computes the primary PASS/FAIL, the 2024 vs. 2025 split, per-competitor row counts and the SHA-256 archive hashes from saved outputs only. It was tested on synthetic data and on the 2023 dev run (dev: PASS, matching the backtest's own head-to-head) before any test-season run |
| 2026-11-24 | Transfer test head-to-head on identical rows (no settings changed) | `serein transfer` printed and saved each model's RMSE on that model's own rows, against section 5. In the transfer run SmokeCast has no value for a monitor outside the points registry, and a competitor has none where its input is missing, so the two RMSEs could come from different monitor-days. It now also writes `head_to_head.csv` like the backtest: the rows where SmokeCast, the competitor and the observation all exist, with the row count, both RMSEs, skill and the day-bootstrap interval. `metrics.csv` is unchanged. The transfer test has not been run |
| 2026-11-25 | Rows for the 2026-11-23 backtest outputs (7e768a6, 8c99bc3, 7f055fc; no model settings changed; written for review item 1) | The backtest now also saves the raw P(≥ 35.5) per lead (`smokecast_prob_L<lead>`), a warning-dial table (`warn_dial.csv`: the CSI-best cut-off plus cut-offs chosen on calibration rows for 80% and 90% hit rates), the recalibrated chance of unhealthy air (`smokecast_probcal_L<lead>`, isotonic fit on calibration rows, `prob_recal.json`) and the low-confidence flag width (`flag_width.json`); both are listed in 6b. Point forecasts, intervals, the warning cut-off and every metric in section 6 are unchanged. Check: a dev run on clean committed code (eb5f956, tag `base_20261125`) gives point forecasts and both probabilities identical to the recorded `dev` run on all 32,725 scored rows (that run's report says "+ uncommitted changes"): RMSE 4.36 / 7.78 / 9.72 / 11.58; 90% coverage 0.89-0.91; Brier raw -> recalibrated 0.0053 -> 0.0048, 0.0095 -> 0.0081, 0.0118 -> 0.0102, 0.0153 -> 0.0136. The final-report code does not compute a Brier score; whether the test report includes Brier for both probability versions is not decided here |
| 2026-11-27 | Pre-freeze review fixes from an outside review (no model settings changed) | (1) Leave-sites-out: the hidden monitors are now chosen before preprocessing is fitted, and `Prep` is fitted without them, so their readings no longer enter the input scaling statistics or the global climatology (their own history, readings and base forecast were already hidden). Test: `test_hidden_monitors_never_reach_preprocessing`. Hidden-monitor dev rerun (`dev_holdout_prepfix`, same 85 hidden monitors): 6.92 / 8.39 / 9.90 / 11.38 -> 6.99 / 8.53 / 10.05 / 11.52, NOAA unchanged; the all-monitor run is not affected. (2) The head-to-head row count and RMSEs now use the same rows as the bootstrap (SmokeCast, competitor and observation all present); the dev numbers did not change because SmokeCast has a value on every row. (3) Section 2 and section 6 now describe the dev-mode roles correctly (even weeks: early stopping, conformal offsets and warning cut-offs; odd weeks scored) and the week-boundary label overlap. (4) Freeze date moved to Dec 17 (decided 2026-11-23). Test seasons still untouched |
| 2026-11-27 | Wording fix in 6b (no model settings changed) | The "Reported chance of unhealthy air" row said the isotonic fit uses the odd calibration weeks. That holds for the final run; in dev mode the conformal weeks are the even weeks (section 2), and the code fits on the conformal rows in both modes. Text only; no numbers change |
| 2026-11-27 | Code review follow-ups (no model settings changed) | (1) `fire_lag_hours` (configs/west_us.yaml, default 0): ends the fire-detection window that many hours before issue time, for the D-4 decision on code review item 1; at 0 the features are identical (`tests/test_fire_lag.py`). (2) HRRR smoke extraction now stops on converted values above 100,000 µg/m³ or mg/m², which no real field reaches (code review item 2); existing caches are unchanged. (3) `serein.eval.equity` also writes `edge_check.csv` (code review item 5); the equity numbers themselves are unchanged |
| 2026-11-28 | `serein.eval.run_settings` added (no model settings changed, scoring unchanged) | Rebuilds a trained run's `prob_recal.json`, `warn_cutoffs.json` and `flag_width.json` from its saved model and conformal offsets on the same calibration rows, with the backtest's functions, for runs trained before those files existed (the live model `west_us_live_v1`). `tests/test_run_settings.py` checks the rebuilt files equal the backtest's exactly. It reads only the calibrate table |
| 2026-12-19 | Bug fixes in the final scoring steps (no model settings changed, no scored number changed) | Found by running the final evaluation steps on saved 2023 development runs. (1) The Diebold-Mariano report (metric 6) left out `persistence_morning`, although section 5 lists it as a competitor; it is now in the default family (32 comparisons in the final run instead of 28). On the dev run `base_20261213` SmokeCast minus `persistence_morning` is -3.02 (-3.87, -2.18) at lead 0 and -7.11 (-9.59, -4.46) at lead 1. (2) `final_report` on the hidden-monitor run reported only all monitors under a "Primary criterion" headline, so metric 0 was missing and the run could be read as a second primary test. It now reports the hidden monitors alone (redrawn with seed 1234 and refused unless they reproduce the run's own hidden-monitor scores) and labels the hidden-monitor and no-AQM runs as secondary. Dev check on `holdout_base_20261213`: 6.99 / 8.53 / 10.05 at leads 0-2 at the 85 hidden monitors, as in the 2026-11-27 row (lead 3: 10.67 on the rows NOAA also has, 11.52 on all rows). (3) Step 4 scored the Northeast region without first building the Northeast feature table that step reads, so it would stop on a missing file; the build is now part of step 4, and step 5 writes out the comparison, figures and impact commands. No final or out-of-region command was run; the test seasons are still untouched |
| 2026-12-21 | Bug fix in the archive hashes of section 7 (no model settings changed, no scored number changed) | `final_report` hashed `smokecast.pt` but not `artifacts.pkl`, which holds the fitted input scaling and the conformal offsets; without it the exported weights cannot remake a forecast or an interval, so the archive could not show that the reported numbers came from the archived model. The warning cut-offs and probability fits (`warn_cutoffs.json`, `prob_recal.json`, `flag_width.json`) and the saved score tables were not hashed either. `final_hashes.json` now covers every file the backtest writes into the run folder (test: `test_hashes_cover_every_file_the_backtest_writes`). Checked on a copy of the 2023 development run `west_us_dev`: the summary numbers are identical before and after, and the comparison, figures and impact steps of step 5 also ran on it (32 Diebold-Mariano comparisons). Test seasons still untouched |
| 2026-12-22 | Bug fix in the Northeast transfer scoring (no model settings changed, no scored number changed) | Section 2 says the Northeast check uses the West warning cut-offs unchanged, but the transfer code never read them: its hit and false-alarm rates came only from the point forecast reaching 35.5 µg/m³. It now also applies the warning rule of 6b with the West run's `warn_cutoffs.json` and writes the result as `smokecast_warnrule` in `metrics.csv`, as the backtest does (test: `test_transfer_warns_with_the_west_cutoffs`). A row without a forecast is left out, not counted as a missed warning. Checked by scoring the odd 2023 West weeks with this code and the saved run `base_20261213`: the warning scores equal the backtest's own at every lead (hit rate 0.778 / 0.769 / 0.606 / 0.549), and the RMSE, coverage and point-forecast warning scores agree up to rounding. The transfer test has not been run and no Northeast table has been built |
| 2026-12-23 | Bug fix: the HRRR unit check also covers cached files (no model settings changed, no scored number changed) | Since 2026-11-28 the extraction stops when a converted smoke value passes 100,000 µg/m³ (or mg/m² for the column), but `build-table` reads files cached earlier and did not check them. The 2024-25 files are older than the check, so step 0 of the final evaluation could have built the test table from a wrongly scaled field without notice. Reading a cached cycle now applies the same limits and stops with the file name (test: `test_cached_values_with_wrong_units_stop_the_load`). All 612 cached cycles of 2020-2023 pass (largest smoke value 5,543 µg/m³, column 10,048 mg/m²), and the 2023 table rebuilt with this code is identical to the current one. The 2024-25 files were not opened |
| 2026-12-24 | Bug fix in the case-study figure of final step 5 (no model settings changed, no scored number changed) | The final test scores two seasons, and `serein.eval.figures` joined the last forecast of October 2024 to the first of June 2025 with a straight line and a shaded 90% range, so the figure would have shown a forecast for seven months that nobody made. The lines and the range now stop at the end of each season (test: `test_case_study_does_not_draw_a_forecast_between_two_seasons`). Checked on 2023 development predictions copied into two made-up seasons; the figure of a one-season run is pixel for pixel the same as before. Test seasons still untouched |
| 2026-12-25 | Bug fix in the one-time lock of the final test (no model settings changed, no scored number changed) | Two gaps against section 7. (1) The final backtest saved its test scores (`metrics.csv`) before the EPA comparison but wrote `FINAL_RUN_LOCK.json` only at the very end, so a crash in between would have left test scores on disk with no lock, and a second run would have started without `--force`. The lock is now written just before the first score is computed; a crash during training, before any score, can still be started again. (2) Section 7 says that after a bug fix both results are reported, but `--force` wrote over the first result. The earlier run folder is now first moved to `west_us_final_run1` (then `_run2`), and the new folder is locked from its start. The lock records the code version from the start of the run, the same one as the report. Tests on made-up tables: `tests/test_final_lock.py`; two of the three fail on the old code. A development run (`base_20261225`) gives exactly the predictions and scores of `base_20261213`: RMSE 4.36 / 7.78 / 9.72 / 11.58. The final backtest was not run on real data; test seasons still untouched |
| 2026-12-26 | Bug fix: the Northeast transfer test gets the one-time lock of the final test (no model settings changed, no scored number changed) | Section 6 says each step runs once and section 7 says that after a bug fix both results are reported, but the transfer command (step 4) had no lock: a second run would have written over the first result without notice. It now writes `FINAL_RUN_LOCK.json` (time, code version, West run) into its output folder just before the first score is saved and refuses to run again. A forced rerun first moves the earlier folder to `northeast_2023_west_us_final_run1`; a rerun that stops early leaves the first result where it is. Test on made-up data: `test_transfer_runs_once_and_a_forced_rerun_keeps_the_first_result`. The scoring code is unchanged. The transfer test has not been run and no Northeast table has been built; test seasons still untouched |
| 2026-12-27 | Text fix in section 2: which monitors are scored (no model settings changed, no scored number changed) | The protocol says "EPA monitors" and "Northeast US", but the points registries hold every AirNow monitor inside the box, and AirNow also carries Canadian and Mexican monitors: 8 of 425 in the West, 22 of 176 in the Northeast (by monitor ID, and the same ones by state boundaries). Section 2 now says so; the code and the registries are unchanged. On the dev run `base_20261213` the 8 monitors are 435 of 25,041 scored rows at lead 1 (1.7%). Without them RMSE at leads 0-2 is 4.39 / 7.82 / 9.77 instead of 4.36 / 7.78 / 9.72, and SmokeCast minus `noaa_best` is -3.28 (-4.65, -1.77) at lead 1 and -2.67 (-3.87, -1.49) at lead 2 instead of -3.25 (-4.60, -1.75) and -2.63 (-3.78, -1.48). Leaving them out of the final test would change what is scored, so that is a team decision to make before the freeze (freeze checklist). No final or transfer command was run and no 2024-25 file was opened |
| 2026-12-28 | Text fix in section 2: which days at the season edges are scored (no model settings changed, no scored number changed) | The text said that the last issue days of October lose only the leads that fall in November. October 31 itself is lost too: its last local hours are in the November 1 UTC file, which was never downloaded, so it has 16-17 hours and fails the 18-hour rule. In the 2021, 2022 and 2023 tables the last day with a target is October 30 at every lead (152 / 151 / 150 / 149 issue days with a target at leads 0-3), and June 1 has no previous-day reading and no smoke map. The file names show the same edges in 2024 and 2025. Section 2 now says so; the code, the tables and the files are unchanged. No final or transfer command was run and no 2024-25 file was opened |
| 2026-12-29 | Bug fix: the Northeast transfer test refuses to run on uncommitted code (no model settings changed, no scored number changed) | The final backtest stops when `src/`, `configs/`, `scripts/` or the lock files differ from the last commit, because the commit is the proof of what was run. The transfer command (step 4 of section 6) only wrote "+ uncommitted changes" into its lock file and scored anyway, so the one-time result could have come from code nobody can look up. It now stops with the same message before it reads the model or the table, also with `--force` (test: `test_transfer_refuses_uncommitted_code_before_reading_anything`, which fails on the old code). The scoring code is unchanged. The transfer test has not been run and no Northeast table has been built; test seasons still untouched |
| 2026-12-30 | Bug fix: map points are shown to the model the way training shows a place without a sensor (no model settings changed, no scored number changed) | Training hides 15% of the sensors by blanking every sensor input and setting its missing flag, and the hidden-monitor test does the same. The map code (`build_inputs`, used by `serein map`, the live map and `serein explain`) left two of those inputs visible at grid points: the count of hours read, as a known 0, and HRRR plus clean-air background, filled with the average background. The model was never trained on that combination. Grid points now get exactly the training form (test: `tests/test_map_inputs.py`, which fails on the old code). Measured by treating the 85 hidden monitors as map points on the 2023 dev weeks (run `holdout_base_20261213`): RMSE 7.61 / 8.70 / 10.21 / 11.87 with the old inputs, 7.15 / 8.54 / 10.09 / 11.47 with the fixed ones; the difference is clear of 0 only at lead 0, -0.46 (-0.88, -0.01). Forecasts at monitors are identical, so the backtest, the final test and the live scoreboard do not change; the live map does, from the first forecast made with this code. The trained model is the same. No final or transfer command was run and no 2024-25 file was opened |
| 2026-12-31 | Bug fix: the low-confidence width of the hidden-monitor run leaves the hidden monitors out (no model settings changed, no scored number changed) | Section 6b sets the low-confidence flag on the same calibration rows as the reported chance of unhealthy air, hidden monitors excluded. The intervals, the warning cut-offs and that chance did leave them out, but the width in `flag_width.json` was taken over all monitors. It now uses the visible monitors only (test: `test_hidden_monitors_never_reach_early_stopping_or_calibration`, which fails on the old code). Hidden-monitor development run repeated (`holdout_flagfix`): width (log scale) 1.200 / 1.521 / 1.783 / 2.259 -> 1.176 / 1.545 / 1.804 / 2.257 at leads 0-3; SmokeCast's weights, forecasts, intervals, warning cut-offs and chances are identical to `holdout_base_20261213`. Runs without hidden monitors, which include the main final run and the live model, are not affected. No final or transfer command was run and no 2024-25 file was opened |
| 2027-01-01 | Bug fix: a development run can no longer write over a final result (no model settings changed, no scored number changed) | Section 7 says the files of the final run are kept unchanged, but the lock stopped only a second `--final` run. A development run whose `--tag` names a final folder (for example step 2 of section 6 typed again without `--final`) replaced the test scores and predictions there, and because the lock file stayed, `final_report` would have called the 2023 development numbers "FINAL test". A development run now stops before it reads any table when its folder holds a lock, also with `--force` (test: `test_a_development_run_cannot_write_over_a_final_result`, which fails on the old code). The training and scoring code is unchanged. No final or transfer command was run on real data and no 2024-25 file was opened |
