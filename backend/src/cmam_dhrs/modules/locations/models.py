from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from cmam_dhrs.db.base import Base
from cmam_dhrs.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Location(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (
        CheckConstraint("type IN ('state','lga','ward','community','facility')", name="type_valid"),
        CheckConstraint("length(btrim(name)) > 0", name="name_nonblank"),
        CheckConstraint("parent_id IS NULL OR parent_id != id", name="not_self_parent"),
        CheckConstraint("(type = 'state') = (parent_id IS NULL)", name="root_valid"),
        CheckConstraint(
            "code IS NULL OR (length(code) > 0 AND code = upper(btrim(code)))",
            name="code_normalized",
        ),
        UniqueConstraint("type", "code"),
        Index(
            "uq_locations_root_name",
            "type",
            text("lower(btrim(name))"),
            unique=True,
            postgresql_where=text("parent_id IS NULL"),
        ),
        Index(
            "uq_locations_sibling_name",
            "parent_id",
            "type",
            text("lower(btrim(name))"),
            unique=True,
            postgresql_where=text("parent_id IS NOT NULL"),
        ),
        Index("ix_locations_parent_type_active", "parent_id", "type", "is_active"),
        Index("ix_locations_type_active", "type", "is_active"),
    )

    type: Mapped[str] = mapped_column(String(16))
    code: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(150))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="RESTRICT"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
