# Deep forecasting and end-to-end trading networks: daily to hourly

> Written before the tests. See [strategy validation](../../strategy_validation.md) for what happened.

Compiled 1 January 2027. Extends `docs/research/notes/ml_foundation_models.md` (that file = "the earlier notes"); results already there are only referred to.

**Access tags.** [FT] I opened the PDF or raw README and read the number there. [WF] read through a page-summary tool, not verbatim. [AB] abstract or search summary only. [CALC] my arithmetic from cited figures. [INF] my inference.
**SR** = annualised Sharpe ratio. Gross = before trading costs, net = after. bp = 0.01% per unit traded.

---

## 0. Answer

1. **No deep model I found has credible evidence of beating a passive mix after retail costs.** The best published net figure is DeePM: net SR 0.93 against 0.50 for passive equal risk, 2010-2025. It is unreplicated, uses 50 futures, and its excess over passive has t = 1.85.
2. **Headline Sharpe ratios of 2 to 3 are gross, and they break even at about 2.5 bp.** Crypto at 7-30 bp is out of reach for these designs. ETFs at 2 bp sit at the edge.
3. **Independent replications fail against holding.** On about 50 ETFs the network scored -0.97 net against 0.46 for long-only. On 16 ETFs (Alpaca data) it scored about 0.13-0.15 against 0.69. On 24 futures the best version scored 1.59 against 1.66.
4. **What helps net results is not the architecture.** It is half-strength costs in the loss, seed averaging, a worst-window penalty and a one-day execution lag.
5. **Google has never published a trading result.** Two Google papers test on returns, both on forecast error only.
6. Worth replicating once: a small LSTM with variable selection, trained on DeePM's objective. Not worth it: Momentum Transformer, changepoint module, X-Trend, spatio-temporal momentum, iTransformer, PatchTST, Mamba, RL agents, LLM agents.

---

## 1. Google's own work

| Paper | Tested on returns or trading? | Result | Net of costs |
|---|---|---|---|
| Temporal Fusion Transformer (TFT), 2019 | **Volatility only**: 31 stock indices, 5 days ahead | P50 loss 0.039 vs 0.042 for the next best (7% better). Baselines are neural or ARIMA-type; **no HAR or GARCH** in the volatility table | None. [arXiv 1912.09363](https://arxiv.org/abs/1912.09363) [FT] |
| Self-Adaptive Forecasting, 2022 (Google Cloud AI) | **Yes, returns**: 14 cryptos at 1 minute, 75 S&P 500 stocks daily | Crypto error -3.8% (LSTM), -18.6% (TFT). S&P 500 error **-2.7% and -0.1%**. The S&P test window is **30 days**. The authors blame "limited predictability" | None; no zero-forecast baseline in the table. [arXiv 2202.02403](https://arxiv.org/abs/2202.02403) [FT] |
| Koopman Neural Forecaster, ICLR 2023 (UCSD and Google Cloud AI) | **Yes, returns**: 14 cryptos, 15-minute returns, 15 steps | Weighted RMSE 6.91 vs 7.01 for an MLP with normalisation (1.4% better) | None; no zero-forecast baseline. [arXiv 2210.03675](https://arxiv.org/abs/2210.03675) [FT] |
| TSMixer, 2023 | No. Weather, electricity, traffic, M5 retail | Finds simple linear models are strong | n/a. [arXiv 2303.06053](https://arxiv.org/abs/2303.06053) [FT] |
| TiDE, 2023 | No. Weather, traffic, electricity, ETT | Linear-like model matches transformers | n/a. [arXiv 2304.08424](https://arxiv.org/abs/2304.08424) [FT] |
| TimesFM, 2023-24, and its in-context version | No returns. Finance appears only as general benchmark series such as FRED-MD macro data | n/a | n/a. [arXiv 2310.10688](https://arxiv.org/abs/2310.10688), [arXiv 2410.24087](https://arxiv.org/abs/2410.24087) [FT] |
| TimesFM 2.5, September 2025, 200M parameters | None found in my search | n/a | n/a. [Model documentation](https://huggingface.co/docs/transformers/model_doc/timesfm2_5) [AB] |
| TimesFM 3, August 2026, 330M parameters | No. GIFT-Eval, FEV-Bench, TIME. Finance is mentioned once, as an adopter | n/a; I found a blog post, not a technical report | n/a. [Google Research](https://research.google/blog/timesfm-3-a-zero-shot-foundation-model-for-multivariate-forecasting/) [WF] |
| FinanceHarness, July 2026 (Google Cloud AI, UCLA) | No. Scores written financial research against rubrics | Contains no Sharpe ratio or backtest (word search of the full text) | n/a. [arXiv 2607.27853](https://arxiv.org/abs/2607.27853) [FT] |

**TimesFM fine-tuned on prices was done by others.** Preferred Networks and MIT, test data from 2023, **zero cost**, market-neutral SR: S&P 500 1.68 (original TimesFM 0.42, one-parameter AR(1) **1.58**); currencies 0.25 (AR(1) **0.88**); **daily crypto 0.26** (original -0.03, AR(1) 0.17) — [arXiv 2412.09880](https://arxiv.org/abs/2412.09880) [FT]. The earlier notes cover later negative tests. I found no trading test of TimesFM 3.

**DeepMind.** Press coverage of Sebastian Mallaby's 2026 book says a team of about 20 worked on trading algorithms and Google shut it down ([NewsBytes](https://www.newsbytesapp.com/news/science/the-infinity-machine-reveals-google-shut-deepmind-secret-hedge-fund/tldr)) [AB]. I found no published performance figures. Treat as background, not evidence.

**Gap.** My search of Google and DeepMind output was by web search and citation, not an exhaustive author listing.

---

## 2. End-to-end trading networks

### 2.1 Common recipe (all Oxford-Man papers)
- **Inputs per asset per day:** returns over 1 day, 1, 3, 6, 12 months, each divided by daily volatility times the square root of the horizon; MACD at (8,24), (16,48), (32,96). Prices only.
- **Output:** tanh position in [-1, 1], scaled by target volatility over forecast volatility. One network shared by all assets.
- **Loss:** minus the annualised Sharpe of all pooled positions in the batch.
- **Turnover penalty:** subtract cost x |change in volatility-scaled position| from returns inside the loss.
- **Validation:** last 10% of training data, early stopping, expanding window, refit every 5 years.

### 2.2 Paper by paper

| Model | Architecture and training | Universe and test | Gross SR | Net SR |
|---|---|---|---|---|
| **Deep Momentum Network**, 2019 | One LSTM, hidden 5-80, dropout 0.1-0.5, 63-day sequences, 50 random searches, patience 25 | 88 futures, 1995-2015 | 2.80 raw, 2.91 rescaled; **linear net with the same loss 1.09 / 1.50**; sign of 12-month return 1.19 / 1.39 | Ahead of simple rules only to 2-3 bp. At 10 bp: **-5.31**; with penalty 0.91 vs 0.86 for the sign rule. [1904.04912](https://arxiv.org/abs/1904.04912) [FT] |
| **Changepoint version**, 2021 | Same LSTM (hidden 5-160) plus Gaussian-process changepoint location and severity, lookbacks 10-252 | 50 futures, 1995-2020 | 2.16 vs 1.62 without | Beats classical rules only to **2 bp**, "at which point it rapidly deteriorates". [2105.13727](https://arxiv.org/abs/2105.13727) [FT] |
| **Momentum Transformer**, 2021 | Decoder-only TFT: variable selection, LSTM, interpretable attention, 252-day sequence. 5 repeats | 50 futures, average 2015-2020 | 2.00 with changepoints, 1.71 without, LSTM 0.82 | 1.22 at 1 bp, 0.44 at 2, -0.35 at 3 (earlier notes). [2112.08534](https://arxiv.org/abs/2112.08534) [FT] |
| **Spatio-temporal momentum**, 2023 | All assets' features for the last 5 days into **one hidden layer with an L1 penalty**; outputs all positions | 46 US financial stocks 1995-2022; 12 equity-index futures 2008-2020 | Stocks: one-layer net 2.61, LSTM momentum net **2.92**. Futures: one-layer 2.07, LSTM momentum net 0.34 | Stocks at 2 / 5 / 10 bp: one-layer with penalty 2.40 / 1.98 / 1.27; long-only 0.84 / 0.83 / 0.81. [2302.10175](https://arxiv.org/abs/2302.10175) [FT] |
| **X-Trend**, 2023 | LSTM encoder, hidden 64-128, 4-head cross-attention to 10-30 past regimes. 10 seeds | 50 futures, 2018-2023; 20 unseen futures | 2.70 best vs 2.27 for the plain network. On **unseen** assets 0.47 vs -0.11 | **None. Cost set to zero.** [2310.10500](https://arxiv.org/abs/2310.10500) [FT] |
| **Deep Inception Networks**, 2023 | Convolutions across assets, then TFT or LSTM sizing | Futures | 2.95 | 1.72 at 2 bp, **-0.11 at 5 bp**; long-only 0.37 at every cost. [2307.05522](https://arxiv.org/abs/2307.05522) [FT] |
| **DeePM**, Jan 2026 | Variable selection + LSTM + attention + asset graph; hidden 64-128, dropout 0.3-0.5, AdamW 1e-4, 84-day sequences with 21 burn-in; **half cost in the loss**; worst-window penalty (weight 0.1, temperature 0.2); average of best 25 of 50 seeds; **one-day lag** | 50 futures, 2010-2025 | 1.29 | **0.93**; 2020-2025 0.79. Passive 0.50 / 0.37. [2601.05975](https://arxiv.org/abs/2601.05975) [FT] |
| **HANET**, May 2026 | LSTM (30-60) with attention to monthly macro data; 100 seed trials | 55 futures, 2005-2024 | Momentum 1.99; **carry 0.91** | Momentum 1.24 at 2 bp, 0.17 at 5, **-1.61 at 10**. **Carry 0.85 at 2 bp, 0.60 at 10 bp** (22-day holding). [2606.00624](https://arxiv.org/abs/2606.00624) [FT] |
| **16-architecture benchmark**, Oct 2026 version | Same pipeline for all; best 10 of 50 seeds; no execution lag mentioned | About 65 futures and FX series, 2010-2024 | See 2.4 | See 2.4. [2603.01820](https://arxiv.org/abs/2603.01820) [FT] |
| **End-to-end policy, 16 CME futures**, July 2026 | Transformer and LSTM | 2011-2024 | 0.55 / 0.50 | Transformer 0.54, **equal weight 0.52**, trend 0.35, LSTM 0.33 at 2 bp. [2607.00475](https://arxiv.org/abs/2607.00475) [FT] |

### 2.3 What DeePM's ablations say (net SR, 2010-2025) — [2601.05975](https://arxiv.org/abs/2601.05975) [FT]
- Full model 0.93. **No graph or cross-attention, each asset alone: 0.83.** So most of the gain is available without the complicated parts.
- Costs in the loss: none 0.56, full 0.70, **half 0.93**.
- No worst-window penalty: 0.68.
- Best single seed 0.72; average of 10 seeds 0.93, of 25 seeds 0.93, of all 50 seeds 0.86.
- Strict one-day lag 0.93 beats using same-day closes of earlier markets, 0.84.
- MACD-input version: 0.84 over the full period but **0.97 over 2020-2025**, with slower trading (10.4-day holding against 7.1).
- Plain trend 0.45 and passive 0.50. Excess over passive t = 1.85 (1.93 with 100 seeds).
- The authors say the 50-seed protocol was tuned on 2000-2010, and the loss settings on validation data. The architecture itself was developed by a group that had already published on this test period [INF].

### 2.4 The 16-architecture benchmark: strong gross, and the net figure does not add up
Gross SR 2010-2024 / 2020-2024 [FT, Table 1]: **LSTM with variable selection (VLSTM) 2.40 / 1.88**, LSTM+PatchTST 2.29 / 2.30, TFT 2.27 / 2.08, xLSTM 1.79 / 2.00, LSTM 1.48 / 1.07, **AR(1) 0.77 / 1.35, DLinear 0.64 / 1.28**, PatchTST 0.75 / 1.07, Mamba 0.36 / 0.56, iTransformer 0.38 / 0.50. Passive earns 4.8% at 10% volatility, about 0.48.

Problems to know before copying it:
- **Costs are zero in training and in all main tables.** Return and turnover from Table 2 imply break-evens of **2.5 bp for VLSTM** (24.0% / 967), 3.7 bp for xLSTM, 2.5 bp for TFT, 1.6 bp for LSTM [CALC]. The per-contract table gives a median of 2.8 bp for VLSTM [CALC].
- **Figure 5 contradicts this.** It shows VLSTM still at SR 1.86 at 2 bp and 1.04 at 5 bp. It also shows iTransformer, which trades least (turnover 36 vs 967), losing *more* Sharpe per basis point than VLSTM. Both cannot be right. Using Table 2, VLSTM nets about 4.7% at 2 bp (SR about 0.47, the same as passive) and xLSTM about 8.3% (SR about 0.8) [CALC]. I could not resolve it; code is not public as far as I found.
- 2024 was the worst year: VLSTM -0.10, xLSTM 0.02, DLinear -0.94 (Table 12).
- The text says 2010-2025 in places, while tables and plots stop in 2024.
- Model size barely matters for cost: VLSTM has 1.1M parameters, LSTM 74k, xLSTM 2.5M.

**Execution lag looks decisive [INF].** TFT scores 2.27 gross here without a stated lag. The same group's Momentum Transformer, also a TFT, scores 1.02-1.10 gross in DeePM with a one-day lag. Setups differ, so this is suggestive only. A third-party run on 81 futures with a two-day lag also gets 0.91 gross for 2011-2025 (below).

**The spatio-temporal futures result may be a closing-time artefact [INF].** Its 12 index futures mix Nikkei, Hang Seng, DAX, FTSE, CAC and US contracts. A network that sees all markets' last five closes can "predict" Asia from the previous US close, which cannot be traded at those prices. The paper does not discuss it. US-listed ETFs avoid this because they all close together.

### 2.5 The ETF results to ignore
- Zhang, Zohren, Roberts 2020: one LSTM of 64 units on VTI, AGG, DBC and VIX, 2011 to April 2020, SR 1.96 at 1 bp and 1.40 at 10 bp — [2005.13665](https://arxiv.org/abs/2005.13665) [FT].
- Portfolio Transformer 2022: same four, SR 2.25 at 2 bp — [2206.03246](https://arxiv.org/abs/2206.03246) [FT].
- **Both trade the VIX index, which cannot be bought.** Real VIX funds lose heavily to futures roll. A fixed 25% VIX allocation scores 1.53 in the first paper, so the asset, not the network, does much of the work [INF].

### 2.6 Independent replications
Student or hobby projects, not peer reviewed, but they are the only outside tests I found.

| Who | Setup | Network | Benchmark |
|---|---|---|---|
| [fe5209](https://github.com/drmfslx1234567/fe5209) [FT] | About 50 ETFs, 4 folds 2007-2026, per-ETF costs (some 15 bp), **no cost in the loss** | Gross LSTM 0.64. **Net LSTM -0.97, MLP -1.42** | Long-only 0.49 gross, **0.46 net** |
| same | 21 most liquid of those ETFs, not retrained | Net LSTM 0.55, MLP 0.19 | **Long-only 0.81** |
| same | Smoothing the positions afterwards, 2017-2026 | Turnover 54 to 1.65 a year; gross SR 0.71 to 0.69 | Long-only for that window not given |
| [labo-momentum](https://github.com/d03antony-ai/labo-momentum) [FT] | **16 ETFs, Alpaca data**, 2 bp, yearly refit 2020-2026, 3 seeds | LSTM **0.13** (0.15 with changepoints) | **Hold 0.69**, 12-month trend 0.58, MACD 0.52 |
| same | One split, test 2023-2026, 5 seeds | 0.66 mean, 0.26 seed spread | Hold 1.23, trend 0.54 |
| [IEOR 4576](https://github.com/EnzeHu0120/ieor4576-slow-momentum-fast-reversion) [FT] | 24 futures, 2019-2020, 60 seeds, 1 bp | LSTM -0.02; **with changepoints 1.59** | **Long-only 1.66** |
| [DanielQ13](https://github.com/DanielQ13/deep-momentum-network) [FT] | 81 futures, two-day lag, best 3 of 6 seeds, gross | 1.82 for 1995-2025; **0.91 for 2011-2025** | Passive 0.84 and 0.51 |
| [Original code, issue 2](https://github.com/kieranjwood/trading-momentum-transformer/issues/2) [WF] | Users rerunning the authors' code | One "can confirm the performance"; another saw "around 1 - 2" | One says it trails always-long |

Reading: the gross edge over passive is partly reproducible on many futures. On ETFs it disappears after costs. In the fe5209 project nearly all of the network's gain came from leveraged or inverse bond ETFs plus one dollar fund. Smoothing shows that fast trading added nothing there, which favours slow designs. **None of the ETF replications used DeePM's half-cost loss, worst-window penalty or large seed average.** That is the untested gap.

---

## 3. Cross-sectional machine learning, net results

| Study | Universe, model | After costs | Usable here? |
|---|---|---|---|
| Azevedo, Hoegner, Velikov — [paper](https://www.aeaweb.org/conference/2025/program/paper/TihddefB) [FT] | US stocks, published anomalies, monthly, value-weighted deciles, 2005-2021 | Average return falls **57%** after publication, post-2005 and cost adjustments. Net SR: **LSTM 0.84**, elastic net 0.59, 3-layer net 0.59, 2-layer net 0.12, linear 0.15. The abstract quotes 0.94 gross for the LSTM | No. Needs licensed fundamentals and shorting |
| Liang, Zohren, Cucuringu, Oct 2026 — [2610.15144](https://arxiv.org/abs/2610.15144) [FT] | **346 liquid large US stocks**, factor-neutral, small net (32-16-8-4) and boosted trees, costs in the loss | 2006-2024 at 5 bp: **trees 1.02 gross to 0.62 net; net 1.31 to 0.58**. Return only 2.6% a year at 4% volatility | Marginal. 346 long and short positions; how the 346 were chosen was not clear to me, so survivorship is possible |
| ETF forecasting, Sept 2026 — [MDPI Mathematics 14(18) 3318](https://www.mdpi.com/2227-7390/14/18/3318) [WF] | IVV and EWZ, trees, LSTM, GRU, test January 2023 to July 2026, 10 bp | **No model beats buy-and-hold** (IVV 1.09). LSTM-type models at 21 days on IVV: -0.79 to -0.08 | Yes, as a warning. Only two ETFs |
| QuantCortex (earlier notes) | Sector and country ETFs, monthly | Boosting 0.53 vs plain momentum 0.60 | Yes |
| Long-only crypto ranking, Dec 2025 — [2512.08124](https://arxiv.org/abs/2512.08124) [FT] | 10 coins, small net, May 2020 to November 2023 | Best net: SR 1.01 at zero fee, **0.90 at 15 bp**, equal weight 0.86 at zero fee. **Coins picked by market cap at the end of the test**, and it is the best of 20 models | No. Look-ahead in the universe |
| Binance perps, 91 signals — [SmartR168](https://github.com/SmartR168/Predict-crypto-returns-in-the-cross-section-public) [WF] | Boosting trained 2020-2023, tested 2024 to February 2026 | SR 1.36 vs Lasso 0.41; single factors shown at only **2 bp**, turnover about 1.6x a day | No. Private data, costs too low |
| Crypto factor review, 2025 — [2510.14435](https://arxiv.org/abs/2510.14435) [FT] | Crypto cross-section | A small factor model with a few higher-order terms "captures most of the predictive content of black-box machine learning" | Supports simple models. No net SR |

**How much survives:** in US stocks, roughly 40-60% of the gross Sharpe or return, in studies that use tradable names. In ETFs, nothing beyond plain momentum or holding. In large liquid coins I found **no peer-reviewed, net-of-cost, point-in-time machine-learning result**.

---

## 4. Simple baselines

- **Against forecasting zero or the average, nothing wins.** The US Office of Financial Research tested about a dozen methods, including DLinear, NLinear, TiDE, N-HiTS and a transformer. Asset returns are "near unforecastable across every method family" and the historical average is "the practical standard" — [OFR WP 26-05, Aug 2026](https://www.financialresearch.gov/working-papers/files/OFRwp26-05_time-series-forecasting-methods-financial-markets.pdf) [FT].
- **Against trading networks, gross, linear models lose.** AR(1) 0.77 and DLinear 0.64 vs 2.40 for VLSTM — [2603.01820](https://arxiv.org/abs/2603.01820) [FT]. But they **beat generic forecasting architectures**: PatchTST 0.75, iTransformer 0.38, Mamba 0.36.
- **After costs, holding is the baseline that wins most often** (section 2.6, and 0.52 vs 0.54 on 16 futures).
- **More assets and a smaller network:** the one-layer net beat deeper networks with the same cross-asset inputs (2.61 vs 1.04 and 1.02) — [2302.10175](https://arxiv.org/abs/2302.10175) [FT].
- Nagel (2025): very large random-feature models trained on 12-month windows reduce to a volatility-timed momentum strategy — [NBER 34104](https://www.nber.org/papers/w34104) [AB].
- This repository's own hold-out agrees: the untimed mix matched the timed book, 0.72 each.

---

## 5. LLM and reinforcement-learning trading, 2025-2026

**Credible net evidence of skill: none found.**

- **Pre-registered audit of 91 LLM trading papers.** Of 75 with a trading test, **51% deduct no costs** and 9% model them from data; median test is **12 months**; only 19% test after the model's training cutoff and 8% live; 9% adjust for multiple trials; **five** papers combine costs, a leakage control and a trial count — [2611.18934](https://arxiv.org/abs/2611.18934) [FT; single author, coding done by LLMs with checks].
- **Look-ahead-free benchmark, 91 runs, six models:** no run had significant alpha, the average alpha was -2.3% a year, and a plain trend rule made more than every agent — [2611.19530](https://arxiv.org/abs/2611.19530) [FT]. (The two "91"s are a coincidence.)
- **BlindTrade (ICLR 2026 workshop)** hides tickers from the LLM. Headline: SR 1.40 vs 0.64 for SPY, net of 10 bp, over **145 trading days**. Its own appendix extends to 397 days: **0.69 vs 1.06 for SPY and 1.34 for momentum** — [2603.17692](https://arxiv.org/abs/2603.17692) [FT].
- **Best counter-example:** embeddings of sell-side analyst reports, monthly, profitable at 35-60 bp costs, SR 0.65-1.28 in the post-cutoff samples — [2502.20489](https://arxiv.org/abs/2502.20489) [FT; single author]. Needs a paid report archive and long-short stocks, so not usable here.
- **RL, S&P 500 stocks, 2020-2025, 5 bp:** PPO 0.73 vs 0.66 for holding. One seed (42), and the tuned version picks the best checkpoint on the out-of-sample period — [2510.06466](https://arxiv.org/abs/2510.06466) [FT].
- **RL, Bitcoin, minute bars, 2025, 50 seeds:** a hand-written rule to trade less improved 46 of 50 trained PPO policies by a mean 135 bp a day, **almost entirely by cutting costs**. The authors say this does not show absolute profit — [2609.12536](https://arxiv.org/abs/2609.12536) [FT].

**Flaws to check first:** test period inside the model's training data; months-long tests; no costs or 2 bp on everything; best seed or checkpoint chosen on test data; today's index members or largest coins; filling at the same close that made the signal; different markets' closes treated as simultaneous; untradable indices; no passive benchmark.

---

## 6. Ranked experiments

Shared rules, written before any run:
- Signals use data to the close; fill at the **next** open (ETFs) or next daily open (coins). Report doubled costs.
- Never pick seeds or settings on test data. Trade the **average of all seeds**, and report the spread of single seeds.
- 2024-2026 has already been looked at for 26 variants in this repository. It is no longer a clean hold-out. The only clean test left is forward paper trading from January 2027. Add every run below to the trial count for the deflated Sharpe ratio.
- Standard error of the difference between two Sharpe ratios with return correlation 0.6: about **0.23 over 15 years, 0.34 over 7, 0.52 over 3** [CALC, normal approximation]. Only Experiment 1 has useful power.

### Experiment 1 (run first): small recurrent network that tilts the passive ETF mix
Why: fills the gap in section 2.6. The two ETF replications that failed left out the three things DeePM found most valuable. My prior that it passes: about 10% [INF].

| Item | Setting |
|---|---|
| Data | 47 US-listed ETFs from Yahoo, daily, 2003-2026, missing ones masked. I checked that all 47 return data to 31 December 2026 and that the last to list was 19 December 2007: SPY QQQ IWM MDY DIA EFA EEM VGK EWJ EWG EWU EWC EWA EWZ EWY EWT EWH FXI XLB XLE XLF XLI XLK XLP XLU XLV XLY VNQ SHY IEF TLT TIP AGG LQD HYG EMB GLD SLV DBC USO UNG DBA FXE FXY FXB FXA UUP. All survived to today, so judge only against the passive mix of the same list. No leveraged, inverse or VIX funds |
| Inputs | 1-day return over volatility; MACD (8,24), (16,48), (32,96); price z-scores over 21 and 252 days; ETF embedding of size 4. This is DeePM's slower MACD set |
| Network | Variable selection, one LSTM of 32, dropout 0.3, tanh. About 10,000 parameters, shared by all ETFs |
| Output | Passive equal-risk weight x (1 + output): long only, 0 to 2x the passive weight, total capped at 100%, rest in BIL |
| Loss | -(pooled Sharpe after **half** of 2 bp costs) - 0.1 x soft minimum (temperature 0.2) of Sharpe per 63-day window |
| Training | 84-day sequences, 21 burn-in, no overlap; AdamW 1e-3, weight decay 1e-4, clip 1.0, up to 200 epochs, patience 25 on the last 10%. Expanding window; first test year 2012; refit 2012, 2015, 2018, 2021, 2024 |
| Seeds | 20, all averaged |
| Baselines | Passive equal risk; the repository's asset-class trend; 12-month sign rule; **linear layer with identical inputs and loss**; ridge on next-5-day return |
| Costs | 2 bp per side; also 4 bp |
| Pass | All of: net active return over the passive mix at equal volatility has HAC t of at least 2 over 2012-2026; positive in both 2012-2023 and 2024-2026; beats the linear layer; still positive at 4 bp; at least 15 of 20 single seeds beat passive; deflated Sharpe at least 0.95 |
| If it fails | Close the deep-momentum line. Do not add attention, graphs or changepoints |
| Compute | My timing on random data: 1.75 CPU-seconds per epoch on one thread (45 series, 15 years). Five refits x 20 seeds x 60 epochs is about **3 core-hours**, under 1 hour on four free cores |

### Experiment 2: slow funding and trend network on crypto perpetuals
Why: funding is the one crypto signal that passed here, carry networks hold long enough to survive 10 bp (HANET 0.60, against -1.61 for momentum), and I found no published net test of this design. My prior: about 15%, with low power [INF].

| Item | Setting |
|---|---|
| Data | Binance daily perps and funding already on disk, delisted coins included. Point-in-time top 30 by 90-day median volume, listed at least 180 days. 3 perps existed in January 2020, 80 in January 2021, 253 in January 2024 |
| Inputs | Funding summed over 1, 7, 30 days; returns over 1, 7, 28, 90 days divided by volatility; 28-day volatility; each also as a cross-sectional rank; BTC 28-day trend |
| Network | One hidden layer of 16 with L1 penalty. Not an LSTM: there are only about six years |
| Output | Weekly target weights, dollar neutral, 5% cap per coin, daily step 15% of the way to target |
| Loss | -(Sharpe of price P&L **plus funding** minus full costs) |
| Training | Expanding; first test January 2022; refit every 6 months; last 10% for validation |
| Seeds | 20, all averaged |
| Baselines | The existing funding-rank book (0.60 before 2024, 1.28 after); funding plus momentum ranks; linear layer with the same loss |
| Costs | 7 bp majors, 10 bp others, actual funding; doubled as a check. Second version: long-only spot tilt at 30 bp, since many retail accounts cannot short perps |
| Pass | Beats the funding-rank book by at least 0.3 Sharpe in 2022-2023 and in 2024-2026; positive at double costs; **positive after removing its five best coins**; deflated Sharpe at least 0.95. Then paper trade before any money |
| Compute | Minutes |

### Experiment 3: better volatility forecasts to size the passive mix
Why: volatility is the one thing these models forecast about as well as the standard tools, though the gain is small: 1-2% in forecast loss, and slow rebalancing mattered more than the forecast (earlier notes). Expect smaller losses, not more return. Volatility-sizing SPY already failed here, 0.70 against 0.76.

| Item | Setting |
|---|---|
| Data | Daily open-high-low-close for the ETFs; hourly for BTC and ETH |
| Models | 20-day volatility; log-HAR; pooled LSTM of 32 on HAR inputs; average of log-HAR and a small zero-shot model (Tiny Time Mixers or the smallest Chronos-3, the latter only after January 2025) |
| Loss and windows | QLIKE, 5 days ahead; expanding, yearly refit, test 2012-2026; 10 seeds |
| Use | Scale the passive mix to 8% volatility, no leverage, move 15% of the way each day, 2 bp and 4 bp |
| Pass | Lower QLIKE than log-HAR (Diebold-Mariano p < 0.05) **and** net Sharpe no lower than passive **and** worst loss at least 15% smaller in both 2012-2023 and 2024-2026 |

**Do not run:** hourly direction networks at taker fees, TimesFM or Chronos return signals, Momentum Transformer, X-Trend, changepoint LSTM, PPO or LLM agents.

---

## 7. Missing or unverified
- No independent test of DeePM, HANET, X-Trend or the 16-architecture benchmark was found.
- The 16-architecture benchmark's Figure 5 and Table 2 conflict on costs. I used Table 2.
- No net-of-cost, point-in-time test of a Sharpe-trained network on crypto was found. One 2023 paper trains on Binance leveraged tokens only ([2310.01148](https://arxiv.org/abs/2310.01148)); I did not assess its results.
- Replications are student or hobby work. fe5209's net figures come from an older ETF list and its result files are mostly not uploaded.
- The published journal versions of the Oxford papers were not compared with the arXiv versions.
- Another review of LLM trading papers ([2611.24133](https://arxiv.org/abs/2611.24133)) was withdrawn by its submitter; I did not use it.
- Two pages refused access: an SSRN study of PPO on BTC, ETH and SPY (5662930) and an Interactive Brokers replication of the 2020 ETF paper.
- Timings used random numbers while other jobs were running, and include no data loading. No market result was computed for these notes.
