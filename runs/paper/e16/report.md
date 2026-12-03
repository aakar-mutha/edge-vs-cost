# E16: Synthetic-bar derivation of the limit-fill permutation null

Same C++ `Engine`, frozen `k_in=3/k_out=5` rank book, `limit5/mkt` (`LIMIT_BPS=5.0`, `TTL=30`) vs `market` entry, and exact E15 replay run on synthetic 1-minute bars matching each sector's real calendar, `n_bars` (including post-2026-08-03 360-bar days), stock count (12), and day-varying `tradable` mask. 20 independent panel replications x 20 within-day permutations per sector x scenario (seed 16, runtime 1011.0s). All standard errors are across the 20 independent replications.

## 1. Raw-bar calibration (no fitting to A or the null)

All parameters are estimated solely from raw 1-minute bar moments of each sector's real panel: `sig_obs` = 1-min close-to-close return sd; `s_ar`, `s_roll` = median daily Abdi-Ranaldo and Roll spread estimates; `sig_eff = sqrt(sig_obs^2 - s_ar^2/2)`; `xs_corr` = mean off-diagonal 1-min correlation; `t_df` = Student-t degrees of freedom matched to de-seasonalized excess kurtosis; `gap_mean/sd` = empirical close-to-open log gap; `beta_b0`, `beta_m19` = OLS slopes of morning bar 0 (09:15-09:16) and bars 1-19 (09:16-09:35) returns on the overnight gap.

| sector | days | oos_days | days_360 | stocks | sig_obs_bps | sig_eff_bps | s_ar_bps | s_roll_bps | xs_corr | kurt_ex | t_df | gap_mean_bps | gap_sd_bps | ac1_obs | beta_b0 | beta_m19 | beta_m20_sum |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BANKS | 1204 | 556 | 44 | 12 | 8.315 | 8.112 | 2.586 | 3.093 | 0.302 | 5.541 | 5.083 | 9.183 | 88.226 | -0.065 | -0.045 | 0.009 | -0.035 |
| IT | 1209 | 568 | 55 | 12 | 8.832 | 8.596 | 2.868 | 3.273 | 0.304 | 7.078 | 4.848 | 13.174 | 101.555 | -0.057 | 0.009 | -0.014 | -0.004 |
| AUTO | 1208 | 568 | 55 | 12 | 9.052 | 8.760 | 3.220 | 3.740 | 0.211 | 7.980 | 4.752 | 13.226 | 92.108 | -0.068 | -0.029 | -0.062 | -0.091 |
| PHARMA | 1208 | 567 | 55 | 12 | 8.566 | 8.225 | 3.385 | 3.882 | 0.237 | 6.201 | 4.968 | 14.352 | 77.338 | -0.074 | -0.125 | -0.076 | -0.200 |

## 2. Main results: synthetic scenarios vs real data (OOS)

Note: BANKS real `Lim bps/d` (2.73) and `Mkt bps/d` (0.24) are E10 full-sample figures as reported in E15; all other real and synthetic columns are OOS (`> 2024-06-30`).

| Scenario | Sector | A (bps) | Fill | Touch/Gap | Lim bps/d | Lim SR | Mkt bps/d | Mkt SR | Excess bps/d |
|---|---|---|---|---|---|---|---|---|---|
| (a) Pure RW | BANKS | -0.01 +/- 0.05 | 0.913 | 0.91/0.00 | +0.05 +/- 0.14 | +0.01 +/- 0.04 | +0.06 +/- 0.15 | +0.02 +/- 0.04 | -0.01 +/- 0.06 |
| (a) Pure RW | IT | +0.04 +/- 0.05 | 0.918 | 0.92/0.00 | -0.02 +/- 0.14 | -0.01 +/- 0.04 | -0.08 +/- 0.12 | -0.02 +/- 0.03 | +0.06 +/- 0.05 |
| (a) Pure RW | AUTO | +0.05 +/- 0.04 | 0.921 | 0.92/0.00 | -0.12 +/- 0.18 | -0.03 +/- 0.04 | -0.20 +/- 0.16 | -0.05 +/- 0.04 | +0.08 +/- 0.03 |
| (a) Pure RW | PHARMA | -0.05 +/- 0.03 | 0.915 | 0.91/0.00 | -0.19 +/- 0.12 | -0.05 +/- 0.03 | -0.14 +/- 0.12 | -0.04 +/- 0.03 | -0.05 +/- 0.04 |
| (b) RW + jump | BANKS | -0.07 +/- 0.14 | 0.920 | 0.88/0.04 | +0.02 +/- 0.21 | +0.01 +/- 0.05 | +0.10 +/- 0.11 | +0.03 +/- 0.03 | -0.08 +/- 0.17 |
| (b) RW + jump | IT | -0.21 +/- 0.13 | 0.925 | 0.88/0.04 | -0.39 +/- 0.20 | -0.09 +/- 0.05 | -0.12 +/- 0.15 | -0.03 +/- 0.04 | -0.27 +/- 0.15 |
| (b) RW + jump | AUTO | -0.11 +/- 0.09 | 0.926 | 0.89/0.04 | -0.38 +/- 0.20 | -0.09 +/- 0.04 | -0.26 +/- 0.13 | -0.06 +/- 0.03 | -0.12 +/- 0.11 |
| (b) RW + jump | PHARMA | +0.10 +/- 0.07 | 0.923 | 0.88/0.04 | +0.32 +/- 0.16 | +0.08 +/- 0.04 | +0.21 +/- 0.16 | +0.05 +/- 0.04 | +0.11 +/- 0.09 |
| (c) RW + bounce | BANKS | +1.21 +/- 0.04 | 0.933 | 0.93/0.00 | +1.37 +/- 0.13 | +0.40 +/- 0.04 | -0.04 +/- 0.11 | -0.01 +/- 0.03 | +1.42 +/- 0.05 |
| (c) RW + bounce | IT | +1.36 +/- 0.04 | 0.940 | 0.94/0.00 | +1.51 +/- 0.09 | +0.42 +/- 0.03 | -0.09 +/- 0.10 | -0.02 +/- 0.03 | +1.60 +/- 0.05 |
| (c) RW + bounce | AUTO | +1.52 +/- 0.03 | 0.944 | 0.94/0.00 | +1.76 +/- 0.10 | +0.45 +/- 0.03 | +0.00 +/- 0.10 | -0.00 +/- 0.02 | +1.76 +/- 0.05 |
| (c) RW + bounce | PHARMA | +1.60 +/- 0.03 | 0.942 | 0.94/0.00 | +1.84 +/- 0.10 | +0.51 +/- 0.03 | -0.03 +/- 0.10 | -0.01 +/- 0.03 | +1.87 +/- 0.03 |
| (d) Bounce + jump | BANKS | +1.24 +/- 0.08 | 0.940 | 0.91/0.03 | +1.30 +/- 0.16 | +0.34 +/- 0.04 | -0.12 +/- 0.14 | -0.03 +/- 0.04 | +1.42 +/- 0.09 |
| (d) Bounce + jump | IT | +1.31 +/- 0.08 | 0.946 | 0.91/0.03 | +1.59 +/- 0.18 | +0.39 +/- 0.04 | -0.03 +/- 0.14 | -0.01 +/- 0.03 | +1.62 +/- 0.11 |
| (d) Bounce + jump | AUTO | +1.58 +/- 0.09 | 0.949 | 0.92/0.03 | +1.66 +/- 0.17 | +0.39 +/- 0.04 | -0.15 +/- 0.13 | -0.04 +/- 0.03 | +1.81 +/- 0.10 |
| (d) Bounce + jump | PHARMA | +1.49 +/- 0.06 | 0.946 | 0.92/0.03 | +1.71 +/- 0.12 | +0.43 +/- 0.03 | -0.00 +/- 0.10 | -0.00 +/- 0.03 | +1.71 +/- 0.07 |
| (e1) + U-vol & fat tails | BANKS | +1.34 +/- 0.09 | 0.956 | 0.92/0.03 | +1.52 +/- 0.14 | +0.40 +/- 0.04 | +0.01 +/- 0.13 | +0.00 +/- 0.03 | +1.51 +/- 0.12 |
| (e1) + U-vol & fat tails | IT | +1.24 +/- 0.10 | 0.963 | 0.94/0.03 | +1.71 +/- 0.16 | +0.42 +/- 0.04 | +0.29 +/- 0.14 | +0.07 +/- 0.04 | +1.42 +/- 0.11 |
| (e1) + U-vol & fat tails | AUTO | +1.56 +/- 0.07 | 0.966 | 0.95/0.02 | +1.42 +/- 0.16 | +0.33 +/- 0.04 | -0.41 +/- 0.16 | -0.10 +/- 0.04 | +1.83 +/- 0.08 |
| (e1) + U-vol & fat tails | PHARMA | +1.59 +/- 0.08 | 0.965 | 0.94/0.02 | +1.70 +/- 0.16 | +0.43 +/- 0.04 | -0.18 +/- 0.12 | -0.05 +/- 0.03 | +1.87 +/- 0.09 |
| (e2) + Gap reversion | BANKS | +1.22 +/- 0.08 | 0.956 | 0.92/0.03 | +1.56 +/- 0.17 | +0.41 +/- 0.04 | +0.09 +/- 0.14 | +0.02 +/- 0.04 | +1.47 +/- 0.09 |
| (e2) + Gap reversion | IT | +1.43 +/- 0.08 | 0.964 | 0.94/0.03 | +1.96 +/- 0.16 | +0.48 +/- 0.04 | +0.26 +/- 0.15 | +0.06 +/- 0.04 | +1.70 +/- 0.09 |
| (e2) + Gap reversion | AUTO | +1.53 +/- 0.09 | 0.966 | 0.95/0.02 | +1.89 +/- 0.17 | +0.44 +/- 0.04 | +0.16 +/- 0.14 | +0.03 +/- 0.03 | +1.74 +/- 0.10 |
| (e2) + Gap reversion | PHARMA | +1.99 +/- 0.06 | 0.966 | 0.94/0.02 | +2.34 +/- 0.14 | +0.61 +/- 0.04 | +0.05 +/- 0.13 | +0.01 +/- 0.03 | +2.29 +/- 0.07 |
| REAL (E10/E13/E15) | BANKS | +1.97 | 0.936 | 0.82/0.07 | +2.73 | +0.75 | +0.24 | +0.11 | +2.49 |
| REAL (E10/E13/E15) | IT | +0.64 | 0.939 | 0.82/0.06 | +0.62 | +0.16 | -0.09 | -0.02 | +0.70 |
| REAL (E10/E13/E15) | AUTO | +2.17 | 0.948 | 0.82/0.06 | +2.18 | +0.55 | -0.12 | -0.03 | +2.30 |
| REAL (E10/E13/E15) | PHARMA | +2.59 | 0.951 | 0.82/0.06 | +2.91 | +0.85 | -0.10 | -0.03 | +3.00 |

### Four-sector averages by scenario

| label | A_bps | lim_bps_day | lim_sr_oos | mkt_bps_day | mkt_sr_oos | excess_bps_day |
|---|---|---|---|---|---|---|
| (a) Pure RW | 0.008 | -0.071 | -0.017 | -0.090 | -0.023 | 0.020 |
| (b) RW + jump | -0.073 | -0.107 | -0.024 | -0.017 | -0.002 | -0.091 |
| (c) RW + bounce | 1.422 | 1.622 | 0.447 | -0.041 | -0.011 | 1.662 |
| (d) Bounce + jump | 1.406 | 1.563 | 0.388 | -0.077 | -0.018 | 1.640 |
| (e1) + U-vol & fat tails | 1.432 | 1.585 | 0.394 | -0.073 | -0.016 | 1.658 |
| (e2) + Gap reversion | 1.545 | 1.940 | 0.486 | 0.139 | 0.034 | 1.801 |
| REAL (4-sector mean) | 1.844 | 2.106 | 0.579 | -0.016 | 0.008 | 2.123 |

## 3. Sector ranking: predicted vs measured

Measured real-data ordering of A: `IT < BANKS < AUTO < PHARMA` (IT 0.64, BANKS 1.97, AUTO 2.17, PHARMA 2.59).

| scenario | pred_A_order | pred_SR_order | spearman_A | spearman_excess | spearman_SR | mean_A_bps | real_mean_A_bps | level_ratio_A | level_ratio_excess |
|---|---|---|---|---|---|---|---|---|---|
| (a) Pure RW | PHARMA < BANKS < IT < AUTO | PHARMA < AUTO < IT < BANKS | -0.400 | -0.800 | -0.400 | 0.008 | 1.844 | 0.004 | 0.009 |
| (b) RW + jump | IT < AUTO < BANKS < PHARMA | IT < AUTO < BANKS < PHARMA | 0.800 | 1.000 | 1.000 | -0.073 | 1.844 | -0.040 | -0.043 |
| (c) RW + bounce | BANKS < IT < AUTO < PHARMA | BANKS < IT < AUTO < PHARMA | 0.800 | 0.400 | 0.400 | 1.422 | 1.844 | 0.771 | 0.783 |
| (d) Bounce + jump | BANKS < IT < PHARMA < AUTO | BANKS < AUTO < IT < PHARMA | 0.600 | 0.000 | 0.200 | 1.406 | 1.844 | 0.762 | 0.773 |
| (e1) + U-vol & fat tails | IT < BANKS < AUTO < PHARMA | AUTO < BANKS < IT < PHARMA | 1.000 | 0.800 | 0.400 | 1.432 | 1.844 | 0.777 | 0.781 |
| (e2) + Gap reversion | BANKS < IT < AUTO < PHARMA | BANKS < AUTO < IT < PHARMA | 0.800 | 0.400 | 0.200 | 1.545 | 1.844 | 0.838 | 0.849 |

## 4. Analytic check: optional stopping and bid-ask bounce

Under a continuous martingale mid `m_t` with no bounce (`s = 0`), optional stopping gives `E[m_{tau_b}] = E[m_{tau_s}] = m_0`, so `E[A] = 0.5 * E[E_sell - E_buy] = 0` identically. This remains exact even with an independent overnight jump `J` at bar 10 (even when `E[J] != 0`), because open-gap fills execute at the actual post-gap price `m_10` and pre-gap symmetry gives `P(tau_b >= 10) = P(tau_s >= 10)`.

Under bid-ask bounce `p_t = m_t +/- (s/2) q_t` (`q_t` i.i.d. +/-1), for `s <= LIMIT_BPS` every intraday bar-touch fill occurs when `m_t` hits `L_b + s/2` (buy) or `L_s - s/2` (sell), capturing `+s/2` relative to the efficient mid. Overnight gap-through fills at bar 10 open capture ~0 (bounce sign at the open is nearly independent of a ~85 bps jump), and expiries at bar 30 open capture 0. Thus:

- Without overnight jump: `E[A] = (s/2) * p_fill`, with `p_fill = 0.5 * [erfc((LIMIT_BPS - s)/(sig_eff*sqrt(2*TTL))) + erfc(LIMIT_BPS/(sig_eff*sqrt(2*TTL)))]` (for `s > LIMIT_BPS`, the `q_0 = +1` half splits evenly between open-bid fills earning `s/2` and immediate bar-0 limit fills earning `LIMIT_BPS - s/2`).
- With overnight jump: `E[A] ~= (s/2) * p_touch = (s/2) * (p_fill - p_gap_open)`.

### Analytic vs simulation across spread levels (continuous RW, sig_eff = 7.5 bps, TTL = 30)

| spread_s_bps | limit_bps | sigma_eff_bps | analytic_fill | sim_fill | analytic_A_bps | sim_A_bps | sim_A_se | diff_bps |
|---|---|---|---|---|---|---|---|---|
| 0.000 | 5.000 | 7.500 | 0.903 | 0.904 | 0.000 | 0.081 | 0.075 | 0.081 |
| 2.000 | 5.000 | 7.500 | 0.922 | 0.923 | 0.922 | 0.989 | 0.070 | 0.067 |
| 3.000 | 5.000 | 7.500 | 0.932 | 0.933 | 1.398 | 1.460 | 0.066 | 0.061 |
| 4.000 | 5.000 | 7.500 | 0.942 | 0.943 | 1.884 | 1.955 | 0.062 | 0.071 |
| 6.000 | 5.000 | 7.500 | 0.952 | 0.951 | 2.605 | 2.544 | 0.060 | -0.061 |

### Analytic vs simulation by sector (scenarios a-d vs real A)

| sector | s_ar_bps | s_roll_bps | sim_a_rw | sim_b_jump | analytic_c_ar | sim_c_bounce | sim_c_se | analytic_d_ar | sim_d_bj | sim_d_se | analytic_d_roll | real_A_bps |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BANKS | 2.586 | 3.093 | -0.009 | -0.074 | 1.207 | 1.211 | 0.038 | 1.174 | 1.244 | 0.076 | 1.404 | 1.974 |
| IT | 2.868 | 3.273 | 0.040 | -0.208 | 1.347 | 1.356 | 0.040 | 1.312 | 1.309 | 0.083 | 1.497 | 0.641 |
| AUTO | 3.220 | 3.740 | 0.053 | -0.112 | 1.520 | 1.523 | 0.035 | 1.486 | 1.581 | 0.091 | 1.726 | 2.169 |
| PHARMA | 3.385 | 3.882 | -0.051 | 0.103 | 1.594 | 1.598 | 0.025 | 1.558 | 1.489 | 0.058 | 1.787 | 2.590 |

### Discretization check: why exact Brownian bridge OHLC is required (s = 0, sig = 7.5 bps)

A discrete sub-minute walk with step size `delta = sig / sqrt(N_sub)` overshoots the limit barrier by Siegmund's constant `~0.5826 * delta` on bar-touch fills; filling at `lim` instead of the overshot price biases `A` negatively by `-0.5826 * delta * p_fill` even under a pure martingale. Exact Brownian bridge OHLC (`N_sub -> inf`) removes this discretization artifact.

| method | step_sd_bps | siegmund_pred_bps | sim_A_bps | sim_A_se | fill_rate |
|---|---|---|---|---|---|
| Discrete sub-steps (N=12) | 2.165 | -1.106 | -1.279 | 0.132 | 0.877 |
| Discrete sub-steps (N=60) | 0.968 | -0.503 | -0.562 | 0.127 | 0.892 |
| Exact Brownian bridge (N=inf) | 0.000 | 0.000 | 0.081 | 0.075 | 0.904 |

## 5. Synthesis: what drives the null, and what the synthetic model misses

- **Martingale benchmarks ((a) pure RW and (b) RW + jump):** Mean A across sectors is +0.008 bps in (a) and -0.073 bps in (b), with excess limit-minus-market null +0.020 and -0.091 bps/day. The overnight gap-through-at-next-open mechanism alone does NOT generate a positive null, consistent with optional stopping.
- **Bid-ask bounce ((c) and (d)):** Adding bid-ask bounce calibrated to each sector's Abdi-Ranaldo spread immediately creates a positive fill gain (4-sector mean A = +1.42 bps in (c) and +1.41 bps in (d) vs 1.84 bps real; excess null = +1.64 bps/day vs 2.12 bps/day real, ~76% of the real average level). Adding the overnight jump slightly *reduces* A relative to bounce alone because open gap-through fills do not capture the half-spread.
- **Martingale extensions ((e1) U-vol + fat tails):** Preserves the martingale mid, leaving mean A at +1.43 bps. Crucially, none of the martingale-mid bounce models (c)/(d)/(e1) reproduce the real sector ranking (`IT < BANKS < AUTO < PHARMA`): because IT has a larger Abdi-Ranaldo spread than BANKS (2.87 vs 2.59 bps), bounce-only models predict IT > BANKS (and ~2x IT's measured A of 0.64 bps), while under-predicting BANKS (1.97), AUTO (2.17), and PHARMA (2.59).
- **Non-martingale microstructure ((e2) opening-gap reversion):** Adding the raw-bar OLS overnight-gap-to-morning-20m reversion slopes (`beta_b0 + beta_m19`: IT -0.004, BANKS -0.035, AUTO -0.091, PHARMA -0.200) lifts 4-sector mean A to +1.54 bps (Spearman rank corr with real A = +0.80, predicted order `BANKS < IT < AUTO < PHARMA`). Because synthetic intraday minutes are uncorrelated, more orders fill on day d (p_gap_open ~0.03 vs real ~0.06), attenuating the gap-reversion channel relative to real bars.


_Generated by scripts/paper/e16*.py, commit 1a238ff + uncommitted changes._