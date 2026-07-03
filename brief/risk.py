"""Herramienta de riesgo — determinista, sin LLM (Artefacto 2).

El analista propone la estructura del trade; esta herramienta calcula tamano, costos,
R:R NETO y valida contra el IPS. Es el control que mas plata ahorra y no depende del
juicio del modelo. Todo numero que llega al brief pasa por aca.
"""

from __future__ import annotations

from .config import IPS
from .types import InstrumentMeta, RiskResult, TradeStructure


def estimate_slippage_per_share(
    price: float,
    spread: float,
    shares: int,
    avg_daily_volume: float,
    impact_coef: float,
) -> float:
    """Slippage conservador por accion: medio spread + impacto de mercado.

    Es una ESTIMACION pesimista a proposito. En liquidos grandes es chico; en small caps
    crece con la participacion (shares / volumen diario). Es la mayor fuente de error
    entre paper y real, asi que se sobreestima.
    """
    half_spread = spread / 2.0
    participation = shares / avg_daily_volume if avg_daily_volume > 0 else 1.0
    market_impact = impact_coef * participation * price
    return half_spread + market_impact


def evaluate_trade(
    structure: TradeStructure,
    instrument: InstrumentMeta,
    ips: IPS,
) -> RiskResult:
    """Calcula tamano, R:R neto y valida. Devuelve un RiskResult con pass/fail y razones."""

    reasons: list[str] = []
    warnings: list[str] = []

    entry, stop, target = structure.entry, structure.stop, structure.target
    risk_per_share = abs(entry - stop)

    if risk_per_share <= 0:
        return RiskResult(
            passed=False, shares=0, risk_dollars=0.0, reward_dollars=0.0, net_rr=0.0,
            cost_estimate=0.0, effective_exposure=0.0,
            reasons=["stop igual a entrada: riesgo por accion = 0"],
        )

    # --- Tamano: limitado por riesgo, por tamano max de posicion y por buying power ---
    raw_size = (ips.equity * ips.risk_pct) / risk_per_share
    max_by_position = ips.max_position_value / entry
    max_by_buying_power = ips.buying_power / entry
    shares = int(min(raw_size, max_by_position, max_by_buying_power))

    if shares <= 0:
        return RiskResult(
            passed=False, shares=0, risk_dollars=0.0, reward_dollars=0.0, net_rr=0.0,
            cost_estimate=0.0, effective_exposure=0.0,
            reasons=["tamano calculado < 1 accion (riesgo por accion demasiado grande)"],
        )

    # --- Costos: comisiones + slippage, ambos en ida y vuelta ---
    slippage_per_share = estimate_slippage_per_share(
        price=entry,
        spread=instrument.spread,
        shares=shares,
        avg_daily_volume=instrument.avg_daily_volume,
        impact_coef=ips.slippage_impact_coef,
    )
    commission_total = ips.commission_per_trade * 2          # entrada + salida
    slippage_total = slippage_per_share * shares * 2          # entrada + salida
    costs = commission_total + slippage_total

    # --- R:R neto (los costos empeoran la perdida y achican la ganancia) ---
    gross_risk = risk_per_share * shares
    gross_reward = abs(target - entry) * shares
    net_risk = gross_risk + costs
    net_reward = gross_reward - costs
    net_rr = net_reward / net_risk if net_risk > 0 else 0.0

    effective_exposure = entry * shares * instrument.leverage_factor

    # --- Validaciones contra el IPS ---
    if net_rr < ips.min_rr:
        reasons.append(f"R:R neto {net_rr:.2f} < minimo {ips.min_rr} (el costo se come el objetivo)")
    if net_reward < ips.min_net_reward:
        reasons.append(f"ganancia neta ${net_reward:.2f} < piso ${ips.min_net_reward:.0f}")

    # --- Advertencias (no rechazan, pero se muestran) ---
    if instrument.leverage_factor > 1.0:
        warnings.append(
            f"APALANCADO {instrument.leverage_factor:g}x — exposicion efectiva "
            f"${effective_exposure:,.0f}; riesgo de gap nocturno y decay, no sostener"
        )

    return RiskResult(
        passed=len(reasons) == 0,
        shares=shares,
        risk_dollars=round(net_risk, 2),
        reward_dollars=round(net_reward, 2),
        net_rr=round(net_rr, 2),
        cost_estimate=round(costs, 2),
        effective_exposure=round(effective_exposure, 2),
        reasons=reasons,
        warnings=warnings,
    )
