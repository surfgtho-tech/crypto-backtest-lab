# crypto-backtest-lab

[![tests](https://github.com/surfgtho-tech/crypto-backtest-lab/actions/workflows/tests.yml/badge.svg)](https://github.com/surfgtho-tech/crypto-backtest-lab/actions/workflows/tests.yml)

A hands-on lab for building and **honestly testing** crypto trading strategies in Python, one stage at a time: from downloading market data to mining and validating strategies.

> **Educational project.** It only reads public market data and simulates trades. No real money, no exchange account and no API keys are used. Nothing here is financial advice.

🇧🇷 Versão em português: [LEIA-ME.md](LEIA-ME.md)

## Roadmap

| Stage | What it does | Status |
|---|---|---|
| 1. `data_download` + backtest | Download historical candles and simulate a strategy candle by candle | ✅ Done |
| 2. `mine_strategies` | Test thousands of strategy and parameter combinations automatically | ✅ Done |
| 3. `retest_funnel` | Re-test the best ones on data they have never seen, to filter out luck | 🔜 Next |
| 4. `portfolio_run` | Combine the survivors into a portfolio | Planned |
| 5. `deploy_paper` | Run live with fake money (paper trading) | Planned |
| 6. `exec_status` | Trade for real, with hard loss limits | Planned |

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

Results of the first run on real data: coming soon.

## How to run

**Windows:** install Python 3.10+ from [python.org](https://www.python.org/downloads/), download this repository (*Code → Download ZIP*, then extract it) and double-click `rodar_windows.bat` and type the stage number (1 or 2). The launcher finds Python even when it is not on the PATH, creates a virtual environment in `.venv`, installs the dependencies and runs the stage. The report opens in the browser.

**Mac / Linux:** `sh rodar_mac_linux.sh`

Everything you would want to change (pairs, candle size, dates, costs, strategy parameters, the mining grid) is in [`config.py`](config.py). Use `--offline` to re-run on the data already downloaded.

## Quality and testing

The project is covered by **55 automated tests** in [`testes/`](testes), run by GitHub Actions on every push:

- **Unit tests with hand-computed expectations**: next-open execution, fees, slippage, stop fills, gaps below the stop, positions still open at the end, buy & hold costs.
- **An independent re-implementation** of the same rules, cross-checked on random price data.
- **No-look-ahead property tests** for the engine and every strategy: changing future prices must not change anything before them.
- **A hold-out guarantee**: changing prices after the training cut-off must not change a single mining result.
- **Indicator checks**: the RSI against a hand-written loop implementation, the breakout against hand-built candles, the trend filter against its own definition, and the robust score against an isolated peak and a plateau.
- **A fake exchange** that reproduces real API quirks (the candle still forming, per-request limits, newest-first windows, network failures, coins listed after the start date), so the download tests run offline.
- **End-to-end tests** for both stages: download → backtest or mining → report, including a check of the data embedded in the reports and of the saved candidates.

```
python -m pip install -r requirements.txt pytest
python -m pytest testes
```

## Project structure

```
config.py            settings (the only file you need to edit)
etapa1.py            stage 1: download + backtest + report
etapa2.py            stage 2: strategy mining on the training period
robo/dados.py        data download (ccxt), cache, offline mode
robo/estrategias.py  strategies (signals only) and their indicators
robo/backtest.py     backtest engine, metrics, buy & hold, plain-language takeaways
robo/mineracao.py    parameter grid, score, robust score, candidate selection
robo/relatorio.py    stage 1 HTML report
robo/relatorio_etapa2.py  stage 2 HTML report
testes/              automated tests (pytest)
```

## Notes

- Code and comments are in Portuguese, my native language; the documentation is in English and Portuguese.
- Built step by step with an AI pair-programmer (Claude), as a hands-on way to learn backtesting and test automation.
