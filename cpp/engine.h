// edge-vs-cost execution engine: minute-level portfolio simulator over an aligned panel.
//
// The engine knows nothing about alpha. It receives a schedule of target positions
// (day, slot, symbol, target weight) and executes them on 1-minute bars:
//   * market orders fill at the open of the bar after the decision bar (+ slippage);
//   * limit orders rest at decision price * (1 -/+ offset) and fill only when a later bar
//     trades THROUGH the limit (low < limit for buys, high > limit for sells) within ttl
//     minutes; on expiry they either convert to market or are cancelled;
//   * optional per-position stop / target (bps from entry, checked on bar high/low,
//     stop wins ties, gaps fill at the open);
//   * positions may be held overnight (futures mode: long pays carry, short earns it,
//     per calendar day) or are force-closed at the session's last bar (cash intraday mode).
// Weights are fractions of a fixed base capital (no compounding) so results read in bps.
#pragma once
#include <cstdint>

#ifdef _WIN32
#define EVC_API extern "C" __declspec(dllexport)
#else
#define EVC_API extern "C"
#endif

struct EvcPanel {
    int32_t D, M, S;              // days, minute slots per day, symbols
    const double* o;              // [D*M*S], NaN outside the session
    const double* h;
    const double* l;
    const double* c;
    const int32_t* n_bars;        // [D] real session length
    const int32_t* cal_gap;       // [D] calendar days from previous session (1 = consecutive)
};

struct EvcOrder {
    int32_t day, slot, sym;       // decision at the close of (day, slot); acts from slot+1
    double target;                // target weight (signed fraction of base capital)
    int32_t type;                 // 0 = market, 1 = limit
    double limit_bps;             // limit offset from decision close, bps (positive = passive)
    int32_t ttl;                  // limit lifetime in bars (crosses sessions if needed)
    int32_t on_expiry;            // 0 = cancel, 1 = convert to market at next bar open
    double stop_bps;              // 0 = none; stop distance from fill price
    double take_bps;              // 0 = none; profit target distance from fill price
    int32_t max_hold;             // 0 = none; exit at market after this many bars held
};

struct EvcCosts {
    double buy_bps;               // statutory + brokerage per buy side, bps of notional
    double sell_bps;              // per sell side (STT sits here)
    double slip_bps;              // market-order slippage per side (half spread + impact)
    double carry_bps_day;         // futures carry per calendar day held overnight (long pays)
    int32_t intraday_only;        // 1 = flatten every position at the session's last bar
};

struct EvcResult {
    double* day_pnl;              // [D] net pnl in bps of base capital
    double* day_gross;            // [D] price pnl before costs
    double* day_cost;             // [D] transaction costs (incl. slippage)
    double* day_carry;            // [D] carry
    double* day_turnover;         // [D] traded notional / base capital
    double* day_gross_expo;       // [D] sum |w| at session end
    double* day_net_expo;         // [D] sum w at session end
    int32_t n_fills;              // number of fills (entries + exits + resizes)
    int32_t n_limit_fills;
    int32_t n_limit_expired;
    int32_t n_stops;
    int32_t n_takes;
};

// orders must be sorted by (day, slot). Returns 0 on success.
EVC_API int evc_run(const EvcPanel* panel, const EvcOrder* orders, int32_t n_orders,
                  const EvcCosts* costs, EvcResult* out);

// Run many independent order books over the same panel on a thread pool.
// orders/offsets: book k uses orders[offsets[k] .. offsets[k+1]).
// out: array of n_books results (caller-allocated arrays).
EVC_API int evc_run_many(const EvcPanel* panel, const EvcOrder* orders, const int64_t* offsets,
                       int32_t n_books, const EvcCosts* costs, EvcResult* out, int32_t threads);
