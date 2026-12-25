import logging
import re
import time
from ipaddress import IPv6Address, IPv6Network, ip_address
from uuid import uuid4

from fastapi import HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import error_body
from app.observability import request_id_var
from app.rate_limit import TokenBucketLimiter

logger = logging.getLogger(__name__)

REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")
STRICT_CSP = (
    "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}


class RequestContextMiddleware:
    """Adds a request ID, security headers and one access log line per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = Headers(scope=scope).get("x-request-id", "")
        request_id = supplied if REQUEST_ID_PATTERN.fullmatch(supplied) else uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["Content-Security-Policy"] = (
                    DOCS_CSP if scope["path"] in ("/docs", "/redoc") else STRICT_CSP
                )
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            logger.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)


class RateLimitMiddleware:
    """Rejects clients over their limit before the request body is read."""

    def __init__(
        self, app: ASGIApp, limiter: TokenBucketLimiter, client_ip_header: str | None
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.client_ip_header = client_ip_header

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        policy = _policy_for(scope)
        if policy is None:
            await self.app(scope, receive, send)
            return

        decision = self.limiter.check(policy, self._client(scope))
        if scope["type"] == "websocket":
            if decision.allowed:
                await self.app(scope, receive, send)
            else:
                await send({"type": "websocket.close", "code": 1008, "reason": "rate_limited"})
            return

        limit_headers = {
            "RateLimit-Limit": str(decision.limit),
            "RateLimit-Remaining": str(decision.remaining),
            "RateLimit-Reset": str(decision.reset_seconds),
        }
        if not decision.allowed:
            seconds = decision.retry_after_seconds
            unit = "second" if seconds == 1 else "seconds"
            response = JSONResponse(
                error_body(
                    "rate_limited",
                    f"Too many requests. Try again in {seconds} {unit}.",
                    scope.get("state", {}).get("request_id"),
                ),
                status_code=429,
                headers={**limit_headers, "Retry-After": str(seconds)},
            )
            await response(scope, receive, send)
            return

        async def send_with_limits(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in limit_headers.items():
                    headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_limits)

    def _client(self, scope: Scope) -> str:
        peer = scope["client"][0] if scope.get("client") else "unknown"
        if self.client_ip_header:
            forwarded = Headers(scope=scope).get(self.client_ip_header, "")
            return _network_of(forwarded) or _network_of(peer) or peer
        return _network_of(peer) or peer


def _network_of(value: str) -> str | None:
    try:
        address = ip_address(value.strip())
    except ValueError:
        return None
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(IPv6Network((int(address), 64), strict=False))
    return str(address)


def _policy_for(scope: Scope) -> str | None:
    if scope["type"] not in ("http", "websocket"):
        return None
    path = scope["path"].rstrip("/")
    if path != "/hospitals" and not path.startswith("/hospitals/"):
        return None
    if scope["type"] == "http" and scope["method"] in ("POST", "DELETE"):
        return "validate" if path == "/hospitals/bulk/validate" else "import"
    return "read"


class BodyLimitMiddleware:
    """Stops reading a request body once it passes the limit."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                raise HTTPException(
                    413, f"The upload is over the {self.max_bytes // 1024} KB limit."
                )
            return message

        await self.app(scope, limited_receive, send)
