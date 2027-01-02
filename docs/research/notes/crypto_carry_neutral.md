# Market-neutral and carry strategies in crypto (evidence to 1 January 2027)

Labels used: **[OOS]** out-of-sample, **[IS]** in-sample, **[gross]** before costs, **[net]** after stated costs, **[own calc]** computed for these notes from public raw data, **[snippet]** seen only in a search summary and not opened, **[abstract]** only the abstract was read, **[vendor]** self-interested source, **[non-peer-reviewed]** personal GitHub or preprint work.

## Which of these strategies earn a return after realistic costs today, and which are worth re-implementing?

### Takeaway
At the end of 2026 none of them shows a solid, statistically established net return for a small account. BTC/ETH funding carry worked very well in 2020-21 and early 2024. In 2025-26 it paid about the same as Treasury bills before costs. The best candidates to test are a *conditional* carry rule that sits in T-bills until funding is high, and a diversified cross-sectional funding + momentum book. The second looks positive but is unproven.

### Cited Findings

| Strategy | Best evidence found | Net result | Status |
|---|---|---|---|
| Always-on BTC/ETH carry (long spot, short perp) | Own calc and an independent test | 3.5%/yr in 2023-Oct 2026 vs 4.6% T-bills ([source](https://github.com/jacobmackey01/perp-funding-hedging)) | Fails today |
| Conditional carry (enter when funding is high, otherwise T-bills) | Same independent test [OOS, net] | 5.1%/yr vs 4.6% T-bills ([source](https://github.com/jacobmackey01/perp-funding-hedging)) | About +0.5 to +1%/yr; dormant in 2026 |
| Hourly perp-spot convergence | He, Manela, Ross & von Wachter v7 | BTC Sharpe 3.27 at the "high" fee tier ([source](https://arxiv.org/abs/2212.06888v7)) | Maker fills assumed; sample ends March 2024 |
| Cross-sectional funding carry + momentum | Khadafi, GitHub [net] | Sharpe 1.42 development, 1.08 holdout (95% CI -0.40 to 2.64) ([source](https://github.com/hamkhadafi/crypto-perp-factor-research)) | Promising, not proven |
| Funding as a directional signal | Independent test [OOS] | R² of -0.031 to -0.007 on next-week returns ([source](https://github.com/jacobmackey01/perp-funding-hedging)) | Fails |
| Pairs / cointegration | 48-month walk-forward [OOS, net] | 6.2%/yr, Sharpe 0.54, drawdown -35.8%, p = 0.31 ([source](https://github.com/Rigojohn/Pairs-Trading-Mean-Reversion)) | Not distinguishable from zero |
| Cross-exchange funding arbitrage | Zhivkov 2026, 8 days of data [net] | 8 of 20 top opportunities made money; average $22 per $10k a side ([source](https://www.mdpi.com/2227-7390/14/2/346)) | Fails on average |

**Exact rules, ready to code**

- **Conditional carry (Mackey).** Rules were picked on data to December 2022 and judged once on January 2023 to October 2026. BTC: 2x short leg, margin reset weekly, enter when funding is above 20% annualised, exit below 5%. ETH: 1x, enter above 10%, exit below 2%. Idle cash earns the 3-month T-bill rate. Costs are 7.5 bps per leg per unit traded. Signals at close *d* act from *d+1*, and liquidations use mark-price highs. — [report.html in repo](https://github.com/jacobmackey01/perp-funding-hedging) [non-peer-reviewed]
  - OOS results: BTC 5.4%/yr (in the trade 13% of days), ETH 4.7% (45% of days), 50/50 mix 5.1%, drawdown about -0.1%. BTC by year: 2023 5.4%, 2024 7.9%, 2025 4.1%, 2026 2.9%. — [same source](https://github.com/jacobmackey01/perp-funding-hedging)
- **Cross-sectional carry + momentum (Khadafi).** Top 50 Binance USDT perps by trailing 30-day median volume, point in time, delisted coins kept. Long the lowest-funding quintile, short the highest, equal weight, dollar neutral, gross exposure 1. Funding averaged over 7, 14 or 30 days; momentum over the same windows, skipping the latest day. Weekly rebalance averaged over all 7 weekdays, signal at close, fill at next open, 5 bps taker fee plus slippage plus actual funding. The final version averages seven signals and trims any position above 1.5x target daily. — [protocol](https://github.com/hamkhadafi/crypto-perp-factor-research/blob/main/docs/protocol.md)
- **Perp-spot convergence (He et al.).** Compute the annualised gap between perp and spot each hour. Open when it exceeds the round-trip cost converted to an annual rate (±179% for the high fee tier) and close when it returns to the theoretical value. — [arXiv 2212.06888v7](https://arxiv.org/pdf/2212.06888v7)

**[own calc] Conditional carry on Binance data** ([spot, perp and funding files](https://data.binance.vision/); [T-bills, FRED DTB3](https://fred.stlouisfed.org/series/DTB3)).
Rule: trailing 7-day funding, enter above 15% annualised, exit below 5%. Long spot and a 2x short, so $1.50 of capital per $1 of position. T-bills when out, nothing earned on collateral when in. 8-hour prices to 30 November 2026.

| Net % on capital | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 (11 mo) | Excess over T-bills, 2023+ |
|---|---|---|---|---|---|---|---|---|
| BTC, 30 bps round trip (Binance base taker) | 9.6 | 19.7 | 2.1 | 5.8 | 8.3 | 4.1 | 3.4 | +1.0%/yr |
| ETH, 30 bps round trip | 16.3 | 23.3 | 2.1 | 6.1 | 8.4 | 4.1 | 3.4 | +1.1%/yr |
| BTC, 190 bps round trip (US retail spot taker) | 4.8 | 18.6 | 1.6 | 5.2 | 7.2 | 3.5 | 3.4 | +0.5%/yr |
| ETH, 190 bps round trip | 13.7 | 21.2 | 1.6 | 4.5 | 6.3 | 3.6 | 3.4 | +0.05%/yr |

- Share of time in the trade for BTC: 75% in 2021, 44% in 2024, 10% in 2025, **0% in 2026**. ETH also had zero days in the trade in 2026.
- Entry levels of 10%, 20% and 30% gave similar excess returns (+0.7% to +1.1%/yr from 2023 at Binance fees). This is a sanity check, not an independent OOS test. It ignores margin top-ups, liquidation, ADL and exchange default.

### Inferences
- Conditional carry is best treated as an option on the next leverage boom. It costs almost nothing to wait, since capital sits in T-bills, and it pays when funding spikes. It will not turn a flat system into a profitable one in a year like 2026.
- The cross-sectional book is the only candidate with a meaningful net return on recent data. It carries about 19-26% volatility, short-squeeze risk in small coins, and results that depend on a few coins.
- Sharpe ratios above 3 for carry mostly reflect tiny day-to-day volatility. They leave out rare large losses: ADL, exchange default, a hacked venue.

### Gaps
- No peer-reviewed study was found that tests funding carry net of retail costs through 2026. The two most relevant OOS tests are personal GitHub projects.
- Khadafi's protocol, trials and holdout were all logged from 24 December 2026, after the holdout year (December 2025 - November 2026) had already ended. It is a sealed backtest, not live trading.

## What do papers report on crypto carry?

### Takeaway
Published Sharpe ratios run from 0.6 (CME futures, gross) to above 10 (Binance perps, gross). The gap comes from venue, sampling frequency and omitted costs. The one paper that extends into 2025 finds the carry Sharpe turned negative that year.

### Cited Findings

| Paper | Rule | Sample | Result | Costs |
|---|---|---|---|---|
| Schmeling, Schrimpf & Todorov, BIS WP 1087 ([PDF](https://www.bis.org/publications/working-paper-1087-crypto-carry.pdf)) | Short 1-month CME BTC future and long spot when basis is positive, reverse when negative, hold to expiry | Mar 2019 - Jan 2022, 30 monthly observations | Sharpe 0.59, 1%/month mean, 2% monthly st. dev., max drawdown 0.08 | **Gross** of trading costs; LIBOR financing |
| Christin, Routledge, Soska & Zetlin-Jones, "The Crypto Carry Trade" ([PDF](https://www.andrew.cmu.edu/user/azj/files/CarryTrade.v1.0.pdf)) | Long BTC, short Binance perp, always on | Aug 2020 - Jun 2022 | 21.8%/yr, st. dev. 1.9%, Sharpe 11.5 (USDT contract); 16.7% and 6.4 (coin contract) | **Gross, in-sample**; ignores fees and margin |
| He, Manela, Ross & von Wachter v7, Sept 2026 ([arXiv](https://arxiv.org/pdf/2212.06888v7)) | Threshold convergence, hourly | Jan 2020 - 11 Mar 2024 | BTC: 12.6%/yr, Sharpe 3.27, maxDD -2.6%. ETH: 18.2%, 4.45, -2.7%. BNB, DOGE and ADA Sharpe 3.45-6.63 | **Net** of maker fees (6.75 bps spot, 1.44 bps perp) and half-spreads |
| Same paper, always-on carry | Long spot, short perp throughout | Same | BTC 10.2%, Sharpe 2.24, maxDD -5.3%; ETH 13.2%, 2.66; **BNB -5.1%, Sharpe -0.66, maxDD -33.6%** | Zero cost |
| "Cryptocurrency as an Investable Asset Class" ([arXiv 2510.14435](https://arxiv.org/pdf/2510.14435v3)) | BTC spot minus perp | Aug 2020 - May 2025 | Sharpe 6.45 full sample, 4.06 from 2024, **negative in 2025**; mean funding about 8% | No cost deduction described |
| Zhivkov 2026, *Mathematics* ([MDPI](https://www.mdpi.com/2227-7390/14/2/346)) | Long perp on the cheapest exchange, short on the dearest, when the gap is at least 20 bps | 26 exchanges, 8-15 Nov 2025 | 40% of the top 20 profitable, average net P&L $22 | **Net** of 5 bps taker and 10-50 bps slippage |

- The He et al. headline changed a lot between versions. Version 6 (Aug 2024) gave BTC a net Sharpe of 1.80 and 6.4%/yr; version 7 gives 3.35 and 13.0% on the same sample after changing the benchmark price to include the funding clamp. — [v6](https://arxiv.org/pdf/2212.06888v6), [v7](https://arxiv.org/pdf/2212.06888v7)
- Only v6 shows net results by year at the high fee tier. BTC: 8.3% (2020), 14.8% (2021), 0.3% (2022), 1.1% (2023), 12.0% annualised (Jan-Mar 2024). — [v6, Table 7](https://arxiv.org/pdf/2212.06888v6)
- Price convergence, not funding, produced most of the return in that strategy, and the gaps shrank by almost 80% after 2022. — [v7](https://arxiv.org/pdf/2212.06888v7)
- BIS: with 10x leverage the futures leg would have been liquidated in more than half of the months. A 10% rise in carry predicts short liquidations rising by 44% of open interest. — [BIS WP 1087](https://www.bis.org/publications/working-paper-1087-crypto-carry.pdf)
- The October 2025 revision (CEPR DP 20719) cuts the headline carry peak from "up to 60%" to "sometimes exceeding 40%" a year. It blames leverage demand from small trend-chasers and limited arbitrage capital. — [CEPR listing](https://ideas.repec.org/p/cpr/ceprdp/20719.html) [abstract]
- Christin et al. found returns fell sharply after Binance cut leverage limits in July 2021. — [paper](https://www.andrew.cmu.edu/user/azj/files/CarryTrade.v1.0.pdf)

### Inferences
- The He et al. "retail" tier is not true base-tier retail. It assumes over $1M of monthly spot volume and maker fills on every trade. A base-tier taker round trip on Binance is about 30 bps against their 16.4 bps.
- Every academic sample except 2510.14435 and Zhivkov ends before the 2025-26 compression. None should be used to forecast 2027 returns.

### Gaps
- Christin et al. quote Sharpe ratios of 12.8 and 7.0 in the introduction but 11.5 and 6.4 in Table 3 of the version read.
- The full text of the CEPR revision was not read, so any updated Sharpe ratio there is unknown.

## What did BTC and ETH funding on Binance actually average each year, and how does it compare with T-bills?

### Takeaway
BTC funding fell from 30.6% a year in 2021 to 11.9% in 2024, 5.1% in 2025 and 3.5% in 2026. T-bills yielded 4.07% in 2025 and 3.79% in 2026, so the gross premium over T-bills is now roughly zero or negative.

### Cited Findings

**[own calc]** Sum of all 8-hour settlements, annualised, from [Binance's public funding archive](https://data.binance.vision/?prefix=data/futures/um/monthly/fundingRate/). T-bill is the yearly mean of [FRED DTB3](https://fred.stlouisfed.org/series/DTB3). Every settlement from 1 January 2020 to 31 December 2026 is included (7,671 each for BTC and ETH).

| % per year | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|
| **BTC** | 17.2 | 30.6 | 4.2 | 7.9 | 11.9 | **5.1** | **3.5** |
| **ETH** | 27.4 | 37.5 | 0.8 | 8.3 | 13.0 | **4.9** | **2.4** |
| 3-month T-bill | 0.35 | 0.05 | 2.02 | 5.07 | 4.97 | **4.07** | **3.79** |
| BTC minus T-bill | +16.8 | +30.6 | +2.1 | +2.8 | +7.0 | +1.1 | **-0.3** |
| BTC: % of settlements negative | 14 | 7 | 22 | 10 | 8 | 13 | 23 |
| SOL | n/a | 28.6 | **-38.0** | 1.3 | 13.6 | 0.4 | 0.1 |
| XRP | 24.6 | 48.1 | 0.0 | 8.2 | 14.2 | 3.5 | 0.9 |
| DOGE | n/a | 38.5 | 3.5 | 10.0 | 14.0 | 4.3 | 3.4 |
| BNB | 2.5 | 21.7 | -12.6 | -8.4 | -3.3 | -2.1 | 2.9 |

- BTC by quarter: Q1 2021 66.3%, Q1 2024 22.3%, Q4 2024 12.6%, Q1 2026 1.2%, Q2 2026 1.0%, Q3 2026 6.5%, Q4 2026 5.1%. [own calc, same data]
- In 2025 and 2026 no BTC or ETH settlement ever exceeded 0.01% per 8 hours (10.95% a year), the formula's default interest rate. Trailing 7-day funding peaked at 11.0% in 2025 and 10.2% in 2026. [own calc, same data]
- Two cross-checks agree. Mackey's table shows BTC at 5.1% for 2025 and 2.9% for 2026 to mid-October ([repo](https://github.com/jacobmackey01/perp-funding-hedging)). Kraken's non-US BTC perp averaged 3.5% in 2026 ([Kraken API](https://futures.kraken.com/derivatives/api/v3/historical-funding-rates?symbol=PF_XBTUSD), own calc).
- CME: the annualised BTC basis narrowed to about 4.8%. Leveraged-fund net shorts fell 89% from the December 2024 peak to 2,591 contracts on 3 November 2026, and open interest hit its 2026 low. — [HedgeCo, citing CFTC data](https://hedgeco.net/news/11/2026/hedge-funds-have-unwound-most-of-the-bitcoin-basis-trade-as-cme-net-shorts-fell-89-from-their-peak.html)
- Earlier CME basis: above 20% in November 2024, about 5% by December 2025 and April 2026. — [Blockwest, citing CF Benchmarks](https://blockwest.co/learn/crypto-basis-trade-explained/) [snippet]
- BitMEX says crowded, automated short positioning took funding-arbitrage yields to about 4% by mid-2025, often below T-bills. — [Finbold on the BitMEX report](https://finbold.com/bitmex-report-highlights-structural-shifts-in-crypto-perpetual-swaps-market-in-2025/) [vendor, secondary]
- Ethena, the largest professional carry product, has largely left the trade. On 31 October 2026 crypto basis positions were $658M of about $4.5B of backing, while lending made up 49.5%. — [Ethena governance, October 2026](https://gov.ethenafoundation.com/t/ethena-s-october-2026-governance-update/879) [vendor]
- Its staked token sUSDe returned 5.07% APY in November 2026. — [Ethena governance, November 2026](https://gov.ethenafoundation.com/t/ethenas-november-2026-governance-update/893) [vendor]

### Inferences
- Funding is paid on position size, not on capital. With a fully funded 1x short, $2 of capital backs $1 of position, so 2025 BTC funding of 5.1% was about 2.6% on capital. It beats T-bills only if the spot leg or margin also earns interest.
- Timing fits the ETF, Ethena and CME-growth story, but nothing here proves which one caused the compression. Yields recovered strongly in Q1 and Q4 2024, after spot ETFs launched, so ETFs alone did not end the premium.

### Gaps
- No primary CME or CF Benchmarks series of yearly average basis was found.
- The Ethena October post gives two different average APYs (4.99% and 4.75%).

## What are the true costs, frictions and tail risks?

### Takeaway
At Binance base fees a full round trip costs about 30 bps, or roughly three weeks of 2025 funding. At US retail spot fees it is about 190 bps, or more than four months. The larger risk is losing the short leg or the venue itself, as in October 2025 (ADL) and October 2026 (Binance hack).

### Cited Findings

**Fees**
- Binance spot, regular user: 0.10% maker and taker, 0.075% with the BNB discount. — [Binance fee page](https://www.binance.com/en/fee/trading)
- Binance USDT-M perps, regular user: 0.02% maker, 0.05% taker (updated 1 May 2026). — [Binance FAQ](https://www.binance.com/support/faq/360033544231). Some other Binance pages still show 0.04% taker. — [fee page](https://www.binance.com/en/fee/futurefee) [snippet]
- Coinbase Advanced spot, entry tier from 16 September 2026: 0.50% maker and 0.90% taker in the US; 0.25% and 0.50% in the EU and UK. — [CryptoDaily](https://cryptodaily.co.uk/2026/09/coinbase-advanced-fees-usdc-vip-tiers)
- Coinbase US nano BTC perp: $0.10 per 0.01 BTC contract exchange fee, before broker commission. — [Lincoln Park Financial](https://lpfutures.com/nano-bitcoin-perp-futures-contract/)
- Kraken US perps: $0.0113 per contract per side, all in. — [Kraken support](https://support.kraken.com/articles/us-futures-fees)
- Spread is trivial for BTC and ETH (He et al.: Sharpe 3.35 falls to 3.27) but large for altcoins. — [v7, Table 9](https://arxiv.org/pdf/2212.06888v7)

**Funding mechanics**
- Formula: average premium + clamp(0.01% - premium, ±0.05%), scaled by 8/N for the interval. BTC and ETH are capped at ±0.75 x maintenance margin ratio; other contracts at ±2%. — [Binance FAQ](https://www.binance.com/en/support/faq/360033525031)
- Since 2 May 2025, a contract that settles at its cap or floor switches to hourly funding without an announcement; check `GET /fapi/v1/fundingInfo`. — [Binance notice](https://www.binance.com/en/support/announcement/3243c81a35bd4f0c86a37315c3dc96cc)
- Since 2 January 2026 it reverts to 4-hourly after 16 consecutive settlements at or below 0.025% in absolute value. — [Binance FAQ](https://www.binance.com/en/support/faq/360033525031)
- Funding can turn hard against shorts. A short SOL perp **paid** 28.6% of notional between 8 and 13 November 2022 (FTX) and 1.1% between 10 and 13 October 2025. BTC shorts paid 0.3% and roughly nothing. [own calc, [Binance archive](https://data.binance.vision/?prefix=data/futures/um/monthly/fundingRate/)]

**Liquidation of the short leg**
- A 3x short is liquidated by a 33% rise in the mark price. The largest 7-day rises were 43% (BTC), 77% (ETH) and 120% (SOL). Even with weekly top-ups, always-on 3x carry was liquidated 11 times on SOL out of sample. — [Mackey](https://github.com/jacobmackey01/perp-funding-hedging)
- Use the mark price, not the last trade. On 13 March 2020 the ETH perp's last price printed 203% above the previous close while its mark price rose 31%. — [Mackey](https://github.com/jacobmackey01/perp-funding-hedging)

**10 October 2025 cascade and auto-deleveraging (ADL)**
- ADL closes winning positions when losers cannot pay. Hyperliquid used it to close $2.1B of positions in 12 minutes, taking an estimated $45.0M-$51.7M of excess profit from winners. The author infers that Binance overused ADL far more, but its account data are not public. — [arXiv 2512.01112](https://arxiv.org/pdf/2512.01112)
- ADL broke delta-neutral books by closing the short hedges and leaving unhedged spot in a falling market. — [Finbold on BitMEX](https://finbold.com/bitmex-report-highlights-structural-shifts-in-crypto-perpetual-swaps-market-in-2025/) [vendor, secondary]
- Wintermute's CEO said Binance closed some positions at $5 when the token was trading near $1. — [Yahoo Finance / CoinDesk](https://finance.yahoo.com/news/october-10-crypto-flash-crash-123605359.html) [snippet]
- Binance ranks ADL by profitability and leverage, so low-leverage shorts are closed later. — [arXiv 2602.15182](https://arxiv.org/pdf/2602.15182)
- USDe fell below $0.66 on Binance. Binance paid $283M to users who held USDe, BNSOL or WBETH as collateral between 21:36 and 22:16 UTC. — [The Block](https://www.theblock.co/post/374295/binance-pays-283-million-in-compensation-following-fridays-depegs-covering-user-losses)

**Venue failure**
- **Binance was hacked on 29 October 2026 for about $6.34B.** It suspended withdrawals and said it would absorb the loss. — [Binance](https://www.binance.com/en/blog/community/3229153443759566763) [vendor]
- Trading was also halted. Withdrawals restarted in phases from 1 November. — [Wikipedia](https://en.wikipedia.org/wiki/2026_Binance_hack); nearly all networks were back by 26 November — [Crypto Economy](https://crypto-economy.com/binance-reopens-nearly-all-withdrawals-after-6-34b-hack/) [snippet]
- FTX claims were valued at prices on the 11 November 2022 petition date. The "118%" recovery is in dollars at those prices, not in coins. — [The Block](https://www.theblock.co/amp/post/348774/ftx-major-repayments-to-begin-may-30-btc-claims-currently-worth-just-20-of-market-price)

### Inferences
- Break-even holding time at 5.1% funding: 30 bps takes about 21 days, 190 bps about 135 days. At the 2026 average of 3.5% it is about 31 and 199 days.
- Practical limits for a backtest: short leg at 1-2x, no yield-bearing stablecoin as collateral, a cap on capital per venue, and a stress case where the short is closed at the worst price of 10 October 2025.
- A hedged trader at a failed venue loses twice: the cash is frozen and the spot claim is fixed at the crash price.

### Gaps
- No public data show how many small delta-neutral accounts were hit by ADL, or their average loss.
- No source described how Binance handled open futures positions during the October 2026 halt. Binance's funding archive shows normal BTC settlements through it.

## Does cross-sectional carry, or extreme funding as a signal, hold up out of sample?

### Takeaway
Cross-sectional carry has one careful but non-peer-reviewed test. It is positive after costs, but its holdout interval includes zero and it leans on a few coins. Funding as a market-timing signal failed out of sample: it warned of turbulence, not direction.

### Cited Findings
- Development period (Aug 2020 - Nov 2025) [IS, net]: 30-day carry Sharpe 1.33 (38.8%/yr, maxDD -39.7%), 14-day 0.38, 7-day 0.34 (maxDD about -84% for both). The seven-signal average with daily trim scored 1.42 (26.3%/yr, volatility 18.6%, maxDD -17.5%). — [development report](https://github.com/hamkhadafi/crypto-perp-factor-research/blob/main/reports/development.md)
- Holdout (Dec 2025 - Nov 2026) [OOS, net]: 27.6%, Sharpe 1.08 (95% CI -0.40 to 2.64), maxDD -15.3%. Price lost 10.7% while funding added 40.4%. Without one coin (RIVER) the Sharpe is 0.45. The final month lost 12.9%. — [holdout report](https://github.com/hamkhadafi/crypto-perp-factor-research/blob/main/reports/holdout.md)
- Selection risk was high. Picking the past winner every six months gave a Sharpe of 0.36, and the estimated probability of overfitting was 63%. The deflated Sharpe probability was 93.7%, short of the author's 95% bar. — [development report](https://github.com/hamkhadafi/crypto-perp-factor-research/blob/main/reports/development.md)
- One coin (MYX, up from $1.31 to $16.60 in four days in September 2025) cost the 7- and 14-day versions 94% and 97% of equity. The author would not trade it on this evidence. — [README](https://github.com/hamkhadafi/crypto-perp-factor-research)
- Capacity is not the limit for a small account: net Sharpe 1.41 at $0.1M and $1M. — [development report](https://github.com/hamkhadafi/crypto-perp-factor-research/blob/main/reports/development.md)
- Time-series signal: after the highest-funding fifth of days, a 10%+ fall within a week was more common out of sample (BTC 22% vs 9%, ETH 50% vs 18%, the latter on only 32 days). Average returns were not lower, and hedging at high funding did no better than not hedging. — [Mackey](https://github.com/jacobmackey01/perp-funding-hedging)
- Fan, Jiao, Lu & Tong report 43.4%/yr and a Sharpe of 0.74 for a cross-sectional crypto carry trade, but ranked by coin interest rates rather than funding. — [SSRN 4666425](https://papers.ssrn.com/sol3/Delivery.cfm/4666425.pdf?abstractid=4666425&mirid=1) [snippet]
- Inan finds next-period BTC funding itself can be forecast out of sample better than a no-change guess. That is not evidence of price predictability. — [SSRN 5576424](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5576424) [snippet]

### Inferences
- Averaging lookbacks and trimming winners against the book matter more than finding the "best" window. A re-test should keep delisted coins, cap single-coin weight, and report results without the top coin.
- Extreme funding is more useful as a risk control (cut size, avoid new shorts in squeezed coins) than as an entry signal.

### Gaps
- No peer-reviewed cross-sectional test based on perp funding, net of costs, was found.
- The cross-sectional backtest uses daily bars and omits intraday margin calls. Its author says a real short in MYX would probably have been liquidated.

## What is the evidence for pairs trading, cointegration and lead-lag net of costs?

### Takeaway
Weak. Strong published numbers leave out funding, spread or slippage. When those are added, returns are negative or statistically indistinguishable from zero.

### Cited Findings
- **Tadi & Witzany (Financial Innovation, 2025)**: 20 Binance perps, 3-week formation and 1-week trading, January 2021 - January 2023. Their copula method with BTC as reference asset earned 75.2%/yr net with Sharpe 3.77 on 5-minute data, and 35-52%/yr with Sharpe 0.85-1.45 on hourly data. — [Springer](https://link.springer.com/article/10.1186/s40854-024-00702-7)
  - P&L counts commissions only, not funding or spread. Under a second cointegration test, drawdowns exceeded -160%.
  - In the same paper **plain cointegration (enter at 2 st. dev., exit at 1) lost money net of fees in every setting**: -4.6% to -12.8%/yr on hourly data, and far worse at 5 minutes. The return-based copula method also lost in every setting; a low-turnover level-based copula made 1.8-9.3%/yr with Sharpe 0.34-0.96.
- **Pindza & Mba (Quantitative Finance and Economics, 2026)**: 10 Binance perps, January 2021 - December 2023, including funding. All market-neutral copula versions lost: -14% to -16% in total, Sharpe -2.6 to -3.7. Per trade: +0.15% gross, -0.12% trading cost, -0.18% funding. Still negative at 4 bps round trip. — [AIMS](https://www.aimspress.com/aimspress-data/qfe/2026/2/PDF/QFE-10-02-016.pdf)
- **Rigogiannis replication of Stoikov et al. (2025)**, October 2026 [non-peer-reviewed]. Under the original assumptions (5x leverage, 5 bps fee, no spread, slippage or funding) it nearly matched the published result: Sharpe 2.61 vs 3.44. — [GitHub](https://github.com/Rigojohn/Pairs-Trading-Mean-Reversion)
  - With realistic costs: 0.72 for March-September 2026 and -0.56 for August 2025 - February 2026. Funding was the largest cost.
  - 48-month walk-forward [OOS, net], delisted coins included: 6.2%/yr, Sharpe 0.54, maxDD -35.8%, half of months positive, p = 0.31. By year: 2023 -24.6%, 2024 +2.3%, 2025 +24.6%, 2026 (9 months) +32.4%.
  - In-sample Sharpe barely predicted which pairs would work: correlation 0.05-0.09.
- **Lebiedź & Ślepaczuk (arXiv, 2026)**: tuned on 2024, tested on 2025, hourly Binance perps, 10x leverage, 5 bps fees. The rules-based baseline made 30.4% with 61.8% volatility, 34% drawdown and Sharpe 0.49. Most of its parameter variations had negative Sharpe ratios. A reinforcement-learning overlay reached 2.82, with p ≈ 0.06 and large variation across random seeds. — [arXiv 2606.04574](https://arxiv.org/pdf/2606.04574)
- **Fil & Kristoufek (IEEE Access, 2020)**: 26 Binance coins. Strategies underperformed benchmarks; the daily distance method returned -0.07% a month against +11.61% at 5 minutes, and results were very sensitive to costs and execution. — [DOAJ](https://doaj.org/article/8fbfa5ffeaae44a5a4c635f23f5ca05c) [abstract, snippet]
- **Lead-lag, positive**: Guo, Sang, Tu & Wang (JEDC, 2024) find other coins' lagged returns predict a coin's return, with a sizeable long-short return out of sample after costs. — [IDEAS](https://ideas.repec.org/a/eee/dyncon/v163y2024ics0165188924000551.html) [abstract]
- **Lead-lag, negative**: a 2026 review says short-horizon predictability does not extend to hourly or monthly horizons and may not survive costs. — [arXiv 2606.00071](https://arxiv.org/pdf/2606.00071)
- A 2026 study of quarter-hour effects in crypto futures finds about 0.5 bp of predictability, a tenth of a taker fee. — [arXiv 2607.09426](https://arxiv.org/html/2607.09426v2) [snippet]

### Inferences
- Funding is the hidden cost. Pairs strategies short coins that have just rallied, where funding is often unfavourable, so any backtest without actual funding payments will overstate returns.
- Recent strength (2025-26) in the walk-forward may be a favourable regime. The same system lost a quarter of its capital in 2023.

### Gaps
- The original Stoikov et al. (2025) paper was not located, so its figures come from the replication.
- Pindza & Mba contains an internal inconsistency: the text gives +603% for a directional variant while the table says +41%. Treat its exact figures with care.
- Sample dates and effect sizes for Guo et al. were not verified.

## Can retail customers in the US, Canada, the EU and the UK legally use these venues, and at what fees?

### Takeaway
US retail now has legal perps, with Coinbase the liquid choice. EU retail can trade perps treated as CFDs (2:1 leverage) at licensed firms. UK and Canadian retail are effectively shut out of perps. Binance is not a practical venue for a new retail account in any of the four.

### Cited Findings

| Region | Binance | Legal perp-style alternatives for retail |
|---|---|---|
| **US** | Not available for perps; the CFTC sued it in 2023 over unregistered derivatives ([Wealthsimple](https://www.wealthsimple.com/en-ca/learn/binance-legal-canada)) [snippet] | Coinbase (CFTC-regulated), Kraken, Kalshi; CME dated futures |
| **Canada** | Withdrew in May 2023 ([NCFA](https://ncfacanada.org/binance-withdraws-from-canadian-market-due-to-tightened-crypto-regulations/)) [snippet] | None found for retail |
| **EU** | Not MiCA-authorised as of 21 Dec 2026 and restricting EEA services ([EUMiCA, using ESMA's register](https://eumica.com/exchange/binance)) | Licensed firms such as Kraken and Coinbase, likely under CFD rules |
| **UK** | Retail crypto derivatives are banned | None; retail can buy crypto ETNs |

**United States**
- On 29 May 2026 the CFTC approved Kalshi's BTC perpetual and allowed Coinbase Financial Markets to offer US customers Deribit perpetuals as "foreign futures". — [Lowenstein Sandler](https://www.lowenstein.com/news-insights/publications/client-alerts/fctm-breaking-news-cftc-approves-us-bitcoin-perpetual-futures-contract-and-issues-related-guidance-fctm)
- Kraken launched US perps on 15 June 2026, listed on Bitnomial, with 8-hour funding. USD is the only collateral. — [Kraken blog](https://blog.kraken.com/product/kraken-derivatives/announcing-cftc-regulated-us-perps), [Kraken support](https://support.kraken.com/articles/us-perpetual-futures)
- Coinbase's nano BTC perp is liquid: about 596,000 contracts ($291M) in 24 hours and open interest of 298,613 contracts on 1 January 2027. Funding is hourly; the reading was 0.0005% an hour (about 4.4% a year) for BTC and 0.0004% (3.5%) for ETH. Overnight margin for a short is 25.7% (BTC) and 30.4% (ETH). — [Coinbase public API](https://api.coinbase.com/api/v3/brokerage/market/products/BIP-20DEC30-CDE) (one-off reading)
- **Trap: Kraken/Bitnomial funding looks far too good.** Funding on the BTC, ETH, SOL and XRP contracts was exactly 0.01% in all 602 intervals from 15 June 2026 to 1 January 2027, or 10.95% a year, while Binance BTC averaged 5.6%. [own calc, [Bitnomial API](https://bitnomial.com/exchange/api/v1/funding-rates)]
  - The BTC contract had trades on only 1 of 21 sessions in December 2026 (7 contracts in total), and its mark price was 66 bps or more above the index a quarter of the time. [own calc, [Bitnomial price chart API](https://bitnomial.com/exchange/api/web/charts/price/5614)]

**Canada, EU, UK**
- CSA rules for crypto platforms prohibit offering margin, credit or other leverage to any client. — [OSC](https://www.osc.ca/node/492446). Coinbase's September 2026 Canadian derivatives launch is reported as limited to eligible clients, not general retail. — [FX Daily Report](https://fxdailyreport.com/coinbase-launches-regulated-crypto-derivatives-in-canada/); the eligibility limit is [snippet]
- ESMA said on 24 February 2026 that perpetuals are likely to fall under national CFD rules whatever they are called, which brings leverage limits, margin close-out and negative balance protection. — [Paperjam](https://en.paperjam.lu/article/perpetual-does-not-mean-unregulated-esma). The crypto cap is 2:1. — [Finance Magnates](https://www.financemagnates.com/forex/10x-down-to-2x-has-europe-killed-crypto-perps-even-before-it-started/)
- Binance withdrew its Greek MiCA application in June 2026. — [Yahoo Finance](https://finance.yahoo.com/markets/crypto/articles/binance-withdraws-mica-license-application-173752458.html) [snippet]
- The FCA states that its ban on retail access to cryptoasset derivatives remains in place; crypto ETNs opened to retail on 8 October 2025. — [FCA](https://www.fca.org.uk/news/press-releases/fca-opens-retail-access-crypto-etns)
- Kraken's app-based perps exclude the US, UK, Canada and Australia, and its example charges 0.25% on entry. — [Kraken support](https://support.kraken.com/articles/kraken-perps)

### Inferences
- The 10.95% on Bitnomial is the formula's default when the order book is empty. Do not model it as harvestable income.
- At about $489 per contract, Coinbase's $0.10 exchange fee is about 2 bps a side. For US retail the expensive leg is spot, not the perp. A spot BTC ETF in a commission-free account could replace it, but it cannot serve as margin for the short and trades only in market hours. This route was not researched.
- A 2:1 leverage cap in the EU does not hurt this strategy, since a safe short leg is 1-2x anyway.
- Backtests on Binance data describe a venue most of these readers cannot use. Results should be re-checked with funding from the venue actually available.

### Gaps
- Coinbase's full futures fee schedule and history of US perp funding could not be retrieved (blocked pages).
- The ESMA statement, CSA notice and CFTC orders were read through secondary sources or partial text, and rules may differ by country. This is not legal advice.
- Kalshi's perp fees and liquidity were not checked.
- Data access for coding: `data.binance.vision`, FRED, OKX and Kraken endpoints worked from this environment. The live Binance futures API returned HTTP 451 and Bybit 403.
