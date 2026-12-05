"""Cross-worker WebSocket room manager with Redis Pub/Sub fan-out and local fallback."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket

from backend.app.config import get_settings

logger = logging.getLogger("nutricircle.ws")
WS_PUBSUB_CHANNEL = "nutricircle:ws:circles"


class CircleConnectionManager:
    """
    Tracks active WebSocket connections grouped by circle_id.
    When Redis is reachable, publishes broadcasts to Redis Pub/Sub so multiple
    uvicorn worker processes fan out chat/poll/order events seamlessly.
    """

    def __init__(self, redis_url: str | None = None) -> None:
        self._rooms: dict[str, list[WebSocket]] = defaultdict(list)
        self.worker_id: str = str(uuid.uuid4())
        self.redis_url = (redis_url if redis_url is not None else get_settings().redis_url).strip()
        self._async_redis = None
        self._pubsub_task: asyncio.Task | None = None
        self._external_publisher: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None
        self.pubsub_backend: str = "local_only"

    def set_external_publisher(
        self, publisher: Callable[[str, dict[str, Any]], Awaitable[None]] | None
    ) -> None:
        """Optional test hook allowing in-process simulation of distributed pub/sub brokers."""
        self._external_publisher = publisher
        if publisher is not None:
            self.pubsub_backend = "custom_pubsub"

    async def start(self) -> None:
        """Start background Redis Pub/Sub listener if Redis is reachable."""
        if self._pubsub_task is not None or not self.redis_url:
            return
        try:
            import redis.asyncio as aioredis  # type: ignore

            client = aioredis.from_url(self.redis_url, decode_responses=True, socket_connect_timeout=0.4)
            await client.ping()
            self._async_redis = client
            pubsub = client.pubsub()
            await pubsub.subscribe(WS_PUBSUB_CHANNEL)
            self.pubsub_backend = "redis_pubsub"

            async def _listen() -> None:
                try:
                    async for msg in pubsub.listen():
                        if msg.get("type") != "message":
                            continue
                        raw = msg.get("data")
                        if not raw:
                            continue
                        try:
                            envelope = json.loads(raw)
                        except Exception:
                            continue
                        if envelope.get("origin_worker_id") == self.worker_id:
                            continue
                        circle_id = envelope.get("circle_id")
                        payload = envelope.get("payload")
                        if circle_id and isinstance(payload, dict):
                            await self._deliver_local(circle_id, payload)
                except asyncio.CancelledError:
                    pass
                finally:
                    with contextlib.suppress(Exception):
                        await pubsub.unsubscribe(WS_PUBSUB_CHANNEL)
                        await pubsub.close()

            self._pubsub_task = asyncio.create_task(_listen())
        except Exception as exc:
            logger.debug("Redis async WebSocket pub/sub unavailable (%s); using local fan-out", exc)
            self._async_redis = None
            if self._external_publisher is None:
                self.pubsub_backend = "local_only"

    async def stop(self) -> None:
        if self._pubsub_task is not None:
            self._pubsub_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._pubsub_task
            self._pubsub_task = None
        if self._async_redis is not None:
            with contextlib.suppress(Exception):
                await self._async_redis.aclose()
            self._async_redis = None

    async def connect(self, circle_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._rooms[circle_id].append(websocket)

    def disconnect(self, circle_id: str, websocket: WebSocket) -> None:
        conns = self._rooms.get(circle_id, [])
        if websocket in conns:
            conns.remove(websocket)
        if not conns and circle_id in self._rooms:
            del self._rooms[circle_id]

    async def _deliver_local(self, circle_id: str, payload: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for ws in list(self._rooms.get(circle_id, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(circle_id, ws)

    async def handle_remote_envelope(self, envelope: dict[str, Any]) -> None:
        """Deliver an incoming pub/sub envelope originated by another worker."""
        if envelope.get("origin_worker_id") == self.worker_id:
            return
        circle_id = envelope.get("circle_id")
        payload = envelope.get("payload")
        if circle_id and isinstance(payload, dict):
            await self._deliver_local(circle_id, payload)

    async def broadcast(self, circle_id: str, payload: dict[str, Any]) -> None:
        # Deliver locally first for minimal latency
        await self._deliver_local(circle_id, payload)

        envelope = {
            "origin_worker_id": self.worker_id,
            "circle_id": circle_id,
            "payload": payload,
        }
        if self._external_publisher is not None:
            await self._external_publisher(WS_PUBSUB_CHANNEL, envelope)
        elif self._async_redis is not None:
            try:
                await self._async_redis.publish(WS_PUBSUB_CHANNEL, json.dumps(envelope, ensure_ascii=False))
            except Exception:
                pass


ws_manager = CircleConnectionManager()
