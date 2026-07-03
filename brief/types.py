"""Contratos de datos del sistema. Estructuras tipadas que viajan por el embudo.

Estos tipos son la columna vertebral: los screens producen `Candidate`, el analista
produce `Idea`, y la herramienta de riesgo produce `RiskResult`. Nada de texto libre
entre etapas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Lens(str, Enum):
    """Las tres lentes de descubrimiento."""

    MACRO = "macro"          # evento macro -> sector -> ETF (ej. tasa sube -> FAS)
    CATALYST = "catalyst"    # earnings u otro evento datable
    TECHNICAL = "technical"  # setup tecnico sobre universo liquido


class Direction(str, Enum):
    LONG = "long"
    SHORT = "short"


@dataclass(frozen=True)
class InstrumentMeta:
    """Datos de referencia de un instrumento (precio + liquidez + apalancamiento)."""

    symbol: str
    price: float
    spread: float                 # spread bid/ask absoluto en $
    avg_daily_volume: float       # acciones/dia, para estimar slippage
    leverage_factor: float = 1.0  # 1.0 acciones normales; 3.0 = FAS, etc.
    sector: str | None = None
    is_etf: bool = False


@dataclass(frozen=True)
class Candidate:
    """Lo que sale de los screens deterministas: un nombre con 'algo pasando'."""

    instrument: InstrumentMeta
    lenses: tuple[Lens, ...]
    raw_signals: dict          # senales crudas por lente (datos, no opiniones)
    snapshot_id: str           # referencia inmutable as-of (auditabilidad)


@dataclass(frozen=True)
class TradeStructure:
    """La estructura del trade que propone el analista (lados del setup)."""

    direction: Direction
    entry: float
    stop: float
    target: float


@dataclass
class RiskResult:
    """Salida de la herramienta de riesgo determinista."""

    passed: bool
    shares: int
    risk_dollars: float        # riesgo neto en $ (incl. costos)
    reward_dollars: float      # reward neto en $ (incl. costos)
    net_rr: float
    cost_estimate: float
    effective_exposure: float
    reasons: list[str] = field(default_factory=list)    # por que se rechazo
    warnings: list[str] = field(default_factory=list)   # ej. apalancamiento


@dataclass
class Idea:
    """Una oportunidad rankeada lista para el brief."""

    symbol: str
    lens: Lens
    direction: Direction
    thesis: str                 # una frase: por que hoy
    bear_case: str              # que la invalida
    structure: TradeStructure
    conviction: int             # 0-100
    conviction_breakdown: dict  # las sub-notas del rubric
    leverage_factor: float
    data_caveats: str
    snapshot_id: str
    risk: RiskResult | None = None  # se completa tras pasar por la herramienta
