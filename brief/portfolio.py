"""Simulador de CARTERA — el agente compra y vende dentro de un presupuesto ($5.000).

A diferencia del tracker (que simula cada idea por separado, ignorando el presupuesto),
acá hay UNA cartera real con restriccion de efectivo:
  - Cada dia primero CIERRA posiciones que tocaron objetivo / stop / 5 dias -> libera efectivo.
  - Despues ABRE nuevas con las rupturas del dia que entren en el efectivo disponible
    (maximo `max_positions` a la vez), priorizando las de mejor relacion riesgo/beneficio.
Mide como evoluciona el capital de verdad y deja un registro de cada decision.

Reglas mecanicas (sin Claude) para poder backtestear sobre la historia sin look-ahead.
"""

from __future__ import annotations

import sys
from collections import defaultdict

from .config import Secrets
from .market_data import FMPMarketData, FreeEODHDMarketData, _sma

HORIZON = 5
MAX_POSITIONS = 4
RISK_PER_TRADE = 50.0
START_CAPITAL = 5_000.0
MAX_POSITION_PCT = 0.30   # ninguna posicion ocupa mas del 30% del capital (diversifica)
COOLDOWN_DAYS = 5         # no recomprar una accion hasta N dias despues de venderla


def _build_signals(bars: list[dict]):
    """Devuelve [(entry_date, entry, stop, target)] para cada ruptura (entrada al dia siguiente)."""
    closes = [float(b["close"]) for b in bars]
    highs = [float(b["high"]) for b in bars]
    opens = [float(b["open"]) for b in bars]
    out = []
    for i in range(20, len(bars) - 1):
        ma20 = _sma(closes[: i + 1], 20)
        if not ma20:
            continue
        recent_high = max(highs[i - 20 : i])
        if closes[i] > ma20 and closes[i] >= recent_high * 0.99:
            entry = opens[i + 1]
            stop = ma20
            target = max(recent_high, entry * 1.03)
            if entry > stop:
                out.append((bars[i + 1]["date"], entry, stop, target))
    return out


def run_portfolio_backtest(use_fmp: bool = True) -> None:
    if use_fmp:
        md = FMPMarketData(Secrets().market_data_api_key)
        symbols = md.universe()
    else:
        md = FreeEODHDMarketData(Secrets().market_data_api_key)
        symbols = md.FREE_UNIVERSE
    print(f"Simulando cartera sobre {len(symbols)} nombres (puede tardar)...")

    data = {}
    for sym in symbols:
        try:
            bars = md.daily_bars(sym)
        except Exception:
            continue
        if len(bars) >= 22:
            data[sym] = bars
    if not data:
        print("Sin datos.")
        return

    all_dates = sorted({b["date"] for bars in data.values() for b in bars})
    didx = {d: i for i, d in enumerate(all_dates)}
    bymap = {sym: {b["date"]: b for b in bars} for sym, bars in data.items()}
    sig_by_date: dict[str, list] = defaultdict(list)
    for sym, bars in data.items():
        for entry_date, entry, stop, target in _build_signals(bars):
            sig_by_date[entry_date].append((sym, entry, stop, target))

    cash = START_CAPITAL
    positions: list[dict] = []
    closed: list[dict] = []
    decisions: list[str] = []
    equity_curve = []
    start_date = all_dates[20]

    for d in all_dates:
        if d < start_date:
            continue
        di = didx[d]

        # --- CIERRES ---
        keep = []
        for p in positions:
            bar = bymap[p["sym"]].get(d)
            if not bar:
                keep.append(p); continue
            low, high, close = float(bar["low"]), float(bar["high"]), float(bar["close"])
            held = di - p["eidx"]
            exit_price = outcome = None
            if low <= p["stop"]:
                exit_price, outcome = p["stop"], "stop"
            elif high >= p["target"]:
                exit_price, outcome = p["target"], "objetivo"
            elif held >= HORIZON:
                exit_price, outcome = close, "5 dias"
            if exit_price is None:
                keep.append(p)
            else:
                cash += p["shares"] * exit_price
                pnl = round((exit_price - p["entry"]) * p["shares"], 2)
                closed.append({"sym": p["sym"], "pnl": pnl, "outcome": outcome})
                decisions.append(f"{d}  VENDE  {p['sym']:5} {p['shares']:>3}@{exit_price:<8.2f} "
                                 f"({outcome})  P&L ${pnl:+.2f}")
        positions = keep

        # --- COMPRAS --- (mejor R:R primero)
        todays = sorted(sig_by_date.get(d, []), key=lambda s: (s[3] - s[1]) / (s[1] - s[2]), reverse=True)
        held_syms = {p["sym"] for p in positions}
        for sym, entry, stop, target in todays:
            if len(positions) >= MAX_POSITIONS:
                break
            if sym in held_syms:
                continue
            shares = int(RISK_PER_TRADE / (entry - stop))
            shares = min(shares, int(MAX_POSITION_PCT * START_CAPITAL / entry))   # tope por posicion
            cost = shares * entry
            if shares >= 1 and cost <= cash:
                cash -= cost
                positions.append({"sym": sym, "shares": shares, "entry": entry, "stop": stop,
                                  "target": target, "eidx": di})
                held_syms.add(sym)
                decisions.append(f"{d}  COMPRA {sym:5} {shares:>3}@{entry:<8.2f} (-${cost:,.0f})")

        val = cash + sum(p["shares"] * float(bymap[p["sym"]].get(d, {"close": p["entry"]})["close"])
                         for p in positions)
        equity_curve.append((d, val))

    final = equity_curve[-1][1] if equity_curve else START_CAPITAL
    wins = sum(1 for c in closed if c["pnl"] > 0)
    realized = round(sum(c["pnl"] for c in closed), 2)
    ret = (final / START_CAPITAL - 1) * 100
    peak = max(v for _, v in equity_curve) if equity_curve else START_CAPITAL
    trough = min(v for _, v in equity_curve) if equity_curve else START_CAPITAL

    print("\nSIMULACION DE CARTERA (presupuesto $5.000)")
    print("=" * 50)
    print(f"Ventana:               {start_date}  a  {all_dates[-1]}")
    print(f"Regla:                 compra rupturas que entren en el efectivo (máx {MAX_POSITIONS} a la vez),")
    print(f"                       vende en objetivo / stop / {HORIZON} días.")
    print(f"Capital inicial:       ${START_CAPITAL:,.0f}")
    print(f"Equity final:          ${final:,.0f}   ({ret:+.1f}%)")
    print(f"Operaciones cerradas:  {len(closed)}  (ganadas {wins} / perdidas {len(closed) - wins}"
          f" → acierto {100 * wins / len(closed):.0f}%)" if closed else "Operaciones cerradas:  0")
    print(f"P&L realizado:         ${realized:+,.2f}")
    print(f"Posiciones abiertas al final: {len(positions)}")
    print(f"Pico / piso del capital:      ${peak:,.0f} / ${trough:,.0f}")
    print("\nPrimeras decisiones (muestra de cómo compra y vende):")
    for line in decisions[:14]:
        print("  " + line)
    print(f"\n  ... ({len(decisions)} decisiones en total)")
    print("\nCaveats: reglas mecánicas (sin Claude) · barras diarias (stop-primero si ambos) · el pasado != futuro")


def _eval_holding_exit(h, md, horizon: int = HORIZON):
    """Devuelve (precio_salida, fecha, motivo) si la posicion ya cerro, o None."""
    try:
        bars = md.daily_bars(h["symbol"])
    except Exception:
        return None
    after = [b for b in bars if b["date"] > h["day_opened"]]
    for idx, b in enumerate(after):
        low, high = float(b["low"]), float(b["high"])
        if low <= h["stop"]:
            return (h["stop"], b["date"], "stop")
        if high >= h["target"]:
            return (h["target"], b["date"], "objetivo")
        if idx + 1 >= horizon:
            return (float(b["close"]), b["date"], "5 dias")
    return None


def live_step(journal, md, idea_rows, day, capital: float = START_CAPITAL,
              max_positions: int = MAX_POSITIONS, max_pos_pct: float = MAX_POSITION_PCT) -> None:
    """Un dia de cartera: cierra lo que toco objetivo/stop/5d, despues compra lo que entra."""
    cash = journal.cash(capital)
    for h in journal.open_holdings():
        res = _eval_holding_exit(h, md)
        if res:
            ep, ed, outcome = res
            pnl = round((ep - h["entry"]) * h["shares"], 2)
            cash += h["shares"] * ep
            journal.close_holding(h["id"], round(ep, 2), ed, pnl, outcome)

    # Enfriamiento: no recomprar algo vendido hace poco (evita la recompra-fantasma).
    import datetime as _dt
    dcur = _dt.date.fromisoformat(day)
    recently_closed = set()
    for c in journal.closed_holdings():
        if c["exit_day"]:
            try:
                if 0 <= (dcur - _dt.date.fromisoformat(c["exit_day"])).days <= COOLDOWN_DAYS:
                    recently_closed.add(c["symbol"])
            except Exception:
                pass

    held = {h["symbol"] for h in journal.open_holdings()}
    n_open = len(held)
    for r in idea_rows:
        if n_open >= max_positions:
            break
        sym = r["symbol"]
        entry, stop, target = r["entry"], r["stop"], r["target"]
        if sym in held or sym in recently_closed or not entry or not stop or entry <= stop:
            continue
        shares = int(min(RISK_PER_TRADE / (entry - stop), max_pos_pct * capital / entry, cash / entry))
        cost = shares * entry
        if shares >= 1 and cost <= cash:
            cash -= cost
            journal.add_holding(sym, shares, entry, stop, target, day)
            held.add(sym)
            n_open += 1
    journal.set_cash(round(cash, 2))


def replay_from_journal(journal, md, capital: float = START_CAPITAL) -> None:
    """Reconstruye la cartera desde TODAS las ideas registradas, dia por dia. Idempotente."""
    journal.reset_portfolio(capital)
    days = [r["day"] for r in journal.conn.execute(
        "SELECT DISTINCT day FROM ideas ORDER BY day").fetchall()]
    for d in days:
        rows = journal.conn.execute(
            "SELECT symbol, entry, stop, target FROM ideas WHERE day=? ORDER BY conviction DESC",
            (d,)).fetchall()
        live_step(journal, md, rows, d, capital=capital)


if __name__ == "__main__":
    run_portfolio_backtest(use_fmp="--free" not in sys.argv)
