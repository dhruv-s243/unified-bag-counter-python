"""
WLM Bagcounter Control API (Port 8888).
Provides REST endpoints for wagon loading automation:
- POST /start-recording: Begins wagon loading session
- POST /complete-vehicle: Marks loading session as completed
- POST /loader-complete: Triggers completion lifecycle
- GET /get-target-for-ai: Queries current active target and loader state
- GET /node-status: Status of Jetson node and workers
- GET /health: Healthcheck
"""

import cv2
import time
import logging
from flask import Flask, request, jsonify, Response
from typing import Any, Dict

logger = logging.getLogger("bagcounter.wlm.routes")


def create_bagcounter_app(workers: Dict[str, Any], app_cfg: Any) -> Flask:
    app = Flask("wlm_bagcounter_control")

    @app.after_request
    def _add_cors_headers(response):
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        return response

    @app.route("/start-recording", methods=["POST"])
    def start_recording():
        data = request.get_json(silent=True) or {}
        loader_name = data.get("loader_name")
        target = int(data.get("target_count", data.get("target", 0)) or 0)
        vehicle_num = data.get("vehicle_number", "NA")
        material = data.get("material_type", "NA")

        worker = workers.get(loader_name)
        if not worker:
            logger.warning("[WLM][API] /start-recording loader not found: %s", loader_name)
            return jsonify({"status": "error", "message": f"Loader {loader_name} not found"}), 404

        worker.reset_counter()
        with worker.state_lock:
            worker.vehicle_target = target
            worker.vehicle_number = str(vehicle_num)
            worker.material_type = str(material)
            worker.start_time = time.strftime("%Y-%m-%d %H:%M:%S")
            worker.is_recording = True
            worker.recorder.start_session(worker.vehicle_number)

        worker.dispatch_initial_count()
        logger.info("[WLM][API] [%s] Started recording for vehicle=%s target=%d", loader_name, vehicle_num, target)
        return jsonify({"status": "success", "message": f"Session started for {loader_name}"}), 200

    @app.route("/complete-vehicle", methods=["POST"])
    @app.route("/loader-complete", methods=["POST"])
    def complete_vehicle():
        data = request.get_json(silent=True) or {}
        loader_name = data.get("loader_name")
        worker = workers.get(loader_name)
        if not worker:
            logger.warning("[WLM][API] /complete-vehicle loader not found: %s", loader_name)
            return jsonify({"status": "error", "message": f"Loader {loader_name} not found"}), 404

        worker.trigger_complete_lifecycle(status="completed")
        logger.info("[WLM][API] [%s] Completed vehicle session", loader_name)
        return jsonify({"status": "success", "message": f"Completed vehicle on {loader_name}"}), 200

    @app.route("/get-target-for-ai", methods=["GET"])
    def get_target_for_ai():
        loader_name = request.args.get("loader_name")
        if loader_name:
            w = workers.get(loader_name)
            if not w:
                return jsonify({"status": "error", "message": "Loader not found"}), 404
            return jsonify({
                "plant": "BOKARO",
                "workflow": "WLM",
                "loader_name": loader_name,
                "target": w.vehicle_target,
                "target_bags": w.vehicle_target,
                "actual": w.total_count,
                "actual_bags": w.total_count,
                "vehicle_number": w.vehicle_number,
                "is_recording": w.is_recording
            }), 200

        res = {}
        for name, w in workers.items():
            res[name] = {
                "target": w.vehicle_target,
                "target_bags": w.vehicle_target,
                "actual": w.total_count,
                "actual_bags": w.total_count,
                "vehicle_number": w.vehicle_number,
                "is_recording": w.is_recording
            }
        return jsonify({"status": "success", "plant": "BOKARO", "workflow": "WLM", "loaders": res}), 200

    @app.route("/api/cameras", methods=["GET"])
    def list_cameras():
        cams = []
        for name, w in workers.items():
            cams.append({
                "loader_name": name,
                "connected": bool(w.cam and w.cam.grabbed),
                "is_active": w.is_active,
                "actual_bags": w.total_count,
                "target_bags": w.vehicle_target,
                "vehicle_number": w.vehicle_number,
            })
        return jsonify({"status": "success", "plant": "BOKARO", "workflow": "WLM", "cameras": cams}), 200

    @app.route("/api/cameras/<loader_name>/stream", methods=["GET"])
    def stream_camera(loader_name: str):
        w = workers.get(loader_name)
        if not w:
            return jsonify({"status": "error", "message": f"Loader {loader_name} not found"}), 404

        def _mjpeg():
            while True:
                frame = None
                with w.frame_lock:
                    if w.processed_frame is not None:
                        frame = w.processed_frame.copy()
                if frame is None and w.cam is not None:
                    ok, f = w.cam.read_latest()
                    if ok and f is not None:
                        frame = f
                if frame is not None:
                    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    if ok:
                        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
                time.sleep(0.1)

        return Response(_mjpeg(), mimetype="multipart/x-mixed-replace; boundary=frame")

    @app.route("/node-status", methods=["GET"])
    def node_status():
        active_count = sum(1 for w in workers.values() if w.is_active)
        return jsonify({
            "status": "online",
            "jetson_id": app_cfg.jetson_id,
            "total_loaders": len(workers),
            "active_loaders": active_count
        }), 200

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "healthy", "service": "wlm_bagcounter_control_8888"}), 200

    return app
