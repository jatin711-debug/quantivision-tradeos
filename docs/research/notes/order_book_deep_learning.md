# Deep learning on limit order books: does it make money after costs, and what to replicate on crypto

> Written before the tests. See [strategy validation](../../strategy_validation.md) for what happened.

Research date: 1 January 2027. Assumed account: taker 5 bp, maker 2 bp per side (Binance USDT perpetuals, lowest tier), 50-200 ms latency, no colocation, 4 CPU cores, 15 GB RAM, no GPU.

Tags: [paper] = I read the results table or text in the paper itself. [repo] = read in a public repository README or report, one author, not peer reviewed. [blog] = free part of a paid newsletter, not peer reviewed. [abstract/secondary] = full text not reached. [mine] = measured in this session.

## Bottom line

1. **I found no credible evidence of a deep order-book model making money net of retail fees in crypto.** The original DeepLOB trading test used mid-prices and no costs. The few positive claims are listed in section 3 with the reason I discount each.
2. **The predictable move is about 0.4-0.9 bp at 1-60 seconds on BTC and ETH perpetuals. A taker round trip costs 10 bp, a maker round trip 4 bp.** Several independent studies agree on the size. Better architecture will not close a gap of roughly 4 to 25 times.
3. **Simple models match or beat the deep ones on crypto.** Level-1 queue imbalance alone carries nearly all the information in one study; a small LightGBM beats LSTM, temporal CNN and DeepLOB in the head-to-heads I found.
4. **Part of DeepLOB's published London score probably comes from its label.** This is my inference, not proven on their data. The label used on the London data averages past prices, so a rule that never looks ahead scores F1 of about 0.58 on a pure random walk [mine]. DeepLOB reports 0.61 at its longest horizon.
5. **If a network is trained at all, feed it multi-level order flow, not raw book states.** That is the one design finding with statistical support. Use it only after LightGBM passes a cost gate.
6. **Resting orders do not rescue it in my one-day test.** On five Bybit coins, orders at the best price were worth between -0.3 and -1.2 bp a minute after the fill, before fees, even from the front of the queue (section 6) [mine].
7. The realistic use for a retail account is choosing when to rest and when to cross for trades another strategy already wants. The 3 bp gap between maker and taker fees is larger than the whole signal.

## 1. DeepLOB (Zhang, Zohren, Roberts)

Source for this section unless stated: [arXiv 1808.03668](https://arxiv.org/pdf/1808.03668) [paper]; code: [official repo](https://github.com/zcakhaa/DeepLOB-Deep-Convolutional-Neural-Networks-for-Limit-Order-Books).

| Item | Detail |
|---|---|
| Input | 100 most recent book states x 40 values (ask price, ask size, bid price, bid size for 10 levels). No hand-made features |
| Architecture | Three convolution blocks (1x2 stride 2, then 4x1 twice; the same again; then 1x10 and 4x1 twice), one inception module with 3x1, 5x1 and max-pool branches, LSTM with 64 units, 3-way softmax |
| Size | About 60,000 parameters in the paper (16 filters, 32 in the inception module). The official PyTorch notebook uses 32 and 64 filters; I count 143,907 [mine] |
| Training | Cross-entropy, Adam, learning rate 0.01, epsilon 1, batch 32, early stop after 20 epochs. Notebook: learning rate 0.0001, batch 64 |
| Normalisation | London data: z-score per instrument with the mean and deviation of the **previous 5 days**. FI-2010: supplied z-score |
| Data | FI-2010: 5 Nordic stocks, 10 days, sampled every 10 events. London: 1 year, 5 stocks, over 134 million samples, mean gap 0.192 s; 6 months train, 3 validation, 3 test |
| Horizons | k = 10, 20, 50, 100 (events). London: k = 20, 50, 100 |
| Labels | FI-2010: mean of next k mids against the **current** mid (Eq. 3). London: mean of next k mids against the **mean of the last k** mids (Eq. 4). Up, flat, down by threshold, chosen for balanced classes |

Reported scores (F1, %):

| Test | k=10 | k=20 | k=50 | k=100 |
|---|---|---|---|---|
| FI-2010, setup 1 (9 folds) | 77.66 | - | 74.96 | 76.58 |
| FI-2010, setup 2 (7 days train, 3 test) | 83.40 | 72.82 | 80.35 | - |
| London, 5 training stocks | - | 70.15 | 63.49 | 60.65 |
| London, 5 unseen stocks | - | 68.48 | 62.84 | 60.77 |

The authors' own notebook scores 75.35% accuracy at k=100 on setup 2 ([notebook](https://raw.githubusercontent.com/zcakhaa/DeepLOB-Deep-Convolutional-Neural-Networks-for-Limit-Order-Books/master/jupyter_pytorch/run_train_pytorch.ipynb)).

**Trading simulation: no costs.** One share per trade, entry 5 steps after the signal, flat by the close. The paper says it uses "mid-prices without transaction costs" and that this "is not a reasonable assumption for a standalone strategy". It reports profit in pence per trade and t-statistics only.

**How small the labelled moves are.** The follow-up paper lists the thresholds: 0.10-0.40 bp at k=20 and 0.70-1.20 bp at k=100 for the five main London stocks ([arXiv 2105.10430, Table 11](https://arxiv.org/pdf/2105.10430)) [paper]. A correct "up" call can be worth under 1 bp.

## 2. Follow-ups, critiques and simple baselines

| Study | What it tested | Result | Costs |
|---|---|---|---|
| [Multi-horizon DeepLOB, 2105.10430](https://arxiv.org/pdf/2105.10430) [paper] | Seq2Seq and attention decoders, London | F1 at k=100: attention 62.46, DeepLOB 61.10, LSTM 57.96, linear 41.80. Gain over DeepLOB about 1 point | None reported |
| [LOBCAST benchmark, 2308.01915](https://arxiv.org/pdf/2308.01915) [paper] | 15 models on FI-2010 and on 6 Nasdaq stocks, 2021 and 2022 | DeepLOB F1: claimed 78.9, reproduced 71.4, new data 59.5 and 59.5. Best new-data scores 61.2 (BiN-CTABL, 2021) and 59.5 (DeepLOB, 2022). Plain MLP 55.5 and 53.1. About half the tuning runs diverged | Mid-price fills, no fees; still profitable on only 2 of 6 stocks, the two that rose most |
| [Briola et al., 2403.09267](https://arxiv.org/pdf/2403.09267) and [LOBFrame](https://github.com/FinancialComputingUCL/LOBFrame) [paper] | DeepLOB on 15 Nasdaq stocks, 2017-2019 | Predictability depends on tick size. Chance of a fully correct open-and-close: 0.10-0.15 on large-tick stocks, 0.04 on small-tick stocks at 50 events. High F1 "does not necessarily translate" into tradable signals | Argues a credible backtest is not possible from history alone |
| [Lucchese et al., 2211.13777](https://arxiv.org/pdf/2211.13777) [paper] | Same network, different inputs, 10 Nasdaq stocks, model confidence sets | Share of cases in the best set (99%): raw-book DeepLOB **11%**, 10-level order flow **89%**, volume image 84%. Predictability lasts from a few ms to nearly half a second | Mid to mid; says tradability is open |
| [Kolm, Turiel, Westray 2023](https://onlinelibrary.wiley.com/doi/10.1111/mafi.12413) [abstract/secondary] | Regression for several horizons, 115 Nasdaq stocks, Jan 2019 to Jan 2020 | Order-flow inputs beat most models on raw book states; signal peaks at about two price changes ([summary](https://quantpedia.com/how-to-use-deep-order-flow-imbalance/?a=6080)) | **R-squared table not verified**: paywalled, SSRN refused access |
| [TLOB and MLPLOB, 2502.15757](https://arxiv.org/pdf/2502.15757) [paper] | Transformer and plain MLP on FI-2010, Tesla, Intel, Binance BTC perpetual (12 days, Jan 2023) | BTC F1 at h=10/20/50/100: TLOB 74.7/61.7/48.5/41.5; MLPLOB 74.6/61.0/42.7/37.0; DeepLOB 68.1/57.9/45.1/37.4. Tesla with the threshold set to the spread: 41.4, 36.5, 30.8 at h=50, 100, 200 | No backtest. One BTC test day |
| [LOBench, 2505.02139](https://arxiv.org/pdf/2505.02139) [paper, skimmed] | Representation learning, Shenzhen stocks, 2019 | Feature-wise z-scores break price-level ordering; suggests one scale for all prices and one for all volumes | No trading test seen |
| [Beyond DeepLOB, 2612.31148](https://arxiv.org/pdf/2612.31148) [paper, skimmed] | DeepLOB variants, FI-2010 only, Dec 2026 | Macro-F1 92.41 against 89.18 for its baseline at 100 events | States that economic value needs a separate cost-aware test |
| [UQ-LOB, 2609.31491](https://arxiv.org/pdf/2609.31491) [paper] | 7 Kraken coins, 5.2 billion events, Nov 2025 to Feb 2026, 5-15 s | Directional F1 0.42 (regression) and 0.45 (classifier) at 5 s against 0.337 for random; 0.57 on the most confident tenth. About 210 GPU-hours | "No claim of profitability" |

TLOB caveat: the paper says BTC data is sampled every 250 ms and, in a footnote, every 100 ms, so its stated horizons in seconds are not reliable.

**Simple baselines that match deep models on crypto**

- **Binance BTC and ETH perpetuals, Oct 2025 to May 2026, 274,368 test rows per coin** [blog]. One-second R-squared on BTC: snapshot LightGBM on 12 features 6.70%, LSTM 5.96%, MLP and temporal CNN 5.87%. At ten seconds 1.55% against 1.47%. None of 60 network runs beat the tree. An earlier split gave boosting 7.9%, ridge 5.8% and imbalance alone 5.2%, with nothing to choose at 60 seconds. ([sequence models](https://themicrostructurelab.substack.com/p/sequence-models-on-the-limit-order), [model ladder](https://themicrostructurelab.substack.com/p/machine-learning-in-the-order-book))
- **Binance BTC and ETH perpetuals, Nov 2026, pre-registered with a hold-out** [repo]. Next-move AUC: level-1 imbalance alone 0.702, LightGBM on all 11 features 0.705. ([orderflow](https://github.com/Tathya1/orderflow))
- **PEG-Bench, Binance and OKX, 90 days** [paper]. LightGBM had the best forecast ranking in all six panels, ahead of DeepLOB. After a 3 bp cost the leader changes in some panels (Kairos-64, a tokenised Transformer, leads at two of the three clock-time horizons), and all three positive leading scores have 95% intervals that include zero. ([arXiv 2612.23048](https://arxiv.org/pdf/2612.23048))
- **Bybit BTC, one day** [paper]. Binary accuracy at 1 second on raw inputs: logistic 0.6515, XGBoost 0.6509, DeepLOB 0.6448. ([arXiv 2506.05764](https://arxiv.org/pdf/2506.05764))
- **Coinbase BTC, 20 seconds** [repo]. LightGBM F1 0.467 against DeepLOB 0.401. ([ML_Project_2026](https://github.com/aaravsin-1/ML_Project_2026))
- **Counter-evidence:** on London equities a linear model on raw inputs scored 41.80 against 61.10 for DeepLOB (k=100, 2105.10430). Engineered features were not tried there. In TLOB the Transformer leads MLPLOB on BTC by 4.5-5.8 points at the two longest horizons.

## 3. Crypto: size of the move against fees

| Study | Market and horizon | Gross move per trade | Net result |
|---|---|---|---|
| [orderflow](https://github.com/Tathya1/orderflow) [repo] | Binance BTC/ETH perps, top 5% of forecasts, Nov 2026 | At 100 ms delay: 0.25/0.30 bp at 1 s, 0.46/0.49 at 5 s, 0.57/0.57 at 30 s | Best break-even fee 0.37 bp per side in the hold-out; fee is 5 |
| [Microstructure Lab](https://themicrostructurelab.substack.com/p/when-is-the-order-book-predictable) [blog] | Same market, 26 million forecasts | Top tenth 0.53 (BTC) and 0.57 (ETH) bp at 1 s; top 1% 0.78; 0.72-0.89 bp after 10 s | "Cannot cover a taker order" |
| [ofi-crypto-perps](https://github.com/sakshamg251206/ofi-crypto-perps) [repo] | Binance BTC/ETH/WLD perps, 10 s, pre-registered, 6 sealed days | Break-even 0.11/0.07/0.14 bp per side | Out-of-sample R-squared at or below zero on all three. One linear slope only |
| [Kim and Hansen, 2607.09426](https://arxiv.org/pdf/2607.09426) [paper] | 6 Binance perps, first 10 s of each quarter hour, 2021-2024 | 0.375 (BTC) to 0.775 (ADA), mean 0.51 bp | About a tenth of one taker fee |
| [Aperiodic](https://blog.aperiodic.io/p/order-book-imbalance-explained) [blog, sells data] | Binance BTC perp, 5-minute bars, 2 years | Top minus bottom decile about 1.3 bp | Below taker round trip |
| [Charles University thesis](https://dspace.cuni.cz/bitstream/handle/20.500.11956/213492/130479083.pdf?sequence=1&isAllowed=y) | BTC perp, 2025 | Hold-out R-squared (order and trade flow): 10.9% at 100 ms, 2.7% at 1 s, 0.3% at 10 s, 0.09% at 30 s, negative at 1 and 10 min | No trading test |
| [Albers et al. 2021, 2108.09750](https://arxiv.org/pdf/2108.09750) [paper] | 14 BTC markets, 500 ms, 2 test days | Before fees every market positive | **At default fees all 14 lose**; 4 of 14 positive at the lowest VIP fee |
| [Albers et al. 2025](https://ora.ox.ac.uk/objects/uuid:cdab1de2-7576-42e2-abae-ab12371eba76/files/rs4655j600) [paper, **live orders**] | Bybit BTC, extreme book imbalance and lead-lag from Binance | Expected 1.83 and 2.09 bp; **achieved 1.52 and 1.46** | Neither beats the 3 bp VIP taker fee |

**Maker results**

- **Live, Binance BTC perpetual, 232,897 orders:** about -0.8 bp per fill, -0.3 bp after a 0.5 bp rebate retail does not get. Average return was negative in every queue bucket, from -0.058 bp at the front of a favourable queue to -1.157 at the back. ([2502.18625](https://arxiv.org/pdf/2502.18625v2)) [paper]. Already in the repository notes.
- **Live, 2021:** model-driven quotes lost 4.47 bp per round trip before a 5 bp rebate, so +0.53 bp; naive quotes lost 6.82 bp ([2108.09750](https://arxiv.org/pdf/2108.09750)) [paper]. A retail maker **pays** 4 bp instead of receiving 5.
- **Simulated, Binance SOL spot, pre-registered:** the forecast had R-squared of 3.6-4.2% at 5 s, yet every quoting rule lost money in every session at a 10 bp maker fee. Fixed quoting lost 1.5 bp per unit traded even before fees. ([liquidity-lab](https://github.com/VM25/liquidity-lab)) [repo]
- **Counter-example:** wide resting orders on 58 Hyperliquid coins made about $500 a month on $58,000, but coins and settings were picked with the whole test in view, and five coins gave three-quarters of it ([2026 review](https://themicrostructurelab.substack.com/p/2026-in-review-market-making-and)) [blog].

**Positive claims I would not rely on**

- [Bieganowski and Slepaczuk, 2602.00776](https://arxiv.org/pdf/2602.00776) [paper]: CatBoost, 3-second target, Binance perps 2022-2025. Taker annual return 4.06 (ENJ), 5.78 (ETC), 7.00 (ROSE) as multiples of capital, but 0.13 on BTC against 0.83 for holding it. The paper never states the fee rate, models no latency and calls the result "an upper bound". No maker result is statistically significant.
- [Khubiyev and Semenov, 2504.13521](https://arxiv.org/pdf/2504.13521) [paper]: Sharpe 7.89 and 4.48 from a profit chart about 40 minutes long. It relies on a negative maker fee, assumes every order fills and ignores the queue.

**How accurate a model would need to be** [mine, arithmetic]. Assumes 45% annual volatility, normal forecasts, and trading only the strongest tenth.

| Horizon | Typical move (1 sd) | R-squared needed for 10 bp (taker) | For 4 bp (maker both ways) | Published R-squared |
|---|---|---|---|---|
| 10 s | 2.5 bp | impossible (over 100%) | 59% | 0.3-1.9% |
| 60 s | 6.2 bp | 61% | 9.8% | about 0 |
| 5 min | 13.9 bp | 12% | 2.0% | not found (negative at 10 min) |
| 15 min | 24 bp | 4.1% | 0.65% | not found |
| 1 h | 48 bp | 1.0% | 0.16% | not found |

Fees only become beatable at 15 minutes and beyond, where the book signal has faded. That is the core problem.

## 4. Leaks and traps

1. **Past averages inside the label (the largest one).** DeepLOB's Eq. 4 compares the future average with the past average. The gap between today's price and the past average is already known. Test [mine]: predict with that known gap alone, no model, no future data.

   | Data and label | k=20 | k=50 | k=100 |
   |---|---|---|---|
   | Random walk, Eq. 4: macro-F1 / direction accuracy | 0.57 / 74% | 0.58 / 74% | 0.58 / 75% |
   | Bybit BTC 30 Dec 2026, Eq. 4 | 0.66 / 78% | 0.64 / 77% | 0.62 / 76% |
   | Same day, plain future return | 0.43 / 56% | 0.38 / 53% | 0.36 / 51% |

   Chance is about 0.33. This is not look-ahead, and it does not prove the London scores are empty: their data, clock and thresholds differ. It does mean they must be read against about 0.58, not 0.33. [Jha et al., 2010.01241](https://arxiv.org/pdf/2010.01241) use the same label on Coinbase data (71% average recall).
2. **Future-only averages (FI-2010, LOBCAST).** Cleaner, but the average of the next k mids is not a price anyone can trade at.
3. **Centred filters.** The Bybit paper's best scores (0.72-0.73 at 500 ms) use a Savitzky-Golay filter defined over j = -10 to +10, which as written reads one second of future data at 100 ms sampling. The causal Kalman filter scored below raw inputs. ([2506.05764, Eq. 5-7 and Table 2](https://arxiv.org/pdf/2506.05764)) [paper; the leak is my reading of the equations]
4. **Joining FI-2010 files.** The nine training files are cumulative. Joining them puts 75.1% of test windows in the training set; models then score 86.5-93.8% on repeated windows and 67.0-74.7% on the unseen day ([uncertainty-lob](https://github.com/pdwi2020/uncertainty-lob)) [repo, not checked by me].
5. **Balanced classes.** Thresholds set to balance classes end up far below cost (0.1-1.2 bp, section 1). Set them from fees, or use regression. Fit them on training data only.
6. **Normalisation.** Use past days only. Never scale with whole-file statistics or the test day.
7. **Mid-price fills.** Used by DeepLOB and LOBCAST. In live trading good orders fail or slip and bad ones fill: 17% and 30% of the expected edge disappeared ([Albers 2025](https://ora.ox.ac.uk/objects/uuid:cdab1de2-7576-42e2-abae-ab12371eba76/files/rs4655j600)).
8. **Latency.** At 100 ms a 1 s BTC signal falls from 0.37 to 0.25 bp; at 500 ms to 0.12 ([orderflow](https://github.com/Tathya1/orderflow)).
9. **Queue position and adverse selection.** When imbalance favours you, your side's queue is long, so you fill late or only when the signal is wrong. Assume back of queue and no credit for cancellations.
10. **Stale books.** Trades arrive singly, depth in 100 ms batches, so part of the "prediction" is the book catching up ([orderbook-signals](https://github.com/jacobmackey01/orderbook-signals)) [repo]. Decide only on fresh book rows and use arrival time where available.
11. **Overlapping rows.** Resample whole days for confidence intervals, never rows.

## 5. Free order-book data (checked 1 January 2027)

| Source | URL pattern | Checked | Format |
|---|---|---|---|
| **Bybit L2 (best free choice)** | `https://quote-saver.bycsi.com/orderbook/linear/{SYM}/{YYYY-MM-DD}_{SYM}_ob200.data.zip` (before 2025-08-21: `ob500`) | 1,443 daily BTCUSDT files, 2023-01-18 to 2026-12-30, none missing. Downloaded and parsed one BTC and one DOGE day. BTC day 207 MB | JSON lines: one snapshot, then changes. Fields `ts`, `cts`, `b`, `a`, `u`, `seq`; size 0 deletes a level. About every 100 ms |
| Bybit trades | `https://public.bybit.com/trading/{SYM}/{SYM}{YYYY-MM-DD}.csv.gz` | Downloaded 2026-12-30 | CSV: time, side, size, price, trade id |
| **OKX L2, 400 levels** | To mid-June 2026: `https://static.okx.com/cdn/okx/match/orderbook/L2/400lv/daily/{YYYYMMDD}/BTC-USDT-SWAP-L2orderbook-400lv-{YYYY-MM-DD}.tar.gz`; from June 2026 the same with `/orderbook/pro/L2/` | Files answer from 2023-02-28 to 2026-12-30; first 0.9 MB of one parsed. 210-700 MB a day | JSON lines, snapshot then updates; price, size, order count. About every 10 ms |
| OKX file index | `https://www.okx.com/api/v5/public/market-data-history?module=4&instType=SWAP&instFamilyList=BTC-USDT&dateAggrType=daily&begin={ms}&end={ms}` | Works. Module 1 trades, 4 = 400 levels, 5 = 5,000 levels | JSON with links; safer than guessing paths |
| Binance futures best bid/ask | `https://data.binance.vision/data/futures/um/daily/bookTicker/{SYM}/{SYM}-bookTicker-{YYYY-MM-DD}.zip` | **Archive stops at 2024-03-30.** 320 daily BTC files from 2023-05-16, no gaps | CSV: update_id, best_bid_price, best_bid_qty, best_ask_price, best_ask_qty, transaction_time, event_time |
| Binance bookDepth | `.../daily/bookDepth/{SYM}/{SYM}-bookDepth-{YYYY-MM-DD}.zip` | 2023-01-01 to 2026-12-31 | **Not a real book:** total depth within 0.2, 1, 2, 3, 4 and 5% of price, every 30 s |
| Binance trades | `.../daily/aggTrades/{SYM}/{SYM}-aggTrades-{YYYY-MM-DD}.zip` | 2026-12-30 present | CSV |
| Tardis, first day of each month | `https://datasets.tardis.dev/v1/{exchange}/{type}/{YYYY}/{MM}/01/{SYM}.csv.gz` with `book_snapshot_25`, `book_ticker`, `incremental_book_L2`, `trades` | Files listed for Binance, Bybit, OKX, Hyperliquid; other days return 401. **Downloads are refused from this machine: "This account has reached its data transfer limit", retry in about 14 days** | CSV in microseconds with exchange and arrival time ([schema](https://docs.tardis.dev/downloadable-csv-files/data-types)) |

Binance's spot daily archive has no order-book folder (only aggTrades, klines and trades). Binance's live futures API answered 451 (restricted location) and Bybit's live API 403 (country block) from this machine. The archives above still work, but live collection or trading from here would not, and the account holder should confirm they are eligible on the venue.

## 6. One-day checks on Bybit, 1 October and 30 December 2026 [mine]

Trained on the first 55% of the day, tested on the last 40%. One day per coin, so a pipeline check, not evidence of an edge. "Gross" is mid to mid on the strongest tenth of signals.

| Coin | Spread | Signal | 1 s, no delay | 1 s, 200 ms | 5 s, 200 ms | 30 s, 200 ms | 60 s, 200 ms |
|---|---|---|---|---|---|---|---|
| BTCUSDT | 0.02 bp | imbalance | 0.54 | 0.27 | 0.39 | 0.49 | 0.59 |
| BTCUSDT | | ridge | 0.50 | 0.26 | 0.55 | -0.09 | -0.68 |
| BTCUSDT | | LightGBM | 0.53 | 0.16 | 0.07 | -0.77 | -0.36 |
| DOGEUSDT | 2.15 bp | imbalance | 0.87 | 0.58 | 1.04 | 1.35 | 1.71 |
| DOGEUSDT | | LightGBM | 0.91 | 0.55 | 0.89 | 0.96 | 0.29 |

- BTC matches the published sizes, which suggests the Bybit files and parsing are sound.
- **Coarse-tick coins move more per signal.** DOGE, whose tick is 100 times larger relative to price, gives two to three times the BTC move. On 1 October 2026 imbalance at 200 ms gave ADA (4.0 bp spread) 0.94 bp at 1 s, 1.67 at 5 s and 1.93 at 30 s; NEAR (2.0 bp) 0.59, 0.95 and 0.86; WLD (1.9 bp) 0.70, 1.23 and 1.02. This fits the tick-size result in [Briola et al.](https://arxiv.org/pdf/2403.09267) and a +0.80 correlation across 25 Indian instruments, all of which still lost money for takers ([ML_Project_2026](https://github.com/aaravsin-1/ML_Project_2026)).
- All of these are far below 10 bp plus the spread, so taking fails. The question was whether resting could work, since the spread there is larger than the maker fee.

**Passive fill test [mine].** One order per side per second at the best price, 200 ms delay, 60 s life. Value is the mid 60 s after the fill against the fill price, in bp, **before fees**. It must exceed +2 to pay the maker fee. "Back" waits for the whole displayed queue to trade and gives no credit for cancellations, so it is pessimistic. "Front" fills on the first trade at the price, so it is optimistic. Bracketed figures are standard errors by hour.

| Coin and day | Spread | Front, all orders | Front, imbalance in favour | Back, all orders | Back, imbalance in favour |
|---|---|---|---|---|---|
| BTC, 30 Dec | 0.02 | -0.42 (0.03) | -0.40 (0.12) | -1.01 (0.07) | -1.07 (0.12) |
| DOGE, 30 Dec | 2.15 | -0.46 (0.09) | 0.00 (0.19) | -2.43 (0.14) | -2.57 (0.18) |
| ADA, 1 Oct | 4.04 | -0.26 (0.10) | +0.20 (0.29) | -3.64 (0.18) | -4.02 (0.32) |
| NEAR, 1 Oct | 1.96 | -0.69 (0.09) | -0.51 (0.26) | -2.26 (0.16) | -2.54 (0.32) |
| WLD, 1 Oct | 1.93 | -1.23 (0.10) | -1.09 (0.16) | -2.67 (0.13) | -2.88 (0.20) |

- No case comes near +2 bp, even from the front of the queue. Adverse selection takes the whole half-spread, usually within one second.
- From the back of the queue, filtering for favourable imbalance does **not** help. It is slightly worse for all five coins, mostly within the noise: fewer orders fill, and most of those fill because the price broke through.
- The BTC result sits close to the published live figure of about -0.8 bp per fill ([2502.18625](https://arxiv.org/pdf/2502.18625v2)), which supports the simulation.
- Limits: one day per coin, orders placed at the best price only, and the exit valued at mid.

**Where coarse ticks are.** I read the first book of 30 December for 847 of the 1,179 USDT names on Bybit that had a file. The median spread was 9.6 bp, and 258 names had a tick of 4 bp or more. Examples with the spread at one tick: ADA 8.2 bp, ONDO 6.8, NEAR 4.4, WLD 4.2. Ticks grow in relative terms when the price falls. Binance tick sizes were not checked.

- One day is too little to train on: LightGBM's R-squared was negative at 5 s and beyond on BTC.

## 7. Recommended experiment

**Question:** is there any coin and horizon where a book forecast, after 200 ms, is large enough to pay a round trip? Answer this with cheap models before training a network. My one-day tests suggest no for anything up to 60 s, so the run should confirm that over 60 days and put most of its effort into 5-60 minutes. I found no published net-of-fee result at 15-60 minutes.

**Data.** Bybit L2 and trades for BTCUSDT, ETHUSDT, DOGEUSDT, ADAUSDT, NEARUSDT and WLDUSDT. Files answered for all six on 1 October, 15 November and 30 December 2026. Train 1 October to 9 November 2026, validate 10-29 November, sealed test 1-29 December (30 December was already looked at here). Download one day, reduce to a 100 ms top-10 table, delete the raw file. Parsing took 33-70 s per coin-day on a busy core. Repeat on the Binance best bid/ask archive as a second venue, because the trades would go to Binance.

**Features (about 20).** Imbalance at 1, 5 and 10 levels; order-flow imbalance for levels 1-5 over 0.2, 1, 5 and 30 s divided by trailing depth; signed trade volume over 1, 5 and 30 s; spread; past returns over 1, 10, 60 and 300 s; volatility over 60 and 300 s; trade count over 60 s; imbalance averaged over 10 and 60 s.

**Label.** Log mid return from t + 200 ms to t + 200 ms + h, in bp, as regression. No past prices in the label, no class balancing. One decision per second.

**Horizons.** 5, 30, 60, 300, 900 and 3,600 s. The long ones are there because fees are only beatable there.

**Models, in order.** (1) zero forecast; (2) level-1 imbalance alone; (3) ridge; (4) LightGBM, depth 4, 15 leaves; (5) only if gate 1 passes, a small network on 10-level order flow (20 channels x 100 steps, two causal convolutions, LSTM 64, one output per horizon), three seeds; (6) raw-book DeepLOB as a control.

On this CPU, under load from other jobs, the paper-size DeepLOB trained at about 100 samples a second and the notebook version at 26 [mine]. At 200,000 samples an epoch the smaller one needs roughly half an hour per epoch. Do not train on every row.

**Costs.** Taker: 5 bp plus half the spread, filled at the price 200 ms later. Maker: 2 bp, joined at the back of the queue after 200 ms, filled only when trades consume the whole queue ahead or price trades through, no credit for cancellations. Report maker/maker, maker/taker and taker/taker. Book unfilled orders as missed trades. [hftbacktest](https://github.com/nkaz001/hftbacktest) has queue and latency models.

**Pass rules, fixed before the run**

- **Gate 1, on validation.** For a coin and horizon, the strongest tenth of forecasts must pass one of these, with the day-resampled 95% lower bound above the line. Taker both ways: mean move above 10 bp plus one spread. Maker: mean value after simulated back-of-queue fills above 2 bp per side, measured from the fill price. Do not use the unfiltered mid move for the maker case, because it ignores which orders fill. If nothing passes, stop and train no network.
- **Gate 2, network against LightGBM.** Daily R-squared difference above zero with a 95% interval excluding zero, in all three seeds. Otherwise keep LightGBM.
- **Final, sealed test, run once.** Net bp per trade after all costs has a day-resampled 95% lower bound above zero; still positive at 1.5 times costs; positive without its best three days; at least 200 trades; deflated Sharpe probability at least 95%, counting every coin, horizon and model tried.
- **Sanity checks.** Shuffled labels score zero, and a planted future feature is caught.

**Expected outcome.** Everything at 60 s and below should fail gate 1, including coarse-tick coins, on the evidence in sections 3 and 6. The 5-60 minute horizons are open but unpromising: published R-squared is already about zero at 1 and 10 minutes. This is my judgement, not a result. The likely outcome is no network trained and a clear reason recorded.

**Fallback worth testing either way.** Use imbalance to time orders another strategy already wants: rest when the book leans your way, cross when it is about to move away. Compare cost per side with crossing at once. Pass if it saves at least 1 bp per side with the 95% lower bound above zero. One project reports savings of 0.31-0.67 bp against an even schedule on Indian stocks ([ML_Project_2026](https://github.com/aaravsin-1/ML_Project_2026)) [repo]; I found no crypto equivalent at retail fees.

## 8. What is missing or unverified

- Kolm et al.'s R-squared tables and their simple-baseline comparison: not accessible.
- No study found that tests order-book features at 15-60 minutes net of fees.
- No published study found on maker profitability in coarse-tick perpetuals at a 2 bp maker fee. My own check covers one day per coin.
- Several of the best crypto numbers come from single-author repositories and a paid newsletter. They agree with each other and with the peer-reviewed live experiments, but none is peer reviewed.
- Bieganowski and Slepaczuk's fee rate is not stated.
- Fees of 5 and 2 bp come from the brief and from studies quoting Binance. I did not open Binance's fee page. Bybit's own fees were not checked.
- Whether Bybit or OKX results carry over to Binance is untested here.
