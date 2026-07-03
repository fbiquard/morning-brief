"""Servidor local del dashboard EN VIVO. Se auto-actualiza solo, sin refrescar a mano.

Uso: python3 -m brief.serve   → abrí http://localhost:8000
Cada vez que la pagina se recarga (automatico cada 2 min) regenera los datos con los
precios del momento. Ctrl+C para parar.
"""

from __future__ import annotations

import http.server
import socketserver

from .dashboard import build_html
from .journal import Journal

PORT = 8000
REFRESH_SECONDS = 120


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_response(404)
            self.end_headers()
            return
        j = Journal()
        try:
            html = build_html(j)
        except Exception as e:
            html = f"<h1>Error generando el dashboard</h1><pre>{type(e).__name__}: {e}</pre>"
        finally:
            j.close()
        # Auto-refresco: la pagina se recarga sola y trae precios frescos.
        html = html.replace("<head>", f"<head><meta http-equiv='refresh' content='{REFRESH_SECONDS}'>", 1)
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # silencio


def main():
    with socketserver.TCPServer(("127.0.0.1", PORT), Handler) as httpd:
        print(f"Dashboard EN VIVO: http://localhost:{PORT}  (se actualiza solo cada {REFRESH_SECONDS}s · Ctrl+C para parar)")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
