> **Archived; not regenerated.** This manifest was built in the pre-publication development
> repository, and commit `585b461` below refers to that repository, not to this one. It is
> kept because it records the SHA-256 prefixes of the 12-bank panel (`data/panel/panel.npz`)
> and of the untracked intermediates (`*.parquet`, `*.pkl`, `*.log`) from the original run.
> It predates E16–E18. The current manifest of this repository is [`MANIFEST.md`](MANIFEST.md).

# Paper outputs manifest

Built 2026-11-24 14:31; commit 585b461 + uncommitted changes.

## Scripts

| file | sha256 (12) |
|---|---|
| scripts/paper/classical_common.py | bdefd2c7f76b |
| scripts/paper/common.py | b0fb3d7aec6a |
| scripts/paper/e10_limit_entry.py | 77b5871c34ef |
| scripts/paper/e11_close_execution.py | d78c1bb005da |
| scripts/paper/e12_m4_panel.py | 0ca144764f68 |
| scripts/paper/e13_null_sectors.py | 264ffc02eb8d |
| scripts/paper/e14_surface.py | f354ccba6f43 |
| scripts/paper/e15_fill_spread.py | 4178c176366d |
| scripts/paper/e1_term_structure.py | c41a283b1e4d |
| scripts/paper/e2_inference.py | 4eaeff0d092e |
| scripts/paper/e3_tb_walkforward.py | 0bcbd2c3b9b9 |
| scripts/paper/e4_classical_placebos.py | 7558c538afb5 |
| scripts/paper/e5_sectors.py | 22de58f8edff |
| scripts/paper/e6_factor_attribution.py | 88ce7658be2e |
| scripts/paper/e7_futures.py | a13d0b5d75c9 |
| scripts/paper/e8_residual_ml.py | 5fbba4d39395 |
| scripts/paper/e9_forward.py | 6e4971b729a3 |
| scripts/paper/fetch_cm_bhav.py | 4fa3d0487a20 |
| scripts/paper/fetch_fo_bhav.py | 2f0db79f8836 |
| scripts/paper/fetch_paper_data.py | c15e8e4d52e4 |
| scripts/paper/fig_null.py | c71acb19b62f |
| scripts/paper/make_sector_config.py | 59301fd90338 |
| scripts/paper/manifest.py | 9f87ea331f51 |

## Key inputs

| file | sha256 (12) |
|---|---|
| data/panel/panel.npz | 7caf75a5e112 |
| configs/sectors.yaml | fae52a39edf2 |

## Outputs

| file | bytes | modified | sha256 (12) |
|---|---|---|---|
| runs/paper/e1/report.md | 5617 | 2026-11-23 16:53 | 488a18c48cb3 |
| runs/paper/e1/table.csv | 9961 | 2026-11-23 16:53 | fa5ff9202347 |
| runs/paper/e1/term_structure.png | 108916 | 2026-11-23 16:53 | 484e9a9f0ba0 |
| runs/paper/e10/entry_decomposition.csv | 2671 | 2026-11-23 17:48 | 9f5b56e4b838 |
| runs/paper/e10/report.md | 2286 | 2026-11-23 17:48 | 2f40562a0224 |
| runs/paper/e10/shuffle_runs.csv | 238882 | 2026-11-23 17:48 | 4aabeef062ad |
| runs/paper/e11/daily_net.csv | 128305 | 2026-11-23 17:48 | 513f229b8eb5 |
| runs/paper/e11/execution.csv | 1928 | 2026-11-23 17:48 | 4513df413f14 |
| runs/paper/e11/report.md | 1971 | 2026-11-23 17:48 | 1790ae7efebe |
| runs/paper/e12/daily.pkl | 138969 | 2026-11-24 13:16 | 3ca5e49ed716 |
| runs/paper/e12/folds.parquet | 17413 | 2026-11-24 13:16 | bdf144e85080 |
| runs/paper/e12/report.md | 2000 | 2026-11-24 13:16 | 93c92772d7a3 |
| runs/paper/e12.log | 3799 | 2026-11-24 13:16 | 8917237052b3 |
| runs/paper/e13/report.md | 1330 | 2026-11-24 12:12 | a566cedcf696 |
| runs/paper/e13/shuffle_runs.csv | 133830 | 2026-11-24 12:12 | 756b2fe8627f |
| runs/paper/e13/table.csv | 1559 | 2026-11-24 12:12 | 307abe832506 |
| runs/paper/e13.log | 3836 | 2026-11-24 12:12 | 03572471b3bb |
| runs/paper/e14/report.md | 6957 | 2026-11-24 14:26 | 6944630047e4 |
| runs/paper/e14/summary.csv | 5013 | 2026-11-24 14:26 | 01c159f7593e |
| runs/paper/e14/surface.csv | 63317 | 2026-11-24 14:26 | 6d5531c166fd |
| runs/paper/e14.log | 9424 | 2026-11-24 14:26 | fd1e06cd7949 |
| runs/paper/e15/report.md | 6981 | 2026-11-24 14:26 | 36ff9e6ddd98 |
| runs/paper/e15/sectors.csv | 1167 | 2026-11-24 14:26 | df2eaa0cd487 |
| runs/paper/e15/stocks.csv | 7607 | 2026-11-24 14:26 | b5f3f4defe42 |
| runs/paper/e15.log | 9408 | 2026-11-24 14:26 | d4c9cf1a8f4f |
| runs/paper/e2/classical_daily_net.parquet | 1468672 | 2026-11-23 16:54 | 69506e4689b3 |
| runs/paper/e2/m5_tb_daily_net.parquet | 637676 | 2026-11-23 16:54 | 215fadd90942 |
| runs/paper/e2/report.md | 3567 | 2026-11-23 16:54 | dd57edb18749 |
| runs/paper/e3/folds.csv | 5420 | 2026-11-23 17:20 | d1962fe7b339 |
| runs/paper/e3/grid.csv | 1036 | 2026-11-23 17:20 | 959b7a1de21f |
| runs/paper/e3/report.md | 6663 | 2026-11-23 17:20 | c40494cce078 |
| runs/paper/e3/test_scores.parquet | 95480516 | 2026-11-23 17:20 | 326b0fae1135 |
| runs/paper/e3/trades.parquet | 1868910 | 2026-11-23 17:20 | 01d04aa950d0 |
| runs/paper/e4/break.csv | 1119 | 2026-11-23 17:41 | 7af0fe01c979 |
| runs/paper/e4/decision_bar.csv | 2025 | 2026-11-23 17:21 | 80f867855e78 |
| runs/paper/e4/report.md | 2683 | 2026-11-23 17:41 | d341899f6c27 |
| runs/paper/e4/shuffle_null.csv | 15816 | 2026-11-23 17:40 | 248cf7e8ebbf |
| runs/paper/e5/books.csv | 3602 | 2026-11-23 16:23 | 574088ac2e11 |
| runs/paper/e5/books_intersection.csv | 3611 | 2026-11-23 16:23 | c43496102221 |
| runs/paper/e5/break_split.csv | 5806 | 2026-11-23 16:23 | cd4c87bd78e2 |
| runs/paper/e5/cleaning.csv | 3549 | 2026-11-23 16:23 | 96f0c1d0fcb1 |
| runs/paper/e5/corporate_actions.csv | 2 | 2026-11-23 16:23 | 7eb70257593d |
| runs/paper/e5/coverage.csv | 364 | 2026-11-23 16:23 | a9d3c07ce50d |
| runs/paper/e5/ic.csv | 877 | 2026-11-23 16:23 | 4570016344ea |
| runs/paper/e5/ic_intersection.csv | 880 | 2026-11-23 16:23 | bc345745c49d |
| runs/paper/e5/report.md | 15865 | 2026-11-23 16:23 | 65b24467d532 |
| runs/paper/e6/attribution.csv | 3471 | 2026-11-23 17:41 | 952eaec901ea |
| runs/paper/e6/report.md | 2666 | 2026-11-23 17:41 | a07d31c612f0 |
| runs/paper/e7/carry.csv | 286 | 2026-11-23 17:41 | d8bac1dbede2 |
| runs/paper/e7/carry_by_bank.csv | 594 | 2026-11-23 17:41 | d4cdc1521e68 |
| runs/paper/e7/close_gap.csv | 231 | 2026-11-23 17:41 | 6f0200dd890b |
| runs/paper/e7/liquidity.csv | 471 | 2026-11-23 17:41 | 07e82c105a62 |
| runs/paper/e7/report.md | 2224 | 2026-11-23 17:41 | 34db6a632102 |
| runs/paper/e7/tracking.csv | 353 | 2026-11-23 17:41 | ac7ae53a892b |
| runs/paper/e7/tracking_pairs.csv | 116785 | 2026-11-23 17:41 | b87f391c604b |
| runs/paper/e8/ic.csv | 399 | 2026-11-23 17:43 | 56b00d4feb1e |
| runs/paper/e8/report.md | 3497 | 2026-11-23 17:43 | 2403670eed0b |
| runs/paper/e8/trading.csv | 3347 | 2026-11-23 17:43 | bb908ab9cf2d |
| runs/paper/e9/forward.csv | 679 | 2026-11-23 17:45 | 48cbddc746f5 |
| runs/paper/e9/forward_daily.csv | 1235 | 2026-11-23 17:45 | 20b262a5d222 |
| runs/paper/e9/report.md | 2488 | 2026-11-23 17:45 | 6ec6cf932040 |
| runs/paper/fig_null.png | 55770 | 2026-11-24 14:28 | 114850286f87 |
