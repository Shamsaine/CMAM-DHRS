"""Central transient-state client; future queues must reuse this connection policy."""

from redis.asyncio import Redis

from cmam_dhrs.core.config import Settings


def create_redis(settings: Settings) -> Redis:
    return Redis.from_url(
        settings.redis_url.get_secret_value(),
        decode_responses=True,
        socket_connect_timeout=settings.infrastructure_timeout_seconds,
        socket_timeout=settings.infrastructure_timeout_seconds,
        health_check_interval=30,
    )
