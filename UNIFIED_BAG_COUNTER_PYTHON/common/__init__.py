"""
UNIFIED BAG COUNTER - Common Services Package
Provides shared reusable Python modules across WLM and TLM applications:
- Logging Service
- Configuration Management
- Database Persistence (SQLite WAL mode)
- Model Management (YOLO / TensorRT / ONNX)
- Hardware & Network Communication (TCP Relays, UDP Displays, HTTP Dispatchers)
- Multi-Object Tracking (SORT)
- Video Recording Utilities
"""

from .logging_service import setup_logging, get_logger
from .config_manager import BaseConfigParser, PropertyConfig
from .database import SQLiteDatabase
from .communication import DcsRelayClient, CountUpdateDispatcher, UdpClient
from .model_manager import UnifiedModelManager, get_fp16_kwargs

__all__ = [
    "setup_logging",
    "get_logger",
    "BaseConfigParser",
    "PropertyConfig",
    "SQLiteDatabase",
    "DcsRelayClient",
    "CountUpdateDispatcher",
    "UdpClient",
    "UnifiedModelManager",
    "get_fp16_kwargs",
]
