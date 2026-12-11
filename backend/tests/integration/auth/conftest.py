import os
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from alembic.config import Config
from asgi_lifespan import LifespanManager
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from alembic import command
from cmam_dhrs.core.config import Settings
from cmam_dhrs.db.session import Database
from cmam_dhrs.main import create_app
from cmam_dhrs.modules.auth.models import AccountStatus, UserAccount
from cmam_dhrs.modules.auth.security import hash_password
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.workers.queue import create_redis

TEST_PASSWORD = "gentle river birds gather every morning"


@pytest.fixture
async def auth_env(monkeypatch):
    database_url = os.getenv("TEST_DATABASE_URL")
    redis_url = os.getenv("TEST_REDIS_URL")
    if not database_url or not redis_url:
        pytest.skip(
            "Set explicit TEST_DATABASE_URL and TEST_REDIS_URL for authentication integration"
        )
    parsed = make_url(database_url)
    if not parsed.database or not parsed.database.endswith("_test"):
        pytest.fail("Refusing non-test database; database name must end in _test")
    schema = "auth_test_" + uuid4().hex
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=database_url,
        redis_url=redis_url,
        secret_key="isolated-test-signing-key-of-at-least-32-bytes",
        infrastructure_timeout_seconds=30,
        auth_cookie_secure=False,
        cors_origins=["http://localhost:5173"],
        auth_login_account_limit=100,
        auth_login_ip_limit=200,
        auth_rate_limit_prefix=schema,
        debug=False,
    )
    database = Database(settings)
    # Only this randomly named schema is created/dropped. Never reset the public schema.
    async with database.engine.begin() as connection:
        await connection.execute(CreateSchema(schema))
    await database.engine.dispose()

    @event.listens_for(database.engine.sync_engine, "do_connect")
    def select_schema(dialect, record, args, kwargs):
        kwargs["server_settings"]["search_path"] = schema

    async def migrate(target="head", downgrade=False):
        async with database.engine.begin() as connection:

            def apply(sync_connection):
                sync_connection.dialect.default_schema_name = schema
                config = Config("alembic.ini")
                config.attributes["connection"] = sync_connection
                (command.downgrade if downgrade else command.upgrade)(config, target)

            await connection.run_sync(apply)

    redis = create_redis(settings)
    try:
        await migrate()
        monkeypatch.setattr("cmam_dhrs.core.lifespan.Database", lambda config: database)
        monkeypatch.setattr("cmam_dhrs.core.lifespan.create_redis", lambda config: redis)
        app = create_app(settings)
        async with LifespanManager(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://test",
                headers={"X-CSRF-Guard": "1"},
            ) as client:
                yield SimpleNamespace(
                    database=database,
                    redis=redis,
                    settings=settings,
                    app=app,
                    client=client,
                    schema=schema,
                    migrate=migrate,
                )
    finally:
        # Lifecycle closed the Redis pool; redis-py can reconnect for scoped cleanup.
        async for key in redis.scan_iter(match=f"{schema}:*"):
            await redis.delete(key)
        await redis.aclose()
        assert schema.startswith("auth_test_") and len(schema) == 42
        async with database.engine.begin() as connection:
            await connection.execute(DropSchema(schema, cascade=True))
        await database.close()


@pytest.fixture
async def account_factory(auth_env):
    hashed = await hash_password(TEST_PASSWORD)

    async def create(email="user@example.com", status=AccountStatus.ACTIVE):
        now = utc_now()
        async with auth_env.database.session_factory() as db, db.begin():
            user = UserAccount(
                id=uuid4(),
                email=email,
                status=status,
                password_hash=None if status == AccountStatus.PENDING else hashed,
                activated_at=None if status == AccountStatus.PENDING else now,
                password_changed_at=None if status == AccountStatus.PENDING else now,
            )
            db.add(user)
            await db.flush()
        return user

    return create
