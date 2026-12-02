"""
Configuration Management for Unified Bag Counter.
Provides robust parsing and typing for .properties files used across Bokaro, JK Lakshmi, and Patratu.
"""

import os
import json
from typing import Any, Dict, List, Optional, Type, TypeVar

T = TypeVar("T")


class PropertyConfig:
    """Base class or dictionary wrapper for loaded properties."""
    def __init__(self, raw_data: Optional[Dict[str, str]] = None):
        self._data: Dict[str, str] = raw_data or {}

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def get_str(self, key: str, default: str = "") -> str:
        val = self._data.get(key)
        return val.strip() if val is not None else default

    def get_int(self, key: str, default: int = 0) -> int:
        val = self._data.get(key)
        if val is None or val.strip() == "":
            return default
        try:
            return int(float(val.strip()))
        except ValueError:
            return default

    def get_float(self, key: str, default: float = 0.0) -> float:
        val = self._data.get(key)
        if val is None or val.strip() == "":
            return default
        try:
            return float(val.strip())
        except ValueError:
            return default

    def get_bool(self, key: str, default: bool = False) -> bool:
        val = self._data.get(key)
        if val is None or val.strip() == "":
            return default
        return val.strip().lower() in ("true", "1", "yes", "on")

    def get_json(self, key: str, default: Any = None) -> Any:
        val = self._data.get(key)
        if not val or val.strip() == "":
            return default
        try:
            return json.loads(val.strip())
        except json.JSONDecodeError:
            return default

    def get_list(self, key: str, sep: str = ",", default: Optional[List[str]] = None) -> List[str]:
        val = self._data.get(key)
        if val is None or val.strip() == "":
            return default if default is not None else []
        return [item.strip() for item in val.split(sep) if item.strip()]

    def get_by_prefix(self, prefix: str) -> Dict[str, str]:
        """Returns all keys starting with prefix, stripping prefix."""
        res = {}
        for k, v in self._data.items():
            if k.startswith(prefix):
                res[k[len(prefix):]] = v
        return res

    def get_raw_dict(self) -> Dict[str, str]:
        return dict(self._data)


class BaseConfigParser:
    """Parser for .properties files with support for inline comments and type coercion."""

    @staticmethod
    def parse_file(file_path: str) -> PropertyConfig:
        if not os.path.isfile(file_path):
            raise FileNotFoundError(f"Configuration file not found: {file_path}")

        raw_props: Dict[str, str] = {}
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            for line_no, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#") or line.startswith(";"):
                    continue

                if "=" in line:
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip()
                    raw_props[key] = val
                elif ":" in line:
                    key, val = line.split(":", 1)
                    key = key.strip()
                    val = val.strip()
                    raw_props[key] = val

        return PropertyConfig(raw_props)

    @staticmethod
    def coerce(val: Any, target_type: Type[T], default: T) -> T:
        if val is None or val == "":
            return default
        try:
            if target_type == bool:
                return str(val).strip().lower() in ("true", "1", "yes", "on")  # type: ignore
            return target_type(val)
        except (ValueError, TypeError):
            return default
