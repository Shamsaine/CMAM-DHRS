from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.modules.auth.models import AuthSession, OneTimeToken, UserAccount


class AuthRepository:
    """Queries only. The service owns transactions, lock ordering, and commits."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def user_by_email(self, email: str, *, lock: bool = False) -> UserAccount | None:
        query = select(UserAccount).where(UserAccount.email == email)
        if lock:
            query = query.with_for_update()
        return await self.session.scalar(query.execution_options(populate_existing=True))

    async def user_by_id(self, identifier: UUID, *, lock: bool = False) -> UserAccount | None:
        query = select(UserAccount).where(UserAccount.id == identifier)
        if lock:
            query = query.with_for_update()
        return await self.session.scalar(query.execution_options(populate_existing=True))

    async def session_user_id(self, identifier: UUID) -> UUID | None:
        return await self.session.scalar(
            select(AuthSession.user_id).where(AuthSession.id == identifier)
        )

    async def auth_session(self, identifier: UUID, *, lock: bool = False) -> AuthSession | None:
        query = select(AuthSession).where(AuthSession.id == identifier)
        if lock:
            query = query.with_for_update()
        return await self.session.scalar(query.execution_options(populate_existing=True))

    async def token_user_id(self, identifier: UUID) -> UUID | None:
        return await self.session.scalar(
            select(OneTimeToken.user_id).where(OneTimeToken.id == identifier)
        )

    async def one_time_token(self, identifier: UUID) -> OneTimeToken | None:
        return await self.session.scalar(
            select(OneTimeToken)
            .where(OneTimeToken.id == identifier)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def revoke_sessions(self, user_id: UUID, now: datetime, reason: str) -> None:
        await self.session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason=reason)
        )

    async def consume_tokens(self, user_id: UUID, now: datetime) -> None:
        await self.session.execute(
            update(OneTimeToken)
            .where(OneTimeToken.user_id == user_id, OneTimeToken.consumed_at.is_(None))
            .values(consumed_at=now)
        )

    async def bootstrap_lock(self) -> None:
        # Serializes the empty-database check across CLI processes, including an empty table.
        await self.session.execute(text("SELECT pg_advisory_xact_lock(20760301)"))
        await self.session.execute(text("LOCK TABLE user_accounts IN SHARE ROW EXCLUSIVE MODE"))

    async def account_count(self) -> int:
        return await self.session.scalar(select(func.count()).select_from(UserAccount))
