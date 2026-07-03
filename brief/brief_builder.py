"""Stage 3 — compone el brief en texto a partir de las ideas que pasaron riesgo."""

from __future__ import annotations

import datetime as dt

from .types import Idea

ANGLE = {"macro": "MACRO", "catalyst": "CATALIZADOR", "technical": "TECNICA"}


def render_brief(ideas: list[Idea], day: dt.date) -> str:
    lines = [f"BRIEF DEL DIA — {day.isoformat()}", "=" * 48, ""]

    if not ideas:
        lines.append("Hoy no hay setups claros que pasen los filtros de riesgo.")
        lines.append("(Un dia sin ideas es una respuesta valida, no una falla.)")
        return "\n".join(lines)

    for n, idea in enumerate(ideas, 1):
        r = idea.risk
        lev = f" [APALANCADO {idea.leverage_factor:g}x]" if idea.leverage_factor > 1 else ""
        lines += [
            f"#{n}  {idea.symbol}  ({ANGLE[idea.lens.value]})  conviccion {idea.conviction}/100{lev}",
            f"    Tesis:   {idea.thesis}",
            f"    Riesgo:  {idea.bear_case}",
            f"    Plan:    {idea.direction.value.upper()} entrada {idea.structure.entry} | "
            f"stop {idea.structure.stop} | objetivo {idea.structure.target}",
        ]
        if r:
            lines.append(
                f"    Tamaño:  {r.shares} acc | riesgo ${r.risk_dollars} | "
                f"reward ${r.reward_dollars} | R:R neto {r.net_rr} | costo est. ${r.cost_estimate}"
            )
            for w in r.warnings:
                lines.append(f"    ⚠ {w}")
        if idea.data_caveats:
            lines.append(f"    Nota:    {idea.data_caveats}")
        lines.append("")

    lines += ["-" * 48, "Vos decidis y operas. Registra cada trade en el diario para medir si esto sirve."]
    return "\n".join(lines)
