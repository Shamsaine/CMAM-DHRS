import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.core.config import Settings
from cmam_dhrs.modules.audit.events import EventCode, Source
from cmam_dhrs.modules.audit.service import AuditContext, AuditService
from cmam_dhrs.modules.auth.exceptions import AuthError, invalid_activation, invalid_credentials
from cmam_dhrs.modules.auth.models import (
    AccountStatus,
    AuthSession,
    OneTimeToken,
    TokenPurpose,
    UserAccount,
)
from cmam_dhrs.modules.auth.rate_limit import LoginThrottle
from cmam_dhrs.modules.auth.repository import AuthRepository
from cmam_dhrs.modules.auth.schemas import AccountView, TokenResponse, normalize_email
from cmam_dhrs.modules.auth.security import hash_password, validate_password, verify_password
from cmam_dhrs.modules.auth.tokens import (
    decode_access_token,
    issue_access_token,
    matches_secret,
    new_opaque_token,
    parse_opaque_token,
)
from cmam_dhrs.shared.datetime import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Principal:
    user: AccountView
    session_id: UUID


@dataclass(frozen=True)
class LoginResult:
    response: TokenResponse
    refresh_token: SecretStr = field(repr=False)
    expires_at: datetime


class AuthService:
    def __init__(self, db: AsyncSession, settings: Settings, redis: Redis | None = None) -> None:
        self.db = db
        self.audit = AuditService(db)
        self.settings = settings
        self.redis = redis
        self.repo = AuthRepository(db)

    def _result(self, user: UserAccount, session: AuthSession, refresh: SecretStr) -> LoginResult:
        return LoginResult(
            TokenResponse(
                access_token=issue_access_token(user.id, session.id, self.settings),
                expires_in=self.settings.jwt_access_token_ttl_minutes * 60,
                user=AccountView.model_validate(user),
            ),
            refresh,
            session.expires_at,
        )

    async def login(self, email: str, password: str, client_ip: str) -> LoginResult:
        email = normalize_email(email)
        if self.redis is None:
            raise AuthError(
                "AUTH_UNAVAILABLE", "Authentication is temporarily unavailable.", status_code=503
            )
        await LoginThrottle(self.redis, self.settings).check(email, client_ip)
        async with self.db.begin():
            user = await self.repo.user_by_email(email, lock=True)
            valid, updated = await verify_password(password, user.password_hash if user else None)
            if not valid or user is None or user.status != AccountStatus.ACTIVE:
                logger.info("AUTH_LOGIN_FAILED")
                raise invalid_credentials()
            if updated:
                user.password_hash = updated
            now = utc_now()
            session_id = uuid4()
            refresh, digest = new_opaque_token(session_id)
            session = AuthSession(
                id=session_id,
                user_id=user.id,
                refresh_token_hash=digest,
                created_at=now,
                last_used_at=now,
                expires_at=now + timedelta(days=self.settings.refresh_token_ttl_days),
            )
            self.db.add(session)
            user.last_login_at = now
            await self.db.flush()
            result = self._result(user, session, refresh)
        logger.info("AUTH_LOGIN_SUCCEEDED")
        return result

    def _check_active(self, user: UserAccount | None, session: AuthSession | None) -> None:
        if user is None or user.status != AccountStatus.ACTIVE:
            raise AuthError("AUTH_ACCOUNT_INACTIVE", "Authentication is no longer valid.")
        if session is None or session.user_id != user.id:
            raise AuthError("AUTH_TOKEN_INVALID", "Invalid authentication session.")
        if session.revoked_at is not None:
            raise AuthError("AUTH_SESSION_REVOKED", "Authentication session has been revoked.")
        if session.expires_at <= utc_now():
            raise AuthError("AUTH_TOKEN_EXPIRED", "Authentication session has expired.")

    async def authenticate(self, token: str) -> Principal:
        claims = decode_access_token(token, self.settings)
        async with self.db.begin():
            user = await self.repo.user_by_id(claims.user_id)
            session = await self.repo.auth_session(claims.session_id)
            self._check_active(user, session)
            return Principal(AccountView.model_validate(user), session.id)

    async def lock_principal(self, principal: Principal) -> tuple[UserAccount, AuthSession]:
        # All mutations lock account first, then session/token: a consistent global lock order.
        user = await self.repo.user_by_id(principal.user.id, lock=True)
        session = await self.repo.auth_session(principal.session_id, lock=True)
        self._check_active(user, session)
        return user, session

    async def refresh(self, token: str) -> LoginResult:
        parsed = parse_opaque_token(token)
        if parsed is None:
            raise AuthError("AUTH_TOKEN_INVALID", "Invalid refresh session.")
        session_id, secret = parsed
        replayed = False
        async with self.db.begin():
            user_id = await self.repo.session_user_id(session_id)
            if user_id is None:
                raise AuthError("AUTH_TOKEN_INVALID", "Invalid refresh session.")
            user = await self.repo.user_by_id(user_id, lock=True)
            session = await self.repo.auth_session(session_id, lock=True)
            self._check_active(user, session)
            now = utc_now()
            if not matches_secret(secret, session.refresh_token_hash):
                session.revoked_at = now
                session.revoke_reason = "refresh_replay"
                replayed = True
            else:
                replacement, digest = new_opaque_token(session_id)
                session.refresh_token_hash = digest
                session.last_used_at = now
                result = self._result(user, session, replacement)
        # Revoke commits before rejecting replay. Raising inside begin() would undo revocation.
        if replayed:
            logger.warning("AUTH_SESSION_REVOKED")
            raise AuthError("AUTH_TOKEN_INVALID", "Invalid refresh session.")
        logger.info("AUTH_SESSION_REFRESHED")
        return result

    async def logout(self, principal: Principal, *, all_sessions: bool = False) -> None:
        async with self.db.begin():
            user, session = await self.lock_principal(principal)
            now = utc_now()
            if all_sessions:
                await self.repo.revoke_sessions(user.id, now, "logout_all")
            else:
                session.revoked_at = now
                session.revoke_reason = "logout"
        logger.info("AUTH_LOGOUT_ALL" if all_sessions else "AUTH_SESSION_REVOKED")

    async def change_password(self, principal: Principal, current: str, new: str) -> None:
        async with self.db.begin():
            user, _ = await self.lock_principal(principal)
            valid, _ = await verify_password(current, user.password_hash)
            if not valid:
                raise invalid_credentials()
            validate_password(new)
            if current == new:
                raise AuthError(
                    "AUTH_PASSWORD_INVALID", "Choose a different password.", status_code=400
                )
            user.password_hash = await hash_password(new)
            user.password_changed_at = utc_now()
            await self.repo.revoke_sessions(user.id, user.password_changed_at, "password_changed")
            await self.audit.record_event(
                EventCode.PASSWORD_CHANGED,
                actor_user_id=user.id,
                resource_type="user_account",
                resource_id=user.id,
                details={"sessions_revoked": True},
            )
        logger.info("AUTH_PASSWORD_CHANGED")

    async def _issue_activation(self, user: UserAccount) -> SecretStr:
        if user.status != AccountStatus.PENDING:
            raise invalid_activation()
        now = utc_now()
        await self.repo.consume_tokens(user.id, now)
        identifier = uuid4()
        token, digest = new_opaque_token(identifier)
        self.db.add(
            OneTimeToken(
                id=identifier,
                user_id=user.id,
                purpose=TokenPurpose.ACCOUNT_ACTIVATION,
                token_hash=digest,
                created_at=now,
                expires_at=now + timedelta(hours=self.settings.activation_token_ttl_hours),
            )
        )
        return token

    async def issue_activation(self, user_id: UUID) -> SecretStr:
        """Internal only; future authorized onboarding may reissue (invalidating earlier tokens)."""
        async with self.db.begin():
            user = await self.repo.user_by_id(user_id, lock=True)
            if user is None:
                raise invalid_activation()
            return await self._issue_activation(user)

    async def create_pending_account(self, email: str) -> tuple[AccountView, SecretStr]:
        """Internal Stage 3 onboarding entry point. Never exposed as anonymous signup."""
        email = normalize_email(email)
        try:
            async with self.db.begin():
                user = UserAccount(id=uuid4(), email=email, status=AccountStatus.PENDING)
                self.db.add(user)
                await self.db.flush()
                token = await self._issue_activation(user)
                result = AccountView.model_validate(user), token
        except IntegrityError:
            raise AuthError(
                "AUTH_ACCOUNT_EXISTS", "An account with this email already exists.", status_code=409
            ) from None
        return result

    async def activate(self, token: str, password: str) -> None:
        parsed = parse_opaque_token(token)
        if parsed is None:
            raise invalid_activation()
        token_id, secret = parsed
        async with self.db.begin():
            user_id = await self.repo.token_user_id(token_id)
            if user_id is None:
                raise invalid_activation()
            user = await self.repo.user_by_id(user_id, lock=True)
            record = await self.repo.one_time_token(token_id)
            now = utc_now()
            if (
                user is None
                or user.status != AccountStatus.PENDING
                or record is None
                or record.purpose != TokenPurpose.ACCOUNT_ACTIVATION
                or record.consumed_at is not None
                or record.expires_at <= now
                or not matches_secret(secret, record.token_hash)
            ):
                raise invalid_activation()
            user.password_hash = await hash_password(password)
            user.status = AccountStatus.ACTIVE
            user.activated_at = now
            user.password_changed_at = now
            await self.repo.consume_tokens(user.id, now)
            await self.audit.record_event(
                EventCode.ACCOUNT_ACTIVATED,
                actor_user_id=user.id,
                resource_type="user_account",
                resource_id=user.id,
                details={},
            )
        logger.info("AUTH_ACCOUNT_ACTIVATED")

    async def bootstrap(self, email: str, password: str) -> AccountView:
        """Local CLI only, one-time empty-database bootstrap; never grants roles."""
        email = normalize_email(email)
        validate_password(password)
        async with self.db.begin():
            await self.repo.bootstrap_lock()
            if await self.repo.account_count():
                raise AuthError(
                    "AUTH_BOOTSTRAP_UNAVAILABLE",
                    "Bootstrap requires an empty account table.",
                    status_code=409,
                )
            now = utc_now()
            user = UserAccount(
                id=uuid4(),
                email=email,
                password_hash=await hash_password(password),
                status=AccountStatus.ACTIVE,
                activated_at=now,
                password_changed_at=now,
            )
            self.db.add(user)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.ACCOUNT_ACTIVATED,
                actor_user_id=None,
                resource_type="user_account",
                resource_id=user.id,
                details={"operation": "authentication_bootstrap"},
                context=AuditContext(Source.SCRIPT),
            )
            result = AccountView.model_validate(user)
        logger.info("AUTH_ACCOUNT_ACTIVATED")
        return result
