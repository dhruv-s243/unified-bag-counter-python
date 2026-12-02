"""
TLM FastAPI Server (Port 8000).
Provides REST endpoints, Server-Sent Events (SSE) live telemetry stream,
camera MJPEG feeds, session controls, and shift reports.
"""

from __future__ import annotations

import cv2
import time
import logging
import asyncio
import threading
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse, HTMLResponse
from pydantic import BaseModel
import uvicorn

from common.api_service import ConnectionManager
from common.ui import get_dashboard_html
from .config_loader import TLMSystemConfig, PackerConfig
from .session_manager import SessionManager
from .hardware import RTSPCamera
from .counting import BagCounter

logger = logging.getLogger("bagcounter.tlm.api")


class SessionCreateRequest(BaseModel):
    packer_id: int
    target_count: int
    vehicle_label: Optional[str] = "TRUCK"
    product_code: Optional[str] = "PPC"
    belt_type: Optional[str] = None
    initial_bags: Optional[int] = 0


class TargetUpdateRequest(BaseModel):
    target_count: int


class APIServer:
    def __init__(
        self,
        session_mgr: SessionManager,
        cameras: Dict[str, RTSPCamera],
        counters: Dict[str, BagCounter],
        packers: List[PackerConfig],
        cfg: TLMSystemConfig,
        mjpeg_quality: int = 60,
        mjpeg_max_fps: int = 15,
    ):
        self.session_mgr = session_mgr
        self.cameras = cameras
        self.counters = counters
        self.packers = packers
        self.cfg = cfg
        self.mjpeg_quality = mjpeg_quality
        self.mjpeg_max_fps = mjpeg_max_fps

        self.conn_mgr = ConnectionManager()
        self.app = FastAPI(title=f"{cfg.plant_name} Bagcounter API", version="2.0.0")
        self._server: Optional[uvicorn.Server] = None
        self._thread: Optional[threading.Thread] = None

        self._setup_routes()

    def _setup_routes(self):
        app = self.app

        # CORS
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

        @app.get("/", response_class=HTMLResponse)
        @app.get("/dashboard", response_class=HTMLResponse)
        async def dashboard():
            return HTMLResponse(content=get_dashboard_html())

        @app.get("/health")
        async def health():
            return {"status": "healthy", "plant": self.cfg.plant_name, "service": "tlm_bagcounter_api"}

        @app.get("/api/events")
        async def event_stream():
            q = await self.conn_mgr.connect()
            async def _stream():
                try:
                    while True:
                        data = await q.get()
                        yield data
                except asyncio.CancelledError:
                    self.conn_mgr.disconnect(q)
            return StreamingResponse(_stream(), media_type="text/event-stream")

        @app.get("/api/sessions/active")
        async def get_active_sessions():
            return self.session_mgr.get_active_sessions()

        @app.post("/api/sessions")
        async def create_session(req: SessionCreateRequest):
            try:
                sess = self.session_mgr.create_session(
                    packer_id=req.packer_id,
                    target_count=req.target_count,
                    vehicle_label=req.vehicle_label or "",
                    product_code=req.product_code or "",
                    belt_type=req.belt_type,
                    initial_bags=req.initial_bags or 0
                )
                self.conn_mgr.broadcast("session_created", sess)
                return sess
            except Exception as e:
                raise HTTPException(status_code=400, detail=str(e))

        @app.post("/api/sessions/{packer_id}/stop")
        async def stop_session(packer_id: int):
            sess = self.session_mgr.stop_session(packer_id=packer_id, status="CANCELLED", message="Operator stopped")
            if not sess:
                raise HTTPException(status_code=404, detail="No active session found for packer")
            self.conn_mgr.broadcast("session_stopped", sess)
            return sess

        @app.put("/api/sessions/{packer_id}/target")
        async def update_target(packer_id: int, req: TargetUpdateRequest):
            ok = self.session_mgr.update_target(packer_id, req.target_count)
            if not ok:
                raise HTTPException(status_code=404, detail="No active session found for packer")
            return {"status": "success", "new_target": req.target_count}

        @app.get("/api/cameras")
        async def get_cameras():
            res = []
            for cid, cam in self.cameras.items():
                cntr = self.counters.get(cid)
                res.append({
                    "cam_id": cid,
                    "connected": cam.connected,
                    "role": cntr.cfg.role if cntr else "unknown",
                    "current_count": cntr.current_count if cntr else 0,
                    "is_active": cntr.is_active if cntr else False
                })
            return res

        @app.get("/api/cameras/{cam_id}/stream")
        async def mjpeg_stream(cam_id: str):
            cntr = self.counters.get(cam_id)
            cam = self.cameras.get(cam_id)
            if not cntr or not cam:
                raise HTTPException(status_code=404, detail="Camera not found")

            async def _mjpeg_gen():
                interval = 1.0 / max(self.mjpeg_max_fps, 1)
                while True:
                    frame = None
                    with cntr.frame_lock:
                        if cntr.processed_frame is not None:
                            frame = cntr.processed_frame.copy()
                    if frame is None:
                        ok, f = cam.get_frame()
                        if ok and f is not None:
                            frame = f

                    if frame is not None:
                        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, self.mjpeg_quality])
                        if ok:
                            b = buf.tobytes()
                            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + b + b"\r\n")
                    await asyncio.sleep(interval)

            return StreamingResponse(_mjpeg_gen(), media_type="multipart/x-mixed-replace; boundary=frame")

        @app.get("/api/master/loaders")
        async def get_loaders():
            return [{"packer_id": p.packer_id, "name": p.packer_name, "main_cam": p.main_cam_id, "tlm_cams": p.tlm_cam_ids} for p in self.packers]

    def broadcast_event(self, event_name: str, data: Any):
        self.conn_mgr.broadcast(event_name, data)

    def start_background(self):
        config = uvicorn.Config(self.app, host=self.cfg.api_host, port=self.cfg.api_port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True, name="TLM-FastAPI")
        self._thread.start()
        logger.info("TLM FastAPI server started on http://%s:%d", self.cfg.api_host, self.cfg.api_port)

    def stop(self):
        if self._server:
            self._server.should_exit = True
        logger.info("TLM FastAPI server stopped.")
