<p align="center"><img src="assets/banner.png" alt="nulltest" width="100%"></p>

<p align="center">
<a href="https://nautlabs.io"><img alt="nautlabs.io" src="https://img.shields.io/badge/nautlabs.io-E2B24C?style=flat-square"></a>
<a href="https://x.com/NautLabsiO"><img alt="@NautLabsiO" src="https://img.shields.io/badge/@NautLabsiO-000000?style=flat-square&logo=x"></a>
<img alt="python" src="https://img.shields.io/badge/python-3.8%2B%20·%20stdlib%20only-13213F?style=flat-square">
<img alt="licence" src="https://img.shields.io/badge/licence-MIT-13213F?style=flat-square">
</p>

# nulltest

**Does this backtest result beat luck?** One Python file, standard library only, no network.

Give it your trades as a CSV column of results in R (multiples of the risk per trade). It answers five questions:

| check | question |
|---|---|
| WIN_RATE | Is the win rate different from a coin flip? (information only: a low win rate is normal for trend systems) |
| TOTAL_R_VS_ZERO | Is the mean R per trade above zero, or could it be noise? (bootstrap 95 % interval) |
| DRAWDOWN_PATH | Are the losses bunched together more than a random ordering of the same trades? |
| PLACEBO | Do random entries with the same exits, same number of trades, do as well? **The key test.** |
| MULTIPLICITY | You tried 40 settings and kept the best. Does the result survive that? (Bonferroni) |

If you do not give it a random-entry universe or the number of settings you tried, it prints **CANNOT TELL** for those checks. CANNOT TELL is not a pass.

## Try it

```bash
python3 nulltest.py --selftest
python3 nulltest.py --trades examples/lucky_strategy.csv \
    --universe examples/random_entries.csv --configs-tried 40 --label example
```

The example "strategy" made +17.6R over 120 trades. It is 120 trades drawn at random from the random-entry file, so it is pure luck, and the tool says so:

```
n=120   total R +17.575   win rate 48.3%   max DD -10.35R
[INFO] WIN_RATE         indistinguishable from chance (58/120, two-sided p=0.7843)
[FAIL] TOTAL_R_VS_ZERO  mean-R 95% CI = -0.077 .. +0.370  -> NOT DISTINGUISHABLE FROM ZERO
[PASS] DRAWDOWN_PATH    -10.35R vs random-order median -9.38R: path is typical (p=0.3543)
[FAIL] PLACEBO          does not beat random entry (p=0.7442, n_universe=5000)
[FAIL] MULTIPLICITY     DOES NOT SURVIVE the search (p_raw=0.67587, bonferroni=1 over 40 configs)
```

The example files are synthetic numbers made by a random generator, not market data.

## Your own data

- `--trades`: a CSV with one row per trade and a column of R results (default column name `r_multiple`).
- `--universe`: a CSV of R results from **random entries** on the same market and period, with the same stop, target, time exit and costs as your strategy. Make it with your own backtester. On TradingView, our free [Random Entry Benchmark](https://github.com/nautlabsio/random-entry-benchmark) shows the same idea on a chart.
- `--configs-tried`: how many settings or variants you tried before picking this one. Be honest; this is where most backtests die.
- `--json out.json`: writes every number to a file.

Put costs (commission and slippage) into the R values before you test. A result before costs is not a result.

## The self-test

`--selftest` plants faults and checks the tool catches them: random strategies are crowned about 5 % of the time and no more, a planted edge is found, a planted loss cluster is caught, noise is not called positive, a lucky setting does not survive 108 tries, and the same seed gives the same number twice.

## Why this exists

At Naut Labs nothing is believed before it beats random entry with the same exits and survives the number of settings tried. Most ideas don't. The ones that died are in [backtest-graveyard](https://github.com/nautlabsio/backtest-graveyard).

## Not advice

This is a statistics tool. Nothing here is investment advice or a recommendation to buy or sell anything. Futures trading involves substantial risk of loss.

**CFTC Rule 4.41.** Hypothetical or simulated performance results have certain inherent limitations. Unlike an actual performance record, simulated results do not represent actual trading. Also, since the trades have not been executed, the results may have under- or over-compensated for the impact, if any, of certain market factors, such as lack of liquidity. Simulated trading programs in general are also subject to the fact that they are designed with the benefit of hindsight. No representation is being made that any account will or is likely to achieve profits or losses similar to those shown.

MIT licence · Naut Labs LLC · [nautlabs.io](https://nautlabs.io) · [@NautLabsiO](https://x.com/NautLabsiO) · [OKO terminal](https://okoterminal.com)
