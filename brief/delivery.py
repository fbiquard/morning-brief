"""Entrega del brief. MVP: email via Resend, o stdout en dry-run."""

from __future__ import annotations

from .config import Secrets


def deliver_stdout(brief_text: str) -> None:
    print(brief_text)


def deliver_email(brief_text: str, subject: str, secrets: Secrets) -> None:
    """Envia el brief por email con Resend. Requiere RESEND_API_KEY y direcciones en .env."""
    if not secrets.resend_api_key:
        raise ValueError("RESEND_API_KEY vacia: setea la clave en .env")
    import requests

    # Remitente robusto: si esta vacio o es el placeholder, usa el de prueba de Resend
    # (sirve para mandarte a vos mismo sin verificar dominio).
    sender = secrets.email_from
    if not sender or "tudominio" in sender:
        sender = "onboarding@resend.dev"

    r = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {secrets.resend_api_key}"},
        json={
            "from": sender,
            "to": [secrets.email_to],
            "subject": subject,
            "text": brief_text,
        },
        timeout=20,
    )
    if not r.ok:
        raise RuntimeError(f"Resend {r.status_code}: {r.text}")
