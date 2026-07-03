"""Conector con Alpaca (paper): el agente coloca las órdenes y Alpaca las maneja en vivo.

Usa órdenes 'bracket': una compra con objetivo (take-profit) y stop (stop-loss) atados.
Alpaca ejecuta la salida sola cuando toca uno u otro. Todo se ve en app.alpaca.markets.
Es PAPER (plata simulada), así que la ejecución autónoma es segura — el humano-en-el-loop
aplica recién con plata real (Schwab), más adelante.
"""

from __future__ import annotations

BASE = "https://paper-api.alpaca.markets/v2"


class AlpacaBroker:
    def __init__(self, api_key: str, secret_key: str):
        if not api_key or not secret_key:
            raise ValueError("Claves de Alpaca vacías: setealas en .env")
        import requests
        self._http = requests.Session()
        self._h = {"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key}

    def account(self) -> dict:
        return self._http.get(f"{BASE}/account", headers=self._h, timeout=20).json()

    def positions(self) -> list[dict]:
        r = self._http.get(f"{BASE}/positions", headers=self._h, timeout=20)
        return r.json() if r.ok else []

    def open_orders(self) -> list[dict]:
        r = self._http.get(f"{BASE}/orders", headers=self._h, params={"status": "open"}, timeout=20)
        return r.json() if r.ok else []

    def submit_bracket(self, symbol: str, qty: int, target: float, stop: float) -> tuple[bool, dict]:
        body = {
            "symbol": symbol, "qty": str(qty), "side": "buy", "type": "market",
            "time_in_force": "day", "order_class": "bracket",
            "take_profit": {"limit_price": round(target, 2)},
            "stop_loss": {"stop_price": round(stop, 2)},
        }
        r = self._http.post(f"{BASE}/orders", headers=self._h, json=body, timeout=20)
        return r.ok, (r.json() if r.content else {})


def push_to_alpaca(broker: AlpacaBroker, idea_rows, budget: float = 100_000.0,
                   max_positions: int = 5, max_pos_pct: float = 0.25,
                   risk_per_trade: float | None = None) -> list[dict]:
    """Coloca en Alpaca las mejores ideas que entren en el presupuesto y no estén ya en cartera."""
    if risk_per_trade is None:
        risk_per_trade = budget * 0.02   # 2% del presupuesto por operación (agresivo — es paper)
    taken = {p["symbol"] for p in broker.positions()} | {o["symbol"] for o in broker.open_orders()}
    n = len(taken)
    decisions = []
    for r in idea_rows:
        if n >= max_positions:
            break
        sym, entry, stop, target = r["symbol"], r["entry"], r["stop"], r["target"]
        asym = sym.replace("-", ".")   # FMP 'BRK-B' -> Alpaca 'BRK.B'
        if asym in taken or not entry or not stop or entry <= stop:
            continue
        qty = int(min(risk_per_trade / (entry - stop), max_pos_pct * budget / entry))
        if qty < 1:
            continue
        ok, resp = broker.submit_bracket(asym, qty, target, stop)
        decisions.append({"symbol": asym, "qty": qty, "ok": ok,
                          "info": resp.get("id") if ok else resp.get("message", str(resp)[:120])})
        if ok:
            taken.add(asym)
            n += 1
    return decisions
