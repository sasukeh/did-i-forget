"""The local web page. Binds to 127.0.0.1 and refuses requests that did not come from this machine's own page."""
import json
import os
import re
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TYPES = {"index.html": "text/html", "app.js": "text/javascript", "dial.js": "text/javascript", "style.css": "text/css"}
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


def make_server(board, port, bind="127.0.0.1", hosts=()):
    allowed = {"localhost", "127.0.0.1", "[::1]"} | set(hosts)

    class Handler(BaseHTTPRequestHandler):
        server_version = "did-i-forget"
        sys_version = ""

        def log_message(self, *a):
            pass

        def send(self, code, body, kind="application/json"):
            body = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def ours(self):
            """A web page elsewhere can point a name at 127.0.0.1, so the Host header must be one we know."""
            return re.sub(r":\d+$", "", self.headers.get("Host") or "").lower() in allowed

        def do_GET(self):
            if not self.ours():
                return self.send(403, '{"error":"unknown host"}')
            path = self.path.split("?")[0]
            if path == "/api/state":
                return self.send(200, json.dumps(board.state(), ensure_ascii=False))
            name = "index.html" if path == "/" else path.lstrip("/")
            if name not in TYPES:
                return self.send(404, '{"error":"not found"}')
            with open(os.path.join(STATIC, name), "rb") as f:
                self.send(200, f.read(), TYPES[name])

        def do_POST(self):
            # The custom header cannot be sent by another site without a CORS preflight, which we never answer.
            if not self.ours() or self.headers.get("X-Did-I-Forget") != "1":
                return self.send(403, '{"error":"forbidden"}')
            try:
                n = int(self.headers.get("Content-Length") or 0)
                d = json.loads(self.rfile.read(n)) if 0 < n < 10_000 else None
                key, at, until = str(d["key"]), d.get("at"), d.get("until")
                if self.path not in ("/api/mark", "/api/jump") or not all(v is None or isinstance(v, (int, float)) for v in (at, until)):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return self.send(400, '{"error":"bad request"}')
            if self.path == "/api/jump":
                try:
                    why = board.jump(key)
                except (OSError, ValueError, subprocess.SubprocessError) as e:
                    why = type(e).__name__
                return self.send(200 if not why else 409, json.dumps({"ok": not why, "why": why}))
            board.marks.put(key[:300], at, until)
            self.send(200, '{"ok":true}')

    return ThreadingHTTPServer((bind, port), Handler)
