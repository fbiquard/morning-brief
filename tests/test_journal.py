"""Tests del diario. SQLite en memoria — cero dependencias, corre ya."""

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from brief.journal import Journal
from brief.types import Direction, Idea, Lens, RiskResult, TradeStructure


def _idea(symbol, lens, entry, stop, target, shares):
    return Idea(
        symbol=symbol, lens=lens, direction=Direction.LONG,
        thesis="t", bear_case="b",
        structure=TradeStructure(Direction.LONG, entry, stop, target),
        conviction=70, conviction_breakdown={}, leverage_factor=1.0,
        data_caveats="", snapshot_id=f"{symbol}@x",
        risk=RiskResult(True, shares, 50.0, 120.0, 2.4, 0.5, entry * shares),
    )


def _journal():
    return Journal(":memory:")


def test_record_y_link_calcula_pnl_y_r():
    j = _journal()
    day = dt.date(2026, 6, 29)
    j.record_ideas([_idea("XLF", Lens.MACRO, 42.0, 41.0, 45.0, 50)], day)
    idea_id = j.ideas_for(day)[0]["id"]

    # Comprado a 42, vendido a 43, 50 acc. Riesgo planificado = $1/acc.
    res = j.log_trade(symbol="XLF", entry_price=42.0, exit_price=43.0, shares=50,
                      followed_plan=True, idea_id=idea_id)
    assert res["pnl"] == 50.0           # (43-42)*50
    assert res["r_multiple"] == 1.0     # 50 / (1.0 * 50)
    print(f"  link: P&L ${res['pnl']}, R {res['r_multiple']}")


def test_short_invierte_signo():
    j = _journal()
    res = j.log_trade(symbol="ABC", entry_price=20.0, exit_price=18.0, shares=10,
                      followed_plan=True, short=True)
    assert res["pnl"] == 20.0           # short: (entrada-salida)*shares = (20-18)*10
    assert res["r_multiple"] is None    # sin idea linkeada, sin riesgo planificado
    print(f"  short: P&L ${res['pnl']}")


def test_stats_agrega_bien():
    j = _journal()
    day = dt.date(2026, 6, 29)
    j.record_ideas([
        _idea("XLF", Lens.MACRO, 42.0, 41.0, 45.0, 50),
        _idea("JMIA", Lens.TECHNICAL, 7.8, 7.6, 8.2, 100),
    ], day)
    macro_id = next(r["id"] for r in j.ideas_for(day) if r["symbol"] == "XLF")
    tech_id = next(r["id"] for r in j.ideas_for(day) if r["symbol"] == "JMIA")

    # ganadora (macro, siguio plan) y perdedora (technical, con desvio)
    j.log_trade(symbol="XLF", entry_price=42.0, exit_price=43.0, shares=50, followed_plan=True, idea_id=macro_id)
    j.log_trade(symbol="JMIA", entry_price=7.8, exit_price=7.6, shares=100, followed_plan=False, idea_id=tech_id)

    s = j.stats()
    assert s["trades"] == 2
    assert s["from_brief"] == 2
    assert s["win_rate"] == 50.0
    assert s["total_pnl"] == 30.0           # +50 (XLF) -20 (JMIA)
    assert s["followed_plan_pct"] == 50.0
    assert s["pnl_by_lens"]["macro"] == 50.0
    assert s["pnl_by_lens"]["technical"] == -20.0
    print(f"  stats: {s}")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"OK {name}")
    print("\nTodos los tests del diario pasaron.")
