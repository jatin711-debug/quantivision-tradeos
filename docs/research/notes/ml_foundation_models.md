# Machine learning, time-series foundation models and LLMs: what survives costs

Notes compiled 1 January 2027. Target setting: $10k to $250k account, free data, one 4 GB GPU, bars from 15 minutes to daily, liquid crypto and US large caps.

Source-access tags used below:
- **[FT]** = I opened the full paper or page and read the number there.
- **[AB]** = abstract only.
- **[SEC]** = secondary report or search summary; the primary was not opened.

Result tags: **OOS** = out-of-sample, **IS** = in-sample, **gross** = before trading costs, **net** = after. "SR" = annualised Sharpe ratio. "TSFM" = time-series foundation model.

## 1. Gradient-boosted trees and neural networks for return prediction

### Takeaway
In US equities, most of the headline ML Sharpe comes from small stocks and is gross. In large caps, price-only tree models had a gross long-short SR near zero (CatBoost -0.15 to 0.29), and the daily version goes net-negative at 20 bps. In crypto, the best recent hourly Bitcoin test goes from heavy losses to profit only after a cost-aware no-trade filter, and even then does not significantly beat buy-and-hold.

### Cited Findings

**US equities: headline numbers (gross)**
- Gu, Kelly and Xiu: the value-weighted long-short decile portfolio from a 4-layer neural net has SR 1.35 OOS, and 2.45 equal-weighted. Monthly rebalancing with fundamentals plus price features. Gross. Turnover of NN1 to NN5 is "consistently between 110% and 130% per month" — [NBER w25398](https://www.nber.org/system/files/working_papers/w25398/w25398.pdf) [FT]
- Same paper, equal-weighted and excluding microcaps (Table A.10): SR drops to 1.69 for the 4-layer net, 1.42 for boosted trees and 1.22 for random forest. Still gross — [NBER w25398](https://www.nber.org/system/files/working_papers/w25398/w25398.pdf) [FT]

**US equities: large caps versus small caps, daily price-only models (the most relevant table for this project)**
- Rahimikia, Ni and Wang (v2, Nov 2026) use past daily excess returns as inputs, with OOS 2001 to 2023. Gross equal-weighted long-short decile SRs for CatBoost at 5/21/252/512-day input windows: **large-cap -0.15 / -0.15 / 0.29 / 0.16; small-cap 12.03 / 12.86 / 13.24 / 12.69**. At the 512-day window CatBoost earns 126.33% a year in small caps and 1.41% in large caps. Large and small are the top and bottom 25% by market cap — [arXiv 2511.18578](https://arxiv.org/abs/2511.18578) [FT]
- Same paper, full universe, US-trained, 512-day window: LightGBM gross SR 5.49 becomes **-0.49 at 20 bps**, -6.46 at 40 bps and 0.06 under size-dependent costs (about 11 bps large, 21 bps small). XGBoost: 5.66, then -0.39, -6.44 and 0.17. All benchmark models are net-negative at 20 and 40 bps — [arXiv 2511.18578](https://arxiv.org/abs/2511.18578) [FT]
- Caveat on that cost test: costs are charged daily on the full position weight, including positions carried over. The authors call these "position-based cost scenarios, not turnover-based estimates", so they overstate costs for a strategy that holds — [arXiv 2511.18578](https://arxiv.org/abs/2511.18578) [FT]
- The same paper reports "broad late-sample deterioration" across all model types, trees and TSFMs alike — [arXiv 2511.18578](https://arxiv.org/abs/2511.18578) [FT]

**US equities: economic restrictions**
- Avramov, Cheng and Metzker (Management Science 2023): excluding microcaps, distressed stocks or high-volatility episodes "considerably attenuates profitability". Performance "further deteriorates in the presence of reasonable trading costs because of high turnover". On the positive side, signals remain "profitable in long positions and recent years" — [DOI 10.1287/mnsc.2022.4449](https://doi.org/10.1287/mnsc.2022.4449) [AB]
- Size of the effect, US stocks 1987 to 2017: payoff falls 62% without microcaps, 68% without non-rated firms and 80% without distressed firms around downgrades. Value-weighted risk-adjusted return was 0.75% to 1.88% a month before costs — [CUHK Business School](https://cbk.bschool.cuhk.edu.hk/the-limitations-of-using-ai-to-pick-stocks/) [SEC; the school of one author]
- Nechvátalová (IRFA 2025), an independent replication of the Gu/Kelly/Xiu autoencoder model. Full-sample long-short SRs of 2.22 (equal-weighted) and 1.16 (value-weighted) gross are **"not profitable" after costs**. On the liquid subsample, net long-short SRs are 0.25 and 0.33. Liquidity filters cut profitability 60% to 85% before costs. Only **long-only on liquid stocks** beat market benchmarks across all datasets, with net SR 0.65 to 0.78. US test data end in 2018 — [IRFA 107 (2025) 104642](https://library.utia.cas.cz/separaty/2025/E/nechvatalova-0639180.pdf) [FT]
- Esakia and Goltz (Nov 2025; 1993 to 2021; 3,000 largest stocks, equal-weighted long-short deciles). The best ML specification falls from about 1.45% a month gross to about **0.79% a month net**. Once microcaps and hindsight on unpublished factors are removed, "the incremental value of nonlinearity largely disappears". Making the portfolio cost-aware cut turnover 25% to 40% but cut trading costs 66% to 72% (from 115-120 bps to 39-41 bps a month) — [Scientific Beta, FoFI 2026](https://wp.lancs.ac.uk/fofi2026/files/2026/03/FoFI-2026-012-Mikheil-Esakia.pdf) [FT; authors work for an index vendor]
- Jensen, Kelly, Malamud and Pedersen, 1981 to 2020 OOS, monthly, $10bn investor. Standard ML decile sort: SR 1.10 gross, **-11.87 net**. Learning weights directly with costs in the objective ("Portfolio-ML"): 1.43 gross, **1.38 net**, turnover 32% a month — [chapter in T. I. Jensen's CBS thesis](https://research-api.cbs.dk/ws/portalfiles/portal/92853994/theis_ingerslev_jensen_phd_series_13_2023.pdf) [FT of thesis version]; published as [RFS 39(10)](https://academic.oup.com/rfs/article/39/10/3035/8524346) [not opened, so published figures may differ]

**ETFs and index futures**
- QuantCortex (Nov 2026), monthly ETF rotation, 2018 to 2025, 13 bps per trade, SR over T-bills, net. US sectors: gradient boosting **0.53 versus 0.60 for simple cross-sectional momentum**. Country ETFs: 0.31 versus 0.33. With zero costs, boosting moves to first place in countries — [arXiv 2611.39297](https://arxiv.org/abs/2611.39297) [FT]
- Micro Nasdaq futures, 5-minute bars, walk-forward tests in 2023, 2024 and 2025: gradient boosting accuracy is 50.00% to 50.89% and LSTM 50.59%, against a 51.8% base rate. Feature importances change a lot between folds — [arXiv 2605.17724](https://arxiv.org/abs/2605.17724) [FT; independent researcher]
- A daily XGBoost timing strategy on single stocks, two decades, net: average SR -0.055 on random stocks and 0.094 on momentum-selected stocks, versus 0.315 and 0.384 for buy-and-hold — [FINSABER, KDD 2026](https://arxiv.org/abs/2505.07078) [FT]

**Crypto: time series**
- Bysik and Ślepaczuk (May 2026): hourly BTC/USDT, 27-fold walk-forward, 2018 to 2025 OOS, 10 bps per position change — [arXiv 2606.00060](https://arxiv.org/abs/2606.00060) [FT]
  - Trading the sign of every forecast: XGBoost long-only goes from +73.50% a year gross to **-64.00% net** (10,619 trades). iTransformer long-short goes from +181.76% to -98.62%.
  - Trading only when the forecast exceeds 2x the cost of the trade: XGBoost long-only **+65.40% net, SR 1.09, 251 trades**, max drawdown -67.42%.
  - Buy-and-hold over the same period: +56.30%, SR 0.82, drawdown -77.80%. The Sharpe gain of 0.27 has a 95% interval of [-0.46, 0.95] and an adjusted p of 0.89, so it is **not significant**.
  - Long-only results stay positive for every filter setting from 0.5 to 5.0 (SR 0.56 to 1.09). EGARCH features gave no uniform gain. XGBoost led the neural nets, but not significantly.
- Suwanphibun, Prakash and Soo (Dec 2026): 20 learners on BTC's next-24-hour direction, purged quarterly walk-forward, final OOS 2023 to 2026 opened once. AUC 0.49 to 0.54 and accuracy at most 52%. The best development model falls from 0.539 to 0.503. Flexible models do no better than ridge logit or one-variable momentum. Funding rates, ETH and open interest add nothing — [arXiv 2612.18797](https://arxiv.org/abs/2612.18797) [FT; statistical test only, no trading P&L]
  - Shorter horizons are more predictable: AUC 0.542 to 0.547 OOS at 1 hour and 0.533 to 0.551 at 4 hours. The authors warn that the 1-hour edge is a short-term reversal that "may not survive trading costs".
  - An expanding window using all history raised OOS AUC by 0.02 to 0.03, "the most useful practical change we found".

**Crypto: cross-section**
- Cakici et al. (published 2024; data 2017 to 2022; weekly): the combined ML model has a gross long-short SR of 5.37 and nets 2.89% a week (t = 5.54) after estimated spreads plus 10 bps. Strategies lose about 60% of gross profit to costs, and the results "critically depend on shorting small cryptocurrencies" — [working paper version](https://affi2023.eventsadmin.com/Papers/ViewContribution?cid=8390&h=A0CBBA4C296557EB2205D3ECCD9DBD7F) [FT], [journal record](https://www.sciencedirect.com/science/article/abs/pii/S1057521924001765)
- CTREND (JFQA 2025), ML-weighted technical indicators on 3,000+ coins: claims to survive costs and to work in "big and liquid coins" — [DOI 10.1017/S0022109024000747](https://doi.org/10.1017/S0022109024000747) [AB]. **Contradicted in large part by a code-level re-examination** (section 7).

### Inferences
- A daily cross-sectional ranker on US large caps using only price features has little gross edge to begin with, so better hyperparameters are unlikely to rescue it. The evidence points to longer holding periods, cost-aware trading and long-only tilts.
- The small-cap SRs of 10+ on daily data look like bid-ask bounce and illiquidity that cannot be captured. This is my reading; the paper only says equal weighting favours small firms.
- How forecasts become trades matters more than which model makes them. Three independent studies agree on this (Bysik, Jensen et al., Esakia).
- Simple momentum is the benchmark a boosted-tree model must beat, and it usually does not.

### Gaps
- I found no 2024 to 2026 study of LightGBM or XGBoost on S&P 500 names with free data, retail-size costs and 2024 to 2026 test data.
- Avramov et al.'s transaction-cost table was paywalled.
- No net-of-cost crypto cross-section study restricted to perpetual-listed large coins with borrow and funding costs was found.

## 2. Time-series foundation models on returns and volatility

### Takeaway
Used zero-shot on returns, every careful 2026 study finds TSFMs fail to beat "no change" or simple trees, and none shows net trading profit. On volatility they are roughly level with HAR/GARCH, not better; the one dependable gain is averaging one with log-HAR.

### Cited Findings

**Returns**
- Rahimikia et al. (Nov 2026 version): "Off-the-shelf TSFMs generally perform poorly" and TSFMs "do not consistently outperform strong benchmarks". US **large caps**, gross SR at the 512-day window: zero-shot Chronos-Large -0.09, zero-shot TimesFM 2 (500M) -0.39, fine-tuned Chronos 0.10, fine-tuned TimesFM -0.14, CatBoost 0.16. Models pre-trained from scratch on finance data reach 0.57 to 0.82, still gross — [arXiv 2511.18578](https://arxiv.org/abs/2511.18578) [FT]
- Same paper, full universe: the best finance-native model (TimesFM 20M with synthetic data) goes from SR 7.07 gross to 0.06 at 20 bps and -6.95 at 40 bps. Training used the Isambard-AI national supercomputer — [arXiv 2511.18578](https://arxiv.org/abs/2511.18578) [FT]
- Note: an earlier version's headline of 20.17% a year and SR 2.92 for zero-shot Chronos still circulates in search summaries. It is a gross, equal-weighted, full-universe result; the large-cap figure above is the relevant one.
- Upadhyay (Nov 2026), **pre-registered**, ES and NQ futures at 5 to 120 minutes. Chronos-Bolt, Chronos-2, TimesFM 2.5, Moirai 2.0 and TiRex: **0 of 160 combinations beat a no-change forecast** on a blind set, and 0 of 120 on a later hold-out. A ridge regression on the same inputs does as well. Traded with costs, no cell passed the preset economic benchmarks — [arXiv 2611.12141](https://arxiv.org/abs/2611.12141) [FT; single author]
  - Input scaling (raw price, log return, volatility-standardised) changes the size of forecasts, not their skill.
  - Kronos-small's daily rank signal on NQ replicated on the blind set (IC +0.116, p = 0.015), but trading it made $4,682 against $13,587 for always-long. It vanished in the next hold-out.
- Noguer i Alonso and Franklin (June 2026), five US mega-caps: foundation models win 8 of 10 tasks by rank, but gains over a random walk are "small and sparse". Only Chronos on AMZN and Moirai-2.0 on GOOG are significant. Not evidence for "statistically reliable alpha generation" — [arXiv 2606.27100](https://arxiv.org/abs/2606.27100) [FT]
- Bulut (Oct 2026), 56 assets, five foundation-model procedures: neither 64 nor 256 returns of history beats forecasting **zero**. Cutting history from 256 to 64 makes errors worse by 1.77 to 4.58 bps — [arXiv 2610.25822](https://arxiv.org/abs/2610.25822) [FT]
- Valeyre and Aboura: zero-shot Chronos on residual returns of large US stocks, 2002 to 2016. Gross SR 3.17 falls to **-1.49 with 3 bps** per trade. The signal is highly correlated with short-term reversal and "fails to outperform it" — [arXiv 2412.09394](https://arxiv.org/abs/2412.09394) [FT; authors at an asset manager]
- Fu, Hirano and Imajo (Dec 2024): TimesFM fine-tuned on 100 million price points has a market-neutral S&P 500 SR of 1.68 at zero cost, versus 0.42 for the original model. But a **one-parameter AR(1) model gets 1.58** in the same test, and returns are only 3.6% a year — [arXiv 2412.09880](https://arxiv.org/abs/2412.09880) [FT]
- Kronos (Aug 2025), pre-trained on over 12 billion candlesticks: reports large rank-correlation gains and a Chinese A-share backtest with 0.15% costs — [arXiv 2508.02739](https://arxiv.org/abs/2508.02739) [FT; the developers' own test]. Upadhyay's test above found no useful advantage on US futures, and shows that the within-day rank metric can be high for a random walk.

**Volatility**
- Brini (Nov 2026 version), nine zero-shot TSFMs versus eight econometric models, 50 assets, 1/5/22 days ahead: TSFMs "do not outperform the econometric benchmarks as a class". Only **Tiny Time Mixers (under 1M parameters)** beats log-HAR at every horizon, by about 1% to 2% on the loss ratio. TimesFM 2.5 is level with log-HAR at one day and worse beyond. Chronos-Bolt and Moirai 2.0 lose at all horizons. Fine-tuning gave no consistent improvement — [arXiv 2607.05291](https://arxiv.org/abs/2607.05291) [FT], [code](https://github.com/Alessiobrini/tsfm-rv)
  - An equal-weight average of TTM and log-HAR matches the best single model and is in the top set for nearly every asset.
- market-fm-bench (Dec 2026), the only independent test of **Chronos-3** I found. Loss relative to naive at 1/5/22 days: GJR-GARCH 0.90/0.78/0.70; log-HAR 0.91/**0.72**/0.68; **Chronos-3 zero-shot 0.93/0.80/0.82**. Averaging a fine-tuned Chronos-2 with log-HAR gives 0.90/0.74/**0.67** — [GitHub](https://github.com/filippovicentini/market-fm-bench) [FT; personal repository, not peer-reviewed]
- Cocoa and coffee futures (Dec 2026), 21-day volatility, 860 forecast days per commodity: no foundation model (Chronos-Bolt, Chronos-2, TimesFM 2.5) beats a bias-corrected HAR. Without the bias correction the comparison would have favoured the new models — [MDPI Forecasting 8(6) 127](https://www.mdpi.com/2571-9394/8/6/127) [FT]
- Quant AI Lab (2026), 12 futures, hold-out January 2024 to November 2026. Error reduction versus a random walk: Chronos-2, **TimesFM-3** and TabPFN 17%; plain HAR-type regression 17%; LightGBM 15%. For return direction, accuracy was 50.4% to 51.5% and "no model beats a passive long position after costs" — [Substack](https://quantailab.substack.com/p/zero-shot-foundation-models-for-futures) [FT; anonymous author, not reviewed]
- Contrary evidence: Goel et al. (May 2025) find TimesFM needs **incremental fine-tuning** but then statistically beats traditional volatility models — [arXiv 2505.11163](https://arxiv.org/abs/2505.11163) [AB]. The same group finds fine-tuned TimesFM among the best for S&P 100 Value-at-Risk, level with the GAS model on quantile loss — [arXiv 2410.11773](https://arxiv.org/abs/2410.11773) [AB]. Brini did not reproduce the fine-tuning gain with other models.
- At 5 minutes on NQ, one TSFM beat HAR (ratio 0.971) but lost to a simple **EWMA** already present in its own input (0.955) — [arXiv 2611.12141](https://arxiv.org/abs/2611.12141) [FT]

**Facts about the two models this team uses**
- **TimesFM 3.0 weights are licensed for non-commercial, non-production use only.** "Commercial or production use of downloaded / self-hosted weights is **not permitted**"; commercial use goes through Google Cloud. Versions up to 2.5 remain Apache-2.0 — [Google's repository](https://github.com/google-research/timesfm#license-notice-for-pretrained-weights) [FT], [licence text](https://huggingface.co/google/timesfm-3.0-pytorch/blob/main/LICENSE) [FT]
- Chronos-3 is Apache-2.0, in five sizes from 25M to 1.5B parameters (files of 49.5 MB to 3.02 GB), with a 32,768-step context and 103 quantiles. **Fine-tuning is not yet supported.** The vendor says even the smallest beats Chronos-2 — [Amazon model card](https://huggingface.co/amazon/chronos-3-base) [FT; vendor claim on general benchmarks, not finance]
- Chronos-3's training cutoff is listed as 2025-01-15 — [market-fm-bench](https://github.com/filippovicentini/market-fm-bench) [SEC for this fact]
- On simulated data, TimesFM-3 is robust rather than dominant: never worse than 1.31x the best method at short horizons, while automatic ARIMA was 21% to 24% more accurate on seasonal ARIMA data — [arXiv 2610.00589](https://arxiv.org/abs/2610.00589) [AB]

### Inferences
- Chronos-3 or TimesFM-3 return forecasts should not be used as a trade signal. At most, test them as one input feature and keep them only if they add net value over the same model without them.
- The defensible use is volatility: average a TSFM forecast with log-HAR or GARCH. Expect a small accuracy gain.
- Running TimesFM 3.0 inside a live trading system looks incompatible with its licence. TimesFM 2.5 or Chronos-3 avoids the problem. This is my reading, not legal advice.
- Backtests of Chronos-3 before its January 2025 cutoff are not clean out-of-sample tests. Upadhyay saw no sign of memorisation in older models, so the effect may be small, but it is unproven for Chronos-3.
- Chronos-3 tiny to base should fit in 4 GB by file size; large is borderline. I did not find published memory use.

### Gaps
- No peer-reviewed or net-of-cost trading test of Chronos-3 or TimesFM 3.0 was found. Chronos-3 was released in December 2026.
- A Medium test of TimesFM-3 on stock returns exists but could not be opened.
- No study found of Chronos or TimesFM on 15-minute to 4-hour crypto returns with costs.
- Little usable finance evidence found on Lag-Llama beyond Brini, where it lost to log-HAR.

## 3. Meta-labelling, triple-barrier labels and purged cross-validation

### Takeaway
Independent support for meta-labelling as a profit source is thin, mostly vendor-made, short or synthetic. Triple-barrier labels beat next-bar labels in one peer-reviewed crypto study, but results there were mostly negative. Purging is justified as leakage protection, not as a return source.

### Cited Findings

**Meta-labelling**
- Bitcoin test (Dec 2026): a random-forest gate predicting whether the primary model is right. In development, the 10% most-trusted forecasts were 54.3% correct versus 51.4% for all. In the final OOS the gate's AUC was **0.504 to 0.512**, and adding five change-point features was no better than adding **five columns of random noise**. "A slightly better retained subset is easy to find in development and does not survive" — [arXiv 2612.18797](https://arxiv.org/abs/2612.18797) [FT]
- Hudson & Thames: S&P 500 e-mini, one OOS window of about a year (January 2018 to January 2019). Trend-following precision rose from 0.48 to 0.54; mean-reversion precision from 0.17 to 0.20. **No transaction costs are mentioned** — [Hudson & Thames](https://hudsonthames.org/does-meta-labeling-add-to-signal-efficacy-triple-barrier-method/) [FT; sells related software and training, so self-interested]
- Joubert (Journal of Financial Data Science 2022) reports better strategy metrics in a "controlled experiment" — [DOI 10.3905/jfds.2022.1.098](https://doi.org/10.3905/jfds.2022.1.098) [AB]
- Open-Quant pre-registered **synthetic** test, 30 paths, 5 bps costs: where the primary signal has strong regime-dependent skill, meta-labelling lifts net SR from 0.18 to 0.32 (a perfect filter gets 1.00). With weaker skill "it gains nothing", and with no skill there is no difference. F1 score fell from 0.704 to 0.621 — [GitHub PR](https://github.com/Open-Quant/openquant/pull/181) [FT; synthetic data, project's own test]
- Deng (Nov 2026) claims a live brokerage account using meta-labelling beat indices from July 2025 to August 2026 — [arXiv 2612.08107](https://arxiv.org/abs/2612.08107) [AB and figure caption; one account, one bull period, self-reported]

**Triple-barrier labels**
- Grądzki, Wójcik and Lessmann (Financial Innovation 2025), BTC and ETH, tick data 2018 to June 2023, 0.1% fee, ResNet-LSTM, net SRs — [Financial Innovation 11:136](https://doi.org/10.1186/s40854-025-00866-w) [FT]
  - ETH with a 2% CUSUM filter: 1.42 with triple barrier versus 1.00 with next-bar labels. BTC: 0.51 versus 0.43.
  - On **hourly bars, both labels lose money**: triple barrier -0.53 (ETH) and -1.30 (BTC).
  - Roughly 30 configurations per label type were compared on the test set, and "most outcomes lean toward negative profitability". Buy-and-hold lost 34% (BTC) and 44% (ETH) in the same window.
- Xu and Wang (Nov 2026) compared five labelling schemes under the same features and costs: classification models had negative mean SR for **all five labels**. Only a cost-adjusted regression version with triple-barrier labels was positive in all three quarterly tests — [Springer chapter](https://link.springer.com/chapter/10.1007/978-981-92-7922-7_7) [SEC; search summary only, chapter paywalled]

**Purged and combinatorial cross-validation**
- Arian, Norouzi and Seco (Knowledge-Based Systems 2024): combinatorial purged CV gives a lower probability of backtest overfitting and a better deflated-Sharpe statistic than walk-forward. Purged k-fold and ordinary k-fold were "comparable" — [DOI 10.1016/j.knosys.2024.112477](https://doi.org/10.1016/j.knosys.2024.112477) [SEC for the findings; the title says "in a synthetic controlled environment"]
- **Statistical corrections do not catch leakage**: a deliberately leaky strategy with a design SR of 34.7 passed the deflated Sharpe test at 1.00 — [arXiv 2608.27734](https://arxiv.org/abs/2608.27734) [FT]

### Inferences
- Keep purging and embargo, because overlapping labels leak. Do not expect them to raise returns; they lower the backtest to something closer to the truth.
- Meta-labelling can only help if the primary signal has skill that varies in a predictable way. On a primary signal without edge it will mainly reduce trade count. Any benefit then is a cost saving that a plain cost threshold gives more cheaply.
- A useful control to copy: add random-noise features to the gate. If they do as well, the gate has learned nothing.

### Gaps
- No independent, peer-reviewed, net-of-cost, multi-asset test of meta-labelling on real data was found.
- No study compares meta-labelling against a simple forecast-threshold filter.

## 4. Deep momentum networks and ML-enhanced trend following

### Takeaway
Deep momentum models beat simple trend rules gross, but the edge is very sensitive to costs and has shrunk since 2020. An outside test at 2 bps gives a transformer SR of 0.54 against 0.52 for equal weighting. The one strong recent net result is from the original research group, uses 50 futures, and is unreplicated.

### Cited Findings
- Lim, Zohren and Roberts (2019), futures 1995 to 2015: the Sharpe-trained LSTM beats benchmarks only up to **2 to 3 bps** of cost. At 10 bps its SR is **-5.31**. Adding a turnover penalty in training brings it to 0.91, versus 0.86 for a simple sign-of-return rule and 0.72 for MACD — [arXiv 1904.04912](https://arxiv.org/abs/1904.04912) [FT]
- Momentum Transformer (Wood et al.), 2015 to 2020 portfolio SR by cost: best model **2.00 at 0 bps, 1.22 at 1 bp, 0.44 at 2 bps, -0.35 at 3 bps**. The LSTM goes from 0.82 to -1.05 — [arXiv 2112.08534](https://arxiv.org/abs/2112.08534) [FT; trained at zero cost]
- The same Oxford group's 2026 re-test, 50 futures, net: the Momentum Transformer scores **0.60 to 0.66 over 2010 to 2025 and only 0.18 to 0.38 over 2020 to 2025**. Plain time-series momentum scored 0.45 and 0.38 — [DeePM, arXiv 2601.05975](https://arxiv.org/abs/2601.05975) [FT]
- Their new model, DeePM: gross 1.29, **net 0.93** (2010 to 2025); net 0.79 in 2020 to 2025 (t = 1.84), versus 0.37 for passive equal risk. Average holding period is 7 days. Excess return over passive has t = 1.85, and it uses an ensemble of 25 selected from 50 seeds — [arXiv 2601.05975](https://arxiv.org/abs/2601.05975) [FT; authors' own model, proprietary futures data]
  - Training without costs in the objective collapses net SR to 0.56. Training with the full cost penalty gives 0.70; half the cost penalty is best.
- Pollok and Robik (July 2026), 16 liquid CME futures, 2001 to 2024 data with the first 40% used only for training, walk-forward OOS after that, net of 2 bps: transformer **0.54**, LSTM 0.33, time-series momentum 0.35, **equal weighting 0.52**. At 10 bps the LSTM falls to -0.38 while the transformer holds 0.50, because it turns over 2% a day rather than 17%. Equity-index only: transformer 0.79, buy-and-hold 0.78 — [arXiv 2607.00475](https://arxiv.org/abs/2607.00475) [FT; one author at a private firm]
- Applying the Momentum Transformer to US equities gave SR 1.12, against 2.00 for a published benchmark — [arXiv 2412.12516](https://arxiv.org/abs/2412.12516) [FT; student paper, overfitting risk]
- The underlying effect has weakened at short horizons. Kurth et al. (July 2026), about 100 futures: trend SR for the fastest signal fell from **0.84 (1995 to 2009) to 0.12 (2009 to 2025)**; the slowest from 0.70 to 0.40. Equity-index trend has "effectively vanished", while rates and commodities hold up — [arXiv 2607.01550](https://arxiv.org/abs/2607.01550) [FT; two authors at the fund manager CFM]

### Inferences
- Slow trend signals on a diversified set are the base to keep. Fast trend on equity indices is where decay is worst.
- If a neural trend model is built, the cost penalty and a low-turnover design matter more than the architecture. A small transformer fits a 4 GB GPU, but the published edge needs about 50 futures, which a $10k to $250k account with free data cannot fully hold.
- These models assume 1 to 3 bps costs. Retail crypto taker fees are usually well above that (background knowledge, check your venue), so the published SRs do not carry over.

### Gaps
- No independent replication of DeePM was found.
- No credible net test of deep momentum networks on crypto majors was found.

## 5. LLM and news-sentiment strategies

### Takeaway
LLMs do read news correctly, but large caps price it in within minutes to an hour. The best-known strategy has negative net SR when value-weighted, and its gross SR fell from 6.54 to 1.22 in under three years. Look-ahead-free tests of LLM agents find market exposure, not skill. A few positive live results exist, all short or self-interested.

### Cited Findings

**News sentiment**
- Lopez-Lira and Tang (Oct 2025 version), October 2021 to May 2024, GPT-4 on headlines — [arXiv 2304.07619](https://arxiv.org/abs/2304.07619) [FT]
  - The 90%+ hit rate is on the initial reaction, which is **not tradable**. The tradable drift has hit rates of 58% overnight and 55% intraday.
  - Overnight news, equal-weighted long-short SR: 2.97 gross, 2.13 at 5 bps, 1.29 at 10 bps, **-0.39 at 20 bps**. Turnover is about 190% a day.
  - **Value-weighted: 0.56 gross, -0.40 at 5 bps, -1.36 at 10 bps.** Intraday news, value-weighted: 1.28 gross, 0.69 at 5 bps, 0.09 at 10 bps.
  - **Large caps show no drift after bad news** (+0.06%, a small reversal), against -0.70% for small caps. The short side works only for smaller stocks.
  - **Decay** in gross SR: 6.54 (Q4 2021), 3.68 (2022), 2.33 (2023), 1.22 (January to May 2024).
- Kirtac (Sept 2026), LLaMA-3 on Refinitiv news, June 2024 to January 2026, value-weighted, 5 bps: net long-short SR **2.85**; FinBERT 1.75. With public data, SR falls to 0.92 — [arXiv 2609.23703](https://arxiv.org/abs/2609.23703) [FT; single author, paid data, under review]. Caution: the reported 0.34% mean daily return and 180% cumulative return do not match by my arithmetic (compounding would give well over 200%). LLaMA-3 needed 54 GB of GPU memory; FinBERT 4.4 GB.
- Timing explains much of the apparent news edge. Trading earnings and guidance headlines joined by calendar date earns +32.0 bps per trade; replaying them at their publication minute and trading the next open earns **-6.7 bps**. An LLM tone score was significant, but a cost of **2.7 bps per side** would erase it — [rta-bench-1, arXiv 2611.19530](https://arxiv.org/abs/2611.19530) [FT; single author]
- An LLM filter on monthly long-only S&P 500 momentum, OOS January 2024 to March 2025, 2 bps: SR 1.06 versus 0.79 for momentum alone — [arXiv 2510.26228](https://arxiv.org/abs/2510.26228) [FT; 15 months, authors at asset managers]

**LLM trading agents**
- Wang (Nov 2026), six models, 91 runs, 56 large US stocks in 2020, 2022 and 2026, no look-ahead, net: **no run had significant alpha**. Market and style exposure explained a median 78% of returns, decisions matched random picks from the same sector, and agents earned as much without their headlines. Two runs differing only in random seed ended 5.2 points apart — [arXiv 2611.19530](https://arxiv.org/abs/2611.19530) [FT]
  - In the 2026 rally, plain trend following on the same stocks returned +19.0%, against +8.1% for the best model. In the 2022 bear market the same rule lost 5.9%.
- Companion study of 598 earnings dates and 409 bad-news drops: "no agent beat the simple bets". Given only ticker and date, a GPT-based model called 59.2% of announcements correctly before its training cutoff and 53.3% after — [arXiv 2611.22177](https://arxiv.org/abs/2611.22177) [AB]
- FINSABER (KDD 2026), two decades, 100+ symbols, net: FinMem SR -0.253 and FinAgent 0.094 on random stocks, versus **0.315 for buy-and-hold**. Extending FinMem's own test by two months moved its SR on MSFT from 1.440 to -1.247 — [arXiv 2505.07078](https://arxiv.org/abs/2505.07078) [FT]
- Gençaya (Aug 2026), LLM strategy discovery with full cost model: **every LLM-found strategy was rejected** across two frontier models. The best went from SR 1.69 in design to 0.18 held out — [arXiv 2608.27734](https://arxiv.org/abs/2608.27734) [FT; independent researcher]
- CLQT (Sept 2026): "Net of realistic costs, agents clear defensive baselines but do not cleanly beat the index" — [arXiv 2606.29771](https://arxiv.org/abs/2606.29771) [AB]
- Alpha Arena, real money, crypto perpetuals, October to November 2025: four of six models lost money. ChatGPT's loss is reported as 63% here, but another summary gave 28% — [Forklog](https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/) [SEC; about two weeks, one run per model]

**Positive live evidence, all with caveats**
- Chen and Pu (Jan 2026): an agent scored every Russell 1000 stock daily from April 2025, so no look-ahead is possible. Top 20 stocks, long-only: alpha 18.4 bps a day, SR 2.43. Nothing outside the top tier, and no skill on the short side. Nine months, a strong market, 57% daily turnover — [arXiv 2601.11958](https://arxiv.org/abs/2601.11958) [FT; preliminary draft]
- MarketSenseAI (Apr 2026), signals issued live: S&P 500 strong buys +2.18% a month versus +1.15% equal-weight over 19 months (p = 0.003). On the S&P 100 over 35 months, p = 0.17 — [arXiv 2604.17327](https://arxiv.org/abs/2604.17327) [AB; the authors sell the product, and a text search of the paper found no cost deduction]

**Look-ahead bias**
- Look-Ahead-Bench: ordinary LLM agents' excess return fell by 15 to 22 points from a period inside their training data (2021) to one after it (2024). DeepSeek 3.2 went from +20.7 to -1.0. Simple 3-month momentum barely decayed (+8.0 to +5.8) — [arXiv 2601.13770](https://arxiv.org/abs/2601.13770) [FT; promotes a vendor's point-in-time models]
- Gao, Jiang and Yan: LLM forecasts are more accurate exactly where the model has memorised the outcome, and the effect disappears after the training cutoff — [arXiv 2512.23847](https://arxiv.org/abs/2512.23847) [AB]
- Scaling does not fix this: major events and headline results are "very likely to be memorized" even in newer models — [Levy and Merchant, arXiv 2612.03106](https://arxiv.org/abs/2612.03106) [AB]

### Inferences
- For US large caps at retail speed, headline sentiment is not a stand-alone strategy. Treat any LLM backtest covering dates before the model's training cutoff as invalid.
- If an LLM feature is tested, use it as a slow filter on an existing long-only momentum book, forward only, with publication timestamps.
- FinBERT at 4.4 GB is slightly over the available GPU, so smaller batches, half precision or CPU would be needed.

### Gaps
- Lopez-Lira and Tang's decay series stops in May 2024. I found no update to 2026 by the same authors.
- No live LLM record longer than about three years was found, and none was independently audited.

## 6. Volatility forecasting, sizing and regime

### Takeaway
Volatility is much more predictable than direction, and that is well established. Turning a better forecast into more money is not: the value of a better model over EWMA or HAR is a few basis points a year before costs, and slower position changes matter more than accuracy.

### Cited Findings

**Forecasting is more reliable**
- In the same 12-futures hold-out (2024 to 2026), volatility errors fell 13% to 17% versus a random walk, while return-direction accuracy was 50.4% to 51.5% — [Quant AI Lab](https://quantailab.substack.com/p/zero-shot-foundation-models-for-futures) [FT; anonymous, not reviewed]
- Christensen, Siggaard and Veliyev: ML beats the HAR family on Dow stocks, with larger gains at longer horizons — [Journal of Financial Econometrics](https://doi.org/10.1093/jjfinec/nbac020) [AB]. Brini and market-fm-bench (section 2) find at best small gains for foundation models.

**Economic value of a better forecast is small**
- Brini (Nov 2026), constant-volatility investor, 50 assets: even a **perfect** forecast is worth only 46 bps a year more than log-HAR before costs. The best real model adds about **2 bps before costs and up to 21 bps after full spread costs**, mainly because it trades less (24 versus 29 times wealth a year) — [arXiv 2607.05291](https://arxiv.org/abs/2607.05291) [FT]
  - Moving only 15% of the way to target each day raised net utility for log-HAR from 2.57% to 3.21% a year. That is a **64 bps gain from slower trading, versus about 7 to 21 bps from a better model**.
- Quant AI Lab: volatility-sized long-only books had net SR 0.48 to 0.54 with ML or foundation-model forecasts versus **0.55 with plain 20-day historical volatility**. "More accurate volatility forecasts do not produce better portfolios" — [Substack](https://quantailab.substack.com/p/zero-shot-foundation-models-for-futures) [FT]
- market-fm-bench: GARCH tracks a volatility target best, and SRs across all models differ by at most 0.07 against a standard error of about 0.36 — [GitHub](https://github.com/filippovicentini/market-fm-bench) [FT; not reviewed]

**Volatility-managed portfolios**
- Cederburg et al. (JFE 2020), 103 equity strategies: volatility-managed versions do not systematically beat the originals, and realistic OOS versions "generally earn lower" Sharpe ratios — [JFE 138(1)](https://www.lehigh.edu/~xuy219/research/COWY.pdf) [AB]
- DeMiguel, Martín-Utrera and Uppal (Journal of Finance 2024), OOS and net, 1977 to 2020. Scaling the **market** by volatility cut SR from 0.519 to 0.433. Momentum rose from 0.114 to 0.209 (p = 0.097). A multifactor version that nets trades across factors has SR 13% higher than the unscaled one (significant at 1%) — [Journal of Finance](https://lbsresearch.london.edu/id/eprint/3716/) [FT]
- Forecast quality may matter more in options: small error improvements produced large gains in straddle portfolios, but at mid prices **without transaction costs** — [arXiv 2506.07928](https://arxiv.org/abs/2506.07928) [FT]

**Regime**
- A change-point detector with decent accuracy on simulated breaks (AUC 0.61) added nothing to Bitcoin direction forecasts OOS — [arXiv 2612.18797](https://arxiv.org/abs/2612.18797) [FT]

### Inferences
- Volatility targeting is best justified as risk control (steadier drawdowns, comparable position sizes), not as a source of extra return. It has better support on momentum-type strategies than on the market index.
- Recommended stack: EWMA or 20-day volatility as the baseline, log-HAR as the challenger, an average of log-HAR and a small TSFM as the ceiling. Add partial adjustment toward target in every case.
- No evidence here supports an ML regime classifier adding net return. Test it against "always on" before keeping it.

### Gaps
- No peer-reviewed 2025 to 2026 study was found of ML volatility forecasts for sizing crypto strategies net of costs.
- Cederburg and DeMiguel cover equity factors; crypto evidence was not found in this search.

## 7. Failed replications and leakage

### Takeaway
Several well-known positive results shrink or vanish under re-examination. The usual causes are timing errors, future information in inputs, small illiquid assets, and picking the best of many tries.

### Cited Findings
- **CTREND crypto factor (JFQA 2025), re-run from the authors' own code.** Pang and Wang (Oct 2026) found future-information use plus indicator, coverage and accounting errors. Fixing the timing alone kept the weekly gross return (4.07% to 4.25%) but cut SR from 2.08 to 1.48. Fixing everything cuts the return to **0.05%** and SR to **0.01**. That result leans on one problem coin: excluding it, SR is 1.21 gross and 0.80 net at the lowest fees, 0.56 at the highest. On the 100 largest coins, weekly gross return falls from 2.93% to 1.00%. Holding four weeks instead of one greatly reduces the return — [arXiv 2611.01951](https://arxiv.org/abs/2611.01951) [FT; preprint, and the original authors supplied their code]
- **"Virtue of complexity"** (very large models trained on 12 months of data for market timing): Nagel (Aug 2025) shows the method reduces to volatility-timed momentum, which "happened to perform well in historical data". On artificial data with reversals it builds the same strategy and performs poorly — [BFI WP 2025-104](https://bfi.uchicago.edu/wp-content/uploads/2025/08/BFI_WP_2025-104.pdf) [AB]. A December 2026 paper also questions the theory — [arXiv 2612.47386](https://arxiv.org/abs/2612.47386) [AB]
- **LLM agents FinMem and FinAgent**: reported gains disappear over longer periods and more stocks — [arXiv 2505.07078](https://arxiv.org/abs/2505.07078) [FT]. A position paper argues reported alpha from FinCon, TradingAgents and similar systems should not count as deployment evidence — [arXiv 2605.16895](https://arxiv.org/abs/2605.16895) [AB]
- **Gu/Kelly/Xiu autoencoder**: statistical results replicate, but full-sample long-short profits vanish after costs — [IRFA 2025](https://library.utia.cas.cz/separaty/2025/E/nechvatalova-0639180.pdf) [FT]
- **LSTM and Transformer on the NIFTY 50** (2026), leakage-controlled: accuracy 47.4% and 49.0% versus 53.3% for a persistence baseline — [Annals of Data Science](https://link.springer.com/article/10.1007/s40745-026-00758-5) [SEC]
- **Same-day fills are a silent leak.** Crediting a portfolio with the return of the day it was decided changes rankings; short-term reversal on sector ETFs moves from SR 0.44 to 0.06, so the error can also hide an edge — [arXiv 2611.39297](https://arxiv.org/abs/2611.39297) [FT]
- **Misleading metrics**: price-level correlation above 0.9996 was beaten by "no change", and within-day rank correlation of +0.35 came from a trivial rule on a random walk — [arXiv 2611.12141](https://arxiv.org/abs/2611.12141) [FT]
- **General decay**: 210 published US predictors through 2024 lost about 47% after publication. There is no robust evidence that AI has sped this up — [arXiv 2605.23905](https://arxiv.org/abs/2605.23905) [AB]

### Inferences

**What is worth building and testing, in order**

| Priority | Candidate | Why | Must beat |
|---|---|---|---|
| 1 | Cost-aware no-trade filter on existing LightGBM/XGBoost signals (trade only if forecast is above about 1 to 3x round-trip cost) | Largest net improvement found; positive at every threshold tested. But one BTC study, and not significantly above buy-and-hold | Buy-and-hold and the unfiltered signal |
| 2 | Partial adjustment and turnover penalties in sizing | Worth more than a better volatility model | Full daily rebalancing |
| 3 | Log-HAR volatility, averaged with Chronos-3 or TTM | Small but repeated accuracy gain | 20-day historical volatility |
| 4 | Long-only, monthly or weekly large-cap ranker | The form that best survives costs | Equal weight and simple momentum |
| 5 | BTC/ETH 1 to 4 hour tree model with expanding window | Only horizon with repeatable predictability; net profit unproven | Buy-and-hold after real fees |
| Skip | Zero-shot TSFM return signals, daily large-cap long-short, LLM headline trading, LLM agents, fast index trend | Negative net evidence in multiple studies | |

**Acceptance tests to copy from the better studies**
- Fill at the next bar or next open, never the decision bar.
- Report gross and net, with costs swept at 1x, 2x and 3x the expected level.
- Always include three baselines: no change or zero forecast, buy-and-hold, and simple momentum.
- Count every configuration tried, and open the final hold-out once.
- Add a random-noise feature control and several random seeds.
- Check that results hold without the single best asset.
- Treat any backtest SR above about 3 on liquid assets as a probable bug until proven otherwise. This threshold is my judgement.

**Realistic expectation**: recent net OOS results on liquid assets that look credible cluster around SR 0.3 to 0.9, often statistically indistinguishable from passive holding. An SR of 0.6 needs roughly 11 years of data to reach t = 2 (my arithmetic: t is about SR times the square root of years), so a one- or two-year backtest cannot confirm an edge of this size.

### Gaps
- The CTREND re-examination is a two-month-old preprint; I found no response from the original authors.
- Many published results give no code, so how many would fail a similar audit is unknown.
- SSRN and several publishers blocked access, so some journal versions were read as abstracts or earlier drafts, as tagged above.
