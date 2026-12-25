import math
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    allowed: bool
    limit: int
    remaining: int
    reset_seconds: int
    retry_after_seconds: int


class TokenBucketLimiter:
    """Per-client token buckets that refill evenly over a minute."""

    def __init__(
        self,
        limits_per_minute: dict[str, int],
        max_clients: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limits = limits_per_minute
        self._max_clients = max_clients
        self._clock = clock
        self._buckets: OrderedDict[tuple[str, str], tuple[float, float]] = OrderedDict()

    def check(self, policy: str, client: str) -> Decision:
        limit = self._limits[policy]
        per_second = limit / 60
        now = self._clock()
        key = (policy, client)
        tokens, updated = self._buckets.pop(key, (float(limit), now))
        tokens = min(limit, tokens + (now - updated) * per_second)
        allowed = tokens >= 1
        if allowed:
            tokens -= 1
        self._buckets[key] = (tokens, now)
        if len(self._buckets) > self._max_clients:
            self._buckets.popitem(last=False)
        return Decision(
            allowed=allowed,
            limit=limit,
            remaining=int(tokens),
            reset_seconds=math.ceil((limit - tokens) / per_second),
            retry_after_seconds=0 if allowed else max(1, math.ceil((1 - tokens) / per_second)),
        )
