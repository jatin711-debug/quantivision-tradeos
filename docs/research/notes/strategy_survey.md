# Survey: documented strategies not yet tested in this project

> Written before the tests. See [strategy validation](../../strategy_validation.md) for what happened.

Written 1 January 2027. Input for choosing the next test batch. No candidate was backtested here, so the unseen windows are still unopened.

**How far each source was checked**
- [FULL] I read the relevant sections of the paper text. [PAGE] I read the web page. [ABS] abstract only. [SNIP] seen only in a search summary, page not opened. [REPO] taken from this repository's own notes (`docs/research/notes/`) and not re-checked.
- **Vendor** = sells courses, data, signals or research. [CALC] = my arithmetic on cited numbers.
- Retail costs assumed: crypto spot 10-30 bps a side, perpetuals 4-7 bps a side, ETFs 2 bps a side.

## 1. Ranking: eight candidates with free data

The odds are my judgement, not a calculation. They mean "chance of a positive net result with Sharpe of at least 0.5 on data the source did not use".

| # | Candidate | Best published number | Gross or net | Later evidence | Odds |
|---|---|---|---|---|---|
| 1 | Treasury month-end (long TLT, last 5 days) | Sharpe 0.84 (10-year note, 1990-2018) | Gross; costs shown to be small | TLT 2016-2025 CAGR 6.0%, Sharpe 1.20 gross, slightly different entry (blog) | 50-55% |
| 2 | Internal bar strength, 15 ETFs, long only | Sharpe 1.11, 5.05% a year, May 2013-Oct 2026 | Gross | That IS the post-publication period | 40-45% |
| 3 | Stock-bond rebalancing flow | Sharpe 1.11, 10.2% a year, 1997-Mar 2023 | Gross; "close to 1" net | SPY/TLT copy Sharpe 1.17 (blog, costs not stated) | 40% |
| 4 | Bitcoin overnight (NYSE close to open) | BTC and ETH average +48 bp overnight, -2 bp intraday | Gross | IBIT about +200% overnight vs +40% held [SNIP] | 35% |
| 5 | VIX dual signal | Sharpe 1.00, CAGR 16.3%, drawdown -31%, 2008-2025 | Net of 5 bps | Authors' own table: +1.4% in 2024, -1.6% in 2025 | 30% |
| 6 | Buy BTC after extreme negative funding | +0.506% over 24 h, 867 events, 2019-Aug 2026 | Gross | Same paper only, no holdout | 30% |
| 7 | Weekly taker-flow sort across coins | +1.61% a week, t = 2.13, Sharpe 1.68 | Gross | None found after June 2022 | 25% |
| 8 | Short new listings against BTC | 92 listings of 2025 down 71% by March 2026 | Raw, no costs, not BTC-adjusted | 2024 listings averaged -54.6% | 20-25% |

Eight more candidates raise the number of attempts from 26 to 34, so the deflated-Sharpe hurdle must rise too.

## 2. Exact rules for the eight

### 1. Treasury month-end
- **Rule:** buy TLT (sensitivity: IEF) at the close of the 6th-last trading day of the month. Sell at the close of the last trading day. Cash otherwise. Dates come from the exchange calendar, so there is no signal to compute.
- **Source:** Hartley & Schwarz, Nov 2019 [FULL] https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf
  - 10-year note, 1990-2018, last 5 days: +0.28% a month, Sharpe 0.84. Last 3 days: +0.25%, 0.88. All other days: Sharpe 0.09.
  - Positive in every subperiod. 2015-2019: +0.28% for the last 5 days, significant at 5%. Significance is uneven: last 5 days in 2005-2009 was only +0.12%, not significant.
  - Costs: off-the-run bid-ask 2-3 bps.
  - The paper uses zero-coupon curve returns, not TLT. TLT has longer duration, so returns and volatility are both larger.
- **Later evidence:**
  - Beyond Passive, Apr 2026 [PAGE] https://beyondpassive.substack.com/p/two-calendar-effects-at-the-month : TLT since Aug 2002, Sharpe about 1.0 for 2-3 days and above 0.8 through 7 days. No slippage. It also reports that a practitioner (Robot Wealth) stopped trading it in a flat 2023-2024 and missed the 2025 recovery.
  - Valuelytica [PAGE] https://valuelytica.substack.com/p/the-hidden-calendar-pattern-in-bonds : 2016-2025, TLT from about the 15th trading day to month end, CAGR 6.04%, volatility 5.04%, Sharpe 1.20, before costs.
- **Cost:** 12 round trips a year at 2 bps a side is about 0.5% a year [CALC].
- **Main risk:** known and crowded; 12 bets a year, so proof is slow. A bond rally or slump dominates short samples.
- **Cleanest unseen window:** 2019-2026 relative to the paper, but the blogs have already shown the effect there.

### 2. Internal bar strength (IBS)
- **Rule:** IBS = (close - low) / (high - low). If IBS < 0.10 at the close, hold that ETF from this close to the next. Equal weight 1/N across QQQ, IWM, EWJ, EWH, FXI, EWU, EWG, EWQ, EWP, EWA, EPI, EWD, EWS, EWI, EWY. Flat sleeves stay in cash. Long side only.
- **Source:** Pagonidis 2013 (rule) https://www.naaim.org/wp-content/uploads/2014/04/00V_Alexander_Pagonidis_The-IBS-Effect-Mean-Reversion-in-Equity-ETFs-1.pdf [PAGE, parts]. He warns that commissions make an IBS-only approach "problematic in the real world".
- **Post-publication audit:** Quantpedia, Dec 2026 [PAGE], **vendor** https://quantpedia.com/buy-the-panic-skip-the-euphoria-the-internal-bar-strength-effect-thirteen-years-later-2013-2026/
  - Long: before 2013 18.19% a year, Sharpe 2.24. **13 May 2013 to 16 Oct 2026: 5.05%, volatility 4.54%, Sharpe 1.11, drawdown -6.28%.** Cash at 0%, risk-free 0%, no costs.
  - Short (IBS > 0.90): Sharpe fell from 1.97 to 0.38. Do not build it.
  - Follow-up with SPY added: only while SPY is above its 200-day average, Sharpe 1.17; below it, 0.36. https://quantpedia.com/the-internal-bar-strength-effect-revisited-ii-calendar-and-trend-robustness-of-the-ibs-after-2013
- **Cost:** if each sleeve is invested about 10% of days, the gross edge is about 20 bps per position-day. A 4 bps round trip then takes about 1% a year, a 10 bps one about half the return [CALC, rough].
- **Main risk:** the signal needs the closing price and must be filled at that same close. In this project RSI-2 lost much of its edge with later fills, so run close, next-open and 2x-cost versions. It overlaps with RSI-2; report the correlation.
- **Unseen window:** essentially none left. This test only adds costs and realistic fills.

### 3. Stock-bond rebalancing flow
- **Rule** [FULL] Harvey, Mazzoleni & Melone, "The Unintended Consequences of Rebalancing" https://www.edhec.edu/sites/default/files/2026-03/Scientific%20paper.%20ssrn-5122748.pdf (sections 1.2 and 4, Appendix B)
  1. Keep notional 60/40 portfolios of S&P 500 and 10-year Treasuries whose weights drift with daily returns.
  2. Threshold signal, for each d in 0.0%, 0.1%, ..., 2.5%: equity weight minus 60%, where the weight is reset to 60% once it is d or more away. Average over all d.
  3. Calendar signal: equity weight minus 60%, reset on the last business day of each month.
  4. Position A = -(threshold signal) / 1.5%.
  5. Position B = sign(-calendar signal) in the last five trading days of the month; on the first business day of the new month, sign(calendar signal at day -4); otherwise 0.
  6. Weight w = average of A and B. Next-day return = w x (S&P 500 return - 10-year return).
- **Ambiguities to freeze before running:** the printed threshold condition is one-sided while the text says "distance", so use the absolute value. The timing of the first-day reversal can be read two ways; Quant Returns sets it on the last day of the month so that it earns day one's return.
- **Result, 10 Sep 1997 to 17 Mar 2023:** 10.20% a year, volatility 9.17%, Sharpe 1.11, skew 5.23. Net Sharpe "remains close to 1". Without Sept 2008-March 2009 and March 2020: 0.90. In calm periods 3.8-5.6% a year, in stressed ones 15-18% (five stress measures).
- **Later evidence:**
  - Quant Returns, July 2025 [PAGE] https://quantreturns.substack.com/p/front-running-the-rebalancers : SPY/TLT version CAGR 15.62%, Sharpe 1.17; costs and exact window not stated; the scaling constant differs (0.012).
  - Concretum [PAGE], **vendor**, rules behind an $80 paywall https://concretumgroup.com/how-to-generate-alpha-from-rebalancing-flows/ : simplified SPY/TLT, CAGR 7.3%, Sharpe about 1 after costs.
  - Contrary: a QuantConnect coding of Quantpedia's version made 0.4% a year, Sharpe -0.92, since 2000, but with a 3% threshold and only 12 orders in 25 years, so it is barely a test. https://www.quantconnect.com/terminal/cache/embedded_backtest_b09aa0102d4041f655deeefe24d5622c.html
- **Data:** Yahoo SPY with IEF (closest to the 10-year note) or TLT.
- **Main risk:** position A trades every day, so measure turnover and test 2x costs. Needs shorting of SPY or IEF. Returns bunch in crises. Overlaps with candidate 1.
- **Unseen window:** from 20 March 2023.

### 4. Bitcoin overnight
- **Simple rule:** long BTC from the NYSE close to the next NYSE open on every trading day, flat during the US cash session. In an Alpaca account: IBIT, buy at the close, sell at the open.
- **Published filtered rule** (Quantpedia, **vendor**) [PAGE] https://quantpedia.com/how-to-profitably-trade-bitcoins-overnight-sessions/ : only if BTC is at a 10-day high at the NYSE close, and only on Friday, Monday and Tuesday closes. Data Oct 2015 to 15 Oct 2024. Their day session runs 10:00 to 16:00 Eastern. Final performance tables are images, so I could not read them. They note that the 10-day choice follows their earlier work, but the weekday filter was picked on the same data.
- **Evidence:**
  - Falkenstein, Aug 2025 [PAGE] https://efalken.substack.com/p/overnight-crypto-returns : average about +48 bp overnight vs -2 bp intraday for BTC and ETH; 2017 dominates, but intraday returns were negative in the second half of the sample. He says the findings "may be trivial curiosities, but maybe not".
  - IBIT since Jan 2024: about +200% overnight, +40% held, -50% intraday [SNIP, attributed to Bloomberg; page blocked] https://www.marketscreener.com/news/why-is-an-etf-seeking-to-capture-bitcoin-s-night-premium-ce7e50dedc8bf221 . Date of the calculation not verified.
  - Bespoke confirms the pattern in words, Dec 2025 [PAGE], **vendor** https://www.bespokepremium.com/?p=203045
  - ETF flow surprises predict returns only in the following non-US session, Jan 2024-June 2026 [ABS] https://doi.org/10.55927/crypto.v5i2.10 . Contrary: flows add no predictive information, Jan 2024-Dec 2025 [ABS] https://spectrum.library.concordia.ca/id/eprint/997714/1/Ashish_MSc_F2026.pdf
- **Cost:** two IBIT trades a day at 2 bps is about 10% a year; three nights a week about 6% [CALC]. On crypto spot at 10-30 bps a side it is not viable.
- **Main risk:** mostly BTC exposure, so compare with holding the same average amount of BTC. Equity overnight funds NSPY and NIWM closed within fourteen months [REPO] https://libertystreeteconomics.newyorkfed.org/2026/07/the-disappearing-overnight-drift/
- **Data:** Binance 1-hour or 1-minute BTCUSDT from 2017 (watch daylight saving time); Yahoo IBIT open and close from 11 Jan 2024. An overnight fund, NGHT, has Yahoo prices from 8 Apr 2026.
- **Unseen window:** after 15 Oct 2024 for the filtered rule; 2026 for the simple IBIT rule.

### 5. VIX dual signal
- **Rule** [FULL] Zarattini, Mele & Aziz, "The Volatility Edge", **vendor** (trading education and paid research) https://concretumgroup.com/wp-content/uploads/2026/02/The-Volatility-Edge.pdf
  - eVRP = VIX - (standard deviation of the last 10 daily SPY returns x sqrt(252) x 100).
  - eVRP > 0 and VIX < VIX3M: short volatility, size VIX% of equity (VIX 20 means 20%).
  - eVRP <= 0 and VIX < VIX3M: short volatility, half that size.
  - eVRP <= 0 and VIX > VIX3M: long volatility, size VIX%.
  - Otherwise cash. Trade only if the weight is more than 2 points off target. Signals at 15:45, market-on-close fills, 5 bps a trade.
- **Result 2008-2025, net:** CAGR 16.3%, volatility 16.4%, Sharpe 1.00, drawdown -31.0%, correlation with the S&P 500 about 15%. Fixed 20% sizing: 10.5%, 0.87, -15.2%.
- **By year:** 2008 +86.9, 2018 -7.0, 2020 +42.3, 2021 +26.1, 2022 +1.8, 2023 +22.9, **2024 +1.4, 2025 -1.6** (Table 4). Two crisis years carry much of the total.
- **Replication:** QuantConnect, Jan 2016-July 2026 [PAGE], **vendor**: Sharpe 0.729 vs 0.582 for SPY, but it adds SPY with idle capital and does not model costs explicitly. https://www.quantconnect.com/research/21143/harvesting-the-volatility-risk-premium-with-a-dual-vix-signal/p1
- **Contrary:** Dew-Becker & Giglio, Chicago Fed WP 2025-17 [ABS + parts]: over the past 15 years index-option alphas are indistinguishable from zero. https://www.chicagofed.org/-/media/publications/working-papers/2025/wp2025-17.pdf?sc_lang=en
- **Data:** Yahoo ^VIX (1990), ^VIX3M (17 July 2006), VIXY (2011), SVXY (Oct 2011), SVIX (30 March 2022). The paper uses -1x. **SVXY is now -0.5x** and was -1x until early 2018, so splicing it unscaled is wrong. Short VIXY or use SVIX as cross-checks.
- **Main risk:** one-day volatility spikes, and a shrinking premium. Closing index values stand in for the 15:45 signal.

### 6. BTC after extreme negative funding
- **Rule:** at each 8-hour settlement, take the mid-rank percentile of the current BTCUSDT funding rate among the prior 180 days (at least 300 prior observations). If it is 0.10 or lower, hold BTC for 24 hours. Nothing on the positive side.
- **Source:** [FULL] https://www.aijmr.com/papers/2026/4/1493.pdf (little-known journal)
  - 867 events, Sept 2019-10 Aug 2026: mean +0.506%, median +0.219%, 55.13% positive. +0.491 points above the middle state (HAC p = 0.0015). Non-overlapping subsets: +0.41% to +0.60%, all p < 0.04.
  - Extreme positive funding: no usable signal (+0.094%, 49.8% positive).
  - No costs, no holdout.
- **Cost:** 8-14 bps round trip on a perpetual, 20-60 bps on spot. A perpetual long also collects the negative funding.
- **Main risk:** "extreme" is relative, so in calm years it can trigger on slightly low positive funding. Other work in this project's notes found no directional value in weekly funding [REPO] https://github.com/jacobmackey01/perp-funding-hedging . The mean is well above the median, so a few rebounds matter.
- **Genuinely new evidence:** the same frozen rule on ETH and other large perpetuals, plus BTC after 10 Aug 2026.

### 7. Weekly taker-flow sort
- **Rule** [FULL], working paper Nov 2024, since published in the Journal of Financial Markets (https://doi.org/10.1016/j.finmar.2026.101047): https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2025-Greece/papers/OrderFlowpaper.pdf
  - Order flow = ln(buyer-initiated volume) - ln(seller-initiated volume), divided by its trailing 30-observation standard deviation. Weeks run Saturday 00:00 to Friday 23:59 UTC. Buy the top fifth of coins, short the bottom fifth, equal weight, hold one week.
- **Result, 18 Feb 2020-30 June 2022, gross:** +1.61% a week (t = 2.13), alpha 1.44% (t = 2.02), Sharpe 1.68. Flow orthogonal to past returns: +1.74%, 1.79.
- **The raw daily version does not work:** -0.03% a day, Sharpe -0.12. The daily version orthogonal to same-day returns made +0.29% a day, Sharpe 1.34.
- The headline Sharpe of 3.63 comes from daily machine-learning forecasts on flows in 11 currencies, which free data cannot reproduce.
- **Warnings:** 82 coins that had to trade continuously and still exist at the end, so survivorship bias. Only 28 months. Weekly turnover is not reported; replacing both legs costs at most about 28 bps a week at 7 bps a side [CALC].
- **Open choice:** the paper defines standardisation with days; for weekly data the window is not spelled out. Use 30 weeks or 30 days, decided in advance.
- **Data:** Binance klines carry taker buy volume (spot and perpetual, delisted coins included). Binance flow is not the paper's 300-exchange aggregate.
- **Unseen window:** July 2022 onward. Include funding.

### 8. Short new listings against BTC
- **Status:** the observation is documented, **a trading rule is not**. Entry "day-one close" is from Messari. The holding period and hedge below are my proposal and must be frozen first.
- **Proposed rule:** short every new Binance perpetual at its first full daily close, long equal dollars of BTC, hold 90 days, equal weight, hard cap per name, no stablecoins or wrapped tokens.
- **Evidence:**
  - Messari via AMBCrypto, March 2026 [PAGE], **vendor**: $100 in each of 92 spot listings of 2025 at day-one close was worth 29 cents on the dollar. https://ambcrypto.com/messari-data-shows-binances-2025-listings-down-71-on-average/
  - Protos, April 2025 [PAGE]: 2024 listings averaged -54.6%. https://protos.com/?p=89528
  - The Tie, July 2026 [PAGE], **vendor**: 1,844 events on five exchanges, Jan 2023-June 2026, BTC-adjusted. Gains come before listing, then decay within weeks; steepest for first-time listings. Exact percentages are in charts I could not read. https://www.thetie.io/insights/what-does-an-exchange-listing-actually-deliver-in-2026
  - Contrary, **vendor**: a CoinMarketCap report says exchange listings had at least four times the average return of US stock-market IPOs over one 180-day window. https://s3.coinmarketcap.com/uploads/Examining_Token_Listings_on_CEXes.pdf
- **Main risk:** the numbers are raw while altcoins fell broadly, funding can be deeply negative on new coins, and one squeeze can wipe out the book. This project's notes record MYX rising from $1.31 to $16.60 in four days [REPO].
- **Data:** the first bar of each perpetual file gives the listing date. Actual funding is essential.

## 3. Everything else, by group

### Crypto
| Idea | Rule and result | After publication or independent check | Why retail fails | Verdict |
|---|---|---|---|---|
| Pairs, cointegration | Enter at 2 s.d. Tadi & Witzany: plain cointegration lost -4.6% to -12.8% a year net, hourly, 2021-Jan 2023 [REPO] https://link.springer.com/article/10.1186/s40854-024-00702-7 | 210 pairs that passed the in-sample test lost out of sample before costs, Sharpe -0.87, 2024-2026 [PAGE] https://bryanvine.github.io/alpha-research/paper3.html . Copula pairs 2021-2023: per trade +0.15% gross, -0.12% cost, -0.18% funding [REPO] https://www.aimspress.com/aimspress-data/qfe/2026/2/PDF/QFE-10-02-016.pdf | Selection luck, funding | Skip |
| Statistical arbitrage (PCA residuals) | Avellaneda-Lee score, 30 liquid coins, 2023-2026: gross Sharpe -0.06, net -0.58 at 5 bps [PAGE, same link] | Hourly edge sits in illiquid coins and turns negative at their real spreads | Stale prices | Skip |
| ETF and coin pairs with one-day delay | 94 ETF and 9 coin pairs, 6,250 trades, 2008-2026. In 17 pairs with real recovery, prices closed 87% of the gap but next-day trades captured 11%; 16 pairs profitable at 0 bp, 3 at 2 bps, 0 at 10 bps [FULL, summary] https://arxiv.org/abs/2612.49486 | Same | Recovery is over before you can trade | Skip |
| Basis and funding, market-neutral | BTC: enter above 20% annualised funding, exit below 5%, T-bills otherwise: 5.4% a year, 50/50 BTC/ETH 5.1%, vs 4.6% T-bills, 2023-Oct 2026 [REPO] https://github.com/jacobmackey01/perp-funding-hedging | Always-on 3.5% a year. 2026 BTC funding 3.5% vs T-bill 3.79% [REPO] | Premium gone for now; venue and deleveraging risk | Keep as an alert only |
| Short-term reversal | Bet against the last 15-minute candle, 183 pairs: gross edge peaks near 1.3 bps against 5 bps cost [ABS] https://arxiv.org/abs/2608.21888 | Daily to monthly reversal is strongest in small, illiquid coins, 200 coins 2015-2019 [ABS] https://doi.org/10.1080/13504851.2020.1784831 | Cost is four times the edge | Skip |
| Hour of day | Long BTC 21:00-23:00 UTC: 40.64% a year, drawdown -22.7%, Oct 2015-June 2023, **vendor**, no costs mentioned [PAGE] https://quantpedia.com/the-seasonality-of-bitcoin/ | "Rough period" in 2022-2023 | Break-even is about 9 bps a round trip [CALC]; perpetuals cost 8-14, spot 20-60 | Skip |
| Open interest, long/short ratio | Cross-section, 105 coins, retail long/short ratio: Sharpe 1.18 at 5 bps a side, 2 Jan 2025-30 May 2026 (first printed as 1.39, not reproduced) [PAGE] https://yangxiaoshawn.github.io/projects/crypto-factors/ | The author's frozen multi-factor hedge lost 7.9% after publication, June-Nov 2026 [PAGE] https://github.com/YangXiaoShawn/open-economic-quant/pull/5 | Exact factor definition not on the pages I could read | Interesting; not ready |
| Same, BTC only | 23 mined factors, all with positive information coefficient, all with negative net Sharpe; 0 of 460 fee settings positive [ABS + parts] https://arxiv.org/abs/2608.25348 | Same | Fees | Skip |
| Liquidation cascades | No sourced backtest found in either direction | Realised volatility, open-interest change and funding predict 5% crashes within 8 h, AUROC 0.76, 2023-2024 [ABS] https://doi.org/10.51505/ijebmr.2026.10315 | Free liquidation history is not available (see section 4) | Risk control, not a strategy |
| Delisting | 101 Binance delistings: median -26.3% at 24 h, -36.9% at 7 days [SNIP, CoinSight via secondary sites; original not found] | Pair removals about +0.1% | The fall starts at once; shorts are closed or squeezed; no free announcement archive | Use as an exit rule |
| Low volatility, size | Low-volatility sort t = -0.45, volume sort t = -1.60, full sample to Sept 2025 [REPO] https://arxiv.org/pdf/2510.14435 | Bitwise (Aug 2025, **vendor**): high beta beat low beta, not significant [SNIP] https://bitwiseinvestments.eu/blog/crypto-research/does-the-low-beta-anomaly-apply-to-crypto | No effect in liquid coins | Skip |
| On-chain flows | USDT and ETH exchange flows, 1-6 h | With controls 0 of 40 coefficients significant; 1 of 40 models beat AR(1) out of sample [ABS, Dec 2026] https://doi.org/10.1002/fut.70158 | No added information; paid data | Skip |
| Stablecoin flows | Overlay scored 1.18 vs 0.66 in its window | Mechanism t-statistic fell from 3.22 to 0.48 on 2020-2026 [PAGE] https://bryanvine.github.io/alpha-research/ | Overfit | Skip |
| Lead-lag from other coins | Adaptive LASSO on minute data: 2.16% a day after costs, 2021 working paper [SNIP] https://ink.library.smu.edu.sg/lkcsb_research/6901 | A 2026 review says short-horizon predictability does not extend to hourly or monthly horizons [REPO] https://arxiv.org/pdf/2606.00071 | Size is implausible; not checked in full text | Skip |

### US stocks and ETFs
| Idea | Rule and result | After publication or independent check | Why retail fails | Verdict |
|---|---|---|---|---|
| Noise-area momentum, SPY | Bands = open x (1 +/- 14-day average move to that minute), checked every half hour, stop at band or VWAP. 19.6% a year, Sharpe 1.33 net, 2007-Apr 2024, **vendor** [REPO + ABS] https://alexandria.unisg.ch/server/api/core/bitstreams/a99aba00-f967-49b3-aceb-f544dc386e0b/content | May 2024-Mar 2026: 4.8%, Sharpe 0.39 https://github.com/PazSheimy/spy-intraday-momentum-oos . 2025 -4.9%, 2026 to July -12.9% https://github.com/giovannibrusco/zarattini-2024-momentum-spy/blob/main/reports/validation.md [REPO] | Edge faded; needs minute data | Skip |
| Opening range breakout, stocks in play | First 5-minute bar, top 20 by relative volume, stop 10% of ATR: Sharpe 2.81, 2016-2023, no spread or slippage, **vendor** [REPO] https://www.alexandria.unisg.ch/server/api/core/bitstreams/3c2989c4-688d-4d78-8a71-f02690990d51/content | Nasdaq-100 version after publication 0.78 vs 1.21 for holding, **vendor** [REPO] https://algolab.co.kr/blog/nasdaq-orb-opening-range-breakout-backtest-2026 | Stop fills at the open | Needs paid or keyed data |
| Last half hour | Sign of first half hour: Sharpe 1.08 gross, 1993-2013 [REPO] https://www.smallake.kr/wp-content/uploads/2015/01/SSRN-id2440866.pdf | -2.30 bps a day net in four ETFs [REPO] https://deadsignalslab.substack.com/p/replication-intraday-momentum-eight | Edge gone | Skip |
| Overnight, SPY | Buy close, sell open | 2022-2026: Sharpe 0.10 at 1 bp, 0.42 for SPY [REPO, this project's own calculation] | Costs every day | Skip |
| Turn of month, SPY | 1 day before to 3 days after | 2021-2026: 5.8 vs 5.4 bps on other days, t = 0.06 [REPO, own calculation] | Gone | Skip |
| Post-earnings drift | Long good, short bad surprises | "Non-existent since 2006" for large stocks [REPO] https://cfr.ivo-welch.info/published/papers/martineau2021rest.pdf | Lives in microcaps | Skip |
| Sector momentum | Top sector by 6-month return, monthly: 4.4-5.0% vs 6.2% a year equal weight, Dec 1998-Dec 2015 [PAGE], **vendor** https://www.cxoadvisory.com/momentum-investing/simple-sector-etf-momentum-strategy-performance/ | Industry trend with 31 real ETFs 2005-Oct 2026: 5.73% net vs 10.77% for SPY [REPO], **vendor** https://algolab.co.kr/blog/trend-following-industry-etf-century-backtest-2026 | No edge over equal weight | Skip |
| Leveraged-ETF and option flows | Cross-section of stocks in the last half hour: 4.36 bps a day, Sharpe 5.09 gross, 2012-2019 [FULL, parts] https://www.alexandria.unisg.ch/server/api/core/bitstreams/5a99db31-0d37-4f86-9502-8cb0f3bff4fe/content | No later test found | Daily turnover of a large stock book for 4 bps | Skip |
| Pre-FOMC drift | Long S&P 500 from 14:00 the day before: +0.49% (t = 4.61), Sept 1994-Mar 2011 [FULL, table 4] https://www.federalreserve.gov/econres/feds/files/2026023pap.pdf | **+0.16% (t = 1.50), Apr 2011-Dec 2023**, same table | Eight trades a year, about 1.3% a year at best [CALC] | Skip |

### Order flow at minutes to hours
- **Quarter-hour effect** (Kim & Hansen, July 2026) [FULL] https://arxiv.org/abs/2607.09426 . Six Binance perpetuals, Jan 2021-Oct 2024. Taker imbalance in the first 10 seconds of each quarter hour predicts returns 4-12 hours later. Moving from the 25th to the 75th percentile, the "lagged flow" part is worth 5-6 bps and the "public signal" part up to 16.9 bps at 12 hours. The separately predictable opening return is about 0.5 bp, a tenth of a taker fee. These are regression effects, not a strategy, and 8-14 bps a round trip takes most of it. It needs 10-second trade data. Ordinary one-minute and five-minute imbalance showed little.
- **Order-book models** (Bieganowski & Slepaczuk) https://arxiv.org/abs/2602.00776 : not assessed in depth here.
- **Conclusion:** the only flow result with enough size per trade for retail fees is the weekly sort (candidate 7).

## 4. Data checks made today
- `data.binance.vision` metrics (5-minute open interest, top-trader and all-account long/short ratios, taker ratio) exist for BTCUSDT from at least 1 Sept 2020 to 31 Dec 2026. 1,093 symbols are listed, including dead ones such as FTTUSDT and LUNAUSDT.
- **Trap: metrics rows are not in time order in the BTCUSDT files I opened from June 2024 on** (one file each for 2024 and 2025, two for 2026). Files from 2021 and 2023 were sorted. Sort by `create_time` first.
- Some 2022 files have blank top-trader fields. The publication time of these metrics is unverified (arXiv 2608.25348), so lag them by at least one bar.
- No liquidation history for USDT-margined perpetuals in the archive. Some coin-margined files exist (one from 1 Jan 2024 loaded).
- One-minute klines with taker buy volume, premium index and funding are available.
- Yahoo daily history works for ^VIX, ^VIX3M, VIXY, SVXY, SVIX, TLT, IEF, IBIT, BITO and the country ETFs.

## 5. Gaps
- SSRN and some publisher pages are blocked from here.
- The full code of the long/short-ratio study was not read, only its author's public pages.
- No independent test of the rebalancing strategy that reports costs and runs past 2025 was found.
- No academic long-run study of returns after exchange listings was found.
- Blog results (candidates 1, 3, 4) are unaudited.
