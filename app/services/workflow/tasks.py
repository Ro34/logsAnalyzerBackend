import asyncio
from fastapi import BackgroundTasks
from typing import Callable, Any


def run_in_background(fn: Callable[..., Any], *args, background_tasks: BackgroundTasks = None, **kwargs):
    """Helper: schedule fn to run in background. fn can be sync or async."""
    if background_tasks is None:
        # fallback: create a new task
        loop = asyncio.get_event_loop()
        if asyncio.iscoroutinefunction(fn):
            loop.create_task(fn(*args, **kwargs))
        else:
            loop.run_in_executor(None, lambda: fn(*args, **kwargs))
    else:
        background_tasks.add_task(fn, *args, **kwargs)
