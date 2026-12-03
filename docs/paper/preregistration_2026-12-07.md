# Pre-Registration: A–B–A Test of the Closing-Window Reversal Effect under NSE's 7 December 2026 CAS Schedule Revision

- **Pre-registration date:** 2026-11-26 (11 calendar days before the 2026-12-07 schedule change)
- **Associated manuscript:** `docs/paper/main.tex` (*Random Scores Earn a Sharpe of 0.75: A Permutation Audit for Bar-Level Backtests, and the Edge-versus-Cost Gap in NSE Equities*, Section `sec:closing` / `sec:cas`)
- **Repository HEAD commit at freeze:** `585b46174bada4003061e1264387f051703c6199` (clean E1–E11 reference commit cited in manuscript: `828eb84`)
- **Regulatory trigger:** SEBI Circular `HO/47/11/11(3)2025-MRD-POD2/I/23843/2026` (15 October 2026, effective **7 December 2026**), revising Phase 1 of NSE's Closing Auction Session (CAS; SEBI Circular `HO/47/11/11(3)2025-MRD-POD2/I/2765/2026`, NSE Circulars `NSE/CMTR/74466` and `NSE/FAOP/74467`, effective 3 August 2026)
- **No-peeking / no-retuning commitment:** All thresholds, universes, rules, and statistical tests below are fixed using only numbers already reported in `docs/paper/main.tex` (derived from data through October 2026). No new analyses were run on post-2026-08-03 data to choose thresholds, and no parameters, costs, or universe rules will be tuned after 2026-11-26.

---

## 0. Background and A–B–A Experimental Structure

In `docs/paper/main.tex`, a daily cross-sectional reversal rule (`last30`, ranked at `n_bars - 11`, $k_\text{in}=3$, $k_\text{out}=5$) exhibits a sharp closing-window pattern on 12 NSE banks:

| Regime | Dates | F&O Continuous Session (`n_bars`) | F&O Cash Close Mechanism | Frozen Decision Bar (`n_bars - 11`) | Non-F&O Cash Session (`n_bars`) | Reported Bank Evidence in `main.tex` |
|---|---|---|---|---|---|---|
| **A (Pre-CAS)** | `2024-07-01` – `2026-07-31` (OOS: 512 sessions; full post-warmup from `2022-11-10`) | `09:15–15:30` (375 bars: `09:15–15:29`) | 15:00–15:30 VWAP | **15:19** (fill `15:20` open) | `09:15–15:30` (375) | Full-sample IC `0.063` ($t=5.60$) at `15:19` vs `0.023` ($t=2.06$) at `15:04` (Table `tab:placebo`); OOS `selected_market` gross SR `1.46`, net SR `0.53`, BE `10.16` bps (Table `tab:banks`; E11 pre-break decision-bar net SR `+0.51`, BE `10.07` bps, Table `tab:e11`). |
| **B (CAS Phase 1)** | `2026-08-03` – `2026-12-04` (first 44 bank sessions reported in `main.tex`) | `09:15–15:15` (360 bars: `09:15–15:14`) | 15:15–15:35 CAS equilibrium price (ref: 15:00–15:15 VWAP); F&O close 15:10–15:40 VWAP | **15:04** (fill `15:05` open) | `09:15–15:30` (375, **unaffected by CAS Phase 1**) | Over 44 sessions, bank `last30` IC at `15:04` was `0.056`; E11 `selected_market` net SR `+1.62` (`+3.69` bps/d, BE `13.22` bps) at `15:04` and `+0.69` at the CAS close (Table `tab:e11`, Section `sec:cas`). Non-banks (36 F&O stocks, 55 sessions) turned negative (pooled net SR `-2.37`). |
| **A' (Post-Revision, Prospective)** | **`2026-12-07` onward** | `09:15–15:30` (375 bars: `09:15–15:29`) | **15:30–15:40 CAS equilibrium price**; expiring F&O settles on 15:00–15:30 VWAP | **15:19** (fill `15:20` open) | `09:15–15:30` (375) | **Unobserved; pre-registered here.** |

**Structural note on Regime A' vs. Regime A:** Regime A' restores the `09:15–15:30` continuous-trading clock (375 bars) and restores `15:00–15:30` VWAP settlement for expiring F&O contracts, while retaining a 10-minute cash Closing Auction Session (`15:30–15:40`). This is an asset for mechanism identification: if the reversal is anchored to the end of continuous trading (or F&O/dealer closing-window flows), the IC peak must shift back by `+15` minutes from `15:04` to `15:19`, and executing at the `15:30–15:40` CAS equilibrium price separates persistent closing-window order-flow reversal from single-bar bid-ask bounce (Section 5).

---

## 1. Frozen Rule, Universe, Simulator, and Cost Model

Nothing in the signal definition, portfolio construction, universe, execution engine, or cost model may be altered. Every component is pinned to repository commit `585b46174bada4003061e1264387f051703c6199`.

### 1.1 Code Paths (Pinned at `585b46174bada4003061e1264387f051703c6199`)

| Component | Exact Path | Key Symbols / Constants |
|---|---|---|
| Universe & panel builder | `src/traderjev/panel.py` | `BANKS`, `INDICES`, `SLOTS = 375`, `build_panel()` |
| Session cleaning | `src/traderjev/data/clean.py`, `configs/base.yaml` | `to_session_grid()`, `adjust_corporate_actions()`, `sanity()`, `max_missing_frac: 0.05` |
| Signals & decision bar | `src/traderjev/classical/signals.py` | `DECISION_OFFSET = 11`, `decision_slots()`, `raw_signals()`, `xs_z()`, `composite()`, `composite_walk_forward()`, `forward_residual()` |
| Portfolio construction | `src/traderjev/classical/portfolio.py` | `rank_book()` |
| Execution engine & costs | `src/traderjev/engine.py`, `cpp/engine.cpp`, `cpp/engine.h` | `ALLIN65`, `Engine`, `stats()` |
| Frozen books & IC helper | `scripts/classical_daily.py`, `scripts/paper/classical_common.py` | `START = 250`, `LIMIT`, `build_scores()`, `books()`, `last30_ic()` |
| Inference helpers | `scripts/paper/common.py` | `nw_tstat()`, `hac_ols()`, `stationary_bootstrap_idx()`, `sharpe()` |
| Reference experiment scripts | `scripts/paper/e4_classical_placebos.py`, `scripts/paper/e5_sectors.py`, `scripts/paper/e11_close_execution.py` | Placebo scan, day-varying replication, official-close/CAS execution |
| Non-bank sector config (exploratory) | `configs/sectors.yaml` | `IT`, `AUTO`, `PHARMA` (36 F&O stocks) |

### 1.2 Bank Universe (Primary)

The exact 12 NSE bank equities defined in `src/traderjev/panel.py` (`BANKS`, lines 17–18):

> `HDFCBANK`, `ICICIBANK`, `SBIN`, `KOTAKBANK`, `AXISBANK`, `INDUSINDBK`, `BANKBARODA`, `PNB`, `AUBANK`, `FEDERALBNK`, `CANBK`, `IDFCFIRSTB`

Context indices: `NIFTYBANK`, `NIFTY50`. Intraday 1-minute OHLCV bars (timestamped at bar start, `+05:30` IST) are fetched from the same Kotak Neo historical API and cleaned via `src/traderjev/data/clean.py`.

**Required mechanical calendar entry (not a rule change):** `configs/base.yaml` currently specifies two `last_bar` regimes (`null -> "15:29"`, `"2026-08-03" -> "15:14"`). To reflect SEBI's 7 December 2026 restoration of `09:15–15:30` continuous trading without truncating `15:15–15:29` bars, the evaluation pipeline adds the single regime line `{from: "2026-12-07", last_bar: "15:29"}` for F&O stocks. Non-F&O control stocks (Section 3, H3) use a constant `last_bar: "15:29"` across all dates.

**Panel construction rule:** To prevent any single-stock vendor outage during a 60-session window from silently dropping entire trading days or creating multi-day gaps, the primary Regime A' bank panel uses the day-varying rule of `scripts/paper/e5_sectors.py` (`min_symbols=8`, `min_bars=300`, `max_missing_frac=0.05`; missing symbols are masked out of ranking and any open position in a missing symbol is carried until its next tradable session). The legacy full-intersection panel (`min_symbols=None`, 12/12 stocks required) is reported alongside as a mandatory check (the two are identical whenever all 12 banks pass cleaning). All Regime A' sessions are appended onto the full historical bank panel (`2021-10-18` onward, with `START = 250` warm-up, as in `scripts/paper/e9_forward.py`) so that `ensemble` lookback features (`ovn60`, `intra20`, `dist_hi20`, `wf`) and hysteresis positions carry seamlessly across `2026-12-07` with zero cold-start artifact.

### 1.3 Frozen Signal and Decision-Bar Rule

- **Decision bar:** On session $d$ with $n_{\text{bars}, d}$ continuous 1-minute bars (slot $0$ = `09:15` IST), the decision bar is
  $$t_d = n_{\text{bars}, d} - 11 \qquad (\texttt{DECISION\_OFFSET = 11}).$$
  On 375-bar sessions (Regimes A and A'), $t_d = 364$ (`15:19` bar start, closing at `15:20:00` IST). On 360-bar sessions (Regime B for F&O), $t_d = 349$ (`15:04` bar start, closing at `15:05:00` IST). Orders are generated at the close of bar $t_d$ and execute starting on bar $t_d + 1$ (`15:20` open in A/A'; `15:05` open in B).
- **Raw `last30` signal (`src/traderjev/classical/signals.py:48`):**
  $$r_{\text{last30}, d, s} = \ln C_{d, t_d, s} - \ln C_{d, t_d - 30, s}$$
  (30-minute log return ending at the decision bar close, e.g., `14:49` close to `15:19` close on 375-bar days).
- **Cross-sectional score (`scripts/classical_daily.py:44`):**
  $$z_{d, s} = -\,\frac{r_{\text{last30}, d, s} - \bar{r}_{\text{last30}, d}}{\operatorname{sd}(r_{\text{last30}, d})}$$
  computed cross-sectionally across the tradable stocks in `cols` on day $d$. Higher score = larger recent drop = long candidate.
- **Forward target for IC (`src/traderjev/classical/signals.py:104-116`, `scripts/paper/classical_common.py:62-76`):**
  Let $F_{d, s} = \ln O_{d, t_d + 1, s}$ be the log open price of the fill bar $t_d + 1$. The next-day cross-sectional residual return is
  $$y_{d, s} = (F_{d+1, s} - F_{d, s}) - \frac{1}{|S_d|} \sum_{j \in S_d} (F_{d+1, j} - F_{d, j}).$$
  The daily cross-sectional IC is the Spearman rank correlation across finite pairs $(s \in S_d, |S_d| \ge 5)$ between $-r_{\text{last30}, d, s}$ (monotonically identical to $z_{d, s}$) and $y_{d, s}$.

### 1.4 Frozen Books

All books use `rank_book()` (`src/traderjev/classical/portfolio.py:15-71`) with `gross = 1.0`, `sides = "both"`, no stop-loss (`stop_bps = 0`), no take-profit, and no `max_hold`:

1. **`selected_market` (Primary book):** Score `last30`, $k_\text{in} = 3$, $k_\text{out} = 5$, target weight $\pm 1/6$ per name (3 longs, 3 shorts; dollar-neutral $0.5$ long / $0.5$ short), **market orders** (`type = 0`, filled at the next bar's open $O_{d, t_d + 1, s}$). Chosen as primary over `selected_limit` based on the E10/E13 permutation audit.
2. **`ensemble` (Co-primary robustness book):** Equal-capital daily mean of 36 multi-day market-order, no-stop `rank_book` portfolios (`scripts/paper/classical_common.py:37-38`):
   - 4 scores: `prior` (equal-weight clipped $[-3, 3]$ z-score composite of `r_last30`, `r_today`, `r1d`, `r5d`, `dist_hi20`, `intra20` with sign $-1$ and `ovn60` with sign $+1$), `rev_only` (same excluding `ovn60`), `wf` (`composite_walk_forward`, refit every 21 sessions using strictly prior days `< f - 1`, `min_days = 250`, `shrink = 0.5`), and `last30`.
   - $\times\; k_\text{in} \in \{2, 3, 4\} \times (k_\text{out} - k_\text{in}) \in \{0, 2, 4\}$ (so $k_\text{out} \in \{k_\text{in}, k_\text{in}+2, k_\text{in}+4\}$).
3. **`selected_limit` (Secondary / Exploratory only — see Section 4):** Same as `selected_market` except `LIMIT = dict(type=1, limit_bps=5.0, ttl=30, on_expiry=1)` (passive limit 5 bps inside decision bar's close, converting to a market order after 30 bars if unfilled).

### 1.5 Frozen Cost Model (`ALLIN65` Only)

- **Mandatory transaction cost:** **`ALLIN65`** (`src/traderjev/engine.py:95`):
  $$\texttt{buy\_bps} = 3.25,\quad \texttt{sell\_bps} = 3.25,\quad \texttt{slip\_bps} = 0.0,\quad \texttt{carry\_bps\_day} = 1.8.$$
  Every executed fill—**including limit fills**—pays **6.5 bps all-in round trip** (3.25 bps per side on traded notional), plus 1.8 bps per calendar day of futures-proxy carry paid on longs and earned on shorts.
- **No other transaction cost model may be substituted.** `FUTURES` (4.7 bps) and scaled-cost sweeps will not be used to claim net profitability.
- **Primary engine vs. E11 clarification:** All headline book PnL, net Sharpe, and break-even cost numbers use the **C++ execution engine (`Engine` with `ALLIN65`)**, which fills market orders at the next bar's open ($O_{d, t_d+1}$) and includes carry. Gross returns (`Costs(0, 0, 0)`) and break-even round-trip cost $c^* = 6.5 \times \overline{\text{net}+\text{cost}} / \overline{\text{cost}}$ are reported alongside `ALLIN65` net returns. The close-to-close execution script (`scripts/paper/e11_close_execution.py`, `SIDE_COST = 3.25` bps/side = 6.5 bps round trip, carry omitted) is used *only* for the exploratory auction-price / last-bar execution comparison (Section 4.3).

---

## 2. Evaluation Window and Read Schedule

- **Regime A' start date:** **Monday, 7 December 2026 (`2026-12-07`)**, the first NSE session under SEBI Circular `HO/47/11/11(3)2025-MRD-POD2/I/23843/2026`.
- **Boundary-day accounting (eliminating cross-regime leakage):**
  - **IC series:** First Regime A' observation is $d_1 = \texttt{2026-12-07}$, pairing the `2026-12-07` `15:19` signal with the `2026-12-07 15:20` open to `2026-12-08 15:20` open residual return. Because the final session has no $d+1$ bar, $N$ Regime A' IC observations require $N + 1$ valid NSE sessions (`n_bars >= 300`).
  - **Book PnL / Sharpe series:** The engine runs continuously from `START = 250`. The primary Regime A' PnL slice begins on **$d_2$ (`2026-12-08`)**, the first session whose PnL is earned exclusively from positions rebalanced under Regime A' (`2026-12-07 15:19`), so $N$ IC observations ($d_1 \dots d_N$) correspond to exactly $N$ pure Regime A' PnL days ($d_2 \dots d_{N+1}$). The slice including transition day `2026-12-07` (matching E5's `date >= BREAK` convention) is reported in an appendix check.
- **Fixed sample sizes and read dates (no optional stopping, no interim peeking):**
  1. **Primary Read (First Read) — Minimum sample $N_1 = 60$ Regime A' IC observations** (61 valid NSE sessions from `2026-12-07`, approximately 3 calendar months).
     - **Data lock & read date:** Executed on the first weekend after the 61st valid NSE session on or after `2026-12-07`, and **no earlier than `2027-03-08`**.
     - Formal pass/fail adjudication of H1–H3 is recorded at this read and published regardless of sign.
  2. **Final Read (Confirmatory Precision Read) — Extended sample $N_2 = 120$ Regime A' IC observations** (121 valid NSE sessions from `2026-12-07`, approximately 6 calendar months).
     - **Data lock & read date:** Executed on the first weekend after the 121st valid NSE session on or after `2026-12-07`, and **no earlier than `2027-06-07`**.
     - Both reads are mandatory; results at $N_1 = 60$ will never be used to stop early, drop hypotheses, or modify the rule before $N_2 = 120$. If treated as a two-look sequential design on H2a, the O'Brien–Fleming one-sided alpha boundaries ($\alpha_1 = 0.003$, $\alpha_2 = 0.049$) will be reported alongside the nominal $\alpha = 0.05$ tests.
- **Regime B comparator window:** The full Phase-1 window runs `2026-08-03` to `2026-12-04` (~84 sessions). All Regime B comparisons (H3 / DiD) will report **both** the full Phase-1 window (`2026-08-03` to `2026-12-04`) as primary and the already-published 44-session bank subset (`2026-08-03` to `2026-10-05`) as a check.
- **No re-tuning:** Between `2026-11-26`, the First Read, and the Final Read, no hyperparameter, decision offset, cost, signal weight, or stock list is modified.

---

## 3. Primary Hypotheses, Test Statistics, and Pass/Fail Thresholds

All Newey–West HAC $t$-statistics use `scripts/paper/common.py:nw_tstat()` with Bartlett kernel bandwidth $L = \lfloor 4 (N / 100)^{2/9} \rfloor$ ($L = 3$ at $N = 60$; $L = 4$ at $N = 120$). Annualised Sharpe ratios use 250 trading days/year (`common.sharpe()`, `ddof = 1`).

### H1 — Location: IC Peak Returns to 15:19 and Decays at 15:04

- **Candidate decision-bar scan grid:** Every 1-minute bar $m$ from **`14:45` to `15:28` IST** inclusive (44 candidate bars; slots `330..373`, offsets `45..2` on a 375-bar session), evaluated with the exact `last30_ic` next-bar-open convention (`r_last30` ending at bar $m$ close; forward residual return from bar $m+1$ open on day $d$ to bar $m+1$ open on day $d+1$).
  - *Boundary handling for `15:29` (slot `374`, offset `1`):* Because continuous trading ends at `15:29` (`n_bars = 375`), bar $m+1$ does not exist in continuous trading. `15:28` is therefore the upper boundary of the primary next-bar-open scan. For completeness across `14:45–15:29`, bar `15:29` is computed separately using close-to-close residual return ($\ln C_{d+1, 374} - \ln C_{d, 374}$) and plotted alongside the primary curve without mixing fill conventions.
- **Measurable statistics (12 banks, Regime A'):**
  1. Peak location: $m^* = \arg\max_{m \in [14:45,\, 15:28]} \overline{\mathrm{IC}}(m)$.
  2. Paired location contrast: $\Delta_{\text{loc}} = \overline{\mathrm{IC}}(\texttt{15:19}) - \overline{\mathrm{IC}}(\texttt{15:04})$, computed from the daily paired series $\delta_d = \mathrm{IC}_d(\texttt{15:19}) - \mathrm{IC}_d(\texttt{15:04})$ with one-sided Newey–West $t$-statistic $t_{\text{NW}}(\Delta_{\text{loc}})$.
  3. Phase-1 bar decay: $\overline{\mathrm{IC}}(\texttt{15:04})$, compared against the midpoint ($0.0395 \approx 0.040$) between the paper's pre-CAS `15:04` IC (`0.023`, Table `tab:placebo`) and Phase-1 `15:04` IC (`0.056`, Section `sec:cas`).
- **Pre-specified Pass / Fail Thresholds:**
  - **Pass (H1):** All three hold simultaneously:
    1. $m^* \in [\texttt{15:16},\, \texttt{15:22}]$ IST (within **$\pm 3$ minutes** of `15:19`, i.e., 7 of 44 grid minutes);
    2. $\Delta_{\text{loc}} > 0$ with one-sided paired NW $t_{\text{NW}}(\Delta_{\text{loc}}) \ge 1.645$ ($p < 0.05$); and
    3. $\overline{\mathrm{IC}}(\texttt{15:04}) < 0.040$ (no longer displaying the Phase-1 magnitude of `0.056`).
  - **Inconclusive (underpowered at $N_1 = 60$, deferred to $N_2 = 120$):** Condition (1) holds ($m^* \in [\texttt{15:16}, \texttt{15:22}]$), $\Delta_{\text{loc}} > 0$, and $\overline{\mathrm{IC}}(\texttt{15:04}) < 0.040$, but $t_{\text{NW}}(\Delta_{\text{loc}}) < 1.645$.
  - **Fail (H1):** $m^* \notin [\texttt{15:16}, \texttt{15:22}]$, OR $\Delta_{\text{loc}} \le 0$, OR $\overline{\mathrm{IC}}(\texttt{15:04}) \ge 0.040$ with $\overline{\mathrm{IC}}(\texttt{15:04}) \ge \overline{\mathrm{IC}}(\texttt{15:19})$.

### H2 — Sign and Magnitude at 15:19 (IC and Net-of-6.5bps Performance)

- **H2a — Daily Cross-Sectional IC at `15:19` (Primary inference):**
  - **Statistic:** Mean daily Spearman IC $\overline{\mathrm{IC}}(\texttt{15:19})$ on the 12 banks in Regime A', tested via one-sided Newey–West HAC $t$-statistic ($H_0: \mathbb{E}[\mathrm{IC}_{15:19}] \le 0$ vs. $H_1: \mathbb{E}[\mathrm{IC}_{15:19}] > 0$) at **one-sided $\alpha = 0.05$** (critical value $t_{\text{NW}} \ge 1.645$; exact Student-$t$ df $N-1$ and 2,000-draw stationary-bootstrap $p$-values with 10-day mean block also reported).
  - **Pass threshold (H2a):** $\overline{\mathrm{IC}}(\texttt{15:19}) > 0$ and one-sided NW $p < 0.05$ ($t_{\text{NW}} \ge 1.645$).
  - **Fail threshold (H2a):** $\overline{\mathrm{IC}}(\texttt{15:19}) \le 0$ or one-sided NW $p \ge 0.05$.
  - **Honest IC power statement (from numbers already in `main.tex`):** From the paper's bank OOS IC (`0.052`, $t = 3.33$, $n = 556$) and full-sample IC (`0.063`, $t = 5.60$, $n = 954$), the implied effective daily IC standard deviation is $\hat{\sigma}_{\text{IC}} \approx 0.35\text{--}0.37$. Hence $\mathrm{SE}(\overline{\mathrm{IC}}) \approx 0.046$ at $N_1 = 60$ and $\approx 0.032$ at $N_2 = 120$. If the true Regime A' IC equals `0.055`, one-sided 5% power is **~33%** at $N_1 = 60$ and **~52%** at $N_2 = 120$ (at true IC `0.063`: **~39%** at $N_1 = 60$ and **~62%** at $N_2 = 120$). Thus a non-significant positive IC at $N_1 = 60$ is underpowered rather than strong proof of a null, which is why the $N_2 = 120$ final read is mandatory.
- **H2b — Net-of-6.5bps Sharpe and Break-Even Expectation (Power-calibrated consistency check):**
  - **Books:** Primary = `selected_market` (`ALLIN65`, C++ engine); co-primary = `ensemble` (`ALLIN65`, C++ engine).
  - **Historical expectations from `main.tex` (Table `tab:banks`):** `selected_market` OOS net Sharpe `+0.53` (`+2.09` bps/d, gross SR `1.46`, break-even `10.16` bps); `ensemble` OOS net Sharpe `+0.69` (`+2.18` bps/d, gross SR `1.53`, break-even `11.68` bps).
  - **Honest Sharpe power statement:** Using $\mathrm{SE}(\widehat{\mathrm{SR}}) \approx \sqrt{(1 + \mathrm{SR}^2/2) / (N / 250)}$ (`main.tex` Section `sec:threats`):
    - At $N_1 = 60$ sessions ($0.24$ yr): $\mathrm{SE}(\widehat{\mathrm{SR}}) \approx 2.04$ at $\mathrm{SR} = 0$, and $2.17$ at $\mathrm{SR} = 0.53$. A one-sided 5% significance test ($\widehat{\mathrm{SR}} / \mathrm{SE} \ge 1.645$) requires an observed net Sharpe $\ge +3.36$ and has only **~8% power** if true net $\mathrm{SR} = 0.53$; even the probability of observing a positive point estimate ($\widehat{\mathrm{SR}} > 0$) is only **~60%**.
    - At $N_2 = 120$ sessions ($0.48$ yr): $\mathrm{SE}(\widehat{\mathrm{SR}}) \approx 1.44$ at $\mathrm{SR} = 0$ and $1.53$ at $\mathrm{SR} = 0.53$ (one-sided 5% power **~10%**; $\mathbb{P}(\widehat{\mathrm{SR}} > 0) \approx 64\%$).
  - **Pre-specified directional / economic consistency threshold (H2b, secondary to H2a):**
    - `selected_market` gross Sharpe $> 0$, net-of-6.5bps Sharpe $> 0$, break-even round-trip cost $c^* > 6.5$ bps, 200-draw within-day permutation $p < 0.10$ on gross Sharpe (E10/E13 protocol), and `ensemble` net-of-6.5bps Sharpe $> 0$. Because of the ~2.0 Sharpe SE, H2b is explicitly designated as an economic consistency check, **not** a formal $\alpha = 0.05$ significance gate at 60 sessions.

### H3 — Non-F&O Control Universe (No Shift Across Regimes) and Difference-in-Differences

CAS Phase 1 applied exclusively to F&O-eligible equities (`main.tex` Section `sec:cas`). Cash-only (non-F&O) NSE equities stayed on the `09:15–15:30` (375-bar) continuous schedule and `15:00–15:30` VWAP close across all three regimes (A, B, A').

- **Data-status disclosure:** As of `2026-11-26`, **we do not yet hold 1-minute OHLCV data for any non-F&O stocks**, and zero non-F&O analyses have been performed. The selection rule below is completely mechanical so the control panel cannot be cherry-picked later.

#### Mechanical Control-Universe Selection Rule (Frozen Now)

1. **Named authoritative sources and reference date:**
   - **NSE UDiFF Cash Market (CM) Bhavcopy** (`BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip`, `https://nsearchives.nseindia.com/content/cm/`) for every trading day in **July 2026 (`2026-07-01` through `2026-07-31`)**, the final calendar month strictly prior to CAS Phase 1.
   - **NSE UDiFF F&O Bhavcopy** (`BhavCopy_NSE_FO_0_0_0_YYYYMMDD_F_0000.csv.zip`) over **`2024-07-01` through `2026-11-26`** (to exclude every F&O stock).
   - **NSE Official Market Capitalisation list as of `2026-07-31`** (NSE monthly listed-company market-cap archive). *Deterministic fallback fixed in advance:* if July 2026 official market capitalisation is unavailable in NSE's public archive for $> 10\%$ of eligible candidates, drop `log_mcap` and compute the exact same Euclidean distance over the two guaranteed UDiFF CM bhavcopy fields (`log_turn`, `log_px`) only.
2. **Mechanical eligibility screen (applied before fetching any intraday prices or returns):**
   - `SctySrs == "EQ"` on every trading session of July 2026 (`2026-07-01` to `2026-07-31`).
   - **Strictly non-F&O:** Ticker does **not** appear with `FinInstrmTp == "STF"` in any NSE UDiFF F&O bhavcopy between `2024-07-01` and `2026-11-26` (if a matched control stock is newly inducted into F&O after `2026-11-26`, it is masked out from its F&O inclusion date onward via the day-varying panel rule).
   - Minimum liquidity and price floor (to prevent stale 1-minute bars): July 2026 median daily traded value `TtlTrfVal >= INR 10 crore` (`1e8` INR) and `2026-07-31` closing price `ClsPric >= INR 50`.
   - Valid `nse_cm` exchange token (`FinInstrmId` from the `2026-07-31` CM bhavcopy) present in the Kotak Neo historical 1-minute API with $\le 5\%$ missing bars on at least 90% of trading sessions in Regime A (`2024-07-01` to `2026-07-31`).
3. **Sample size $N_{\text{ctrl}}$:**
   - **Primary control set:** **$N_{\text{ctrl}} = 24$** non-F&O stocks (**2-to-1 nearest-neighbour match without replacement** to the 12 banks). Twenty-four stocks reduce control-arm daily Spearman IC noise by $\approx \sqrt{23/11} = 1.45\times$ while remaining liquid.
   - **Size-matched sensitivity subset:** The exact **1-to-1 ($N = 12$)** best-match subset (1 control per bank) is reported alongside to verify invariance to cross-sectional size.
4. **Distance metric and deterministic assignment:**
   - For each bank $i \in \texttt{BANKS}$ and eligible candidate $j$, compute three July 2026 covariates:
     - $x_1 = \ln(\text{MarketCap}_{\texttt{2026-07-31}})$
     - $x_2 = \ln(\operatorname{median}_{\text{Jul 2026}}(\texttt{TtlTrfVal}))$
     - $x_3 = \ln(\texttt{ClsPric}_{\texttt{2026-07-31}})$
   - Standardize each covariate by the 12-bank mean and standard deviation: $\tilde{x}_k = (x_k - \mu_{k,\text{banks}}) / \sigma_{k,\text{banks}}$.
   - Euclidean distance: $D(i, j) = \sqrt{\sum_{k} (\tilde{x}_{k, i} - \tilde{x}_{k, j})^2}$.
   - Assign 24 distinct control stocks by **global minimum-total-distance bipartite matching** (`scipy.optimize.linear_sum_assignment` on the $24 \times M$ cost matrix duplicating each of the 12 banks twice; ties broken by ascending ASCII order of `TckrSymb`). If any matched ticker fails the Kotak Neo 90% Regime-A clean-session data screen upon fetch, remove it from the candidate pool and re-run `linear_sum_assignment` **once** before any IC or return is computed. Commit the resulting frozen list to `configs/control_nonfo_2026-12-07.yaml` (with post-match covariate balance table) **before** evaluating H3.
   - *Expected covariate gap note:* Because NSE's largest banks sit in F&O, non-F&O matches will mechanically be smaller and less liquid than `HDFCBANK`/`ICICIBANK`/`SBIN`; matching therefore selects the largest, highest-turnover non-F&O equities on NSE, and the covariate balance table will be reported transparently.

#### H3a — No Regime Shift in Non-F&O Control Stocks

Scan `last30` IC on the $N_{\text{ctrl}} = 24$ non-F&O panel across the same `14:45–15:28` IST grid in Regimes A (`2024-07-01`–`2026-07-31`), B (`2026-08-03`–`2026-12-04`), and A' (`2026-12-07` onward; $N_1 = 60$, $N_2 = 120$).

- **Pass threshold (H3a):**
  1. **No Phase-1 jump to `15:04`:** In Regime B, non-F&O stocks do **not** exhibit a statistically significant Phase-1 surge at `15:04`: either $\overline{\mathrm{IC}}_{\text{ctrl}, B}(\texttt{15:04}) - \overline{\mathrm{IC}}_{\text{ctrl}, A}(\texttt{15:04})$ has two-sided NW $p \ge 0.05$ ($|t_{\text{NW}}| < 1.96$), OR the change is negative ($\le 0$).
  2. **No peak-location shift:**
     - *Case 1 (controls show a closing-window peak in Regime A, $\max_{m \in [14:45, 15:28]} \overline{\mathrm{IC}}_{\text{ctrl}, A}(m) \ge 0.025$):* Both $|m^*_{\text{ctrl}, B} - m^*_{\text{ctrl}, A}| \le 5$ minutes and $|m^*_{\text{ctrl}, A'} - m^*_{\text{ctrl}, A}| \le 5$ minutes, and the `15:19 - 15:04` gap does not shift significantly in Regime B vs. A (two-sided NW $|t| < 1.96$).
     - *Case 2 (controls have no closing-window reversal peak in Regime A, $\max_m \overline{\mathrm{IC}}_{\text{ctrl}, A}(m) < 0.025$):* $\overline{\mathrm{IC}}_{\text{ctrl}, B}(\texttt{15:04}) < 0.030$ with two-sided NW $p \ge 0.05$ (no spurious `15:04` spike appears in Regime B).
- **Fail threshold (H3a):** Non-F&O controls shift their IC peak into `15:04 ± 3 min` during Regime B with $\overline{\mathrm{IC}}_{\text{ctrl}, B}(\texttt{15:04}) - \overline{\mathrm{IC}}_{\text{ctrl}, A}(\texttt{15:04}) > 0$ at two-sided NW $p < 0.05$.

#### H3b — Difference-in-Differences (F&O Banks minus Non-F&O Controls, Regime B vs. A / A')

Because F&O stocks had **no `15:19` bar in Regime B** (continuous trading ended at `15:14`), the only clock minute observed in continuous trading for *both* groups across *all three* regimes is **`15:04`** (fill at `15:05` open)—which was `n_bars - 11` for F&O banks *only* in Regime B, and `n_bars - 26` for F&O banks in A and A' (and always `n_bars - 26` for non-F&O controls).

- **Daily paired contrast (on common trading sessions $d$):**
  $$D_d(\texttt{15:04}) = \mathrm{IC}_{\text{Banks}, d}(\texttt{15:04}) - \mathrm{IC}_{\text{Ctrl}, d}(\texttt{15:04}).$$
- **Estimand (HAC OLS regression, `scripts/paper/common.py:hac_ols` with Bartlett bandwidth $L = \lfloor 4 (n/100)^{2/9} \rfloor$):**
  $$D_d(\texttt{15:04}) = \alpha + \beta_{\text{DiD}} \cdot \mathbf{1}\{d \in \text{Regime B}\} + \varepsilon_d.$$
  Under the closing-window mechanism, $\beta_{\text{DiD}} > 0$ (F&O banks gain IC at `15:04` relative to non-F&O controls specifically during Regime B, then lose that excess when Regime A' begins):
  1. **Full A–B–A' DiD (Primary DiD test):** Estimated over $d \in A \cup B \cup A'$ (`2024-07-01` through the read date): $\beta_{\text{DiD}}(B \text{ vs } A \cup A')$.
  2. **Purely prospective DiD leg:** Estimated over $d \in B \cup A'$ only: $\beta_{\text{DiD}}(B \text{ vs } A') = [\overline{\mathrm{IC}}_{\text{Banks}, B}(\texttt{15:04}) - \overline{\mathrm{IC}}_{\text{Banks}, A'}(\texttt{15:04})] - [\overline{\mathrm{IC}}_{\text{Ctrl}, B}(\texttt{15:04}) - \overline{\mathrm{IC}}_{\text{Ctrl}, A'}(\texttt{15:04})]$.
  3. **Retrospective DiD leg (reported for completeness):** Estimated over $d \in A \cup B$: $\beta_{\text{DiD}}(B \text{ vs } A)$.
- **Pre-specified Pass / Fail Thresholds (H3b):**
  - **Pass (H3b):** $\hat{\beta}_{\text{DiD}}(B \text{ vs } A \cup A') > 0$ with one-sided HAC $p < 0.05$ ($t_{\text{NW}} \ge 1.645$), **and** the purely prospective leg $\hat{\beta}_{\text{DiD}}(B \text{ vs } A') > 0$ (directional agreement).
  - **Fail (H3b):** $\hat{\beta}_{\text{DiD}}(B \text{ vs } A \cup A') \le 0$ or $\hat{\beta}_{\text{DiD}}(B \text{ vs } A') \le 0$ with $t_{\text{NW}} \le -1.645$.
  - **Honest power note for DiD:** Assuming $\sigma(\mathrm{IC}_{\text{Banks}}) \approx 0.35$, $\sigma(\mathrm{IC}_{\text{Ctrl}, 24}) \approx 0.22$, and non-negative cross-group correlation, $\mathrm{sd}(D_d) \le 0.41$. Over ~84 Regime B sessions and 512 + 60 = 572 Regime $A \cup A'$ sessions, $\mathrm{SE}(\hat{\beta}_{\text{DiD}}(B \text{ vs } A \cup A')) \approx 0.41\sqrt{1/84 + 1/572} \approx 0.048$ (and $\approx 0.069$ for the prospective $B \text{ vs } A'$ leg alone at $N_1 = 60$, falling to $\approx 0.058$ at $N_2 = 120$). Thus the prospective leg alone is underpowered for a $0.033$ effect and is checked for sign consistency, while the pooled $B \text{ vs } A \cup A'$ DiD carries the formal $\alpha = 0.05$ test.

---

## 4. Secondary and Exploratory Analyses (Explicitly Non-Confirmatory)

The following analyses will be run with the exact frozen code and reported in a clearly separated **Exploratory Results** section. No confirmatory pass/fail claims will be made from them.

1. **Non-bank F&O sectors (`IT`, `AUTO`, `PHARMA`, and `NON-BANKS (EW, 36)`):**
   - Exact 36 tickers in `configs/sectors.yaml` (`METALS` remains excluded), day-varying panel (`min_symbols=8`, `min_bars=300`), `ALLIN65` costs, `selected_market`, `ensemble`, and `14:45–15:28` IC scan in Regime A'.
   - *Exploratory question:* In Phase 1 (55 sessions), pooled non-banks turned negative (net SR `-2.37`, Pharma IC `-0.045`, while IT `0.043` and Auto `0.028` stayed positive). Does Regime A' restore positive IC at `15:19` across all three sectors, or did Pharma/non-banks permanently decay?
2. **`selected_limit` (`limit5/mkt`, `ALLIN65`):**
   - Run alongside `selected_market` on banks and non-banks, **always paired with its 200-draw within-day permutation null** (mean, SD, permutation $p$-value) and 2-bp / 5-bp trade-through proxies (`scripts/paper/e10_limit_entry.py`, `e13_null_sectors.py`). Because E10/E13 demonstrated $+0.75$ to $+0.86$ of score-free Sharpe from bar-touch fills, `selected_limit` cannot be used to support tradability or H2.
3. **Execution at the Closing Auction Session (`15:30–15:40`) Price and E7 Microstructure Diagnostics:**
   - Re-run `scripts/paper/e11_close_execution.py` (`3.25` bps/side = 6.5 bps round trip, carry omitted) in Regime A' comparing three execution prices for `selected_market` and `ensemble` (decisions fixed at `15:19`): (i) `15:19` decision bar close, (ii) `15:29` last continuous bar close, and (iii) NSE UDiFF CM bhavcopy `ClsPric` (the executable `15:30–15:40` CAS equilibrium price).
   - Re-run `scripts/paper/e7_futures.py` diagnostics in Regime A' to measure whether the `|last_bar - ClsPric|` gap (which rose from `6.96` to `24.98` bps in Phase 1), cash-futures tracking error SD (`19.1` to `46.7` bps), and bank futures turnover (down `35–45%`) revert toward pre-CAS norms under the shorter 10-minute `15:30–15:40` auction and restored `15:00–15:30` expiring F&O VWAP settlement.

---

## 5. Falsification Criteria vs. Bid-Ask-Bounce Alternative

### 5.1 What Falsifies the Closing-Window Mechanism

The closing-window hypothesis is **falsified** if, by the Final Read ($N_2 = 120$; or decisively at $N_1 = 60$), any of the following occurs:

1. **Stuck at `15:04` (clock-time artifact):** The bank IC peak in Regime A' remains near `15:04` ($m^* \in [\texttt{15:01}, \texttt{15:07}]$ with $\overline{\mathrm{IC}}(\texttt{15:04}) > \overline{\mathrm{IC}}(\texttt{15:19})$) despite continuous trading returning to `15:30`.
2. **Signal extinction:** $\overline{\mathrm{IC}}(\texttt{15:19}) \le 0$ (or upper 95% confidence bound below `0.030`) and $\max_{m \in [14:45, 15:28]} \overline{\mathrm{IC}}(m) \le 0.020$, indicating that the pre-CAS bank result was selection/overfitting or depended exclusively on pre-CAS `15:00–15:30` cash VWAP pricing that no longer applies to the cash close.
3. **Parallel shift in unaffected non-F&O controls:** Non-F&O cash-only stocks show the same Regime B `15:04` elevation as F&O banks ($\hat{\beta}_{\text{DiD}}(B \text{ vs } A \cup A') \le 0$), attributing Phase 1's shift to a market-wide confounder rather than the CAS schedule change.

### 5.2 What Supports the Bid-Ask-Bounce Alternative

As noted in `main.tex` (Section `sec:closing`), 1-minute OHLCV bars lack L1 bid/ask quotes, so an intraday reversal signal could reflect either (a) institutional closing-VWAP / dealer inventory unwinding, or (b) bid-ask bounce (sorting on bar closes buys stocks that printed at the bid at `15:19` and sells stocks that printed at the ask). Regime A' provides a clean diagnostic because the `15:30–15:40` CAS equilibrium price is a **single-price batch auction with no bid-ask spread**:

- **Evidence supporting bid-ask bounce:**
  1. **Rapid pre-close decay (`15:19` $\to$ `15:29` $\to$ CAS):** Even if H1 and H2a pass at `15:19`, waiting 10 minutes to the `15:29` last bar or executing at the `15:30–15:40` CAS equilibrium price eliminates **$\ge 60\%$ of `selected_market`'s gross bps/day** (mirroring pre-CAS Table `tab:e11`, where `15:19 -> 15:29` cut gross edge by 68%, from `5.78` to `1.86` bps/d) and drops CAS-executed break-even cost below `6.5` bps.
  2. **End-of-session / spread concentration:** The `14:45–15:28` scan shows either a flat intraday bounce profile or a sharp spike only at the final 1–2 minutes (`15:27–15:28`) rather than around `15:19`, and cross-stock gross edge correlates positively with E15 bar-based spread proxies (Abdi–Ranaldo, Roll, tick/price).
- **Evidence against pure bid-ask bounce (favoring inventory / closing-flow reversal):**
  1. **Survival at the CAS equilibrium price:** `selected_market` executed at the `15:30–15:40` CAS price retains **$\ge 50\%$** of its `15:19` gross bps/day and clears `6.5` bps break-even (mirroring Phase 1 in Table `tab:e11`, where `5.51 / 7.26 = 76%` of gross edge survived at the CAS price and `ensemble` retained `5.55 / 5.72 = 97%`). Single-bar bid-ask bounce at `15:19` cannot persist into a single-price batch clearing 11–21 minutes later.
- **Limitation:** Even with the CAS-price diagnostic, OHLCV data cannot definitively rule out multi-minute quote-midpoint bounce without tick-level L1 quote/trade-sign data, which remains outside the current dataset.

---

## 6. Deviations Policy

This pre-registration is frozen at commit time and integrity-checked via its sibling SHA-256 digest (`docs/paper/preregistration_2026-12-07.sha256`).

1. **No post-hoc rule changes:** No score definition, decision offset, book size ($k_\text{in}, k_\text{out}$), cost (`ALLIN65`), pass/fail threshold, or control-matching formula may be changed after inspecting any data from `2026-12-07` onward.
2. **External / operational contingencies handled mechanically:**
   - *SEBI postponement or amendment of the 7 December 2026 effective date:* Regime A' start date $d_1$ shifts automatically to the actual NSE effective date of the `15:30` continuous-trading restoration; $N_1 = 60$ and $N_2 = 120$ count valid sessions from that effective date.
   - *Exchange half-days / Muhurat sessions / technical halts:* Automatically excluded by the frozen `min_bars = 300` panel filter (`src/traderjev/panel.py:40`).
   - *Constituent corporate events (merger, delisting, suspension, or F&O status change):* Handled automatically by the day-varying panel mask (`min_symbols = 8`, `tradable` carry-forward in `rank_book()`). If a bank constituent is permanently delisted/merged, it is masked out from its last trading day onward and never replaced.
   - *NSE July 2026 market-cap archive unavailability:* Triggers the pre-specified 2D (`log_turn`, `log_px`) fallback defined in Section 3 (H3).
   - *Software bug discovery:* If a bug is discovered in the evaluation code after freeze, the post-study report (`runs/paper/prereg_2026-12-07/report.md`) must report **both** the exact frozen-commit output (if runnable) and the bug-fixed output side by side.
3. **Mandatory Deviations Log:** Any deviation from this document—operational, regulatory, or computational—must be documented in a timestamped **Deviations Appendix** in the final evaluation report with the exact git commit hash, rationale, and side-by-side impact on every primary statistic (H1, H2, H3, DiD).
