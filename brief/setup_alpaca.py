"""Guarda las claves de Alpaca en .env de forma segura y validada.

Uso:  python3 -m brief.setup_alpaca
Pegás las 2 claves cuando te las pide, valida contra Alpaca, y las guarda LIMPIAS.
"""

from __future__ import annotations

from pathlib import Path

ENV = Path(__file__).resolve().parents[1] / ".env"


def main() -> None:
    import requests

    print("Claves de Alpaca (paper). Generalas frescas en Alpaca ('Generate New Keys')")
    print("y pegá cada una acá cuando te la pida.\n")
    key = input("Pegá la API Key (empieza con PK) y Enter:\n  ").strip()
    secret = input("Pegá la Secret Key y Enter:\n  ").strip()

    if not key or not secret:
        print("\n✗ Faltó una de las dos. Reintentá.")
        return
    if " " in key or " " in secret:
        print("\n✗ Hay un espacio adentro de la clave — copiaste algo de más. Reintentá copiando solo el valor.")
        return

    r = requests.get("https://paper-api.alpaca.markets/v2/account",
                     headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}, timeout=20)
    if not r.ok:
        print(f"\n✗ Alpaca rechazó las claves (HTTP {r.status_code}).")
        print("  Asegurate de que las dos salgan del MISMO 'Generate New Keys', sin texto de más.")
        return

    d = r.json()
    print(f"\n✓ ¡Funcionan! Cuenta {d.get('account_number')} · efectivo ${d.get('cash')}")

    lines = ENV.read_text().splitlines() if ENV.exists() else []
    out, saw_key, saw_sec = [], False, False
    for ln in lines:
        if ln.startswith("ALPACA_API_KEY="):
            out.append(f"ALPACA_API_KEY={key}"); saw_key = True
        elif ln.startswith("ALPACA_SECRET_KEY="):
            out.append(f"ALPACA_SECRET_KEY={secret}"); saw_sec = True
        else:
            out.append(ln)
    if not saw_key:
        out.append(f"ALPACA_API_KEY={key}")
    if not saw_sec:
        out.append(f"ALPACA_SECRET_KEY={secret}")
    ENV.write_text("\n".join(out) + "\n")
    print("✓ Guardado limpio en .env. Ya podés conectar el agente.")


if __name__ == "__main__":
    main()
