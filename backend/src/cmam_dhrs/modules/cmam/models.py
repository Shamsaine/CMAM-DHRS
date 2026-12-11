from datetime import date
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from cmam_dhrs.db.base import Base
from cmam_dhrs.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from cmam_dhrs.modules.locations.models import Location


class ProgrammeComponent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "programme_components"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint("code ~ '^[a-z][a-z0-9_]{0,99}$'", name="code_valid"),
        CheckConstraint("length(btrim(name)) > 0", name="name_nonblank"),
        Index("ix_programme_components_active_code", "is_active", "code"),
    )

    code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    is_system: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class CmamEpisode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cmam_episodes"
    __table_args__ = (
        CheckConstraint(
            "(closed_on IS NULL) = (closed_by_user_id IS NULL)", name="close_actor_consistent"
        ),
        CheckConstraint("closed_on IS NULL OR closed_on >= opened_on", name="closed_date_ordered"),
        Index(
            "uq_cmam_episodes_patient_open",
            "patient_id",
            unique=True,
            postgresql_where=text("closed_on IS NULL"),
        ),
        Index("ix_cmam_episodes_patient_opened", "patient_id", "opened_on", "id"),
        Index("ix_cmam_episodes_location_opened", "opened_location_id", "opened_on"),
    )

    patient_id: Mapped[UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False
    )
    opened_on: Mapped[date] = mapped_column(Date, nullable=False)
    opened_location_id: Mapped[UUID] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False
    )
    opened_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    closed_on: Mapped[date | None] = mapped_column(Date)
    closed_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    opened_location: Mapped[Location] = relationship(lazy="raise")

    @property
    def status(self):
        return "closed" if self.closed_on is not None else "open"


class ComponentEnrollment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "component_enrollments"
    __table_args__ = (
        CheckConstraint(
            "(ended_on IS NULL) = (ended_by_user_id IS NULL)", name="end_actor_consistent"
        ),
        CheckConstraint("ended_on IS NULL OR ended_on >= enrolled_on", name="end_date_ordered"),
        Index(
            "uq_component_enrollments_episode_component_active",
            "episode_id",
            "component_id",
            unique=True,
            postgresql_where=text("ended_on IS NULL"),
        ),
        Index("ix_component_enrollments_episode_history", "episode_id", "enrolled_on", "id"),
        Index("ix_component_enrollments_component_active", "component_id", "ended_on"),
        Index("ix_component_enrollments_location_active", "service_location_id", "ended_on"),
    )

    episode_id: Mapped[UUID] = mapped_column(
        ForeignKey("cmam_episodes.id", ondelete="RESTRICT"), nullable=False
    )
    component_id: Mapped[UUID] = mapped_column(
        ForeignKey("programme_components.id", ondelete="RESTRICT"), nullable=False
    )
    service_location_id: Mapped[UUID] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False
    )
    enrolled_on: Mapped[date] = mapped_column(Date, nullable=False)
    enrolled_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    ended_on: Mapped[date | None] = mapped_column(Date)
    ended_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
