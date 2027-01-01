# Validation and base rates: why most small systematic traders fail, what is realistic, and how to test properly

Research date: 1 January 2027. Setting: $10k to $250k account, liquid crypto and US large caps/ETFs, 15-minute to daily strategies.

Evidence tags used below:
- **[full text]**: I read the paper, report or page itself.
- **[abstract]**: only the abstract or listing page was read.
- **[search extract]**: the number appeared in a search result but I could not open the source. Treat as unverified.
- **[computed]**: my own calculation from the cited formula. Not a published result.

## 1. Base rates: what share of retail traders make money after costs?

### Takeaway
In most large datasets, 73% to 97% of retail traders lose after costs, depending on market and persistence. US futures data are milder, with a small median loss. In Taiwan, the one market with a direct test, under 1% showed repeatable skill. In the newest crypto data, fees are the biggest single cause of retail losses, ahead of bad trades and liquidations.

### Cited Findings

**India equity derivatives (SEBI, August 2026, the largest and newest dataset)**
- 87.7% of individual traders lost money in FY26, down from 90.9% in FY25. Net losses were ₹91,685 crore in FY26, against a revised ₹1.12 lakh crore in FY25. [full text] — [SEBI profitability study](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233506209.pdf)
- The original July 2025 release put FY25 at about 91% losers and ₹105,603 crore of net losses. SEBI later revised the loss figure because it widened its broker sample from 13 to 15. [search extract for the original, full text for the revision] — [Business Standard](https://www.business-standard.com/amp/markets/news/net-losses-of-traders-in-fo-widens-in-fy25-sebi-study-125070701221_1.html); [SEBI](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233506209.pdf)
- Loss rates were much higher in options (87.7%) than in futures (66.0%). [full text] — [SEBI](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233506209.pdf)
- Individuals paid about ₹25,000 crore in transaction costs in each year. Their gross loss in FY26, before costs, was about ₹72,000 crore. [full text] — [SEBI](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233506209.pdf)
- 99% of the gross profit of proprietary traders and foreign funds came from entities that use algorithms. The top 10 proprietary firms took about 75% of that group's gross profit. [full text] — [SEBI](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233506209.pdf)
- Using an algorithm did not rescue individuals as a group. Individual accounts tagged "algo" and "non-algo" both had large gross losses. SEBI warns that the algo tag includes positions auto-closed by brokers. [full text] — [SEBI](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233506209.pdf)
- Of traders active in all five years FY22 to FY26, 0.5% were profitable every year and 65.6% lost every year. [full text] — [SEBI behaviour study](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233601328.pdf)
- Experience did not help. Loss rates rose from 91.0% for first-year traders to 96.5% for those with four consecutive years. [full text] — [SEBI behaviour study](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233601328.pdf)
- More activity went with bigger losses. Traders active more than 100 days a year were 42% of traders and 87% of losses. This part rests on a sample of about 5,050 traders, which SEBI calls indicative only. [full text] — [SEBI behaviour study](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1787233601328.pdf)

**Taiwan day traders (1992 to 2006, complete market data)**
- About 13% of day traders earned profits net of fees in a typical year. Fewer than 1% (about 1,000 of 360,000) could outperform consistently. [full text, 2011 working paper] — [Barber, Lee, Liu, Odean](https://faculty.haas.berkeley.edu/odean/papers/day%20traders/Day%20Trading%20Skill%20110523.pdf)
- Skill does exist at the extreme. The prior year's top 500 went on to earn 49.5 bps per day before fees and 28.1 bps after. Fees took over 40% of even the best traders' edge. [full text; the 40% is computed] — [Barber et al.](https://faculty.haas.berkeley.edu/odean/papers/day%20traders/Day%20Trading%20Skill%20110523.pdf)
- A later paper using Taiwan data finds 97% of day traders are likely to lose money in future day trading. Traders with a history of losses generate 74% of day-trading volume. [abstract] — [Learning, Fast or Slow, RAPS 2020](https://ideas.repec.org/a/oup/rasset/v10y2020i1p61-93..html)

**Brazil equity futures day traders (cohorts starting 2013 to 2015)**
- Among those who persisted at least 300 days, 97% lost money and 0.4% earned more than a bank teller (US$54 per day). The single best earned US$310 per day, with a standard deviation of US$2,560. The authors found no evidence of learning. [abstract] — [Chague, De-Losso, Giovannetti](https://ideas.repec.org/p/fgv/eesptd/525.html)

**Crypto**
- On Hyperliquid (729,540 wallets, ten largest contracts, March 2025 to June 2026), front-end (mostly retail) traders lost $1.11 billion. Market makers gained $208 million. Algorithmic takers roughly broke even. Profit was measured against the midprice two hours after each trade. [full text, extended abstract] — [Jia, Moallemi, Wang, Zeng, AFT 2026](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.36/LIPIcs.AFT.2026.36.pdf)
- That $1.11 billion splits into $725 million of fees, $226 million of net forced exits and $154 million on voluntary trading. Retail crossed the spread on 85% of its volume and was 96% of liquidation volume. [full text] — [same paper](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.36/LIPIcs.AFT.2026.36.pdf)
- An estimated 73% to 81% of retail crypto-app users likely lost money on their initial Bitcoin investment. This is modelled from app downloads and prices, not from account records, and it describes buyers rather than active traders. [abstract] — [BIS Working Paper 1049](https://www.bis.org/publ/work1049.htm)

**US futures and European CFDs**
- The median US retail futures trader lost an estimated $100 to $200, and the 60th percentile broke even. The CFTC staff authors say retail traders lose money in general. [full text] — [Ferko, Mixon, Onur, CFTC 2024](https://www.cftc.gov/sites/default/files/2024-02/Retail_Traders_Futures_V2_website_ada.pdf)
- 74% to 89% of EU retail CFD accounts lose money, with average losses of €1,600 to €29,000 per client (2018 regulator analyses). [full text] — [ESMA](https://www.esma.europa.eu/node/84933)

### Inferences
- A fair starting assumption for a new small-account trading system is a 10% to 15% chance of a profitable year and about a 1% chance of a durable edge. Evidence has to move the estimate up from there.
- Fees were about 65% of retail losses on Hyperliquid (725 / 1,110). Cutting turnover and taker volume is the most reliable improvement available, because it does not depend on forecasting.
- Algorithmic takers only broke even in that sample. Automation alone is not an edge.

### Gaps
- I found no account-level study giving the share of crypto perpetual traders who lose money. The Hyperliquid paper reports group totals, and I could not open its full SSRN version.
- No study isolates retail traders who run properly validated systematic strategies. These base rates mostly describe discretionary traders.

## 2. Backtest overfitting: how much do results shrink when a strategy goes live?

### Takeaway
Typical shrinkage is 50% to 75% of the backtest Sharpe. The cleanest direct measurement found a median 73% drop. Backtest Sharpe had almost no power to predict live Sharpe across 888 strategies, while backtest volatility predicted live volatility well.

### Cited Findings

**Backtest against live or out-of-sample**

| Study | Sample | Result |
|---|---|---|
| [Suhonen, Lennkh, Perez](https://alphaarchitect.com/beware-of-backtest-overfitting/) [abstract plus secondary summary] | 215 bank-sold systematic strategies, five asset classes | Median Sharpe 1.20 in backtest, 0.31 live. Median deterioration 73% |
| [Quantopian, Wiecki et al.](https://c.mql5.com/forextsd/forum/208/All%20that%20Glitters%20Is%20Not%20Gold%20-%20Comparing%20Backtest%20and%20Out-of-Sample%20Performance%20on%20a%20Large%20Cohort%20o.pdf) [full text] | 888 user-written US equity algorithms, at least 6 months out of sample | Backtest Sharpe explained about 2% of the variation in out-of-sample Sharpe (R² = 0.02) |
| [Huang, Song, Xiang, JFQA 2024](https://ideas.repec.org/a/cup/jfinqa/v59y2024i6p2515-2546_2.html) [abstract] | US smart beta indexes | Market-adjusted return fell from about 3% a year "on paper" to about −0.5% to −1% after the ETF listed |
| [McLean, Pontiff, JF 2016](https://www.gwern.net/doc/economics/2016-mclean.pdf) [full text] | 97 published stock predictors | Returns 26% lower out of sample, 58% lower after publication |
| [Falck, Rej, Thesmar](https://arxiv.org/pdf/2105.01380) [full text] | 72 published anomalies | Sharpe falls by about one half after publication |

- The Suhonen sample averaged 10.7 years of backtest and 4.6 years of live data. The most complex strategies lost over 30 percentage points more than the simplest. [abstract plus secondary summary] — [Alpha Architect](https://alphaarchitect.com/beware-of-backtest-overfitting/)
- Only 18 of the 215 matched or beat their backtest Sharpe, and 65 (30%) had a negative live Sharpe. [search extract] — [Alpha Architect, 2018 summary](https://alphaarchitect.com/looking-at-alternatives-avoid-complexity-and-magical-backtests/)
- In the Quantopian data, more backtesting went with a larger gap between backtest and out-of-sample Sharpe. The link was weak (Spearman R² = 0.017) but highly significant. [full text] — [Quantopian](https://c.mql5.com/forextsd/forum/208/All%20that%20Glitters%20Is%20Not%20Gold%20-%20Comparing%20Backtest%20and%20Out-of-Sample%20Performance%20on%20a%20Large%20Cohort%20o.pdf)
- Risk was predictable where returns were not. In-sample against out-of-sample R² was 0.67 for volatility and 0.34 for maximum drawdown. Annual returns were slightly negatively related. [full text] — [Quantopian](https://c.mql5.com/forextsd/forum/208/All%20that%20Glitters%20Is%20Not%20Gold%20-%20Comparing%20Backtest%20and%20Out-of-Sample%20Performance%20on%20a%20Large%20Cohort%20o.pdf)

**Multiple testing**
- With only 5 years of data, trying more than 45 independent configurations almost guarantees finding an in-sample Sharpe of 1 whose true Sharpe is zero. [full text] — [Bailey, Borwein, López de Prado, Zhu, 2014](https://carmamaths.org/jon/backtest.pdf)
- A single hold-out set does not fix this. Testing many variants on the same hold-out turns it into in-sample data. [full text] — [Bailey, López de Prado 2014](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf)
- New factors should clear a t-statistic above 3.0, not 2.0. [full text] — [Harvey, Liu, Zhu](https://people.duke.edu/~charvey/Research/Published_Papers/P118_and_the_cross.PDF)
- The common "halve the Sharpe" rule is wrong in both directions. The multiple-testing haircut is usually above 50% when annual Sharpe is below 0.4, and at most 25% when it is above 1.0. [full text] — [Harvey, Liu, Backtesting](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF)
- Worked example: 20 years of monthly data, Sharpe 0.75 and 200 independent tests gives an adjusted Sharpe of 0.32, a cut of about 60%. [full text, and I reproduced it] — [Harvey, Liu](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF)
- White's Reality Check and Hansen's SPA both test whether the best of many strategies beats a benchmark after allowing for the search. Hansen's version has more power and is less distorted by adding poor strategies. [full text of Hansen] — [White 2000](https://users.ssc.wisc.edu/~bhansen/718/White2000.pdf); [Hansen 2005](https://typeset.io/pdf/a-test-for-superior-predictive-ability-1fbgz05jht.pdf)

### Inferences
- Plan on live Sharpe of 0.25 to 0.5 times backtest Sharpe, before any credit for passing the tests in section 8.
- The statistical haircut (Harvey and Liu) corrects only for the search. It does not cover decay, cost errors or data bugs. That is why live haircuts are larger than 25% even for strategies with backtest Sharpes above 1.
- Size positions from forecast volatility, which persists, not from backtest Sharpe, which does not.

### Gaps
- I did not obtain the full text of Suhonen et al. Summaries disagree on whether 15 or 17 banks were sampled.
- I found no large public dataset of backtest-versus-live results for crypto or for 2024 to 2026 machine-learning strategies. Vendor claims exist but cite no data.

## 3. Alpha decay after publication, including crypto

### Takeaway
Published equity anomalies lose about half their Sharpe after publication, and after trading costs the average one earns close to nothing. Recent crypto replications are harsher: one headline crypto factor fell from Sharpe 2.08 to 0.01 once its code errors were corrected on the full coin universe.

### Cited Findings

**Equities**
- The average anomaly's expected net return after costs, publication and the post-2000s trading era was 8 bps per month in the 2020 working paper (120 anomalies). The strongest earned 10 to 20 bps. [full text of working paper] — [Chen, Velikov, FEDS 2020-039](https://www.federalreserve.gov/econres/feds/files/2020039pap.pdf)
- The published version (204 anomalies) lowers this to 4 bps per month for the average, and at best 10 bps for the strongest. [search extract] — [JFQA 2023](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/zeroing-in-on-the-expected-returns-of-anomalies/945133D5A3ECEEAF466AEE91551FD225)
- Publication year alone explains 30% of the variation in Sharpe decay, and decay grows by about 5 percentage points for each later year of publication. Signal complexity and sensitivity to outliers also predict decay. [full text] — [Falck, Rej, Thesmar](https://arxiv.org/pdf/2105.01380)

**Crypto**
- A November 2026 replication of the CTREND crypto trend factor found errors in information timing, indicator construction, forecast coverage and return accounting. [full text] — [Pang, Wang, arXiv 2611.01951](https://arxiv.org/pdf/2611.01951)
  - Fixing look-ahead and settlement timing alone cut annualised Sharpe from 2.08 to 1.48.
  - Fixing everything cut it to 0.01 on the full coin universe.
  - Net weekly return at the lowest assumed cost went from 2.93% to −0.87%.
  - Dropping one problem coin (INNBCL) from history brings the corrected Sharpe back to 1.21, before costs. The collapse comes largely from short positions in that one coin, whose price history differs between data sources.
- The original peer-reviewed paper reports that CTREND survives costs and holds in large coins. This directly conflicts with the replication. [search extract] — [Fieberg et al., JFQA](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/trend-factor-for-the-cross-section-of-cryptocurrency-returns/4C1509ACBA33D5DCAF0AC24379148178)
- Crypto cross-sectional momentum suffers severe crashes, and a single coin can make a momentum portfolio's return insignificant. [abstract] — [Grobys et al. 2025](https://link.springer.com/article/10.1007/s11408-025-00474-9)
- Momentum is not evident among coins that stayed in the top 100 throughout January 2017 to August 2024. Significant payoffs come from coins only temporarily available to trade. [search extract] — [Grobys, Sandretto, Äijö, Finance Research Letters 2026](https://doi.org/10.1016/j.frl.2026.109602)
- The crypto spot-futures basis trade shrank sharply in 2025 as institutions moved in. [full text, news] — [InvestmentNews](https://www.investmentnews.com/alternatives/crypto-chaos-jolts-hedge-funds-in-worst-year-since-2022-crash/263643)

### Inferences
- A strategy copied from a paper, blog or open-source repository should carry at least a 50% decay assumption, on top of your own overfitting haircut.
- The CTREND case is the most useful warning for a software team. Ordinary implementation errors (information timing, missing coins, return accounting) were worth up to two full points of Sharpe.
- Run a leave-one-asset-out test on every cross-sectional crypto strategy.

### Gaps
- I found no crypto equivalent of McLean and Pontiff, meaning a large panel of crypto signals tracked before and after publication.
- The CTREND replication is a two-month-old preprint and has not been peer reviewed.

## 4. What performance is realistic for professionals, and what drawdown follows?

### Takeaway
Large professional trend followers have delivered a net Sharpe of about 0.3 since 2000, with 13% to 16% volatility and drawdowns above 20%. For a small account, a true net Sharpe of 0.3 to 0.8 is a realistic good outcome. Anything above 1.5 in a backtest should be treated as a probable error until shown otherwise.

### Cited Findings

**SG Trend Index (ten largest trend-following funds, net of fees, USD)**

| Year | Return | Source |
|---|---|---|
| 2008 | +20.9% | [Cambridge Associates](https://publishedresearch.cambridgeassociates.com/?p=19140) |
| 2022 | +27.35% (a record) | [The Full FX](https://thefullfx.com/?p=3378) |
| 2023 | −4.16% | [Top Traders Unplugged](https://www.toptradersunplugged.com/trend-following-performance-report-december-2023/) |
| 2024 | +2.42% | [Top Traders Unplugged](https://www.toptradersunplugged.com/trend-following-performance-report-december-2024/) |
| 2025 | +2.39% | [Top Traders Unplugged](https://www.toptradersunplugged.com/?p=20381) |
| 2026 to 30 November | +11.14% | [Top Traders Unplugged](https://www.toptradersunplugged.com/trend-following-performance-report-november-2026/) |

- Since 2000 the index has compounded at 5.55% a year with a maximum drawdown of 20.61%. The broader BTOP50 managed-futures index compounded at 4.31% with a 15.94% drawdown since its inception. Data to November 2026. [full text] — [Top Traders Unplugged](https://www.toptradersunplugged.com/trend-following-performance-report-november-2026/)
- In euro terms, 2000 to August 2026: 4.92% a year, 15.73% volatility, Sharpe 0.28. Only 11 of 25 calendar years were positive, and the longest drawdown lasted 6 years 7 months. [full text] — [Curvo](https://curvo.eu/backtest/en/market-index/sg-trend)
- In dollar excess-return terms, December 2000 to December 2025: 13.4% volatility and Sharpe 0.31. [search extract; the document could not be opened] — [Fidelity Canada](https://institutional-prd1.fidelity.ca/content/dam/fci/en/articles/Trend-following_crisis_alpha-en.pdf)
- The index has had 16 drawdowns above 10% since 2000, about one every 18 to 24 months. It fell 20.4% from May 2024 to May 2025. [full text] — [Cambridge Associates](https://publishedresearch.cambridgeassociates.com/?p=19140)
- Currency matters when comparing sources: 2025 was +2.39% in dollars but −9.5% in euros.

**Crypto funds (Galaxy VisionTrack indices, self-reported by opt-in funds)** [full text] — [VisionTrack](https://visiontrack.galaxy.com/indices/)

| Index | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 to Nov |
|---|---|---|---|---|---|---|---|---|---|
| Quantitative | −9.0% | 38.0% | 137.5% | 105.8% | −26.6% | 55.9% | 60.8% | −9.95% | −10.9% |
| Market neutral | 19.4% | 18.9% | 42.0% | 46.4% | −2.2% | 15.2% | 21.8% | 11.7% | 4.8% |
| Composite | −32.2% | 28.0% | 182.8% | 155.1% | −35.7% | 67.8% | 52.4% | −14.1% | −1.8% |
| Bitcoin | −73.3% | 94.8% | 302.7% | 59.6% | −64.2% | 155.9% | 121.1% | −6.4% | −32.0% |

- A second provider agrees on direction. Market-neutral crypto funds made 14.11% in 2025 and 2.15% in 2026 to late May. Directional funds lost 10.1% and then 5.4%. [full text, news citing Crypto Insights Group] — [The Block](https://www.theblock.co/post/403128/the-funding-how-crypto-hedge-funds-are-navigating-weak-markets)

**Drawdown mathematics**
- For a strategy with annual mean μ > 0 and volatility σ, the expected maximum drawdown over T years (in log terms, T large) tends to:
  `E[MDD] → (σ²/μ) × (0.63519 + 0.5·ln(T) + ln(μ/σ))`
  With zero edge it is `1.2533·σ·√T`. [full text] — [Magdon-Ismail, Atiya](https://www.cs.rpi.edu/~magdon/ps/journal/drawdown_RISK04.pdf)
- A Sharpe 0.5 strategy at 10% volatility has nearly a four-in-five chance of a 20% or larger drawdown over 25 years. [full text] — [Man Group](https://www.man.com/insights/is-this-time-different)

**Simulated maximum drawdown [computed]:** 8,000 paths, normal independent daily returns, compounded, no costs. Real returns have fatter tails, so treat these as lower bounds.

| True Sharpe | Vol 10%, 5 years: median / 95th percentile | Vol 20%, 5 years: median / 95th percentile | Vol 10%, 10 years: median | Chance of ending 5 years at a loss (10% vol) |
|---|---|---|---|---|
| 0 | 23% / 40% | 42% / 66% | 32% | 55% |
| 0.3 | 19% / 34% | 35% / 57% | 24% | 29% |
| 0.5 | 17% / 30% | 31% / 52% | 21% | 16% |
| 1.0 | 13% / 23% | 25% / 40% | 16% | 2% |
| 1.5 | 11% / 18% | 21% / 33% | 13% | under 1% |
| 2.0 | 9% / 15% | 18% / 28% | 11% | under 1% |

### Inferences
- SG Trend compounded at only about 0.2% a year over 2023 to 2025 [computed]. Three flat years is normal for a genuine, professionally run strategy, which makes early abandonment a real risk.
- Annual mean divided by annual standard deviation for 2018 to 2025 is about 0.8 for crypto quant funds, 1.4 for market neutral and 0.6 for Bitcoin [computed from 8 observations, no risk-free deduction]. Crypto quant funds look mostly like scaled-down Bitcoin exposure, and they lost money in both 2025 and 2026 to November.
- Rule of thumb from the simulation: over 5 years, expect a worst drawdown of about 1.3 times annual volatility at Sharpe 1, and 1.7 times at Sharpe 0.5.
- Dollar reality check: a true Sharpe of 0.5 at 10% volatility is 5% a year over cash, or $2,500 on a $50,000 account before tax.

### Gaps
- I could not find a citable SG Trend return for each of 2018 to 2021. Société Générale licenses the series.
- No published Sharpe ratios exist for the VisionTrack indices. The funds opt in and self-report, so survivorship and selection bias push the returns upward.
- The BarclayHedge annual table was not accessible. A provisional +3.16% for 2025 appeared in a [search extract](https://thefullfx.com/ctas-end-2025-on-a-positive-note/).

## 5. Position sizing and risk: what actually improves net results?

### Takeaway
Combining genuinely low-correlation strategies has the strongest support. Volatility targeting reliably cuts tail risk and helps equity-like assets, but it does not raise Sharpe everywhere. Stops help only where returns trend, and tight stops usually lose to costs. Betting a fraction of Kelly is essential because edge estimates are badly inflated.

### Cited Findings

| Technique | Evidence on net results | Verdict |
|---|---|---|
| Combining low-correlation strategies | Follows from the formula below | Best-supported improvement |
| Volatility targeting, equity market | Sharpe rose from 0.40 to 0.48–0.51, US equities 1927 to 2017, t-stat 3.05 | Supported |
| Volatility targeting, other assets | Negligible effect on Sharpe for bonds, currencies and commodities, but fewer extreme returns | Use for risk control, not return |
| Volatility-managing long-short factors | 53 of 103 beat the unmanaged version, close to a coin flip. Real-time versions generally had lower Sharpe | Not supported |
| Tight stop-losses on stocks | Underperform holding because of trading costs | Not supported |
| Stops on trend or momentum strategies | Can help; crash losses fall a lot before costs | Conditional |
| Fractional Kelly | Shrinking bets improves out-of-sample results when edge is estimated | Supported |
| Exiting fully after a drawdown | Costs return if the strategy is still sound; useful only for spotting broken strategies | Use as a review trigger |

**Volatility targeting**
- The equity result used assumed futures costs of about 1 bp, so gross and net Sharpe were almost the same. Retail costs are higher. [full text] — [Harvey et al., JPM 2018](https://people.duke.edu/~charvey/Research/Published_Papers/P135_The_impact_of.pdf)
- Across 103 equity strategies, volatility-managed versions did not systematically win, and out-of-sample versions generally had lower Sharpe. [full text] — [Cederburg et al., JFE 2020](https://www.lehigh.edu/~xuy219/research/COWY.pdf)
- After trading costs, volatility management of factors other than the market gave zero abnormal return and significantly reduced Sharpe. It remained worthwhile for the market portfolio itself. [abstract] — [Barroso, Detzel, JFE 2021](https://ideas.repec.org/a/eee/jfinec/v140y2021i3p744-767.html)
- In crypto, volatility management is a useful tool for reducing momentum crashes among large coins. [abstract] — [Grobys et al. 2025](https://link.springer.com/article/10.1007/s11408-025-00474-9)

**Stops and trailing stops**
- If prices follow a random walk, simple stop-loss rules always reduce expected return. They can add value when returns have momentum. [abstract] — [Kaminski, Lo](https://ideas.repec.org/p/hhs/sifrwp/0063.html)
- In that study, certain stop rules on US equities added 50 to 100 bps per month during stopped-out periods, 1950 to 2004. The money moved into long-term government bonds while stopped out, which a trader sitting in cash would not replicate. [abstract] — [Kaminski, Lo](https://ideas.repec.org/p/hhs/sifrwp/0063.html)
- On individual US stocks, tight stops underperform because of trading costs. Some rules reduce downside risk, "but not substantially". [abstract] — [Remorov thesis, basis of Lo and Remorov 2017](https://dspace.mit.edu/handle/1721.1/107017)
- A 10% stop on US stock momentum cut the worst monthly loss from −49.79% to −11.34% and more than doubled Sharpe, before trading costs. [search extract] — [Han, Zhou, Zhu summary](https://alphaarchitect.com/taming-the-momentum-roller-coaster-fact-or-fiction/); [CXO summary](https://www.cxoadvisory.com/technical-trading/stop-losses-to-avoid-stock-momentum-crashes/)
- A 2026 crypto preprint says an ATR trailing stop raised Sharpe from 1.68 to 2.41 and cut drawdown from 22.4% to 12.7% on 6-hour bars. [full text] — [AdaptiveTrend, arXiv 2602.11708](https://arxiv.org/pdf/2602.11708)
  - Treat it with caution. It gives two different out-of-sample periods (ending December 2024 in one place and October 2025 in another), used one year for calibration, and has not been peer reviewed.

**Drawdown rules**
- Drawdown rules help detect managers or strategies that have lost their edge. As pure risk reduction they change both return and risk. [abstract] — [Van Hemert et al., Drawdowns, JPM 2020](https://scholars.duke.edu/publication/1461725)
- In 10,000 simulations of Sharpe 0.6 strategies at 15% volatility, moving to cash after a 20% drawdown until recovery cost 2.2% a year. [full text] — [Man Group](https://www.man.com/insights/is-this-time-different)

**Kelly sizing**
- Growth falls to zero (above the risk-free rate) at exactly twice the Kelly bet, and betting more than Kelly adds risk while lowering growth. Fractional Kelly moderates estimation error. [full text] — [MacLean, Thorp, Ziemba](https://escholarship.org/content/qt5mr5k8qj/qt5mr5k8qj.pdf)
- Bet size should be shrunk when the edge is estimated. Shrunken Kelly beat raw Kelly in simulation and on betting data. [abstract] — [Baker, McHale 2013](https://ideas.repec.org/a/inm/ordeca/v10y2013i3p189-199.html)

**Combining strategies (equal-volatility weights)** [full text] — [Bailey, López de Prado, del Pozo](https://www.davidhbailey.com/dhbpapers/sharpe-ratio.pdf)
- `SR_B = SR_avg × sqrt( S / (1 + (S − 1)·ρ_avg) )`, with the ceiling `SR_avg / sqrt(ρ_avg)` as S grows.
- S is the number of strategies, SR_avg their average Sharpe, and ρ_avg the average pairwise correlation.

| Average Sharpe 0.5 [computed] | 2 strategies | 4 | 8 | Ceiling |
|---|---|---|---|---|
| ρ = 0 | 0.71 | 1.00 | 1.41 | none |
| ρ = 0.2 | 0.65 | 0.79 | 0.91 | 1.12 |
| ρ = 0.5 | 0.58 | 0.63 | 0.67 | 0.71 |

### Inferences
- Kelly with an inflated Sharpe is dangerous. If the true edge is half the backtest estimate, "full Kelly" on the estimate is really double Kelly, which has zero growth and very large drawdowns. Given section 2, use no more than a quarter of Kelly on the already-haircut Sharpe.
- For normal returns, full Kelly means running volatility equal to the Sharpe ratio. A haircut Sharpe of 0.5 gives full Kelly at 50% volatility and quarter Kelly at 12.5%. That supports a 10% to 15% volatility target for a small account.
- BTC and ETH trend systems are typically highly correlated with each other. Ten crypto trend variants may count as one or two bets, so measure ρ before claiming diversification.

### Gaps
- I found no peer-reviewed study of stops or trailing stops on crypto net of realistic costs.
- The strategy-combination formula assumes stable correlations. Correlations may rise in crises, and I did not source a number for that here.

## 6. Minimum sample and exact formulas

### Takeaway
To show that a Sharpe is above zero at 95% confidence takes about 11 years at Sharpe 0.5, 2.7 years at 1.0 and 1.2 years at 1.5, and only if one strategy was tried. Trying many variants raises the bar sharply. Using 15-minute bars instead of daily bars does not shorten these times.

### Cited Findings

**Probabilistic Sharpe ratio (PSR)** — [Bailey, López de Prado 2012](https://www.davidhbailey.com/dhbpapers/sharpe-frontier.pdf); restated as Eq. 2 of the [2014 paper](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf) [full text, checked visually]

`PSR(SR*) = Φ( (SR − SR*)·sqrt(T − 1) / sqrt(1 − γ3·SR + ((γ4 − 1)/4)·SR²) )`

**Minimum track record length (MinTRL), in observations** — Eq. 13 of [the 2012 paper](https://www.davidhbailey.com/dhbpapers/sharpe-frontier.pdf) [full text]

`MinTRL = 1 + [1 − γ3·SR + ((γ4 − 1)/4)·SR²] × ( Z_α / (SR − SR*) )²`

**Expected maximum Sharpe under N trials** — Eq. 1 of [the 2014 paper](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf) [full text]

`E[max SR_n] ≈ E[SR_n] + sqrt(V[SR_n]) × ( (1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e)) )`

**Deflated Sharpe ratio (DSR)** — Eq. 2 of [the 2014 paper](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf) [full text]

`DSR = PSR(SR0)`, where `SR0 = sqrt(V[SR_n]) × ( (1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e)) )`

**Implied independent trials** — Eq. 9 of [the 2014 paper](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf) [full text]

`N_hat = ρ + (1 − ρ)·M`, where M is the number of trials run and ρ their average pairwise correlation.

**Minimum backtest length (MinBTL), in years** — Theorem 3.1 of [Bailey et al. 2014](https://carmamaths.org/jon/backtest.pdf) [full text]

`MinBTL ≈ ( ((1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e))) / E[max_N] )² < 2·ln(N) / E[max_N]²`

The authors call this necessary but not sufficient.

**Variable definitions**

| Symbol | Meaning |
|---|---|
| SR | Observed Sharpe **per period** (mean / standard deviation of net excess returns). Not annualised |
| SR* | Benchmark Sharpe to beat, in the same per-period units |
| T | Number of return observations |
| γ3, γ4 | Skewness, and **raw** kurtosis (normal = 3) of the returns |
| γ | Euler-Mascheroni constant, 0.5772156649 |
| Φ, Φ⁻¹, e | Standard normal CDF, its inverse, and Euler's number |
| Z_α | Critical value, 1.645 for 95% one-sided |
| V[SR_n] | Variance of Sharpe ratios across the trials, in per-period units |
| N | Number of **independent** trials |
| E[max_N] | In MinBTL, the annualised in-sample Sharpe you want noise not to reach |

**Probability of backtest overfitting (PBO), by CSCV** — Algorithm 2.3 of [Bailey et al.](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf) [full text]
1. Build a T × N matrix of returns, one column for every configuration tried.
2. Split the rows into S equal blocks (S even), and form every combination of S/2 blocks.
3. For each combination, pick the best configuration on those blocks. Then find its rank r among all N on the remaining blocks.
4. Compute `w = r/(N + 1)` and `λ = ln(w/(1 − w))`.
5. PBO is the share of combinations with λ ≤ 0, meaning the in-sample winner finished at or below the out-of-sample median.
- The authors say a customary approach would be to reject models with PBO above 0.05.
- The paper prints 12,780 combinations for S = 16. The correct binomial is 12,870.

**Hansen's SPA test** — [Hansen 2005](https://typeset.io/pdf/a-test-for-superior-predictive-ability-1fbgz05jht.pdf) [full text]
- Statistic: `T_SPA = max( max_k ( sqrt(n)·d̄_k / ω̂_k ), 0 )`. Here d̄_k is strategy k's mean excess performance over the benchmark, and ω̂_k² estimates the variance of `sqrt(n)·d̄_k`.
- Bootstrap null mean: `μ̂_k = d̄_k × 1{ sqrt(n)·d̄_k/ω̂_k ≤ −sqrt(2·ln ln n) }`.
- White's Reality Check uses the unstudentised `max_k sqrt(n)·d̄_k`.
- Ready-made version: `arch.bootstrap.SPA` in Python. It takes **losses**, so pass negative returns. [full text] — [arch documentation](https://bashtage.github.io/arch/doc/multiple-comparison/generated/arch.bootstrap.SPA.html)

**Years needed to separate Sharpe from zero [computed]** (daily normal returns)

| True or observed annual Sharpe | MinTRL, 95% one-sided, single trial | For 80% chance of detecting it | To reach t = 3 |
|---|---|---|---|
| 0.5 | 10.8 years | 24.7 years | 36 years |
| 1.0 | 2.7 years | 6.2 years | 9 years |
| 1.5 | 1.2 years | 2.7 years | 4 years |
| 2.0 | 0.7 years | 1.5 years | 2.3 years |

With monthly data and hedge-fund-like tails (skew −0.72, kurtosis 5.78), the first column becomes 12.3, 3.6, 1.9 and 1.3 years. This matches Figure 11 of [the 2012 paper](https://www.davidhbailey.com/dhbpapers/sharpe-frontier.pdf).

**Best annual Sharpe expected from pure noise [computed]**

| Independent trials | 1 year of data | 3 years | 5 years | 8 years |
|---|---|---|---|---|
| 10 | 1.57 | 0.91 | 0.70 | 0.56 |
| 50 | 2.28 | 1.31 | 1.02 | 0.80 |
| 200 | 2.77 | 1.60 | 1.24 | 0.98 |
| 1,000 | 3.26 | 1.88 | 1.46 | 1.15 |

**Backtest Sharpe needed for DSR ≥ 0.95 [computed]** (normal returns, trial Sharpes varying only by noise)

| Independent trials | 3 years | 5 years | 8 years |
|---|---|---|---|
| 1 | 0.95 | 0.74 | 0.58 |
| 10 | 1.86 | 1.44 | 1.14 |
| 50 | 2.27 | 1.76 | 1.39 |
| 200 | 2.55 | 1.97 | 1.56 |
| 1,000 | 2.83 | 2.19 | 1.73 |

**Trades needed [computed]**, from `n = (t / (mean / standard deviation per trade))²`

| Mean / standard deviation per trade | For t = 2 | For t = 3 |
|---|---|---|
| 0.05 | 1,600 | 3,600 |
| 0.10 | 400 | 900 |
| 0.20 | 100 | 225 |
| 0.30 | 45 | 100 |

**Reference code.** I ran it against the papers' worked examples and it reproduced all of them.

```python
import math
from itertools import combinations
from statistics import NormalDist
import numpy as np

_N = NormalDist()
EULER_GAMMA = 0.5772156649015329


def moments(r):
    """Per-period Sharpe, skew, RAW kurtosis (normal = 3), n. r = net excess returns per period."""
    r = np.asarray(r, float)
    mu, sd = r.mean(), r.std(ddof=1)
    z = (r - mu) / r.std(ddof=0)
    return mu / sd, float((z**3).mean()), float((z**4).mean()), r.size


def psr(sr, sr_ref, n_obs, skew=0.0, kurt=3.0):
    """Probability that the true Sharpe exceeds sr_ref. Every Sharpe is per period, NOT annualised."""
    denom = math.sqrt(1 - skew * sr + (kurt - 1) / 4 * sr**2)
    return _N.cdf((sr - sr_ref) * math.sqrt(n_obs - 1) / denom)


def min_trl(sr, sr_ref=0.0, skew=0.0, kurt=3.0, conf=0.95):
    """Observations needed for PSR(sr_ref) >= conf. Divide by periods per year to get years."""
    if sr <= sr_ref:
        return math.inf
    v = 1 - skew * sr + (kurt - 1) / 4 * sr**2
    return 1 + v * (_N.inv_cdf(conf) / (sr - sr_ref)) ** 2


def expected_max_z(n_trials):
    """Expected maximum of n_trials independent standard normals (N >> 1)."""
    if n_trials < 2:
        return 0.0
    g = EULER_GAMMA
    return (1 - g) * _N.inv_cdf(1 - 1 / n_trials) + g * _N.inv_cdf(1 - 1 / (n_trials * math.e))


def implied_independent_trials(trial_returns):
    """N_hat = rho + (1 - rho) * M, rho = mean off-diagonal correlation. trial_returns is T x M."""
    c = np.corrcoef(np.asarray(trial_returns, float), rowvar=False)
    m = c.shape[0]
    rho = (c.sum() - m) / (m * (m - 1))
    return rho + (1 - rho) * m


def dsr(sr, var_trial_sr, n_trials, n_obs, skew=0.0, kurt=3.0):
    """Returns (rejection threshold SR0, deflated Sharpe). var_trial_sr is in per-period units too."""
    sr0 = math.sqrt(var_trial_sr) * expected_max_z(n_trials)
    return sr0, psr(sr, sr0, n_obs, skew, kurt)


def min_btl_years(n_trials, target_annual_sr):
    """Years of data below which n_trials of pure noise are expected to produce target_annual_sr."""
    return (expected_max_z(n_trials) / target_annual_sr) ** 2


def combined_sharpe(avg_sr, n_strats, avg_corr):
    """Sharpe of an equal-volatility-weighted book of n_strats strategies."""
    return avg_sr * math.sqrt(n_strats / (1 + (n_strats - 1) * avg_corr))


def pbo_cscv(perf, s=16):
    """Probability of backtest overfitting. perf is T x N net returns: every configuration tried."""
    perf = np.asarray(perf, float)
    t, n = perf.shape
    t -= t % s
    blocks = np.split(perf[:t], s)
    logits = []
    for idx in combinations(range(s), s // 2):
        chosen = set(idx)
        tr = np.concatenate([blocks[i] for i in idx])
        te = np.concatenate([blocks[i] for i in range(s) if i not in chosen])
        best = int(np.argmax(tr.mean(0) / tr.std(0, ddof=1)))
        sr_te = te.mean(0) / te.std(0, ddof=1)
        rank = 1 + int((sr_te < sr_te[best]).sum())
        w = rank / (n + 1)
        logits.append(math.log(w / (1 - w)))
    logits = np.array(logits)
    return float((logits <= 0).mean()), logits
```

**Unit-test values**

| Call | Expected | Origin |
|---|---|---|
| `min_trl(2/12**.5, 1/12**.5, -.72, 5.78)` | 59.895 observations | 2012 paper, appendix A.3 |
| `min_trl(2/52**.5, 1/52**.5)/52` | 2.83 years | 2012 paper, Figure 9 |
| `dsr(2.5/250**.5, 0.5/250, 100, 1250, -3, 10)` | (0.1132, 0.9004) | 2014 paper, numerical example (reports a 90% chance) |
| `dsr(2.5/250**.5, 0.5/250, 46, 1250, -3, 10)[1]` | 0.9505 | 2014 paper |
| `expected_max_z(10)` | 1.57 | 2014 Notices paper |
| `min_btl_years(45, 1.0)` | 5.0 years | 2014 Notices paper |
| `pbo_cscv` on pure noise (1,000 × 50, s = 10), averaged over seeds | about 0.50 | [computed] |

### Inferences
- Evidence on Sharpe accumulates with calendar time, not with bar count. At Sharpe 1.0, MinTRL is 2.71 years on daily data and 2.75 on weekly data. Faster bars help only if they raise the Sharpe itself through more independent bets.
- Coding traps to guard against:
  - Mixing annualised and per-period Sharpe.
  - Using `pandas.kurt()` or `scipy.stats.kurtosis()` defaults, which return excess kurtosis. Add 3.
  - Counting only the final grid search as N and ignoring earlier ideas, universes and timeframes.
  - Counting overlapping trades as independent.
- A backtest Sharpe of 1.5 over 5 years after 100 independent trials fails. The threshold is about 1.87.

### Gaps
- PSR and DSR as coded do not correct for serially correlated returns. Overlapping or smoothed returns will overstate significance, so use block bootstrap intervals alongside. I did not source a specific correction formula.
- The normal-returns tables are optimistic for crypto, which has fatter tails. Use measured skew and kurtosis.

## 7. Execution realism

### Takeaway
For $1k to $50k orders in BTC, price impact is tiny and the exchange fee is the real cost. Trading frequency therefore decides whether a strategy can work. Passive orders save fees but fill mostly when the market is about to move against you, so a backtest that fills every touched limit order is wrong.

### Cited Findings

**Fees and slippage**
- Binance USDⓈ-M futures charge regular users 0.02% maker and 0.05% taker. [full text, secondary; consistent with Binance's own example in a search extract] — [Finder, January 2027](https://www.finder.com/cryptocurrency/trading/binance-futures-fees); [Binance FAQ](https://www.binance.com/en/support/faq/360033544231)
- On 10 September 2026 a $10,000 BTC/USDT market buy on Binance filled entirely at the best ask, with zero slippage and a $0.01 spread. This was one snapshot in calm conditions. [full text] — [CoinPaprika](https://coinpaprika.com/education/crypto-liquidity)
- The same snapshot showed slippage for a $1 million BTC order of 1.2 bps on Binance, 2.6 bps on Kraken and 4.8 bps on Coinbase. [full text] — [CoinPaprika](https://coinpaprika.com/education/crypto-liquidity)
- On Hyperliquid, retail-style traders paid 2.43 bps in execution cost per dollar of taker volume plus 2.99 bps in fees on all volume. Liquidations paid roughly 20 times the normal half-spread. [full text] — [AFT 2026](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.36/LIPIcs.AFT.2026.36.pdf)
- For US stocks, 85,000 simultaneous market orders across six accounts at five brokers cost 0.07% to 0.46% round trip, excluding commissions. The broker mattered more than payment for order flow. [abstract] — [Schwarz et al., Journal of Finance 2025](https://ideas.repec.org/a/bla/jfinan/v80y2025i5p2507-2541.html)

**Maker fills and adverse selection**
- A live test placed 232,897 minimum-size orders at the best bid or ask on the Binance BTC perpetual. Fill probability and subsequent return were negatively related: orders that fill easily are the ones that lose. [full text] — [Albers et al., arXiv 2502.18625](https://arxiv.org/pdf/2502.18625v2)
- Expected return was about −0.8 bps, measured five seconds after each order filled or was cancelled, or −0.3 bps after the 0.5 bp rebate available only at the best fee tier. One-second post-fill averages were negative in every queue-size and queue-position group reported in its Table 1. [full text] — [Albers et al.](https://arxiv.org/pdf/2502.18625v2)
- Fill probability ranged from about 30% to over 90% depending on queue sizes, with queue position unknown to most traders. [full text] — [Albers et al.](https://arxiv.org/pdf/2502.18625v2)
- If the next price move goes against a resting order at the front of the book, it always fills. If price moves in its favour first, it may never fill. [full text] — [Albers et al.](https://arxiv.org/pdf/2502.18625v2)

**Funding on perpetuals**
- Crypto carry averaged above 10% a year, far above other asset classes. [abstract] — [BIS Working Paper 1087](https://www.bis.org/publ/work1087.htm)
- On 1 January 2027 the open-interest-weighted BTC funding rate was 0.0029% per 8 hours, about 3.2% a year. [full text, live snapshot] — [DeFi Rate](https://defirate.com/perps/bitcoin/sources/)
- Funding is negligible over hours and matters as a carrying cost on positions held longer. [full text] — [AFT 2026](https://drops.dagstuhl.de/storage/00lipics/lipics-vol395-aft2026/LIPIcs.AFT.2026.36/LIPIcs.AFT.2026.36.pdf)

**Survivorship and look-ahead in the universe**
- Crypto survivorship bias is estimated at 0.93% a year for value-weighted portfolios and **62.19% a year for equal-weighted** ones (3,904 coins, 2014 to 2021). Unrefereed working paper. [abstract] — [Ammann, Burdorf, Liebi, Stöckl](https://diffform.netlify.app/publication/2022_liebi_survivorship)
- Testing on today's index members instead of the members at the time inflated returns by up to 8% a year for S&P 500 stocks. [full text] — [Daniel, Sornette, Wohrmann](https://arxiv.org/pdf/0810.1922)
- In their 2001 to 2006 example, buying the end-of-period members returned 6.4% a year with Sharpe 0.4. Buying the start-of-period members returned 2.3% with Sharpe 0.1. [full text] — [same paper](https://arxiv.org/pdf/0810.1922)

### Inferences

**Cost drag by trading frequency [computed].** Annual cost as a percentage of equity, assuming each round trip trades 100% of equity:

| Route | Round-trip cost | 12 a year | 50 | 250 | 1,000 |
|---|---|---|---|---|---|
| BTC perp, taker both sides plus 1 bp slippage each way | 12 bps | 1.4% | 6% | 30% | 120% |
| BTC perp, maker both sides plus 1 bp adverse selection each way | 6 bps | 0.7% | 3% | 15% | 60% |
| US stock, best broker account in the study | 7 bps | 0.8% | 3.5% | 17.5% | 70% |
| US stock, worst broker account in the study | 46 bps | 5.5% | 23% | 115% | 460% |

- At 20% volatility, 250 taker round trips a year costs 1.5 of Sharpe. Almost no real strategy survives that. This is the main reason 15-minute taker strategies look good before fees and fail after them.
- Maker orders are still cheaper per fill for a regular user: about 2 bps fee plus about 1 bp adverse drift, against 5 bps fee plus half the spread. The hidden cost is the good trades that never fill.
- Suggested slippage assumptions for $1k to $50k orders, per side and on top of fees:

| Asset | Base case | Stress case |
|---|---|---|
| BTC on a top venue | 1 bp | 5 bps |
| ETH on a top venue | 2 bps | 8 bps |
| US large caps and ETFs | 2 to 5 bps | 10 bps or more |

  These are deliberately conservative judgement values, not published figures. Replace them with your own measured fills.
- At the common 0.01% per 8 hours rate, a long perpetual pays about 11% a year [computed]. Apply actual historical funding at each timestamp, with the correct sign, to every held position.

### Gaps
- I found no published slippage figures specifically for ETH or for single large-cap stocks at $1k to $50k.
- The US broker study covers a sample of stocks. Costs for the most liquid ETFs are probably lower than its range, but I did not find a number.
- I could not verify the BitMEX report saying BTC funding was positive over 92% of Q3 2025. The site has closed.

## 8. What concrete validation and risk protocol should be applied before risking money?

### Takeaway
Log every trial, make the backtest honest about costs and universe, then demand passes on DSR, PBO, SPA and one untouched hold-out. Haircut the survivor by at least half, size it at 10% to 15% volatility, and go live small to measure execution rather than profit.

### Cited Findings
The thresholds below rest on these sources:
- DSR needs the number of trials, the variance across them, sample length, skew and kurtosis. Not disclosing trials makes a backtest impossible to judge. — [Bailey, López de Prado 2014](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf)
- Reject when PBO exceeds 0.05 (customary test level). — [Bailey et al., PBO](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf)
- Require t above 3.0 for new signals. — [Harvey, Liu, Zhu](https://people.duke.edu/~charvey/Research/Published_Papers/P118_and_the_cross.PDF)
- Median 73% Sharpe loss from backtest to live. — [Suhonen et al. summary](https://alphaarchitect.com/beware-of-backtest-overfitting/)
- Timing, coverage and accounting errors can create a Sharpe of 2 from nothing. — [Pang, Wang 2026](https://arxiv.org/pdf/2611.01951)

### Inferences
This protocol is my synthesis. The numbers marked "judgement" are engineering choices, not published thresholds.

**Gate 1: Record the search**
- Write the hypothesis and its economic reason before running anything.
- Store every configuration's full net return series automatically, including abandoned ones. This gives N, V[SR_n], and the matrix PBO needs.
- Cap the trial budget in advance using MinBTL. With 5 years of data, that is 45 independent trials.

**Gate 2: Make the backtest honest**
- Signals use only data available before the fill. Fill at the next bar's open or later, never the same bar's close.
- Use a point-in-time universe that includes delisted coins and removed index members.
- Charge actual fee tier, spread, slippage, funding at each timestamp, and borrow cost on shorts.
- Limit orders fill only when price trades **through** the level, not when it touches.
- Re-run at 2 times costs and with a one-bar delay. Reject if the net Sharpe turns negative in either (judgement).

**Gate 3: Statistical tests, on net returns**

| Test | Pass level |
|---|---|
| t-statistic of net mean return | At least 3.0 |
| DSR, using implied independent trials | At least 0.95 |
| PBO over all configurations | At most 0.05. Between 0.05 and 0.2, treat as unproven (judgement) |
| Hansen SPA against the right benchmark | p below 0.05 |
| MinTRL | Shorter than the sample |

- These gates also reject some real edges. In one simulated test, a genuine edge with t = 4.4 hidden among 49 noise strategies still scored a PBO of 0.095 [computed]. Failing means "unproven", not "worthless".
- The benchmark matters. For long-biased crypto, compare with volatility-matched buy-and-hold, not with zero.

**Gate 4: Fragility checks (judgement)**
- Neighbouring parameters must stay profitable. A lone peak is overfitting.
- Drop each asset, each year and the best 1% of trades in turn. Reject if any single removal erases the edge.
- Require both halves of the sample to be positive.

**Gate 5: One untouched hold-out**
- Reserve the last 20% to 30% of history and open it once. If you change anything afterwards, it becomes training data and the trial count goes up.
- A short hold-out can only catch disasters. One year gives a Sharpe uncertainty of about ±2.

**Gate 6: Haircut, then decide**
- Expected live Sharpe = 0.3 to 0.5 × backtest net Sharpe. Deploy only if the haircut figure still beats the alternative after tax and effort.
- Worked example: a net backtest Sharpe of 1.5 becomes 0.45 to 0.75. At 10% volatility that is 4.5% to 7.5% over cash, with a median worst drawdown of about 15% to 17% over 5 years.

**Gate 7: Position sizing**
- Target 10% to 15% portfolio volatility using a 20 to 60 day volatility estimate, with a hard leverage cap (judgement).
- Never exceed a quarter of Kelly on the haircut Sharpe.
- Weight strategies by equal volatility. Do not weight by backtest Sharpe, which barely predicts anything.
- Ignore small rebalances to save fees.

**Gate 8: Go live in stages**
1. Paper trade for 1 to 3 months to find bugs. Do not use the profit to judge the edge.
2. Trade real money at about 10% of intended size for at least 100 fills. Compare actual with modelled fill price on each one.
3. Scale up only if average slippage is within the stress assumption and live signals match a same-day backtest re-run exactly.

**Gate 9: Stop rules fixed before launch**
- Halt and investigate at once on any live-versus-backtest mismatch in positions or costs. That is a bug, not bad luck.
- Cut size by half at the 95th percentile drawdown for the haircut Sharpe, and stop for review at 1.3 times that level (judgement). At 10% volatility and Sharpe 0.5, the first level is 30% over 5 years.
- If 30% is not tolerable, lower the volatility target. Do not tighten the stop.
- Do not retire a strategy for one losing year alone. The chance of a losing year is 31% at a true Sharpe of 0.5 and 16% at 1.0 [computed].

**How to read a good-looking backtest**

| Net backtest Sharpe | Most likely explanation |
|---|---|
| Below 0.5 | Cannot be proven with available data. Useful only inside a diversified mix |
| 0.5 to 1.0 | Plausible. Needs long history and very few trials |
| 1.0 to 2.0 | Possible. Check trial count and costs first |
| Above 2.0 at 15-minute to daily horizons | Assume look-ahead, survivorship or missing costs until disproved |

### Gaps
- No source validates this protocol as a whole. Individual tests are published, but I found no study showing that strategies passing DSR plus PBO plus SPA go on to perform better live.
- I did not research purged or embargoed cross-validation for machine-learning labels, which matters if the team's models use overlapping labels.
- Taxes are not covered. They can be material for short-term trading and differ by country.
