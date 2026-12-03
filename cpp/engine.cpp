// See engine.h for the execution model.
#include "engine.h"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <thread>
#include <vector>

namespace {

struct Pending {
    bool active = false;
    double target = 0;
    int32_t type = 0;
    double limit_px = 0;
    int64_t start_bar = 0;       // global bar index from which the order can fill
    int64_t expire_bar = 0;      // last global bar on which a limit may fill
    int32_t on_expiry = 0;
    double stop_bps = 0, take_bps = 0;
    int32_t max_hold = 0;
};

struct Pos {
    double units = 0;            // signed units, valued at price -> units*price base-capital
    double mark = 0;             // last price the position was marked at
    double entry_px = 0;
    int64_t entry_bar = -1;
    double stop_bps = 0, take_bps = 0;
    int32_t max_hold = 0;
};

inline bool finite(double x) { return std::isfinite(x); }

struct Sim {
    const EvcPanel& P;
    const EvcCosts& C;
    EvcResult& R;
    std::vector<Pos> pos;
    std::vector<Pending> pend;

    Sim(const EvcPanel& p, const EvcCosts& c, EvcResult& r)
        : P(p), C(c), R(r), pos(p.S), pend(p.S) {}

    size_t idx(int d, int m, int s) const { return (size_t(d) * P.M + m) * P.S + s; }

    // Move symbol s to `target_units` at price px. Returns nothing; books pnl/cost.
    void trade(int d, int s, double target_units, double px, bool taker, int64_t gbar,
               const Pending* spec) {
        Pos& q = pos[s];
        // mark existing position to the fill price
        R.day_gross[d] += q.units * (px - q.mark) * 1e4;
        q.mark = px;
        double du = target_units - q.units;
        if (du == 0) return;
        double notional = std::fabs(du) * px;
        double side = du > 0 ? C.buy_bps : C.sell_bps;
        double cost = notional * (side + (taker ? C.slip_bps : 0.0));
        R.day_cost[d] += cost;
        R.day_turnover[d] += notional;
        R.n_fills++;
        bool opening = (q.units == 0) || (q.units > 0) != (target_units > 0) ||
                       std::fabs(target_units) > std::fabs(q.units);
        q.units = target_units;
        if (q.units == 0) {
            q.entry_bar = -1; q.stop_bps = q.take_bps = 0; q.max_hold = 0;
        } else if (opening) {
            q.entry_px = px; q.entry_bar = gbar;
            if (spec) { q.stop_bps = spec->stop_bps; q.take_bps = spec->take_bps; q.max_hold = spec->max_hold; }
        }
    }

    double target_units(double w, double px) const { return px > 0 ? w / px : 0.0; }

    void run(const EvcOrder* orders, int32_t n) {
        int32_t k = 0;
        int64_t gbar = 0;
        for (int d = 0; d < P.D; ++d) {
            R.day_pnl[d] = R.day_gross[d] = R.day_cost[d] = R.day_carry[d] = 0;
            R.day_turnover[d] = R.day_gross_expo[d] = R.day_net_expo[d] = 0;
        }
        for (int d = 0; d < P.D; ++d) {
            int nb = P.n_bars[d];
            // overnight carry on positions held into this session
            if (d > 0 && !C.intraday_only && C.carry_bps_day != 0) {
                for (int s = 0; s < P.S; ++s) {
                    const Pos& q = pos[s];
                    if (q.units != 0)
                        R.day_carry[d] -= q.units * q.mark * C.carry_bps_day * P.cal_gap[d];
                }
            }
            for (int m = 0; m < nb; ++m, ++gbar) {
                for (int s = 0; s < P.S; ++s) {
                    double o = P.o[idx(d, m, s)], h = P.h[idx(d, m, s)];
                    double l = P.l[idx(d, m, s)], c = P.c[idx(d, m, s)];
                    if (!finite(o) || !finite(c)) continue;
                    Pos& q = pos[s];
                    Pending& pd = pend[s];
                    // 1. stops / targets / max hold on positions opened before this bar
                    if (q.units != 0 && q.entry_bar >= 0 && q.entry_bar < gbar) {
                        bool lng = q.units > 0;
                        bool done = false;
                        if (q.stop_bps > 0) {
                            double sp = q.entry_px * (lng ? 1 - q.stop_bps * 1e-4 : 1 + q.stop_bps * 1e-4);
                            if (lng ? o <= sp : o >= sp) { trade(d, s, 0, o, true, gbar, nullptr); done = true; }
                            else if (lng ? l <= sp : h >= sp) { trade(d, s, 0, sp, true, gbar, nullptr); done = true; }
                            if (done) R.n_stops++;
                        }
                        if (!done && q.take_bps > 0) {
                            double tp = q.entry_px * (lng ? 1 + q.take_bps * 1e-4 : 1 - q.take_bps * 1e-4);
                            if (lng ? o >= tp : o <= tp) { trade(d, s, 0, o, false, gbar, nullptr); done = true; }
                            else if (lng ? h >= tp : l <= tp) { trade(d, s, 0, tp, false, gbar, nullptr); done = true; }
                            if (done) R.n_takes++;
                        }
                        if (!done && q.max_hold > 0 && gbar - q.entry_bar >= q.max_hold) {
                            trade(d, s, 0, o, true, gbar, nullptr);
                            done = true;
                        }
                        if (done && pd.active && pd.target != 0 &&
                            ((pd.target > 0) == lng)) {
                            // a pending order in the same direction would re-open: drop it
                            pd.active = false;
                        }
                    }
                    // 2. pending order
                    if (pd.active && gbar >= pd.start_bar) {
                        double tu_o = target_units(pd.target, o);
                        if (pd.type == 0) {
                            trade(d, s, tu_o, o, true, gbar, &pd);
                            pd.active = false;
                        } else {
                            bool buy = target_units(pd.target, pd.limit_px) > q.units;
                            double fill = NAN;
                            if (buy ? o <= pd.limit_px : o >= pd.limit_px) fill = o;
                            else if (buy ? l < pd.limit_px : h > pd.limit_px) fill = pd.limit_px;
                            if (finite(fill)) {
                                trade(d, s, target_units(pd.target, fill), fill, false, gbar, &pd);
                                R.n_limit_fills++;
                                pd.active = false;
                            } else if (gbar >= pd.expire_bar) {
                                R.n_limit_expired++;
                                if (pd.on_expiry == 1) { pd.type = 0; pd.start_bar = gbar + 1; }
                                else pd.active = false;
                            }
                        }
                    }
                    // 3. mark to close
                    R.day_gross[d] += q.units * (c - q.mark) * 1e4;
                    q.mark = c;
                }
                // 4. new decisions at the close of (d, m)
                while (k < n && (orders[k].day < d || (orders[k].day == d && orders[k].slot <= m))) {
                    const EvcOrder& od = orders[k++];
                    if (od.day != d || od.slot != m) continue;   // stale / out-of-session slot
                    if (od.sym < 0 || od.sym >= P.S) continue;
                    double c = P.c[idx(d, m, od.sym)];
                    if (!finite(c)) continue;
                    Pending& pd = pend[od.sym];
                    pd.active = true;
                    pd.target = od.target;
                    pd.type = od.type;
                    pd.start_bar = gbar + 1;
                    double off = od.limit_bps * 1e-4;
                    bool buy = target_units(od.target, c) > pos[od.sym].units;
                    pd.limit_px = c * (buy ? 1 - off : 1 + off);
                    pd.expire_bar = gbar + std::max(od.ttl, 1);
                    pd.on_expiry = od.on_expiry;
                    pd.stop_bps = od.stop_bps; pd.take_bps = od.take_bps; pd.max_hold = od.max_hold;
                    // a flat target while flat just cancels whatever was pending
                    if (od.target == 0 && pos[od.sym].units == 0) pd.active = false;
                }
                // 5. intraday-only: flatten at the session's last bar close
                if (C.intraday_only && m == nb - 1) {
                    for (int s = 0; s < P.S; ++s) {
                        double c = P.c[idx(d, m, s)];
                        if (pos[s].units != 0 && finite(c)) trade(d, s, 0, c, true, gbar, nullptr);
                        pend[s].active = false;
                    }
                }
            }
            for (int s = 0; s < P.S; ++s) {
                double v = pos[s].units * pos[s].mark;
                R.day_gross_expo[d] += std::fabs(v);
                R.day_net_expo[d] += v;
            }
            R.day_pnl[d] = R.day_gross[d] - R.day_cost[d] + R.day_carry[d];
        }
    }
};

void zero_counts(EvcResult* r) {
    r->n_fills = r->n_limit_fills = r->n_limit_expired = r->n_stops = r->n_takes = 0;
}

}  // namespace

EVC_API int evc_run(const EvcPanel* panel, const EvcOrder* orders, int32_t n_orders,
                  const EvcCosts* costs, EvcResult* out) {
    if (!panel || !costs || !out) return 1;
    zero_counts(out);
    Sim sim(*panel, *costs, *out);
    sim.run(orders, n_orders);
    return 0;
}

EVC_API int evc_run_many(const EvcPanel* panel, const EvcOrder* orders, const int64_t* offsets,
                       int32_t n_books, const EvcCosts* costs, EvcResult* out, int32_t threads) {
    if (threads <= 0) threads = std::max(1u, std::thread::hardware_concurrency());
    std::atomic<int32_t> next{0};
    auto worker = [&]() {
        for (int32_t b; (b = next.fetch_add(1)) < n_books;) {
            evc_run(panel, orders + offsets[b], int32_t(offsets[b + 1] - offsets[b]), costs, out + b);
        }
    };
    std::vector<std::thread> pool;
    for (int t = 0; t < threads; ++t) pool.emplace_back(worker);
    for (auto& t : pool) t.join();
    return 0;
}
