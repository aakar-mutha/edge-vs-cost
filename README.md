# Random Scores Earn a Sharpe of 0.75

### A Permutation Audit for Bar-Level Backtests, and the Edge-versus-Cost Gap in NSE Equities

**Aakar Mutha** · replication package

[![CI](https://github.com/aakar-mutha/edge-vs-cost/actions/workflows/ci.yml/badge.svg)](https://github.com/aakar-mutha/edge-vs-cost/actions/workflows/ci.yml)
[![Code: MIT](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE-CODE)
[![Text: CC BY 4.0](https://img.shields.io/badge/text-CC%20BY%204.0-lightgrey.svg)](LICENSE-TEXT)
[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.XXXXXXX-blue.svg)](https://doi.org/10.5281/zenodo.XXXXXXX) <!-- TODO: replace with the Zenodo DOI minted from the v1.0.0 GitHub release -->

---

## Overview

This repository is the replication package for the paper (manuscript:
[`docs/paper/main.tex`](docs/paper/main.tex)).

The paper runs a cheap audit on its own backtests. Each day it randomly permutes the
scores across stocks and re-runs the backtest unchanged, which gives the Sharpe ratio the
simulator produces when there is no signal. For a daily reversal book entered with passive
limit orders that fill when a 1-minute bar touches the limit, 200 permutations earn a mean
out-of-sample gross Sharpe of **0.75** on 12 NSE banks. That is nearly half of the actual
book's 1.60, which sits only at the 93rd percentile of the null (*p* = 0.075). Under market
entry the same null is 0.11. The artifact reproduces on 36 unseen non-bank F&O stocks. Its
size is the simulator's per-order fill gain times turnover, and synthetic bars with a
bid-ask bounce derive most of it (E16).

With the artifact removed, the one surviving signal, a 15:19 cross-sectional reversal,
clears the 6.5 bps reference cost only marginally. It falls short of the real
statutory-plus-brokerage floor for cash delivery (23.76 bps), and leaves about 1.3 bps for
spread and impact under stock futures (6.58 bps floor). NSE's 7 December 2026
closing-session revision provides a **pre-registered A–B–A natural experiment** for the
closing-window mechanism.

The package follows the [AEA / Social Science Data Editors](https://social-science-data-editors.github.io/template_README/)
template README.

---

## Quickstart (no vendor data required)

Everything in this section runs on a clean machine with **no Kotak Neo credentials and no
NSE downloads**. It builds the engine, runs the unit tests, regenerates the synthetic
benchmark, and checks the paper's numbers against the precomputed reports in
[`runs/paper/`](runs/paper/).

```bash
# 0. Clone
git clone https://github.com/aakar-mutha/edge-vs-cost.git
cd edge-vs-cost

# 1. Build the C++ execution engine
make -C cpp                  # Linux / macOS (g++ or clang++)
cpp\build.bat                # Windows (MSVC Build Tools, x64), run from cmd

# 2. Install the locked Python environment (Python 3.12, uv >= 0.8)
uv sync --locked --extra dev

# 3. Unit tests
uv run pytest -q

# 4. Fast synthetic replication + verification of the paper's numbers
uv run python scripts/paper/run_all.py --mode synthetic --fast

# 5. Full standalone synthetic null (Table 5 / E16, no vendor data)
uv run python scripts/paper/e16_synthetic_null.py --standalone
```

**Docker (one line):**

```bash
docker build -t edge-vs-cost . && docker run --rm edge-vs-cost
```

The image's default command is `run_all.py --mode synthetic --fast` (see
[`Dockerfile`](Dockerfile)). CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))
runs the same steps on Linux and Windows. It also checks the pre-registration hash and
compiles the manuscript.

---

## Data availability (summary)

The full statement is in **[`docs/DATA_AVAILABILITY.md`](docs/DATA_AVAILABILITY.md)**.

| Source | Used by | Included here? | How to obtain |
|---|---|---|---|
| Kotak Neo historical 1-minute OHLCV bars (12 banks, 2 indices, BAJFINANCE, 36 sector stocks; 2021-10-18 to 2026-10-21) | E1–E6, E8–E10, E12–E15, E17, E18 | **No.** Licensed vendor data; redistribution not permitted | Your own Kotak Neo API credentials + `scripts/paper/fetch_paper_data.py` / `python -m edge_vs_cost.data.fetch` |
| NSE UDiFF cash-market bhavcopy (556 sessions, 2024-07-01 to 2026-10-05) | E11 (and the E5 close cross-check) | No (public, re-downloadable) | `scripts/paper/fetch_cm_bhav.py` |
| NSE UDiFF F&O bhavcopy (230 sampled sessions, 2024-07-10 to 2026-10-15) | E7 | No (public, re-downloadable) | `scripts/paper/fetch_fo_bhav.py` |
| Synthetic 1-minute bars | E16 | **Generated on the fly** (seeded) | `scripts/paper/e16_synthetic_null.py --standalone` |
| Aggregate experiment outputs (reports, summary CSVs, figures) | every table and figure | **Yes**, in `runs/paper/` (no raw bars) | — |

**Why the 1-minute bars are not redistributed.** Kotak Neo grants historical-data access to
individual account holders for their own use. The bars are NSE market data, and
redistributing them requires a licence from NSE's data-licensing arm. The author has no
such licence. Raw OHLCV files are therefore excluded by `.gitignore` (`/data/`).

**What is included.** Every report (`runs/paper/e*/report.md`), summary table (CSV) and
figure behind the paper, together with `runs/paper/MANIFEST.md` (SHA-256 of every script and
output). These files contain no raw bars. Large intermediates (`*.parquet`, `*.pkl`,
`*.log`) are not tracked. You can audit every number in the paper without vendor data.

**Full reconstruction:**

```bash
cp .env.example .env               # fill in KOTAK_CONSUMER_KEY and KOTAK_TOKEN
uv run python scripts/paper/fetch_cm_bhav.py      # public NSE archives
uv run python scripts/paper/fetch_fo_bhav.py
uv run python -m edge_vs_cost.data.fetch             # 12 banks + indices + BAJFINANCE (Kotak)
uv run python scripts/paper/fetch_paper_data.py   # 36 sector stocks + forward period (Kotak)
uv run python scripts/paper/run_all.py --mode full
```

Kotak Neo serves a rolling **five-year** lookback, so a fetch made today cannot recover the
paper's earliest sessions (from 2021-10-18). See
[`docs/DATA_AVAILABILITY.md`](docs/DATA_AVAILABILITY.md#replication-caveat-rolling-lookback)
for what this changes.

---

## Table and figure replication map

`main.tex` contains **19 tables and 1 figure** (Tables 1–17 in the body, Tables 18–19 in
Appendix A). Every one is listed below in document order. All script paths are relative to
the repository root. Run each script from the root with `PYTHONPATH=src` (or through
`uv run`, which sets it).

**Input legend:**
**S** = synthetic, no external data.
**P** = precomputed outputs already in `runs/paper/`.
**N** = public NSE bhavcopy.
**K** = Kotak Neo 1-minute bars (licensed, not included).
**L** = legacy pilot outputs (M4/M5) under `data/results/` and `data/features/`; see
[DATA_AVAILABILITY](docs/DATA_AVAILABILITY.md#3-derived-intermediate-inputs).

Runtimes are wall-clock on the author's machine (12-core Snapdragon X Elite laptop, 32 GB
RAM, Windows 11). Values marked *(log)* come from the original
run logs. Values marked *(est.)* are order-of-magnitude estimates; those scripts did not log
a runtime.

| # | Label | Content | Script(s) | Inputs | Precomputed output (`runs/paper/`) | Runtime |
|---|---|---|---|---|---|---|
| Table 1 | `tab:hierarchy` | Evidence hierarchy | None (editorial summary of E3, E5, E9, E10, E12, E13, M4, M5, E8 and the bank books) | — | — | — |
| Table 2 | `tab:limit` | Gross Sharpe, actual `last30` score vs 200 within-day random permutations, 12 banks, *k* 3/5 (E10) | `scripts/paper/e10_limit_entry.py --shuffles 200` | K | `e10/report.md`, `e10/entry_decomposition.csv`, `e10/shuffle_runs.csv` | ~5 min (est.) |
| **Figure 1** | `fig:null` | Permutation null with the actual books marked (E10 banks, E13 non-banks) | `scripts/paper/fig_null.py` | **P** (reads `e10/`, `e13/` CSVs) | `fig_null.png`; pgfplots source `docs/paper/fig_null.tex` | < 10 s (est.) |
| Table 3 | `tab:e13` | Random-score audit on 36 unseen non-bank stocks, 200 permutations (E13) | `scripts/paper/e13_null_sectors.py --shuffles 200` | K | `e13/report.md`, `e13/table.csv`, `e13/shuffle_runs.csv` | ~3 min (log) |
| Table 4 | `tab:e15` | Per-order fill gain *A* against the size of the permutation null (E15) | `scripts/paper/e15_fill_spread.py` | K | `e15/report.md`, `e15/sectors.csv`, `e15/stocks.csv` | ~5 min (est.) |
| Table 5 | `tab:e16` | Permutation null on synthetic bars, 20 panels × 20 permutations (E16) | `scripts/paper/e16_synthetic_null.py` (paper run); `--standalone` (no vendor data) | **S** (calibration moments in `e16/calibration.csv`; full mode re-estimates them from K) | `e16/report.md`, `e16/summary.csv`, `e16/ranking.csv`, `e16/calibration.csv`, `e16/replications.csv`, `e16/real_targets.csv`, `e16/analytic_*.csv`, `e16/discretization_check.csv` | ~17 min (log: 1011 s) |
| Table 6 | `tab:e17` | Decomposition of the fill gain *A* by fill type (E17) | `scripts/paper/e17_fill_decomposition.py` | K (+ P: `e15/sectors.csv`) | `e17/report.md`, `e17/decomposition.csv`, `e17/markouts.csv`, `e17/reconciliation.csv`, `e17/interpretation.csv` | ~40 s (log: 37.4 s) |
| Table 7 | `tab:e5a` | Out-of-sector replication, day-varying universe (E5) | `scripts/paper/e5_sectors.py` (`--reclean` to rebuild `data/clean_sector/`) | K, `configs/sectors.yaml` | `e5/report.md`, `e5/books.csv`, `e5/ic.csv`, `e5/coverage.csv`, `e5/break_split.csv` | ~10 min (est.) |
| Table 8 | `tab:e5b` | Day-varying vs legacy intersection panel, `selected_market` (E5) | `scripts/paper/e5_sectors.py` | K | `e5/books_intersection.csv`, `e5/ic_intersection.csv`, `e5/report.md` | (same run as Table 7) |
| Table 9 | `tab:e14` | Out-of-sample results across the *k*<sub>in</sub> × *k*<sub>out</sub> surface (E14) | `scripts/paper/e14_surface.py` | K | `e14/report.md`, `e14/surface.csv`, `e14/summary.csv` | ~2.5 min (log) |
| Table 10 | `tab:cost` | Round-trip cost build-up and net return at each cost floor | None. Statutory rates from the cited fee schedules; *c*\* and *u* from Tables 7 and 12 | P | `e5/books.csv` (E5 rows); `e2/report.md` (bank rows) | — |
| Table 11 | `tab:e1` | Gross edge by horizon, 12 banks (E1) | `scripts/paper/e1_term_structure.py` | K | `e1/report.md`, `e1/table.csv`, `e1/term_structure.png` | ~5 min (est.) |
| Table 12 | `tab:banks` | Daily cross-sectional reversal books, 12 banks (break-even, Sharpe, DSR, permutation *p*) | `scripts/classical_daily.py` (books) → `scripts/paper/e2_inference.py` (DSR, RC/SPA, PBO) + `e4_classical_placebos.py` / `e10_limit_entry.py` (perm. *p*) | K, L (E2 trial counts) | `e2/report.md`, `e4/shuffle_null.csv`, `e10/report.md` (book series in `runs/classical/`, not tracked) | ~30 min (est.) |
| Table 13 | `tab:factor` | Factor attribution of OOS bank PnL, HAC (E6) | `scripts/paper/e6_factor_attribution.py` | K | `e6/report.md`, `e6/attribution.csv` | ~1 min (est.) |
| Table 14 | `tab:placebo` | Decision-bar placebos, 12 banks, 375-bar clock (E4) | `scripts/paper/e4_classical_placebos.py --shuffles 200` | K | `e4/report.md`, `e4/decision_bar.csv`, `e4/break.csv`, `e4/shuffle_null.csv` | ~5 min (est.) |
| Table 15 | `tab:e11` | Execution-price sensitivity: decision bar / last bar / official close (E11) | `scripts/paper/e11_close_execution.py` | K + N (CM bhavcopy) | `e11/report.md`, `e11/execution.csv`, `e11/daily_net.csv` | ~1 min (est.) |
| Table 16 | `tab:e18` | Skip-bar test and execution-time decay (E18) | `scripts/paper/e18_skipbar_decay.py` | K | `e18/report.md`, `e18/skipbar.csv`, `e18/decay.csv`, `e18/pnl_legs.csv`, `e18/bounce*.csv`, `e18/decay.png` | ~3 min (est.) |
| Table 17 | `tab:summary` | Summary of break-even round-trip costs | None (compiles E1, E3, E5, E8, E11, E12, E18, M4 and Table 12) | P | the reports listed for those rows | — |
| Table 18 (App. A) | `tab:skill` | OOS 15-minute forecast skill, 43 walk-forward months (E12; M4 pilot) | `scripts/paper/e12_m4_panel.py` (E12 rows); M4 rows via `scripts/paper/e2_inference.py` | K, L | `e12/report.md` (+ `e12/folds.parquet`, untracked); M4 IC rows in `e2/report.md` | ~70 min (log) |
| Table 19 (App. A) | `tab:intraday` | Intraday trading variants: break-even and net at 6.5 bps | `e12_m4_panel.py` (E12), `e3_tb_walkforward.py` (E3), `e8_residual_ml.py` (E8), `scripts/m5_split_baseline.py` (M5), `e2_inference.py` (RC/SPA on the M5 grid) | K, L | `e12/`, `e3/report.md` + `e3/folds.csv` + `e3/grid.csv`, `e8/report.md` + `e8/trading.csv`, `e2/report.md` | E3 ~1–2 h (est.); E8 ~15 min (est.) |

**Reported in the text only, with no table:** E2 multiple-testing statistics
(Section "Supporting Evidence", `e2/report.md`); E7 futures reconciliation and
closing-auction microstructure shifts (Sections "Data" and "Closing Auction";
`e7/report.md`, needs **N** F&O bhavcopy and K); E9 forward check (`e9/report.md`, needs
K forward bars in `data/raw/kotak_fwd/`).

**Provenance:** `uv run python scripts/paper/manifest.py` rewrites
[`runs/paper/MANIFEST.md`](runs/paper/MANIFEST.md) with SHA-256 prefixes of every script
in `scripts/paper/`, the key inputs (`data/panel/panel.npz`, `configs/sectors.yaml`) and
every output under `runs/paper/`. Run it last.
[`runs/paper/MANIFEST_dev_2026-11-24.md`](runs/paper/MANIFEST_dev_2026-11-24.md) is the
archived manifest of the original development run. It keeps the hashes of the panel
(`data/panel/panel.npz`) and of the untracked intermediates (`*.parquet`, `*.pkl`, `*.log`).
Commit hashes cited in the manuscript and in the experiment reports (`828eb84`, `585b461`,
`1a238ff`) refer to that pre-publication development repository, not to this one.

---

## Pre-registered natural experiment (7 December 2026 A–B–A test)

From 7 December 2026 NSE restores continuous trading to 15:30 (SEBI circular
`HO/47/11/11(3)2025-MRD-POD2/I/23843/2026`). The paper's closing-window mechanism predicts
that the bank reversal effect returns to the 15:19 decision bar. Hypotheses H1–H3, pass/fail
thresholds, fixed read dates (first read no earlier than 2027-03-08, *N* = 60; final read no
earlier than 2027-06-07, *N* = 120) and the mechanical non-F&O control-universe rule are
frozen in:

- **[`docs/paper/preregistration_2026-12-07.md`](docs/paper/preregistration_2026-12-07.md)**
- SHA-256: **`3526920db101b391b8784c617b95cf6176f1f8ecf89e4adcefb14a0e1821dacf`**
  (also in [`docs/paper/preregistration_2026-12-07.sha256`](docs/paper/preregistration_2026-12-07.sha256))

Verify it (the `.sha256` file uses a bare filename, so run from `docs/paper/`):

```bash
cd docs/paper && sha256sum -c preregistration_2026-12-07.sha256
# preregistration_2026-12-07.md: OK
```

On Windows PowerShell: `(Get-FileHash docs\paper\preregistration_2026-12-07.md -Algorithm SHA256).Hash`.

> **Provenance.** `docs/paper/preregistration_2026-12-07.md` is preserved byte-for-byte from the pre-publication development repository, where the package was named `src/traderjev/` and the C++ library `tjengine`.
> Both were later renamed to `src/edge_vs_cost/` and `evcengine` for public release; the frozen file still uses the old names so that its SHA-256 digest remains verifiable.

How to timestamp the file externally (OSF Registries, OpenTimestamps, Zenodo, arXiv/SSRN)
before the first affected session (**2026-12-07 09:15 IST**), and how to anonymise the
package for double-blind review: **[`docs/PREREGISTRATION_GUIDE.md`](docs/PREREGISTRATION_GUIDE.md)**.

---

## Repository structure

```text
edge-vs-cost/
├── README.md                     this file
├── LICENSE                       dual licence (MIT code / CC BY 4.0 text and reports)
├── LICENSE-CODE, LICENSE-TEXT    full MIT and CC BY 4.0 terms
├── CITATION.cff, .zenodo.json    citation and Zenodo archive metadata
├── Dockerfile                    synthetic replication image
├── pyproject.toml, uv.lock       locked Python 3.12 environment (requirements.txt mirrors it)
├── .env.example                  Kotak Neo credential template (copy to .env, never commit)
├── .github/workflows/ci.yml      build + tests + synthetic run + prereg hash + LaTeX
├── configs/
│   ├── base.yaml                 bank/index tokens, session clock, label and CV settings
│   ├── sectors.yaml              36 IT/Auto/Pharma F&O stocks (E5, E13–E17)
│   └── corporate_actions.csv
├── cpp/                          C++17 minute-by-minute execution engine (engine.cpp/.h, Makefile, build.bat)
├── src/edge_vs_cost/             Python package: data fetch/clean, panel, features, labels, CV, engine bindings, classical books
├── scripts/
│   ├── classical_daily.py        156-config classical bank sweep (selected book + 36-book ensemble)
│   ├── m5_split_baseline.py      M5 intraday ML split (input to E2, E8)
│   └── paper/                    one script per experiment (e1_ … e18_), fig_null.py, fetchers, manifest.py, run_all.py
├── tests/                        pytest suite (engine, cleaning, CV, features, labels, sim, fetch)
├── docs/
│   ├── DATA_AVAILABILITY.md      full data availability statement
│   ├── PREREGISTRATION_GUIDE.md  external timestamping guide
│   └── paper/                    main.tex, fig_null.tex, references.bib, preregistration_2026-12-07.{md,sha256}
└── runs/paper/                   precomputed aggregate outputs, E1–E18 + fig_null.png + MANIFEST.md (+ archived dev-run manifest)
```

`data/` (raw and clean bars, panel, features) is created locally by the fetch and clean
steps and is git-ignored.

---

## System requirements

| | Minimum | Used for the paper |
|---|---|---|
| OS | Linux, macOS, or Windows 10/11 | Windows 11 |
| Python | 3.12 (`requires-python >= 3.12`) | 3.12 |
| Package manager | [uv](https://docs.astral.sh/uv/) ≥ 0.8 (or `pip install -r requirements.txt`) | uv 0.8 |
| C++ compiler | g++/clang++ with C++17 (`make -C cpp`), or MSVC 2022 Build Tools (`cpp\build.bat`; the DLL architecture must match the Python interpreter) | MSVC 2022 Build Tools |
| Key libraries | numpy 2.x, pandas 2.2–2.x (**not** 3.x), scipy, scikit-learn, LightGBM 4.x, pyarrow, matplotlib | numpy 2.5, pandas 2.3, scipy 1.18, scikit-learn 1.9, LightGBM 4.7, pyarrow 25, matplotlib 3.11 |
| Hardware | 4 cores, 8 GB RAM (synthetic mode) | 12 cores (Snapdragon X Elite), 32 GB RAM |
| Disk | < 200 MB (synthetic) | several GB with all raw and clean bars, features and intermediates (approx.) |
| LaTeX (optional) | TeX Live / MiKTeX with `pgfplots`, `natbib`, `booktabs`, `tabularx`, `adjustbox`, `xurl` | — |

**Approximate total runtime:** synthetic `--fast` run, a few minutes. Standalone E16,
about 17 minutes. Full real-data pipeline, about 4–6 hours of compute (E3 and E12 dominate).
A first-time Kotak fetch adds several hours more, because the API is rate-limited to one call
per 2.5 s and serves 30-day windows.

---

## Licensing

Dual-licensed; see [`LICENSE`](LICENSE).

- **Code** (`src/`, `cpp/`, `scripts/`, `tests/`, `configs/`, build and tooling files):
  [MIT License](https://opensource.org/licenses/MIT).
- **Manuscript, documentation, figures and replication reports** (`docs/`, `runs/paper/`):
  [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
- **Market data** is not included and is not covered by either licence. Data obtained from
  Kotak Securities or NSE stays subject to that provider's terms.

---

## Citation

```bibtex
@unpublished{mutha2026permutation,
  author = {Mutha, Aakar},
  title  = {Random Scores Earn a Sharpe of 0.75: A Permutation Audit for Bar-Level
            Backtests, and the Edge-versus-Cost Gap in NSE Equities},
  year   = {2026},
  note   = {Working paper. Replication package:
            \url{https://github.com/aakar-mutha/edge-vs-cost},
            doi:10.5281/zenodo.XXXXXXX}
}
```

Citation metadata is in [`CITATION.cff`](CITATION.cff) (GitHub's *Cite this repository*) and
[`.zenodo.json`](.zenodo.json). The DOI will be added with the `v1.0.0` release (see [`docs/PREREGISTRATION_GUIDE.md`](docs/PREREGISTRATION_GUIDE.md#option-c-archival-doi-and-preprint-github-release--zenodo-arxiv-ssrn)).

---

## Disclaimer: research only, not investment advice

This repository and the paper are academic research. **Nothing here is investment advice,
a recommendation to buy or sell any security, or an offer of any financial product.** All
results are hypothetical backtests on historical data. They rely on simplifying
assumptions, notably a fixed 6.5 bps round-trip cost, bar-touch limit fills and no
measured spread or impact, which the paper itself shows can be materially optimistic. Past
performance does not predict future results. The paper's main finding is that the strategy
studied does **not** clear realistic costs. Use the code and findings at your own risk.
