# E5: sector replication of the frozen classical books

Frozen config (`last30`, k_in 3 / k_out 5): `selected_market` is primary given E10's limit-entry simulator bias; `selected_limit` and the 36-config market-order `ensemble` are reported beside it. Break-even round-trip cost (bps) is the headline metric, with 6.5 bps (`ALLIN65`) as the fixed reference cost. Nothing re-chosen.

Skipped incomplete sectors: METALS (1/11 complete symbols; fetch incomplete).

## 1. Panel coverage: day-varying (primary) vs. intersection (legacy)

| sector | sessions_avail | day_varying_days | mean_stocks_day | intersection_days | days_dropped | dropped_pct | separate_holes | worst_stock |
|---|---|---|---|---|---|---|---|---|
| IT | 1209 | 1209 | 11.9 | 1080 | 129 | 10.7 | 69 | OFSS (1086) |
| AUTO | 1208 | 1208 | 11.7 | 858 | 350 | 29.0 | 163 | BOSCHLTD (898) |
| PHARMA | 1208 | 1208 | 11.8 | 1001 | 207 | 17.1 | 108 | ALKEM (1037) |

## 2. Books — day-varying universe (primary)

| sector | book | costs | days_oos | breakeven_bps_oos | sr_design | sr_oos | bps_day_oos | t_oos |
|---|---|---|---|---|---|---|---|---|
| IT | selected_market | gross | 568 | nan | 2.86 | 1.11 | 4.40 | 1.65 |
| IT | selected_limit | gross | 568 | nan | 2.79 | 1.13 | 4.67 | 1.64 |
| IT | ensemble | gross | 568 | nan | 1.56 | 1.29 | 4.24 | 1.84 |
| IT | selected_market | net | 568 | 7.85 | 2.03 | 0.19 | 0.76 | 0.29 |
| IT | selected_limit | net | 568 | 8.20 | 1.95 | 0.23 | 0.95 | 0.34 |
| IT | ensemble | net | 568 | 10.09 | 0.79 | 0.47 | 1.52 | 0.67 |
| AUTO | selected_market | gross | 568 | nan | 2.12 | 0.79 | 3.14 | 1.31 |
| AUTO | selected_limit | gross | 568 | nan | 2.17 | 1.30 | 5.21 | 2.11 |
| AUTO | ensemble | gross | 568 | nan | 1.87 | 0.45 | 1.38 | 0.76 |
| AUTO | selected_market | net | 568 | 5.67 | 1.32 | -0.12 | -0.46 | -0.19 |
| AUTO | selected_limit | net | 568 | 9.19 | 1.39 | 0.37 | 1.49 | 0.61 |
| AUTO | ensemble | net | 568 | 3.43 | 1.15 | -0.42 | -1.27 | -0.70 |
| PHARMA | selected_market | gross | 567 | nan | 2.40 | 1.52 | 5.79 | 2.31 |
| PHARMA | selected_limit | gross | 567 | nan | 3.09 | 1.75 | 6.59 | 2.57 |
| PHARMA | ensemble | gross | 567 | nan | 1.87 | 1.22 | 3.55 | 1.93 |
| PHARMA | selected_market | net | 567 | 10.09 | 1.48 | 0.54 | 2.06 | 0.82 |
| PHARMA | selected_limit | net | 567 | 11.31 | 2.17 | 0.73 | 2.76 | 1.08 |
| PHARMA | ensemble | net | 567 | 8.54 | 1.02 | 0.30 | 0.86 | 0.47 |
| NON-BANKS (EW) | selected_market | gross | 567 | nan | 4.08 | 1.84 | 4.43 | 2.76 |
| NON-BANKS (EW) | selected_market | net | 567 | 7.87 | 2.69 | 0.32 | 0.77 | 0.48 |
| NON-BANKS (EW) | selected_limit | gross | 567 | nan | 4.45 | 2.24 | 5.47 | 3.23 |
| NON-BANKS (EW) | selected_limit | net | 567 | 9.53 | 3.06 | 0.70 | 1.71 | 1.02 |
| NON-BANKS (EW) | ensemble | gross | 567 | nan | 2.97 | 1.56 | 3.01 | 2.26 |
| NON-BANKS (EW) | ensemble | net | 567 | 7.27 | 1.68 | 0.17 | 0.32 | 0.24 |
| BANKS (reference) | selected_market | gross | 556 | nan | 3.07 | 1.46 | 5.80 | 2.01 |
| BANKS (reference) | selected_limit | gross | 556 | nan | 3.58 | 1.60 | 6.27 | 2.15 |
| BANKS (reference) | ensemble | gross | 556 | nan | 2.86 | 1.53 | 4.89 | 2.16 |
| BANKS (reference) | selected_market | net | 556 | 10.16 | 2.13 | 0.53 | 2.09 | 0.73 |
| BANKS (reference) | selected_limit | net | 556 | 10.73 | 2.61 | 0.62 | 2.42 | 0.83 |
| BANKS (reference) | ensemble | net | 556 | 11.68 | 2.07 | 0.69 | 2.18 | 0.97 |

## 3. Books — intersection universe (comparison)

| sector | book | costs | days_oos | breakeven_bps_oos | sr_design | sr_oos | bps_day_oos | t_oos |
|---|---|---|---|---|---|---|---|---|
| IT | selected_market | gross | 566 | nan | 1.76 | 1.13 | 4.48 | 1.68 |
| IT | selected_limit | gross | 566 | nan | 1.47 | 1.11 | 4.61 | 1.62 |
| IT | ensemble | gross | 566 | nan | 0.63 | 1.32 | 4.36 | 1.88 |
| IT | selected_market | net | 566 | 7.98 | 0.94 | 0.21 | 0.83 | 0.31 |
| IT | selected_limit | net | 566 | 8.08 | 0.66 | 0.22 | 0.89 | 0.32 |
| IT | ensemble | net | 566 | 10.22 | -0.09 | 0.49 | 1.60 | 0.70 |
| AUTO | selected_market | gross | 477 | nan | 1.84 | 0.56 | 2.43 | 0.81 |
| AUTO | selected_limit | gross | 477 | nan | 1.26 | 1.16 | 5.03 | 1.60 |
| AUTO | ensemble | gross | 477 | nan | 0.69 | 0.28 | 0.95 | 0.43 |
| AUTO | selected_market | net | 477 | 4.26 | 1.28 | -0.30 | -1.28 | -0.43 |
| AUTO | selected_limit | net | 477 | 8.62 | 0.69 | 0.28 | 1.21 | 0.39 |
| AUTO | ensemble | net | 477 | 2.33 | 0.12 | -0.52 | -1.78 | -0.82 |
| PHARMA | selected_market | gross | 549 | nan | 3.16 | 1.21 | 4.78 | 1.82 |
| PHARMA | selected_limit | gross | 549 | nan | 3.39 | 1.56 | 6.10 | 2.24 |
| PHARMA | ensemble | gross | 549 | nan | 3.10 | 1.13 | 3.41 | 1.72 |
| PHARMA | selected_market | net | 549 | 8.32 | 2.20 | 0.27 | 1.04 | 0.40 |
| PHARMA | selected_limit | net | 549 | 10.44 | 2.45 | 0.58 | 2.26 | 0.83 |
| PHARMA | ensemble | net | 549 | 8.19 | 2.18 | 0.24 | 0.71 | 0.36 |
| NON-BANKS (EW) | selected_market | gross | 461 | nan | 3.34 | 1.89 | 4.61 | 2.39 |
| NON-BANKS (EW) | selected_market | net | 461 | 8.17 | 2.25 | 0.39 | 0.94 | 0.49 |
| NON-BANKS (EW) | selected_limit | gross | 461 | nan | 2.89 | 2.39 | 5.98 | 2.91 |
| NON-BANKS (EW) | selected_limit | net | 461 | 10.45 | 1.78 | 0.90 | 2.23 | 1.10 |
| NON-BANKS (EW) | ensemble | gross | 461 | nan | 3.09 | 1.67 | 3.31 | 2.18 |
| NON-BANKS (EW) | ensemble | net | 461 | 7.85 | 1.89 | 0.29 | 0.58 | 0.38 |
| BANKS (reference) | selected_market | gross | 556 | nan | 3.07 | 1.46 | 5.80 | 2.01 |
| BANKS (reference) | selected_limit | gross | 556 | nan | 3.58 | 1.60 | 6.27 | 2.15 |
| BANKS (reference) | ensemble | gross | 556 | nan | 2.86 | 1.53 | 4.89 | 2.16 |
| BANKS (reference) | selected_market | net | 556 | 10.16 | 2.13 | 0.53 | 2.09 | 0.73 |
| BANKS (reference) | selected_limit | net | 556 | 10.73 | 2.61 | 0.62 | 2.42 | 0.83 |
| BANKS (reference) | ensemble | net | 556 | 11.68 | 2.07 | 0.69 | 2.18 | 0.97 |

## 4. OOS split at 2026-08-03 (day-varying universe)

| sector | book | window | days | breakeven_bps | gross_sr | gross_bps_d | gross_t | net_sr | net_bps_d | net_t |
|---|---|---|---|---|---|---|---|---|---|---|
| IT | selected_market | OOS pre-break (to 2026-07-31) | 513 | 8.19 | 1.17 | 4.62 | 1.66 | 0.24 | 0.95 | 0.34 |
| IT | selected_market | OOS post-break (2026-08-03..) | 55 | 4.46 | 0.56 | 2.36 | 0.25 | -0.26 | -1.07 | -0.11 |
| IT | selected_limit | OOS pre-break (to 2026-07-31) | 513 | 9.06 | 1.27 | 5.20 | 1.75 | 0.35 | 1.45 | 0.49 |
| IT | selected_limit | OOS post-break (2026-08-03..) | 55 | -0.43 | -0.06 | -0.27 | -0.03 | -0.85 | -3.64 | -0.38 |
| IT | ensemble | OOS pre-break (to 2026-07-31) | 513 | 10.27 | 1.31 | 4.30 | 1.87 | 0.49 | 1.59 | 0.70 |
| IT | ensemble | OOS post-break (2026-08-03..) | 55 | 8.49 | 1.09 | 3.68 | 0.41 | 0.26 | 0.87 | 0.10 |
| AUTO | selected_market | OOS pre-break (to 2026-07-31) | 513 | 6.42 | 0.88 | 3.56 | 1.37 | -0.01 | -0.05 | -0.02 |
| AUTO | selected_market | OOS post-break (2026-08-03..) | 55 | -1.42 | -0.24 | -0.78 | -0.13 | -1.34 | -4.34 | -0.70 |
| AUTO | selected_limit | OOS pre-break (to 2026-07-31) | 513 | 9.66 | 1.35 | 5.50 | 2.04 | 0.43 | 1.76 | 0.65 |
| AUTO | selected_limit | OOS post-break (2026-08-03..) | 55 | 4.73 | 0.77 | 2.52 | 0.45 | -0.30 | -0.96 | -0.17 |
| AUTO | ensemble | OOS pre-break (to 2026-07-31) | 513 | 2.45 | 0.31 | 0.97 | 0.50 | -0.53 | -1.66 | -0.86 |
| AUTO | ensemble | OOS post-break (2026-08-03..) | 55 | 11.82 | 2.12 | 5.23 | 1.14 | 0.97 | 2.36 | 0.52 |
| PHARMA | selected_market | OOS pre-break (to 2026-07-31) | 512 | 12.45 | 1.82 | 7.14 | 2.66 | 0.87 | 3.41 | 1.28 |
| PHARMA | selected_market | OOS post-break (2026-08-03..) | 55 | -11.93 | -2.66 | -6.83 | -1.31 | -4.14 | -10.54 | -2.06 |
| PHARMA | selected_limit | OOS pre-break (to 2026-07-31) | 512 | 13.66 | 2.05 | 7.95 | 2.91 | 1.06 | 4.10 | 1.51 |
| PHARMA | selected_limit | OOS post-break (2026-08-03..) | 55 | -10.62 | -2.42 | -6.02 | -1.09 | -3.95 | -9.77 | -1.81 |
| PHARMA | ensemble | OOS pre-break (to 2026-07-31) | 512 | 10.63 | 1.49 | 4.44 | 2.27 | 0.59 | 1.74 | 0.90 |
| PHARMA | ensemble | OOS post-break (2026-08-03..) | 55 | -11.59 | -2.10 | -4.74 | -1.01 | -3.28 | -7.33 | -1.58 |
| NON-BANKS (EW) | selected_market | OOS pre-break (to 2026-07-31) | 512 | 9.02 | 2.11 | 5.09 | 3.05 | 0.59 | 1.42 | 0.86 |
| NON-BANKS (EW) | selected_market | OOS post-break (2026-08-03..) | 55 | -3.18 | -0.78 | -1.75 | -0.33 | -2.37 | -5.32 | -1.02 |
| NON-BANKS (EW) | selected_limit | OOS pre-break (to 2026-07-31) | 512 | 10.76 | 2.51 | 6.19 | 3.49 | 0.98 | 2.41 | 1.37 |
| NON-BANKS (EW) | selected_limit | OOS post-break (2026-08-03..) | 55 | -2.26 | -0.58 | -1.26 | -0.24 | -2.21 | -4.79 | -0.93 |
| NON-BANKS (EW) | ensemble | OOS pre-break (to 2026-07-31) | 512 | 7.70 | 1.63 | 3.19 | 2.30 | 0.26 | 0.50 | 0.37 |
| NON-BANKS (EW) | ensemble | OOS post-break (2026-08-03..) | 55 | 3.31 | 0.78 | 1.39 | 0.31 | -0.78 | -1.37 | -0.31 |
| BANKS (reference) | selected_market | OOS pre-break (to 2026-07-31) | 512 | 9.94 | 1.40 | 5.70 | 1.83 | 0.49 | 1.97 | 0.64 |
| BANKS (reference) | selected_market | OOS post-break (2026-08-03..) | 44 | 12.84 | 2.89 | 7.04 | 1.47 | 1.44 | 3.48 | 0.72 |
| BANKS (reference) | selected_limit | OOS pre-break (to 2026-07-31) | 512 | 10.90 | 1.60 | 6.39 | 2.06 | 0.63 | 2.52 | 0.81 |
| BANKS (reference) | selected_limit | OOS post-break (2026-08-03..) | 44 | 8.64 | 1.82 | 4.86 | 0.76 | 0.44 | 1.17 | 0.18 |
| BANKS (reference) | ensemble | OOS pre-break (to 2026-07-31) | 512 | 11.51 | 1.48 | 4.84 | 1.99 | 0.65 | 2.12 | 0.88 |
| BANKS (reference) | ensemble | OOS post-break (2026-08-03..) | 44 | 13.78 | 2.70 | 5.48 | 1.26 | 1.45 | 2.91 | 0.68 |

## 5. last30 IC vs next-day residual (NW t) — day-varying

| sector | ic | ic_t | ic_oos | ic_oos_t | ic_pre | ic_pre_t | ic_post | ic_post_t | first | last | trading_days | n_stocks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IT | 0.055 | 5.074 | 0.047 | 3.547 | 0.047 | 3.417 | 0.043 | 0.938 | 2022-11-22 | 2026-10-21 | 959 | 12 |
| AUTO | 0.043 | 4.323 | 0.031 | 2.377 | 0.032 | 2.317 | 0.028 | 0.597 | 2022-11-23 | 2026-10-21 | 958 | 12 |
| PHARMA | 0.058 | 5.328 | 0.051 | 3.515 | 0.061 | 4.071 | -0.045 | -0.962 | 2022-11-23 | 2026-10-21 | 958 | 12 |
| BANKS (reference) | 0.063 | 5.598 | 0.052 | 3.327 | 0.051 | 3.104 | 0.056 | 1.318 | 2022-11-10 | 2026-10-05 | 954 | 12 |

## 6. last30 IC vs next-day residual (NW t) — intersection

| sector | ic | ic_t | ic_oos | ic_oos_t | ic_pre | ic_pre_t | ic_post | ic_post_t | first | last | trading_days | n_stocks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IT | 0.043 | 3.782 | 0.046 | 3.485 | 0.047 | 3.378 | 0.040 | 0.863 | 2023-03-20 | 2026-10-21 | 830 | 12 |
| AUTO | 0.027 | 2.152 | 0.025 | 1.817 | 0.024 | 1.646 | 0.038 | 0.797 | 2023-10-18 | 2026-10-21 | 608 | 12 |
| PHARMA | 0.058 | 4.593 | 0.049 | 3.324 | 0.061 | 3.980 | -0.061 | -1.406 | 2023-08-10 | 2026-10-21 | 751 | 12 |
| BANKS (reference) | 0.063 | 5.598 | 0.052 | 3.327 | 0.051 | 3.104 | 0.056 | 1.318 | 2022-11-10 | 2026-10-05 | 954 | 12 |

## 7. Cleaning and token check

| symbol | status | first_day | last_day | days | adjustments | close_1019 | bhav_close | close_vs_bhav_pct | sector |
|---|---|---|---|---|---|---|---|---|---|
| TCS | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 2460.90 | 2460.90 | 0.00 | IT |
| INFY | ok | 2021-11-01 | 2026-10-21 | 1210.00 | 0.00 | 1127.90 | 1130.70 | -0.25 | IT |
| HCLTECH | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 1367.70 | 1379.90 | -0.88 | IT |
| WIPRO | ok | 2021-11-01 | 2026-10-21 | 1208.00 | 0.00 | 181.65 | 182.14 | -0.27 | IT |
| TECHM | ok | 2021-11-01 | 2026-10-21 | 1210.00 | 0.00 | 1774.00 | 1779.10 | -0.29 | IT |
| LTM | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 4269.20 | 4264.90 | 0.10 | IT |
| MPHASIS | ok | 2021-11-01 | 2026-10-21 | 1207.00 | 0.00 | 2498.90 | 2500.00 | -0.04 | IT |
| PERSISTENT | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 5655.50 | 5690.00 | -0.61 | IT |
| COFORGE | ok | 2021-11-01 | 2026-10-21 | 1208.00 | 0.00 | 1919.80 | 1925.00 | -0.27 | IT |
| OFSS | ok | 2021-11-01 | 2026-10-21 | 1086.00 | 0.00 | 10170.00 | 10214.00 | -0.43 | IT |
| KPITTECH | ok | 2021-11-01 | 2026-10-21 | 1210.00 | 0.00 | 536.95 | 536.95 | 0.00 | IT |
| TATAELXSI | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 3787.00 | 3790.00 | -0.08 | IT |
| MARUTI | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 11482.00 | 11475.00 | 0.06 | AUTO |
| M&M | ok | 2021-11-01 | 2026-10-21 | 1210.00 | 0.00 | 2907.00 | 2907.00 | 0.00 | AUTO |
| BAJAJ-AUTO | ok | 2021-11-01 | 2026-10-21 | 1210.00 | 0.00 | 10311.00 | 10287.00 | 0.23 | AUTO |
| EICHERMOT | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 7352.00 | 7349.00 | 0.04 | AUTO |
| HEROMOTOCO | ok | 2021-11-01 | 2026-10-21 | 1210.00 | 0.00 | 5190.00 | 5230.00 | -0.76 | AUTO |
| TVSMOTOR | ok | 2021-11-01 | 2026-10-21 | 1212.00 | 0.00 | 4055.00 | 4074.00 | -0.47 | AUTO |
| ASHOKLEY | ok | 2021-11-01 | 2026-10-21 | 1207.00 | 0.00 | 147.40 | 147.72 | -0.22 | AUTO |
| BHARATFORG | ok | 2021-11-01 | 2026-10-21 | 1211.00 | 0.00 | 1792.10 | 1798.60 | -0.36 | AUTO |
| MOTHERSON | ok | 2021-11-01 | 2026-10-21 | 1204.00 | 0.00 | 157.75 | 158.15 | -0.25 | AUTO |
| BOSCHLTD | ok | 2021-11-01 | 2026-10-21 | 898.00 | 0.00 | nan | 45195.00 | nan | AUTO |
| SONACOMS | ok | 2021-11-01 | 2026-10-21 | 1206.00 | 0.00 | 791.90 | 794.00 | -0.26 | AUTO |
| TIINDIA | ok | 2021-11-01 | 2026-10-21 | 1138.00 | 0.00 | 2162.00 | 2170.00 | -0.37 | AUTO |
| SUNPHARMA | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 1743.00 | 1743.00 | 0.00 | PHARMA |
| DRREDDY | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 1238.60 | 1242.50 | -0.31 | PHARMA |
| CIPLA | ok | 2021-11-01 | 2026-10-21 | 1213.00 | 0.00 | 1324.00 | 1324.10 | -0.01 | PHARMA |
| DIVISLAB | ok | 2021-11-01 | 2026-10-21 | 1210.00 | 0.00 | 9084.00 | 9087.00 | -0.03 | PHARMA |
| LUPIN | ok | 2021-11-01 | 2026-10-21 | 1210.00 | 0.00 | 1930.00 | 1939.20 | -0.47 | PHARMA |
| AUROPHARMA | ok | 2021-11-01 | 2026-10-21 | 1208.00 | 0.00 | 1615.60 | 1621.40 | -0.36 | PHARMA |
| ZYDUSLIFE | ok | 2021-11-01 | 2026-10-21 | 1207.00 | 0.00 | 1111.50 | 1113.90 | -0.22 | PHARMA |
| TORNTPHARM | ok | 2021-11-03 | 2026-10-21 | 1154.00 | 0.00 | 4561.90 | 4558.70 | 0.07 | PHARMA |
| ALKEM | ok | 2021-11-01 | 2026-10-21 | 1037.00 | 0.00 | 4976.00 | 5004.00 | -0.56 | PHARMA |
| BIOCON | ok | 2021-11-01 | 2026-10-21 | 1211.00 | 0.00 | 340.65 | 340.00 | 0.19 | PHARMA |
| GLENMARK | ok | 2021-11-01 | 2026-10-21 | 1197.00 | 0.00 | 2200.00 | 2210.20 | -0.46 | PHARMA |
| LAURUSLABS | ok | 2021-11-01 | 2026-10-21 | 1208.00 | 0.00 | 2066.00 | 2069.00 | -0.14 | PHARMA |
| TATASTEEL | ok | 2021-11-01 | 2026-10-21 | 1209.00 | 0.00 | 174.10 | 174.04 | 0.03 | METALS |
| JSWSTEEL | ok | 2024-04-01 | 2026-10-21 | 626.00 | 0.00 | 1230.00 | 1241.30 | -0.91 | METALS |
| HINDALCO | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |
| VEDL | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |
| SAIL | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |
| JINDALSTEL | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |
| NMDC | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |
| NATIONALUM | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |
| HINDZINC | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |
| APLAPOLLO | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |
| COALINDIA | no raw data | nan | nan | nan | nan | nan | nan | nan | METALS |

## 8. Corporate actions detected from overnight gaps

none


_Generated by scripts/paper/e5*.py, commit 828eb84._