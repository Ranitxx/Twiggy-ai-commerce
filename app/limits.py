"""In-memory rate limits (single process). Use Redis if you run several workers."""
import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException

_hits: dict[str, deque] = defaultdict(deque)


def limit(key: str, env: str, default: int, seconds: int):
    maximum = int(os.getenv(env, default))
    now = time.monotonic()
    q = _hits[key]
    while q and q[0] <= now - seconds:
        q.popleft()
    if len(q) >= maximum:
        raise HTTPException(429, "Too many requests. Please try again later.")
    q.append(now)
