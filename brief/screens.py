"""Stage 1 del embudo — screens deterministas (sin LLM).

Cada lente barre el mercado por su angulo y produce Candidates. Todas aplican el piso de
liquidez del IPS: las small caps entran, la basura iliquida no. La salida es un pool que
el analista (Stage 2) razona y rankea.
"""

from __future__ import annotations

import datetime as dt

from .config import IPS
from .etf_map import etfs_for_event
from .market_data import InstrumentUnavailable, MarketData
from .types import Candidate, InstrumentMeta, Lens


def _passes_liquidity(inst: InstrumentMeta, ips: IPS) -> bool:
    return inst.price >= ips.min_price and inst.avg_daily_volume >= ips.min_avg_daily_volume


def _resolve(md: MarketData, symbol: str, ips: IPS) -> InstrumentMeta | None:
    """Trae el instrumento si existe y pasa el piso de liquidez; si no, None (se saltea)."""
    try:
        inst = md.get_instrument(symbol)
    except InstrumentUnavailable:
        return None
    return inst if _passes_liquidity(inst, ips) else None


def _snapshot_id(symbol: str, day: dt.date) -> str:
    return f"{symbol}@{day.isoformat()}"


def catalyst_screen(md: MarketData, day: dt.date, ips: IPS) -> list[Candidate]:
    """Lente catalizador: quien reporta earnings + como viene el precio."""
    out: list[Candidate] = []
    for row in md.earnings_calendar(day):
        sym = row["symbol"]
        inst = _resolve(md, sym, ips)
        if inst is None:
            continue
        change = md.recent_change_pct(sym, days=10)
        out.append(Candidate(
            instrument=inst,
            lenses=(Lens.CATALYST,),
            raw_signals={"earnings": row, "recent_change_pct": change},
            snapshot_id=_snapshot_id(sym, day),
        ))
    return out


def macro_screen(md: MarketData, day: dt.date, ips: IPS) -> list[Candidate]:
    """Lente macro: evento economico -> ETFs (via tabla curada)."""
    out: list[Candidate] = []
    for event in md.economic_calendar(day):
        for etf in etfs_for_event(event.get("event_key", "")):
            if not ips.allow_leveraged_etfs and etf.leverage_factor > 1.0:
                continue
            inst = _resolve(md, etf.symbol, ips)
            if inst is None:
                continue
            out.append(Candidate(
                instrument=inst,
                lenses=(Lens.MACRO,),
                raw_signals={"event": event, "etf": etf.name, "leverage": etf.leverage_factor},
                snapshot_id=_snapshot_id(etf.symbol, day),
            ))
    return out


def technical_screen(md: MarketData, day: dt.date, ips: IPS) -> list[Candidate]:
    """Lente tecnica: setups sobre el universo liquido."""
    out: list[Candidate] = []
    for row in md.technical_screen():
        sym = row["symbol"]
        inst = _resolve(md, sym, ips)
        if inst is None:
            continue
        out.append(Candidate(
            instrument=inst,
            lenses=(Lens.TECHNICAL,),
            raw_signals={"technical": row["signals"]},
            snapshot_id=_snapshot_id(sym, day),
        ))
    return out


def build_candidate_pool(md: MarketData, day: dt.date, ips: IPS) -> list[Candidate]:
    """Corre las tres lentes y fusiona candidatos repetidos (mismo simbolo, varias lentes)."""
    raw = catalyst_screen(md, day, ips) + macro_screen(md, day, ips) + technical_screen(md, day, ips)

    merged: dict[str, Candidate] = {}
    for c in raw:
        sym = c.instrument.symbol
        if sym in merged:
            prev = merged[sym]
            merged[sym] = Candidate(
                instrument=prev.instrument,
                lenses=tuple(dict.fromkeys(prev.lenses + c.lenses)),  # union ordenada
                raw_signals={**prev.raw_signals, **c.raw_signals},
                snapshot_id=prev.snapshot_id,
            )
        else:
            merged[sym] = c
    return list(merged.values())
