from sqlalchemy import select

from cmam_dhrs.modules.audit.models import AuditEvent
from cmam_dhrs.modules.audit.schemas import AuditFilters


def event_query(predicate, filters: AuditFilters):
    query = select(AuditEvent).where(predicate)
    for name, value in filters.model_dump(exclude_none=True).items():
        if name == "occurred_from":
            query = query.where(AuditEvent.occurred_at >= value)
        elif name == "occurred_to":
            query = query.where(AuditEvent.occurred_at <= value)
        else:
            query = query.where(getattr(AuditEvent, name) == value)
    return query.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
