"""In-process publish/subscribe used for Server-Sent Events.

Publishers may run in worker threads (sync FastAPI routes), so delivery goes
through ``loop.call_soon_threadsafe``.
"""
import asyncio
import itertools
import json
import threading
from datetime import datetime
from typing import Any

from ..models import iso

_lock = threading.Lock()
_subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
_counter = itertools.count(1)


def _default(o: Any):
    if isinstance(o, datetime):
        return iso(o)
    return str(o)


def publish(channel: str, data: dict) -> None:
    message = {"id": next(_counter), "channel": channel, "data": data}
    encoded = json.dumps(message, default=_default)
    with _lock:
        subs = list(_subscribers)
    for loop, queue in subs:
        try:
            loop.call_soon_threadsafe(queue.put_nowait, encoded)
        except RuntimeError:
            pass  # loop closed


def subscribe() -> asyncio.Queue:
    queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
    with _lock:
        _subscribers.append((asyncio.get_running_loop(), queue))
    return queue


def unsubscribe(queue: asyncio.Queue) -> None:
    with _lock:
        _subscribers[:] = [(l, q) for (l, q) in _subscribers if q is not queue]


def subscriber_count() -> int:
    with _lock:
        return len(_subscribers)
