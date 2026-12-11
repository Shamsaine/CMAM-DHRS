from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.core.config import Settings
from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.modules.access.service import AccessService, access_event
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.auth.models import AccountStatus, UserAccount
from cmam_dhrs.modules.auth.repository import AuthRepository
from cmam_dhrs.modules.staff.models import StaffProfile
from cmam_dhrs.modules.staff.repository import StaffRepository, staff_view
from cmam_dhrs.shared.datetime import utc_now


def staff_error(code, message, status=409):
    return ApplicationError(code, message, status_code=status)


def conflict(exc: IntegrityError):
    constraint = getattr(getattr(exc.orig, "__cause__", None), "constraint_name", None)
    if constraint == "uq_user_accounts_email":
        return staff_error("STAFF_EMAIL_EXISTS", "An account with this email already exists.")
    if constraint == "uq_staff_profiles_staff_identifier":
        return staff_error("STAFF_IDENTIFIER_EXISTS", "Staff identifier already exists.")
    return staff_error("STAFF_CONFLICT", "The staff change conflicts with an existing record.")


class StaffService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.audit = AuditService(db)
        self.access = AccessService(db, settings)
        self.repo = StaffRepository(db)
        self.auth = AuthRepository(db)

    async def _detail(self, staff_id):
        row = await self.repo.detail(staff_id)
        if row is None:
            raise staff_error("STAFF_NOT_FOUND", "Staff profile not found.", 404)
        return row

    async def detail(self, staff_id):
        async with self.db.begin():
            return staff_view(*(await self._detail(staff_id)))

    async def listing(self, pagination, **filters):
        async with self.db.begin():
            return await self.repo.listing(pagination, **filters)

    async def create(self, actor, body):
        try:
            async with self.access.administration(actor, "staff.create"):
                if await self.auth.user_by_email(body.email):
                    raise staff_error(
                        "STAFF_EMAIL_EXISTS", "An account with this email already exists."
                    )
                if body.staff_identifier and await self.repo.identifier_exists(
                    body.staff_identifier
                ):
                    raise staff_error("STAFF_IDENTIFIER_EXISTS", "Staff identifier already exists.")
                user = UserAccount(email=body.email, status=AccountStatus.PENDING)
                self.db.add(user)
                await self.db.flush()
                staff = StaffProfile(user_account_id=user.id, **body.model_dump(exclude={"email"}))
                self.db.add(staff)
                await self.db.flush()
                await self.audit.record_event(
                    EventCode.STAFF_CREATED,
                    actor_user_id=actor.user.id,
                    resource_type="staff",
                    resource_id=staff.id,
                    details={},
                )
                result = staff_view(staff, user)
        except IntegrityError as exc:
            raise conflict(exc) from None
        access_event("STAFF_CREATED", actor.user.id, staff.id)
        return result

    async def update(self, actor, staff_id, body):
        try:
            async with self.access.administration(actor, "staff.update"):
                staff, user = await self._detail(staff_id)
                changes = body.model_dump(exclude_unset=True)
                identifier = changes.get("staff_identifier")
                if identifier and await self.repo.identifier_exists(identifier, excluding=staff_id):
                    raise staff_error("STAFF_IDENTIFIER_EXISTS", "Staff identifier already exists.")
                for key, value in changes.items():
                    setattr(staff, key, value)
                await self.db.flush()
                await self.audit.record_event(
                    EventCode.STAFF_UPDATED,
                    actor_user_id=actor.user.id,
                    resource_type="staff",
                    resource_id=staff.id,
                    details={"changed_fields": sorted(changes)},
                )
                result = staff_view(staff, user)
        except IntegrityError as exc:
            raise conflict(exc) from None
        access_event("STAFF_UPDATED", actor.user.id, staff_id)
        return result

    async def disable(self, actor, staff_id):
        async with self.access.administration(actor, "staff.deactivate"):
            staff, user = await self._detail(staff_id)
            user = await self.auth.user_by_id(user.id, lock=True)
            if user.status == AccountStatus.DISABLED:
                raise staff_error("STAFF_ACCOUNT_ALREADY_DISABLED", "Account is already disabled.")
            await self.access.protect_last_admin(user.id)
            user.status = AccountStatus.DISABLED
            now = utc_now()
            # Reuse the Stage 2 revocation/token primitives with its account-first lock order.
            await self.auth.revoke_sessions(user.id, now, "account_disabled")
            await self.auth.consume_tokens(user.id, now)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.STAFF_ACCOUNT_DISABLED,
                actor_user_id=actor.user.id,
                resource_type="staff",
                resource_id=staff.id,
                details={},
            )
            result = staff_view(staff, user)
        access_event("STAFF_ACCOUNT_DISABLED", actor.user.id, staff_id)
        return result

    async def reactivate(self, actor, staff_id):
        async with self.access.administration(actor, "staff.deactivate"):
            staff, user = await self._detail(staff_id)
            user = await self.auth.user_by_id(user.id, lock=True)
            if user.status != AccountStatus.DISABLED:
                raise staff_error(
                    "STAFF_ACCOUNT_NOT_DISABLED", "Only disabled accounts can be reactivated."
                )
            user.status = (
                AccountStatus.ACTIVE
                if user.password_hash and user.activated_at
                else AccountStatus.PENDING
            )
            await self.db.flush()
            await self.audit.record_event(
                EventCode.STAFF_ACCOUNT_REACTIVATED,
                actor_user_id=actor.user.id,
                resource_type="staff",
                resource_id=staff.id,
                details={},
            )
            result = staff_view(staff, user)
        access_event("STAFF_ACCOUNT_REACTIVATED", actor.user.id, staff_id)
        return result
