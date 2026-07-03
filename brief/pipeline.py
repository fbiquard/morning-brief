"""Orquestador del embudo — el entrypoint del cron matutino.

  screens deterministas  ->  pool  ->  analista  ->  riesgo  ->  brief  ->  entrega

`--dry-run` corre todo con MockMarketData + StubAnalyst (sin claves) para ver el embudo
funcionando de punta a punta.
"""

from __future__ import annotations

import argparse
import datetime as dt

from .analyst import Analyst, AnthropicAnalyst, StubAnalyst
from .brief_builder import render_brief
from .config import IPS, Secrets
from .delivery import deliver_email, deliver_stdout
from .journal import Journal
from .market_data import (
    EODHDMarketData, FMPMarketData, FreeEODHDMarketData, MarketData, MockMarketData,
)
from .risk import evaluate_trade
from .screens import build_candidate_pool
from .tracker import evaluate_open_ideas


def run(mode: str = "live", day: dt.date | None = None, email: bool = False) -> str:
    """mode: 'dry' (mock) | 'free' (precios reales EODHD free + Claude) | 'live' (full + Claude).
    email=True envia el brief por mail en vez de imprimirlo."""
    day = day or dt.date.today()
    ips = IPS()
    secrets = Secrets()

    if mode == "dry":
        md: MarketData = MockMarketData()
        analyst: Analyst = StubAnalyst()
    elif mode == "free":
        md = FreeEODHDMarketData(secrets.market_data_api_key)
        # Claude real si la clave esta completa; si no, cae al stub.
        key = secrets.anthropic_api_key
        analyst = AnthropicAnalyst(key) if key and "..." not in key else StubAnalyst()
    elif mode == "fmp":
        md = FMPMarketData(secrets.market_data_api_key)       # universo grande + 3 lentes
        key = secrets.anthropic_api_key
        analyst = AnthropicAnalyst(key) if key and "..." not in key else StubAnalyst()
    else:
        md = EODHDMarketData(secrets.market_data_api_key)
        analyst = AnthropicAnalyst(secrets.anthropic_api_key)

    # Stage 1 — screens deterministas
    pool = build_candidate_pool(md, day, ips)

    # Stage 2 — analista razona y rankea
    context = {"date": day.isoformat(), "universe": "US equities + ETFs"}
    ideas = analyst.analyze(pool, context, ips)

    # Stage 2.5 — herramienta de riesgo: calcula y filtra las que no pasan
    passed = []
    for idea in ideas:
        idea.risk = evaluate_trade(idea.structure, md.get_instrument(idea.symbol), ips)
        if idea.risk.passed:
            passed.append(idea)

    # Stage 3 — persistir en el diario + brief + entrega.
    journal = Journal(":memory:") if mode == "dry" else Journal()
    n = journal.record_ideas(passed, day)
    # El tracker: actualiza los resultados simulados de ideas anteriores ya maduras.
    # Y reconstruye la cartera simulada (compra/vende dentro del presupuesto).
    if mode != "dry":
        evaluate_open_ideas(journal, md)
        from .portfolio import replay_from_journal
        replay_from_journal(journal, md)
    journal.close()

    # Coloca las órdenes en Alpaca (paper) para verlas EN VIVO en app.alpaca.markets.
    if mode == "fmp" and secrets.alpaca_api_key and secrets.alpaca_secret_key:
        try:
            from .broker import AlpacaBroker, push_to_alpaca
            broker = AlpacaBroker(secrets.alpaca_api_key, secrets.alpaca_secret_key)
            rows = [{"symbol": i.symbol, "entry": i.structure.entry,
                     "stop": i.structure.stop, "target": i.structure.target} for i in passed]
            push_to_alpaca(broker, rows)
        except Exception:
            pass

    # Regenera el dashboard para que este fresco cada manana (no abre el navegador).
    if mode != "dry":
        try:
            from .dashboard import generate
            generate(open_browser=False)
        except Exception:
            pass

    brief_text = render_brief(passed, day)
    if email or mode == "live":
        deliver_email(brief_text, subject=f"Brief del dia — {day.isoformat()}", secrets=secrets)
        print(f"Email enviado a {secrets.email_to} ({n} ideas).")
    else:
        deliver_stdout(brief_text)
        print(f"\n({mode}: {n} ideas guardadas en el diario)")
    return brief_text


def main() -> None:
    p = argparse.ArgumentParser(description="Morning Brief — descubridor de oportunidades")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="datos mock, sin claves")
    g.add_argument("--free", action="store_true", help="precios reales EODHD free + Claude")
    g.add_argument("--fmp", action="store_true", help="FMP Premium: universo grande + 3 lentes + Claude")
    p.add_argument("--email", action="store_true", help="envia por mail en vez de imprimir")
    args = p.parse_args()
    mode = "dry" if args.dry_run else "free" if args.free else "fmp" if args.fmp else "live"
    run(mode=mode, email=args.email)


if __name__ == "__main__":
    main()
