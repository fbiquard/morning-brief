"""Tabla curada macro -> sector -> ETF (Artefacto 3).

Una tabla chica y estable es mas confiable que una API para este mapeo. La lente macro
la usa para convertir un evento del calendario economico en ETFs candidatos.
El LLM NO inventa este mapeo: solo razona sobre lo que esta tabla habilita.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ETFTarget:
    symbol: str
    name: str
    leverage_factor: float
    sector: str


# event_key: palabras/temas que aparecen en el calendario economico -> ETFs relevantes.
# leverage_factor != 1.0 dispara la etiqueta de apalancamiento en risk.py.
MACRO_ETF_MAP: dict[str, list[ETFTarget]] = {
    "rates_up": [
        ETFTarget("XLF", "Financial Select Sector", 1.0, "financials"),
        ETFTarget("FAS", "Direxion Daily Financial Bull 3x", 3.0, "financials"),
        ETFTarget("KRE", "SPDR Regional Banking", 1.0, "financials"),
    ],
    "rates_down": [
        ETFTarget("XLU", "Utilities Select Sector", 1.0, "utilities"),
        ETFTarget("TLT", "iShares 20+ Year Treasury", 1.0, "bonds"),
        ETFTarget("XLRE", "Real Estate Select Sector", 1.0, "real_estate"),
    ],
    "inflation_hot": [
        ETFTarget("XLE", "Energy Select Sector", 1.0, "energy"),
        ETFTarget("GLD", "SPDR Gold Shares", 1.0, "commodities"),
    ],
    "growth_risk_on": [
        ETFTarget("XLK", "Technology Select Sector", 1.0, "technology"),
        ETFTarget("TQQQ", "ProShares UltraPro QQQ 3x", 3.0, "technology"),
    ],
    "risk_off": [
        ETFTarget("XLP", "Consumer Staples Select Sector", 1.0, "staples"),
        ETFTarget("GLD", "SPDR Gold Shares", 1.0, "commodities"),
    ],
}


def etfs_for_event(event_key: str) -> list[ETFTarget]:
    return MACRO_ETF_MAP.get(event_key, [])
