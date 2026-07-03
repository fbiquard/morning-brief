"""Tests del tracker: simula resultados con barras sinteticas. Cero dependencias."""

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from brief.journal import Journal
from brief.tracker import evaluate_open_ideas
from brief.types import Direction, Idea, Lens, RiskResult, TradeStructure


class FakeMD:
    """Devuelve barras controladas por simbolo."""

    def __init__(self, bars_by_symbol):
        self._b = bars_by_symbol

    def daily_bars(self, symbol):
        return self._b[symbol]


def _bar(date, lo, hi, close):
    return {"date": date, "open": close, "high": hi, "low": lo, "close": close, "volume": 1}


def _seed_idea(j, symbol, entry, stop, target, shares, day="2026-06-01"):
    idea = Idea(
        symbol=symbol, lens=Lens.TECHNICAL, direction=Direction.LONG,
        thesis="t", bear_case="b",
        structure=TradeStructure(Direction.LONG, entry, stop, target),
        conviction=60, conviction_breakdown={}, leverage_factor=1.0,
        data_caveats="", snapshot_id=f"{symbol}@x",
        risk=RiskResult(True, shares, 50.0, 120.0, 2.4, 0.5, entry * shares),
    )
    j.record_ideas([idea], dt.date.fromisoformat(day))


def test_toca_objetivo_gana():
    j = Journal(":memory:")
    _seed_idea(j, "WIN", entry=100, stop=98, target=106, shares=10)
    md = FakeMD({"WIN": [_bar("2026-06-02", 99, 107, 105)]})   # high 107 >= target 106
    assert evaluate_open_ideas(j, md) == 1
    s = j.sim_stats()
    assert s["by_outcome"]["target"] == 1
    assert s["total_pnl"] == 60.0          # (106-100)*10
    print(f"  objetivo: {s}")


def test_toca_stop_pierde():
    j = Journal(":memory:")
    _seed_idea(j, "LOSS", entry=100, stop=98, target=106, shares=10)
    md = FakeMD({"LOSS": [_bar("2026-06-02", 97, 101, 99)]})   # low 97 <= stop 98
    evaluate_open_ideas(j, md)
    s = j.sim_stats()
    assert s["by_outcome"]["stop"] == 1
    assert s["total_pnl"] == -20.0         # (98-100)*10
    print(f"  stop: {s}")


def test_ambos_mismo_dia_asume_stop():
    j = Journal(":memory:")
    _seed_idea(j, "BOTH", entry=100, stop=98, target=106, shares=10)
    md = FakeMD({"BOTH": [_bar("2026-06-02", 97, 108, 103)]})  # toca ambos -> stop primero
    evaluate_open_ideas(j, md)
    assert j.sim_stats()["by_outcome"]["stop"] == 1


def test_expira_sin_definir():
    j = Journal(":memory:")
    _seed_idea(j, "EXP", entry=100, stop=98, target=106, shares=10)
    bars = [_bar(f"2026-06-0{d}", 99.5, 105.5, 104) for d in range(2, 8)]  # nunca toca, 6 barras
    evaluate_open_ideas(j, FakeMD({"EXP": bars}))
    assert j.sim_stats()["by_outcome"]["expired"] == 1


def test_no_madura_queda_abierta():
    j = Journal(":memory:")
    _seed_idea(j, "OPEN", entry=100, stop=98, target=106, shares=10)
    md = FakeMD({"OPEN": [_bar("2026-06-02", 99.5, 105, 104)]})  # 1 barra, no toca, < horizon
    assert evaluate_open_ideas(j, md) == 0      # no se evalua todavia
    assert j.sim_stats()["trades"] == 0
    assert len(j.open_ideas()) == 1             # sigue abierta


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"OK {name}")
    print("\nTodos los tests del tracker pasaron.")
