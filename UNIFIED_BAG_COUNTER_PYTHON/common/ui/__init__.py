"""
Common Web Dashboard UI loader and standalone server for WLM & TLM.
"""

from __future__ import annotations

import os
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

logger = logging.getLogger("bagcounter.common.ui")

UI_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_HTML_PATH = os.path.join(UI_DIR, "index.html")


def get_dashboard_html() -> str:
    """Reads and returns the shared WLM + TLM HTML dashboard."""
    with open(INDEX_HTML_PATH, "r", encoding="utf-8") as f:
        return f.read()


def start_standalone_ui_server(host: str = "0.0.0.0", port: int = 8500) -> ThreadingHTTPServer:
    """Starts a lightweight standalone HTTP server serving the unified dashboard."""
    html_bytes = get_dashboard_html().encode("utf-8")

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in ("/", "/dashboard", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format, *args):
            logger.debug("[UI-SERVER] " + format, *args)

    candidates = [port] if port == 0 else [port, 8500, 8800, 9000, 9090, 0]
    last_err = None
    server = None
    for cand in candidates:
        try:
            server = ThreadingHTTPServer((host, cand), _Handler)
            break
        except OSError as ex:
            last_err = ex
            logger.warning("Port %s unavailable for Common UI (%s), trying next...", cand, ex)
    if server is None:
        raise last_err  # type: ignore[misc]

    bound_port = server.server_address[1]
    logger.info("Common Unified UI server listening on http://%s:%d", host, bound_port)
    return server


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    srv = start_standalone_ui_server()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()
