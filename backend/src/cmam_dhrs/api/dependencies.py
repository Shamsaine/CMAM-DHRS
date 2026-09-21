from typing import Annotated

from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.core.config import Settings
from cmam_dhrs.db.session import get_db_session


def get_request_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_redis(request: Request) -> Redis:
    return request.app.state.redis


SettingsDependency = Annotated[Settings, Depends(get_request_settings)]
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]
RedisDependency = Annotated[Redis, Depends(get_redis)]
