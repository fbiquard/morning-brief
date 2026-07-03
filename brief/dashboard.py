"""Genera un dashboard HTML del experimento desde journal.db y lo abre en el navegador.

Uso: python3 -m brief.dashboard
Lo podes correr cuando quieras: siempre muestra el estado actual (ideas, resultados, barra).
"""

from __future__ import annotations

import datetime as dt
import subprocess
from pathlib import Path

from .config import IPS, Secrets
from .journal import Journal
from .market_data import FMPMarketData

CHECKIN = dt.date(2026, 7, 28)
BAR_TRADES, BAR_WINRATE = 30, 50.0

OUTCOME_BADGE = {
    "target": ("✓ objetivo", "#16a34a", "#dcfce7"),
    "stop": ("✗ stop", "#dc2626", "#fee2e2"),
    "expired": ("= cerro", "#64748b", "#f1f5f9"),
    None: ("⏳ en curso", "#a16207", "#fef9c3"),
}
LENS_ES = {"technical": "Técnica", "catalyst": "Catalizador", "macro": "Macro"}


def _row(c, prices: dict) -> str:
    outcome = c["outcome"]
    price_now = prices.get(c["symbol"])
    if outcome is None and price_now is not None:
        span = (c["target"] - c["stop"]) or 1
        pct = max(0, min(100, (price_now - c["stop"]) / span * 100))
        badge_cell = (f"<span class='badge' style='color:#a16207;background:#fff7ed'>"
                      f"⏳ {pct:.0f}% al obj.</span>")
    else:
        btxt, bcol, bbg = OUTCOME_BADGE.get(outcome)
        badge_cell = f"<span class='badge' style='color:{bcol};background:{bbg}'>{btxt}</span>"
    if price_now is not None:
        pcol = "#16a34a" if price_now >= c["entry"] else "#dc2626"
        price_cell = f"<span style='color:{pcol}'>${price_now:.2f}</span>"
    else:
        price_cell = "—"
    pnl = c["pnl"]
    pnl_html = "—" if pnl is None else f"<span style='color:{'#16a34a' if pnl >= 0 else '#dc2626'}'>${pnl:.2f}</span>"
    lev = f" <span class='lev'>{c['leverage']:g}x</span>" if c["leverage"] and c["leverage"] > 1 else ""
    invested = (c["shares"] or 0) * (c["entry"] or 0)
    return f"""<tr>
      <td>{c['day']}</td>
      <td><b>{c['symbol']}</b>{lev}</td>
      <td class='num'>{c['shares']}</td>
      <td class='num'>${invested:,.0f}</td>
      <td>{LENS_ES.get(c['lens'], c['lens'])}</td>
      <td class='num'>{c['conviction']}</td>
      <td class='num'>{c['entry']}</td>
      <td class='num'>{c['stop']}</td>
      <td class='num'>{c['target']}</td>
      <td class='num'>{price_cell}</td>
      <td class='num'>{c['net_rr']}</td>
      <td>{badge_cell}</td>
      <td class='num'>{pnl_html}</td>
    </tr>"""


def _portfolio_section(j: Journal, prices: dict, capital: float) -> str:
    cash = j.cash(capital)
    opens = j.open_holdings()
    closeds = j.closed_holdings()
    open_value = sum(h["shares"] * prices.get(h["symbol"], h["entry"]) for h in opens)
    equity = cash + open_value
    ret = (equity / capital - 1) * 100
    realized = round(sum(c["pnl"] for c in closeds), 2)
    wins = sum(1 for c in closeds if c["pnl"] > 0)
    wr = f"{100 * wins / len(closeds):.0f}%" if closeds else "—"
    ecol = "#16a34a" if equity >= capital else "#dc2626"

    pos = ""
    for h in opens:
        pnow = prices.get(h["symbol"])
        if pnow is not None:
            upnl = (pnow - h["entry"]) * h["shares"]
            ucol = "#16a34a" if upnl >= 0 else "#dc2626"
            pos += (f"<tr><td><b>{h['symbol']}</b></td><td class='num'>{h['shares']}</td>"
                    f"<td class='num'>{h['entry']}</td><td class='num'>${pnow:.2f}</td>"
                    f"<td class='num'>${h['shares'] * pnow:,.0f}</td>"
                    f"<td class='num'><span style='color:{ucol}'>${upnl:+.0f}</span></td></tr>")
        else:
            pos += (f"<tr><td><b>{h['symbol']}</b></td><td class='num'>{h['shares']}</td>"
                    f"<td class='num'>{h['entry']}</td><td>—</td><td>—</td><td>—</td></tr>")
    pos = pos or "<tr><td colspan='6'>Sin posiciones abiertas todavía.</td></tr>"

    closed_tbl = ""
    if closeds:
        cr = ""
        for c in closeds[:12]:
            pcol = "#16a34a" if c["pnl"] >= 0 else "#dc2626"
            cr += (f"<tr><td><b>{c['symbol']}</b></td><td class='num'>{c['shares']}</td>"
                   f"<td>{c['day_opened']}</td><td class='num'>${c['entry']:.2f}</td>"
                   f"<td>{c['exit_day']}</td><td class='num'>${c['exit_price']:.2f}</td>"
                   f"<td>{c['outcome']}</td>"
                   f"<td class='num'><span style='color:{pcol}'>${c['pnl']:+.2f}</span></td></tr>")
        closed_tbl = (f"<h2>Operaciones cerradas — {len(closeds)} · acierto {wr} · "
                      f"realizado <span style='color:{'#16a34a' if realized >= 0 else '#dc2626'}'>${realized:+,.2f}</span></h2>"
                      f"<table><thead><tr><th>Símbolo</th><th>Cant.</th><th>Entró (día)</th><th>Entró ($)</th>"
                      f"<th>Salió (día)</th><th>Salió ($)</th><th>Motivo</th><th>P&L</th></tr></thead>"
                      f"<tbody>{cr}</tbody></table>")

    return f"""<h2>💼 Cartera simulada — el agente compra y vende dentro de ${capital:,.0f}</h2>
<div class='status'>
  <div><span>Capital inicial</span><b>${capital:,.0f}</b></div>
  <div><span>Efectivo libre</span><b>${cash:,.0f}</b></div>
  <div><span>En posiciones</span><b>${open_value:,.0f}</b></div>
  <div><span>Equity total</span><b style='color:{ecol}'>${equity:,.0f}</b></div>
  <div><span>Retorno</span><b style='color:{ecol}'>{ret:+.1f}%</b></div>
</div>
<table><thead><tr><th>Símbolo</th><th>Cant.</th><th>Entrada</th><th>Precio actual</th><th>Valor</th><th>P&L no realiz.</th></tr></thead>
<tbody>{pos}</tbody></table>
{closed_tbl}"""


def build_html(j: Journal) -> str:
    today = dt.date.today()
    ideas = j.conn.execute(
        "SELECT i.day,i.symbol,i.shares,i.lens,i.direction,i.conviction,i.entry,i.stop,i.target,"
        "i.net_rr,i.leverage,o.outcome,o.pnl,o.r_multiple "
        "FROM ideas i LEFT JOIN idea_outcomes o ON o.idea_id=i.id "
        "ORDER BY i.day DESC, i.conviction DESC"
    ).fetchall()
    s = j.sim_stats()
    started = min((i["day"] for i in ideas), default=today.isoformat())
    days_to_checkin = (CHECKIN - today).days

    # Tarjetas de la barra go/no-go
    n_trades = s.get("trades", 0)
    win = s.get("win_rate")
    total_r = s.get("total_r")
    total_pnl = s.get("total_pnl")

    def card(label, value, ok, target):
        col = "#16a34a" if ok else "#64748b"
        return f"""<div class='card'><div class='card-label'>{label}</div>
          <div class='card-value' style='color:{col}'>{value}</div>
          <div class='card-target'>meta: {target}</div></div>"""

    bar_cards = (
        card("Trades simulados", n_trades, n_trades >= BAR_TRADES, f"≥ {BAR_TRADES}")
        + card("Tasa de acierto", f"{win}%" if win is not None else "—",
               win is not None and win >= BAR_WINRATE, f"≥ {BAR_WINRATE:.0f}%")
        + card("R total", total_r if total_r is not None else "—",
               total_r is not None and total_r > 0, "> 0  (positivo)")
        + card("P&L simulado", f"${total_pnl}" if total_pnl is not None else "—",
               total_pnl is not None and total_pnl > 0, "ganar plata")
    )

    sim_note = ("" if n_trades else
                "<p class='note'>Todavía no hay resultados: las ideas necesitan unos días para "
                "madurar (tocar objetivo, stop o cerrar a los 5 días). Volvé a abrir esto en unos días.</p>")

    # Precio actual de las ideas abiertas (para ver la evolucion en vivo). Si falla, se omite.
    prices: dict[str, float] = {}
    need = {i["symbol"] for i in ideas if i["outcome"] is None}
    need |= {h["symbol"] for h in j.open_holdings()}
    if need:
        try:
            md = FMPMarketData(Secrets().market_data_api_key)
            for sym in need:
                try:
                    prices[sym] = md.get_instrument(sym).price
                except Exception:
                    pass
        except Exception:
            pass
    portfolio_html = _portfolio_section(j, prices, IPS().equity)

    rows = "\n".join(_row(i, prices) for i in ideas) or "<tr><td colspan='13'>Sin ideas todavía.</td></tr>"

    capital = IPS().equity
    invested_open = sum((i["shares"] or 0) * (i["entry"] or 0) for i in ideas if i["outcome"] is None)
    over = invested_open > capital
    pnl_col = "#16a34a" if (total_pnl or 0) >= 0 else "#dc2626"
    pnl_val = f"${total_pnl}" if n_trades else "—"
    warn = (f"<p class='note' style='border-color:#fca5a5;color:#b91c1c'>⚠ Las ideas abiertas suman "
            f"más que tu capital de ${capital:,.0f}. No podés tomarlas todas — elegí las de mayor "
            f"convicción (1-3 por vez).</p>" if over else "")
    totals = f"""<h2>Totales</h2>
<div class='status'>
  <div><span>Invertido (si tomaras las abiertas)</span><b style="color:{'#dc2626' if over else 'var(--t)'}">${invested_open:,.0f}</b></div>
  <div><span>Tu capital</span><b>${capital:,.0f}</b></div>
  <div><span>P&L simulado total</span><b style='color:{pnl_col}'>{pnl_val}</b></div>
</div>{warn}"""

    return f"""<!doctype html><html lang='es'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Morning Brief — Dashboard</title>
<style>
:root{{--b:#e2e8f0;--t:#0f172a;--m:#64748b}}
*{{box-sizing:border-box}}
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:var(--t);
  background:#f8fafc;margin:0;padding:32px;line-height:1.5}}
.wrap{{max-width:1000px;margin:0 auto}}
h1{{font-size:26px;margin:0 0 4px}}
.sub{{color:var(--m);margin:0 0 24px}}
.status{{display:flex;gap:24px;flex-wrap:wrap;background:#fff;border:1px solid var(--b);
  border-radius:12px;padding:16px 20px;margin-bottom:24px}}
.status div span{{display:block;font-size:13px;color:var(--m)}}
.status div b{{font-size:20px}}
h2{{font-size:15px;text-transform:uppercase;letter-spacing:.5px;color:var(--m);margin:28px 0 12px}}
.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}
.card{{background:#fff;border:1px solid var(--b);border-radius:12px;padding:16px}}
.card-label{{font-size:13px;color:var(--m)}}
.card-value{{font-size:28px;font-weight:700;margin:4px 0}}
.card-target{{font-size:12px;color:var(--m)}}
table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--b);
  border-radius:12px;overflow:hidden;font-size:14px}}
th,td{{padding:10px 12px;text-align:left;border-bottom:1px solid var(--b)}}
th{{font-size:12px;text-transform:uppercase;color:var(--m);background:#f1f5f9}}
td.num{{text-align:right;font-variant-numeric:tabular-nums}}
tr:last-child td{{border-bottom:none}}
.badge{{padding:3px 8px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}}
.lev{{font-size:11px;color:#b45309;background:#fef3c7;padding:1px 5px;border-radius:4px}}
.note{{color:var(--m);background:#fff;border:1px dashed var(--b);border-radius:10px;padding:14px;font-size:14px}}
.foot{{color:var(--m);font-size:13px;margin-top:24px;text-align:center}}
@media(max-width:700px){{.cards{{grid-template-columns:repeat(2,1fr)}}}}
</style></head><body><div class='wrap'>
<h1>🤖 Morning Brief — Panel del experimento</h1>
<p class='sub'>Simulación con plata ficticia · actualizado {today.strftime('%d/%m/%Y %H:%M')}</p>

<div class='status'>
  <div><span>Arrancó</span><b>{started}</b></div>
  <div><span>Días para el check-in</span><b>{days_to_checkin}</b></div>
  <div><span>Ideas generadas</span><b>{len(ideas)}</b></div>
  <div><span>Resultados simulados</span><b>{n_trades}</b></div>
</div>

{portfolio_html}

<h2>¿Pasa la barra? (go / no-go del 28/07)</h2>
<div class='cards'>{bar_cards}</div>
{sim_note}

<h2>Ideas y resultados</h2>
<table>
<thead><tr><th>Día</th><th>Símbolo</th><th>Cant. acc</th><th>Invertido</th><th>Lente</th><th>Conv.</th><th>Entrada</th>
<th>Stop</th><th>Objetivo</th><th>Precio actual</th><th>R:R</th><th>Resultado</th><th>P&L</th></tr></thead>
<tbody>{rows}</tbody>
</table>

{totals}

<p class='foot'>Vos decidís y operás. El robot solo sugiere y mide. El pasado no garantiza el futuro.</p>
</div></body></html>"""


def generate(open_browser: bool = True) -> Path:
    """Construye dashboard.html con los datos actuales. open_browser=False para el run diario."""
    j = Journal()
    html = build_html(j)
    j.close()
    out = Path(__file__).resolve().parents[1] / "dashboard.html"
    out.write_text(html, encoding="utf-8")
    if open_browser:
        subprocess.run(["open", str(out)], check=False)
    return out


def main() -> None:
    out = generate(open_browser=True)
    print(f"Dashboard generado: {out}")


if __name__ == "__main__":
    main()
