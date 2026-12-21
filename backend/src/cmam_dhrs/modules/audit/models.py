from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from cmam_dhrs.db.base import Base
from cmam_dhrs.db.mixins import UUIDPrimaryKeyMixin


class AuditEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(
            "category IN ("
            "'authentication','staff','access','location','reference_data','system','cmam','sfp',"
            "'otp','clinical_rules')",
            name="category_valid",
        ),
        CheckConstraint("outcome IN ('success','failure','denied')", name="outcome_valid"),
        CheckConstraint("source IN ('api','script','worker','system')", name="source_valid"),
        CheckConstraint(
            "event_code ~ '^[A-Z][A-Z0-9_]*[.][A-Z][A-Z0-9_]*$'", name="event_code_valid"
        ),
        CheckConstraint("jsonb_typeof(details) = 'object'", name="details_object"),
        CheckConstraint("(resource_type IS NULL) = (resource_id IS NULL)", name="resource_pair"),
        Index("ix_audit_events_time", "occurred_at", "id"),
        Index("ix_audit_events_event_time", "event_code", "occurred_at"),
        Index("ix_audit_events_category_time", "category", "occurred_at"),
        Index("ix_audit_events_actor_time", "actor_user_id", "occurred_at"),
        Index("ix_audit_events_resource", "resource_type", "resource_id"),
        Index("ix_audit_events_location_time", "location_id", "occurred_at"),
        Index("ix_audit_events_request", "request_id"),
    )
    event_code: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(16), default="success", server_default="success")
    actor_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    resource_type: Mapped[str | None] = mapped_column(String(100))
    resource_id: Mapped[UUID | None] = mapped_column()
    location_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT")
    )
    request_id: Mapped[UUID | None] = mapped_column()
    source: Mapped[str] = mapped_column(String(16))
    details: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
