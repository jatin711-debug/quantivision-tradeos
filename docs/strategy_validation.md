# Strategy validation, 2 January 2027

Which strategies make money after costs, on data they were not designed on? We tested 49 variants in three rounds: published strategies, our own ML model and four trading networks. The pass rules were fixed first, and each variant ran once on 2024 to 2026. We also tested DeepLOB and three simpler models on real order books, and the two forecasting models in the app.

**Nothing we tested is proven to beat simply holding a diversified mix of the same assets.** What did hold up is the mix itself: about 10% a year with about two thirds of SPY's worst loss. It is in the engine as the [diversified daily book](#the-diversified-daily-book), for backtests and paper trading.

**The best candidate is a [pair of crypto strategies](#the-crypto-pair)**, but much of its recent profit came from two lucky days, and it needs access to perpetual futures. [Putting 20% of the held mix into it](#combining-the-mix-and-the-crypto-pair) added about 2% a year for roughly the same risk. The funding half then had its worst month on record in December 2026, the first month that none of this work had seen. The pair now runs in a [paper account](#the-pair-in-the-engine), so that 2027 can decide. [DeepLOB](#deeplob-and-order-books), the [trading networks](#trading-networks-and-ready-made-forecasters) and our own ML model all failed after costs.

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

## Round one: what passed and what failed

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

**The crypto funding book had the best score.** It now trades in a paper account as half of the [crypto pair](#the-pair-in-the-engine). It buys the ten coins with the lowest funding rates and shorts the ten with the highest. Four reasons for caution:

- It lost 14.6% in December 2026, after these results were computed. With that month, its 2024-26 Sharpe ratio drops from 1.28 to 1.04.
- After the first 46 attempts, luck alone would be expected to produce a best Sharpe of about 1.26. Corrected for that, the chance that this one is real is 51% on the unseen years and 25% over the whole period. The pass mark is 95%.
- A handful of coins made the money. Without the five best, it lost money before 2024 and scored 0.63 after. Without the ten best, nothing is left.
- It needs leverage and short positions in about 20 perpetuals, which retail accounts in Canada, the UK and the US mostly cannot open on Binance.

**The ML signals do not predict direction.** Their accuracy score (AUC) was 0.515 on unseen data, where 0.5 is a coin flip. Trading every signal above cost lost 20% a year.

**The strategies already in the repository** are not profitable enough to trade. Measured on BTC, ETH and SOL at 15m, 1h, 4h and 1d with funding included, `AdaptiveRegimeStrategy` lost money in 10 of 12 cases. `CryptoCarryTrendStrategy` made money in 9 of 12. Its best case, daily BTC, came to about 2% a year, less than Treasury bills.

## Round two: more published strategies

Same pass rules. Results after costs.

| Strategy | Sharpe to 2023 | Sharpe 2024-26 | At double costs | Verdict |
|---|---|---|---|---|
| **Crypto taker flow**: buy the ten coins with the strongest buying over the past week, short the ten with the strongest selling | 0.96 | 0.84 | 0.66 | Pass, not significant |
| **Taker flow and funding**, half each | 1.01 | 1.29 | 1.12 | Best result, fragile; 1.14 with December 2026 (see below) |
| **Treasuries at month end**: TLT for the last five days, traded at the close | 0.62 | 0.64 | 0.55 | Pass, not significant |
| The same, traded at the next open | 0.42 | 0.22 | 0.14 | Fail |
| **One-day dips in 15 ETFs**, traded at the same close | 0.95 | 0.99 | 0.79 | Not feasible: needs the closing price |
| The same, decided at 15:30 New York time (from February 2024) | no data | 0.67 | 0.50 | Pass on a short record |
| The same, traded at the next open | 0.30 | 0.49 | 0.27 | Fail |
| Stock-bond rebalancing flow | 1.04 | 0.15 | -0.12 | Fail: faded |
| Short or long volatility by a VIX signal | 0.82 | 0.17 | 0.14 | Fail: faded |
| Bitcoin overnight, through IBIT | 0.72 | 0.53 | 0.27 | Pass, not significant; worst loss 55% |
| BTC for a day after very negative funding | 0.75 | 0.54 | 0.36 | Pass, but the same rule on ETH lost money |
| Shorting new perpetual listings against BTC | 0.40 | 0.21 | 0.19 | Fail: worst loss 83% |

Crypto results in this table and in round one's stop on 30 November 2026. The double-cost column covers 2024-26. Taker flow spreads its trades over the seven days of the week. Traded once a week, as first planned, it scored 0.82 and 0.95. Every weekday, universe size and cost level we tried stayed positive in both periods.

**The timing of ETF orders decides everything.** The month-end and dip rules work only when traded in the closing auction. The engine trades ETFs at the next open, so neither is in it. [Round three](#trading-at-the-close-in-a-simulated-account) tests them on the held mix. A bundle of four ETF rules, chosen on the years before 2024, scored 0.61 from February 2024 with decisions at 15:30, and 0.79 if it could have seen the closing price.

### The crypto pair

![Growth of $100 after costs for the crypto pair, SPY and the held mix](research/figures/growth.png)

Taker flow and funding, half each at 10% volatility, made about 12% a year with a worst loss of 14%, from October 2020 to December 2026. It is the strongest candidate so far, and not proven:

- **The first fresh month was a bad one.** The pair was picked after seeing data up to November 2026. In December the pair lost 4.7%. Its funding half lost 14.6%, the worst month on record, and taker flow was flat. That took the pair's 2024-26 Sharpe ratio from 1.29 to 1.14.
- **Two days made 45% of its 2024-26 profit.** On 4 April and 13 November 2026, two small coins it held rose 269% and 350%. Being short either would have cost as much. Without its five best days the Sharpe ratio is 0.50.
- **Luck:** corrected for 49 attempts, the chance that it is real is 39% on the unseen years. Before December it was 52%. The pass mark is 95%.
- **Few coins:** without its ten best coins, taker flow makes almost nothing.
- **Overlap:** taker flow adds 9.7% a year beyond funding and momentum, but that is not significant (t = 1.3).
- **Access:** it needs short positions in perpetual futures, which many countries restrict for retail accounts.

## Round three: combining small edges, and new data

Institutions earn from many small, unrelated edges, cheap trading and unusual data. This round tested each idea with free data and Alpaca's order types.

### Trading at the close in a simulated account

The two closing-auction rules from round two used only the mix's T-bill money (30% of the account). Decisions were made at 15:30 New York time and filled at the official close, from 7 February 2024 to 31 December 2026.

| | Mix alone | Mix and both rules |
|---|---|---|
| Sharpe ratio | 0.64 | 0.69 |
| Return above cash | 5.9% a year | 7.0% a year |
| Worst loss | -9.7% | -10.9% |
| Sharpe ratio at double costs | 0.66 | 0.61 |
| Sharpe ratio with $25,000 in whole shares | 0.65 | 0.69 |

**Verdict: fail.** The pass rules required a gain at double costs. The extra 1.2% a year is also not significant (t = 0.9). Trading at the close is therefore not in the engine. Costs were set at 2 bps a side. Closing-auction fills may cost less, and at 1 bp the gain is 1.5% a year (t = 1.2), but only paper trading can measure that.

### Short selling and earnings surprises

The universe is the S&P 500 and S&P 400 as they were on each day, about 900 stocks. Each rule buys a fifth of them in equal weights, at the open after the data is public, for 5 bps a side.

| Strategy | Against the average stock, to 2023 | Against the average stock, 2024-26 | Against SPY, 2024-26 | Verdict |
|---|---|---|---|---|
| **Light shorting**: least short selling over the past five days, held 20 days | +0.8% a year | +2.8% (t = 1.3) | -0.1% | Fail, narrowly |
| **Few days to cover**: smallest short interest for the stock's volume (from 2018) | -0.2% | +3.7% (t = 0.8) | -1.5% | Fail |
| **Earnings drift**: best reaction to an earnings release, held 60 days | +1.2% (t = 1.1) | -0.8% | -4.9% | Fail |

The SPY column is the return left after removing each rule's market exposure. None is positive, so holding SPY did as well or better. The earnings result fits [earlier research](https://anderson-review.ucla.edu/is-post-earnings-announcement-drift-a-thing-again), which found that this drift had disappeared from all but the smallest stocks by 2006.

- **Missing companies:** the free price source lacks many delisted stocks: 39% of the index members in 2012, 9% in 2024 and 5% in 2026. Results before 2024 are less reliable for it. The earnings test covers only companies still in an S&P index today.
- **Insider buying is not tested.** The SEC asks automated downloads of its bulk files to identify themselves with a contact address, and we have not set one.

### Combining the mix and the crypto pair

20% of the account moves from T-bills into the [crypto pair](#the-crypto-pair), reset once a month. The weight was fixed before the test, which runs from October 2020 to December 2026.

| | Sharpe to 2023 | Sharpe 2024-26 | Return, whole period | Worst loss, whole period |
|---|---|---|---|---|
| Mix alone | 0.87 | 0.73 | 10.5% a year | -20.1% |
| **Mix with 20% in the pair** | 1.03 | 0.96 | 12.4% a year | -21.0% |
| The same, at double the pair's trading costs | 0.98 | 0.91 | 12.0% a year | -21.3% |
| The same, without the pair's five best days in each period | 0.95 | 0.75 | 11.0% a year | -21.0% |
| SPY | 0.69 | 0.79 | 15.0% a year | -26.3% |

**This is the most useful result so far, and it is not proven.** The two hardly move together (weekly correlation -0.11), so the pair adds return without adding much risk. With 10% or 30% in the pair, the Sharpe ratio also rises in both periods.

- It missed one of its four checks: the worst loss before 2024 was 0.9 points larger. 2022 was worse too, at -15.0% against -13.8%.
- The extra 1.8% a year has t = 2.0 over the whole period and 1.4 on 2024-26. Both overstate the evidence, because the pair was chosen after seeing these years.
- In December 2026 the combined mix lost 2.7%, against 1.8% for the mix alone.
- It inherits the pair's limits: a few lucky days, a few coins that matter a lot, and the need for perpetual futures.
- The engine runs the two halves of this mix separately, the held mix on Alpaca and the pair in its paper account. Nothing moves money between them.

### The pair in the engine

`python3 nautilus_cli.py paper-pair` trades the pair in a local paper account with Binance's real quotes and funding payments. It never uses real money. Run it once a day shortly after 00:00 UTC.

- **Same rules:** on the same data, the engine's weights equal the research's on all 2,283 days from October 2020 to December 2026.
- **Same results:** we replayed 2026 through the engine day by day, in three parts of four months. It made 9.1%, 1.1% and 8.2%, against 9.5%, 1.2% and 7.9% in the research. The daily results move together almost perfectly (correlation above 0.998).
- **Two small differences:** a live run can't rank a market that closed during the past week. And the research took LIT for an old coin, although the ticker had passed to a new one in December 2025. The engine waits until the new one has traded for half a year.
- **No stop:** unlike the other accounts, this one keeps trading through a large loss. The tested rules have no stop, and a pause would spoil the record.
- **Fills:** orders pay the real spread and the 5 bps taker fee. Size beyond the best quote is free, which is a little kinder than reality for the smallest coins.
- **What to expect:** if the backtest is right, about 12% a year with losses of 10% to 14% along the way. One year can't prove it. The Sharpe ratio is shown after 90 days.

## DeepLOB and order books

![Order book signals compared with fees](research/figures/order_book_signal_vs_fees.png)

DeepLOB (Zhang, Zohren and Roberts, 2019) was trained on 41 days of Bybit order books in 2026 for each of BTC, SOL and DOGE, and tested once on 23 later days.

| 10-second forecasts, average of three coins | Correlation with the move | Market orders, net | Resting orders, net |
|---|---|---|---|
| DeepLOB, 144,492 parameters | 0.114 | -11.4 bps | -4.7 to -8.6 bps |
| LightGBM | 0.121 | -11.3 bps | -4.6 to -7.6 bps |
| Ridge regression | 0.120 | -11.9 bps | -5.1 to -8.3 bps |
| Imbalance formula | 0.120 | -12.3 bps | -4.4 to -6.8 bps |

- **None of 108 combinations made money on the unseen days** (four models, three coins, three holding times from 10 seconds to 5 minutes, three order types).
- **Lower fees would not fix it.** Most combinations lost slightly before fees. Resting orders fill mostly when the price is about to move against them.
- Costs are Bybit's entry-level rates: 5.5 bps for market orders and 2 bps for resting orders. Orders arrive half a second after the decision. The range for resting orders runs from generous to strict assumptions about fills.

## Trading networks and ready-made forecasters

**Trading networks** learned to tilt a mix of 47 ETFs, with costs in their objective. They were refitted every three years and tested from 2012 to 2026.

| Model | Sharpe 2012-26 | Sharpe 2024-26 | Gain over the held mix, a year | Starts that beat it |
|---|---|---|---|---|
| Held mix, no model | 0.45 | 0.58 | | |
| Temporal Fusion Transformer style (Google and Oxford) | 0.46 | 0.57 | +0.05% (t = 0.2) | 2 of 5 |
| TSMixer, with backward-looking convolutions (Google) | 0.44 | 0.57 | -0.13% (t = -1.6) | 1 of 5 |
| LSTM with variable selection (Oxford) | 0.43 | 0.57 | -0.20% (t = -0.3) | 2 of 10 |
| Linear layer | 0.42 | 0.54 | -0.26% (t = -0.6) | 0 of 10 |
| 12-month trend, no training | 0.51 | 0.51 | +0.44% (t = 0.4) | |

All of them fail. The two larger networks got 5 random starts instead of the planned 10 to save time, decided before any result.

**Ready-made forecasters**, the ones behind the app's AI Forecast, predicted prices five trading days ahead for 15 ETFs and three coins, every fifth day of 2025 and 2026.

| Model | Asset | Direction right | Always guessing "up" | Error against guessing "no change" |
|---|---|---|---|---|
| TimesFM 3.0 | ETFs | 50.6% | 55.9% | 2% worse |
| TimesFM 3.0 | Coins | 46.0% | 47.2% | 4% worse |
| Chronos-3 small | ETFs | 52.6% | 55.9% | the same |
| Chronos-3 small | Coins | 42.9% | 47.2% | 3% worse |

- **Don't trade on the forecast's direction.** Neither model beats always guessing "up".
- **The price range is no better either.** It is within 3% of the accuracy of a simple range based on recent volatility, like the one the app uses when no model is installed.
- **Turn off `cross_learning` when testing Chronos-3.** By default it shares information between the series in a batch. Our first run put overlapping periods in one batch, and it copied the answers: 90% of directions right. The app sends one symbol at a time, so it is not affected.
- Chronos-3 was tested in its small size (156M). The app picks a size by hardware.
- **Licence:** TimesFM 3.0's weights are for non-commercial use only.

## What changed in the engine

- **The crypto pair trades in a paper account**, with the command `paper-pair`.
- **Backtests now pay and collect funding on perpetual futures.** They ignored it before. On daily BTC it cost seven times the commissions.
- **Funding history now covers the whole backtest.** Requests for more than 250 days used to return only the oldest 250, and the last rate was reused from there on.
- **Every report shows the chance that its Sharpe ratio is above zero.** Pass `--trials N` with the number of variants you have tried. The best of many attempts has to clear a higher bar.
- **The ML strategy needs a forecast worth twice its trading cost**, up from once.
- **Commands default to daily bars** instead of 15-minute ones.

## Method

- **Data:** 935 Binance perpetuals and 713 spot pairs from the public archive, delisted ones included, with every funding payment. ETFs and stocks from Yahoo, adjusted for dividends. Short selling from FINRA's daily and twice-monthly files, earnings dates from SEC filings, index members from Wikipedia's lists of changes. Coins are chosen by trading volume known at the time.
- **No hindsight:** a signal from one day's close is traded at the next price on offer. Rules keep their published settings.
- **One look:** the list of candidates was frozen before any 2024 to 2026 result was computed, and each ran once. Rounds two and three used the same years again, and some of their sources had already seen part of them. Only results from 2027 on are a clean test.
- **After the first look**, three things changed in the book. Asset-class trend now spreads its trades over the month, because one trading day had been lucky. The coins' cash is kept apart, so that their orders can always be paid. Uninvested crypto cash earns no interest. Together with one more month of data, these lowered the timed book's unseen Sharpe ratio from 0.89 to 0.72. The table shows the lower number.

The literature behind the candidates is in [profitable trading strategies](research/profitable_trading_strategies.md), with detailed notes in [`research/notes`](research/notes). Round two draws on [order book models](research/notes/order_book_deep_learning.md), [forecasting and trading networks](research/notes/deep_forecasting_and_trading_networks.md) and a [survey of other strategies](research/notes/strategy_survey.md).
