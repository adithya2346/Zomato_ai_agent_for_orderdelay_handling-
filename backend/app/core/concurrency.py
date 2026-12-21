"""Bounded thread pool for CPU-bound (PyTorch) inference — Phase 9.8.

PyTorch inference is synchronous and CPU-bound. Executing it directly inside an
``async def`` route blocks the event loop, serialising every other concurrent
request behind it (a key contributor to the tail latency measured in Phase 9.5).

These helpers offload such work to a dedicated, bounded thread pool so the event
loop stays responsive while the number of simultaneous inference calls - and
therefore CPU oversubscription - remains capped by ``ML_INFERENCE_MAX_WORKERS``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

from app.core.config import get_settings

T = TypeVar("T")

_executor: ThreadPoolExecutor | None = None


def get_inference_executor() -> ThreadPoolExecutor:
    """Return the lazily-created, process-wide inference thread pool."""
    global _executor
    if _executor is None:
        settings = get_settings()
        _executor = ThreadPoolExecutor(
            max_workers=settings.ml_inference_max_workers,
            thread_name_prefix="ml-inference",
        )
    return _executor


async def run_in_inference_pool(fn: Callable[..., T], *args: object) -> T:
    """Run a blocking callable in the bounded inference pool and await its result.

    The call is dispatched to a worker thread, so the event loop continues to serve
    other requests while the CPU-bound work (e.g. a PyTorch forward pass) runs.
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(get_inference_executor(), fn, *args)


def shutdown_inference_executor() -> None:
    """Release the inference pool's worker threads (called on application shutdown)."""
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=False)
        _executor = None
