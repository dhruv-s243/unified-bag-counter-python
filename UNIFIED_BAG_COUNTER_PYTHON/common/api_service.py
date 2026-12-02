"""
Common API and Streaming Services for Unified Bag Counter.
Provides SSE (Server-Sent Events) broadcasting and web utilities.
"""

import json
import asyncio
import logging
from typing import Any, Dict, List, Set

logger = logging.getLogger("bagcounter.common.api")


class ConnectionManager:
    """
    Manages active async SSE/WebSocket client connections for real-time broadcasts.
    """
    def __init__(self):
        self.active_queues: Set[asyncio.Queue] = set()

    async def connect(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self.active_queues.add(q)
        return q

    def disconnect(self, q: asyncio.Queue):
        self.active_queues.discard(q)

    def broadcast(self, event_name: str, data: Any):
        """Dispatches an event non-blocking to all connected listeners."""
        payload = {
            "event": event_name,
            "data": data
        }
        raw = f"event: {event_name}\ndata: {json.dumps(payload, default=str)}\n\n"
        dead_queues = []
        for q in list(self.active_queues):
            try:
                q.put_nowait(raw)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(raw)
                except Exception:
                    dead_queues.append(q)
            except Exception:
                dead_queues.append(q)

        for dq in dead_queues:
            self.active_queues.discard(dq)
