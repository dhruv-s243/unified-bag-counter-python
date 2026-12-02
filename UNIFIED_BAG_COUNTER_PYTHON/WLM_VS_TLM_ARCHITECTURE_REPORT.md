# WLM VERSUS TLM ARCHITECTURAL COMPARISON REPORT

**Project:** Unified Bag Counter (`UNIFIED_BAG_COUNTER_PYTHON`)  
**Domain:** Industrial Computer Vision, Edge AI & Conveyor Automation  
**Author:** Senior Python Software Architect & Computer Vision Engineer  
**Date:** November 2026  

---

## 1. Architectural Distinction Overview

A core mandate of the unified architecture is the strict separation between the **Wagon Loading Machine (WLM)** application and the **Truck Loading Machine (TLM)** application. While both systems utilize deep learning (YOLO) and multi-object tracking (SORT) to count cement bags, their operating environments, lifecycle states, hardware integrations, camera topologies, and business workflows differ fundamentally.

Attempting to merge WLM and TLM into a single pipeline would introduce fragile conditional branching, increase runtime overhead, and create high-risk cross-plant regression bugs during maintenance.

---

## 2. Comprehensive Comparison Matrix

| Architectural Dimension | WLM Application (Bokaro) | TLM Application (JK Lakshmi & Patratu) |
|---|---|---|
| **Primary Industrial Use Case** | **Railway Rake Loading:** Ingestion of cement bags onto telescopic chutes feeding open or covered railway freight wagons. | **Road Freight Dispatch:** Ingestion of cement bags onto truck loading booms feeding commercial road transport vehicles. |
| **Plant Deployments** | Dalmia Cement Bokaro (`JETSON-1` & `JETSON-2`) | JK Lakshmi Cement (Shajapur) & UltraTech Cement (Patratu) |
| **Compute Hardware Profile** | Distributed Nvidia Jetson Edge Nodes (Orin / Xavier) running JetPack Linux. | High-throughput GPU Workstations (RTX 4090 / A5000 / Jetson AGX). |
| **Camera Topology** | **6 Conveyor Cameras per Jetson Node:** Each camera monitors an independent wagon chute conveyor. | **Up to 12 Cameras per Workstation:** Paired as Main Belt (`main`) + Truck Loading Machine (`tlm`) or multi-belt packers. |
| **Counting Paradigm** | **Target-Driven Upward Directional Crossing:** Bags cross horizontal counting line upwards into wagon bays with fallback line protection. | **Dual-Line Verification Counting:** Simultaneously tracks `main_count` (packer exit) and `tlm_count` (truck entry) to detect bag bursts or chute drops. |
| **Session & Lifecycle State Machine** | **Wagon Rake Lifecycle:** Driven by central ERP API commands (`/start-recording`, `/complete-vehicle`, `/loader-complete`). | **Vehicle Dispatch Lifecycle:** Driven by Operator UI / FastAPI (`/api/sessions`) with vehicle number, product code, and belt routing. |
| **Conveyor Stop Automation** | **Wagon Settle Grace Buffer:** Conveyor does not immediately cut off. A 30s settling buffer resets each time a bag in flight is counted to ensure wagon bay fill. | **Instantaneous Target Trigger:** Conveyor relay cuts off immediately when `count >= target_count`. |
| **Hardware Relay Protocol** | **DCS Ethernet TCP Socket (Port 5000):**<br>- Relay ON (Conveyor START): `*R{channel}#0#$#`<br>- Relay OFF (Conveyor STOP): `*R{channel}#1#$#` | **Industrial Ethernet Relays (Port 5000):**<br>- Relay START: `*R1#1#$#`<br>- Relay STOP: `*R1#0#$#` or `*R4#0#$#` |
| **Visual Telemetry & Display** | **Central Web Dashboard (Port 5050):** HTTP count ingestion, memory caches, and historical SQL records. | **Physical Bay LED Display Boards:** UDP ASCII broadcast (`T:xxxx C:xxxx STATUS`) to physical digital signage above truck loading bays. |
| **Video Recording Engine** | **MKV Segmented Recording (x264enc):** Automatically splits video into segments (e.g. 200 bags) with background pre-open atomic swapping. | **Session-Based Video Recording:** Single video file (MP4/AVI) recorded per truck loading transaction, closed upon vehicle departure. |
| **Reporting & Analytical Data** | **SQLite WAL Database Persistence:** Real-time table updates (`live_counts`, `sessions`, `dcs_relay_logs`). | **Automated Excel Shift Reporting:** Generates formatted multi-tab workbooks for Shift A, Shift B, Shift C, and 24-hr daily summaries with email dispatch. |
| **Web Service Architecture** | **Dual Flask Service:**<br>- Port 8888: Bagcounter Control API<br>- Port 5050: Central Python Backend (Jetson 1) | **Unified FastAPI Service:**<br>- Port 8000: Full REST API, MJPEG video streaming, and async Server-Sent Events (`/api/events`). |

---

## 3. In-Depth Operational Workflow Analysis

### 3.1 WLM Bokaro Operational Workflow

```
[Railway Rake Ingestion] 
         │
         ▼
[Central ERP / Port 8888 API] ───► POST /start-recording (vehicle_target=1000)
         │
         ▼
[LoaderWorker Thread] ──────────► Arms RTSPCam & Pre-opens MKV Segment #1
         │
         ▼
[Conveyor Movement] ────────────► YOLO Detection + SORT Tracking
         │
         ▼
[Bag Crosses Line Upward] ──────► Count incremented
         │                        ├─► Dispatches live count to Port 5050 backend
         │                        └─► Resets GraceBufferWatcher (30.0s window)
         │
         ▼
[Target Bags Reached] ──────────► Grace Buffer ensures in-flight bags settle
         │
         ▼
[Grace Buffer Timeout] ─────────► Conveyor STOP via DCS TCP socket (*R{ch}#1#$#)
         │
         ▼
[Session Complete] ─────────────► Final MKV segment closed & session saved to DB
```

### 3.2 TLM JK Lakshmi & Patratu Operational Workflow

```
[Truck Loading Bay Ingestion]
         │
         ▼
[Operator UI / Port 8000 API] ──► POST /api/sessions (packer_id, target, belt_type)
         │
         ▼
[SessionManager] ───────────────► Resolves camera bindings (Main Belt + TLM Line)
         │                        ├─► Starts video recording on selected cameras
         │                        └─► Pushes initial LED status via UDP (T:xxxx C:0000)
         │
         ▼
[InferenceOrchestrator] ────────► Batched YOLO predict across up to 12 cameras
         │
         ▼
[Dual BagCounters] ─────────────► Tracks Main Belt count AND TLM Line count
         │                        ├─► Computes missing bags (main_count - tlm_count)
         │                        ├─► Streams real-time updates via SSE (/api/events)
         │                        └─► Pushes live count to Bay LED Display board
         │
         ▼
[Target Reached (count >= tgt)] ─► INSTANT Conveyor STOP Relay Triggered
         │
         ▼
[Session Complete] ─────────────► Closes video, generates JSON & text reports,
                                  saves transaction to DB, and logs to Shift Excel
```

---

## 4. Shared Services vs. Application Separation

The unified architecture achieves maximum modularity by placing only genuinely shared infrastructure in `common/`:

```
┌─────────────────────────────────────────────────────────────┐
│                       main.py Entrypoint                    │
└──────────────┬───────────────────────────────┬──────────────┘
               │                               │
               ▼                               ▼
┌─────────────────────────────┐ ┌─────────────────────────────┐
│       WLM Application       │ │       TLM Application       │
│      (Bokaro Pipeline)      │ │  (JK Lakshmi & Patratu)     │
│                             │ │                             │
│ • LoaderWorker              │ │ • SessionManager            │
│ • GraceBufferWatcher        │ │ • Dual-Belt Counters        │
│ • Segmented MKV Recorder    │ │ • UDP LED Broadcaster       │
│ • Flask APIs (8888 / 5050)  │ │ • Excel Shift Reporter      │
│ • Multi-Jetson Node Sync    │ │ • FastAPI REST & SSE        │
└──────────────┬──────────────┘ └──────────────┬──────────────┘
               │                               │
               └───────────────┬───────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│                    common/ Shared Services                  │
│                                                             │
│ • BaseConfigParser & PropertyConfig                         │
│ • SQLiteDatabase (WAL Engine & Connection Pool)             │
│ • DcsRelayClient (Pure Python TCP Socket Automation)        │
│ • CountUpdateDispatcher (Async HTTP Queue with Retry)       │
│ • UnifiedModelManager (YOLO / TensorRT Engine Loader)       │
│ • Sort (Kalman Filter + Hungarian Algorithm Tracker)        │
│ • SafeVideoWriter (Thread-Safe Video Writer)                │
│ • LoggingService (Structured Console & File Logs)           │
└─────────────────────────────────────────────────────────────┘
```

This strict architectural separation ensures that any future modifications to wagon rake settlement times or Jetson video pipelines in Bokaro cannot introduce side-effects into truck loading bays or Excel shift scheduling in JK Lakshmi or Patratu.
