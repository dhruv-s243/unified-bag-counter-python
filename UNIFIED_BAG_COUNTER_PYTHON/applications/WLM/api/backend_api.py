"""
WLM Central Python Backend Service (Port 5050).
Pure Python Flask server replacing legacy Java backend on port 5050:
- POST /api/send-count: Ingests live telemetry and vehicle completion
- GET /api/live-counts: Instantaneous loader counts
- GET /api/records: Historical loading records
- POST /dcsrelay/start: Triggers conveyor start via TCP socket
- POST /dcsrelay/stop: Triggers conveyor stop via TCP socket
- GET /dcsrelay/status: Relay connection health and mappings
- GET /health: Backend service health
"""

import json
import queue
import time
import logging
import threading
from flask import Flask, request, jsonify, Response
from common.ui import get_dashboard_html
from ..database import DatabaseService
from ..hardware import DcsRelayService

logger = logging.getLogger("bagcounter.wlm.backend_api")


class _FlaskSSEBroadcaster:
    """Thread-safe SSE broadcaster for WLM Port 5050 Flask dashboard."""
    def __init__(self):
        self._clients = set()
        self._lock = threading.Lock()

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=100)
        with self._lock:
            self._clients.add(q)
        return q

    def unsubscribe(self, q: queue.Queue):
        with self._lock:
            self._clients.discard(q)

    def broadcast(self, event_name: str, data):
        payload = {"event": event_name, "data": data}
        raw = f"event: {event_name}\ndata: {json.dumps(payload, default=str)}\n\n"
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(raw)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(raw)
                except Exception:
                    self.unsubscribe(q)
            except Exception:
                self.unsubscribe(q)


def create_backend_app(db: DatabaseService, relay_service: DcsRelayService) -> Flask:
    app = Flask("wlm_central_backend")
    broadcaster = _FlaskSSEBroadcaster()

    @app.after_request
    def _add_cors_headers(response):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        return response

    @app.route("/", methods=["GET"])
    @app.route("/dashboard", methods=["GET"])
    def dashboard():
        return Response(get_dashboard_html(), mimetype="text/html")

    @app.route("/api/events", methods=["GET"])
    def event_stream():
        q = broadcaster.subscribe()

        def _gen():
            try:
                yield "event: connected\ndata: {\"plant\": \"BOKARO\", \"workflow\": \"WLM\"}\n\n"
                while True:
                    try:
                        msg = q.get(timeout=15.0)
                        yield msg
                    except queue.Empty:
                        yield ": keepalive\n\n"
            finally:
                broadcaster.unsubscribe(q)

        return Response(_gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.route("/api/send-count", methods=["POST"])
    def receive_count():
        data = request.get_json(silent=True) or {}
        loader_name = data.get("loader_name", "")
        status = data.get("status", "counting")

        if not loader_name:
            logger.warning("[WLM][API] /api/send-count rejected: missing loader_name | payload=%s", data)
            return jsonify({"status": "error", "message": "loader_name required"}), 400

        normalized = dict(data)
        normalized.setdefault("plant", "BOKARO")
        normalized.setdefault("workflow", "WLM")
        actual_val = int(normalized.get("actual_bags", normalized.get("actual_count", normalized.get("count", 0))) or 0)
        target_val = int(normalized.get("target_bags", normalized.get("target", 0)) or 0)
        normalized["actual_bags"] = actual_val
        normalized["target_bags"] = target_val
        normalized["count"] = actual_val
        normalized["target"] = target_val

        logger.info("[WLM][API] Received count update on /api/send-count: loader=%s actual_bags=%d target_bags=%d status=%s",
                    loader_name, actual_val, target_val, status)

        try:
            if status == "completed":
                rec_id = db.save_final_count(normalized)
                broadcaster.broadcast("session_complete", normalized)
                logger.info("[WLM][DATABASE] Saved final session record #%s for %s", rec_id, loader_name)
            else:
                db.save_live_count(normalized)
                broadcaster.broadcast("count_update", normalized)
        except Exception as ex:
            logger.error("[WLM][DATABASE] Failed persisting count update for %s: %s", loader_name, ex, exc_info=True)
            return jsonify({"status": "error", "message": str(ex)}), 500

        return jsonify({"status": "success", "received": normalized}), 200

    @app.route("/dcsrelay/start", methods=["POST"])
    def dcs_start():
        data = request.get_json(silent=True) or {}
        loader_name = data.get("loader_name")
        ip = data.get("ip")
        channel = data.get("channel")
        port = data.get("port")

        success, msg = relay_service.start_relay(loader_name=loader_name, ip=ip, channel=channel, port=port)
        db.log_relay_event(loader_name or "DIRECT", "START", ip or "CONFIG", channel or 0,
                           "SUCCESS" if success else "FAILED", msg)
        return jsonify({"status": "success" if success else "error", "message": msg}), (200 if success else 500)

    @app.route("/dcsrelay/stop", methods=["POST"])
    def dcs_stop():
        data = request.get_json(silent=True) or {}
        loader_name = data.get("loader_name")
        ip = data.get("ip")
        channel = data.get("channel")
        port = data.get("port")

        success, msg = relay_service.stop_relay(loader_name=loader_name, ip=ip, channel=channel, port=port)
        db.log_relay_event(loader_name or "DIRECT", "STOP", ip or "CONFIG", channel or 0,
                           "SUCCESS" if success else "FAILED", msg)
        return jsonify({"status": "success" if success else "error", "message": msg}), (200 if success else 500)

    @app.route("/dcsrelay/status", methods=["GET"])
    def dcs_status():
        return jsonify({"status": "success", "data": relay_service.get_status_all()}), 200

    @app.route("/api/records", methods=["GET"])
    def records():
        limit = request.args.get("limit", 50, type=int)
        rows = db.get_records(limit=limit)
        logger.debug("[WLM][DASHBOARD] Latest WLM records retrieved: %d rows", len(rows))
        return jsonify({"status": "success", "plant": "BOKARO", "workflow": "WLM", "records": rows}), 200

    @app.route("/api/live-counts", methods=["GET"])
    def live_counts():
        rows = db.get_live_counts()
        logger.debug("[WLM][DASHBOARD] Latest WLM live counts retrieved: %d loaders", len(rows))
        return jsonify({"status": "success", "plant": "BOKARO", "workflow": "WLM", "live_counts": rows}), 200

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "healthy", "plant": "BOKARO", "workflow": "WLM", "service": "wlm_python_backend_5050"}), 200

    return app
