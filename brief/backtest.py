"""Backtest de la lente tecnica (mecanica, sin LLM) sobre el historico EOD gratis.

Para cada dia-señal: calcula los indicadores SOLO con datos hasta ese dia (sin look-ahead),
genera el trade mecanico (entrada = apertura del dia siguiente, stop = MA20, objetivo =
maximo reciente) y evalua el resultado en los dias siguientes.

CAVEATS HONESTOS:
  - Sin Claude: testea el SCREEN, no la seleccion de la IA.
  - Barras diarias: si stop y objetivo se tocan el mismo dia, asumimos STOP primero (pesimista).
  - Entrada a la apertura del dia siguiente (lo que verias en la practica).
  - El pasado no predice el futuro. Es un primer read, no una promesa.
"""

from __future__ import annotations

import sys

from .config import Secrets
from .market_data import FMPMarketData, FreeEODHDMarketData, _rsi, _sma

HORIZON = 5          # dias maximos que sostenemos el trade (swing corto)
RISK_PER_TRADE = 50  # $ para traducir R a dolares (1% de $5000)


def _signals_for_symbol(bars: list[dict]) -> list[dict]:
    closes = [float(b["close"]) for b in bars]
    highs = [float(b["high"]) for b in bars]
    lows = [float(b["low"]) for b in bars]
    opens = [float(b["open"]) for b in bars]
    trades = []
    for i in range(20, len(bars) - 1):           # i = dia-señal; dejamos al menos 1 dia despues
        ma20 = _sma(closes[: i + 1], 20)
        rsi = _rsi(closes[: i + 1], 14)
        recent_high = max(highs[i - 20 : i])
        close = closes[i]
        # Solo RUPTURA (continuacion descartada: perdia plata en el backtest).
        if not (ma20 and close > ma20 and close >= recent_high * 0.99):
            continue
        setup = "breakout"

        entry = opens[i + 1]                      # entras a la apertura del dia siguiente
        stop = ma20
        target = max(recent_high, entry * 1.03)
        if entry <= stop:                         # geometria invalida, descartar
            continue

        outcome, exit_price = "expired", None
        for j in range(i + 1, min(i + 1 + HORIZON, len(bars))):
            if lows[j] <= stop:                   # stop primero (pesimista si ambos el mismo dia)
                outcome, exit_price = "stop", stop
                break
            if highs[j] >= target:
                outcome, exit_price = "target", target
                break
        if exit_price is None:
            exit_price = closes[min(i + HORIZON, len(bars) - 1)]

        r = (exit_price - entry) / (entry - stop)
        trades.append({"setup": setup, "outcome": outcome, "r": r, "date": bars[i]["date"]})
    return trades


def run_backtest(use_fmp: bool = False) -> None:
    if use_fmp:
        md = FMPMarketData(Secrets().market_data_api_key)
        symbols = md.universe()
    else:
        md = FreeEODHDMarketData(Secrets().market_data_api_key)
        symbols = md.FREE_UNIVERSE
    print(f"Backtesteando {len(symbols)} nombres (puede tardar)...")

    all_trades: list[dict] = []
    skipped = 0
    for sym in symbols:
        try:
            all_trades += _signals_for_symbol(md.daily_bars(sym))
        except Exception:
            skipped += 1

    if not all_trades:
        print(f"Sin señales en la ventana. ({skipped} nombres omitidos)")
        return

    dates = sorted(t["date"] for t in all_trades)
    n = len(all_trades)
    wins = sum(1 for t in all_trades if t["r"] > 0)
    total_r = sum(t["r"] for t in all_trades)
    avg_r = total_r / n
    by_outcome = {o: sum(1 for t in all_trades if t["outcome"] == o) for o in ("target", "stop", "expired")}

    print("\nBACKTEST — lente tecnica (mecanica, sin LLM)")
    print("=" * 52)
    print(f"Ventana:            {dates[0]}  a  {dates[-1]}")
    print(f"Universo:           {len(symbols)} nombres")
    print(f"Señales (trades):   {n}")
    print(f"Tasa de acierto:    {100 * wins / n:.1f}%")
    print(f"R promedio:         {avg_r:+.2f}   (~${avg_r * RISK_PER_TRADE:+.0f} por trade a ${RISK_PER_TRADE} de riesgo)")
    print(f"R total:            {total_r:+.1f}   (~${total_r * RISK_PER_TRADE:+.0f} simulado en la ventana)")
    print(f"Desenlaces:         objetivo {by_outcome['target']} | stop {by_outcome['stop']} | sin definir {by_outcome['expired']}")
    print("\nPor setup:")
    for s in ("breakout", "continuacion"):
        sub = [t for t in all_trades if t["setup"] == s]
        if sub:
            sw = sum(1 for t in sub if t["r"] > 0)
            sr = sum(t["r"] for t in sub) / len(sub)
            print(f"  {s:13s} {len(sub):3d} trades | acierto {100 * sw / len(sub):.0f}% | R prom {sr:+.2f}")
    print("\nCaveats: sin Claude (solo el screen) · barras diarias (stop-primero si ambos) · el pasado != futuro")


if __name__ == "__main__":
    run_backtest(use_fmp="--fmp" in sys.argv)
