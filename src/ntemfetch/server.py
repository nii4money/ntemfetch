"""Localhost bridge used by the Chrome extension.

Listens on 127.0.0.1 only. The extension POSTs {"url": "..."} to /add
and the GUI queues it. Nothing here is reachable from the network.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST, PORT = "127.0.0.1", 8765


def start_bridge(on_add):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _reply(self, code, payload):
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self._reply(204, {})

        def do_GET(self):
            if self.path == "/health":
                self._reply(200, {"ok": True, "app": "NtemFetch"})
            else:
                self._reply(404, {"ok": False})

        def do_POST(self):
            if self.path != "/add":
                return self._reply(404, {"ok": False})
            try:
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length) or b"{}")
                url = str(data.get("url", "")).strip()
                if not url.lower().startswith(("http://", "https://")):
                    raise ValueError("Only http(s) links are supported")
                on_add(url, data.get("filename"))
                self._reply(200, {"ok": True})
            except Exception as exc:
                self._reply(400, {"ok": False, "error": str(exc)})

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    import threading
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
