# 🌅 Morning Brief

**An AI-driven trading-research assistant.** Every morning it scans the US equity market, reasons over the strongest candidates with an LLM, sizes each trade under strict risk rules, and executes them in a paper brokerage account — with a backtester and a capital-constrained portfolio simulator that keep it honest.

> Personal research project. **Paper trading only — not financial advice.** Built to explore one question: *can an LLM's judgment, layered on top of a disciplined mechanical strategy, actually add edge?*

---

## Why this project

Most "AI trading bot" projects are either black boxes or hype. This one is built around two principles a good engineer — and a good trader — should hold:

1. **The LLM reasons; deterministic code does the numbers.** Every price, position size, and P&L figure is computed by tested code — never hallucinated by the model. The LLM's job is synthesis, ranking, and narrative, tightly constrained by hard rules.
2. **Measure before you believe.** A backtester and a budget-constrained portfolio simulator score the strategy honestly. The results are modest — and the project says so, out loud.

---

## Architecture

A funnel: cheap **deterministic screens** widen the field → an **LLM analyst** reasons and ranks → a **deterministic risk engine** sizes and validates → a **portfolio layer** executes (paper) and tracks.

```
                 ┌────────────── deterministic (no LLM) ──────────────┐
  ~200 liquid    │  Screens — 3 discovery lenses                      │
  US stocks  ──▶ │   • technical  — breakouts (SMA20 + recent high)   │
                 │   • catalyst   — earnings calendar                 │
                 │   • macro      — economic events → sector ETFs     │
                 └──────────────────────┬─────────────────────────────┘
                                        │ candidate pool
                                        ▼
                        ┌───────────────────────────────┐
                        │  LLM Analyst (Claude, tools)   │  ranks, writes
                        │  thesis + bear case, ranking   │  a grounded thesis
                        └───────────────┬────────────────┘
                                        ▼
                        ┌───────────────────────────────┐
                        │  Risk engine (deterministic)   │  sizing, net R:R,
                        │  liquidity floor, cost model   │  leverage flags
                        └───────────────┬────────────────┘
                                        ▼
            ┌─────────────────────────────────────────────────┐
            │  Portfolio & execution                          │
            │   • budget-constrained simulator (SQLite)       │
            │   • Alpaca paper broker (bracket orders)        │
            │   • email brief (Resend) + live dashboard       │
            └─────────────────────────────────────────────────┘

  A backtester + an auto-tracker score every idea against real price history.
```

## Components

| Module | Responsibility |
|---|---|
| `screens.py` | Three deterministic discovery lenses over the universe |
| `market_data.py` | Provider adapters (FMP / EODHD) behind one `MarketData` interface |
| `analyst.py` | LLM analyst (Claude tool-use) — ranks, writes thesis + bear case |
| `risk.py` | Deterministic position sizing, net risk/reward incl. costs & slippage |
| `portfolio.py` | Budget-constrained portfolio simulation + strategy backtester |
| `broker.py` | Alpaca paper execution via bracket orders (auto take-profit / stop) |
| `tracker.py` | Auto-simulates the outcome of every idea from EOD price history |
| `journal.py` | SQLite system-of-record: ideas, outcomes, holdings |
| `dashboard.py` · `serve.py` | Self-contained live HTML dashboard |
| `pipeline.py` | Orchestrates the daily run (scheduled via `launchd`) |

## Honest results

Backtested the mechanical breakout strategy over ~4.5 months across ~200 liquid US names:

- **~+3%** total return, **~50%** win rate — modest, roughly break-even per trade after costs.
- **Diversification** and a **per-position cap** mattered more than any single "signal".
- Low-volatility **bond ETFs** sneaking into the universe inflated an early result by ~3× — caught, diagnosed, and removed.

The point isn't the return. It's the **discipline**: the system knows how good (or not) it is, and the live experiment is whether the LLM's selection can beat this mechanical floor.

## Design & safety principles

- **No autonomous real-money trading.** Live execution is **paper only**; real money would require an explicit human-in-the-loop approval step.
- **Risk-first sizing:** fixed risk per trade, per-position and portfolio caps, liquidity floors, explicit leverage flags, cost/slippage baked into every reward-to-risk figure.
- **Provider-agnostic** data and broker layers behind clean interfaces (swap FMP↔EODHD, add a broker) with zero changes to the core.

## Tech stack

Python 3.13 · Anthropic **Claude** (tool use) · **Financial Modeling Prep** (market data) · **Alpaca** (paper broker) · **SQLite** · **Resend** (email) · macOS **launchd** (scheduling). Standard-library-first; unit-tested core.

## Running it

```bash
pip install -r requirements.txt
cp .env.example .env          # add your own API keys

python3 -m brief.pipeline --dry-run    # mock data, no keys needed
python3 -m brief.backtest --fmp        # backtest across the live universe
python3 -m brief.pipeline --fmp        # full run: data → LLM → risk → paper broker
python3 tests/test_risk.py             # unit tests
```

## Disclaimer

Personal research / educational project. **Paper trading only.** Nothing here is financial advice.
