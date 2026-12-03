"""E9: forward period from 2026-10-07 with the frozen classical books - an execution check.

Raw Kotak bars from data/raw/kotak plus the forward download in data/raw/kotak_fwd are cleaned
with the unchanged pipeline (session grid, corporate actions, sanity) into data/clean_fwd/1min,
so the research clean files are not touched. A forward panel is built from those, the overlap
with the research panel is checked bar for bar, and the frozen books are run with trading from
the first session after the research panel ends.

Nothing is chosen here. With ~2 weeks of sessions this cannot confirm or reject the edge; it is
reported as an execution / data-pipeline check with a confidence interval.

    PYTHONPATH=src python scripts/paper/e9_forward.py
"""
import sys

import numpy as np
import pandas as pd

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, nw_tstat, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.config import DATA, RAW, load_config  # noqa: E402
from edge_vs_cost.data.clean import (adjust_corporate_actions, load_raw, sanity,  # noqa: E402
                                  to_session_grid)

OUT = RUNS / "e9"
CLEAN_FWD = DATA / "clean_fwd" / "1min"
SYMS = panel.BANKS + panel.INDICES


def clean_forward(cfg):
    s = cfg["session"]
    CLEAN_FWD.mkdir(parents=True, exist_ok=True)
    rows = []
    for sym in SYMS:
        old = load_raw(sym, "kotak")
        new = load_raw(sym, "kotak_fwd")
        raw = pd.concat([old, new])
        raw = raw[~raw.index.duplicated(keep="last")].sort_index()
        df, _ = to_session_grid(raw, s["first_bar"], s["last_bar"], s["max_missing_frac"])
        df, ca = adjust_corporate_actions(df, sym)
        df, _ = sanity(df)
        df.to_parquet(CLEAN_FWD / f"{sym}.parquet")
        rows.append(dict(symbol=sym, last_day=df.index[-1].date(), fwd_raw_rows=len(new),
                         corporate_actions=len(ca) if ca else 0))
    return pd.DataFrame(rows)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    cl = clean_forward(cfg)
    ref = panel.load()
    fp = panel.build_panel(SYMS, CLEAN_FWD)
    first_fwd = ref.days[-1] + pd.Timedelta(days=1)
    fwd_days = fp.days[fp.days >= first_fwd]

    # overlap check: same closes on the research sessions
    common = ref.days.intersection(fp.days)
    i_r, i_f = ref.days.get_indexer(common), fp.days.get_indexer(common)
    cols_r = [ref.sym(s) for s in SYMS]
    cols_f = [fp.sym(s) for s in SYMS]
    a, b = ref.c[i_r][..., cols_r], fp.c[i_f][..., cols_f]
    both = np.isfinite(a) & np.isfinite(b)
    mism = float((np.abs(a[both] / b[both] - 1) > 1e-6).mean())

    cols = [fp.sym(s) for s in panel.BANKS]
    # trading starts START sessions in, as in the research run; only forward days are reported
    res = CC.run_both(fp, cols, fp.days[CC.CD.START])
    ic = CC.last30_ic(fp, cols)
    rows = []
    for (book, cst), pnl in res.items():
        x = pnl[pnl.index >= first_fwd]
        mu, se, t = nw_tstat(x, lags=1)
        full = pnl[pnl.index > pd.Timestamp("2024-06-30")]
        rows.append(dict(book=book, costs=cst, days=len(x), bps_day=mu, se=se, t=t,
                         ci95_lo=mu - 1.96 * se, ci95_hi=mu + 1.96 * se, cum_bps=x.sum(),
                         research_oos_bps_day=full[full.index < first_fwd].mean()))
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "forward.csv", index=False)
    ic_f = ic[ic.index >= first_fwd].dropna()
    daily = pd.DataFrame({f"{b}_{c}": v[v.index >= first_fwd] for (b, c), v in res.items()})
    daily["last30_ic"] = ic_f
    daily.to_csv(OUT / "forward_daily.csv")
    lines = ["# E9: forward period (frozen classical books)", "",
             f"Research panel ends {ref.days[-1].date()}; forward sessions "
             f"{fwd_days[0].date() if len(fwd_days) else '-'} .. {fp.days[-1].date()} "
             f"({len(fwd_days)} sessions). Overlap check: {len(common)} common sessions, share "
             f"of bars whose close differs from the research panel: {mism:.2e}.", "",
             md(tab, index=False, fmt="{:.2f}"), "",
             f"last30 IC over the forward sessions: mean {ic_f.mean():.3f} over {len(ic_f)} days.",
             "", "Daily (bps of capital):", "", md(daily, fmt="{:.2f}"), "",
             "Cleaning summary:", "", md(cl, index=False), "",
             "With this few sessions the 95% interval spans several times the research OOS mean; "
             "the forward window checks that the pipeline runs unchanged, not the edge."]
    write_report("e9", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
