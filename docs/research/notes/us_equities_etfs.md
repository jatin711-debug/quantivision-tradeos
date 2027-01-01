# US large-cap equities and liquid ETFs: systematic strategies a small commission-free account could run

Research date: 1 January 2027. Setting: $10k to $250k retail account, free data, holding periods from 15 minutes to a few months.

**How to read the labels**
- **[IS]** in-sample (the data the authors designed the rule on). **[OOS]** data after the original sample or after publication. **[NET]** / **[GROSS]** of trading costs.
- **[VENDOR]** the source sells something related (trading education, software, signals, funds). **[BLOG/REPO]** unreviewed individual work, not audited by me.
- **[OWN CALC]** computed by me for these notes from free data, not a published result. Rules were taken unchanged from the publications. ETF data: Yahoo daily prices to 31 Dec 2026, dividend-adjusted ([Yahoo chart API, SPY](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=0&period2=1798761600&interval=1d)). Factor data: [Ken French library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) to Oct 2026. Conventions: signal and fill at the same close unless stated, 1 bp cost per side, idle cash earns the 13-week T-bill rate (^IRX), Sharpe is excess of T-bills. These should be independently re-run before anyone relies on them.
- **Noise warning:** the standard error of an annualised Sharpe ratio is roughly 1/sqrt(years), so about 0.45 over 2022-2026. Almost no difference between two strategies over five years is statistically meaningful.

## 1. Intraday strategies: opening range breakout, noise area, last half-hour, overnight vs intraday

### Takeaway
Every published intraday edge checked here either disappeared after publication or is smaller than realistic costs, and none has beaten holding SPY on risk-adjusted return since publication. The SPY "noise area" strategy is the best documented: two independent replications I read reproduced its results through 2024, and both show losses in 2025 and 2026.

### Cited Findings

**A. "Noise area" intraday momentum on SPY (Zarattini, Aziz & Barbon, "Beat the Market")**

Exact rules ([paper, Feb 2025 version](https://alexandria.unisg.ch/server/api/core/bitstreams/a99aba00-f967-49b3-aceb-f544dc386e0b/content)) [VENDOR: authors run a trading-education business and a research firm]:
1. For each minute of day HH:MM, sigma = average over the prior 14 days of |Close(HH:MM)/Open(9:30) - 1|.
2. Upper band = max(today's open, yesterday's close) x (1 + sigma). Lower band = min(today's open, yesterday's close) x (1 - sigma).
3. Check only at HH:00 and HH:30 (first check 10:00). Price above the upper band: long. Price below the lower band: short.
4. Trailing stop, also checked only at the half-hour marks: long stop = max(upper band, session VWAP); short stop = min(lower band, session VWAP). Flat at 16:00.
5. Size: shares = equity x min(4, 2% / sigma_SPY) / open, where sigma_SPY is the 14-day standard deviation of daily returns. Leverage cap 4x.
- An equivalent coding: at each half-hour mark be long if price > max(upper band, VWAP), short if price < min(lower band, VWAP), otherwise flat — [Paz Serpa replication](https://github.com/PazSheimy/spy-intraday-momentum-oos)

Reported numbers, May 2007 to Apr 2024 [IS] [NET of $0.0035/share commission and $0.001/share slippage] — [paper](https://alexandria.unisg.ch/server/api/core/bitstreams/a99aba00-f967-49b3-aceb-f544dc386e0b/content):

| Version | Ann. return | Vol | Sharpe | Max DD | Trades |
|---|---|---|---|---|---|
| Stop at opposite band, 100% size | 6.2% | 10.9% | 0.61 | 21% | 5,494 |
| Stop at band/VWAP, 100% size | 9.7% | 7.7% | 1.24 | 12% | 7,668 |
| Stop at band/VWAP, vol-sized up to 4x | 19.6% | 14.3% | 1.33 | 25% | 7,668 |
| SPY buy and hold | 7.2% | 20.2% | 0.45 | 56% | - |

- The first design was mediocre (Sharpe 0.61); the exit and the sizing were then improved on the same data. With an academic market-impact model the authors report the Sharpe falls from 1.33 to 1.17 — [paper, section 3 and FAQ Q15](https://alexandria.unisg.ch/server/api/core/bitstreams/a99aba00-f967-49b3-aceb-f544dc386e0b/content)
- Sharpe rises with VIX in the authors' test (about 1.5 unconditionally, 3.5 when VIX > 40) — [paper, section 4.1](https://alexandria.unisg.ch/server/api/core/bitstreams/a99aba00-f967-49b3-aceb-f544dc386e0b/content)

Independent out-of-sample tests:
- **Paz Serpa (2026)** [OOS] [NET, same costs], IQFeed 1-minute data. In-sample replication 2015 to Apr 2024: 19.8% a year, Sharpe 1.34. Out of sample May 2024 to Mar 2026 (480 days): 4.8% a year, Sharpe 0.39, max DD 18.5%, total +9.4% versus SPY +29.5% (SPY Sharpe 0.91). OOS mean return t = 0.54 — [repo and paper](https://github.com/PazSheimy/spy-intraday-momentum-oos) [BLOG/REPO]
  - By year: 2015 +21.0%, 2016 -13.4%, 2017 -8.8%, 2018 +60.5%, 2019 +8.4%, 2020 +26.2%, 2021 +32.8%, 2022 +23.7%, 2023 +37.8%, 2024 +30.1%, 2025 -2.7%, 2026 Q1 -3.1% — [same paper, Table 3](https://github.com/PazSheimy/spy-intraday-momentum-oos)
  - Caution: the paper claims the Sharpe decline is significant at z = 17. With under two years of data that standard error cannot be right. Its own Welch test on mean returns (p = 0.255) is the credible one: the decline is suggestive, not proven.
- **Brusco (Jul 2026)** [NET of commission, zero slippage baseline], using **Alpaca's free IEX feed** for SPY plus IB data for ES futures. Jul 2020 to Jul 2026: CAGR 15.9%, vol 14.3%, Sharpe 1.11, beta -0.06, 1,379 trades, 41% winners, +2.58 bp per trade. By year: 2021 +30.6%, 2022 +25.8% (SPY -19.5%), 2023 +29.3%, 2024 +24.8%, **2025 -4.9%, 2026 to July -12.9%** — [validation report](https://github.com/giovannibrusco/zarattini-2024-momentum-spy/blob/main/reports/validation.md) [BLOG/REPO]
  - ES and SPY versions correlate 0.97 and failed together, which rules out the free data feed as the cause. IEX-only VWAP was immaterial. Sharpe with $0.005/share slippage 1.02, with $0.010/share 0.94 — [repo](https://github.com/giovannibrusco/zarattini-2024-momentum-spy)
  - A 27-variant parameter grid found nothing better than the original settings. Quarterly re-optimisation cut the Sharpe from 0.92 to 0.57. The author's verdict: "not allocable today" — [conclusions](https://github.com/giovannibrusco/zarattini-2024-momentum-spy/blob/main/docs/CONCLUSIONS.md)
- A follow-up by Maróy claims Sharpe above 3 and returns above 50% by optimising parameters and exits; I saw only an abstract posted on the authors' affiliated trading forum — [Bear Bull Traders forum](https://forums.bearbulltraders.com/topic/4002-improvements-to-intraday-momentum-strategies-using-parameter-optimization-and-different-exit-strategies/) [IS] [VENDOR]. Brusco's pre-committed grid did not reproduce it — [repo](https://github.com/giovannibrusco/zarattini-2024-momentum-spy)
- Mildly contrary: a Korean software firm reports a noise-breakout day leg plus a trend-filtered overnight leg on Nasdaq futures at 14.7% CAGR, -17% DD unlevered, Dec 2011 to Nov 2026, with a positive 2025 and 2026. The parameters are not disclosed, so it cannot be checked — [AlgoLab](https://algolab.co.kr/backtest-nasdaq-futures-day-night) [VENDOR]

**B. 5-minute opening range breakout (ORB)**

"Stocks in play" version (Zarattini, Barbon & Aziz 2024), exact rules — [paper](https://www.alexandria.unisg.ch/server/api/core/bitstreams/3c2989c4-688d-4d78-8a71-f02690990d51/content) [VENDOR]:
1. Universe: about 7,000 US stocks, open above $5, 14-day average volume at least 1M shares, 14-day ATR above $0.50.
2. Relative volume = volume in the first 5 minutes / its 14-day average for the same window. Keep those at 100% or more and trade the top 20.
3. First 5-minute bar up: buy-stop at its high only. Bar down: sell-stop at its low only. No trade on a doji.
4. Stop loss at 10% of the 14-day ATR from entry. Otherwise exit at 16:00. Risk 1% per position, 4x leverage cap.
- 2016 to 2023 [IS], [NET of $0.0035/share commission but **no spread and no slippage**]: 41.6% a year, Sharpe 2.81, max DD 12%, versus S&P 500 Sharpe 0.78. Without the relative-volume filter: 3.2% a year, Sharpe 0.48 — [paper, Tables 1-2](https://www.alexandria.unisg.ch/server/api/core/bitstreams/3c2989c4-688d-4d78-8a71-f02690990d51/content)
- Fragile to the window: 15-minute Sharpe 1.43, 30-minute 0.21, 60-minute 0.40. The authors say the reason is "unclear" — [paper, Table 3](https://www.alexandria.unisg.ch/server/api/core/bitstreams/3c2989c4-688d-4d78-8a71-f02690990d51/content)
- QuantConnect recreated it with Sharpe 2.4, but only for 2016, inside the original sample — [QuantConnect](https://www.quantconnect.com/research/18444/opening-range-breakout-for-stocks-in-play/p1) [VENDOR]
- User reports in that thread: a market-impact slippage model has "quite a savage effect"; backtest and live stock selection overlap only about half; one user using Alpaca data got a far worse Sharpe for 2023-2025 — [QuantConnect forum](https://www.quantconnect.com/forum/discussion/18444/Opening+Range+Breakout+for+Stocks+in+Play/p3/comment-50591) (anecdotes)

Single-index version (QQQ/NQ: direction of the first 5-minute candle, enter at the next bar, stop at the other side of the candle, target 10R or the close):
- Five-index replication, Jan 2015 to Jun 2026: gross +0.131 R per trade on NQ, matching the paper's +0.13 R. Net of spread and slippage +0.002 R on NQ, and four of five markets negative. 2021-2026 is +0.06 R on NQ at best — [Krueger, MQL5 blog](https://www.mql5.com/en/blogs/post/776235) [BLOG/REPO; the author lists trading software on the same site]
- Pre-registered Nasdaq futures test with real simulated orders: 2020 to Nov 2026 Sharpe 0.63, but the untouched 2015-2019 sample gave -4.0% a year, Sharpe -0.33. Ten trades produced 66% of the profit. Slippage was 0.16 R per trade with minute bars against 0.04 R with second bars — [Marx, QuantConnect forum](https://www.quantconnect.com/forum/discussion/21814/opening-range-breakout-on-nasdaq-100-futures-pre-registered-replicated-with-real-orders-failed-out-of-sample/) [BLOG/REPO]
- Nasdaq-100, 2010 to Nov 2026 [NET]: 6.8% CAGR, -64.1% DD versus 17.5% for holding. Only the paper's own window beat holding. After publication (Mar 2023 to Nov 2026): CAGR 16.1%, Sharpe 0.78, versus 25.4% and 1.21 for holding — [AlgoLab](https://algolab.co.kr/blog/nasdaq-orb-opening-range-breakout-backtest-2026) [VENDOR]
- 14 families of price/volume intraday signals on Nasdaq micro futures, 947 days, walk-forward, net of costs: none passed all five preset criteria. The ORB long had net t = 0.88 — [Mesfin, arXiv 2605.04004](https://arxiv.org/pdf/2605.04004) (independent, not peer reviewed)

**C. Last half-hour momentum (Gao, Han, Li & Zhou, JFE 2018)**

- Rule: sign of the return from the previous close to 10:00 sets a long or short SPY position from 15:30 to 16:00. Sample 1 Feb 1993 to 31 Dec 2013 — [2014 working paper](https://www.smallake.kr/wp-content/uploads/2015/01/SSRN-id2440866.pdf)
- Working-paper numbers [IS] [GROSS]: 6.85% a year, Sharpe 1.08, versus Sharpe 0.29 for holding. The authors put costs at under 3.78% a year, leaving about 3.07% — [same](https://www.smallake.kr/wp-content/uploads/2015/01/SSRN-id2440866.pdf) (I read the 2014 draft, not the final JFE text)
- Extension to 60+ futures, 1974 to May 2020: a rule using the return to 30 minutes before the close earned 6.86% a year, Sharpe 1.73, in equity index futures [GROSS]. The authors state they "do not consider transaction costs" and it "might not be exploitable to many investors" — [Baltussen, Da, Lammers & Martens, JFE 2021](https://www3.nd.edu/~zda/intramom.pdf)
- Rosa found predictability declined after 2013 — cited in [Beat the Market, introduction](https://alexandria.unisg.ch/server/api/core/bitstreams/a99aba00-f967-49b3-aceb-f544dc386e0b/content) (secondary; I did not read Rosa)
- **Failed replication** [OOS], SPY/QQQ/IWM/DIA to 2026: net of 2 bp round trip, -2.30 bp per day, t = -5.17, negative in all four ETFs. Only IWM had a gross edge before 2018 (+1.40 bp/day), falling to +0.08 bp after — [Dead Signals Lab](https://deadsignalslab.substack.com/p/replication-intraday-momentum-eight) [BLOG/REPO]. It misstates the original sample as about 2004-2013; the paper's is 1993-2013.
- **Failed replication** [OOS], Alpaca consolidated minute data, test Jan 2023 to Nov 2026: gross per trade SPY +0.12 bp, QQQ -0.45 bp, GLD +1.29 bp, TLT +1.06 bp. All net negative at 1 bp per side. In the same project 0 of 56 intraday strategies were significantly profitable net; median break-even cost was 0.35 bp per side — [joangordo repo, Dec 2026](https://github.com/joangordo/intraday-signals-after-costs) [BLOG/REPO]

**D. Overnight versus intraday**

- The New York Fed authors who documented the 2-3 a.m. "overnight drift" in S&P futures (about 3.7% a year, 1998-2020) report it averaged **close to zero from Jan 2021 to Dec 2025**. Two ETFs built on overnight returns, NSPY and NIWM, launched June 2022 and closed fourteen months later — [Liberty Street Economics, Jul 2026](https://libertystreeteconomics.newyorkfed.org/2026/07/the-disappearing-overnight-drift/)
- The wider close-to-open premium persists gross. SPY average overnight versus intraday return, bp per day: 1993-2006 5.10 vs -0.46; 2007-2020 3.22 vs 1.13; 2021-2026 3.55 vs 1.95 [OWN CALC] [GROSS] — [Yahoo data](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=0&period2=1798761600&interval=1d)
- Holding SPY only overnight, 2022-2026 [OWN CALC]: gross 7.1% a year, Sharpe 0.34; at 1 bp round trip 4.5%, Sharpe 0.10; at 2 bp 1.9%, Sharpe -0.14. SPY itself: 10.3%, Sharpe 0.42 — [Yahoo data](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=0&period2=1798761600&interval=1d)
- 2026 was a good overnight year (+14.2% against a 7.92% SPY price gain), but a 2.5 bp round trip cuts it to about 7.3% before tax — [24/7 Wall St citing Bespoke, Dec 2026](https://247wallst.com/investing/etf/2026/12/28/this-strategy-beat-the-market-by-almost-2-to-1-in-2026-heres-why-you-shouldnt-use-it/)
- SPY and sector ETFs, 1999-2025, 240 strategy-ETF pairs of day/night rules: 42 profitable at zero cost, 13 at 1 bp per trade, 7 at 2 bp. Buy and hold beat all of them at 2 bp — [Risks (MDPI), 2026](https://www.mdpi.com/2227-9091/14/4/84/htm)

**E. End-of-day reversal in individual stocks (newer)**
- Stocks that fell earlier in the day outperform those that rose during the last 30 minutes: 3.55 bp a day value-weighted, about 8.9% a year [GROSS] — [Baltussen, Da & Soebhag, Sept 2026 draft](https://www3.nd.edu/~zda/EOD.pdf). It needs a full long-short turnover every day, so spreads of 1 to 3 bp per name (section 6) would take most of it.

### Inferences
- The intraday edges were a few basis points per trade. Alpaca's SPY costs are now well under 1 bp (section 6), so costs are no longer the main obstacle for SPY. The gross edge itself has gone: last half-hour gross is about +0.1 bp, and noise area was negative in 2025 and 2026.
- The noise area strategy did best in volatile years (2018, 2020, 2022) and lost in some calm ones (2016, 2017), though it also gained in 2021 and 2023. It behaves partly like long volatility. It is worth paper trading with frozen rules, not funding.
- ORB on stocks in play has the highest claimed Sharpe and the weakest support. Entry is by stop order in volatile names in the first minutes, which is where slippage is worst, and slippage was not modelled.

### Gaps
- No clean post-2023 test of "stocks in play" ORB with realistic stop fills was found. This is the most useful original test the team could run.
- Live selection for ORB needs consolidated 9:30-9:35 volume. The free live feed (IEX only) cannot supply it (section 6).
- All the replications above are by individuals or small vendors. None is peer reviewed.

## 2. Daily to monthly strategies: trend, momentum, mean reversion, earnings drift, seasonality

### Takeaway
Two things hold up: short-term mean reversion on index ETFs (RSI-2), still positive in 2022-2026 but too small to beat SPY on return, and trend following, which cuts drawdowns rather than raising returns. Large-cap momentum, plain reversal, earnings drift and turn of month show no reliable edge in recent data.

### Cited Findings

**A. Moving-average timing (Faber)**
- Rule: at month end hold the asset if its price is above its 10-month simple moving average, otherwise T-bills. Applied separately to five equal sleeves (US stocks, foreign stocks, bonds, commodities, real estate). Trades at the month-end close on total return series — [Faber 2013 update](https://mebfaber.com/wp-content/uploads/2016/05/SSRN-id962461.pdf) [VENDOR: fund manager]
- S&P 500 1901-2012 [GROSS of costs and tax]: 10.18% versus 9.32%; 1930s drawdown 42.24% versus 83.66% — [Faber](https://mebfaber.com/wp-content/uploads/2016/05/SSRN-id962461.pdf)
- Five-asset version 2006-2012 [OOS per the author] [GROSS]: 6.01% a year, vol 7.27%, Sharpe 0.61, max DD 9.42%, against buy and hold 3.94%, 14.96%, 0.16, 46.00% — [Faber, Figure 16](https://mebfaber.com/wp-content/uploads/2016/05/SSRN-id962461.pdf)
- Faber later acknowledged it then trailed stocks in six of the following eight years — [etf.com, Swedroe](https://www.etf.com/node/93857.md) (search extract only; the page would not load)
- SPY with the 10-month rule [OWN CALC] [NET]: 2007-2026 8.1% a year, Sharpe 0.55, max DD 24%, versus SPY 10.5%, 0.53, 55%. 2015-2026 7.0%, Sharpe 0.43 versus 12.9%, 0.66. **2022-2026 3.8%, Sharpe 0.05 versus 10.3%, 0.42** — [Yahoo data](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=0&period2=1798761600&interval=1d)
- Five-asset version with SPY, EFA, IEF, DBC, VNQ [OWN CALC] [NET]: 2007-2026 5.3% a year, Sharpe 0.49, max DD 15%. 2022-2026 4.5%, Sharpe 0.11, max DD 7% — Yahoo data as above

**B. Dual momentum (Antonacci GEM)**
- Rule: at month end compare 12-month total returns. If SPY beats T-bills, hold the better of SPY and a non-US stock ETF. Otherwise hold US aggregate bonds — [AlgoLab replication](https://algolab.co.kr/blog/dual-momentum-backtest-gem-python-2026)
- Independent replication, Jun 2008 to Aug 2026 [GROSS]: 8.62% a year, Sharpe (zero risk-free) 0.60, max DD -33.72%, versus SPY 11.85%, 0.67, -50.70%, and 60/40 8.66%, 0.75, -32.27%. 2022: -16.9% (SPY -18.2%). 2023: +7.4% (SPY +26.2%) — [AlgoLab](https://algolab.co.kr/blog/dual-momentum-backtest-gem-python-2026) [VENDOR]
- Results swing with arbitrary choices: lookback 3/6/9/12 months gives 10.09/6.53/6.90/8.62%; changing the trade day gives 7.79% to 9.76% — [AlgoLab](https://algolab.co.kr/blog/dual-momentum-backtest-gem-python-2026)
- My replication agrees: 2007-2026 7.5% a year, Sharpe 0.44; 2022-2026 6.0%, Sharpe 0.21 [OWN CALC] [NET] — Yahoo data as above

**C. Industry trend following (Zarattini & Antonacci, "A Century of Profitable Industry Trends")**
- Rule: buy an industry when its close reaches the lower of its 20-day high and a 20-day Keltner upper band (EMA + 2 x 1.4 x average absolute daily change). Trailing stop = the higher of the 40-day low and the 40-day Keltner lower band, never lowered. Long only, inverse 14-day volatility weights, daily rebalance, gross exposure up to 200%, idle cash in T-bills — [AlgoLab with code](https://algolab.co.kr/blog/trend-following-industry-etf-century-backtest-2026); rule equations in the [Columbia student review, arXiv 2412.14361](https://arxiv.org/html/2412.14361v1)
- Claimed 1926-2024 [IS]: 18.2% a year, Sharpe 1.39 versus 9.7% and 0.63 for the market — [arXiv 2412.14361](https://arxiv.org/html/2412.14361v1)
- Independent replication matches (18.28%) but finds the 1.39 Sharpe does not subtract the risk-free rate; subtracting it gives 1.15. By decade the annual gain over the market shrinks: 1986-95 21.4% vs 14.0%, 2006-15 8.7% vs 7.6%, **2016-25 8.8% vs 14.9%** — [AlgoLab, Dec 2026](https://algolab.co.kr/blog/trend-following-industry-etf-century-backtest-2026) [VENDOR]
- With 31 real sector ETFs, Jan 2005 to Oct 2026: 7.69% gross, **5.73% net** at 7 bp per side with next-day fills, max DD 23%, versus SPY 10.77%, 55%. Daily rebalancing turns the account over about 23 times a year — [AlgoLab](https://algolab.co.kr/blog/trend-following-industry-etf-century-backtest-2026)
- The Columbia students' attempts to improve it "reveal persistent challenges" in modern markets — [arXiv 2412.14361](https://arxiv.org/html/2412.14361v1)

**D. Multi-asset time-series momentum**
- Moskowitz, Ooi & Pedersen (JFE 2012): 58 futures, 12-month lookback, one-month hold, volatility-scaled, long-short. Diversified Sharpe above 1, about 2.5 times the equity market's — [paper](http://docs.lhpedersen.com/TimeSeriesMomentum.pdf) [GROSS]
- Hurst, Ooi & Pedersen: 67 markets, equal mix of 1, 3 and 12-month signals, 10% vol target, 1880-2016. Net of simulated costs and a 2/20 fee: 7.3% a year excess, Sharpe 0.76. By recent period: 1990s 0.98, 2000s 0.61, **2010-2016 0.41** — [JPM 2017, Exhibit 1](https://fairmodel.econ.yale.edu/ec439/hurst.pdf) [VENDOR: AQR]
- Contrary: Huang, Li, Wang & Zhou (JFE 2020) find little evidence of time-series momentum asset by asset, in or out of sample — [WashU listing](https://profiles.wustl.edu/en/publications/time-series-momentum-is-it-there/) (summary only)
- Live: SG Trend Index +20.9% in 2008 and +27.4% in 2022, then -20.4% from May 2024 to May 2025, its second-largest drawdown since 2000 — [Cambridge Associates](https://www.cambridgeassociates.com/en-eu/insight/does-trend-followings-recent-struggle-signal-that-the-strategy-is-structurally-broken/)
- Real tactical-allocation funds: about 5.0% a year over 20 years versus 7.8% for 60/40, with slightly more risk — [Morningstar](https://www.morningstar.com/funds/why-tactical-allocation-funds-failedagain)

**E. RSI-2 mean reversion on index ETFs (Connors)**
- Rule: buy at the close when 2-day Wilder RSI is below 10 and price is above its 200-day average. Sell at the first close above the 5-day average. Long only, no stop.
- S&P 500, Jan 1990 to 21 Dec 2026 [GROSS, price only]: 312 trades, 75% winners, +0.53% average trade, in the market 12% of days, 4.5% a year, max DD 15%, versus 8.5% and 57% for holding. Win rate by decade 78%, 75%, 68%, 77%. Worst trade -10.1% (Aug 2011). Shorting overbought readings did nothing — [ChartingLens, Dec 2026](https://chartinglens.com/blog/mean-reversion-trading-strategy) [VENDOR]
- My replication, average trade excluding cash interest [OWN CALC] [GROSS] — Yahoo data as above:

| ETF | Fill | 1994-2008 | 2009-2021 | 2022-2026 |
|---|---|---|---|---|
| SPY | signal close | 85 bp, t 6.2, n 109 | 45 bp, t 2.7, n 105 | 63 bp, t 3.4, n 47 |
| SPY | next open | 76 bp, t 4.8 | 46 bp, t 2.7 | 37 bp, t 1.95 |
| QQQ | signal close | 69 bp, t 2.1 | 48 bp, t 2.9 | 72 bp, t 3.0 |
| QQQ | next open | 63 bp, t 2.1 | 45 bp, t 2.9 | 52 bp, t 1.8 |
| IWM | signal close | 66 bp, t 2.9 | 25 bp, t 1.0 | 69 bp, t 2.7 |
| IWM | next open | 65 bp, t 2.9 | 36 bp, t 1.4 | 91 bp, t 2.9 |

- As a portfolio with idle cash in T-bills, SPY only, 1 bp per side [OWN CALC] [NET]: 2009-2026 (after Connors' publication) 5.3% a year, vol 6.7%, Sharpe 0.60, max DD 14.7%, versus SPY 14.3%, 17.8%, **0.76**, 33.7%. Beta to SPY 0.14; **alpha 2.1% a year, t = 1.47, which is not significant**. At 5 bp per side the Sharpe is 0.50 — Yahoo data as above
- Fill timing matters. SPY 2026 summed trade returns: +8.5% filled at the signal close, +1.4% filled at the next open [OWN CALC]
- I found no peer-reviewed study of RSI-2.

**F. Short-term reversal across large stocks**
- Residual reversal (rank on last month's return after removing Fama-French factor exposure, scaled by residual volatility; long losers, short winners; monthly), 1990-2008 [IS], net of estimated costs: 500 largest stocks 0.67% a month (t 2.77), 100 largest 0.81% (t 3.03). Plain reversal is insignificant: 0.15% and 0.29% — [Blitz, Huij, Lansdorp & Verbeek, Table 3](https://www.efmaefm.org/0EFMSYMPOSIUM/2012/papers/017_update.pdf) [VENDOR: Robeco]
- Turnover is about 165% a month and break-even cost 48 to 50 bp round trip — [same](https://www.efmaefm.org/0EFMSYMPOSIUM/2012/papers/017_update.pdf)
- Plain one-month reversal in big stocks (losers minus winners) [OWN CALC] [GROSS]: 1964-2005 +43 bp a month (t 2.7); **2006-Oct 2026 -16 bp (t -0.6); 2022-Oct 2026 -47 bp** — [French library, size and prior 1-month portfolios](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)

**G. Cross-sectional and residual momentum in large caps**
- Big-stock winners minus losers (12-2 month momentum) [OWN CALC] [GROSS]: 1964-2005 +53 bp a month (t 2.6); **2006-Oct 2026 +3 bp (t 0.1); 2022-Oct 2026 -3 bp**. Big winners minus the market: +31 bp, then 0 bp, then +8 bp — [French library, size and momentum portfolios](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)
- Residual momentum in the largest 10% of stocks [IS] [GROSS]: Sharpe 0.60 versus 0.36 for ordinary momentum. The source applies no costs — [Quantpedia summary](https://quantpedia.com/strategies/residual-momentum-factor) [VENDOR]. I found no post-2017 test.

**H. Low volatility and quality**
- Live ETFs are in the section 4 table. In the top 90% of market cap after 2005, profitability is the only anomaly group with a healthy median return, 24 bp a month long-short [GROSS] — [Chen & Welch, 2026](https://arxiv.org/pdf/2607.06502)
- Big high-profitability stocks minus the market [OWN CALC] [GROSS]: 2006-Oct 2026 +13 bp a month (t 2.1); 2022-Oct 2026 +6 bp (t 0.4) — [French library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)
- Largest-quintile low-variance stocks minus the market [OWN CALC] [GROSS]: 2006-Oct 2026 -15 bp a month; 2022-Oct 2026 -66 bp — [French library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)

**I. Post-earnings drift**
- "For large stocks, PEAD have been non-existent since 2006" — [Martineau, Critical Finance Review 2022](https://cfr.ivo-welch.info/published/papers/martineau2021rest.pdf)
- Two 2025 papers claimed a revival. Subrahmanyam's re-test (Feb 2001 to Dec 2024) gives t = 2.18 with all stocks but 1.43 once microcaps are removed — [UCLA Anderson Review](https://anderson-review.ucla.edu/is-post-earnings-announcement-drift-a-thing-again)

**J. Turn of month**
- Rule: hold SPY from one day before month end to the close of the third trading day — [Quantpedia](https://quantpedia.com/strategies/turn-of-the-month-in-equity-indexes) [VENDOR]
- SPY average daily return in the window versus other days [OWN CALC] [GROSS]: 1993-2006 11.0 vs 3.1 bp (t 1.7); 2007-2020 5.9 vs 4.1 bp (t 0.35); **2021-2026 5.8 vs 5.4 bp (t 0.06)**. The effect has vanished in SPY — Yahoo data as above
- A 2024 Journal of Wealth Management study by Patel concludes calendar anomalies do not exist in US and world indices — [IBKR Campus summary](https://www.interactivebrokers.com/campus/?p=215753) (search extract only)
- Contrary: a Norwegian thesis on individual stocks, 1986-2021, finds the effect persists — [summary](https://harbourfrontquant.substack.com/p/do-calendar-anomalies-still-work)

### Inferences
- RSI-2 is the only simple rule here whose per-trade edge stayed positive in all three ETFs in all three periods, including 14-plus years after publication. The three ETFs are highly correlated, so this is closer to one confirmation than three.
- RSI-2 is a part-time long position taken after dips. It should be judged as an overlay or a cash-substitute sleeve, not a replacement for SPY.
- Trend rules were sold on 2008. Since 2015 they have mostly cost return, and whipsaws in 2022 and 2026 hurt.

### Gaps
- Connors' original book was not read; the rule is as restated by secondary sources.
- No net-of-cost, post-2008 test of residual reversal in large caps was found. It is testable but needs point-in-time index membership to avoid survivorship bias, which Yahoo does not provide.
- I did not obtain the full Zarattini & Antonacci paper, only the authors' summary and two replications.

## 3. Which anomalies survive in liquid large caps?

### Takeaway
Almost none. After 2005, in the top 90% of market value, the median published anomaly earned about 7 bp a month before costs, and the best ones are statistically indistinguishable from luck.

### Cited Findings
- **McLean & Pontiff (JF 2016)**, 97 predictors: returns are 26% lower out of sample and 58% lower after publication. Returns are higher in stocks with high idiosyncratic risk and low liquidity — [abstract](https://doi.org/10.1111/jofi.12365) (abstract only)
- **Novy-Marx & Velikov (2016)**: most anomalies with one-sided monthly turnover below 50% stay significant after costs if designed to limit trading; few with higher turnover do. The best simple fix is a buy/hold band: a stricter threshold to enter than to stay — [NBER abstract](https://www.nber.org/papers/w20721) (abstract only)
- **Chen & Velikov (JFQA 2023)**: average anomaly nets 4 bp a month after costs, post-publication decay and the post-2005 era; the strongest net at most 10 bp after adjusting for data mining; combinations about 20 bp — [JFQA listing](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/zeroing-in-on-the-expected-returns-of-anomalies/945133D5A3ECEEAF466AEE91551FD225) (abstract)
  - The 2020 working paper (120 anomalies) shows the steps: 66 bp in-sample gross, 38 bp after costs, 13 bp post-publication, 8 bp post-2005. Price impact and short fees are excluded — [Fed working paper](https://www.federalreserve.gov/econres/feds/files/2020039pap.pdf)
- **Chen & Welch, "What Useful Alphas?" (July 2026)**, about 200 anomalies, monthly long-short [GROSS] — [arXiv 2607.06502](https://arxiv.org/pdf/2607.06502):

| | All stocks | Top 90% of market cap |
|---|---|---|
| Through 2005 | 48 bp | 26 bp |
| 2006 onward | 19 bp | **7 bp** |

  - 2006 onward, large universe: median t 0.45, median Sharpe 0.11. Top 1,000 stocks: also 7 bp.
  - Best raw survivors: cash-based operating profitability 66 bp, R&D-adjusted operating profitability 60 bp, realised-implied volatility spread 59 bp, off-season momentum 54 bp, gross profitability 44 bp. After a luck adjustment the best is worth 6 bp a month.
  - Long legs did no better than the market: average -4 bp a month, and their t-statistics look like pure chance. This is the relevant test for a long-only account.
  - By group, median: momentum 5 bp, profitability 24 bp.
  - Status: working paper aimed at the Financial Analysts Journal, not yet peer reviewed.

### Inferences
- A long-short factor book in S&P 500 names is not a realistic retail profit source. Long-only quality or momentum tilts might add a little, with low confidence.
- If any stock ranking model is kept, use slow signals, buy/hold bands, and profitability rather than price reversal.

### Gaps
- The papers give no numbers for a 20-to-50 stock retail portfolio, where stock-specific noise would be much larger.

## 4. What did they do in 2022, 2023, 2024, 2025 and 2026?

### Takeaway
2022 rewarded trend following and intraday momentum. 2023-2025 rewarded simply owning the index. 2026 was mixed. Over the five years, SPY returned 10.3% a year and few alternatives beat it on both return and Sharpe.

### Cited Findings

Investable ETFs, total return net of fund fees, 2022-2026 [OWN CALC from [Yahoo data](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=0&period2=1798761600&interval=1d); same endpoint for each ticker]:

| ETF | 2022 | 2023 | 2024 | 2025 | 2026 | CAGR | Sharpe | Max DD |
|---|---|---|---|---|---|---|---|---|
| SPY | -18.2 | 26.2 | 24.9 | 17.7 | 7.3 | 10.3% | 0.42 | -24.5% |
| SPMO (S&P 500 momentum) | -10.5 | 17.6 | 45.8 | 26.6 | 6.2 | 15.7% | 0.60 | -26.8% |
| MTUM (MSCI momentum) | -18.3 | 9.1 | 32.9 | 22.1 | 7.3 | 9.3% | 0.33 | -30.0% |
| QUAL (quality) | -20.5 | 30.9 | 22.3 | 12.7 | 8.6 | 9.3% | 0.37 | -27.9% |
| VLUE (value) | -14.2 | 14.3 | 7.2 | 32.7 | 32.5 | 13.1% | 0.54 | -27.1% |
| USMV (min volatility) | -9.4 | 10.3 | 15.7 | 7.6 | 10.0 | 6.5% | 0.26 | -17.8% |
| SPLV (low volatility) | -4.9 | 0.5 | 13.9 | 4.1 | 7.1 | 4.0% | 0.07 | -17.3% |
| DBMF (managed futures) | 21.6 | -8.9 | 7.2 | 13.8 | 11.0 | 8.5% | 0.41 | -20.4% |
| KMLM (trend futures) | 24.2 | -5.7 | -1.7 | -3.0 | 9.4 | 4.1% | 0.09 | -31.0% |

Rules, net of 1 bp per side [OWN CALC, same data]:

| Strategy | 2022 | 2023 | 2024 | 2025 | 2026 | CAGR | Sharpe | Max DD |
|---|---|---|---|---|---|---|---|---|
| SPY 10-month average | -19.8 | 9.6 | 24.9 | 12.5 | -2.7 | 3.8% | 0.05 | -24.2% |
| Five-asset 10-month average | -4.4 | 4.4 | 6.4 | 9.2 | 7.4 | 4.5% | 0.11 | -7.3% |
| Dual momentum (GEM) | -16.5 | 7.3 | 24.9 | 14.5 | 4.4 | 6.0% | 0.21 | -22.5% |
| RSI-2 on SPY, fill at signal close | -1.0 | 7.9 | 18.7 | 10.0 | 12.8 | 9.5% | 0.93 | -6.8% |
| RSI-2 on SPY, fill one close later | 2.2 | 10.8 | 18.0 | 9.2 | -0.4 | 7.8% | 0.63 | -9.9% |
| RSI-2 on QQQ, fill at signal close | -1.8 | 9.2 | 23.5 | 9.8 | 10.1 | 9.9% | 0.73 | -6.9% |
| Turn of month on SPY | -1.1 | 10.7 | -1.1 | 4.4 | 16.8 | 5.7% | 0.27 | -9.1% |
| 60/40 (SPY/AGG) | -15.6 | 17.8 | 15.1 | 13.9 | 4.0 | 6.3% | 0.25 | -20.3% |

- RSI-2 and turn-of-month figures include T-bill interest on idle cash, about 3 to 4% a year of the total in this period.
- Noise area on SPY: 2022 +25.8%, 2023 +29.3%, 2024 +24.8%, 2025 -4.9%, 2026 to July -12.9% — [Brusco](https://github.com/giovannibrusco/zarattini-2024-momentum-spy/blob/main/reports/validation.md)
- Big-stock momentum winners minus losers, sum of monthly returns: 2022 +14, 2023 -32, 2024 +19, 2025 -10, 2026 to October +8 percentage points [OWN CALC] [GROSS] — [French library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)
- MTUM was 20 points ahead of SPY in mid-June 2026 (30.52% versus 10.34%) — [24/7 Wall St](https://247wallst.com/investing/2026/06/17/forget-the-plain-sp-500-the-momentum-version-captured-the-run-and-beat-it-by-15-this-year/) — and finished the year level with it (table above), a round trip of about 20 points in six months

### Inferences
- SPMO and MTUM sell the same idea and differed by 6 points a year. The long-only momentum result depends heavily on index construction, and the French data show no average premium, so SPMO's win should not be extrapolated.
- RSI-2's 0.93 Sharpe rests on 47 trades. Use the 0.5 to 0.6 long-run figure for planning.

### Gaps
- Five years is too short to separate any of these from luck.

## 5. Volatility targeting: does it raise the net Sharpe of an index holding?

### Takeaway
It reliably lowers drawdowns and may add a small amount of Sharpe over long samples, but the gain is not statistically reliable and was zero in 2022-2026. Use it for risk control, not for profit.

### Cited Findings
- **For:** Moreira & Muir scale exposure by the inverse of last month's realised variance and report large alphas for the market and other factors — [NBER w22208](https://www.nber.org/papers/w22208) (abstract)
- **Against:** Cederburg, O'Doherty, Wang & Yan (JFE 2020), 103 strategies: no systematic improvement. For the market factor the plain Sharpe rises from 0.42 to 0.51 but p = 0.30. The version an investor could run in real time gives 0.42 against 0.46 unmanaged [OOS] — [paper, Tables 1 and 5](https://www.lehigh.edu/~xuy219/research/COWY.pdf)
- DeMiguel, Martin-Utrera & Uppal (JF 2024), market factor: in-sample gross 0.585 versus 0.530. Out of sample net of costs 0.433 versus 0.519. Their improvement comes only from managing many factors jointly — [paper, Table I](https://lbsresearch.london.edu/id/eprint/3716/1/The%20Journal%20of%20Finance%20-%202024%20-%20DeMIGUEL%20-%20A%20Multifactor%20Perspective%20on%20Volatility%E2%80%90Managed%20Portfolios.pdf)
- Barroso & Detzel (JFE 2021): the managed *market* portfolio's gains survive costs, unlike other factors, but appear only when sentiment is high — [abstract](https://econpapers.repec.org/RePEc:eee:jfinec:v:140:y:2021:i:3:p:744-767) (abstract only)
- Minute-data test on SPY, Jan 2023 to Nov 2026 [OOS] [NET]: managed 1.26 to 1.30 versus 1.26 for holding, not significant — [joangordo repo](https://github.com/joangordo/intraday-signals-after-costs) [BLOG/REPO]
- SPY with exposure = min(cap, 15% / 20-day volatility), daily [OWN CALC] [NET, 1 bp per side] — [Yahoo data](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=0&period2=1798761600&interval=1d):

| Sharpe | 1994-2026 | 2007-2026 | 2015-2026 | 2022-2026 |
|---|---|---|---|---|
| SPY | 0.50 | 0.53 | 0.66 | 0.42 |
| Vol target, no leverage | 0.55 | 0.65 | 0.71 | 0.42 |
| Vol target, up to 2x | 0.55 | 0.62 | 0.68 | 0.36 |

- Unlevered version 2007-2026: 9.7% a year and max DD 34%, versus 10.5% and 55%. Turnover about 2.7 times a year [OWN CALC, same data]

### Inferences
- The disagreement is mostly about what is being tested. In-sample alphas are real; the optimal mix was not knowable in advance.
- For a small account the unlevered version is the sensible one. Leverage above 1x added nothing and would also pay margin interest, which my test did not charge above the T-bill rate.

### Gaps
- I did not run significance tests on my own Sharpe differences. Given the sizes, they are unlikely to be significant.

## 6. Retail frictions in 2026

### Takeaway
On Alpaca, trading costs for SPY and QQQ are now negligible (well under 1 bp round trip), and the pattern day trader limit is gone. Costs of 1 to 4 bp on individual large caps, taxes, fill timing and the IEX-only live feed are the remaining constraints.

### Cited Findings

**Execution quality, from Alpaca's own SEC Rule 605 filing for November 2026**
- Share-weighted average effective spread, which approximates the full round-trip cost [OWN CALC from the [APCA202611 file](https://files.alpaca.markets/disclosures/library/SEC+Rule+605/APCA202611.zip), listed under "Agency Flow" on the [605 page](https://alpaca.markets/disclosures/605-reports)]:

| Symbol | Market orders, effective | Marketable limit, effective | Quoted spread |
|---|---|---|---|
| SPY | 0.14 bp | 0.13 bp | 0.4 bp |
| QQQ | 0.24 bp | 0.21 bp | 0.6 bp |
| IWM | 0.31 bp | 0.29 bp | 0.6 bp |
| GLD / TLT | 0.31 / 0.30 bp | 0.30 / 0.40 bp | 0.7 / 1.2 bp |
| AAPL / NVDA | 0.95 / 1.28 bp | 0.45 / 0.38 bp | 1.9 / 1.6 bp |
| MSFT / AMZN | 1.54 / 1.18 bp | 1.11 / 0.85 bp | 2.9 / 2.3 bp |
| TSLA | 2.1 bp | 1.7 bp | 4.2 bp |
| JPM / JNJ / COST | 2.6 / 2.5 / 3.8 bp | 1.6 / 1.2 / 2.3 bp | 5.1 / 4.8 / 7.0 bp |

- SPY market orders stayed at 0.11 to 0.17 bp in every order-size bucket, including $200k and above — same file
- Across all S&P 500 stocks, orders under $200k: market orders 2.95 bp effective against 6.13 bp quoted, 97.95% filled at the quote or better; marketable limits 1.83 bp — [same file, summary table](https://files.alpaca.markets/disclosures/library/SEC+Rule+605/APCA202611.zip)
- These are regular-session averages weighted toward small orders. They do not describe stop orders in the first minutes of the day or extended hours.

**Payment for order flow**
- Alpaca routes to Virtu, Citadel, Jane Street and GTS and receives 12% of the spread per share, capped at 5 cents, on marketable orders, and 20 mils per share ($0.002) on non-marketable ones — [Alpaca 606 report, Q2 2026](https://files.alpaca.markets/disclosures/library/SEC+606a1+-+2026Q2.pdf)
- 85,000 identical orders at five brokers (Alpaca not included): mean round-trip cost ranged from 0.07% to 0.46%, and payment for order flow did not explain the difference — [Schwarz et al., JF 2025](https://doi.org/10.1111/jofi.13467) (abstract). These averages cover 128 stocks chosen to represent the market, so they are far above SPY costs.

**Pattern day trader rule**
- Repealed. FINRA replaced it, including the $25,000 minimum, with intraday margin standards effective **4 June 2026**; brokers may phase in until 20 October 2027 — [FINRA Regulatory Notice 26-10](https://www.finra.org/sites/default/files/2026-04/Regulatory-Notice-26-10.pdf)
- Alpaca has already switched. 4x intraday buying power now needs $2,000 of equity instead of $25,000. The API fields `pattern_day_trader`, `daytrade_count` and `daytrading_buying_power` were scheduled for removal by 6 July 2026; use `buying_power` — [Alpaca, updated 4 June 2026](https://alpaca.markets/blog/finra-retires-the-pdt-rule-introducing-alpacas-new-intraday-margin-framework/)

**Shorting and margin**
- $0 borrow and locate fees on 5,000+ easy-to-borrow names. Hard-to-borrow names need a paid, single-use, non-refundable locate plus a daily fee. Shorting needs $2,000 of equity — [Alpaca docs](https://docs.alpaca.markets/us/docs/margin-and-short-selling.md)
- Margin interest 6.75% (5.25% for "elite" users), charged only on overnight debit balances, so intraday leverage carries no interest — [Alpaca docs](https://docs.alpaca.markets/us/docs/margin-and-short-selling.md)

**Data**
- Free plan: real-time data from IEX only, history since 2016, 200 calls a minute, and a restriction only on the **latest 15 minutes** of consolidated (SIP) data. Algo Trader Plus is $99 a month — [Alpaca docs, Nov 2026](https://docs.alpaca.markets/us/docs/about-market-data-api.md)
- Example of how thin IEX is: on 29 Sept 2023 AAPL had 12,630 eligible trades on IEX versus more than 535,136 on the full tape — [Alpaca FAQ](https://docs.alpaca.markets/us/docs/market-data-faq.md)
- So research can use full-market minute bars for free by requesting `feed=sip` with a 15-minute delay. Only live signals are limited to IEX.

**Market structure**
- Half-penny ticks and the lower exchange access-fee cap are delayed to the first business day of November 2027 — [SEC Release 34-105656, June 2026](https://public-inspection.federalregister.gov/2026-11997.pdf) (I read the opening pages; the new date is from a search extract of this document)

**Taxes (general terms, US)**
- Without an election, trading gains are capital gains and losses, and wash-sale rules and capital-loss limits apply. Active traders who qualify can elect mark-to-market under section 475(f), which removes both and makes gains ordinary income. Investors cannot elect — [IRS Topic 429](https://www.irs.gov/taxtopics/tc429)
- Overnight and other short-hold strategies produce short-term gains taxed at ordinary rates, and repeated rebuying of SPY can trigger wash sales — [24/7 Wall St](https://247wallst.com/investing/etf/2026/12/28/this-strategy-beat-the-market-by-almost-2-to-1-in-2026-heres-why-you-shouldnt-use-it/)

### Inferences
- For backtests: 0.5 bp per side for SPY/QQQ is conservative for regular-session orders; 2 to 3 bp per side for other S&P 500 names. Add explicit slippage for stop orders and for the first 5 to 15 minutes.
- At these costs SPY strategies fail because the edge is gone, not because trading is expensive. That also means fill timing and signal decay now matter more than spread.

### Gaps
- No published data on Alpaca stop-order slippage at the open, or on its closing-auction fills, was found.

## 7. Net risk-adjusted return compared with simply holding SPY

### Takeaway
No rule reviewed here has credible net evidence of beating SPY on both return and Sharpe since publication. RSI-2 comes closest: its Sharpe matched SPY's from 2007 and beat it in 2022-2026, but lagged from 2009 (0.60 versus 0.76), at a third to a half of the return and with much smaller drawdowns. Trend, volatility targeting and managed futures are ways to lower drawdowns.

### Cited Findings

Sources are those cited in sections 1 to 6. [OWN CALC] rows use [Yahoo data](https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=0&period2=1798761600&interval=1d).

| Strategy | Claimed Sharpe [IS] | Post-publication or recent evidence | SPY, same period | Verdict |
|---|---|---|---|---|
| ORB, stocks in play | 2.81 (no slippage) | No clean test | - | Unproven; slippage decisive |
| ORB, QQQ/NQ | - | 0.78 net, Mar 2023-Nov 2026 (AlgoLab) | 1.21 (Nasdaq-100) | Fails |
| Noise area, SPY | 1.33 | 0.39 net, May 2024-Mar 2026; negative 2025-26 | 0.91 | Faded; paper trade only |
| Last half-hour | 1.08 gross | Negative net in all four index ETFs | - | Dead |
| Overnight only | - | 0.10 at 1 bp, 2022-26 [OWN CALC] | 0.42 | Fails net and after tax |
| 10-month average, SPY | - | 0.55, 2007-26; 0.05, 2022-26 [OWN CALC] | 0.53; 0.42 | Drawdown tool only |
| Dual momentum | - | 0.44, 2007-26; 0.21, 2022-26 [OWN CALC] | 0.53; 0.42 | Lags SPY and 60/40 |
| Industry trend | 1.39 (1.15 excess of cash) | 5.73% net vs 10.77% a year, 2005-Oct 2026 | - | Lags on return |
| RSI-2, SPY | - | 0.54, 2007-26; 0.60, 2009-26; 0.63-0.93, 2022-26 [OWN CALC] | 0.53; 0.76; 0.42 | Best survivor; small |
| Vol target, unlevered | - | 0.65, 2007-26; 0.42, 2022-26 [OWN CALC] | 0.53; 0.42 | Risk control |
| Turn of month | - | 0.28, 2007-26 [OWN CALC] | 0.53 | Gone in SPY |
| Large-cap long-short factors | - | Median Sharpe 0.11 gross, 2006 on | 0.65 (market, 2006-Oct 2026, OWN CALC) | Not viable |

- Blending 30% DBMF with 70% SPY, 2022-2026 [OWN CALC]: 10.3% a year, Sharpe 0.52, max DD 15.4%, versus SPY 10.3%, 0.42, 24.5%. From June 2019: 13.8%, 0.76, 26.2% versus 15.3%, 0.69, 33.7% — Yahoo data as above
- Base rate for short-horizon trading: a study of Brazilian futures day traders who persisted for 300+ days found 97% lost money — [Quantpedia summary](https://quantpedia.com/retail-day-trading-is-an-uphill-battle/) (search extract only)

### Inferences

**Candidates to re-implement, in order**
1. **RSI-2 on SPY, QQQ, IWM.** Test close fills, last-10-minutes fills and next-open fills separately, because 2026 shows a large gap between them. Keep the published settings (2, 10, 200, 5). Success test: alpha over a matched-beta SPY position, not raw return. Expect about 2% a year of alpha at full size, statistically weak.
2. **Unlevered volatility targeting of a SPY core** (15% target, 20-day volatility, cap 1.0, with a no-trade band to cut turnover). Judge on drawdown.
3. **SPY plus a managed-futures ETF sleeve, or a five-asset trend sleeve.** Diversification, not alpha.
4. **Noise area on SPY**, frozen rules, paper account only, with a pre-set review date. Possible role: a hedge that pays in volatile markets.
5. **ORB on stocks in play**, as research only: run 2024-2026 on Alpaca historical SIP minute bars with fills at the trigger price plus measured slippage. If it fails there, drop it.

**Drop:** last half-hour momentum, overnight-only SPY, turn of month, large-cap earnings drift, plain one-month reversal, long-short momentum in S&P 500 names.

**Realistic expectation:** holding SPY with modest risk control, plus a small mean-reversion sleeve, is the best-supported configuration. None of the evidence supports promising returns well above the index.

### Gaps
- My calculations are single-pass checks with frozen rules, not a full test suite: no bootstrap, no multiple-testing correction, and Yahoo closing prices stand in for closing-auction fills.
- After-tax comparisons were not computed; they would favour SPY over every active rule here.
