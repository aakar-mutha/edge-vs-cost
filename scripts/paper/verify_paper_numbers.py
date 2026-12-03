"""Check the paper's headline numbers against the published outputs under runs/paper/.

Each check does two things:
  1. recomputes the number from a CSV (or report table) in runs/paper/ and rounds it to the
     precision printed in the paper, and
  2. confirms that exact printed string appears in docs/paper/main.tex.

A check passes only if both hold. Exit code 0 iff every check passes. Needs no vendor data:

    uv run python scripts/paper/verify_paper_numbers.py
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs" / "paper"
TEX = ROOT / "docs" / "paper" / "main.tex"


@dataclass
class Check:
    name: str
    source: str                      # runs/paper-relative file the value comes from
    compute: Callable[[], float]     # value from the output files
    paper: float                     # value as printed in the paper
    decimals: int                    # precision printed in the paper
    tex: tuple[str, ...]             # literal strings that must appear in main.tex


def _csv(rel: str) -> pd.DataFrame:
    return pd.read_csv(RUNS / rel)


def _row(df: pd.DataFrame, **eq) -> pd.Series:
    m = pd.Series(True, index=df.index)
    for k, v in eq.items():
        m &= df[k] == v
    sel = df[m]
    if len(sel) != 1:
        raise ValueError(f"expected 1 row for {eq}, got {len(sel)}")
    return sel.iloc[0]


def _md_table_value(rel: str, row_key: str, col: str) -> float:
    """Value from a pipe-delimited Markdown table in a report (first table with `col`)."""
    lines = (RUNS / rel).read_text(encoding="utf-8").splitlines()
    header = None
    for ln in lines:
        if not ln.startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if col in header and cells[0] == row_key:
            return float(cells[header.index(col)])
    raise ValueError(f"{row_key}/{col} not found in {rel}")


def e10(entry: str, col: str = "sr_oos") -> float:
    return float(_row(_csv("e10/entry_decomposition.csv"), score="random (mean of 200)", entry=entry)[col])


def e13(entry: str, col: str = "null_mean_sr_oos") -> float:
    return float(_row(_csv("e13/table.csv"), sector="NON-BANKS (EW)", entry=entry)[col])


def e5(costs: str, col: str) -> float:
    return float(_row(_csv("e5/books.csv"), sector="NON-BANKS (EW)", book="selected_market", costs=costs)[col])


def e14(col: str) -> float:
    return float(_row(_csv("e14/summary.csv"), universe="NON-BANKS (EW)", score="last30", entry="market")[col])


def e3(col: str) -> float:
    return float(_row(_csv("e3/grid.csv"), q="q0.05", rule="barrier_tp3_sl2_max375")[col])


def e18_kept(book: str, variant: str) -> float:
    df = _csv("e18/skipbar.csv")
    base = _row(df, window="OOS (pre-break)", book=book, variant="baseline: 15:19 sig -> 15:19 close (E11)")
    skip = _row(df, window="OOS (pre-break)", book=book, variant=variant)
    return 100.0 * float(skip["gross_bps"]) / float(base["gross_bps"])


SKIP_A = "skip-bar (a): 15:18 sig -> 15:20 open"
SKIP_B = "skip-bar (b): 15:18 sig -> 15:20 close"

CHECKS: list[Check] = [
    # E10: random-score null on 12 banks
    Check("E10 bank limit5/mkt null SR (3dp)", "e10/entry_decomposition.csv",
          lambda: e10("limit5/mkt (frozen)"), 0.754, 3, ("0.754",)),
    Check("E10 bank limit5/mkt null SR (2dp, abstract)", "e10/entry_decomposition.csv",
          lambda: e10("limit5/mkt (frozen)"), 0.75, 2, ("Sharpe of 0.75",)),
    Check("E10 bank market null SR (3dp)", "e10/entry_decomposition.csv",
          lambda: e10("market"), 0.114, 3, ("0.114",)),
    Check("E10 bank market null SR (2dp, abstract)", "e10/entry_decomposition.csv",
          lambda: e10("market"), 0.11, 2, ("null is 0.11",)),
    # E13: unseen non-bank sectors
    Check("E13 non-bank pooled limit null SR (3dp)", "e13/table.csv",
          lambda: e13("limit5/mkt (frozen)"), 0.860, 3, ("0.860",)),
    Check("E13 non-bank pooled limit null SR (2dp)", "e13/table.csv",
          lambda: e13("limit5/mkt (frozen)"), 0.86, 2, ("null is 0.86",)),
    Check("E13 non-bank pooled market null SR (3dp)", "e13/table.csv",
          lambda: e13("market"), -0.048, 3, ("$-0.048$",)),
    Check("E13 non-bank pooled market null SR (2dp)", "e13/table.csv",
          lambda: e13("market"), -0.05, 2, ("$-0.05$",)),
    # E5: frozen non-bank selected_market book
    Check("E5 non-bank frozen gross Sharpe", "e5/books.csv",
          lambda: e5("gross", "sr_oos"), 1.84, 2, ("1.84 (2.76)", "gross Sharpe of 1.84")),
    Check("E5 non-bank frozen gross t-stat", "e5/books.csv",
          lambda: e5("gross", "t_oos"), 2.76, 2, ("$t=2.76$",)),
    Check("E5 non-bank break-even (bps)", "e5/books.csv",
          lambda: e5("net", "breakeven_bps_oos"), 7.87, 2, ("7.87",)),
    # E14: k_in x k_out surface around the frozen cell
    Check("E14 surface median gross Sharpe", "e14/summary.csv",
          lambda: e14("median_sr_gross"), 1.49, 2, ("median 1.49",)),
    Check("E14 cells with positive gross Sharpe (of 18)", "e14/summary.csv",
          lambda: e14("share_gross_pos") * e14("cells"), 17, 0, ("17 of 18",)),
    Check("E14 frozen cell rank on surface", "e14/summary.csv",
          lambda: e14("frozen_rank"), 6, 0, ("ranks 6th",)),
    # E12: M4 walk-forward on 12 banks
    Check("E12 LightGBM mean test IC", "e12/report.md",
          lambda: _md_table_value("e12/report.md", "lightgbm", "mean_ic"), 0.0438, 4, ("0.0438",)),
    Check("E12 logistic mean test IC", "e12/report.md",
          lambda: _md_table_value("e12/report.md", "logreg", "mean_ic"), 0.0423, 4, ("0.0423",)),
    # E3: frozen triple-barrier cell
    Check("E3 break-even = gross (bps/trade)", "e3/grid.csv",
          lambda: e3("gross"), 3.22, 2, ("\\textbf{3.22}",)),
    Check("E3 net at 6.5 bps (bps/trade)", "e3/grid.csv",
          lambda: e3("net"), -3.28, 2, ("$-3.28$",)),
    # E16: synthetic null
    Check("E16 bounce (c) reproduction of real A (%)", "e16/ranking.csv",
          lambda: 100.0 * float(_row(_csv("e16/ranking.csv"), scenario="(c) RW + bounce")["level_ratio_A"]),
          77, 0, ("77\\%",)),
    Check("E16 bounce (c) mean A (bps)", "e16/ranking.csv",
          lambda: float(_row(_csv("e16/ranking.csv"), scenario="(c) RW + bounce")["mean_A_bps"]),
          1.42, 2, ("$+1.42$",)),
    Check("E16 driftless RW (a) mean A (bps)", "e16/ranking.csv",
          lambda: float(_row(_csv("e16/ranking.csv"), scenario="(a) Pure RW")["mean_A_bps"]),
          0.01, 2, ("(a) Driftless random walk           & $+0.01$",)),
    Check("E16/E15 real mean A (bps)", "e16/ranking.csv",
          lambda: float(_row(_csv("e16/ranking.csv"), scenario="(c) RW + bounce")["real_mean_A_bps"]),
          1.84, 2, ("$+1.84$",)),
    # E17: fill decomposition
    Check("E17 OOS orders decomposed", "e17/reconciliation.csv",
          lambda: float(_row(_csv("e17/reconciliation.csv"), sector="TOTAL")["n_orders"]),
          53728, 0, ("53,728",)),
    # E18: skip-bar
    Check("E18 skip-bar (a) edge kept, selected_market (%)", "e18/skipbar.csv",
          lambda: e18_kept("selected_market", SKIP_A), 94, 0, ("94--96\\%",)),
    Check("E18 skip-bar (b) edge kept, selected_market (%)", "e18/skipbar.csv",
          lambda: e18_kept("selected_market", SKIP_B), 96, 0, ("94--96\\%",)),
    Check("E18 skip-bar (a) edge kept, ensemble (%)", "e18/skipbar.csv",
          lambda: e18_kept("ensemble", SKIP_A), 92, 0, ("92--94\\%",)),
    Check("E18 skip-bar (b) edge kept, ensemble (%)", "e18/skipbar.csv",
          lambda: e18_kept("ensemble", SKIP_B), 94, 0, ("92--94\\%",)),
]


def run(checks: list[Check] = CHECKS) -> list[dict]:
    tex = TEX.read_text(encoding="utf-8")
    rows = []
    for c in checks:
        try:
            val = c.compute()
            got = round(val, c.decimals)
            num_ok = abs(got - c.paper) < 0.5 * 10 ** (-c.decimals)
            err = ""
        except Exception as e:  # noqa: BLE001
            val, got, num_ok, err = float("nan"), float("nan"), False, f"{type(e).__name__}: {e}"
        missing = [t for t in c.tex if t not in tex]
        rows.append(dict(check=c.name, source=c.source, computed=val, rounded=got, paper=c.paper,
                         num_ok=num_ok, tex_ok=not missing,
                         ok=num_ok and not missing and not err,
                         note=err or (f"not in main.tex: {missing}" if missing else "")))
    return rows


def main() -> int:
    if not TEX.exists():
        print(f"missing {TEX}", file=sys.stderr)
        return 1
    rows = run()
    w = max(len(r["check"]) for r in rows)
    print(f"{'check':<{w}}  {'output value':>14}  {'paper':>9}  csv  tex  result")
    print("-" * (w + 46))
    for r in rows:
        print(f"{r['check']:<{w}}  {r['computed']:>14.6g}  {r['paper']:>9g}  "
              f"{'ok ' if r['num_ok'] else 'BAD'}  {'ok ' if r['tex_ok'] else 'BAD'}  "
              f"{'PASS' if r['ok'] else 'FAIL'}" + (f"  ({r['note']})" if r["note"] else ""))
    n_pass = sum(r["ok"] for r in rows)
    print("-" * (w + 46))
    print(f"{n_pass}/{len(rows)} checks passed against {TEX.relative_to(ROOT).as_posix()} "
          f"and {RUNS.relative_to(ROOT).as_posix()}/.")
    return 0 if n_pass == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
