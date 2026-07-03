"""Diario — el sistema de registro que vuelve medible el brief.

Dos tablas en SQLite (cero dependencias):
  - ideas:  TODA idea que el brief genero (se persiste sola desde el pipeline).
  - trades: lo que VOS efectivamente operaste (lo registras a mano).

`stats()` cruza ambas para responder la unica pregunta que importa: ¿esto sirve?
Mide proceso (¿seguiste el plan?, P&L por lente) y resultado (P&L, multiplo de R).
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

from .types import Idea

DEFAULT_DB_PATH = str(Path(__file__).resolve().parents[1] / "journal.db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT, symbol TEXT, lens TEXT, direction TEXT, thesis TEXT,
    entry REAL, stop REAL, target REAL, shares INTEGER,
    net_rr REAL, conviction INTEGER, leverage REAL, snapshot_id TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id INTEGER, day TEXT, symbol TEXT, direction TEXT, shares INTEGER,
    entry_price REAL, exit_price REAL, followed_plan INTEGER,
    pnl REAL, r_multiple REAL, note TEXT, created_at TEXT,
    FOREIGN KEY (idea_id) REFERENCES ideas(id)
);
CREATE TABLE IF NOT EXISTS idea_outcomes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id INTEGER UNIQUE, outcome TEXT, exit_price REAL, exit_day TEXT,
    pnl REAL, r_multiple REAL, evaluated_at TEXT,
    FOREIGN KEY (idea_id) REFERENCES ideas(id)
);
CREATE TABLE IF NOT EXISTS portfolio_state (id INTEGER PRIMARY KEY CHECK (id=1), cash REAL);
CREATE TABLE IF NOT EXISTS holdings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT, shares INTEGER, entry REAL, stop REAL, target REAL,
    day_opened TEXT, status TEXT DEFAULT 'open',
    exit_price REAL, exit_day TEXT, pnl REAL, outcome TEXT
);
"""


class Journal:
    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # --- Escritura ---

    def record_ideas(self, ideas: list[Idea], day: dt.date) -> int:
        now = dt.datetime.now().isoformat(timespec="seconds")
        rows = [
            (day.isoformat(), i.symbol, i.lens.value, i.direction.value, i.thesis,
             i.structure.entry, i.structure.stop, i.structure.target,
             i.risk.shares if i.risk else None, i.risk.net_rr if i.risk else None,
             i.conviction, i.leverage_factor, i.snapshot_id, now)
            for i in ideas
        ]
        self.conn.executemany(
            "INSERT INTO ideas (day,symbol,lens,direction,thesis,entry,stop,target,"
            "shares,net_rr,conviction,leverage,snapshot_id,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows,
        )
        self.conn.commit()
        return len(rows)

    def log_trade(
        self, *, symbol: str, entry_price: float, exit_price: float, shares: int,
        followed_plan: bool, note: str = "", idea_id: int | None = None,
        short: bool = False, day: dt.date | None = None,
    ) -> dict:
        day = day or dt.date.today()
        direction = "short" if short else "long"

        # Si esta linkeado a una idea, hereda direccion y el riesgo planificado (para R).
        planned_risk_per_share = None
        if idea_id is not None:
            idea = self.conn.execute("SELECT * FROM ideas WHERE id=?", (idea_id,)).fetchone()
            if idea is None:
                raise ValueError(f"idea_id {idea_id} inexistente")
            direction = idea["direction"]
            planned_risk_per_share = abs(idea["entry"] - idea["stop"])

        sign = 1 if direction == "long" else -1
        pnl = round(sign * (exit_price - entry_price) * shares, 2)
        r_multiple = (
            round(pnl / (planned_risk_per_share * shares), 2)
            if planned_risk_per_share else None
        )

        cur = self.conn.execute(
            "INSERT INTO trades (idea_id,day,symbol,direction,shares,entry_price,exit_price,"
            "followed_plan,pnl,r_multiple,note,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (idea_id, day.isoformat(), symbol, direction, shares, entry_price, exit_price,
             int(followed_plan), pnl, r_multiple, note,
             dt.datetime.now().isoformat(timespec="seconds")),
        )
        self.conn.commit()
        return {"id": cur.lastrowid, "pnl": pnl, "r_multiple": r_multiple, "direction": direction}

    # --- Lectura ---

    def ideas_for(self, day: dt.date) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM ideas WHERE day=? ORDER BY conviction DESC", (day.isoformat(),)
        ).fetchall()

    # --- Simulacion automatica de resultados (el tracker) ---

    def open_ideas(self) -> list[sqlite3.Row]:
        """Ideas que todavia no tienen un resultado simulado."""
        return self.conn.execute(
            "SELECT i.* FROM ideas i LEFT JOIN idea_outcomes o ON o.idea_id = i.id "
            "WHERE o.id IS NULL ORDER BY i.day"
        ).fetchall()

    def record_outcome(self, idea_id: int, outcome: str, exit_price: float,
                       exit_day: str, pnl: float, r_multiple: float | None) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO idea_outcomes "
            "(idea_id,outcome,exit_price,exit_day,pnl,r_multiple,evaluated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (idea_id, outcome, exit_price, exit_day, pnl, r_multiple,
             dt.datetime.now().isoformat(timespec="seconds")),
        )
        self.conn.commit()

    # --- Cartera simulada (compra/vende dentro del presupuesto) ---

    def cash(self, initial: float = 5_000.0) -> float:
        row = self.conn.execute("SELECT cash FROM portfolio_state WHERE id=1").fetchone()
        if row is None:
            self.conn.execute("INSERT INTO portfolio_state (id, cash) VALUES (1, ?)", (initial,))
            self.conn.commit()
            return initial
        return row["cash"]

    def set_cash(self, value: float) -> None:
        self.conn.execute(
            "INSERT INTO portfolio_state (id, cash) VALUES (1, ?) "
            "ON CONFLICT(id) DO UPDATE SET cash=excluded.cash", (value,))
        self.conn.commit()

    def open_holdings(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM holdings WHERE status='open' ORDER BY day_opened").fetchall()

    def closed_holdings(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM holdings WHERE status='closed' ORDER BY exit_day DESC").fetchall()

    def add_holding(self, symbol, shares, entry, stop, target, day) -> None:
        self.conn.execute(
            "INSERT INTO holdings (symbol,shares,entry,stop,target,day_opened,status) "
            "VALUES (?,?,?,?,?,?,'open')", (symbol, shares, entry, stop, target, day))
        self.conn.commit()

    def close_holding(self, hid, exit_price, exit_day, pnl, outcome) -> None:
        self.conn.execute(
            "UPDATE holdings SET status='closed', exit_price=?, exit_day=?, pnl=?, outcome=? WHERE id=?",
            (exit_price, exit_day, pnl, outcome, hid))
        self.conn.commit()

    def reset_portfolio(self, initial: float = 5_000.0) -> None:
        self.conn.execute("DELETE FROM holdings")
        self.conn.execute("DELETE FROM portfolio_state")
        self.conn.commit()
        self.set_cash(initial)

    def sim_stats(self) -> dict:
        rows = self.conn.execute(
            "SELECT o.outcome, o.pnl, o.r_multiple, i.lens "
            "FROM idea_outcomes o JOIN ideas i ON i.id = o.idea_id"
        ).fetchall()
        if not rows:
            return {"trades": 0}
        n = len(rows)
        wins = sum(1 for r in rows if r["pnl"] > 0)
        total_pnl = round(sum(r["pnl"] for r in rows), 2)
        rs = [r["r_multiple"] for r in rows if r["r_multiple"] is not None]
        by_outcome = {o: sum(1 for r in rows if r["outcome"] == o) for o in ("target", "stop", "expired")}
        by_lens: dict[str, float] = {}
        for r in rows:
            by_lens[r["lens"]] = round(by_lens.get(r["lens"], 0.0) + r["pnl"], 2)
        return {
            "trades": n, "win_rate": round(100 * wins / n, 1),
            "total_pnl": total_pnl, "avg_pnl": round(total_pnl / n, 2),
            "total_r": round(sum(rs), 2) if rs else None,
            "avg_r": round(sum(rs) / len(rs), 2) if rs else None,
            "by_outcome": by_outcome, "by_lens": by_lens,
        }

    def stats(self) -> dict:
        c = self.conn
        n_ideas = c.execute("SELECT COUNT(*) FROM ideas").fetchone()[0]
        trades = c.execute("SELECT * FROM trades").fetchall()
        n_trades = len(trades)

        if n_trades == 0:
            return {"ideas": n_ideas, "trades": 0}

        wins = sum(1 for t in trades if t["pnl"] > 0)
        total_pnl = round(sum(t["pnl"] for t in trades), 2)
        followed = sum(1 for t in trades if t["followed_plan"])
        rs = [t["r_multiple"] for t in trades if t["r_multiple"] is not None]
        linked = sum(1 for t in trades if t["idea_id"] is not None)

        by_lens: dict[str, float] = {}
        for t in trades:
            if t["idea_id"]:
                lens = c.execute("SELECT lens FROM ideas WHERE id=?", (t["idea_id"],)).fetchone()
                if lens:
                    by_lens[lens[0]] = round(by_lens.get(lens[0], 0.0) + t["pnl"], 2)

        return {
            "ideas": n_ideas,
            "trades": n_trades,
            "from_brief": linked,                       # cuantos trades salieron de una idea del brief
            "win_rate": round(100 * wins / n_trades, 1),
            "total_pnl": total_pnl,
            "avg_pnl": round(total_pnl / n_trades, 2),
            "avg_r": round(sum(rs) / len(rs), 2) if rs else None,
            "followed_plan_pct": round(100 * followed / n_trades, 1),
            "pnl_by_lens": by_lens,
        }


def render_stats(s: dict) -> str:
    if s["trades"] == 0:
        return f"Ideas generadas: {s['ideas']}\nTrades registrados: 0 — registra operaciones para medir."
    lines = [
        "MEDICION DEL DIARIO", "=" * 40,
        f"Ideas generadas:        {s['ideas']}",
        f"Trades registrados:     {s['trades']}  (del brief: {s['from_brief']})",
        f"Win rate:               {s['win_rate']}%",
        f"P&L total:              ${s['total_pnl']}",
        f"P&L promedio/trade:     ${s['avg_pnl']}",
        f"R promedio:             {s['avg_r'] if s['avg_r'] is not None else 'n/d'}",
        f"Seguiste el plan:       {s['followed_plan_pct']}% de las veces",
        "P&L por lente:",
    ]
    for lens, pnl in sorted(s["pnl_by_lens"].items(), key=lambda x: x[1], reverse=True):
        lines.append(f"    {lens:12s} ${pnl}")
    return "\n".join(lines)
