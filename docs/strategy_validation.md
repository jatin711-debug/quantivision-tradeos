# Strategy validation, 1 January 2027

Which strategies make money after costs, on data they were not designed on? We took 26 variants of published strategies and of our own ML model, fixed the pass rules first, and ran each once on 2024 to 2026.

**Nothing we tested is proven to beat simply holding a diversified mix of the same assets.** What did hold up is the mix itself: about 10% a year with less than half of SPY's worst loss. It is now in the engine as the [diversified daily book](#the-diversified-daily-book), for backtests and paper trading.

This is research, not personal financial advice.

## The diversified daily book

Ten ETFs, bitcoin and ether in one Alpaca account, decided once a day. It comes in two versions:

- **Timed** moves four equal-risk sleeves in and out of the market: crypto trend, asset-class trend, buying index dips, and SPY sized by its volatility.
- **Passive** holds the same kinds of assets all the time. It is the benchmark that the timing has to beat.

Results after costs. Sharpe ratios are measured above Treasury bills. Worst loss is the largest fall from a peak.

| | Return a year | Volatility | Worst loss | Sharpe | Costs a year |
|---|---|---|---|---|---|
| **August 2018 to 2023** (used to size the sleeves) | | | | | |
| Timed book | 10.6% | 8.5% | 12.6% | 1.02 | 0.44% |
| Same assets, untimed | 9.9% | 10.2% | 20.1% | 0.81 | 0.05% |
| SPY | 12.1% | 19.5% | 32.0% | 0.59 | 0.00% |
| **2024 to 2026** (unseen) | | | | | |
| Timed book | 10.5% | 8.4% | 8.2% | 0.72 | 0.59% |
| Same assets, untimed | 10.5% | 8.4% | 9.3% | 0.72 | 0.04% |
| SPY | 16.9% | 16.1% | 19.8% | 0.79 | 0.01% |

How to read this:

- **The timing added nothing on unseen data.** Its advantage before 2024 came from 2021 and 2022, and it trailed in 2019, 2020 and 2023. With doubled costs it drops to 0.65, below the untimed mix.
- **SPY earned more in both periods, with about twice the risk.** The mix suits someone who wants smaller losses, not the highest return.
- **Three years is short.** For both mixes there is still an 11% chance that the true return is no better than cash.

For real money, the passive mix is the better-supported choice. It needs about a thirtieth of the trading, which also means fewer taxable sales. Run the timed version on a paper account to collect evidence.

```bash
python3 nautilus_cli.py book                              # the table above, from current data
python3 nautilus_cli.py book --cost-multiplier 2          # twice the costs
python3 nautilus_cli.py live-book --mode timed            # preview today's orders
python3 nautilus_cli.py live-book --mode timed --execute  # send them to the Alpaca paper account
```

Before you run it on an account:

- **Schedule it daily, shortly after 00:00 UTC.** Coins then trade at once and ETF orders wait for the next open, as in the backtest.
- **Give it an account of its own.** Another strategy in the same account would trade SPY too.
- **Use at least about $25,000.** ETF orders are whole shares, and one SPY share is over $700.
- **The drawdown limit can stop it.** The timed book once fell 12.6% from a peak. The default `MAX_DRAWDOWN_PCT` of 10% blocks new orders at that point and keeps the positions.
- The per-position limit applies to the coins only. All other account limits apply to everything.
- It has been tested with a simulated broker, not yet with a real Alpaca account.

## What passed and what failed

Pass rules, written down before any result: positive in both periods, a Sharpe ratio of at least 0.5 on 2024 to 2026 that beats the benchmark (or clearly smaller losses with positive alpha), still profitable at double costs, and similar results with neighbouring settings.

| Strategy | Sharpe to 2023 | Sharpe 2024-26 | Benchmark 2024-26 | Verdict |
|---|---|---|---|---|
| Crypto breakout trend, BTC | 1.26 | 0.36 | 0.48 | Fail |
| Crypto breakout trend, ETH | 1.10 | 0.28 | 0.17 | Fail |
| Crypto breakout trend, top 10 coins | 1.16 | 0.49 | 0.48 | Fail |
| Crypto breakout trend, top 20 coins | 1.11 | 0.40 | 0.48 | Fail |
| 28-day trend, BTC | 1.24 | 0.52 | 0.48 | Fail: most neighbouring settings score below holding BTC |
| 28-day trend, ETH | 1.06 | 0.72 | 0.17 | Pass, not significant |
| Crypto momentum, long-short, 50 coins | -0.10 | 0.29 | 0 | Fail |
| **Crypto funding, long-short, 50 coins** | 0.60 | **1.28** | 0 | Pass, see below |
| Funding and momentum combined | 0.37 | 1.22 | 0 | Pass, carried by funding |
| Index dips (RSI-2), SPY | 0.44 | 0.91 | 0.76 | Pass, not significant |
| Index dips (RSI-2), QQQ | 0.39 | 0.68 | 0.71 | Borderline: smaller losses only |
| SPY sized by volatility | 0.63 | 0.70 | 0.76 | Fail |
| Asset-class trend | 0.64 | 0.67 | 0.76 | Borderline: 0.26 to 0.84 depending on the day of the month it trades |
| 10-month average, asset classes | 0.44 | 0.70 | 0.76 | Borderline: smaller losses only |
| ML model per coin, 4h, cost gate 1x / 2x / 3x | 0.11 / -0.09 / 0.40 | -1.42 / -0.47 / -1.18 | 0 | Fail |
| ML model on ten coins pooled, gate 1x / 2x / 3x | 0.46 / 0.69 / 0.62 | 0.21 / 0.34 / 0.50 | 0 | Fail |

Crypto trend results assume spot trading at 30 bps per side. Long-short books trade perpetual futures at 7 to 10 bps per side and pay actual funding. ETFs cost 2 bps and fill at the next open. Crypto trend was also run on perpetual futures, with similar results. SPY scores 0.76 here and 0.79 in the first table because that one compares it with the T-bill fund the book really holds.

**The crypto funding book is the only result that looks exciting, and it is not in the engine.** It buys the ten coins with the lowest funding rates and shorts the ten with the highest. Three reasons for caution:

- After 26 attempts, luck alone would be expected to produce a best Sharpe of about 1.2. Corrected for that, the chance that this one is real is 53% on the unseen years and 25% over the whole period. The pass mark is 95%.
- A handful of coins made the money. Without the five best, it lost money before 2024 and scored 0.63 after. Without the ten best, nothing is left.
- It needs leverage and short positions in about 20 perpetuals, which retail accounts in Canada, the UK and the US mostly cannot open on Binance.

**The ML signals do not predict direction.** Their accuracy score (AUC) was 0.515 on unseen data, where 0.5 is a coin flip. Trading every signal above cost lost 20% a year.

**The strategies already in the repository** are not profitable enough to trade. Measured on BTC, ETH and SOL at 15m, 1h, 4h and 1d with funding included, `AdaptiveRegimeStrategy` lost money in 10 of 12 cases. `CryptoCarryTrendStrategy` made money in 9 of 12. Its best case, daily BTC, came to about 2% a year, less than Treasury bills.

## What changed in the engine

- **Backtests now pay and collect funding on perpetual futures.** They ignored it before. On daily BTC it cost seven times the commissions.
- **Funding history now covers the whole backtest.** Requests for more than 250 days used to return only the oldest 250, and the last rate was reused from there on.
- **Every report shows the chance that its Sharpe ratio is above zero.** Pass `--trials N` with the number of variants you have tried. The best of many attempts has to clear a higher bar.
- **The ML strategy needs a forecast worth twice its trading cost**, up from once.
- **Commands default to daily bars** instead of 15-minute ones.

## Method

- **Data:** 935 Binance perpetuals and 713 spot pairs from the public archive, delisted ones included, with every funding payment. ETFs from Yahoo, adjusted for dividends. Coins are chosen by trading volume known at the time.
- **No hindsight:** a signal from one day's close is traded at the next price on offer. Rules keep their published settings.
- **One look:** the list of candidates was frozen before any 2024 to 2026 result was computed, and each ran once.
- **After the first look**, three things changed in the book. Asset-class trend now spreads its trades over the month, because one trading day had been lucky. The coins' cash is kept apart, so that their orders can always be paid. Uninvested crypto cash earns no interest. Together with one more month of data, these lowered the timed book's unseen Sharpe ratio from 0.89 to 0.72. The table shows the lower number.

The literature behind the candidates is in [profitable trading strategies](research/profitable_trading_strategies.md), with detailed notes in [`research/notes`](research/notes).
