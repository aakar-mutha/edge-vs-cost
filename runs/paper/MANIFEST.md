# Paper outputs manifest

Built 2026-12-03 16:57; commit 021ccec.

## Scripts

| file | sha256 (12) |
|---|---|
| scripts/paper/classical_common.py | 67ac7d9446bb |
| scripts/paper/common.py | b0fb3d7aec6a |
| scripts/paper/e10_limit_entry.py | c5f13980fbb2 |
| scripts/paper/e11_close_execution.py | 9352ae441b8b |
| scripts/paper/e12_m4_panel.py | 367ce7ae772a |
| scripts/paper/e13_null_sectors.py | 5621c052111d |
| scripts/paper/e14_surface.py | 6e49f41e6ab0 |
| scripts/paper/e15_fill_spread.py | 37ec4425e946 |
| scripts/paper/e16_synthetic_null.py | e3c33fb58f51 |
| scripts/paper/e17_fill_decomposition.py | 2dfd5e1a43ab |
| scripts/paper/e18_skipbar_decay.py | 4fdf178a3b91 |
| scripts/paper/e1_term_structure.py | 50e7a013e0e0 |
| scripts/paper/e2_inference.py | 7973855937fb |
| scripts/paper/e3_tb_walkforward.py | 7f7ab1639ada |
| scripts/paper/e4_classical_placebos.py | 1c628a59a502 |
| scripts/paper/e5_sectors.py | 0fb0bc8d7791 |
| scripts/paper/e6_factor_attribution.py | 2e1e4b684a2e |
| scripts/paper/e7_futures.py | 6c79ba16c985 |
| scripts/paper/e8_residual_ml.py | d258f259f4ac |
| scripts/paper/e9_forward.py | 61bfb58859c9 |
| scripts/paper/fetch_cm_bhav.py | d8206ef2c30a |
| scripts/paper/fetch_fo_bhav.py | 2039d58b2ddd |
| scripts/paper/fetch_paper_data.py | 79485f6a1bd9 |
| scripts/paper/fig_null.py | 6698dd4bd84c |
| scripts/paper/make_sector_config.py | ee663441c533 |
| scripts/paper/manifest.py | a02577af12bf |
| scripts/paper/run_all.py | 87512a093d6b |
| scripts/paper/verify_paper_numbers.py | b8e6d821e326 |
| scripts/classical_daily.py | ac308ebe9bf2 |
| scripts/m5_split_baseline.py | d589e8901a4d |

## Configs

| file | sha256 (12) |
|---|---|
| configs/base.yaml | e553fe23a0a7 |
| configs/corporate_actions.csv | b920923f6f2b |
| configs/sectors.yaml | fae52a39edf2 |

## Engine

| file | sha256 (12) |
|---|---|
| cpp/engine.cpp | 5b97ec01a0c5 |
| cpp/engine.h | bd6f77faa947 |
| src/edge_vs_cost/engine.py | da0963359507 |

## Paper

| file | sha256 (12) |
|---|---|
| docs/paper/main.tex | 7a15f1edb1fb |
| docs/paper/fig_null.tex | b478bf58a0d2 |
| docs/paper/references.bib | 712c636ca42e |
| docs/paper/preregistration_2026-12-07.md | 3526920db101 |
| docs/paper/preregistration_2026-12-07.sha256 | c6a80d34383f |
| docs/DATA_AVAILABILITY.md | 81a4b00c1313 |
| docs/PREREGISTRATION_GUIDE.md | 00960127bc9d |

## Key inputs

| file | sha256 (12) |
|---|---|
| data/panel/panel.npz | absent (local vendor data) |
| configs/sectors.yaml | fae52a39edf2 |

## Outputs

| file | bytes | modified | sha256 (12) |
|---|---|---|---|
| runs/paper/e1/report.md | 5617 | 2026-12-03 16:07 | 488a18c48cb3 |
| runs/paper/e1/table.csv | 9961 | 2026-12-03 16:07 | fa5ff9202347 |
| runs/paper/e1/term_structure.png | 108916 | 2026-12-03 16:07 | 484e9a9f0ba0 |
| runs/paper/e10/entry_decomposition.csv | 2671 | 2026-12-03 16:07 | 9f5b56e4b838 |
| runs/paper/e10/report.md | 2286 | 2026-12-03 16:07 | 2f40562a0224 |
| runs/paper/e10/shuffle_runs.csv | 238882 | 2026-12-03 16:07 | 4aabeef062ad |
| runs/paper/e11/daily_net.csv | 128305 | 2026-12-03 16:07 | 513f229b8eb5 |
| runs/paper/e11/execution.csv | 1928 | 2026-12-03 16:07 | 4513df413f14 |
| runs/paper/e11/report.md | 1971 | 2026-12-03 16:07 | 1790ae7efebe |
| runs/paper/e12/report.md | 2000 | 2026-12-03 16:07 | 93c92772d7a3 |
| runs/paper/e13/report.md | 1330 | 2026-12-03 16:07 | a566cedcf696 |
| runs/paper/e13/shuffle_runs.csv | 133830 | 2026-12-03 16:07 | 756b2fe8627f |
| runs/paper/e13/table.csv | 1559 | 2026-12-03 16:07 | 307abe832506 |
| runs/paper/e14/report.md | 6957 | 2026-12-03 16:07 | 6944630047e4 |
| runs/paper/e14/summary.csv | 5013 | 2026-12-03 16:07 | 01c159f7593e |
| runs/paper/e14/surface.csv | 63317 | 2026-12-03 16:07 | 6d5531c166fd |
| runs/paper/e15/report.md | 6981 | 2026-12-03 16:07 | 36ff9e6ddd98 |
| runs/paper/e15/sectors.csv | 1167 | 2026-12-03 16:08 | df2eaa0cd487 |
| runs/paper/e15/stocks.csv | 7607 | 2026-12-03 16:08 | b5f3f4defe42 |
| runs/paper/e16/analytic_sectors.csv | 1092 | 2026-12-03 16:08 | d18aa3d4189f |
| runs/paper/e16/analytic_sweep.csv | 735 | 2026-12-03 16:08 | 2c2dec6f34dc |
| runs/paper/e16/calibration.csv | 1243 | 2026-12-03 16:08 | 41eb1471cb77 |
| runs/paper/e16/discretization_check.csv | 414 | 2026-12-03 16:08 | ef885e27020b |
| runs/paper/e16/ranking.csv | 1331 | 2026-12-03 16:08 | 7422ca890e57 |
| runs/paper/e16/real_targets.csv | 1229 | 2026-12-03 16:08 | f79c44aba5a1 |
| runs/paper/e16/replications.csv | 182064 | 2026-12-03 16:08 | e51fbca08d92 |
| runs/paper/e16/report.md | 13643 | 2026-12-03 16:08 | 162f35404661 |
| runs/paper/e16/summary.csv | 14877 | 2026-12-03 16:08 | 23d6aabbfaa8 |
| runs/paper/e17/decomposition.csv | 12822 | 2026-12-03 16:08 | afe14a6ac23e |
| runs/paper/e17/interpretation.csv | 9037 | 2026-12-03 16:08 | b7ede95ddc68 |
| runs/paper/e17/markouts.csv | 88471 | 2026-12-03 16:08 | 2801e196a837 |
| runs/paper/e17/reconciliation.csv | 546 | 2026-12-03 16:08 | 1c0c96815f95 |
| runs/paper/e17/report.md | 44176 | 2026-12-03 16:08 | 5edf116d64d7 |
| runs/paper/e18/bounce.csv | 8470 | 2026-12-03 16:08 | dc309905dcc0 |
| runs/paper/e18/bounce_by_minute.csv | 5915 | 2026-12-03 16:08 | 71fe276a0e8a |
| runs/paper/e18/decay.csv | 48880 | 2026-12-03 16:08 | 226d997c34dc |
| runs/paper/e18/decay.png | 168202 | 2026-12-03 16:08 | c5f02a02bfe1 |
| runs/paper/e18/pnl_legs.csv | 4871 | 2026-12-03 16:08 | 87c8dc329d19 |
| runs/paper/e18/report.md | 23797 | 2026-12-03 16:08 | 5962886a173e |
| runs/paper/e18/skipbar.csv | 10981 | 2026-12-03 16:08 | 37d7c94a165c |
| runs/paper/e2/report.md | 3567 | 2026-12-03 16:08 | dd57edb18749 |
| runs/paper/e3/folds.csv | 5420 | 2026-12-03 16:08 | d1962fe7b339 |
| runs/paper/e3/grid.csv | 1036 | 2026-12-03 16:08 | 959b7a1de21f |
| runs/paper/e3/report.md | 6663 | 2026-12-03 16:08 | c40494cce078 |
| runs/paper/e4/break.csv | 1119 | 2026-12-03 16:08 | 7af0fe01c979 |
| runs/paper/e4/decision_bar.csv | 2025 | 2026-12-03 16:08 | 80f867855e78 |
| runs/paper/e4/report.md | 2683 | 2026-12-03 16:08 | d341899f6c27 |
| runs/paper/e4/shuffle_null.csv | 15816 | 2026-12-03 16:08 | 248cf7e8ebbf |
| runs/paper/e5/books.csv | 3602 | 2026-12-03 16:08 | 574088ac2e11 |
| runs/paper/e5/books_intersection.csv | 3611 | 2026-12-03 16:08 | c43496102221 |
| runs/paper/e5/break_split.csv | 5806 | 2026-12-03 16:08 | cd4c87bd78e2 |
| runs/paper/e5/cleaning.csv | 3549 | 2026-12-03 16:08 | 96f0c1d0fcb1 |
| runs/paper/e5/corporate_actions.csv | 2 | 2026-12-03 16:08 | 7eb70257593d |
| runs/paper/e5/coverage.csv | 364 | 2026-12-03 16:08 | a9d3c07ce50d |
| runs/paper/e5/ic.csv | 877 | 2026-12-03 16:08 | 4570016344ea |
| runs/paper/e5/ic_intersection.csv | 880 | 2026-12-03 16:08 | bc345745c49d |
| runs/paper/e5/report.md | 15865 | 2026-12-03 16:08 | 65b24467d532 |
| runs/paper/e6/attribution.csv | 3471 | 2026-12-03 16:08 | 952eaec901ea |
| runs/paper/e6/report.md | 2666 | 2026-12-03 16:08 | a07d31c612f0 |
| runs/paper/e7/carry.csv | 286 | 2026-12-03 16:08 | d8bac1dbede2 |
| runs/paper/e7/carry_by_bank.csv | 594 | 2026-12-03 16:08 | d4cdc1521e68 |
| runs/paper/e7/close_gap.csv | 231 | 2026-12-03 16:08 | 6f0200dd890b |
| runs/paper/e7/liquidity.csv | 471 | 2026-12-03 16:08 | 07e82c105a62 |
| runs/paper/e7/report.md | 2224 | 2026-12-03 16:08 | 34db6a632102 |
| runs/paper/e7/tracking.csv | 353 | 2026-12-03 16:08 | ac7ae53a892b |
| runs/paper/e7/tracking_pairs.csv | 116785 | 2026-12-03 16:08 | b87f391c604b |
| runs/paper/e8/ic.csv | 399 | 2026-12-03 16:08 | 56b00d4feb1e |
| runs/paper/e8/report.md | 3497 | 2026-12-03 16:08 | 2403670eed0b |
| runs/paper/e8/trading.csv | 3347 | 2026-12-03 16:08 | bb908ab9cf2d |
| runs/paper/e9/forward.csv | 679 | 2026-12-03 16:08 | 48cbddc746f5 |
| runs/paper/e9/forward_daily.csv | 1235 | 2026-12-03 16:08 | 20b262a5d222 |
| runs/paper/e9/report.md | 2488 | 2026-12-03 16:08 | 6ec6cf932040 |
| runs/paper/fig_null.png | 69274 | 2026-12-03 16:08 | 013ba7e7bd1d |
| runs/paper/MANIFEST_dev_2026-11-24.md | 6572 | 2026-12-03 16:40 | cfe2f43d44a6 |
