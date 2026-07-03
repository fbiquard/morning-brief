"""IPS / configuracion — el mandato que gobierna el sistema.

Es el objeto de politica de dominio: define el campo de juego y los limites de riesgo.
Todo limite se valida en codigo (ver risk.py), nunca 'lo recuerda el modelo'.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

# Carga el .env del proyecto por ruta absoluta (para que funcione tambien cuando corre
# solo desde un scheduler, donde el directorio de trabajo no es el del proyecto).
try:
    from pathlib import Path as _Path

    from dotenv import load_dotenv

    load_dotenv(_Path(__file__).resolve().parents[1] / ".env")
except ModuleNotFoundError:
    pass


@dataclass(frozen=True)
class IPS:
    # --- Capital y riesgo ---
    equity: float = 5_000.0
    buying_power: float = 5_000.0     # cash: == equity. margen: mayor (no en MVP)
    risk_pct: float = 0.01            # 1% = $50 por trade
    max_position_value: float = 5_000.0   # ninguna posicion supera el 100% del equity

    # --- Filtros de calidad de la idea ---
    min_rr: float = 1.5               # R:R neto minimo aceptable
    min_net_reward: float = 10.0      # piso de ganancia neta util (meta $10-15/dia)

    # --- Costos (para R:R neto realista) ---
    commission_per_trade: float = 0.0   # Schwab equities = $0; se mantiene parametrizable
    slippage_impact_coef: float = 0.5   # coef. conservador de impacto de mercado

    # --- Piso de liquidez del universo (deja entrar small caps, no basura) ---
    min_price: float = 2.0
    min_avg_daily_volume: float = 500_000.0

    # --- Politica de apalancamiento ---
    allow_leveraged_etfs: bool = True   # se permiten pero SIEMPRE etiquetados

    # --- Entrega ---
    brief_size: int = 5               # tope de ideas en el brief (puede devolver menos)


@dataclass(frozen=True)
class Secrets:
    """Claves cargadas del entorno (.env). Nunca hardcodear."""

    anthropic_api_key: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", ""))
    market_data_api_key: str = field(default_factory=lambda: os.environ.get("MARKET_DATA_API_KEY", ""))
    email_to: str = field(default_factory=lambda: os.environ.get("BRIEF_EMAIL_TO", ""))
    email_from: str = field(default_factory=lambda: os.environ.get("BRIEF_EMAIL_FROM", ""))
    resend_api_key: str = field(default_factory=lambda: os.environ.get("RESEND_API_KEY", ""))
    alpaca_api_key: str = field(default_factory=lambda: os.environ.get("ALPACA_API_KEY", ""))
    alpaca_secret_key: str = field(default_factory=lambda: os.environ.get("ALPACA_SECRET_KEY", ""))


# Modelo Claude para el analista (razonamiento de alto valor).
ANALYST_MODEL = "claude-opus-4-8"
