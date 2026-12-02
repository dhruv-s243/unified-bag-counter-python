"""Allow running `python -m common.ui` directly."""

import logging
import sys
from . import start_standalone_ui_server

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8500
    srv = start_standalone_ui_server(port=port)
    bound_port = srv.server_address[1]
    print(f"Common Unified UI running -> http://localhost:{bound_port}/", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()
