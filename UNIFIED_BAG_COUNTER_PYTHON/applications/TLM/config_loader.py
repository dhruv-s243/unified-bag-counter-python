"""
Unified TLM Configuration Loader for JK Lakshmi and Patratu plants.
Combines configuration parsers for multi-packer, multi-belt, multi-camera,
and industrial LED/relay setups while preserving individual plant differences.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import os
import re
from typing import Dict, List, Optional

logger = logging.getLogger("bagcounter.tlm.config")


@dataclass
class CameraConfig:
    """Per-camera configuration."""
    cam_id: str
    rtsp_url: str
    role: str = "tlm"              # "main" | "tlm"
    packer_id: Optional[int] = None
    tlm_id: Optional[int] = None
    confidence: float = 0.28
    iou_threshold: float = 0.30
    max_age: int = 25
    min_hits: int = 2
    counting_line_y: float = 0.50
    counting_direction: str = "up" # "up" | "down"
    center_dot_position: float = 0.50
    recording_fps: float = 15.0
    fallback_line_y: float = 0.65
    relay_ip: Optional[str] = None
    relay_port: int = 5000
    relay_start_cmd: str = "*R1#1#$#"
    relay_stop_cmd: str = "*R1#0#$#"


@dataclass
class PackerConfig:
    """Configuration for one physical packer line."""
    packer_id: int
    packer_name: str
    main_cam_id: str
    tlm_cam_ids: List[str] = field(default_factory=list)
    belt_mappings: Dict[str, List[str]] = field(default_factory=dict) # belt_type -> list[cam_ids]


@dataclass
class TLMSystemConfig:
    """Master configuration for the unified TLM system (JK Lakshmi & Patratu)."""
    plant_name: str = "TLM Plant"
    # API / network
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "*"
    auth_username: str = "admin"
    auth_password: str = "adminpwd"
    auth_token_expire_hours: int = 24
    ui_callback_url: str = ""       # optional Java/UI server URL for push updates

    # Model / inference
    model_path: str = "best.pt"
    inference_target_fps: int = 30
    use_fp16: bool = True

    # Storage
    output_video_dir: str = "./output_videos"
    output_report_dir: str = "./reports"
    video_retention_days: int = 7
    report_retention_days: int = 7
    log_retention_days: int = 7

    # Display / dashboard
    display_enabled: bool = False
    display_fps: int = 10
    mjpeg_quality: int = 60
    mjpeg_max_fps: int = 15

    # Database
    db_enabled: bool = True
    db_type: str = "mysql"          # "mysql" | "sqlite"
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "root"
    db_pass: str = "1234"
    db_name: str = "mastereplms"
    db_sqlite_path: str = "./reports/bagcounter.db"

    # Hardware & Devices
    packers: List[PackerConfig] = field(default_factory=list)
    cameras: Dict[str, CameraConfig] = field(default_factory=dict)
    led_mappings: Dict[str, str] = field(default_factory=dict)
    led_ui_devices: List[dict] = field(default_factory=list)

    # Shift / Email reporting
    smtp_enabled: bool = False
    smtp_server: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    email_recipients: List[str] = field(default_factory=list)
    daily_report_hour: int = 7
    daily_report_minute: int = 0


def _coerce(val: str, target_type, default):
    if val is None or val.strip() == "":
        return default
    try:
        if target_type == bool:
            return val.strip().lower() in ("true", "1", "yes", "on")
        return target_type(val.strip())
    except (ValueError, TypeError):
        return default


def load_tlm_config(path: str = "config.properties", plant_override: Optional[str] = None) -> TLMSystemConfig:
    """Loads and validates TLM configuration from properties file."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"Configuration file not found: {path}")

    raw: Dict[str, str] = {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or line.startswith(";"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                raw[k.strip()] = v.strip()

    cfg = TLMSystemConfig()
    if plant_override:
        cfg.plant_name = plant_override
    else:
        cfg.plant_name = raw.get("plant_name", cfg.plant_name)

    cfg.api_host = raw.get("api_host", cfg.api_host)
    cfg.api_port = _coerce(raw.get("api_port", ""), int, cfg.api_port)
    cfg.cors_origins = raw.get("cors_origins", cfg.cors_origins)
    cfg.auth_username = raw.get("auth_username", cfg.auth_username)
    cfg.auth_password = raw.get("auth_password", cfg.auth_password)
    cfg.auth_token_expire_hours = _coerce(raw.get("auth_token_expire_hours", ""), int, cfg.auth_token_expire_hours)
    cfg.ui_callback_url = raw.get("ui_callback_url", cfg.ui_callback_url)

    cfg.model_path = raw.get("model_path", cfg.model_path)
    cfg.inference_target_fps = _coerce(raw.get("inference_target_fps", ""), int, cfg.inference_target_fps)
    cfg.use_fp16 = _coerce(raw.get("use_fp16", ""), bool, cfg.use_fp16)

    cfg.output_video_dir = raw.get("output_video_dir", cfg.output_video_dir)
    cfg.output_report_dir = raw.get("output_report_dir", cfg.output_report_dir)
    cfg.video_retention_days = _coerce(raw.get("video_retention_days", ""), int, cfg.video_retention_days)
    cfg.report_retention_days = _coerce(raw.get("report_retention_days", ""), int, cfg.report_retention_days)
    cfg.log_retention_days = _coerce(raw.get("log_retention_days", ""), int, cfg.log_retention_days)

    cfg.display_enabled = _coerce(raw.get("display_enabled", ""), bool, cfg.display_enabled)
    cfg.display_fps = _coerce(raw.get("display_fps", ""), int, cfg.display_fps)
    cfg.mjpeg_quality = _coerce(raw.get("mjpeg_quality", ""), int, cfg.mjpeg_quality)
    cfg.mjpeg_max_fps = _coerce(raw.get("mjpeg_max_fps", ""), int, cfg.mjpeg_max_fps)

    cfg.db_enabled = _coerce(raw.get("db_enabled", ""), bool, cfg.db_enabled)
    cfg.db_type = raw.get("db_type", cfg.db_type)
    cfg.db_host = raw.get("db_host", cfg.db_host)
    cfg.db_port = _coerce(raw.get("db_port", ""), int, cfg.db_port)
    cfg.db_user = raw.get("db_user", cfg.db_user)
    cfg.db_pass = raw.get("db_pass", cfg.db_pass)
    cfg.db_name = raw.get("db_name", cfg.db_name)
    cfg.db_sqlite_path = raw.get("db_sqlite_path", cfg.db_sqlite_path)

    # Cameras
    cam_indices = set()
    for k in raw:
        m = re.match(r"^camera_(\d+)\.", k)
        if m:
            cam_indices.add(int(m.group(1)))

    for idx in sorted(cam_indices):
        pfx = f"camera_{idx}."
        cid = raw.get(pfx + "id")
        rtsp = raw.get(pfx + "rtsp")
        if not cid or not rtsp:
            continue

        cc = CameraConfig(
            cam_id=cid,
            rtsp_url=rtsp,
            role=raw.get(pfx + "role", "tlm"),
            packer_id=_coerce(raw.get(pfx + "packer_id", ""), int, None),
            tlm_id=_coerce(raw.get(pfx + "tlm_id", ""), int, None),
            confidence=_coerce(raw.get(pfx + "confidence", ""), float, 0.28),
            iou_threshold=_coerce(raw.get(pfx + "iou_threshold", ""), float, 0.30),
            max_age=_coerce(raw.get(pfx + "max_age", ""), int, 25),
            min_hits=_coerce(raw.get(pfx + "min_hits", ""), int, 2),
            counting_line_y=_coerce(raw.get(pfx + "counting_line_y", ""), float, 0.50),
            counting_direction=raw.get(pfx + "counting_direction", "up"),
            center_dot_position=_coerce(raw.get(pfx + "center_dot_position", ""), float, 0.50),
            recording_fps=_coerce(raw.get(pfx + "recording_fps", ""), float, 15.0),
            fallback_line_y=_coerce(raw.get(pfx + "fallback_line_y", ""), float, 0.65),
            relay_ip=raw.get(pfx + "relay_ip") or None,
            relay_port=_coerce(raw.get(pfx + "relay_port", ""), int, 5000),
            relay_start_cmd=raw.get(pfx + "relay_start_cmd", "*R1#1#$#"),
            relay_stop_cmd=raw.get(pfx + "relay_stop_cmd", "*R1#0#$#"),
        )
        cfg.cameras[cid] = cc

    # Packers (supports packer1_main_cam / packer1_tlm_cams / packer_1.main_cam)
    packer_indices = set()
    for k in raw:
        m = re.match(r"^packer_?(\d+)[._]", k)
        if m:
            packer_indices.add(int(m.group(1)))

    for p_id in sorted(packer_indices):
        main_cam = raw.get(f"packer{p_id}_main_cam") or raw.get(f"packer_{p_id}.main_cam", "")
        tlm_raw = raw.get(f"packer{p_id}_tlm_cams") or raw.get(f"packer_{p_id}.tlm_cams", "")
        tlm_cams = [c.strip() for c in tlm_raw.split(",") if c.strip()]
        name = raw.get(f"packer{p_id}_name") or raw.get(f"packer_{p_id}.name", f"PACKER-{p_id}")

        # Belt mappings
        belt_maps = {}
        belt_pfx = f"packer{p_id}_belt_"
        for k, v in raw.items():
            if k.startswith(belt_pfx):
                b_type = k[len(belt_pfx):].strip()
                belt_maps[b_type] = [c.strip() for c in v.split(",") if c.strip()]

        bm_json = raw.get(f"packer_{p_id}.belt_mappings") or raw.get(f"packer{p_id}_belt_mappings")
        if bm_json:
            try:
                belt_maps.update(json.loads(bm_json))
            except Exception:
                pass

        pk = PackerConfig(
            packer_id=p_id,
            packer_name=name,
            main_cam_id=main_cam,
            tlm_cam_ids=tlm_cams,
            belt_mappings=belt_maps
        )
        cfg.packers.append(pk)

    # LEDs
    for k, v in raw.items():
        if k.startswith("led_packer_") or k.startswith("led_tlm_"):
            cfg.led_mappings[k] = v
        elif k.startswith("led_ui_"):
            try:
                cfg.led_ui_devices.append(json.loads(v))
            except Exception:
                pass

    return cfg
