"""Stage 2 del embudo — el agente analista (Artefacto 1).

Contrato: recibe el pool de candidatos + contexto, razona cada uno en su lente, arma
tesis + bear case, asigna conviccion por rubric y devuelve Ideas rankeadas. NO calcula
numeros (eso es risk.py) y NO predice direccion como certeza.

Dos implementaciones: AnthropicAnalyst (Claude, produccion) y StubAnalyst (determinista,
para correr el embudo sin clave).
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .config import ANALYST_MODEL, IPS
from .types import Candidate, Direction, Idea, Lens, TradeStructure

SYSTEM_PROMPT = """\
Sos un analista de trading que arma un brief matutino de oportunidades para US equities y ETFs.
Reglas duras:
- NO predecis: no afirmes que algo "va a subir/bajar". Enmarca con incertidumbre ("sesgo alcista si confirma X").
- Todo numero que uses debe venir de las senales del candidato (snapshot). No inventes precios.
- Etiqueta SIEMPRE el apalancamiento de un ETF (ej. FAS = 3x).
- En earnings, aclara que la direccion de la reaccion es impredecible: es oportunidad con riesgo definido, no profecia.
- Podes devolver MENOS de las pedidas, o cero, si no hay setups claros. No rellenes con basura.
Para cada idea proponé la ESTRUCTURA del trade (entrada, stop segun el setup, objetivo) y una
conviccion 0-100 desglosada en: claridad_catalizador, confirmacion_tecnica, liquidez, riesgo_evento."""


class Analyst(ABC):
    @abstractmethod
    def analyze(self, candidates: list[Candidate], context: dict, ips: IPS) -> list[Idea]:
        ...


class AnthropicAnalyst(Analyst):
    """Implementacion real con Claude usando tool-use para salida estructurada."""

    def __init__(self, api_key: str, model: str = ANALYST_MODEL):
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY vacia: setea la clave en .env")
        import anthropic  # import perezoso
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def analyze(self, candidates: list[Candidate], context: dict, ips: IPS) -> list[Idea]:
        # El esquema de la tool fuerza la estructura de salida (un array de ideas).
        tool = {
            "name": "emit_ideas",
            "description": "Devuelve las ideas rankeadas del brief.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "ideas": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "symbol": {"type": "string"},
                                "lens": {"type": "string", "enum": [l.value for l in Lens]},
                                "direction": {"type": "string", "enum": [d.value for d in Direction]},
                                "thesis": {"type": "string"},
                                "bear_case": {"type": "string"},
                                "entry": {"type": "number"},
                                "stop": {"type": "number"},
                                "target": {"type": "number"},
                                "conviction": {"type": "integer"},
                                "conviction_breakdown": {"type": "object"},
                                "data_caveats": {"type": "string"},
                            },
                            "required": ["symbol", "lens", "direction", "thesis", "bear_case",
                                         "entry", "stop", "target", "conviction"],
                        },
                    }
                },
                "required": ["ideas"],
            },
        }
        user = {
            "context": context,
            "ips": {"brief_size": ips.brief_size, "min_rr": ips.min_rr},
            "candidates": [self._candidate_json(c) for c in candidates],
        }
        resp = self._client.messages.create(
            model=self._model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=[tool],
            tool_choice={"type": "tool", "name": "emit_ideas"},
            messages=[{"role": "user", "content": __import__("json").dumps(user, default=str)}],
        )
        ideas_raw = next(b.input["ideas"] for b in resp.content if b.type == "tool_use")
        by_symbol = {c.instrument.symbol: c for c in candidates}
        # Solo ideas sobre simbolos que estaban en el pool (descarta alucinaciones).
        return [self._to_idea(d, by_symbol) for d in ideas_raw if d.get("symbol") in by_symbol]

    @staticmethod
    def _candidate_json(c: Candidate) -> dict:
        i = c.instrument
        return {
            "symbol": i.symbol, "price": i.price, "leverage_factor": i.leverage_factor,
            "is_etf": i.is_etf, "sector": i.sector, "lenses": [l.value for l in c.lenses],
            "signals": c.raw_signals, "snapshot_id": c.snapshot_id,
        }

    @staticmethod
    def _to_idea(d: dict, by_symbol: dict[str, Candidate]) -> Idea:
        c = by_symbol[d["symbol"]]
        return Idea(
            symbol=d["symbol"], lens=Lens(d["lens"]), direction=Direction(d["direction"]),
            thesis=d["thesis"], bear_case=d["bear_case"],
            structure=TradeStructure(Direction(d["direction"]), d["entry"], d["stop"], d["target"]),
            conviction=d["conviction"], conviction_breakdown=d.get("conviction_breakdown", {}),
            leverage_factor=c.instrument.leverage_factor, data_caveats=d.get("data_caveats", ""),
            snapshot_id=c.snapshot_id,
        )


class StubAnalyst(Analyst):
    """Analista determinista para dry-run: arma estructuras simples desde las senales.

    No reemplaza a Claude — solo prueba que el embudo este cableado de punta a punta.
    """

    def analyze(self, candidates: list[Candidate], context: dict, ips: IPS) -> list[Idea]:
        ideas: list[Idea] = []
        for c in candidates:
            price = c.instrument.price
            entry = round(price, 2)
            stop = round(price * 0.98, 2)      # -2% stop
            target = round(price * 1.05, 2)    # +5% objetivo (R:R bruto 2.5:1)
            lens = c.lenses[0]
            thesis, bear, caveat, conv = self._narrative(c, lens)
            ideas.append(Idea(
                symbol=c.instrument.symbol, lens=lens, direction=Direction.LONG,
                thesis=thesis, bear_case=bear,
                structure=TradeStructure(Direction.LONG, entry, stop, target),
                conviction=conv, conviction_breakdown={"stub": True},
                leverage_factor=c.instrument.leverage_factor, data_caveats=caveat,
                snapshot_id=c.snapshot_id,
            ))
        ideas.sort(key=lambda i: i.conviction, reverse=True)
        return ideas[: ips.brief_size]

    @staticmethod
    def _narrative(c: Candidate, lens: Lens):
        s = c.raw_signals
        if lens == Lens.MACRO:
            ev = s.get("event", {}).get("event", "evento macro")
            lev = c.instrument.leverage_factor
            tag = f" (APALANCADO {lev:g}x)" if lev > 1 else ""
            return (f"{ev}: sesgo a favor del sector si confirma{tag}",
                    "el evento sale en contra del consenso", "direccion del evento incierta", 70)
        if lens == Lens.CATALYST:
            ch = s.get("recent_change_pct", 0)
            return (f"reporta earnings; viene {ch:+.0f}% en 10d, posible reaccion",
                    "earnings decepciona / gap en contra",
                    "direccion de la reaccion a earnings IMPREDECIBLE", 60)
        tech = s.get("technical", {})
        setup = tech.get("setup", "tecnico")
        return (f"setup {setup}: en tendencia sobre MA20 ({tech.get('ma20')}), RSI {tech.get('rsi')}",
                "falla el setup y vuelve al rango", "señal tecnica mecanica, sin catalizador de fondo", 55)
