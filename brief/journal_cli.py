"""CLI del diario. Uso:

  python3 -m brief.journal_cli ideas                 # lista las ideas de hoy (con su id)
  python3 -m brief.journal_cli log --idea-id 3 --entry 42.1 --exit 43.0 --shares 59 --followed
  python3 -m brief.journal_cli log --symbol JMIA --entry 7.8 --exit 7.6 --shares 100 --deviated --note "entre tarde"
  python3 -m brief.journal_cli stats                 # la medicion acumulada
"""

from __future__ import annotations

import argparse
import datetime as dt

from .journal import Journal, render_stats


def _cmd_ideas(j: Journal, args) -> None:
    day = dt.date.fromisoformat(args.day) if args.day else dt.date.today()
    rows = j.ideas_for(day)
    if not rows:
        print(f"Sin ideas registradas para {day.isoformat()}.")
        return
    print(f"Ideas de {day.isoformat()}:")
    for r in rows:
        print(f"  [id {r['id']}] {r['symbol']:6s} {r['lens']:9s} conv {r['conviction']:>3}  "
              f"{r['direction']:5s} entrada {r['entry']} | stop {r['stop']} | obj {r['target']}")


def _cmd_log(j: Journal, args) -> None:
    res = j.log_trade(
        symbol=args.symbol, entry_price=args.entry, exit_price=args.exit, shares=args.shares,
        followed_plan=args.followed, note=args.note or "", idea_id=args.idea_id, short=args.short,
    )
    r = f", R {res['r_multiple']}" if res["r_multiple"] is not None else ""
    print(f"Registrado trade #{res['id']} ({res['direction']}): P&L ${res['pnl']}{r}")


def _cmd_stats(j: Journal, args) -> None:
    print(render_stats(j.stats()))


def main() -> None:
    p = argparse.ArgumentParser(prog="journal", description="Diario de trading del Morning Brief")
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("ideas", help="lista ideas de un dia")
    pi.add_argument("--day", help="YYYY-MM-DD (default hoy)")
    pi.set_defaults(fn=_cmd_ideas)

    pl = sub.add_parser("log", help="registra un trade")
    pl.add_argument("--symbol", help="requerido si no pasas --idea-id")
    pl.add_argument("--idea-id", type=int, help="linkea a una idea del brief (hereda direccion y riesgo)")
    pl.add_argument("--entry", type=float, required=True)
    pl.add_argument("--exit", type=float, required=True)
    pl.add_argument("--shares", type=int, required=True)
    pl.add_argument("--short", action="store_true", help="trade en corto (default long)")
    g = pl.add_mutually_exclusive_group(required=True)
    g.add_argument("--followed", dest="followed", action="store_true", help="seguiste el plan")
    g.add_argument("--deviated", dest="followed", action="store_false", help="te desviaste del plan")
    pl.add_argument("--note", help="nota de una linea")
    pl.set_defaults(fn=_cmd_log)

    ps = sub.add_parser("stats", help="medicion acumulada")
    ps.set_defaults(fn=_cmd_stats)

    args = p.parse_args()
    if args.cmd == "log" and not args.symbol and args.idea_id is None:
        p.error("log requiere --symbol o --idea-id")

    j = Journal()
    try:
        # Si linkeas a una idea sin pasar symbol, lo tomamos de la idea.
        if args.cmd == "log" and not args.symbol and args.idea_id is not None:
            row = j.conn.execute("SELECT symbol FROM ideas WHERE id=?", (args.idea_id,)).fetchone()
            if row is None:
                p.error(f"idea_id {args.idea_id} inexistente")
            args.symbol = row["symbol"]
        args.fn(j, args)
    finally:
        j.close()


if __name__ == "__main__":
    main()
