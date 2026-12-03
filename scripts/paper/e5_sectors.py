"""E5: the frozen classical books replicated on other NSE F&O sectors (IT, AUTO, PHARMA).

Universes and tokens: configs/sectors.yaml (built by make_sector_config.py; all names have
stock futures). Raw 1-minute Kotak bars (fetch_paper_data.py) are cleaned with the unchanged
pipeline into data/clean_sector/1min. Vendor history is already split/bonus adjusted (checked
against overnight |gap| > 20% and bhavcopy closes).

Two panel variants are reported side by side:
  * day-varying (primary): keeps every full session (n_bars >= 300) with at least MIN_STOCKS (8)
    clean stocks; stocks failing cleaning on a day are NaN, masked out of ranking, and any held
    position in a missing stock is carried until its next tradable day (no dropped close orders);
  * intersection (comparison): legacy build_panel keeping only days where all 12 stocks pass.

Frozen books (nothing re-chosen):
  * selected_market (primary, given E10's limit-order simulator bias): last30, k_in 3, k_out 5,
    market entry, no stop;
  * selected_limit (reported beside primary): same rule with limit5/mkt entry;
  * ensemble: equal-capital average of the 36 multi-day market-order, no-stop configs.
START = 250 sessions, design <= 2024-06-30, OOS split at 2026-08-03 (CAS rollout). Break-even
round-trip cost (bps) is the headline metric alongside net Sharpe at 6.5 bps (`ALLIN65`).

    PYTHONPATH=src python scripts/paper/e5_sectors.py [--reclean]
"""
import argparse
import sys

import numpy as np
import pandas as pd
import yaml

sys.path[:0] = ["scripts/paper", "scripts"]
import classical_common as CC  # noqa: E402
from common import RUNS, md, nw_tstat, sharpe, write_report  # noqa: E402
from edge_vs_cost import panel  # noqa: E402
from edge_vs_cost.classical import signals as sg  # noqa: E402
from edge_vs_cost.classical.evaluate import DESIGN_END  # noqa: E402
from edge_vs_cost.classical.portfolio import rank_book  # noqa: E402
from edge_vs_cost.config import CONFIGS, DATA, load_config  # noqa: E402
from edge_vs_cost.data.clean import (adjust_corporate_actions, load_raw, sanity,  # noqa: E402
                                  to_session_grid)
from edge_vs_cost.engine import ALLIN65, Engine  # noqa: E402

OUT = RUNS / "e5"
CLEAN_SEC = DATA / "clean_sector" / "1min"
FACTORS = np.array([1.25, 4 / 3, 1.5, 2, 2.5, 3, 4, 5, 10])
LATEST_START = pd.Timestamp("2022-01-31")
MIN_STOCKS = 8
BREAK = pd.Timestamp("2026-08-03")


def detect_actions(df: pd.DataFrame, sym: str) -> list[dict]:
    day = df.index.normalize()
    d = df.groupby(day).agg(open=("open", "first"), close=("close", "last"))
    ratio = d["close"].shift(1) / d["open"]
    out = []
    for t, r in ratio.dropna().items():
        if abs(np.log(r)) < np.log(1 / 0.8):
            continue
        k = np.argmin(np.abs(FACTORS / r - 1))
        if abs(FACTORS[k] / r - 1) < 0.03:
            out.append(dict(symbol=sym, ex_date=str(t.date()), price_factor=float(FACTORS[k]),
                            observed=round(float(r), 4), note="standard factor"))
        elif abs(np.log(r)) > np.log(1 / 0.75):
            out.append(dict(symbol=sym, ex_date=str(t.date()), price_factor=float(r),
                            observed=round(float(r), 4), note="observed ratio (non-standard)"))
        else:
            out.append(dict(symbol=sym, ex_date=str(t.date()), price_factor=np.nan,
                            observed=round(float(r), 4), note="gap 20-25%, NOT adjusted"))
    return out


def clean_sector(syms, cfg, bhav, reclean: bool = False):
    s = cfg["session"]
    CLEAN_SEC.mkdir(parents=True, exist_ok=True)
    acts, rows = [], []
    for sym in syms:
        out_path = CLEAN_SEC / f"{sym}.parquet"
        applied = 0
        if out_path.exists() and not reclean:
            df = pd.read_parquet(out_path)
            a = detect_actions(df, sym)
            acts += a
        else:
            try:
                raw = load_raw(sym, "kotak")
            except FileNotFoundError:
                rows.append(dict(symbol=sym, status="no raw data"))
                continue
            df, _ = to_session_grid(raw, s["first_bar"], s["last_bar"], s["max_missing_frac"])
            a = detect_actions(df, sym)
            acts += a
            todo = pd.DataFrame([x for x in a if np.isfinite(x["price_factor"])],
                                columns=["symbol", "ex_date", "price_factor"])
            df, log = adjust_corporate_actions(df, sym, todo, tol=0.05)
            applied = sum(x["applied"] for x in log)
            df, _ = sanity(df)
            df.to_parquet(out_path)
        last = df[df.index.normalize().tz_localize(None) == pd.Timestamp("2026-10-19")]
        lc = float(last.close.iloc[-1]) if len(last) else np.nan
        rows.append(dict(symbol=sym, status="ok", first_day=df.index[0].date(),
                         last_day=df.index[-1].date(), days=df.index.normalize().nunique(),
                         adjustments=applied,
                         close_1019=lc, bhav_close=bhav.get(sym, np.nan),
                         close_vs_bhav_pct=100 * (lc / bhav.get(sym, np.nan) - 1)))
    return pd.DataFrame(rows), pd.DataFrame(acts)


def summarize(pnl: pd.Series, cost: pd.Series | None = None,
              oos_start=None, oos_end=None) -> dict:
    d = pnl[pnl.index <= DESIGN_END]
    o = pnl[pnl.index > DESIGN_END]
    if oos_start is not None:
        o = o[o.index >= oos_start]
    if oos_end is not None:
        o = o[o.index <= oos_end]
    mu, _, t = nw_tstat(o)
    be = np.nan
    if cost is not None:
        co = cost.reindex(o.index)
        c_mean = float(co.mean())
        if c_mean > 0:
            # pnl = gross_incl_carry - cost, with cost = 6.5 bps per unit round trip
            be = 6.5 * float((o + co).mean()) / c_mean
    return dict(days_oos=len(o), breakeven_bps_oos=be, sr_design=sharpe(d), sr_oos=sharpe(o),
                bps_day_oos=mu, t_oos=t)


def coverage_row(sector: str, p_var: panel.Panel, p_int: panel.Panel, cl: pd.DataFrame) -> dict:
    avail = len(p_var.days)
    kept = len(p_int.days)
    dropped = avail - kept
    present = p_var.days.isin(p_int.days)
    holes = int((~present & np.concatenate([[True], present[:-1]])).sum())
    sub = cl[(cl.sector == sector) & (cl.status == "ok")].sort_values("days")
    worst = f"{sub.iloc[0].symbol} ({int(sub.iloc[0].days)})" if len(sub) else ""
    mean_n = float(np.isfinite(p_var.c[np.arange(len(p_var.days)),
                                       sg.decision_slots(p_var)]).sum(axis=1).mean())
    return dict(sector=sector, sessions_avail=avail, day_varying_days=avail,
                mean_stocks_day=mean_n, intersection_days=kept, days_dropped=dropped,
                dropped_pct=100 * dropped / avail if avail else np.nan,
                separate_holes=holes, worst_stock=worst)


def run_universe(p: panel.Panel, names: list[str], day_varying: bool):
    cols = [p.sym(s) for s in names]
    first = p.days[CC.CD.START]
    slots = sg.decision_slots(p)
    scores = CC.CD.build_scores(p, cols)
    tradable = (np.isfinite(p.c[np.arange(len(p.days)), slots]) if day_varying else None)
    sel_mkt = rank_book(scores["last30"], cols, slots, 3, 5, start=CC.CD.START,
                        tradable=tradable)
    sel_lim = rank_book(scores["last30"], cols, slots, 3, 5, order_kw=CC.CD.LIMIT,
                        start=CC.CD.START, tradable=tradable)
    ens = [rank_book(sc, cols, slots, k, k + extra, start=CC.CD.START, tradable=tradable)
           for sc in scores.values() for k in (2, 3, 4) for extra in (0, 2, 4)]

    eng = Engine(p)
    all_books = [sel_mkt, sel_lim] + ens
    rows, daily_by_book = [], {}
    for cname, cst in [("gross", CC.GROSS), ("net", ALLIN65)]:
        rr = eng.run_many(all_books, cst)
        items = [
            ("selected_market", rr[0].daily),
            ("selected_limit", rr[1].daily),
            ("ensemble", pd.DataFrame({
                "pnl": pd.concat([r.daily["pnl"] for r in rr[2:]], axis=1).mean(1),
                "cost": pd.concat([r.daily["cost"] for r in rr[2:]], axis=1).mean(1),
            })),
        ]
        for bname, df in items:
            df = df[df.index >= first]
            c_ser = df["cost"] if cname == "net" else None
            rows.append(dict(book=bname, costs=cname, **summarize(df["pnl"], c_ser)))
            daily_by_book[(bname, cname)] = df[["pnl", "cost"]]

    ic = CC.last30_ic(p, cols)
    ic = ic[ic.index >= first]
    mu, _, t = nw_tstat(ic.dropna())
    o = ic[ic.index > DESIGN_END].dropna()
    mo, _, to = nw_tstat(o)
    o_pre = o[o.index < BREAK]
    o_post = o[o.index >= BREAK]
    mpre, _, tpre = nw_tstat(o_pre)
    mpost, _, tpost = nw_tstat(o_post)
    ic_info = dict(ic=mu, ic_t=t, ic_oos=mo, ic_oos_t=to,
                   ic_pre=mpre, ic_pre_t=tpre, ic_post=mpost, ic_post_t=tpost,
                   first=first.date(), last=p.days[-1].date(),
                   trading_days=len(p.days) - CC.CD.START, n_stocks=len(names))
    return rows, daily_by_book, ic_info


def break_rows(sector: str, dbook: dict) -> list[dict]:
    out = []
    windows = [
        ("OOS pre-break (to 2026-07-31)", None, BREAK - pd.Timedelta(days=1)),
        ("OOS post-break (2026-08-03..)", BREAK, None),
    ]
    for bname in ("selected_market", "selected_limit", "ensemble"):
        df_net = dbook[(bname, "net")]
        df_gr = dbook[(bname, "gross")]
        for wname, a, z in windows:
            sn = summarize(df_net["pnl"], df_net["cost"], oos_start=a, oos_end=z)
            sg_ = summarize(df_gr["pnl"], None, oos_start=a, oos_end=z)
            out.append(dict(
                sector=sector, book=bname, window=wname, days=sn["days_oos"],
                breakeven_bps=sn["breakeven_bps_oos"],
                gross_sr=sg_["sr_oos"], gross_bps_d=sg_["bps_day_oos"], gross_t=sg_["t_oos"],
                net_sr=sn["sr_oos"], net_bps_d=sn["bps_day_oos"], net_t=sn["t_oos"],
            ))
    return out


def ew_aggregate(daily_list_map: dict) -> tuple[list[dict], dict]:
    rows, ew_dbook = [], {}
    for bname in ("selected_market", "selected_limit", "ensemble"):
        for cname in ("gross", "net"):
            dfs = daily_list_map[(bname, cname)]
            if not dfs:
                continue
            common_idx = dfs[0].index
            for d in dfs[1:]:
                common_idx = common_idx.intersection(d.index)
            pnl = pd.concat([d.loc[common_idx, "pnl"] for d in dfs], axis=1).mean(1)
            cost = pd.concat([d.loc[common_idx, "cost"] for d in dfs], axis=1).mean(1)
            ew_dbook[(bname, cname)] = pd.DataFrame({"pnl": pnl, "cost": cost})
            rows.append(dict(sector="NON-BANKS (EW)", book=bname, costs=cname,
                             **summarize(pnl, cost if cname == "net" else None)))
    return rows, ew_dbook


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reclean", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    sec = yaml.safe_load((CONFIGS / "sectors.yaml").read_text())
    bhav = {k: v.get("bhav_close") for k, v in sec["symbols"].items()}

    rows_var, rows_int, ic_var, ic_int, cov_rows, brk_rows = [], [], [], [], [], []
    cleans, actions, skipped = [], [], []
    nb_var = {(b, c): [] for b in ("selected_market", "selected_limit", "ensemble")
              for c in ("gross", "net")}
    nb_int = {(b, c): [] for b in ("selected_market", "selected_limit", "ensemble")
              for c in ("gross", "net")}

    for name, syms in sec["sectors"].items():
        cl, ac = clean_sector(syms, cfg, bhav, reclean=args.reclean)
        cl["sector"] = name
        cleans.append(cl)
        actions.append(ac)
        ok = cl[(cl.status == "ok") & (pd.to_datetime(cl.first_day) <= LATEST_START)].symbol.tolist()
        if len(ok) < MIN_STOCKS:
            skipped.append(f"{name} ({len(ok)}/{len(syms)} complete symbols; fetch incomplete)")
            print(name, f"SKIPPED ({len(ok)}/{len(syms)} complete)", flush=True)
            continue

        p_var = panel.build_panel(ok, CLEAN_SEC, min_symbols=MIN_STOCKS)
        p_int = panel.build_panel(ok, CLEAN_SEC, min_symbols=None)
        cov_rows.append(coverage_row(name, p_var, p_int, cl))

        rv, dv, icv = run_universe(p_var, ok, day_varying=True)
        ri, di, ici = run_universe(p_int, ok, day_varying=False)
        rows_var += [dict(sector=name, **r) for r in rv]
        rows_int += [dict(sector=name, **r) for r in ri]
        ic_var.append(dict(sector=name, **icv))
        ic_int.append(dict(sector=name, **ici))
        brk_rows += break_rows(name, dv)
        for key in nb_var:
            nb_var[key].append(dv[key])
            nb_int[key].append(di[key])
        print(name, "done | day-varying:", icv, "| intersection:", ici, flush=True)

    ew_rv, ew_dv = ew_aggregate(nb_var)
    ew_ri, _ = ew_aggregate(nb_int)
    rows_var += ew_rv
    rows_int += ew_ri
    if ew_dv:
        brk_rows += break_rows("NON-BANKS (EW)", ew_dv)

    # bank reference (research panel: already 1,204 complete days)
    bp = panel.load()
    rb, db, icb = run_universe(bp, panel.BANKS, day_varying=False)
    rows_var += [dict(sector="BANKS (reference)", **r) for r in rb]
    rows_int += [dict(sector="BANKS (reference)", **r) for r in rb]
    ic_var.append(dict(sector="BANKS (reference)", **icb))
    ic_int.append(dict(sector="BANKS (reference)", **icb))
    brk_rows += break_rows("BANKS (reference)", db)

    t_var = pd.DataFrame(rows_var)
    t_int = pd.DataFrame(rows_int)
    t_icv = pd.DataFrame(ic_var)
    t_ici = pd.DataFrame(ic_int)
    t_cov = pd.DataFrame(cov_rows)
    t_brk = pd.DataFrame(brk_rows)
    cl = pd.concat(cleans)
    ac = pd.concat(actions) if any(len(a) for a in actions) else pd.DataFrame()

    for n, t in [("books", t_var), ("books_intersection", t_int),
                 ("ic", t_icv), ("ic_intersection", t_ici),
                 ("coverage", t_cov), ("break_split", t_brk),
                 ("cleaning", cl), ("corporate_actions", ac)]:
        t.to_csv(OUT / f"{n}.csv", index=False)

    skip_note = ("Skipped incomplete sectors: " + "; ".join(skipped) + ".") if skipped else ""
    lines = [
        "# E5: sector replication of the frozen classical books", "",
        "Frozen config (`last30`, k_in 3 / k_out 5): `selected_market` is primary given E10's "
        "limit-entry simulator bias; `selected_limit` and the 36-config market-order `ensemble` "
        "are reported beside it. Break-even round-trip cost (bps) is the headline metric, with "
        "6.5 bps (`ALLIN65`) as the fixed reference cost. Nothing re-chosen.", "",
        skip_note, "",
        "## 1. Panel coverage: day-varying (primary) vs. intersection (legacy)", "",
        md(t_cov, index=False, fmt="{:.1f}"), "",
        "## 2. Books — day-varying universe (primary)", "",
        md(t_var, index=False, fmt="{:.2f}"), "",
        "## 3. Books — intersection universe (comparison)", "",
        md(t_int, index=False, fmt="{:.2f}"), "",
        "## 4. OOS split at 2026-08-03 (day-varying universe)", "",
        md(t_brk, index=False, fmt="{:.2f}"), "",
        "## 5. last30 IC vs next-day residual (NW t) — day-varying", "",
        md(t_icv, index=False, fmt="{:.3f}"), "",
        "## 6. last30 IC vs next-day residual (NW t) — intersection", "",
        md(t_ici, index=False, fmt="{:.3f}"), "",
        "## 7. Cleaning and token check", "",
        md(cl, index=False, fmt="{:.2f}"), "",
        "## 8. Corporate actions detected from overnight gaps", "",
        md(ac, index=False, fmt="{:.4f}") if len(ac) else "none", "",
    ]
    write_report("e5", lines)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
