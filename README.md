# crypto-backtest-lab

[![tests](https://github.com/surfgtho-tech/crypto-backtest-lab/actions/workflows/tests.yml/badge.svg)](https://github.com/surfgtho-tech/crypto-backtest-lab/actions/workflows/tests.yml)

A hands-on lab for building and **honestly testing** crypto trading strategies in Python, one stage at a time: from downloading market data to mining, validating and combining strategies into a portfolio, then testing sentiment and macro filters on it, running it live with fake money (paper trading), auditing it with statistics that discount luck, watching it with Telegram alerts, letting it improve itself only with proof, protecting it with circuit breakers, and trading on the exchange's demo account, with real money locked behind seven gates.

> **Educational project.** Up to stage 10 it only reads public market data and simulates trades. Stage 11 sends orders to the exchange's demo account, with fake money. Stage 12 can trade real money only after seven gates pass, with hard caps, and it ships switched off. API keys stay in files you create outside the project and are never shown. Nothing here is financial advice.

🇧🇷 Versão em português: [LEIA-ME.md](LEIA-ME.md)

## Roadmap

| Stage | What it does | Status |
|---|---|---|
| 1. `data_download` + backtest | Download historical candles and simulate a strategy candle by candle | ✅ Done |
| 2. `mine_strategies` | Test thousands of strategy and parameter combinations automatically | ✅ Done |
| 3. `retest_funnel` | Re-test the best ones on data they have never seen, to filter out luck | ✅ Done |
| 4. `portfolio_run` | Combine the survivors into a portfolio | ✅ Done |
| 4b. Context filters | Test sentiment and macro brakes on that portfolio | ✅ Done |
| 5. `deploy_paper` | Run live with fake money (paper trading) | ✅ Done |
| 6. Statistical base | Is the edge real? Walk-forward, deflated Sharpe, Hansen's test and Monte Carlo | ✅ Done |
| 7. More data and ideas | Top 20 coins on OKX, derivatives and macro data, new kinds of strategy | ✅ Done |
| 8. Radar | What the strategies under watch are doing now, with their odds, sent to Telegram | ✅ Done |
| 9. Self-improvement | Monthly re-mining; a new rule replaces the old one only with out-of-sample proof | ✅ Done |
| 10. Circuit breakers | Loss limits per day, week and month; position size from volatility | ✅ Done |
| 11. Demo account | Real orders on the exchange's demo account (OKX), still with fake money | ✅ Done |
| 12. `exec_status` | Trade for real, small, with hard loss limits; locked behind seven gates | ✅ Done (locked) |

## Stage 1: what's inside

- **Data download** (`robo/dados.py`): public OHLCV candles through [ccxt](https://github.com/ccxt/ccxt), with automatic fallback (Binance → Bybit → OKX), an incremental CSV cache that only fetches what is missing, and only *closed* candles. Each request window is sized to the exchange's own limit, so there are no gaps.
- **Backtest engine** (`robo/backtest.py`): signals on the candle close, orders on the **next candle's open** (no look-ahead), fees and slippage on every order, an intrabar stop-loss (a gap below the stop fills at the open, the worse price) and a **buy & hold benchmark** paying the same costs.
- **Strategy** (`robo/estrategias.py`): EMA crossover (20/50) with an 8% stop-loss.
- **HTML report** (`robo/relatorio.py`): one self-contained file with equity and drawdown curves, the latest trades on the price chart, a monthly heatmap, every trade and plain-language takeaways. Light and dark mode, keyboard-accessible charts and a table view for every chart.

## First results (real data)

Binance, 4h candles, 1 Jan 2023 → 19 Dec 2026, 1,000 USDT per pair, 0.10% fee + 0.05% slippage per order.

| Pair | Strategy | Buy & hold | Max drawdown (strategy / buy & hold) | Trades | Win rate |
|---|---:|---:|---:|---:|---:|
| BTC/USDT | +93.1% | +184.7% | −35.5% / −66.3% | 75 | 31% |
| ETH/USDT | −19.2% | +30.3% | −54.5% / −73.3% | 83 | 25% |
| SOL/USDT | +390.9% | +505.2% | −49.4% / −81.2% | 79 | 37% |
| BNB/USDT | −28.7% | +84.3% | −61.5% / −69.2% | 88 | 28% |
| DOGE/USDT | +204.4% | −28.8% | −56.8% / −91.0% | 73 | 26% |
| **All five together** | **+128.1%** | **+155.2%** | **−45.5% / −75.1%** | 398 | 29% |

What the numbers say:

- The strategy made money but **lost to simply buying and holding**. Only 1 of the 5 pairs beat buy & hold.
- It **cut the drawdowns on every pair** (BTC: −35% instead of −66%). In 2026, when the five coins fell 46–57%, it still finished the year positive on BTC (+13.7%) and SOL (+18.9%).
- **Profits are concentrated in a few trades.** On BTC the 3 best trades produced 180% of the total profit, so the other 72 trades lost money combined. DOGE's whole result came from 2024.
- The win rate is low (29%), with losing streaks of up to 15 trades in a row. That is typical of trend following, and hard to live with in real life.
- **Fees** cost 1,543 USDT in total.

Conclusion: not worth real money as it is. Finding out whether a better version exists, and whether it is real or just luck, is the job of stages 2 and 3.

## Stage 2: strategy mining

- **Three strategy families** (`robo/estrategias.py`): EMA crossover (optionally with a 200-period trend filter), a breakout strategy (buy on a close above the N-candle high, sell below the M-candle low) and RSI mean reversion, each with stop-loss variants.
- **4,720 combinations by default** (472 per pair, 5 pairs, 4h and 1d candles), mined in well under a minute thanks to indicator caching and a faster engine loop.
- **Train / hold-out split**: mining only sees data up to `FIM_DO_TREINO` (30 Jun 2025). Everything after that is held out, untouched, for stage 3. A test guarantees that changing prices in the hold-out period changes nothing in the mining.
- **Risk-adjusted score**: annual return ÷ max drawdown (Calmar-style), compared with the buy & hold score over the same period. Combinations with fewer than 20 trades are discarded as too small a sample.
- **An overfitting guard**: each combination's *robust score* is the median of its own score and its grid neighbours' (one step up or down in each parameter). Isolated peaks, with a great score but poor neighbours, are flagged as likely luck and never selected.
- **Candidates for stage 3**: the top 10 by robust score, at most 3 per pair and 2 per strategy type, saved to `resultados/candidatas_etapa2.json`.
- **Report** (`robo/relatorio_etapa2.py`): a summary per pair and candle size, the candidates, the raw top-20 ranking with isolated-peak warnings, and heatmaps of the EMA grid that show the "terrain" around the best settings.

### Stage 2: first results (real data)

Binance, training period 1 Jan 2023 → 30 Jun 2025. Everything after that is held out, untouched, for stage 3.

| | |
|---|---:|
| Combinations tested | 4,720 |
| Discarded, fewer than 20 trades | 2,625 |
| Profitable (of the 2,095 valid ones) | 1,744 (83%) |
| Better risk-adjusted score than buy & hold | 403 (19%) |
| Higher raw return than buy & hold | 256 (12%) |

What the numbers say:

- **A bull market flatters everything.** Buy & hold made +546% on BTC and +1,448% on SOL in this window, so 83% of the combinations made money, but few beat simply holding. **Not a single combination beat buy & hold on BTC.**
- **Beating buy & hold is easier where buy & hold was bad.** DOGE, with deep drawdowns, accounts for 256 of the 403 combinations above buy & hold.
- **The EMA crossover dominates:** 372 of the 403, and the 4 best candidates all use the 200-candle trend filter on 4h candles.
- **Daily candles are too slow for a 2.5-year window:** 94% of the daily combinations made fewer than 20 trades.
- **None of the top 20 raw scores is an isolated peak.** The best settings sit on plateaus: a good sign, but not proof.

The 10 candidates sent to stage 3 (score = annual return ÷ max drawdown, robust score = median with the grid neighbours):

| # | Pair | Candles | Strategy | Robust score | Score | Buy & hold score | Return | Buy & hold | Max drawdown | Trades |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | SOL/USDT | 4h | EMA 15/50 + 200 trend filter, 5% stop | 4.21 | 5.53 | 3.02 | +852.9% | +1,448.1% | −26.5% | 31 |
| 2 | SOL/USDT | 4h | EMA 10/50 + 200 trend filter, 5% stop | 4.00 | 4.76 | 3.02 | +762.5% | +1,448.1% | −28.8% | 37 |
| 3 | DOGE/USDT | 4h | EMA 10/20 + 200 trend filter, 8% stop | 3.04 | 3.59 | 0.57 | +549.8% | +134.5% | −31.1% | 49 |
| 4 | DOGE/USDT | 4h | EMA 10/30 + 200 trend filter, 12% stop | 2.92 | 2.92 | 0.57 | +482.1% | +134.5% | −35.1% | 37 |
| 5 | SOL/USDT | 1d | Breakout 10/5, 8% stop | 2.41 | 1.73 | 3.35 | +276.3% | +1,448.1% | −40.4% | 28 |
| 6 | BTC/USDT | 4h | EMA 15/150, 5% stop | 2.38 | 2.25 | 3.63 | +229.1% | +545.8% | −27.2% | 25 |
| 7 | BTC/USDT | 1d | RSI 7: buy < 30, sell > 50, no stop | 2.35 | 2.45 | 3.96 | +97.4% | +545.8% | −12.8% | 20 |
| 8 | BTC/USDT | 1d | RSI 7: buy < 30, sell > 60, 8% stop | 2.31 | 2.26 | 3.96 | +135.4% | +545.8% | −18.2% | 24 |
| 9 | BNB/USDT | 4h | RSI 21: buy < 35, sell > 70, 12% stop | 1.34 | 1.63 | 1.16 | +156.5% | +165.9% | −28.2% | 23 |
| 10 | BNB/USDT | 4h | RSI 21: buy < 35, sell > 60, 12% stop | 1.19 | 1.48 | 1.16 | +120.8% | +165.9% | −25.2% | 32 |

Only 6 of the 10 beat buy & hold's score even in training; the BTC ones and the SOL breakout are there because their neighbourhoods are solid, not because they beat holding. Stage 3 will show which of them survive on data they have never seen.

## Stage 3: retest funnel

- **Out-of-sample test** (`robo/funil.py`): every stage 2 candidate is re-tested only on the hold-out period (after 30 Jun 2025), data it has never seen. Indicators use the full history up to each candle, as a live bot would, but the account starts flat on the first hold-out candle and only trades there.
- **Two benchmarks**: buy & hold over the same period with the same costs, and **300 random bots** per candidate, with the same number of trades, the same holding time and the same stop, entering on random candles (never overlapping, and seeded so every run draws the same bots). Beating them separates skill from a favourable market.
- **The funnel**, configurable in `config.py`: profitable in the hold-out period → better risk-adjusted score than buy & hold → max drawdown within 35% → at least 8 trades → beats at least 80% of the random bots. The survivors are saved to `resultados/sobreviventes_etapa3.json` for stage 4.
- **Report** (`robo/relatorio_etapa3.py`): the funnel counts, a training vs hold-out table (including how much of its training score each candidate kept) and a section per candidate with every criterion, its equity and drawdown curves and its trades.

### Stage 3: first results (real data)

Hold-out period: 1 Jul 2025 → 19 Dec 2026, about 18 months that no candidate had seen. It turned out to be a bear market: buy & hold lost between 30.8% (BNB) and 69.6% (DOGE).

Funnel: **10 → 2 → 2 → 2 → 2 → 2**. Only 2 candidates made money, and those 2 passed every other test too.

| # | Pair | Candles | Strategy | Score: training → hold-out | Return | Buy & hold | Max drawdown | Trades | Beat random bots | Verdict |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|---|
| 1 | SOL/USDT | 4h | EMA 15/50 + 200 trend filter, 5% stop | 5.53 → 1.82 | +63.7% | −61.2% | −21.9% | 10 | 99% | ✅ Survived |
| 2 | SOL/USDT | 4h | EMA 10/50 + 200 trend filter, 5% stop | 4.76 → 0.88 | +38.4% | −61.2% | −28.1% | 18 | 97% | ✅ Survived |
| 3 | DOGE/USDT | 4h | EMA 10/20 + 200 trend filter, 8% stop | 3.59 → −0.45 | −33.0% | −69.6% | −52.8% | 21 | 29% | ❌ Lost money |
| 4 | DOGE/USDT | 4h | EMA 10/30 + 200 trend filter, 12% stop | 2.92 → −0.58 | −37.6% | −69.6% | −47.0% | 18 | 24% | ❌ Lost money |
| 5 | SOL/USDT | 1d | Breakout 10/5, 8% stop | 1.73 → −0.35 | −25.3% | −62.8% | −51.8% | 14 | 36% | ❌ Lost money |
| 6 | BTC/USDT | 4h | EMA 15/150, 5% stop | 2.25 → −0.30 | −14.2% | −56.0% | −33.3% | 16 | 57% | ❌ Lost money |
| 7 | BTC/USDT | 1d | RSI 7: buy < 30, sell > 50, no stop | 2.45 → −0.66 | −52.6% | −57.4% | −60.9% | 12 | 7% | ❌ Lost money |
| 8 | BTC/USDT | 1d | RSI 7: buy < 30, sell > 60, 8% stop | 2.26 → −0.66 | −55.2% | −57.4% | −64.2% | 24 | 1% | ❌ Lost money |
| 9 | BNB/USDT | 4h | RSI 21: buy < 35, sell > 70, 12% stop | 1.63 → −0.58 | −47.3% | −30.8% | −61.4% | 15 | 1% | ❌ Lost money |
| 10 | BNB/USDT | 4h | RSI 21: buy < 35, sell > 60, 12% stop | 1.48 → −0.65 | −49.5% | −30.8% | −57.1% | 17 | 3% | ❌ Lost money |

All 8 rejected candidates lost money; 7 of them also fell more than 35% from their peak, and none came near the 80% bar against the random bots (the best managed 57%).

What the numbers say:

- **Only one idea survived, not two.** Both survivors are the same SOL 4h trend-following rule with a different fast EMA, and they share their biggest trades (same entries on 6 Jul 2025 and 17 Aug 2026, same stop on 25 Aug 2025).
- **Staying out was most of the defence.** The 200-candle trend filter kept #1 in the market only 20% of the time, and fully out for 162 days (9 Oct 2025 → 21 Mar 2026) while SOL fell from about 219 to about 90 USDT.
- **But the timing mattered too.** The random bots spend the same time in the market, with the same stop, and #1 beat 99% of them: its entries were better than chance, not just its exposure.
- **The profit rests on a few trades.** #1 won 5 of its 10 trades; its best one (17 Aug → 10 Sep 2026, +32.7%) made 58% of the profit, and its two best made 88%. For #2, the two best trades made 123% of its profit, so the other 16 lost money together.
- **Buying dips was the worst idea in a falling market.** The four RSI candidates lost 47–55% and beat only 1–7% of the random bots, so their entries were worse than random. The BNB ones lost more than simply holding BNB.
- **Training scores shrink on new data.** The survivors kept 33% and 19% of their training score. That decay is normal, and it is the reason this stage exists.
- **A caveat on luck.** With 10 candidates, the chance that at least one beats 99% of the random bots by pure luck is roughly 1 in 10. A good sign, not proof, so the next stages use fake money before any real money.

## Stage 4: portfolio

- **From survivors to ideas** (`robo/carteira.py`): survivors whose daily results move together (correlation ≥ 0.70, configurable) are the same idea with slightly different numbers, so only one stays: the one with the best robust score in training, so the choice does not depend on the hold-out period.
- **Each idea on every coin**: the same rule, with the same numbers (nothing re-tuned), is tested on every pair in `config.py` over the hold-out period, against buy & hold and the same random bots as stage 3. If it only works on the coin it was picked on, luck becomes a likelier explanation. Its training result on each coin is shown too, computed exactly as stage 2 does.
- **Equal-weight portfolio**: the capital is split equally across every idea × coin combination (the "slices"), each one a separate account with no rebalancing. No coin is added or dropped by looking at hold-out results, so the portfolio is not cherry-picked.
- **Two benchmarks**: the same money all in the best survivor, and buy & hold of the same coins with the same split.
- **Report** (`robo/relatorio_etapa4.py`): the three accounts side by side (return, annual return, max drawdown, score, worst month, months up, time invested), their equity and drawdown curves, the idea on each coin, what each slice added or lost, a monthly heatmap, a correlation matrix and a section per slice with its trades. The portfolio is saved to `resultados/carteira_etapa4.json` for stage 5.
- **A caveat the report prints**: stage 3 already used the hold-out period to pick the survivors, so for the coin each one was picked on, that period is no longer a surprise test and its result there is optimistic. On the other coins the rule is tested for the first time. The real test is stage 5, on data that does not exist yet.

Results of the first run on real data: coming soon.

## Stage 4b: sentiment and macro filters

Four brakes are tested on the stage 4 portfolio. Each one can only **cancel** a buy, never create one, and selling stays the same:

| Filter | Data | Blocks a buy when |
|---|---|---|
| Extreme greed | [Crypto Fear & Greed Index](https://alternative.me/crypto/fear-and-greed-index/) (alternative.me, daily since 2018) | the index is above 75 |
| Extreme fear | same index | the index is below 25 |
| Bitcoin trend | BTC daily candles from the same exchange | BTC closed at or below its 200-day average |
| Nasdaq trend | [NASDAQCOM](https://fred.stlouisfed.org/series/NASDAQCOM) from FRED (St. Louis Fed) | the Nasdaq closed at or below its 200-session average |

- **No look-ahead** (`robo/contexto.py`): a daily value only counts from 00:00 UTC of the next day, so a 4h decision never uses a Nasdaq close or an index value that was not public yet. Both sources are free, need no API key, are cached in `dados/` and also work offline.
- **Three tests to pass** (`robo/filtros.py`): the filter must raise the portfolio score in training **and** in the hold-out period, and beat 80% of 200 **fake filters**: the same filter's on/off sequence rotated in time inside the hold-out period, which blocks the same number of days, just on the wrong days. If the real filter does not beat them, its effect was calendar luck.
- **One choice for stage 5**: among the filters that pass, the one with the best hold-out score is saved in `resultados/filtros_etapa4b.json`; if none passes, stage 5 runs the rule with no filter.
- **Report** (`robo/relatorio_etapa4b.py`): every filter side by side (days blocked, training and hold-out scores, result, drawdown, placebo percentile, verdict), the portfolio with each filter in both periods, and a section per filter with its checks, each coin with and without it, and the data it reads (index with its limit, or price with its average).
- **Caveats the report prints**: the hold-out period was already used by stage 3, so it is no longer a surprise test, and with 4 filters tried one can pass by luck. The final test is stage 5.

Results of the first run on real data: coming soon.

## Stage 5: paper trading

The stage 4 portfolio (with the stage 4b filter, if one passed) runs live on real public prices and trades in a fake account. The goal is not profit: it is to check that the robot does live exactly what the backtest says it would, before any exchange account is involved.

- **Rounds** (`etapa5.py`): each round downloads the candles that closed since the last one, makes the decisions and saves them. Option `5s` (or `--sempre`) keeps it on, with a round every hour at :05. If the internet is down, that round is skipped and retried an hour later. On Windows the PC is asked not to sleep while it runs, the same request a video player makes, and no setting is changed.
- **The backtest's rules, live** (`robo/paper.py`): a signal on a candle's close executes on the next candle. If the robot is on when that candle opens, the order uses the live price at that moment; if it was off, the order is recovered at the candle's open, as in the backtest. The stop is checked against each candle's low and anchored to the candle's open, so a live fill price cannot move it.
- **The fake account lives outside the project** (`~/robo-cripto-paper/conta.json` by default), so downloading a new version of the project or deleting `resultados/` does not lose months of paper trading. Writes are atomic, a lock stops two rounds from running at once, and each round is logged to `registro.txt`. `--recomecar` keeps the old account under a dated name and starts a new one.
- **Live vs backtest reconciliation**: every round, the backtest runs again on the same candles from the account's first day and every buy and sell is compared. A difference is flagged in the report with the candle and the order.
- **A checklist for the exchange demo account**: at least 90 days running, 10 closed trades, live matching the backtest, 90% of orders placed live (the robot was on when they were due), and live prices on average within the slippage the backtest already assumes. These check the machinery, not profit, and the thresholds are in `config.py`. The stage 3 survivors trade rarely, so this takes months.
- **Report** (`robo/relatorio_etapa5.py`): the account against the backtest and buy & hold on the same candles, open positions with their stops, closed trades (placed live or recovered), each live order against the candle's open with its delay, and each slice. Times follow the PC's clock.

## Stage 6: statistical base (the robot audits itself)

Testing thousands of combinations always finds one that looks brilliant. Stage 6 measures how much of that brilliance luck alone explains, whether the method of choosing works on new data again and again, and how much the portfolio can lose in a year:

- **The return matrix** (`robo/matriz.py`): every stage 2 combination runs the whole history once, day by day, like a robot that was never switched off. Up to the day before the end of training, each column matches stage 2's mining exactly (tested), and any period can then be measured without running a backtest again.
- **Luck or edge?** (`robo/estatistica.py`): the combinations tested are converted into independent bets using their average correlation, ρ + (1 − ρ)·N. The **deflated Sharpe ratio** (Bailey & López de Prado, 2014) gives each stage 2 candidate the probability that its Sharpe is real after discounting the best-of-N effect. **Hansen's SPA test** (2005), with White's Reality Check alongside, bootstraps 1,000 alternative histories (stationary bootstrap, blocks of about 10 days) to check whether the best combination beats a passive position with the same market exposure by more than luck explains.
- **Walk-forward** (`robo/walkforward.py`): the whole method is repeated every 3 months, choosing with stage 2's own rules from the previous 12 months only, and the out-of-sample segments are joined into one honest curve, switching costs included. It is compared with buy & hold and with 500 runs of the same process choosing at random.
- **Monte Carlo**: 10,000 one-year paths of the stage 4 portfolio, built from blocks of its days, give the spread of yearly results and drawdowns. The 1-in-20 drawdown is saved in `resultados/estatistica_etapa6.json` for the circuit breakers.
- **Report** (`robo/relatorio_etapa6.py`): a five-item confidence checklist, each candidate's chance of being real with and without discounting the tests, where luck alone reaches against the best combination, the walk-forward curve with window by window results, and the Monte Carlo spreads. Thresholds are in `config.py`.

**First run on real data (5 coins, 22 Dec 2026): 2 of 5.** 4,720 combinations were worth about 1,421 independent bets, and luck alone would give the best of them an annual Sharpe of 1.85. The best rule (SOL 4h, EMA 15/50 with a 200 trend filter) had 1.91, so after discounting the tests it has a 54% chance of being real; Hansen's p was 0.80. On new data the method made +9.0% against −15.4% for buy & hold, but choosing by score lost to 87% of random choices: the gain came from sitting out the fall, not from choosing well. The risk passed (a 1-in-20 year falls 30%, inside the 35% limit). This is why stage 7 tests fewer ideas on more coins and more years.

## Stage 7: more data and ideas (the coin basket)

Stage 6 showed what was missing: thousands of variations on 5 coins could not beat luck. Stage 7 goes the other way: **few ideas with a research basis, on more coins and more years of data**, and the same audit.

- **The universe** (`robo/universo.py`): the 20 coins with the most 24-hour volume on the exchange the robot will trade on (OKX's EEA entity, `myokx`, MiCA-licensed), in USDC pairs, without stablecoins or wrapped coins. History comes from the longer USDT pairs of the research exchange (USDT and USDC both track the dollar). If OKX does not answer, the research exchange's volume is used and the report says so. Choosing today's biggest coins favours the past, so the fair benchmark is the equal-weight basket of the same coins, which has the same bias.
- **Data**: daily candles since 2021, plus three context series used only after they were published: the VIX (FRED, from the next day), the Fed's broad dollar index (FRED, 10 days later, because it is published with a lag) and the BTC perpetual funding rate (public futures data from Binance, Bybit or OKX, same day).
- **The ideas** (`robo/rotacao.py`): **relative strength** (every Sunday close, hold the top K coins by return over the last L days from Monday's open, optionally only those above their 50-day average), the most documented effect in crypto (Liu, Tsyvinski & Wu, *Journal of Finance*, 2022); and **breakout with abnormal volume** (buy a coin closing at an N-day high with X times its normal volume, exit after H days or at a 10% stop, up to 5 positions). Each can have a context brake: high VIX, a rising dollar or euphoric funding sends relative strength to cash and blocks new breakout entries. 96 combinations in all, each counted as a test.
- **Same engine rules**: decide at the close, execute at the next open, fee and a higher 0.2% slippage on every order, stops checked on the daily low. Tests check that a wild future changes no past value.
- **The stage 6 audit, unchanged**: deflated Sharpe and Hansen's test on 2021 to June 2025, a check of each candidate against the basket in the hold-out period, a walk-forward of the robot choosing by itself every 3 months, and a Monte Carlo of that process. `resultados/estrategias_etapa7.json` keeps the universe, the checklist and what the robot would choose today, for the next stages.

## Stage 8: radar (with Telegram alerts)

The radar says what each strategy under watch is doing right now and what it does at the next open, next to the odds that its edge is real. It describes the tested rules; it is not advice, and while the audit of stages 6 and 7 has not passed every item, every signal is labelled *under watch*.

- **Two sources** (`robo/radar.py`): the stage 9 champion (until stage 9 has run, the strategies stage 7 would choose today), run through the whole history up to the last daily close (what they hold, what they buy or sell at the next open, their stops, the next Sunday review, a context brake that is on), and the positions and pending orders of the stage 5 paper account. If stage 7 has not run in the folder yet, it runs first.
- **The same engine, one day further**: the basket engine now also keeps the decision taken at the last close, so the radar reads the engine's own orders instead of re-implementing the rules. A test walks through the history and checks that what the radar announces for tomorrow is exactly what the backtest does tomorrow.
- **The odds next to each signal**: the deflated Sharpe from stage 6 or 7 when that strategy was audited on its own ("not measured" when it was not), and the audit score (x of 5) at the top of every message.
- **Telegram** (`robo/telegram.py`, standard library only): a message when something changes and one summary a day (from 8:00), silent between 23:00 and 7:00. If Telegram does not answer, the message is retried the next round.
- **The bot key never enters the project**: it lives in a file you create in your user folder (`~/robo-cripto-chaves/telegram.json`), outside the repository and listed in `.gitignore`. The robot never prints it, and any error message that could contain it is masked.
- **Always on**: option `8s` (or `--sempre`) runs the paper trading round, the stage 9 learning (once per daily close) and then the radar every hour at :05, in one window. `8t` sends a test message and `8c` shows your chat id.
- **Report** (`robo/relatorio_etapa8.py`): the signals (as cards on a phone), the exact Telegram message and the alert history.

## Stage 9: self-improvement (champion and challengers)

Markets change, so the choice made in stage 7 should not stay frozen; but re-choosing every month on recent data alone would chase noise. Stage 9 lets the robot change its mind only with proof on data it has never seen:

- **Champion and challengers** (`robo/aprendizado.py`): the *champion* is the set of basket strategies the radar follows. Every 30 days the robot repeats stage 7's choice on the latest 12 months; if the choice changed, it becomes a *challenger*, tracked from the next day alongside the champion.
- **Judged at fixed checkpoints**: at 90, 120, 150 and 180 days of new data. To replace the champion, a challenger must be ahead over its own period, with a stationary-bootstrap p-value on the daily difference below 5% divided by the 4 checkpoints (looking more often gives luck more chances) and by the number of challengers judged that day, and with its drawdown inside the portfolio limit (35%). A challenger with no edge passes by luck at most 1 time in 20, which a test checks by simulation. One that has not proved itself by the last checkpoint leaves.
- **No look-ahead**: each challenger is chosen only with the days before its start and judged only with the days after it; a test rewrites a challenger's whole past and gets the same verdict.
- **History and rollback**: every change of champion is logged with its reason, and option `9v` (or `--voltar`) puts the previous champion back (doing it again undoes it). The state lives next to the paper account (`~/robo-cripto-paper/aprendizado.json`), so a new version of the project does not erase it.
- **Automatic**: option `8s` runs paper trading, this stage (once per daily close) and the radar every hour. The radar follows the champion, and a new challenger, a change of champion or a rollback reaches Telegram.
- **Report** (`robo/relatorio_etapa9.py`): the champion with its curve on new data against the basket, each challenger with its days, results, last p-value and next checkpoint, the closed ones, and the history.

## Stage 10: circuit breakers

Statistics say what is likely; circuit breakers decide what happens when the unlikely arrives. Like the basket strategies, they look at each daily close (00:00 UTC) and decide for the next day (`robo/disjuntores.py`):

- **Day, week and month loss limits** (5%, 10% and 15% by default; a crypto basket loses 3% in a day too often for that to mean anything): no new buys the next day, or until the end of the week or month. No strategy that is out enters; one already invested keeps its stops and exits, and may switch coins with the same money. A pause lasts until its end even if the account recovers.
- **The stop**: if the account falls from its peak by more than the Monte Carlo's 1-in-20-years drawdown (stage 6 for the paper account, stage 7 for the basket), or the portfolio limit, whichever comes first, it sells everything and stays stopped until you switch it back on (option `10r`, with a typed confirmation). A fall like that was unlikely if the edge was still there: it is a sign that something changed.
- **A kill switch**: option `10p` creates `PARAR.txt` in the paper folder and everything stops at once.
- **Position size from volatility**: each coin is held at its normal size times the target volatility (60% a year) divided by its last 30 days' volatility, between 25% and 100%.
- **On history** (`etapa10.py`): the breakers run day by day over the basket champion's history, using only what was known each day, against the same strategies without them and with only the pauses and the sizing. The report says when a part changed nothing (strategies that are almost always invested are barely touched by pauses) and what the stop costs: protection from an edge that is gone, at the price of missing a rebound.
- **Now**: the paper account is watched every round (option `8s`), the state is saved next to it, and the radar shows it and sends any change to Telegram. The paper account itself keeps mirroring the backtest; the demo account (stage 11) will obey the breakers.

## Stage 11: the OKX demo account

The same robot now sends real orders to OKX's simulated trading environment, with fake money. This is where what paper trading cannot show appears: the exchange's order rules, real fills, fees and balances.

- **Locks** (`robo/corretora.py`): demo mode (OKX's `x-simulated-trading: 1` header, on the EEA host) is always switched on and checked before every order; a demo key does not work on a real account, nor the other way round. The key lives in a file you create in your user folder (`~/robo-cripto-chaves/okx_demo.json`) and is never printed; every error message is masked.
- **From the champion to orders** (`robo/execucao.py`): after each daily close, the same simulation as the radar says what each champion strategy holds and does at the next open. The account combines them in equal parts and sizes each coin by its volatility. Orders go out only after a new close, on a stop or when the breakers stop the robot: sells first, then buys with the cash actually received; differences under 2% of the account are skipped, exchange minimums and precision are respected, and the dust left after selling everything is set aside. A test checks that the target matches what the radar announces.
- **Breakers on the demo account itself**: the day, week and month losses, the stop and `PARAR.txt` are measured on the demo account's own closes. During a pause, buys never exceed what was sold in the same round; when stopped, it only sells.
- **Bookkeeping**: every fill is recorded with its average price, fee and slippage against the price at the decision, and the robot's book is checked against the exchange balances every round (if the exchange has less, the robot believes it and warns). A refused order is retried for up to 3 rounds and recorded with the exchange's reason.
- **The gate for stage 12** ("Ready for real money?"): at least 60 days running, 20 orders executed, at most 5% refused, average slippage within the backtest's, balances matching for 30 days, and the demo account within 3 points of the backtest of the same strategies. These check the machinery, not profit.
- **Automatic**: once the key file exists, option `8s` also runs the demo account every hour, and the radar shows its value, breakers and orders. Option `11t` checks the key, the demo mode and the balance without sending any order.

## Stage 12: real money (`exec_status`), locked

The same code as the demo account, on a real account, behind seven gates that must all be green before any real order goes out (`etapa12.py`):

1. `REAL_HABILITADO = True` in `config.py` (it ships as `False`);
2. the basket audit (stage 7) passing all 5 items;
3. the paper trading checklist (stage 5) all green;
4. the demo account checklist (stage 11) all green;
5. a real key file (`~/robo-cripto-chaves/okx_real.json`, read and trade permissions only, never withdrawal);
6. a typed confirmation that contains the cap (`EU ENTENDO O RISCO DE PERDER 100 USDC`), asked again if the cap changes;
7. the real account's breakers not stopped and no `PARAR.txt`.

Even then, the robot never manages more than `CAPITAL_MAXIMO_REAL` (100 USDC by default; the code refuses more than 1,000), no buy exceeds `ORDEM_MAXIMA_REAL` (25 USDC; larger buys go out in parts over the next rounds), and the breakers apply as on the demo account, with demo mode required to be **off**. Getting out is always possible: with `PARAR.txt` or a breaker stop, the robot sells everything even if another gate is red. If a gate turns red with positions open, it stops sending orders and warns (in the console, the status page and Telegram). Option `12s` shows the gates without sending anything, `12c` takes the typed confirmation. This is a tool with locks, not advice: the decision to switch it on is yours.

## How to run

**Windows:** install Python 3.10+ from [python.org](https://www.python.org/downloads/), download this repository (*Code → Download ZIP*, then extract it) and double-click `rodar_windows.bat` and type the stage number (1, 2, 3, 4, 4b, 5, 5s, 6, 7, 8, 8s, 8t, 8c, 9, 9v, 10, 10p, 10r, 11, 11t, 12, 12s or 12c). The launcher finds Python even when it is not on the PATH, creates a virtual environment in `.venv`, installs the dependencies and runs the stage. The report opens in the browser. `5s` keeps paper trading on, one round per hour, while the window stays open; `8s` keeps paper trading, the learning, the breakers, the demo account (once its key exists), the real account (only if `REAL_HABILITADO` is on and every gate is green) and the radar on together; `10p` stops everything at once.

**Mac / Linux:** `sh rodar_mac_linux.sh`

Everything you would want to change (pairs, candle size, dates, costs, strategy parameters, the mining grid) is in [`config.py`](config.py). Use `--offline` to re-run on the data already downloaded.

## Quality and testing

The project is covered by **349 automated tests** in [`testes/`](testes), run by GitHub Actions on every push:

- **Unit tests with hand-computed expectations**: next-open execution, fees, slippage, stop fills, gaps below the stop, positions still open at the end, buy & hold costs.
- **An independent re-implementation** of the same rules, cross-checked on random price data.
- **No-look-ahead property tests** for the engine and every strategy: changing future prices must not change anything before them.
- **A hold-out guarantee**: changing prices after the training cut-off must not change a single mining result.
- **Indicator checks**: the RSI against a hand-written loop implementation, the breakout against hand-built candles, the trend filter against its own definition, and the robust score against an isolated peak and a plateau.
- **A fake exchange** that reproduces real API quirks (the candle still forming, per-request limits, newest-first windows, network failures, coins listed after the start date), so the download tests run offline.
- **Stage 3 checks**: a flat start in the hold-out period, indicators warmed up on past data only, the buy & hold entry candle, random bots that never overlap and are reproducible, and the funnel applied in order.
- **Stage 4 checks**: grouping by correlation (and the threshold that decides it), the training result matching stage 2's mining exactly, the rule reaching every coin with the same numbers, a hand-computed portfolio sum (a slice that starts later keeps its money in cash), a one-slice portfolio equal to the slice itself, and the wording in singular and plural.
- **Stage 4b checks**: parsing both data sources as they really answer (including FRED's missing days), a daily value reaching only the decisions after it was published, a filter that always allows changing nothing and one that always blocks leaving no trades, every filtered buy coming from a real signal on an allowed candle, fake filters that keep the number of blocked days, and results matching stages 2 and 3 exactly when no filter is on.
- **Stage 5 checks**, against a fake exchange whose clock moves forward and whose live price differs from the candle's open: the paper account making exactly the backtest's decisions round after round, the robot switched off for a while and recovering its orders at the candle's open, a second round in the same hour changing nothing, a stop hit and a stop gapped through, a missing live price, a tampered trade caught by the reconciliation, the always-on loop surviving an internet outage, the account lock, and every checklist state.
- **Stage 6 checks**: the return matrix matching stage 2's mining to 12 significant digits, positions left open at the end without a forced sale, the expected maximum Sharpe against simulation, Hansen's test calling pure noise an edge in at most 6 of 40 trials and finding a planted one, a good combination passing alone and failing among 500 noise ones, the walk-forward never looking ahead (a wild future changes no choice), picking only a planted plateau of real edge and beating 95% of random picks, and switching costs computed like the engine.
- **Stage 7 checks**: the basket engine against hand-computed fills, fees, stops and time exits, a wild future changing no past value, context brakes switching on only after publication (the VIX the next day, the dollar 10 days later), the universe leaving out stablecoins, perpetuals, inactive markets and other quote currencies, the fallback when OKX does not answer, and funding downloaded in batches with a fallback exchange.
- **Stage 8 checks**: what the radar announces for tomorrow matching what the backtest does tomorrow (relative strength on every Sunday of the history, breakout buys, time exits and stops), alerts on a change and once a day, a failed send retried the next round, silent hours, long messages split between lines, Telegram's own error text, a key file saved by Windows Notepad, and the bot key never appearing in the console, the report or the saved state.
- **Stage 9 checks**, on a hand-built return matrix: a planted edge promoted at the first checkpoint and never before it, noise discarded after the last checkpoint, each checkpoint judged once (and one missed while the PC was off never recovered), a stricter threshold with more challengers, a large drawdown blocking a promotion, a challenger's whole past rewritten without changing its verdict, the full rule letting pure noise through in at most about 1 trial in 20, the rollback and its undo, and the radar following the champion and announcing its news once.
- **Stage 10 checks**: week and month boundaries (a Sunday still belongs to its week; December rolls into January), daily closes without the day still open, losses computed by hand, a pause lasting to its end while the account recovers, the longest pause winning, a stop that stays until switched back on, the kill switch beating everything, sizing between its floor and 100%, and on history: a blocked entry left in cash until the strategy's next exit, the stop charging the exit only on what was invested, a calmer account with sizing, and a wild future changing no past day.
- **Stage 11 checks**, against a fake OKX that fills at the last price plus slippage and charges fees in the received coin: demo mode required and checked again before each order, keys never in the console, reports or saved files (even when the exchange's error message contains them), the target matching the radar, sells before buys, the 2% tolerance and exchange minimums, pause and stop limits, fees in either coin, dust set aside, the same decision never traded twice, a refused order retried 3 times, balances reconciled, and the gate's states.
- **Stage 12 checks**: locked by default; each of the seven gates blocking on its own; the confirmation tied to the cap; the cap enforced even with more money at the exchange; buys limited per order and continued in parts; demo mode required to be off; `PARAR.txt` selling everything even with a gate red; a red gate with open positions sending nothing and warning, also on Telegram; the status option sending nothing; `8s` calling stage 12 only when enabled; and the real key never appearing.
- **End-to-end tests** for every stage (download → backtest, mining, funnel, portfolio or filters → report, rounds of paper trading, the statistical audit, the coin basket, the radar with a fake Telegram, the learning as time passes, the breakers stopping and switching back on, the demo account, the locked real account), including stages 2, 3, 4 and 4b run back to back, a data source that is down, plus checks of the data embedded in the reports and of the saved candidates, survivors, portfolio and filters.

```
python -m pip install -r requirements.txt pytest
python -m pytest testes
```

## Project structure

```
config.py            settings (the only file you need to edit)
etapa1.py            stage 1: download + backtest + report
etapa2.py            stage 2: strategy mining on the training period
etapa3.py            stage 3: retest funnel on the hold-out period
etapa4.py            stage 4: portfolio of the survivors on the hold-out period
etapa4b.py           stage 4b: sentiment and macro filters on the portfolio
etapa5.py            stage 5: paper trading rounds, once or every hour
etapa6.py            stage 6: statistical base (luck or edge, walk-forward, Monte Carlo)
etapa7.py            stage 7: the coin basket (universe, context, relative strength, breakout)
etapa8.py            stage 8: the radar, once or every hour together with paper trading
etapa9.py            stage 9: champion and challengers, judged on new data; rollback
etapa10.py           stage 10: circuit breakers now and on history; stop and restart
etapa11.py           stage 11: the OKX demo account, one round or every hour; connection test
etapa12.py           stage 12: real money behind seven gates; status and typed confirmation
robo/dados.py        data download (ccxt), cache, offline mode
robo/estrategias.py  strategies (signals only) and their indicators
robo/backtest.py     backtest engine, metrics, buy & hold, plain-language takeaways
robo/mineracao.py    parameter grid, score, robust score, candidate selection
robo/funil.py        hold-out test, random bots, funnel criteria
robo/carteira.py     ideas by correlation, each idea on every coin, equal-weight portfolio
robo/contexto.py     Fear & Greed and Nasdaq downloads, cached, with next-day availability
robo/filtros.py      the 4 filters, backtests with and without them, fake filters, verdict
robo/paper.py        the fake account: orders live or recovered, stops, reconciliation, checklist
robo/matriz.py       every combination over the whole history, day by day
robo/estatistica.py  Sharpe, deflated Sharpe, Hansen's test, stationary bootstrap, Monte Carlo
robo/walkforward.py  choose with the past, trade the next months, repeat; and the same choosing at random
robo/universo.py     the coins the robot will be able to trade, ranked by volume on OKX
robo/rotacao.py      basket strategies: relative strength and breakout, with context brakes
robo/radar.py        what each strategy under watch holds and does at the next open, with its odds
robo/telegram.py     Telegram messages (standard library only); the key is never shown
robo/aprendizado.py  champion and challengers: monthly choice, checkpoints, bootstrap proof, history
robo/disjuntores.py  loss limits, the stop, the kill switch, sizing from volatility, and their simulation
robo/corretora.py    OKX through ccxt: demo mode required, masked keys, market orders and fills
robo/execucao.py     from the champion's target to orders, fills, dust and balance reconciliation
robo/formato.py      numbers and dates written the Brazilian way
robo/navegador.py    opens the report, and says where it is if the browser stays behind
robo/relatorio.py    stage 1 HTML report
robo/relatorio_etapa2.py  stage 2 HTML report
robo/relatorio_etapa3.py  stage 3 HTML report
robo/relatorio_etapa4.py  stage 4 HTML report
robo/relatorio_etapa4b.py stage 4b HTML report
robo/relatorio_etapa5.py  stage 5 HTML report
robo/relatorio_etapa6.py  stage 6 and 7 HTML report
robo/relatorio_etapa8.py  stage 8 HTML report
robo/relatorio_etapa9.py  stage 9 HTML report
robo/relatorio_etapa10.py stage 10 HTML report
robo/relatorio_etapa11.py stage 11 and 12 account reports
robo/relatorio_etapa12.py stage 12 status page (the gates)
testes/              automated tests (pytest)
```

## Notes

- Code and comments are in Portuguese, my native language; the documentation is in English and Portuguese.
- Built step by step with an AI pair-programmer (Claude), as a hands-on way to learn backtesting and test automation.
