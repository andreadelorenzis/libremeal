"""Lets the code that started a model call say why it is waiting (rate limit retries), without passing a callback
through every layer. The hook is per thread: set it in the thread that makes the call."""
import threading
from contextlib import contextmanager
from typing import Callable

_local = threading.local()


@contextmanager
def on_rate_limit(fn: Callable[[float], None]):
    """Within the block, fn(seconds) is called before each wait caused by the provider's request limit."""
    prev = getattr(_local, "fn", None)
    _local.fn = fn
    try:
        yield
    finally:
        _local.fn = prev


def notify(seconds: float) -> None:
    fn = getattr(_local, "fn", None)
    if fn is not None:
        try:
            fn(seconds)
        except Exception:                        # a broken notice must not break the call
            pass
