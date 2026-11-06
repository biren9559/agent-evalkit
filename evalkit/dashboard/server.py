"""`evalkit dashboard`: serves the built React UI and the read-only JSON API (stdlib only)."""

from __future__ import annotations

import json
import mimetypes
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from ..config import EvalkitError, Project
from . import api

STATIC_DIR = Path(__file__).parent / "static"

ROUTES = [
    (re.compile(r"^/api/suites$"), lambda p, m, q: api.suites(p, q)),
    (re.compile(r"^/api/runs$"), lambda p, m, q: api.runs(p, q)),
    (re.compile(r"^/api/runs/([^/]+)$"), lambda p, m, q: api.run_detail(p, m[1], q)),
    (re.compile(r"^/api/history$"), lambda p, m, q: api.history(p, q)),
    (re.compile(r"^/api/tasks/(.+)$"), lambda p, m, q: api.task_detail(p, m[1], q)),
    (re.compile(r"^/api/trials/([^/]+)/([^/]+)/file$"), lambda p, m, q: api.trial_file(p, m[1], m[2], q)),
    (re.compile(r"^/api/trials/([^/]+)/([^/]+)$"), lambda p, m, q: api.trial_detail(p, m[1], m[2], q)),
]


def make_handler(project: Project, quiet: bool):
    class Handler(BaseHTTPRequestHandler):
        server_version = "evalkit-dashboard"

        def log_message(self, fmt, *args):  # noqa: D401
            if not quiet:
                sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

        def _send(self, code: int, body: bytes, ctype: str, cache: bool = False) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=31536000, immutable" if cache else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data) -> None:
            self._send(code, json.dumps(data, default=str).encode(), "application/json; charset=utf-8")

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            path = unquote(url.path)
            if path.startswith("/api/"):
                q = {k: v[-1] for k, v in parse_qs(url.query).items()}
                for pattern, fn in ROUTES:
                    m = pattern.match(path)
                    if m:
                        try:
                            return self._json(200, fn(project, m, q))
                        except api.NotFound as e:
                            return self._json(404, {"error": str(e)})
                        except EvalkitError as e:
                            return self._json(400, {"error": str(e)})
                        except Exception as e:  # keep the server up; report the failure
                            traceback.print_exc()
                            return self._json(500, {"error": f"{type(e).__name__}: {e}"})
                return self._json(404, {"error": f"unknown endpoint {path}"})
            return self._static(path)

        def _static(self, path: str):
            if not STATIC_DIR.is_dir():
                return self._send(503, b"Dashboard UI is not built. See dashboard/README.md.", "text/plain")
            rel = path.lstrip("/") or "index.html"
            f = (STATIC_DIR / rel).resolve()
            if STATIC_DIR.resolve() not in f.parents or not f.is_file():
                f = STATIC_DIR / "index.html"   # single-page app: unknown paths get the shell
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            self._send(200, f.read_bytes(), ctype, cache="/assets/" in f.as_posix())

    return Handler


def serve(project: Project, host: str = "127.0.0.1", port: int = 8765, quiet: bool = False) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(project, quiet))
    print(f"evalkit dashboard on http://{host}:{port}  (results: {project.rel(project.db_path)}; Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
