from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from cmam_dhrs.db.base import Base
from cmam_dhrs.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.reference_data.models import ReferenceValue


class IdentityNames:
    first_name: Mapped[str] = mapped_column(String(100))
    middle_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    first_name_normalized: Mapped[str] = mapped_column(String(600))
    middle_name_normalized: Mapped[str | None] = mapped_column(String(600))
    last_name_normalized: Mapped[str] = mapped_column(String(600))


class Patient(UUIDPrimaryKeyMixin, TimestampMixin, IdentityNames, Base):
    __tablename__ = "patients"
    __table_args__ = (
        CheckConstraint("length(btrim(first_name)) > 0", name="first_name_nonblank"),
        CheckConstraint("length(btrim(last_name)) > 0", name="last_name_nonblank"),
        CheckConstraint(
            "date_of_birth IS NULL OR date_of_birth <= "
            "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date",
            name="dob_not_future",
        ),
        Index("ix_patients_registration", "registration_location_id"),
        Index("ix_patients_first_name", "first_name_normalized"),
        Index("ix_patients_last_name", "last_name_normalized"),
        Index("ix_patients_dob", "date_of_birth"),
        Index("ix_patients_sex", "sex_reference_value_id"),
        Index("ix_patients_created", "created_at", "id"),
    )
    sex_reference_value_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    registration_location_id: Mapped[UUID] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT")
    )
    registered_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    sex: Mapped[ReferenceValue | None] = relationship(lazy="raise")
    registration_location: Mapped[Location] = relationship(lazy="raise")


class Caregiver(UUIDPrimaryKeyMixin, TimestampMixin, IdentityNames, Base):
    __tablename__ = "caregivers"
    __table_args__ = (
        CheckConstraint("length(btrim(first_name)) > 0", name="first_name_nonblank"),
        CheckConstraint("length(btrim(last_name)) > 0", name="last_name_nonblank"),
        Index("ix_caregivers_first_name", "first_name_normalized"),
        Index("ix_caregivers_last_name", "last_name_normalized"),
        Index("ix_caregivers_phone", "phone_normalized"),
    )
    phone_number: Mapped[str | None] = mapped_column(String(40))
    phone_normalized: Mapped[str | None] = mapped_column(String(40))


class PatientCaregiver(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "patient_caregivers"
    __table_args__ = (
        CheckConstraint(
            "(ended_at IS NULL AND ended_by_user_id IS NULL AND end_reason IS NULL) OR "
            "(ended_at IS NOT NULL AND ended_by_user_id IS NOT NULL "
            "AND end_reason IS NOT NULL AND length(btrim(end_reason)) > 0)",
            name="end_consistent",
        ),
        CheckConstraint("ended_at IS NULL OR ended_at >= linked_at", name="end_ordered"),
        Index(
            "uq_patient_caregivers_active_pair",
            "patient_id",
            "caregiver_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index(
            "uq_patient_caregivers_active_primary",
            "patient_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL AND is_primary_contact"),
        ),
        Index("ix_patient_caregivers_patient_history", "patient_id", "linked_at", "id"),
        Index("ix_patient_caregivers_caregiver_active", "caregiver_id", "ended_at"),
    )
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    caregiver_id: Mapped[UUID] = mapped_column(ForeignKey("caregivers.id", ondelete="RESTRICT"))
    is_primary_contact: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    linked_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    end_reason: Mapped[str | None] = mapped_column(String(500))
    caregiver: Mapped[Caregiver] = relationship(lazy="raise")
