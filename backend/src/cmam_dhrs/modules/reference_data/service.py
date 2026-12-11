from sqlalchemy import select

from cmam_dhrs.modules.access.service import AccessService, access_error
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue
from cmam_dhrs.modules.reference_data.repository import ReferenceRepository
from cmam_dhrs.modules.reference_data.schemas import SetView, ValueView

MANAGE = "reference_data.manage"


class ReferenceService:
    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.repo = ReferenceRepository(db)
        self.audit = AuditService(db)

    async def get_set(self, code):
        item = await self.repo.set_by_code(code)
        if item is None:
            raise access_error("REFERENCE_SET_NOT_FOUND", "Reference set not found.", 404)
        return item

    async def get_value(self, value_id):
        value = await self.db.get(ReferenceValue, value_id)
        if value is None:
            raise access_error("REFERENCE_VALUE_NOT_FOUND", "Reference value not found.", 404)
        parent = await self.db.get(ReferenceSet, value.reference_set_id)
        return value, parent

    def editable(self, parent):
        if parent.is_system:
            raise access_error(
                "REFERENCE_SYSTEM_SET_PROTECTED",
                "System reference sets and values are code-controlled.",
            )

    def active_parent(self, parent):
        if not parent.is_active:
            raise access_error("REFERENCE_SET_INACTIVE", "The reference set must be active.")

    async def readable(self, actor, parent):
        if not parent.is_active and MANAGE not in await self.access.repo.effective_permissions(
            actor.user.id
        ):
            raise access_error("REFERENCE_SET_NOT_FOUND", "Reference set not found.", 404)

    async def audit_change(self, code, actor, parent, value=None, changes=None):
        details = {"set_code": parent.code}
        if value is not None:
            details["value_code"] = value.code
        if changes is not None:
            details["changed_fields"] = sorted(changes)
        await self.audit.record_event(
            code,
            actor_user_id=actor.user.id,
            resource_type="reference_value" if value is not None else "reference_set",
            resource_id=value.id if value is not None else parent.id,
            details=details,
        )

    async def sets(self, actor, pagination, include_inactive=False):
        async with self.db.begin():
            query = select(ReferenceSet)
            if include_inactive:
                await self.access.require(actor.user.id, MANAGE)
            else:
                query = query.where(ReferenceSet.is_active.is_(True))
            return await self.access.repo.page(
                query.order_by(ReferenceSet.code), pagination, SetView
            )

    async def detail(self, actor, code):
        async with self.db.begin():
            parent = await self.get_set(code)
            await self.readable(actor, parent)
            return SetView.model_validate(parent)

    async def values(self, actor, code, pagination, include_inactive=False):
        async with self.db.begin():
            if include_inactive:
                await self.access.require(actor.user.id, MANAGE)
            parent = await self.get_set(code)
            await self.readable(actor, parent)
            query = select(ReferenceValue).where(ReferenceValue.reference_set_id == parent.id)
            if not include_inactive:
                query = query.where(ReferenceValue.is_active.is_(True))
            return await self.access.repo.page(
                query.order_by(
                    ReferenceValue.sort_order,
                    ReferenceValue.label,
                    ReferenceValue.code,
                    ReferenceValue.id,
                ),
                pagination,
                ValueView,
            )

    async def create_set(self, actor, body):
        async with self.access.administration(actor, MANAGE):
            if await self.repo.set_by_code(body.code):
                raise access_error("REFERENCE_SET_EXISTS", "Reference set code already exists.")
            parent = ReferenceSet(**body.model_dump(), is_system=False)
            self.db.add(parent)
            await self.db.flush()
            await self.audit_change(EventCode.SET_CREATED, actor, parent)
            return SetView.model_validate(parent)

    async def update_set(self, actor, code, body):
        async with self.access.administration(actor, MANAGE):
            parent = await self.get_set(code)
            self.editable(parent)
            changes = body.model_dump(exclude_unset=True)
            for key, value in changes.items():
                setattr(parent, key, value)
            await self.db.flush()
            await self.audit_change(EventCode.SET_UPDATED, actor, parent, changes=changes)
            return SetView.model_validate(parent)

    async def set_active(self, actor, code, active):
        async with self.access.administration(actor, MANAGE):
            parent = await self.get_set(code)
            self.editable(parent)
            parent.is_active = active
            await self.db.flush()
            await self.audit_change(
                EventCode.SET_REACTIVATED if active else EventCode.SET_DEACTIVATED, actor, parent
            )
            return SetView.model_validate(parent)

    async def create_value(self, actor, code, body):
        async with self.access.administration(actor, MANAGE):
            parent = await self.get_set(code)
            self.editable(parent)
            self.active_parent(parent)
            if await self.repo.value_by_code(parent.id, body.code):
                raise access_error(
                    "REFERENCE_VALUE_EXISTS", "Reference value code already exists in this set."
                )
            value = ReferenceValue(reference_set_id=parent.id, **body.model_dump())
            self.db.add(value)
            await self.db.flush()
            await self.audit_change(EventCode.VALUE_CREATED, actor, parent, value)
            return ValueView.model_validate(value)

    async def update_value(self, actor, value_id, body):
        async with self.access.administration(actor, MANAGE):
            value, parent = await self.get_value(value_id)
            self.editable(parent)
            changes = body.model_dump(exclude_unset=True)
            start, end = (
                changes.get("valid_from", value.valid_from),
                changes.get("valid_to", value.valid_to),
            )
            if start and end and end < start:
                raise access_error(
                    "REFERENCE_DATES_INVALID", "valid_to must be on or after valid_from.", 400
                )
            for key, item in changes.items():
                setattr(value, key, item)
            await self.db.flush()
            await self.audit_change(EventCode.VALUE_UPDATED, actor, parent, value, changes)
            return ValueView.model_validate(value)

    async def value_active(self, actor, value_id, active):
        async with self.access.administration(actor, MANAGE):
            value, parent = await self.get_value(value_id)
            self.editable(parent)
            if active:
                self.active_parent(parent)
            value.is_active = active
            await self.db.flush()
            await self.audit_change(
                EventCode.VALUE_REACTIVATED if active else EventCode.VALUE_DEACTIVATED,
                actor,
                parent,
                value,
            )
            return ValueView.model_validate(value)
