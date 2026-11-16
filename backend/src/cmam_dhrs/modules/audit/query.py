from sqlalchemy import select

from cmam_dhrs.modules.access.service import AccessService, access_error
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.repository import event_query
from cmam_dhrs.modules.audit.schemas import AuditView


class AuditQueryService:
    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)

    async def listing(self, actor, pagination, filters):
        async with self.db.begin():
            predicate = await self.access.scope_filter(
                actor.user.id, "audit.read", AuditEvent.location_id
            )
            return await self.access.repo.page(
                event_query(predicate, filters), pagination, AuditView
            )

    async def detail(self, actor, event_id):
        async with self.db.begin():
            predicate = await self.access.scope_filter(
                actor.user.id, "audit.read", AuditEvent.location_id
            )
            event = await self.db.scalar(
                select(AuditEvent).where(predicate, AuditEvent.id == event_id)
            )
            if event is None:
                raise access_error("AUDIT_EVENT_NOT_FOUND", "Audit event not found.", 404)
            return AuditView.model_validate(event)
