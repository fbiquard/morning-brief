"""Tracker — simula automaticamente el resultado de CADA idea del brief.

Para cada idea registrada todavia sin resultado, mira las barras EOD posteriores y decide:
  - tocó el OBJETIVO -> ganancia
  - tocó el STOP -> perdida
  - ni uno ni otro en `horizon` dias -> cierra al cierre (swing de pocos dias)
Una idea recien se evalua cuando ya pasaron suficientes dias (si no, queda 'abierta').

Asi el experimento del mes no depende de que el usuario anote nada: el sistema mide solo.
Mismas reglas conservadoras que el backtest (si stop y objetivo el mismo dia -> stop primero).
"""

from __future__ import annotations

from .config import Secrets
from .journal import Journal
from .market_data import FreeEODHDMarketData, MarketData

HORIZON = 5


def evaluate_open_ideas(journal: Journal, md: MarketData, horizon: int = HORIZON) -> int:
    evaluated = 0
    for idea in journal.open_ideas():
        try:
            bars = md.daily_bars(idea["symbol"])
        except NotImplementedError:
            continue
        after = [b for b in bars if b["date"] > idea["day"]]
        if not after:
            continue                                   # todavia no hay datos posteriores

        entry, stop, target = idea["entry"], idea["stop"], idea["target"]
        shares = idea["shares"] or 0
        is_long = idea["direction"] == "long"

        outcome = exit_price = exit_day = None
        for b in after[:horizon]:
            low, high = float(b["low"]), float(b["high"])
            if is_long:
                if low <= stop:
                    outcome, exit_price, exit_day = "stop", stop, b["date"]; break
                if high >= target:
                    outcome, exit_price, exit_day = "target", target, b["date"]; break
            else:
                if high >= stop:
                    outcome, exit_price, exit_day = "stop", stop, b["date"]; break
                if low <= target:
                    outcome, exit_price, exit_day = "target", target, b["date"]; break

        if outcome is None:
            if len(after) < horizon:
                continue                                # aun no maduro: dejar abierta
            last = after[horizon - 1]
            outcome, exit_price, exit_day = "expired", float(last["close"]), last["date"]

        sign = 1 if is_long else -1
        pnl = round(sign * (exit_price - entry) * shares, 2)
        risk_per_share = abs(entry - stop)
        r = round((pnl / shares) / risk_per_share, 2) if shares and risk_per_share else None
        journal.record_outcome(idea["id"], outcome, round(exit_price, 2), exit_day, pnl, r)
        evaluated += 1
    return evaluated


def render_sim_stats(s: dict) -> str:
    if s["trades"] == 0:
        return "Todavia no hay resultados simulados (faltan ideas maduras)."
    o = s["by_outcome"]
    lines = [
        "SIMULACION AUTOMATICA (todas las ideas)", "=" * 44,
        f"Trades simulados:   {s['trades']}",
        f"Tasa de acierto:    {s['win_rate']}%",
        f"P&L total:          ${s['total_pnl']}",
        f"P&L promedio:       ${s['avg_pnl']}",
        f"R total / promedio: {s['total_r']} / {s['avg_r']}",
        f"Desenlaces:         objetivo {o['target']} | stop {o['stop']} | sin definir {o['expired']}",
        "P&L por lente:",
    ]
    for lens, pnl in sorted(s["by_lens"].items(), key=lambda x: x[1], reverse=True):
        lines.append(f"    {lens:12s} ${pnl}")
    return "\n".join(lines)


def main() -> None:
    journal = Journal()
    md = FreeEODHDMarketData(Secrets().market_data_api_key)
    n = evaluate_open_ideas(journal, md)
    print(f"Evaluadas {n} ideas nuevas.\n")
    print(render_sim_stats(journal.sim_stats()))
    journal.close()


if __name__ == "__main__":
    main()
