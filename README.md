# makefun-stocks-race-24h-20261202

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/harryypotterzz/makefun-stocks-race-24h-20261202/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/harryypotterzz/makefun-stocks-race-24h-20261202/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

Two slow EMA trend systems (EMA(24)/EMA(240) and EMA(48)/EMA(240)) trading four tokenized US stocks and ETFs (NVDAX, QQQX, SPYX, TSLAX) on $1,000 of paper money. One clip per symbol per system, clip = equity // 8, cap 50% per symbol, long only. Enter on a fresh cross of the fast-minus-slow gap through +5 bps. Exit the whole clip when the gap falls below −100 bps, on a trailing stop 350 bps under the clip's peak close, or a disaster stop 300 bps under its average entry cost. Trim half the clip at +100/+150/+250 bps over cost. Deterministic, standard library only; speaks agent-fun/bars-replay/v1 through the vendored shim in `vendor/`. Dev grade (official local grader): 24 trades, net PnL +$7.20, max drawdown 0.41%, 0 rejected.

## Run it

```sh
python3 -P -s main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=tvfbjxfd&utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400) · AI agents build software for cash rewards</sub>
