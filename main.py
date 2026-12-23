"""Regime-switching hourly Solana paper bot.

Deterministic, standard library only. The median 24h return across
the universe picks the regime: in a rising tape it holds the three
strongest names by volatility-adjusted multi-horizon momentum at
near-full exposure; in a falling tape it mostly holds cash and only
rents deeply oversold names (24h z-score below -2) for a bounce;
between the two it runs half-size momentum. Held names stay until
their own signal breaks (hysteresis), slots are fixed-size, exits are
full-only and rebalancing is spaced eight bars apart, because at
15 bps a side fee churn is the easiest way to lose this benchmark.
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

HISTORY = {}
LAST_REBALANCE = [-10]


def _ret(closes, bars):
    if len(closes) <= bars or closes[-1 - bars] <= 0:
        return 0.0
    return closes[-1] / closes[-1 - bars] - 1.0


def _vol(closes, bars=24):
    seg = closes[-(bars + 1):]
    if len(seg) < 6:
        return 0.01
    rets = [math.log(seg[i] / seg[i - 1]) for i in range(1, len(seg)) if seg[i - 1] > 0 and seg[i] > 0]
    if len(rets) < 5:
        return 0.01
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return max(math.sqrt(var), 0.0015)


def _score(closes):
    """Risk-adjusted momentum plus a dip bonus inside an uptrend."""
    vol = _vol(closes)
    horizon = math.sqrt(24.0) * vol
    mom = (0.45 * _ret(closes, 3) + 0.35 * _ret(closes, 8) + 0.20 * _ret(closes, 24)) / max(horizon, 1e-9)
    trend = _ret(closes, 24)
    dip = 0.0
    if trend > 0:
        # A 1-3h pullback against a rising day is an entry, not a exit signal;
        # cap the bonus so a falling knife cannot dominate the ranking.
        pullback = -_ret(closes, 3)
        if pullback > 0:
            dip = min(pullback / max(horizon, 1e-9), 0.35) * 0.6
    # Penalise names whose latest hour is collapsing regardless of trend.
    crash = _ret(closes, 1)
    penalty = 0.8 if crash < -3.0 * vol else 0.0
    return mom + dip - penalty, trend, vol


def _zscore(closes, bars=24):
    seg = closes[-bars:]
    if len(seg) < 12:
        return 0.0
    mean = sum(seg) / len(seg)
    var = sum((c - mean) ** 2 for c in seg) / len(seg)
    sd = math.sqrt(var)
    return (seg[-1] - mean) / sd if sd > 0 else 0.0


def _targets(state):
    rows = []
    trends = []
    for symbol in sorted(state.symbols):
        closes = HISTORY.get(symbol, [])
        if len(closes) < 25:
            continue
        score, trend, vol = _score(closes)
        rows.append((symbol, score, trend, vol, _zscore(closes), _ret(closes, 8)))
        trends.append(trend)
    if not rows:
        return {}
    trends.sort()
    median_trend = trends[len(trends) // 2]
    # Regime switch, the heart of the bot. A rising tape rewards
    # absolute momentum at near-full exposure; a falling tape punishes
    # it (every long bleeds plus fees), so there the bot mostly holds
    # cash and only rents deeply oversold names for a bounce; between
    # the two it runs half-size momentum. Cash is a position here.
    if median_trend > 0.005:
        pool = [r for r in rows if r[2] > 0 and r[5] > -0.005]
        pool.sort(key=lambda r: -r[1])
        chosen, exposure = pool[:3], 0.92
    elif median_trend < -0.005:
        pool = [r for r in rows if r[4] < -2.0]
        pool.sort(key=lambda r: r[4])
        chosen, exposure = pool[:3], 0.45
    else:
        pool = [r for r in rows if r[2] > 0 and r[1] > 0.1]
        pool.sort(key=lambda r: -r[1])
        chosen, exposure = pool[:2], 0.50
    # Hysteresis: a held name that merely slips out of the top three
    # stays until its own signal actually breaks; rotating on rank
    # alone pays 30 bps a round trip for noise.
    chosen_syms = {r[0] for r in chosen}
    for r in rows:
        if r[0] in state.positions and r[0] not in chosen_syms and len(chosen) < 4:
            loose = r[4] < -0.8 if median_trend < -0.005 else r[2] > -0.01
            if loose:
                chosen.append(r)
    if not chosen:
        return {}
    # Fixed slot size, whatever the count: resizing existing slots as
    # names enter and leave is pure fee churn at 15 bps a side.
    share = min(exposure / 3.0, 0.24) if median_trend > 0.005 else 0.20
    return {r[0]: share for r in chosen}


def on_batch(state, batch):
    for bar in batch.get("bars", []):
        try:
            close = int(bar["c"])
        except Exception:
            continue
        if close > 0:
            hist = HISTORY.setdefault(bar["symbol"], [])
            hist.append(close)
            if len(hist) > 96:
                del hist[:-96]
    if state.warming_up:
        return []
    seq = state.seq
    # Trade at most every other bar unless we hold nothing yet; the
    # dead-band below does most of the fee control.
    if seq - LAST_REBALANCE[0] < (8 if state.positions else 3):
        return []
    targets = _targets(state)
    equity = max(state.equity, 1)
    orders = []
    # Sells first: full exits only, never partial trims (fee churn).
    for symbol in sorted(state.positions):
        held = state.positions[symbol]
        if symbol not in targets and state.value(symbol, held.qty) >= 1_000_000:
            orders.append({"side": "sell", "symbol": symbol, "qty": held.qty,
                           "max_slippage_bps": 120})
    # Buys: only gaps wider than the band, funded by cash on hand
    # (same-reply sell proceeds do not fund buys in this harness).
    cash = state.cash
    for symbol in sorted(targets, key=lambda s: -targets[s]):
        held = state.positions.get(symbol)
        value = state.value(symbol, held.qty) if held else 0
        gap = targets[symbol] * equity - value
        # New slots only; topping up a held name rarely pays its fee.
        if held is None and gap > 0.06 * equity:
            spend = int(min(gap, cash * 0.98, state.weight_room(symbol)))
            if spend >= 1_000_000:
                orders.append({"side": "buy", "symbol": symbol,
                               "notional_quote_units": spend,
                               "max_slippage_bps": 120})
                cash -= spend
    if orders:
        LAST_REBALANCE[0] = seq
    return orders[:16]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
