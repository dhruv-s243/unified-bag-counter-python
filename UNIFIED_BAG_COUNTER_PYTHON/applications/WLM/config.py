"""
WLM Bokaro Configuration Parser and Loader.
Supports JETSON-1 and JETSON-2 nodes and parses loader properties
with both 'camera_1'/'loader_name_1' and 'loader.1.*' conventions.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from common.config_manager import BaseConfigParser, PropertyConfig


@dataclass
class LoaderConfig:
    name: str
    camera_url: str
    model_path: str
    index: int = 1
    codec: str = "h264"
    rtsp_latency: int = 300
    counting_line_y: float = 0.55
    fallback_line_y: float = 0.65
    direction: str = "up"
    confidence: float = 0.25
    iou_threshold: float = 0.20
    max_age: int = 10
    min_hits: int = 2
    center_dot_pos: float = 0.50
    segment_size: int = 200
    pre_open_threshold: int = 20
    recording_fps: float = 10.0
    recording_bitrate_kbps: int = 2000
    dcs_ip: Optional[str] = None
    dcs_channel: Optional[int] = None
    dcs_port: Optional[int] = 5000


@dataclass
class AppConfig:
    jetson_id: str = "JETSON-1"
    config_file: str = ""
    api_port: int = 8888
    count_update_url: str = "http://localhost:5050/api/send-count"
    inference_target_fps: int = 15
    engine_batch_size: int = 6
    camera_close_grace_sec: float = 30.0
    output_video_dir: str = "./recordings"
    output_log_dir: str = "./logs"
    frame_queue_size: int = 40
    dcs_relay_ip: str = "10.235.245.69"
    dcs_relay_port: int = 5000
    dcs_relay_start_cmd: str = "*R{ch}#0#$#"
    dcs_relay_stop_cmd: str = "*R{ch}#1#$#"
    loaders: List[LoaderConfig] = field(default_factory=list)


def load_wlm_config(config_file: Optional[str] = None, jetson_id_override: Optional[str] = None) -> AppConfig:
    jetson_id = (jetson_id_override or os.environ.get("JETSON_ID", "JETSON-1")).upper()
    
    if not config_file:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        candidate_paths = [
            os.path.join(base_dir, "plants", "bokaro", f"{jetson_id.lower().replace('-', '')}.properties"),
            os.path.join(base_dir, "plants", "bokaro", "config.properties"),
            os.path.join(base_dir, "plants", "bokaro", f"{jetson_id.lower()}.properties"),
        ]
        for p in candidate_paths:
            if os.path.isfile(p):
                config_file = p
                break
        if not config_file:
            config_file = candidate_paths[0]

    cfg = AppConfig(jetson_id=jetson_id, config_file=config_file)
    if not os.path.isfile(config_file):
        return cfg

    props: PropertyConfig = BaseConfigParser.parse_file(config_file)
    raw = props.get_raw_dict()

    cfg.jetson_id = raw.get("JETSON_ID", raw.get("jetson_id", cfg.jetson_id)).upper()
    cfg.api_port = props.get_int("PYTHON_API_PORT", props.get_int("api_port", props.get_int("port", cfg.api_port)))
    
    # Count URL resolution
    count_url = raw.get("PYTHON_COUNT_UPDATE_API_URL") or raw.get("COUNT_UPDATE_API_URL") or raw.get("JAVA_COUNT_UPDATE_API_URL") or raw.get("count_update_url")
    if count_url:
        cfg.count_update_url = count_url
    else:
        cfg.count_update_url = "http://localhost:5050/api/send-count" if "1" in cfg.jetson_id else "http://10.235.245.2:5050/api/send-count"

    cfg.inference_target_fps = props.get_int("inference_target_fps", cfg.inference_target_fps)
    cfg.engine_batch_size = props.get_int("engine_batch_size", cfg.engine_batch_size)
    cfg.camera_close_grace_sec = props.get_float("camera_close_grace_sec", cfg.camera_close_grace_sec)
    cfg.output_video_dir = props.get_str("output_video_dir", cfg.output_video_dir)
    cfg.output_log_dir = props.get_str("output_log_dir", cfg.output_log_dir)
    cfg.dcs_relay_ip = props.get_str("dcs_relay_ip", cfg.dcs_relay_ip)
    cfg.dcs_relay_port = props.get_int("dcs_relay_port", cfg.dcs_relay_port)
    cfg.dcs_relay_start_cmd = props.get_str("dcs_relay_start_cmd", cfg.dcs_relay_start_cmd)
    cfg.dcs_relay_stop_cmd = props.get_str("dcs_relay_stop_cmd", cfg.dcs_relay_stop_cmd)

    # Base plant directory for model fallback
    plant_models_dir = os.path.join(os.path.dirname(os.path.abspath(config_file)), "models", "jetson1" if "1" in cfg.jetson_id else "jetson2")

    # Parse loaders using both conventions (camera_1 / loader_name_1 and loader.1.*)
    for i in range(1, 13):
        suffix = f"_{i}"
        cam_url = raw.get(f"camera{suffix}") or raw.get(f"loader.{i}.camera_url")
        lname = raw.get(f"loader_name{suffix}") or raw.get(f"loader.{i}.name")

        if not cam_url or not lname:
            continue

        raw_model = raw.get(f"model_path{suffix}") or raw.get(f"loader.{i}.model_path", "best.pt")
        # Check if model exists; if not, check local plant model fallback
        resolved_model = raw_model
        if not os.path.isfile(resolved_model):
            for candidate_ext in [".pt", ".engine", ".onnx"]:
                loc_cand = os.path.join(plant_models_dir, f"best{candidate_ext}")
                if os.path.isfile(loc_cand):
                    resolved_model = loc_cand
                    break

        dcs_ch_raw = raw.get(f"dcs_channel{suffix}") or raw.get(f"loader.{i}.dcs_channel")
        dcs_ch = None
        if dcs_ch_raw is not None and str(dcs_ch_raw).strip() not in ("", "None"):
            try:
                dcs_ch = int(dcs_ch_raw)
            except ValueError:
                pass

        lcfg = LoaderConfig(
            index=i,
            name=lname,
            camera_url=cam_url,
            model_path=resolved_model,
            codec=props.get_str(f"codec{suffix}", props.get_str(f"loader.{i}.codec", "h264")),
            rtsp_latency=props.get_int(f"rtsp_latency{suffix}", props.get_int(f"loader.{i}.rtsp_latency", 300)),
            counting_line_y=props.get_float(f"counting_line_y{suffix}", props.get_float(f"loader.{i}.counting_line_y", 0.55)),
            fallback_line_y=props.get_float(f"fallback_line_y{suffix}", props.get_float(f"loader.{i}.fallback_line_y", 0.65)),
            direction=props.get_str(f"counting_direction{suffix}", props.get_str(f"loader.{i}.direction", "up")),
            confidence=props.get_float(f"confidence{suffix}", props.get_float(f"loader.{i}.confidence", 0.25)),
            iou_threshold=props.get_float(f"iou_threshold{suffix}", props.get_float(f"loader.{i}.iou_threshold", 0.20)),
            max_age=props.get_int(f"max_age{suffix}", props.get_int(f"loader.{i}.max_age", 10)),
            min_hits=props.get_int(f"min_hits{suffix}", props.get_int(f"loader.{i}.min_hits", 2)),
            center_dot_pos=props.get_float(f"center_dot_position{suffix}", props.get_float(f"loader.{i}.center_dot_pos", 0.50)),
            segment_size=props.get_int(f"segment_size{suffix}", props.get_int(f"loader.{i}.segment_size", 200)),
            pre_open_threshold=props.get_int(f"pre_open_threshold{suffix}", props.get_int(f"loader.{i}.pre_open_threshold", 20)),
            recording_fps=props.get_float(f"recording_fps{suffix}", props.get_float(f"loader.{i}.recording_fps", 10.0)),
            recording_bitrate_kbps=props.get_int(f"recording_bitrate_kbps{suffix}", props.get_int(f"loader.{i}.recording_bitrate_kbps", 2000)),
            dcs_ip=raw.get(f"dcs_ip{suffix}") or raw.get(f"loader.{i}.dcs_ip", cfg.dcs_relay_ip),
            dcs_channel=dcs_ch,
            dcs_port=props.get_int(f"dcs_port{suffix}", props.get_int(f"loader.{i}.dcs_port", cfg.dcs_relay_port)),
        )
        cfg.loaders.append(lcfg)

    return cfg
