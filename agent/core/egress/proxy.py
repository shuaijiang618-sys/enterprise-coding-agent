"""Allowlist HTTP 正向代理（plan D10/D12）；支持 CONNECT。"""

from __future__ import annotations

import logging
import select
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from agent.core.egress.allowlist import EGRESS_DENIED, EGRESS_UPSTREAM_ERROR, is_host_allowed
from agent.core.settings import EGRESS_PROXY_HOST, EGRESS_PROXY_PORT

logger = logging.getLogger("agent.egress.proxy")

_server: ThreadingHTTPServer | None = None
_thread: threading.Thread | None = None


class _EgressHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        logger.debug("egress_proxy " + fmt, *args)

    def _deny(self, code: str = EGRESS_DENIED) -> None:
        body = code.encode("utf-8")
        self.send_response(403)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Egress-Error", code)
        self.end_headers()
        self.wfile.write(body)
        logger.info("egress_denied host=%s", getattr(self, "_target_host", "?"))

    def _host_from_path(self) -> str | None:
        parsed = urlparse(self.path)
        if parsed.hostname:
            return parsed.hostname
        # absolute-form missing — use Host header
        host = self.headers.get("Host", "")
        return host.split(":")[0].strip() or None

    def do_CONNECT(self) -> None:  # noqa: N802
        host_port = self.path
        host = host_port.split(":")[0].strip()
        self._target_host = host
        if not is_host_allowed(host):
            self._deny(EGRESS_DENIED)
            return
        try:
            port = int(host_port.split(":")[1]) if ":" in host_port else 443
            upstream = socket.create_connection((host, port), timeout=30)
        except OSError:
            body = EGRESS_UPSTREAM_ERROR.encode("utf-8")
            self.send_response(502)
            self.send_header("X-Egress-Error", EGRESS_UPSTREAM_ERROR)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200, "Connection Established")
        self.end_headers()
        try:
            self._tunnel(self.connection, upstream)
        finally:
            upstream.close()

    def _tunnel(self, client: socket.socket, upstream: socket.socket) -> None:
        client.setblocking(False)
        upstream.setblocking(False)
        while True:
            r, _, _ = select.select([client, upstream], [], [], 60)
            if not r:
                break
            for sock in r:
                other = upstream if sock is client else client
                try:
                    data = sock.recv(65536)
                except OSError:
                    return
                if not data:
                    return
                try:
                    other.sendall(data)
                except OSError:
                    return

    def do_GET(self) -> None:  # noqa: N802
        self._proxy_request()

    def do_POST(self) -> None:  # noqa: N802
        self._proxy_request()

    def do_PUT(self) -> None:  # noqa: N802
        self._proxy_request()

    def do_HEAD(self) -> None:  # noqa: N802
        self._proxy_request()

    def do_DELETE(self) -> None:  # noqa: N802
        self._proxy_request()

    def do_PATCH(self) -> None:  # noqa: N802
        self._proxy_request()

    def _proxy_request(self) -> None:
        import http.client

        parsed = urlparse(self.path)
        host = parsed.hostname or self._host_from_path()
        self._target_host = host or ""
        if not host or not is_host_allowed(host):
            self._deny(EGRESS_DENIED)
            return
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length) if length else None
        try:
            if parsed.scheme == "https":
                conn = http.client.HTTPSConnection(host, port, timeout=30)
            else:
                conn = http.client.HTTPConnection(host, port, timeout=30)
            headers = {k: v for k, v in self.headers.items() if k.lower() != "proxy-connection"}
            conn.request(self.command, path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() in {"transfer-encoding", "connection"}:
                    continue
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            conn.close()
        except OSError:
            body_err = EGRESS_UPSTREAM_ERROR.encode("utf-8")
            self.send_response(502)
            self.send_header("X-Egress-Error", EGRESS_UPSTREAM_ERROR)
            self.send_header("Content-Length", str(len(body_err)))
            self.end_headers()
            self.wfile.write(body_err)
            logger.info("egress_upstream_error host=%s", host)


def start_egress_proxy(
    host: str | None = None, port: int | None = None
) -> ThreadingHTTPServer:
    """启动代理线程；已启动则复用。"""

    global _server, _thread
    if _server is not None:
        return _server
    bind_host = host or EGRESS_PROXY_HOST
    bind_port = int(port or EGRESS_PROXY_PORT)
    _server = ThreadingHTTPServer((bind_host, bind_port), _EgressHandler)
    _thread = threading.Thread(target=_server.serve_forever, name="lx-egress-proxy", daemon=True)
    _thread.start()
    logger.info("egress_proxy_started host=%s port=%s", bind_host, bind_port)
    return _server


def stop_egress_proxy() -> None:
    global _server, _thread
    if _server is not None:
        _server.shutdown()
        _server = None
        _thread = None
