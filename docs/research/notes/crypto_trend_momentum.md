# Directional systematic strategies in liquid crypto: trend, momentum and other price factors

Notes compiled 1 January 2027. Reading key used throughout:

- **[FULL]** = I read the full paper text. **[PAGE]** = web page read through an extraction tool, so numbers are as that tool reported them. **[ABSTRACT]** / **[SNIPPET]** = only an abstract or a search excerpt was available; treat as unverified.
- **IS** = in-sample or full-sample backtest, **OOS** = out-of-sample, **NET / GROSS** = after / before trading costs.
- Self-interested or non-peer-reviewed sources are labelled **(vendor)**, **(practitioner)** or **(personal repo/blog)**.

## What do papers report for crypto time-series momentum / trend following?

### Takeaway
The best-documented candidate is a long-only, volatility-scaled ensemble of Donchian breakouts on daily closes (Zarattini, Pagani and Barbon 2025): net Sharpe about 1.56 on BTC and 1.57 on a top-20 rotation, 2015 to March 2025, at 10 bps. Those are full-sample backtest numbers. The one independent rule-for-rule replication I found beat its benchmark after the paper's sample ended, but only with Sharpe 0.30, and one coin supplied most of the profit.

### Cited Findings

**A. Donchian ensemble, "Catching Crypto Trends" (Swiss Finance Institute working paper, April 2025) [FULL]. Authors include Concretum Research (vendor).** All items: [Zarattini, Pagani, Barbon PDF](https://concretumgroup.com/wp-content/uploads/2026/02/Catching-Crypto-Trends.pdf)

Exact rule (daily closes):
- For each lookback n in {5, 10, 20, 30, 60, 90, 150, 250, 360} days: Up = highest close of last n days (including today), Down = lowest close, Mid = (Up + Down) / 2.
- Enter long when Close = Up. Initial stop = Mid. Each day, stop(t+1) = max(stop(t), Mid(t)); the stop never moves down. Exit when Close <= stop.
- Size of each of the 9 sub-models = min(25% / sigma, 200%), where sigma = 90-day annualised volatility. Final weight = simple average of the 9 sub-model weights. Weight set at close t earns the return of day t+1.
- Volatility-driven resizing is done only when the target differs from the current position by more than 20%. Entries and stop exits are always executed immediately.
- Portfolio version: at each month-end keep coins listed at least 365 days, not stablecoin/wrapped/NFT, with 30-day median daily volume of at least $2M; take the top B by median volume; give each 1/B of capital. Drop a coin if median volume falls below $1M or median daily price change falls below 0.5%.
- Data: CoinMarketCap daily OHLCV, 21,616 coins, described as survivorship-bias free.

Reported results, 1 Jan 2015 to 19 Mar 2025 (all IS / full-sample, no holdout):

| Version | Cost | CAGR | Vol | Sharpe | Max DD | Alpha vs BTC | Beta |
|---|---|---|---|---|---|---|---|
| BTC 5-day | GROSS | 36% | 19% | 1.66 | 25% | 19% | 0.16 |
| BTC 20-day | GROSS | 34% | 18% | 1.60 | 26% | 19% | 0.16 |
| BTC 90-day | GROSS | 27% | 20% | 1.20 | 24% | 11% | 0.18 |
| BTC 150-day | GROSS | 21% | 20% | 0.99 | 29% | 7% (not signif.) | 0.19 |
| BTC ensemble, long-only | GROSS | 30% | 17% | 1.58 | 19% | 14% | 0.17 |
| BTC ensemble, long-only | NET 10 bps | 30% | 17% | 1.56 | 19% | n/a | n/a |
| ETH ensemble, long-only | NET 10 bps | 27% | 16% | 1.51 | 15% | n/a | n/a |
| Top-10 rotation, long-only | NET 10 bps | 18% | 9% | 1.50 | 12% | 10.3% | 0.09 |
| Top-20 rotation, long-only | NET 10 bps | 18% | 9% | 1.57 | 11% | 10.8% | 0.08 |
| BTC ensemble, long-short | GROSS | 27% | 18% | 1.31 | 19% | 20% | 0.07 |
| Top-20 rotation, long-short | NET 10 bps | 16% | 10% | 1.24 | 13% | 15.5% | 0.00 |

- Adding shorts lowered the Sharpe in every universe size (for example top-20: 1.57 long-only vs 1.24 long-short).
- Single-coin NET Sharpe varies widely: SOL 1.68, AVAX 1.49, ADA 1.13, BNB 1.06, XRP 1.00, LTC 0.72, DOT 0.60, BCH 0.48, UNI 0.33, BSV 0.21. The authors admit selection bias in this 40-coin table.
- Cost sensitivity: at 50 bps the 5-day model's CAGR falls from 34% to 18%; the 20% resize threshold recovers roughly 100 bps a year in the 50 bps case.
- BTC trade counts over about 10 years: 292 (5-day), 78 (20-day), 20 (90-day), 5 (360-day); win rates mostly 40 to 60%.
- From January 2020, Sharpe shows "no meaningful size effect" across the 100 most-traded coins.

**B. Independent replication of A on small-account data (personal blog, author is not a quant) [PAGE]** — [trpricesoftware, DEV Community](https://dev.to/trpricesoftware/when-trading-strategies-meet-reality-3lj1)
- Same 9 lookbacks and rules, not re-tuned, capped at 1x spot. Binance.US, 11 USDT pairs, $1,000 account, 2 bps taker + 5 bps slippage.
- Kraken 2015 to 2025 replication of the BTC result: Sharpe 1.53, max DD -19.5%. This closely matches the paper.
- 2022 to 2024: +31.8%, max DD -7.2%, Sharpe 1.21 vs 0.68 for a volatility-matched BTC + cash mix (NET).
- **Holdout Jan 2025 to 14 Nov 2026 (after the paper's sample): +3.4% total, max DD -5.8%, Sharpe 0.30**, vs -0.26 for volatility-matched BTC + cash; holding BTC lost 32% with a 53% drawdown (NET).
- ZEC produced 84% of the 2025-26 profit. Without ZEC the holdout was -1.6%, Sharpe -0.09.
- Block-bootstrap p-values for the advantage over BTC + cash were about 0.04 to 0.38 by sub-period and 0.09 to 0.12 for the full 2015-2026 chain.
- A 12-hour fill delay cost only 0.05 to 0.10 Sharpe. A two-lookback version [20, 55] performed about the same as all nine.
- The same author's coin-rotation momentum strategy failed: -34% with a -89.9% drawdown on Kraken, 2018 to 2021.

**C. AdaptiveTrend, 6-hour bars (arXiv preprint, Feb 2026; authors at Talyxion Research, vendor) [FULL]** — [Bui & Nguyen, arXiv 2602.11708](https://arxiv.org/pdf/2602.11708)
- Rule: on 6h bars, go long if the L-bar rate of change > theta (short if < -theta); trailing stop = max(previous stop, price - alpha x ATR(k)), alpha about 2.5. Each month, grid-search theta, alpha, L on the previous month; keep top-15 market-cap longs with prior-month Sharpe >= 1.3, and lowest-cap shorts with prior-month Sharpe >= 1.7; 70% capital long / 30% short, equal weight.
- Universe: 150+ Binance USDT-M perps. Costs: 4 bps taker + modelled slippage + funding.
- Claimed OOS, Jan 2022 to Dec 2024, NET: 40.5% annual return, 16.8% vol, Sharpe 2.41, max DD -12.7%. At 8 bps Sharpe 2.01, at 12 bps 1.62.
- Its own benchmarks, same window: plain 1-month TSMOM Sharpe 0.65 (DD -34.8%), 3-month 0.54 (DD -38.2%), volatility-scaled TSMOM 1.83 (DD -16.1%), BTC buy-and-hold 0.17 (DD -64.1%).
- Without the monthly re-optimisation (fixed parameters) Sharpe falls to 1.34; bear-regime Sharpe is -0.31.

**D. Other time-series evidence**
- Liu & Tsyvinski (RFS 2021; NBER version read) [FULL]: after a top-quintile week, Bitcoin's next-week return averaged 11.22% (weekly Sharpe 0.45) vs 2.60% (0.19) after a bottom-quintile week; the effect was weaker for Ethereum. GROSS; they also report a no-lookahead version that holds. — [NBER w24877](https://www.nber.org/system/files/working_papers/w24877/w24877.pdf)
- Han, Kang & Ryu, 2013-12 to 2023-08 [SNIPPET; PDF returned 403]: buying the market on a 28-day lookback with a 5-day hold gave Sharpe 1.51 vs 0.84 for the market; time-series evidence "strong", cross-sectional "weak"; 15 bps cost; many momentum portfolios are liquidated once costs and daily price swings are included; profits are concentrated in bull markets. — [AUT-hosted PDF](https://acfr.aut.ac.nz/__data/assets/pdf_file/0009/918729/Time_Series_and_Cross_Sectional_Momentum_in_the_Cryptocurrency_Market_with_IA.pdf), [SSRN 4675565](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4675565)
- Huang, Sangiorgi & Urquhart (2024), volume-weighted TSMOM: I could not obtain the paper. A "Sharpe ratio of approximately 2.17" is quoted **second-hand** in a low-quality journal article. — [JOIREM 2026](https://joirem.com/wp-content/uploads/journal/published_paper/volume-04/issue-4/J_vH0edAQL.pdf)
- Summitward (practitioner, sells a backtesting platform) [PAGE]: 1/3/12-month TSMOM, long-short, BTC/ETH/SOL on Coinbase data, 60-day inverse-vol sizing to 10% vol, costs 1 to 4 bps, Jan 2017 to Jun 2025: **Sharpe 0.79 NET, CAGR 6.3%, max DD -14.6%**; BTC buy-and-hold over the same period Sharpe 1.13, DD -83.8%. A five-day signal delay cut Sharpe to 0.60. Bootstrap 95% interval roughly 0.1 to 1.5. — [Summitward](https://summitward.com/learn/crypto-trend-following)
- Gbadebo (2026), EMA-based TSMOM on 8 majors, 2020 to Oct 2025 [FULL]: 31.96% a year but 45.5% max DD; **GROSS, no costs or funding**. The equity curve "stabilises and gradually declines" after mid-2021. — [Vilnius University Press](https://www.journals.vu.lt/BATP/en/article/download/44540/42590/138419)
- Man AHL (vendor: asset manager) [PAGE]: net-of-cost Sharpe for trend systems peaks at about 10 to 15 coins (moving-average crossover) or about 10 coins (breakout); liquidity falls off beyond the top 15. No Sharpe levels are given. — [Man Institute](https://www.man.com/insights/in-crypto-we-trend)
- Quantpedia (practitioner) [PAGE]: buying BTC at a new 10- to 50-day high remained effective in Feb 2022 to Aug 2024 (OOS vs their 2022 study); buying at new lows (mean reversion) did poorly. Costs are not mentioned. — [Quantpedia](https://quantpedia.com/revisiting-trend-following-and-mean-reversion-strategies-in-bitcoin/)

### Inferences
- Ranked shortlist for independent testing (my judgement):
  1. **Donchian ensemble, long-only, BTC + ETH or the top 10 to 20 coins** (rule A). Highest quality of evidence, fully specified, low turnover, has one post-sample check.
  2. **28-day sign rule on BTC or an equal-weight majors index, 5-day hold, volatility-scaled, long/flat.** Very simple and a good overfitting control, but I have only snippet evidence for it.
  3. **Fixed-parameter 4h to 6h momentum with an ATR trailing stop** (rule C without the monthly grid search). Interesting, but the headline is not credible without replication.
- Warning signs in source C: it says results run to Dec 2024 in one place and to Oct 2025 in another; "about 140% cumulative" does not fit 40.5% a year for three years (about 177%); it describes funding as "4-times-daily" while modelling 8-hour funding; and choosing parameters on one month of data is highly prone to overfitting.
- Inconsistencies in source A: the BTC ensemble's Sortino is 2.03 in one table and 1.23 in another, and MAR is 0.88 although 30%/19% is about 1.6. Recompute everything rather than trusting secondary ratios.
- The top-20 rotation runs at only about 9% volatility, so the 18% CAGR comes with little average exposure. It is feasible on unlevered spot. Raising the return means raising the volatility target, and drawdown rises roughly in proportion.

### Gaps
- Exact Huang et al. and Han et al. tables were not accessible (403 or not found).
- A journal paper titled "Robust Edge or Backtest Illusion?" appears in search excerpts with an eight-signal BTC trend ensemble (50% vol target, 2x cap) at full-sample Sharpe 1.57 vs 1.21 for buy-and-hold and max DD -44% vs -86%, and an untouched 2022-2026 test. The [PDF link](https://enigma.or.id/index.php/economy/article/download/133/208/) returned 404, so none of this is verified.

## Does cross-sectional momentum, reversal, size, low-vol, volume or trend (CTREND) survive in liquid coins?

### Takeaway
Cross-sectional momentum is the weaker and more dangerous version. In the top 30 coins it was statistically insignificant over 2016 to 2023 and negative after July 2020, with a single-week loss of 255% of notional caused by one short. Size, volume and reversal effects mostly belong to illiquid micro-caps. The celebrated CTREND factor largely failed a November 2026 replication audit.

### Cited Findings

**Momentum in large coins**
- Top 30 coins by market cap, 30-day return skipping 1 day, quintiles, equal weight, weekly rebalance, GROSS [FULL]: 0.90%/week (t = 1.06) over 2016-2023; 1.74%/week (t = 1.85) to July 2020; **-0.19%/week (t = -0.13) from Aug 2020 to Dec 2023**. One week in Dec 2020 lost 255.28% because a single shorted coin spiked. The equal-weighted market beat momentum in every sub-period. — [Grobys et al. 2025, Financial Markets and Portfolio Management](https://link.springer.com/article/10.1007/s11408-025-00474-9)
- Same paper: volatility-scaling raised the mean to 1.33% to 2.40%/week, but worst weeks were still -226% to -335%. On a 2,500-coin value-weighted universe, momentum returned -3.40%/week.
- 121 coins, 30-day skip-1 momentum (WML), 2020 to 2025, GROSS [FULL, master's thesis]: 17.1% a year, Sharpe 0.46, t = 1.13 overall. By regime: 2020 +127% (t = 3.19), 2021 +18%, 2022 -19%, 2023 -36%, 2024-25 +6% (none of the last four significant). — [Aalborg University thesis, June 2026](https://projekter.aau.dk/projekter/files/839386480/master_thesis_final2026.pdf)
- 25 liquid Binance coins, 20-day momentum, dollar-neutral, daily rebalance, 20 bps (personal repo) [PAGE]: NET Sharpe 0.42 (2020-22), -0.48 (2023-24), -2.18 (2025 to Feb 2026). Cross-sectional dispersion fell 38% after 2023. — [prams2104, GitHub](https://github.com/prams2104/crypto-momentum-backtest)
- **Contradicting evidence:** Borri, Liu, Tsyvinski & Wu (Annual Review of Financial Economics, 2026; data to Sept 2025) [FULL]: two-week momentum long-short earns 2.6%/week (t = 3.89) in the full sample and 2.1%/week (t = 3.70) since 2020, value-weighted quintiles, GROSS. Three of the four authors created the original factor model, so this is not an independent check. Low-volatility and dollar-volume sorts were not significant in the full sample (t = -0.45 and -1.60), nor were 12- and 24-week momentum. — [arXiv 2510.14435](https://arxiv.org/pdf/2510.14435)
- Original Liu, Tsyvinski & Wu (Journal of Finance 2022; 2019 NBER version read, 2014-2018) [FULL]: 1- to 4-week momentum earned 2.5% to 4.1%/week GROSS; 4.2%/week in above-median-size coins vs an insignificant 0.6% in small coins; 8-week and longer momentum was not significant. — [NBER w25882](https://www.nber.org/papers/w25882.pdf)

**Short-leg dependence and distance-from-high**
- Large, liquid coins (market cap >= $50M, weekly volume >= $5M), June 2017 to Dec 2022, weekly quintiles, GROSS [FULL, working paper]: 1-week momentum 1.36%/week (t = 2.33), 2-week 1.44% (t = 2.69), 4-week 0.84% (t = 1.57). Sorting on **distance of last close from the 1-week high** gave 2.68%/week (t = 4.93). — [Ficura 2023, Prague](https://quantitative.cz/wp-content/uploads/2023/09/impact_of_size_and_volume_on_cryptocurrency_momentum_and_reversal.pdf)
- Same paper: the edge sits in the **short leg**. Against BTC, the bottom quintile's alpha was -1.95%/week (t = -2.72) while the top quintile's was +0.69% (t = 0.83).
- Weekly **reversal** exists only in small, illiquid coins: -3.91%/week (t = -7.31) for the long-short momentum sort. Same source.

**Size and volume**
- Fieberg et al. (IRFA 2024) [ABSTRACT]: size and volume anomalies come from micro-caps of negligible economic importance; momentum persists in larger coins but has substantial trading costs and most of its alpha comes from shorts; abnormal returns appear mainly in bull markets and fade over time. They recommend focusing on long positions. — [EconBiz record](https://www.econbiz.de/Record/cryptocurrency-anomalies-and-economic-constraints/10014543917)
- The size premium was -28% a year (t = -1.68) in 2024-25. — [Aalborg thesis](https://projekter.aau.dk/projekter/files/839386480/master_thesis_final2026.pdf)

**CTREND (machine-learned trend factor)**
- Original (JFQA, Nov 2025; sample Apr 2015 to May 2022) [FULL]: 28 technical indicators combined by elastic net, weekly value-weighted quintiles. Long-short 3.87%/week (t = 5.19), Sharpe 1.94 GROSS. At 30 bps long / 40 bps short: 2.90%/week NET; largest-100 coins 2.45%/week NET (t = 3.22). Turnover 68% a week. — [Fieberg et al., JFQA](https://www.cambridge.org/core/services/aop-cambridge-core/content/view/S0022109024000747)
- **Failed replication (arXiv, Nov 2026) [FULL]:** using the original authors' released code, Pang & Wang found future information leaking into signals plus indicator, coverage and accounting errors. After full correction, mean return falls to 0.05%/week, Sharpe to 0.01 and alpha to -1.38%/week (not significant). NET mean at the lowest fees is -0.87%/week. — [arXiv 2611.01951](https://arxiv.org/pdf/2611.01951)
- The same audit is not a total rejection: excluding one problem coin retrospectively gives Sharpe 1.21 GROSS and 1.77%/week NET (interval 0.24% to 3.30%) at 30/40 bps. Largest-100 NET was 0.10%/week (t = 0.08) without exclusions and 1.62% (t = 2.12) with that exclusion. Results with a four-week hold were unstable and mostly insignificant. Borrowing, impact and liquidation are not modelled.

**Multi-factor books on Binance perps with realistic design (both personal repos) [PAGE]**
- So: about 110 perps, market-neutral; equal weight of trend, funding carry, order flow and low volatility; costs measured from 50M trades. NET Sharpe 1.54 (2020-24) and **1.07 in the 2025-26 test** (90% interval -0.14 to 2.26), max DD -12.8%. Without the trend signal the test Sharpe drops to 0.54. Low volatility and carry lost money in the test. Deflated Sharpe over 147 trials: 0.43. — [GitHub](https://github.com/Glenn-So-JH/crypto-momentum-xmom)
- Khadafi: 700 perps including 179 delisted; average of seven carry and momentum signals; 5 bps fee plus slippage. NET Sharpe 1.42 (development) and **1.08 in a sealed Dec 2025 to Nov 2026 holdout** (95% interval -0.40 to 2.64). In the holdout, **price moves cost -10.7% while funding income added +40.4%**. Without one coin (RIVER) Sharpe is 0.45. Shorter carry variants lost 94% to 97% when MYX rose from $1.31 to $16.60 in four days. The author's verdict: "Not proven". — [GitHub](https://github.com/hamkhadafi/crypto-perp-factor-research)

### Inferences
- For an 8 to 30 coin universe, do not expect a standalone long-short momentum book to work. If tested, use many names, cap each short at about 1% to 2% of equity, and report results with the best and worst coin removed.
- Fee arithmetic alone does not kill weekly sorts: a full weekly turnover of both legs at 5 bps costs about 0.2%/week. The threats are decay, short squeezes, funding and coin concentration.
- Most of the disagreement between studies lines up with universe and weighting (all coins above $1M vs the top 30) and with whether extreme short losses are kept in the data.
- A safer use of cross-sectional information is a long-only tilt: rank coins that already pass the trend filter by distance from their 1- to 4-week high. This is my suggestion, not a published result, and the long leg's alpha vs BTC was insignificant in Ficura's data.

### Gaps
- No peer-reviewed NET result for cross-sectional momentum restricted to the 8 to 30 most liquid coins that covers 2024 to 2026.
- I did not open the full reports or code in the GitHub repos, only the summary pages.
- I found little dedicated evidence on low-volatility factors in liquid coins beyond the null results above.

## How has performance held up out of sample, especially 2022 to 2026?

### Takeaway
Trend rules still lose far less than holding in bear markets, but their absolute returns since 2022 are much smaller than the 2015-2021 backtests imply. Cross-sectional momentum has been flat to negative in most liquid-coin tests since 2021. Evidence of decay is suggestive, not statistically proven, because samples are short.

### Cited Findings

| Strategy | Window | Status | Result | Source |
|---|---|---|---|---|
| Donchian ensemble, 11 coins | 2022-24 | Pre-publication, NET | Sharpe 1.21 | [DEV blog](https://dev.to/trpricesoftware/when-trading-strategies-meet-reality-3lj1) |
| Donchian ensemble, 11 coins | Jan 2025 to Nov 2026 | OOS, NET | Sharpe 0.30; -0.09 without ZEC | same |
| AdaptiveTrend 6h | 2022-24 | Claimed OOS, NET | Sharpe 2.41 (vendor) | [arXiv 2602.11708](https://arxiv.org/pdf/2602.11708) |
| Plain 1-month TSMOM | 2022-24 | Benchmark in same paper | Sharpe 0.65, DD -34.8% | same |
| 12-month TSMOM, 6 assets incl. gold and SPY | Jan 2024 to Mar 2026 | GROSS | Sharpe 1.22 vs 0.82 pre-ETF; difference p = 0.58 | [JOIREM](https://joirem.com/wp-content/uploads/journal/published_paper/volume-04/issue-4/J_vH0edAQL.pdf) |
| Momentum, top-30 long-short | Aug 2020 to Dec 2023 | GROSS | -0.19%/week | [Grobys et al.](https://link.springer.com/article/10.1007/s11408-025-00474-9) |
| Momentum, 25 coins long-short | 2025 to Feb 2026 | OOS, NET 20 bps | Sharpe -2.18 | [GitHub](https://github.com/prams2104/crypto-momentum-backtest) |
| Four-signal neutral book | 2025-26 | OOS, NET | Sharpe 1.07 | [GitHub](https://github.com/Glenn-So-JH/crypto-momentum-xmom) |
| BTC buy-and-hold | 2025-26 | n/a | -52% total, DD -65%, Sharpe -0.58 | same |

- The JOIREM ETF study has no transaction costs, and reports post-ETF return as 28.58% in one table and 11.77% in another. Treat as weak. — [JOIREM](https://joirem.com/wp-content/uploads/journal/published_paper/volume-04/issue-4/J_vH0edAQL.pdf)
- Early warning from older work [FULL]: the best technical rules selected on data to end-2017 gave **negative** BTC returns in January to June 2018, though they stayed positive for LTC, XRP and ETH. — [Hudson & Urquhart, Annals of Operations Research](https://link.springer.com/content/pdf/10.1007/s10479-019-03357-1.pdf)
- A 2024 study screening 75,360 simple technical rules on bitcoin reports out-of-sample outperformance of buy-and-hold intraday [SNIPPET only; the excerpts are ambiguous about other frequencies and costs, so do not rely on this]. — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S1059056024003010)
- Selecting last period's best signal is harmful: picking the best of seven signals every six months gave Sharpe 0.36 vs 1.08 for averaging all seven. — [Khadafi, GitHub](https://github.com/hamkhadafi/crypto-perp-factor-research)

### Inferences
- A two-year test has a Sharpe standard error of roughly 0.7. So the 2025-26 Donchian result (0.30) neither confirms nor formally rejects the 1.57 backtest. A sensible planning range for a good daily trend system is NET Sharpe 0.3 to 1.0, not 1.5.
- 2025-26 trend profits leaned on a few coins. Any test should report results with the best coin removed.

### Gaps
- No peer-reviewed study of crypto trend performance covering all of 2025 and 2026, and no audited live record of a crypto trend fund.
- One secondary source says Rosen & Wang (2025) find bitcoin time-series momentum fading over 2011-2024; I could not confirm that from the paper.

## Which horizon works best net of costs, and is there an intraday or calendar pattern?

### Takeaway
Daily signals with holding periods of days to weeks are the safest horizon; 4h to 6h may add something but rests on one vendor preprint. Every 15-minute to hourly directional result I read either fails at ordinary taker fees or is too small to cover them. Calendar effects exist gross, not net.

### Cited Findings

**Horizon comparisons**
- AdaptiveTrend, NET of 4 bps, 2022-24, Sharpe by bar size: 1h 1.54, 4h 2.08, **6h 2.41**, 8h 2.18, 12h 1.91, daily 1.63; monthly turnover 412% at 1h vs 52% at daily. (vendor preprint) — [arXiv 2602.11708](https://arxiv.org/pdf/2602.11708)
- Daily Donchian on BTC, GROSS: lookbacks of 5 to 30 days gave Sharpe 1.55 to 1.66; 60 to 360 days gave 0.99 to 1.30. — [Zarattini et al.](https://concretumgroup.com/wp-content/uploads/2026/02/Catching-Crypto-Trends.pdf)
- Cross-sectional signals: 1 to 4 weeks works, 8 weeks and longer does not. — [Liu, Tsyvinski & Wu, NBER w25882](https://www.nber.org/papers/w25882.pdf)
- A **simulation** (artificial price paths, not market data) of 12-perp momentum found weekly or two-weekly rebalancing best NET (Sharpe 0.69) vs daily 0.48; costs took 64% of the daily book's gross return. (personal blog) — [DEV Community](https://dev.to/aiquantedge/we-simulated-5-years-of-crypto-perpetual-momentum-daily-rebalancing-lost-64-of-its-gross-return-14p8)

**Hourly and 15-minute evidence, mostly negative**
- BTC 24-hour momentum on hourly bars, 2018 to 2026 walk-forward [FULL]: long-only +31.2% a year GROSS becomes **-45.9% a year NET of 10 bps** (5,984 trades); long-short NET -85.1%. Every naive machine-learning strategy also collapsed NET. — [Bysik & Slepaczuk, arXiv 2606.00060](https://arxiv.org/pdf/2606.00060)
- Same paper: trading only when the forecast exceeds twice the cost cut trades from 10,619 to 251 and gave 65.4% a year, Sharpe 1.09, DD -67% NET (long-only XGBoost) vs 56.3%, 0.82, -78% for holding BTC. The Sharpe advantage over buy-and-hold was not statistically significant.
- Hourly cross-sectional reversal on Coinbase (buy coins with the lowest 24-hours-ago hourly return): 538% a year, Sharpe 3.52 GROSS, but "becomes unprofitable once commissions and price impact are taken into account". [FULL] — [Fracassi & Kogan](https://assets.ctfassets.net/c5bd0wqjc7v0/4RzmvaUG64ixNPXWuZGXbo/7115cc7bef963d2ff5abbacf879f5b1e/SSRN-id4138685.pdf)
- Quarter-hour effect in six Binance perps, 2021 to Oct 2024: predictable at the open of each 15-minute bar, but worth about **0.5 bp, roughly one-tenth of a 5 bp taker fee**. The authors do not claim a tradable strategy. [PAGE, partial read] — [arXiv 2607.09426](https://arxiv.org/html/2607.09426v2)
- Bitcoin first-half-hour to last-half-hour momentum: gross 7.8% to 17.3% a year, with break-even costs of only 3, 7 and 10 bps. [FULL] — [Shen, Urquhart & Wang](https://centaur.reading.ac.uk/100181)
- Directional-change reversal on ETH and XRP perps, 2021-24, 240-minute hold, taker execution: no cost-surviving edge; the full-history strategy lost about 96%. [ABSTRACT] — [Tariq, Zenodo](https://zenodo.org/records/23965289)

**Time of day and day of week**
- Buy BTC at 21:00 UTC, sell at 23:00 UTC, 2015 to Feb 2022: 33% a year, 20.9% vol, max DD -22.5%; costs not stated. (practitioner) [PAGE] — [Quantpedia](https://quantpedia.com/are-there-seasonal-intraday-or-overnight-anomalies-in-bitcoin/). Its later update reports a rough 2022-23 [SNIPPET]. — [Quantpedia](https://quantpedia.com/the-seasonality-of-bitcoin/)
- "Monday Asia Open": an intraday BTC trend ensemble earns most strongly from about Sunday 19:00 New York time for 24 hours, mainly after mid-2020. The ensemble itself: GROSS Sharpe about 1.6 over 2018-2025 vs just under 0.8 for volatility-targeted long BTC. Net results and rules are paywalled. (vendor) [PAGE] — [Concretum](https://concretumgroup.com/seasonality-in-bitcoin-intraday-trend-trading/)
- Since the January 2024 ETF launch, hour of day predicts BTC volume and volatility but **not return direction**. [ABSTRACT] — [Schmidt & Kraft, SSRN 7384239](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7384239)

### Inferences
- Cost hurdle at full notional, round trip once per day: 5 bps taker = about 36.5% a year; 10 bps spot = about 73% a year. The 21:00 to 23:00 UTC trade (33% gross) therefore fails on taker fees at either level.
- From the Bysik & Slepaczuk figures, the hourly-checked 24h momentum rule breaks even at roughly 3 bps per side, so it would still lose at a 5 bps perp taker fee.
- Shen et al. argue leverage raises the break-even cost. That does not help in practice, because exchange fees are charged on leveraged notional.
- Practical rules: signals at the daily close (or 4h/6h as a challenger), no-trade bands of about 20%, and a requirement that expected edge is at least twice the round-trip cost.

### Gaps
- No independent replication of the 6-hour optimum. This is straightforward to test on free Binance data.
- I found no study modelling net returns of overnight BTC strategies after the spot ETFs.

## How much is just crypto beta, and how does it compare with holding BTC?

### Takeaway
Long-only trend keeps a low average beta (about 0.1 to 0.2) because it is often in cash, and about half of the BTC version's return looks like alpha. The reliable benefit is much smaller drawdowns. Beating buy-and-hold on total return is not something the evidence supports in bull markets.

### Cited Findings
- Benchmark: Bitcoin Jan 2014 to Sept 2025, mean 1.33%/week, SD 10.12%, weekly Sharpe 0.13, max DD -83.6%. — [Borri et al., arXiv 2510.14435](https://arxiv.org/pdf/2510.14435)
- BTC Donchian ensemble: beta 0.17, alpha 14% a year, max DD 19% vs over 80% for BTC. Top-20 rotation: beta 0.08, alpha 10.8%. Long-short top-20: beta 0.00, alpha 15.5%, but a lower Sharpe of 1.24. — [Zarattini et al.](https://concretumgroup.com/wp-content/uploads/2026/02/Catching-Crypto-Trends.pdf)
- 2017 to mid-2025: trend turned $10,000 into about $16,800 vs $1.08M for BTC; trend Sharpe 0.79 vs BTC 1.13. — [Summitward](https://summitward.com/learn/crypto-trend-following)
- Against a **volatility-matched** BTC + cash mix, the Donchian ensemble won in every sub-period tested (Sharpe 1.21 vs 0.68 in 2022-24; 0.30 vs -0.26 in 2025-26), with a chained 2015-2026 Sharpe of 1.38 vs 1.00. — [DEV blog](https://dev.to/trpricesoftware/when-trading-strategies-meet-reality-3lj1)
- Cross-sectional winners alone carry no significant alpha over BTC in liquid coins. — [Ficura 2023](https://quantitative.cz/wp-content/uploads/2023/09/impact_of_size_and_volume_on_cryptocurrency_momentum_and_reversal.pdf)

### Inferences
- Rough split using reported figures (Sharpe x volatility as the arithmetic return): BTC ensemble about 27% a year, of which 14 points alpha, so about half is beta. Top-20 rotation about 14%, of which 10.8 points alpha.
- The correct benchmark for any backtest is BTC + cash (or an equal-weight majors basket) scaled to the same volatility, not raw BTC and not zero.
- In a falling market (2025-26) "beating BTC" can still mean earning almost nothing. Report absolute NET return too.

### Gaps
- Papers rarely report alpha separately for bull and bear regimes net of costs.

## What role does volatility targeting and position sizing play?

### Takeaway
Volatility scaling does most of the drawdown reduction, and sources disagree on how much it raises Sharpe. It is worth including on risk grounds, with a no-trade band to control turnover, but it does not protect short books from single-coin squeezes.

### Cited Findings
- Decomposition on the BTC/ETH/SOL study (Sharpe, max DD): buy and hold 0.73, -84%; volatility-managed buy and hold 0.74, -17%; raw trend without scaling 0.71, -80%; full trend 0.79, -15%. The trend signal added only about 0.05 Sharpe over volatility management. — [Summitward](https://summitward.com/learn/crypto-trend-following)
- A volatility-managed equal-weight basket with **no** trend signal had Sharpe 1.24, better than the same study's trend strategy at 0.79. Same source.
- Man AHL (vendor): scaling BTC to 30% volatility added around 0.40 Sharpe over Sept 2012 to Dec 2024 whichever volatility half-life was used; costs not modelled. — [Man Institute](https://www.man.com/insights/crypto-too-hot-to-handle)
- In the 2022-24 perps test, volatility-scaled TSMOM had Sharpe 1.83 vs 0.65 for unscaled 1-month TSMOM. — [arXiv 2602.11708](https://arxiv.org/pdf/2602.11708)
- Drawback: scaling cuts exposure when volatility rises during strong trends, as in late 2020. — [Zarattini et al.](https://concretumgroup.com/wp-content/uploads/2026/02/Catching-Crypto-Trends.pdf)
- Volatility-managed cross-sectional momentum still had worst weeks of -226% or worse. — [Grobys et al.](https://link.springer.com/article/10.1007/s11408-025-00474-9)

### Inferences
- Suggested default to test: 90-day realised volatility (365-day annualisation), 20% to 25% per-asset target, 1x gross cap for spot, resize only on a move of more than 20%.
- Always run two controls next to a trend strategy: (1) volatility-targeted buy-and-hold of the same coins, (2) volatility-matched BTC + cash. If trend does not beat both NET, the signal is adding nothing.
- The Man (+0.40) and Summitward (+0.01) results conflict. Different start dates and volatility targets are a likely reason, so test sensitivity to the start year.

### Gaps
- I found no peer-reviewed crypto study isolating volatility targeting net of trading costs and funding.
