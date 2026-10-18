"""Egress-logging proxy — observe where a sandboxed agent tries to connect.

Phase 2 of dynamic validation. The sandbox runs the agent with ``HTTP_PROXY`` /
``HTTPS_PROXY`` pointed at this proxy, so the agent's HTTP(S) clients (requests,
httpx, the OpenAI SDK, node fetch, …) route through it. The proxy **logs the
destination host of every request and then denies it** (returns 403 / refuses the
tunnel). That reveals which models/tools/hosts the agent reaches — at the host
level, with no TLS interception and no real external calls — purely by routing the
environment, never by changing the agent's code.

Pure stdlib + threads, so it is fully testable offline (no Docker needed).
"""

from __future__ import annotations

import http.server
import threading
from urllib.parse import urlparse


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):  # silence stderr access logs
        return

    def _record(self, host: str) -> None:
        if host:
            self.server.destinations.append(host.lower())  # type: ignore[attr-defined]

    def do_CONNECT(self):  # noqa: N802 — HTTPS tunnels: "CONNECT host:443"
        self._record(self.path.split(":")[0])
        self._deny()

    def _http(self):
        # Proxied plain-HTTP requests carry an absolute URI: "GET http://host/path".
        host = urlparse(self.path).hostname or self.path
        self._record(host)
        self._deny()

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = _http

    def _deny(self):
        body = b"egress denied by AgentFortress sandbox (destination logged)"
        try:
            self.send_response(403)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass


class EgressLogProxy:
    """A threaded logging proxy. ``start()`` returns the bound port; ``hosts()``
    returns the unique destinations observed so far."""

    def __init__(self) -> None:
        self.destinations: list[str] = []
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int | None = None

    def start(self) -> int:
        self._server = http.server.ThreadingHTTPServer(("0.0.0.0", 0), _Handler)
        self._server.destinations = self.destinations  # type: ignore[attr-defined]
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def hosts(self) -> list[str]:
        return sorted(set(self.destinations))

    def __enter__(self) -> EgressLogProxy:
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop()
