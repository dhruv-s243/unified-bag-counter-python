# UNIFIED INDUSTRIAL BAG COUNTER PLATFORM (PYTHON)

[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/hardware-Jetson%20Orin%2FXavier%20%7C%20RTX%20Workstation-green.svg)](https://developer.nvidia.com/embedded/jetson-modules)
[![Tests](https://img.shields.io/badge/tests-19%2F19%20passed%20(100%25)-brightgreen.svg)](tests/)
[![Architecture](https://img.shields.io/badge/architecture-Pure%20Python%20(Zero%20Java)-orange.svg)](#3-java-to-python-migration)

A unified computer vision, deep learning, and industrial IoT automation platform integrating cement plant packaging deployments into **ONE COMMON PYTHON ARCHITECTURE** while strictly maintaining **TWO DEDICATED OPERATING PIPELINES**:

1. **WLM Application Pipeline** – Wagon Loading Machine (WLM) architecture designed for railway rake loading at **Bokaro Plant (Dalmia Cement)** across `JETSON-1` and `JETSON-2` edge nodes.
2. **TLM Application Pipeline** – Truck Loading Machine (TLM) architecture designed for road freight dispatch combining **JK Lakshmi Cement (Shajapur)** and **Patratu Plant (UltraTech Cement)**.

---

## Table of Contents

- [1. System Architecture](#1-system-architecture)
  - [1.1 Architectural Overview Diagram](#11-architectural-overview-diagram)
  - [1.2 Codebase Directory Layout](#12-codebase-directory-layout)
- [2. Quick Start & Installation](#2-quick-start--installation)
  - [2.1 Prerequisites](#21-prerequisites)
  - [2.2 Virtual Environment Setup](#22-virtual-environment-setup)
  - [2.3 Installing Dependencies](#23-installing-dependencies)
  - [2.4 GPU Acceleration (Optional)](#24-gpu-acceleration-optional)
- [3. Command Line Interface (CLI)](#3-command-line-interface-cli)
  - [3.1 CLI Arguments Reference](#31-cli-arguments-reference)
  - [3.2 WLM Bokaro (Dalmia Cement)](#32-wlm-bokaro-dalmia-cement)
  - [3.3 TLM JK Lakshmi Cement (Shajapur)](#33-tlm-jk-lakshmi-cement-shajapur)
  - [3.4 TLM Patratu (UltraTech Cement)](#34-tlm-patratu-ultratech-cement)
  - [3.5 Strict Validation Rules](#35-strict-validation-rules)
- [4. Pipeline Comparison: WLM vs. TLM](#4-pipeline-comparison-wlm-vs-tlm)
  - [4.1 Architectural Matrix](#41-architectural-matrix)
  - [4.2 WLM Operational Flow](#42-wlm-operational-flow)
  - [4.3 TLM Operational Flow](#43-tlm-operational-flow)
- [5. Hardware Integration & Protocols](#5-hardware-integration--protocols)
  - [5.1 DCS TCP Relay Client (Bokaro)](#51-dcs-tcp-relay-client-bokaro)
  - [5.2 Industrial Ethernet Relays (TLM)](#52-industrial-ethernet-relays-tlm)
  - [5.3 Jumbo Bay LED Displays (UDP)](#53-jumbo-bay-led-displays-udp)
  - [5.4 RTSP Cameras & Video Ingestion](#54-rtsp-cameras--video-ingestion)
- [6. REST & Streaming APIs](#6-rest--streaming-apis)
  - [6.1 WLM Central Python Backend (Port 5050)](#61-wlm-central-python-backend-port-5050)
  - [6.2 WLM Bagcounter Control API (Port 8888)](#62-wlm-bagcounter-control-api-port-8888)
  - [6.3 TLM Unified FastAPI & SSE Server (Port 8000)](#63-tlm-unified-fastapi--sse-server-port-8000)
- [7. Configuration Management](#7-configuration-management)
- [8. Video Recording & Shift Reporting](#8-video-recording--shift-reporting)
- [9. Java-to-Python Migration](#9-java-to-python-migration)
- [10. Automated Testing & Verification](#10-automated-testing--verification)
- [11. Production Deployment & Troubleshooting](#11-production-deployment--troubleshooting)

---

## 1. System Architecture

The platform follows a modular layered architecture: genuine infrastructure services (configuration, database, model loading, tracking, socket communication, video recording) are shared in `common/`, while domain-specific industrial business workflows are isolated in `applications/WLM/` and `applications/TLM/`.

### 1.1 Architectural Overview Diagram

```mermaid
flowchart TD
    subgraph CLI ["Master Entrypoint"]
        MAIN["main.py (--application, --plant, --jetson)"]
    end

    subgraph COMMON ["Shared Services (common/)"]
        CFG_MGR["ConfigManager (.properties parser)"]
        DB_WAL["DatabaseEngine (SQLite WAL, Thread-Safe)"]
        MODEL_MGR["ModelManager (YOLO / TensorRT / ONNX)"]
        SORT_TRK["SORTTracker (Kalman Filter + Hungarian)"]
        VID_REC["VideoRecorder (Frame Queue & VideoWriter)"]
        COMM["Communication (TCP DCS Relay, UDP LED, HTTP Dispatcher)"]
    end

    subgraph WLM_APP ["WLM Pipeline (applications/WLM/) - Dalmia Bokaro"]
        WLM_PIPE["WLMPipeline"]
        WLM_DET["WLM Inference (Engine / Batch 6)"]
        WLM_CNT["WLM Upward Crossing Counter + 30s Grace Buffer"]
        WLM_REC["Segmented MKV Recorder (200 bags / Pre-Open)"]
        WLM_DCS["DCS Relay Client (Port 5000 ASCII: *R{ch}#0#$#)"]
        WLM_API_8888["Flask Control API (Port 8888)"]
        WLM_API_5050["Flask Central Backend (Port 5050)"]
    end

    subgraph TLM_APP ["TLM Pipeline (applications/TLM/) - JK Lakshmi & Patratu"]
        TLM_PIPE["TLMPipeline"]
        TLM_SESS["SessionManager (Lifecycle & Belt Routing)"]
        TLM_DET["TLM Batched Inference (Up to 12 Cameras)"]
        TLM_CNT["Dual-Line Counter (Main Belt vs TLM Bay Line)"]
        TLM_REC["Session MP4/AVI Recorder"]
        TLM_LED["UDP Bay LED Broadcaster (T:xxxx C:xxxx)"]
        TLM_RELAY["Target Stop Relay (*R4#0#$# / *R1#0#$#)"]
        TLM_API_8000["FastAPI Server (Port 8000: REST, SSE, MJPEG)"]
        TLM_REP["Shift Report Generator (Excel Shift A/B/C)"]
    end

    subgraph PLANTS ["Plant Configurations & Models (plants/)"]
        BOKARO["bokaro/ (jetson1.properties, jetson2.properties, models/)"]
        JK["jk_lakshmi/ (config.properties, models/)"]
        PATRATU["patratu/ (config.properties, models/)"]
    end

    MAIN -->|app=WLM| WLM_PIPE
    MAIN -->|app=TLM| TLM_PIPE

    WLM_PIPE --> COMMON
    TLM_PIPE --> COMMON

    WLM_PIPE --> BOKARO
    TLM_PIPE --> JK
    TLM_PIPE --> PATRATU
```

### 1.2 Codebase Directory Layout

```
UNIFIED_BAG_COUNTER_PYTHON/
├── main.py                          # Unified CLI Entry Point (Master Orchestrator)
├── requirements.txt                 # Unified Dependencies Specification
├── README.md                        # Production Operator & Developer Manual
│
├── common/                          # Reusable Core Services (Zero Domain Logic)
│   ├── config_manager.py            # .properties Parser with Type Coercion & Prefixes
│   ├── database.py                  # Thread-Safe SQLite WAL Engine & Pool
│   ├── communication.py             # Pure Python TCP Relays, UDP LEDs, HTTP Queue
│   ├── model_manager.py             # YOLO, TensorRT & ONNX Unified Engine Loader
│   ├── api_service.py               # SSE Broadcaster & Generic Web Utilities
│   ├── logging_service.py           # Structured Console & File Logging
│   ├── tracking/
│   │   └── sort.py                  # Shared SORT Multi-Object Tracker (Kalman/IOU)
│   └── video/
│       └── recorder.py              # Thread-Safe Video Frame Queue & Writer
│
├── applications/
│   ├── WLM/                         # Dedicated WLM Pipeline (Bokaro Dalmia Cement)
│   │   ├── pipeline.py              # WLM Master Pipeline (Jetson Multi-Loader)
│   │   ├── config.py                # Jetson Loader Configuration Parser
│   │   ├── detection.py             # Batched Inference Engine Orchestrator
│   │   ├── tracking.py              # SORT Tracker Integration for Upward Chutes
│   │   ├── counting.py              # Upward Crossing Counter with 30s Grace Buffer
│   │   ├── recording.py             # Segmented MKV Recorder with Pre-Open Swapping
│   │   ├── hardware.py              # RTSP Reader & TCP DCS Relay Controller
│   │   ├── database.py              # Session, Live Telemetry & Relay Audit Logs
│   │   └── api/
│   │       ├── backend_api.py       # Port 5050 Central Backend (Replaces Java Backend)
│   │       └── routes.py            # Port 8888 Bagcounter Control REST API
│   │
│   └── TLM/                         # Dedicated TLM Pipeline (JK Lakshmi & Patratu)
│       ├── pipeline.py              # TLM Master Pipeline
│       ├── config_loader.py         # Multi-Packer & Multi-Belt Parser
│       ├── detection.py             # 12-Camera Batched YOLO Inference Engine
│       ├── tracking.py              # SORT Tracker Integration
│       ├── counting.py              # Main/TLM Dual Line Bag Counters
│       ├── recording.py             # Session Video Recorder (MP4/AVI)
│       ├── hardware.py              # RTSP Ingestion & Instant Target Cutoff Relay
│       ├── session_manager.py       # Session Lifecycle & Belt Mapping Router
│       ├── api_server.py            # Port 8000 FastAPI, SSE Event & MJPEG Server
│       ├── database/
│       │   └── db_manager.py        # MySQL/SQLite Transaction Store
│       └── features/
│           ├── led_display.py       # UDP Bay Display Broadcaster
│           ├── report_generator.py  # Session JSON & Text Completion Reports
│           └── shift_report_manager.py # Shift A/B/C & Daily Excel Workbooks
│
├── plants/                          # Plant-Specific Configurations & Trained Models
│   ├── bokaro/
│   │   ├── config.properties        # Shared Bokaro Defaults
│   │   ├── jetson1.properties       # Jetson-1 Config (Loaders WLM-01 to WLM-06)
│   │   ├── jetson2.properties       # Jetson-2 Config (Loaders WLM-07 to WLM-12)
│   │   ├── wlm_bagcounter.db        # SQLite Database (Auto-created)
│   │   └── models/
│   │       ├── jetson1/ (best.engine, best.onnx, best.pt)
│   │       └── jetson2/ (best.engine, best.onnx, best.pt)
│   ├── jk_lakshmi/
│   │   ├── config.properties        # JK Lakshmi Shajapur Config (7 Cams, 3 Packers)
│   │   └── models/ (best.engine, best.onnx, best.pt)
│   └── patratu/
│       ├── config.properties        # Patratu UltraTech Config (7 Cams, 5 Packers)
│       └── models/ (best.engine, best.onnx, best.pt)
│
└── tests/                           # Comprehensive Automated Test Suite
    ├── run_all_tests.py             # Master Test Runner (19/19 Passing)
    ├── test_common_services.py      # Common Configuration, DB, Comm, SORT Tests
    ├── test_wlm_bokaro.py           # WLM Jetson Config, Buffer, MKV, DB, API Tests
    ├── test_tlm_jk_lakshmi.py       # TLM JK Config, Session Routing, Report Tests
    ├── test_tlm_patratu.py          # TLM Patratu Config & Dual-Belt Counting Tests
    └── test_unified_main.py         # Entrypoint Validation & Tolerance Tests
```

---

## 2. Quick Start & Installation

### 2.1 Prerequisites

- **Python:** Python 3.8 to 3.12 (64-bit)
- **Operating Systems:**
  - Linux (Ubuntu 20.04/22.04 LTS, Nvidia JetPack 5.x / 6.x on Jetson Orin/Xavier)
  - Windows 10/11 (64-bit on RTX GPU Workstations)
- **Hardware Acceleration (Recommended):**
  - Nvidia GPU with CUDA 11.8 or 12.x support (TensorRT support supported via `.engine`)

### 2.2 Virtual Environment Setup

Navigate to the project root directory and create a clean virtual environment:

**Windows (PowerShell):**
```powershell
cd UNIFIED_BAG_COUNTER_PYTHON
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**Windows (Command Prompt):**
```cmd
cd UNIFIED_BAG_COUNTER_PYTHON
python -m venv venv
venv\Scripts\activate.bat
```

**Linux / Jetson (Bash):**
```bash
cd UNIFIED_BAG_COUNTER_PYTHON
python3 -m venv venv
source venv/bin/activate
```

### 2.3 Installing Dependencies

> [!IMPORTANT]
> When installing from a `requirements.txt` file, always provide the **`-r`** flag:
> ```powershell
> pip install -r requirements.txt
> ```
> Omitting `-r` will cause pip to search for a package named `requirements.txt` and fail.

```bash
# 1. Upgrade pip, setuptools, and wheel
python -m pip install --upgrade pip setuptools wheel

# 2. Install all unified dependencies
pip install -r requirements.txt
```

### 2.4 GPU Acceleration (Optional)

If running on an Nvidia RTX Workstation with CUDA installed, install the CUDA-enabled PyTorch wheel:

```bash
# Example for CUDA 12.4
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
```

On Jetson edge nodes (Orin/Xavier), use the pre-installed JetPack PyTorch and Torchvision wheels provided by NVIDIA.

---

## 3. Command Line Interface (CLI)

All plants and pipelines can be executed via the unified master launcher `run_all.py` or via the granular entry point `main.py`.

### 3.0 One-Click Master Launcher (`run_all.py`)

A one-click orchestrator is provided to run everything with a single command:

```powershell
# 1. Run all 19 automated tests verifying every file and service:
python run_all.py --test

# 2. Launch both WLM and TLM simultaneously in multi-process simulation:
python run_all.py --all

# 3. Launch specific plants with built-in simulation defaults:
python run_all.py --tlm-jk        # Starts JK Lakshmi TLM (FastAPI Port 8000)
python run_all.py --tlm-patratu   # Starts Patratu TLM (FastAPI Port 8000)
python run_all.py --wlm           # Starts Bokaro WLM (Ports 8888 & 5050)

# 4. Interactive menu:
python run_all.py
```

> [!TIP]
> On Windows, you can also run **`.\run_all.bat`** directly from PowerShell or Command Prompt.

---

### 3.1 CLI Arguments Reference (`main.py`)

| Argument | Short Flag | Type / Choices | Default | Description |
|---|---|---|---|---|
| `--application` | `-a` | `WLM`, `TLM` | *Required* | Target application pipeline. |
| `--plant` | `-p` | `BOKARO`, `JK_LAKSHMI`, `PATRATU` | *Required* | Target manufacturing plant name (case-insensitive). |
| `--jetson` | | `JETSON-1`, `JETSON-2` | `JETSON-1` | Jetson node identifier for WLM Bokaro. |
| `--config` | `-c` | File path | `None` | Path to custom `.properties` file (overrides plant defaults). |
| `--with-backend` | | Flag | `None` | Explicitly launch the Port 5050 central Python backend for WLM. |
| `--simulate-relay` | | Flag | `False` | Dry-run simulation mode for physical Ethernet/DCS relays (no physical hardware required). |
| `--simulate-led` | | Flag | `False` | Dry-run simulation mode for physical UDP LED digital signage (TLM). |
| `--log-dir` | | Directory path | `logs/{plant}/` | Custom output directory for application logs. |

---

### 3.2 WLM Bokaro (Dalmia Cement)

#### Production Run:
```bash
# Run on Jetson 1 (Loaders WLM-01 to WLM-06 + Central Backend on port 5050)
python main.py --application WLM --plant BOKARO --jetson JETSON-1

# Run on Jetson 2 (Loaders WLM-07 to WLM-12)
python main.py --application WLM --plant BOKARO --jetson JETSON-2
```

#### Development / Simulation Run (No physical relays connected):
```bash
python main.py --application WLM --plant BOKARO --jetson JETSON-1 --simulate-relay
```

---

### 3.3 TLM JK Lakshmi Cement (Shajapur)

#### Production Run:
```bash
# Launch JK Lakshmi TLM System (FastAPI server listening on port 8000)
python main.py --application TLM --plant JK_LAKSHMI
```

#### Development / Simulation Run:
```bash
python main.py --application TLM --plant JK_LAKSHMI --simulate-relay --simulate-led
```

---

### 3.4 TLM Patratu (UltraTech Cement)

#### Production Run:
```bash
# Launch Patratu TLM System (FastAPI server listening on port 8000)
python main.py --application TLM --plant PATRATU
```

#### Development / Simulation Run:
```bash
python main.py --application TLM --plant PATRATU --simulate-relay --simulate-led
```

---

### 3.5 Strict Validation Rules

The CLI validates all arguments before initializing background threads or loading machine learning models. Invalid combinations are rejected immediately:

```bash
python main.py --application WLM --plant JK_LAKSHMI
# Output: [CONFIGURATION ERROR] Invalid combination: Application 'WLM' does not support plant 'JK_LAKSHMI'. Allowed plants for WLM: ['BOKARO'].
```

---

## 4. Pipeline Comparison: WLM vs. TLM

WLM and TLM represent two distinct industrial automation paradigms:

### 4.1 Architectural Matrix

| Dimension | WLM Pipeline (Bokaro) | TLM Pipeline (JK Lakshmi & Patratu) |
|---|---|---|
| **Industrial Operation** | **Railway Rakes:** Bags loaded via telescopic chutes into railway freight wagons. | **Truck Dispatch:** Bags loaded onto truck loading booms feeding road freight vehicles. |
| **Compute Profile** | Distributed Nvidia Jetson Edge Nodes (`JETSON-1`, `JETSON-2`). | Multi-camera GPU Workstations (RTX 4090 / A5000 / Jetson AGX). |
| **Camera Layout** | 6 Conveyor cameras per Jetson node (1 per wagon loader). | Up to 12 cameras per station (Main belt + TLM bay line cameras). |
| **Counting Paradigm** | **Directional Upward Crossing:** Bags cross horizontal counting line upward into chute with fallback line. | **Dual-Belt Verification:** Simultaneously counts Main Belt (packer exit) and TLM Line (truck entry) to track missing bags. |
| **Conveyor Cutoff** | **Settling Grace Buffer (30.0s):** Buffer timer resets with each bag in flight to guarantee full wagon fill before cutting relay. | **Instantaneous Relay Stop:** Relay cuts off immediately when `count >= target_count`. |
| **Relay Protocol** | **DCS TCP Socket (Port 5000):** Confirmed ASCII framing (`*R{ch}#0#$#` start, `*R{ch}#1#$#` stop). | **Industrial Ethernet Relays (Port 5000):** Immediate stop command (`*R4#0#$#` or `*R1#0#$#`). |
| **Video Recording** | **Segmented MKV (x264):** Splits video every 200 bags with background atomic file pre-opening at 20 bags remaining. | **Session Video (MP4/AVI):** Single continuous video file per truck transaction. |
| **Live Telemetry** | Central Python Backend on port 5050 & Control API on port 8888. | FastAPI on port 8000 with Server-Sent Events (`/api/events`) and MJPEG live stream. |
| **Digital Signage** | Web UI dashboards. | Physical Jumbo LED Display panels via UDP ASCII packets. |
| **Shift Reporting** | SQLite WAL audit logs (`live_counts`, `sessions`, `dcs_relay_logs`). | Automated Excel Shift Reports (Shift A/B/C and 24-hr daily workbooks). |

---

### 4.2 WLM Operational Flow

```
[Railway Rake Ingestion]
        │
        ▼
[Central ERP / Control API] ───► POST /start-recording (target=1000, vehicle="WAGON-42")
        │
        ▼
[LoaderWorker Thread] ─────────► Arms RTSP Stream & Pre-opens MKV Segment #1
        │
        ▼
[Conveyor Movement] ───────────► YOLO Detection + SORT Multi-Object Tracking
        │
        ▼
[Bag Crosses Line Upwards] ────► Bag Count Incremented
        │                        ├─► Dispatches count to Port 5050 Central Backend
        │                        └─► Arms/Resets 30.0s Grace Buffer Watcher
        │
        ▼
[Target Bags Reached] ─────────► Grace buffer ensures any in-flight bags settle
        │
        ▼
[Grace Buffer Expiration] ─────► Triggers Conveyor STOP via TCP Relay (*R{ch}#1#$#)
        │
        ▼
[Session Complete] ────────────► Finalizes MKV segment, writes audit record to SQLite
```

---

### 4.3 TLM Operational Flow

```
[Truck Loading Bay Ingestion]
        │
        ▼
[Operator UI / FastAPI] ───────► POST /api/sessions (packer_id, target, vehicle_label)
        │
        ▼
[SessionManager Router] ───────► Maps Packer & Cameras (Main Belt + TLM Bay Line)
        │                        ├─► Starts Session Video Recorder
        │                        └─► Broadcasts initial UDP LED status (T:xxxx C:0000)
        │
        ▼
[Inference Engine] ────────────► Batched YOLO Inference across active cameras
        │
        ▼
[Dual BagCounters] ────────────► Tracks Main Belt count AND TLM Bay count
        │                        ├─► Computes missing bags (main_count - tlm_count)
        │                        ├─► Broadcasts live telemetry via SSE (/api/events)
        │                        └─► Updates Physical LED Display via UDP
        │
        ▼
[Target Reached (count >= tgt)]► Instant Conveyor STOP Relay Triggered
        │
        ▼
[Session Finalized] ───────────► Saves transaction to DB, writes JSON/TXT reports,
                                 and updates Shift A/B/C Excel Workbook
```

---

## 5. Hardware Integration & Protocols

### 5.1 DCS TCP Relay Client (Bokaro)

The Dalmia Cement Bokaro WLM system integrates with physical DCS Ethernet Relays via a raw TCP socket connection on Port 5000 using strict ASCII hardware framing:

- **Conveyor START (Relay ON):** `*R{channel}#0#$#`
- **Conveyor STOP (Relay OFF):** `*R{channel}#1#$#`

When running with `--simulate-relay`, commands are intercepted and logged without requiring physical hardware.

### 5.2 Industrial Ethernet Relays (TLM)

TLM plants trigger hardware stop commands when the session count reaches the target count:
- **JK Lakshmi Cement:** Stops conveyor via channel 4 (`*R4#0#$#`).
- **Patratu Plant:** Stops conveyor via channel 1 (`*R1#0#$#`).

### 5.3 Jumbo Bay LED Displays (UDP)

TLM bays feature large digital LED display boards positioned above each loading boom. Telemetry is broadcast over UDP:
- **Protocol:** UDP Datagram socket (default port `5005`)
- **Payload Format:** `T:<target_count> C:<current_count> <STATUS>` (e.g., `T:0500 C:0245 LOADING`)
- **Simulation Mode:** `--simulate-led` logs all packet dispatches without opening network interfaces.

### 5.4 RTSP Cameras & Video Ingestion

Industrial IP cameras stream H.264/H.265 RTSP video feeds:
- Managed via `common.video.recorder.VideoFrameQueue` and OpenCV `cv2.VideoCapture`.
- Supports RTSP latency management, hardware-accelerated GStreamer pipelines on Jetson, and configurable reconnect backoff.

---

## 6. REST & Streaming APIs

### 6.1 WLM Central Python Backend (Port 5050)

Pure Python service (`applications/WLM/api/backend_api.py`) replacing the legacy Java backend:

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/send-count` | Ingests live telemetry and vehicle completion records from loaders. |
| `GET` | `/api/live-counts` | Returns real-time bag counts and status for all loaders. |
| `GET` | `/api/records` | Queries historical loading session records from SQLite. |
| `POST` | `/dcsrelay/start` | Sends DCS TCP conveyor start command (`*R{ch}#0#$#`). |
| `POST` | `/dcsrelay/stop` | Sends DCS TCP conveyor stop command (`*R{ch}#1#$#`). |
| `GET` | `/dcsrelay/status` | Queries relay connection health and mapping states. |
| `GET` | `/health` | Service health status. |

#### Example: Ingest Live Count
```bash
curl -X POST http://localhost:5050/api/send-count \
  -H "Content-Type: application/json" \
  -d '{"loader_name": "WLM-01", "count": 150, "target": 500, "status": "counting"}'
```

---

### 6.2 WLM Bagcounter Control API (Port 8888)

Edge loader control API (`applications/WLM/api/routes.py`):

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/start-recording` | Starts recording and counting for a specified loader. |
| `POST` | `/complete-vehicle` | Marks the current loading session as completed. |
| `POST` | `/loader-complete` | Triggers loader completion lifecycle. |
| `GET` | `/get-target-for-ai` | Queries target count, actual count, and vehicle details. |
| `GET` | `/node-status` | Status of Jetson edge node, active workers, and models. |
| `GET` | `/health` | Health status. |

#### Example: Start Loading Session
```bash
curl -X POST http://localhost:8888/start-recording \
  -H "Content-Type: application/json" \
  -d '{"loader_name": "WLM-01", "target_count": 500, "vehicle_number": "RAKE-102", "material_type": "CEMENT"}'
```

---

### 6.3 TLM Unified FastAPI & SSE Server (Port 8000)

High-performance asynchronous server (`applications/TLM/api_server.py`):

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Healthcheck and active plant identifier. |
| `GET` | `/api/events` | **Server-Sent Events (SSE)** real-time telemetry stream. |
| `GET` | `/api/sessions/active` | Lists all currently running truck loading sessions. |
| `POST` | `/api/sessions` | Creates and starts a new truck loading session. |
| `POST` | `/api/sessions/{packer_id}/stop` | Stops an active session on the specified packer. |
| `PUT` | `/api/sessions/{packer_id}/target` | Dynamically updates the target bag count for an active session. |
| `GET` | `/api/cameras` | Lists all camera connection statuses and current counts. |
| `GET` | `/api/cameras/{cam_id}/stream` | **MJPEG Live Video Stream** with detection overlays. |
| `GET` | `/api/master/loaders` | Lists configured physical packers and camera bindings. |

#### Example: Create TLM Session
```bash
curl -X POST http://localhost:8000/api/sessions \
  -H "Content-Type: application/json" \
  -d '{
    "packer_id": 1,
    "target_count": 400,
    "vehicle_label": "RJ-14-GA-1234",
    "product_code": "PPC",
    "belt_type": "RADIAL"
  }'
```

---

## 7. Configuration Management

Configurations use standard Java `.properties` syntax parsed by `common.config_manager.PropertyConfig`:

- **WLM Bokaro:**
  - `plants/bokaro/jetson1.properties` (Loaders WLM-01 to WLM-06)
  - `plants/bokaro/jetson2.properties` (Loaders WLM-07 to WLM-12)
- **TLM JK Lakshmi:** `plants/jk_lakshmi/config.properties`
- **TLM Patratu:** `plants/patratu/config.properties`

### Key Configuration Parameters

```properties
# Model & Inference Settings
model_path=best.pt                        # Path to YOLO model (.engine, .onnx, or .pt)
inference_target_fps=15                   # Target frames per second for YOLO
engine_batch_size=6                       # Batched inference size

# WLM Counting & Buffer Settings
counting_line_y_1=0.55                    # Upward counting trigger line (fraction of height)
fallback_line_y_1=0.65                    # Fallback protection line
camera_close_grace_sec=30.0               # Grace buffer settling timeout (seconds)
segment_size_1=200                        # Bags per MKV video segment
pre_open_threshold_1=20                   # Pre-open next segment when 20 bags remain

# TLM Storage & Retention Policies
output_video_dir=./output_videos
output_report_dir=./reports
video_retention_days=7                    # Automatic disk cleanup after N days
report_retention_days=7
log_retention_days=7

# Hardware Relays & Displays
dcs_relay_port=5000                       # TCP socket port for DCS relay
led_enabled=true                          # Enable UDP jumbo LED broadcaster
led_port=5005                             # UDP port for bay LED displays
```

---

## 8. Video Recording & Shift Reporting

### WLM Segmented MKV Recording
WLM records railway rake loading into segmented MKV files (`x264` codec). When a segment reaches 180 bags (`segment_size=200`, `pre_open_threshold=20`), the background worker pre-opens the next file asynchronously, ensuring **zero frame drops** during file rollover.

### TLM Excel Shift Reports
The TLM pipeline (`applications/TLM/features/shift_report_manager.py`) automatically generates structured multi-tab Microsoft Excel (`.xlsx`) workbooks:
- **Shift A** (06:00 – 14:00)
- **Shift B** (14:00 – 22:00)
- **Shift C** (22:00 – 06:00)
- **Daily Summary:** 24-hour consolidated transaction report.
- Features automatic background disk cleanup adhering to `video_retention_days` and `report_retention_days`.

---

## 9. Java-to-Python Migration

All legacy Java components from earlier plant deployments have been completely eliminated and replaced with pure Python implementations:

| Legacy Java Component | Legacy Role | Pure Python Replacement | Status |
|---|---|---|---|
| **Java REST API (Port 5050)** | External Java count receiver (`/api/send-count`) | `applications/WLM/api/backend_api.py` (Flask) | **100% Python** |
| **Java DCS Relay Bridge** | Socket server for relay triggering | `common/communication.py` (`DcsRelayClient`) | **100% Python** |
| **Java JDBC / JPA Tier** | Relational persistence | `common/database.py` (SQLite WAL) | **100% Python** |
| **Java Daemon Threads** | Background queue processing | `common/communication.py` (`CountUpdateDispatcher`) | **100% Python** |
| **Java Runtime (JRE/JDK)** | Execution environment | Standard Python 3.8+ virtual environment | **ZERO Java** |

---

## 10. Automated Testing & Verification

The codebase includes an automated test suite verifying every component and pipeline.

### Run All Tests

```bash
# Ensure you are inside the UNIFIED_BAG_COUNTER_PYTHON directory
cd UNIFIED_BAG_COUNTER_PYTHON

# Run the master test suite
python -m tests.run_all_tests
```

### Expected Output
```
test_count_dispatcher (tests.test_common_services.TestCommonServices.test_count_dispatcher) ... ok
test_database_wal (tests.test_common_services.TestCommonServices.test_database_wal) ... ok
test_dcs_relay_client (tests.test_common_services.TestCommonServices.test_dcs_relay_client) ... ok
test_property_config (tests.test_common_services.TestCommonServices.test_property_config) ... ok
test_sort_tracker (tests.test_common_services.TestCommonServices.test_sort_tracker) ... ok
test_udp_client (tests.test_common_services.TestCommonServices.test_udp_client) ... ok
test_config_loading_jetson1_and_2 (tests.test_wlm_bokaro.TestWLMBokaro.test_config_loading_jetson1_and_2) ... ok
test_grace_buffer_settlement (tests.test_wlm_bokaro.TestWLMBokaro.test_grace_buffer_settlement) ... ok
test_mkv_video_segmentation (tests.test_wlm_bokaro.TestWLMBokaro.test_mkv_video_segmentation) ... ok
test_wlm_database_and_relay (tests.test_wlm_bokaro.TestWLMBokaro.test_wlm_database_and_relay) ... ok
test_wlm_flask_apis (tests.test_wlm_bokaro.TestWLMBokaro.test_wlm_flask_apis) ... ok
test_config_loading_jk (tests.test_tlm_jk_lakshmi.TestTLMJKLakshmi.test_config_loading_jk) ... ok
test_report_generation (tests.test_tlm_jk_lakshmi.TestTLMJKLakshmi.test_report_generation) ... ok
test_session_creation_and_routing (tests.test_tlm_jk_lakshmi.TestTLMJKLakshmi.test_session_creation_and_routing) ... ok
test_config_loading_patratu (tests.test_tlm_patratu.TestTLMPatratu.test_config_loading_patratu) ... ok
test_main_and_tlm_dual_counting (tests.test_tlm_patratu.TestTLMPatratu.test_main_and_tlm_dual_counting) ... ok
test_case_and_formatting_tolerance (tests.test_unified_main.TestUnifiedMain.test_case_and_formatting_tolerance) ... ok
test_invalid_combinations_rejected (tests.test_unified_main.TestUnifiedMain.test_invalid_combinations_rejected) ... ok
test_valid_combinations (tests.test_unified_main.TestUnifiedMain.test_valid_combinations) ... ok

----------------------------------------------------------------------
Ran 19 tests in 3.2s

OK

============================================================
UNIFIED BAG COUNTER TEST EXECUTION SUMMARY
============================================================
Total Tests Run: 19
Total Failures:  0
Total Errors:    0
============================================================
ALL TESTS PASSED SUCCESSFULLY.
```

### Running Individual Test Suites
```bash
# Common Services tests
python -m unittest tests.test_common_services

# WLM Bokaro pipeline tests
python -m unittest tests.test_wlm_bokaro

# TLM JK Lakshmi pipeline tests
python -m unittest tests.test_tlm_jk_lakshmi

# TLM Patratu pipeline tests
python -m unittest tests.test_tlm_patratu

# CLI Entrypoint and validation tests
python -m unittest tests.test_unified_main
```

---

## 11. Production Deployment & Troubleshooting

### 11.1 Linux / Jetson systemd Service

For 24/7 autonomous production deployment on Nvidia Jetson nodes, configure a systemd unit file:

```ini
# /etc/systemd/system/bagcounter-wlm.service
[Unit]
Description=Unified Bag Counter - WLM Bokaro Jetson-1
After=network.target

[Service]
Type=simple
User=jetson
WorkingDirectory=/home/jetson/UNIFIED_BAG_COUNTER_PYTHON
ExecStart=/home/jetson/UNIFIED_BAG_COUNTER_PYTHON/venv/bin/python main.py --application WLM --plant BOKARO --jetson JETSON-1
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

Enable and start the service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable bagcounter-wlm.service
sudo systemctl start bagcounter-wlm.service
sudo journalctl -u bagcounter-wlm.service -f
```

---

### 11.2 Troubleshooting & FAQs

#### Q1: `ERROR: Invalid requirement: '.\requirements.txt'`
**Cause:** You executed `pip install .\requirements.txt` without the `-r` flag.  
**Fix:** Add `-r`:
```powershell
pip install -r requirements.txt
```

#### Q2: `ModuleNotFoundError: No module named 'tests'`
**Cause:** Python was invoked from the parent directory instead of `UNIFIED_BAG_COUNTER_PYTHON`.  
**Fix:** Change directory first:
```powershell
cd UNIFIED_BAG_COUNTER_PYTHON
python -m tests.run_all_tests
```

#### Q3: How to test without physical relays or LED display hardware connected?
**Fix:** Append `--simulate-relay` (and `--simulate-led` for TLM):
```powershell
python main.py --application TLM --plant JK_LAKSHMI --simulate-relay --simulate-led
```

#### Q4: How to convert YOLO models to TensorRT `.engine` for maximum FPS?
On Nvidia Jetson or RTX workstations:
```bash
yolo export model=plants/bokaro/models/jetson1/best.pt format=engine half=True device=0
```

---

## License

Industrial Proprietary Automation Software. Designed and maintained for cement packaging automation.
