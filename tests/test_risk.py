"""Tests de la herramienta de riesgo. Cero dependencias externas — corre ya."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from brief.config import IPS
from brief.risk import evaluate_trade
from brief.types import Direction, InstrumentMeta, TradeStructure


def _liquid_stock(price=20.0, spread=0.02, adv=5_000_000, leverage=1.0, is_etf=False):
    return InstrumentMeta(
        symbol="TEST", price=price, spread=spread, avg_daily_volume=adv,
        leverage_factor=leverage, is_etf=is_etf,
    )


def test_buen_trade_pasa():
    # Riesgo $1/accion, objetivo $3/accion -> R:R bruto 3:1, liquido -> debe pasar.
    ips = IPS()
    struct = TradeStructure(Direction.LONG, entry=20.0, stop=19.0, target=23.0)
    r = evaluate_trade(struct, _liquid_stock(), ips)
    assert r.passed, r.reasons
    assert r.shares == 50          # (5000 * 0.01) / 1.0 = 50
    assert r.net_rr >= 1.5
    print(f"  buen trade: {r.shares} acc, R:R neto {r.net_rr}, costo ${r.cost_estimate}")


def test_costos_comen_objetivo_rechaza():
    # Small cap iliquida, objetivo apretado -> el slippage debe matar el R:R.
    ips = IPS()
    illiquid = InstrumentMeta(symbol="JUNK", price=20.0, spread=0.40, avg_daily_volume=600_000)
    struct = TradeStructure(Direction.LONG, entry=20.0, stop=19.0, target=20.6)
    r = evaluate_trade(struct, illiquid, ips)
    assert not r.passed
    assert any("R:R neto" in x or "ganancia neta" in x for x in r.reasons)
    print(f"  ilíquida rechazada: {r.reasons}")


def test_apalancado_se_etiqueta():
    # FAS 3x: debe pasar si el setup es bueno, pero con warning de apalancamiento.
    ips = IPS()
    fas = _liquid_stock(price=100.0, spread=0.05, adv=3_000_000, leverage=3.0, is_etf=True)
    struct = TradeStructure(Direction.LONG, entry=100.0, stop=98.0, target=106.0)
    r = evaluate_trade(struct, fas, ips)
    assert r.passed, r.reasons
    assert any("APALANCADO" in w for w in r.warnings)
    assert r.effective_exposure > r.shares * 100  # 3x exposicion
    print(f"  FAS 3x: {r.shares} acc, exposicion efectiva ${r.effective_exposure:,.0f}, warn={r.warnings}")


def test_stop_igual_entrada_rechaza():
    ips = IPS()
    struct = TradeStructure(Direction.LONG, entry=20.0, stop=20.0, target=23.0)
    r = evaluate_trade(struct, _liquid_stock(), ips)
    assert not r.passed and r.shares == 0


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"OK {name}")
    print("\nTodos los tests pasaron.")
