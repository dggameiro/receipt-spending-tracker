import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

_REQUEST_LOG: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def reset_rate_limiter() -> None:
    """Clear tracked request timestamps (useful in tests)."""
    _REQUEST_LOG.clear()


def rate_limit(max_requests: int, window_seconds: int = 60):
    """FastAPI dependency enforcing an in-memory sliding-window rate limit per IP and path."""

    async def _limiter(request: Request) -> None:
        client_host = request.client.host if request.client else "unknown"
        key = (client_host, request.url.path)
        now = time.monotonic()
        cutoff = now - window_seconds

        timestamps = _REQUEST_LOG[key]
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

        if len(timestamps) >= max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later.",
            )

        timestamps.append(now)

    return _limiter
