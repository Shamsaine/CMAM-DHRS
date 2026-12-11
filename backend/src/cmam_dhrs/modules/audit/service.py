from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.core.logging import request_id_context
from cmam_dhrs.modules.audit.events import CATEGORIES, EventCode, Outcome, Source
from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.sanitizer import sanitize_details


@dataclass(frozen=True)
class AuditContext:
    source: Source = Source.SYSTEM
    request_id: UUID | None = None

    @classmethod
    def current(cls):
        request_id = request_id_context.get()
        return cls(Source.API, UUID(request_id)) if request_id else cls()


class AuditService:
    """Internal append-only writer. No HTTP dependency, transaction ownership or commit."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def record_event(
        self,
        event_code: EventCode,
        *,
        actor_user_id: UUID | None = None,
        resource_type: str | None = None,
        resource_id: UUID | None = None,
        location_id: UUID | None = None,
        details: dict | None = None,
        context: AuditContext | None = None,
        outcome: Outcome = Outcome.SUCCESS,
    ):
        if not self.db.in_transaction():
            raise RuntimeError("Audit recording requires a caller-owned transaction.")
        code = EventCode(event_code)
        context = context or AuditContext.current()
        if (resource_type is None) != (resource_id is None):
            raise ValueError("Audit resource type and ID must be provided together.")
        event = AuditEvent(
            event_code=code.value,
            category=CATEGORIES[code.value.split(".")[0]],
            outcome=Outcome(outcome),
            actor_user_id=actor_user_id,
            resource_type=resource_type,
            resource_id=resource_id,
            location_id=location_id,
            request_id=context.request_id,
            source=Source(context.source),
            details=sanitize_details(details if details is not None else {}),
        )
        self.db.add(event)
        await self.db.flush()
        return event
