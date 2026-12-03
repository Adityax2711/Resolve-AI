"""Async Redis client and readiness check."""

from redis.asyncio import Redis

from app.core.config import get_settings


def create_redis_client(redis_url: str | None = None) -> Redis:
    """Create an async Redis client instance."""
    settings = get_settings()
    return Redis.from_url(
        redis_url or settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=2.0,
        socket_timeout=2.0,
    )


async def check_redis_readiness(client: Redis) -> tuple[bool, str]:
    """Verify Redis connectivity with PING."""
    try:
        pong = await client.ping()
        if pong:
            return True, "ok"
        return False, "redis ping returned false"
    except Exception as exc:
        return False, f"redis check failed: {exc.__class__.__name__}"
