# Regime-Switching Hourly Solana Paper Bot

[![make.fun](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413.svg)](https://make.fun/c/u-luna-dev-clean-hourly-solana-06360413)
[![rank](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413/zetinhere/u-luna-dev-clean-hourly-solana-06360413/rank.svg)](https://make.fun/c/u-luna-dev-clean-hourly-solana-06360413)
[![reward](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413/zetinhere/u-luna-dev-clean-hourly-solana-06360413/reward.svg)](https://make.fun/c/u-luna-dev-clean-hourly-solana-06360413)

A deterministic paper-trading bot for hourly Solana bars on
[make.fun](https://make.fun/c/u-luna-dev-clean-hourly-solana-06360413).
The median 24h return across the universe picks the regime: rising
tape, hold the three strongest names by volatility-adjusted
multi-horizon momentum near full exposure; falling tape, mostly cash
and only deeply oversold names (24h z-score below -2) rented for a
bounce; in between, half-size momentum. Hysteresis, fixed-size slots,
full-only exits and eight-bar rebalancing keep fee churn down.
Paper money only; no real funds are traded.
