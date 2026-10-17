import hashlib
import hmac
import logging
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError

from cmam_dhrs.core.config import Settings
from cmam_dhrs.modules.auth.exceptions import AuthError

logger = logging.getLogger(__name__)

# Both account and IP windows are checked/updated atomically, using Redis's clock.
SLIDING_WINDOW = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local window = tonumber(ARGV[1]) * 1000
local retry = 0
for i, key in ipairs(KEYS) do
    redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
    if redis.call('ZCARD', key) >= tonumber(ARGV[i + 1]) then
        local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
        retry = math.max(retry, math.ceil((tonumber(oldest[2]) + window - now) / 1000))
    end
end
if retry > 0 then return retry end
for _, key in ipairs(KEYS) do
    redis.call('ZADD', key, now, ARGV[4])
    redis.call('PEXPIRE', key, window)
end
return 0
"""


class LoginThrottle:
    def __init__(self, redis: Redis, settings: Settings) -> None:
        self.redis = redis
        self.settings = settings

    def key(self, category: str, value: str) -> str:
        digest = hmac.new(
            self.settings.secret_key.get_secret_value().encode(), value.encode(), hashlib.sha256
        ).hexdigest()
        return f"{self.settings.auth_rate_limit_prefix}:{category}:{digest}"

    async def check(self, email: str, client_ip: str) -> None:
        try:
            retry = await self.redis.eval(
                SLIDING_WINDOW,
                2,
                self.key("email", email),
                self.key("ip", client_ip),
                self.settings.auth_login_window_seconds,
                self.settings.auth_login_account_limit,
                self.settings.auth_login_ip_limit,
                uuid4().hex,
            )
        except RedisError:
            # Authentication never bypasses throttling when optional Redis is absent.
            raise AuthError(
                "AUTH_UNAVAILABLE",
                "Authentication is temporarily unavailable.",
                status_code=503,
                headers={"Retry-After": "5"},
            ) from None
        if retry:
            logger.warning("AUTH_RATE_LIMITED")
            raise AuthError(
                "AUTH_RATE_LIMITED",
                "Too many login attempts. Try again later.",
                status_code=429,
                headers={"Retry-After": str(int(retry))},
            )
