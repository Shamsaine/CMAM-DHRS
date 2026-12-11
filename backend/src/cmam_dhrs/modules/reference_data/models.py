from datetime import date
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from cmam_dhrs.db.base import Base
from cmam_dhrs.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ReferenceSet(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "reference_sets"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint("code ~ '^[a-z][a-z0-9_]{0,99}$'", name="code_valid"),
        CheckConstraint("length(btrim(name)) > 0", name="name_nonblank"),
        Index("ix_reference_sets_active_code", "is_active", "code"),
    )
    code: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(String(1000))
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class ReferenceValue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "reference_values"
    __table_args__ = (
        UniqueConstraint("reference_set_id", "code"),
        CheckConstraint("code ~ '^[a-z][a-z0-9_]{0,99}$'", name="code_valid"),
        CheckConstraint("length(btrim(label)) > 0", name="label_nonblank"),
        CheckConstraint("sort_order >= 0", name="sort_order_valid"),
        CheckConstraint(
            "valid_from IS NULL OR valid_to IS NULL OR valid_to >= valid_from", name="dates_ordered"
        ),
        Index(
            "ix_reference_values_set_active_order", "reference_set_id", "is_active", "sort_order"
        ),
    )
    reference_set_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_sets.id", ondelete="RESTRICT")
    )
    code: Mapped[str] = mapped_column(String(100))
    label: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(String(1000))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
