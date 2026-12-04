"""Redis-backed rate limiting middleware with trusted-proxy IP resolution and fail-closed prod."""

import asyncio
import ipaddress
import logging
import math
import time
from typing import cast

import jwt
from fastapi import status
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings
from app.core.security import decode_access_token

logger = logging.getLogger(__name__)

_IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network

_FIXED_WINDOW_LUA = """
local current = redis.call("INCR", KEYS[1])
if current == 1 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
end
local ttl = redis.call("TTL", KEYS[1])
if ttl < 0 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
    ttl = tonumber(ARGV[1])
end
return {current, ttl}
"""

_EXEMPT_PATHS = frozenset({"/health", "/ready", "/metrics"})
_AUTH_PUBLIC_PATHS = frozenset(
    {
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/refresh",
        "/api/v1/auth/logout",
    }
)


def parse_trusted_networks(cidrs: list[str]) -> list[_IPNetwork]:
    """Parse configured CIDR strings into ipaddress network objects."""
    return [ipaddress.ip_network(entry, strict=False) for entry in cidrs]


def _is_trusted_proxy(ip_str: str, trusted_networks: list[_IPNetwork]) -> bool:
    if not trusted_networks:
        return False
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(ip_obj in net for net in trusted_networks)


def resolve_client_ip(request: Request, trusted_networks: list[_IPNetwork]) -> str:
    """Resolve client IP while ignoring X-Forwarded-For unless peer is a trusted proxy."""
    peer_host = (request.client.host if request.client else "") or "unknown"
    if not _is_trusted_proxy(peer_host, trusted_networks):
        return peer_host

    raw_xff = request.headers.get("X-Forwarded-For", "")
    if not raw_xff:
        return peer_host

    hops = [part.strip() for part in raw_xff.split(",") if part.strip()]
    valid_ips: list[str] = []
    for hop in hops:
        try:
            valid_ips.append(str(ipaddress.ip_address(hop)))
        except ValueError:
            # Reject malformed header chain rather than trusting spoofed strings.
            return peer_host

    if not valid_ips:
        return peer_host

    # Walk right-to-left through proxies appended from trusted hops.
    for candidate in reversed(valid_ips):
        if not _is_trusted_proxy(candidate, trusted_networks):
            return candidate
    return valid_ips[0]


def _extract_authenticated_user_id(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None
    token = auth_header[7:].strip()
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        subject = str(payload.get("sub") or "").strip()
        return subject or None
    except (jwt.PyJWTError, ValueError, KeyError):
        return None


class InMemoryRateLimiter:
    """Bounded process-local fixed-window fallback ONLY for explicit dev/test opt-in."""

    def __init__(self, max_entries: int = 10_000) -> None:
        self._lock = asyncio.Lock()
        self._buckets: dict[str, tuple[int, float]] = {}
        self._max_entries = max_entries

    async def hit(self, key: str, window_seconds: int) -> tuple[int, int]:
        now = time.monotonic()
        async with self._lock:
            if len(self._buckets) >= self._max_entries:
                expired = [k for k, (_, exp) in self._buckets.items() if exp <= now]
                for k in expired:
                    del self._buckets[k]
                if len(self._buckets) >= self._max_entries:
                    self._buckets.clear()

            count, expires_at = self._buckets.get(key, (0, 0.0))
            if expires_at <= now:
                count = 1
                expires_at = now + window_seconds
            else:
                count += 1
            self._buckets[key] = (count, expires_at)
            ttl = max(1, math.ceil(expires_at - now))
            return count, ttl

    async def clear(self) -> None:
        async with self._lock:
            self._buckets.clear()


async def _hit_redis(redis_client: Redis, key: str, window_seconds: int) -> tuple[int, int]:
    result = await redis_client.eval(_FIXED_WINDOW_LUA, 1, key, str(window_seconds))
    count = int(result[0])
    ttl = max(1, int(result[1]))
    return count, ttl


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Enforce per-IP / per-user rate limits with explicit production fail-closed semantics."""

    def __init__(self, app: object) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self._memory_fallback = InMemoryRateLimiter()

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        settings = get_settings()
        path = request.url.path

        if (
            not settings.rate_limit_enabled
            or request.method == "OPTIONS"
            or path in _EXEMPT_PATHS
            or not path.startswith("/api/")
        ):
            return await call_next(request)

        trusted_networks = parse_trusted_networks(settings.trusted_proxy_cidrs)
        client_ip = resolve_client_ip(request, trusted_networks)
        user_id = _extract_authenticated_user_id(request)
        window_seconds = 60

        if path in _AUTH_PUBLIC_PATHS:
            limit = settings.auth_rate_limit_per_minute
            bucket_key = f"rl:auth:ip:{client_ip}"
        else:
            limit = settings.api_rate_limit_per_minute
            subject = f"user:{user_id}" if user_id else f"ip:{client_ip}"
            bucket_key = f"rl:api:{subject}"

        redis_client = cast(Redis | None, getattr(request.app.state, "redis", None))
        count: int
        ttl: int

        try:
            if redis_client is None:
                raise RuntimeError("Redis rate-limit client unavailable")
            count, ttl = await _hit_redis(redis_client, bucket_key, window_seconds)
        except Exception as exc:
            allow_memory = (
                settings.app_env in ("development", "test")
                and settings.rate_limit_fallback_mode == "memory"
            )
            req_id = getattr(request.state, "request_id", None)
            if allow_memory:
                logger.warning(
                    "Redis rate limiter unavailable (%s); using explicit %s memory fallback",
                    exc.__class__.__name__,
                    settings.app_env,
                )
                count, ttl = await self._memory_fallback.hit(bucket_key, window_seconds)
            else:
                logger.error(
                    "Rate limiter backend unavailable (%s); failing closed",
                    exc.__class__.__name__,
                )
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={
                        "detail": "Rate limit service unavailable",
                        "request_id": req_id,
                    },
                )

        remaining = max(0, limit - count)
        rate_headers = {
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": str(remaining),
            "X-RateLimit-Reset": str(ttl),
        }

        if count > limit:
            req_id = getattr(request.state, "request_id", None)
            logger.warning(
                "Rate limit exceeded for key=%s path=%s count=%d limit=%d",
                bucket_key,
                path,
                count,
                limit,
            )
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": "Rate limit exceeded. Please retry later.",
                    "request_id": req_id,
                },
                headers={**rate_headers, "Retry-After": str(ttl)},
            )

        response = await call_next(request)
        for header_name, header_val in rate_headers.items():
            response.headers.setdefault(header_name, header_val)
        return response
