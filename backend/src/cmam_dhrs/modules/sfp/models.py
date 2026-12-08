from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from cmam_dhrs.db.base import Base
from cmam_dhrs.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from cmam_dhrs.modules.patients.models import PatientCaregiver
from cmam_dhrs.modules.reference_data.models import ReferenceValue


class SfpAdmission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """SFP admission details owned by one generic CMAM ComponentEnrollment."""

    __tablename__ = "sfp_admissions"
    __table_args__ = (
        UniqueConstraint("component_enrollment_id"),
        CheckConstraint(
            "sfp_registration_number IS NULL OR length(btrim(sfp_registration_number)) > 0",
            name="registration_number_nonblank",
        ),
        CheckConstraint("weight_kg IS NULL OR weight_kg >= 0", name="weight_nonnegative"),
        CheckConstraint("height_cm IS NULL OR height_cm >= 0", name="height_nonnegative"),
        CheckConstraint("muac_mm IS NULL OR muac_mm >= 0", name="muac_nonnegative"),
        CheckConstraint(
            "(wfh_value IS NULL) = (wfh_reference_standard IS NULL)",
            name="wfh_standard_consistent",
        ),
        CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard IN "
            "('who_z_score','nchs_percent_median')",
            name="wfh_standard_valid",
        ),
        CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard != "
            "'nchs_percent_median' OR wfh_value >= 0",
            name="wfh_nchs_nonnegative",
        ),
        Index("ix_sfp_admissions_entry_category", "entry_category_id"),
        Index("ix_sfp_admissions_caregiver", "caregiver_relationship_id"),
        Index(
            "ix_sfp_admissions_registration_number",
            "sfp_registration_number",
            postgresql_where=text("sfp_registration_number IS NOT NULL"),
        ),
    )

    component_enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("component_enrollments.id", ondelete="RESTRICT"), nullable=False
    )
    sfp_registration_number: Mapped[str | None] = mapped_column(String(100))
    entry_category_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT"), nullable=False
    )
    # Retain the written value without inferring DOB or imposing an unvalidated unit/precision.
    age_at_admission: Mapped[str | None] = mapped_column(Text)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    muac_mm: Mapped[int | None]
    wfh_value: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    wfh_reference_standard: Mapped[str | None] = mapped_column(String(32))
    community: Mapped[str | None] = mapped_column(String(200))
    community_leader_name: Mapped[str | None] = mapped_column(String(200))
    caregiver_relationship_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("patient_caregivers.id", ondelete="RESTRICT")
    )

    entry_category: Mapped[ReferenceValue] = relationship(lazy="raise")
    caregiver_relationship: Mapped[PatientCaregiver | None] = relationship(lazy="raise")
    follow_up_visits: Mapped[list[SfpFollowUpVisit]] = relationship(
        back_populates="admission", lazy="raise"
    )
    exit_record: Mapped[SfpExitRecord | None] = relationship(
        back_populates="admission", uselist=False, lazy="raise"
    )


class SfpFollowUpVisit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Historical anthropometric observations recorded at one SFP follow-up visit."""

    __tablename__ = "sfp_follow_up_visits"
    __table_args__ = (
        CheckConstraint(
            "weight_kg IS NULL OR (weight_kg >= 0 AND weight_kg != 'NaN'::numeric "
            "AND weight_kg < 'Infinity'::numeric)",
            name="weight_valid",
        ),
        CheckConstraint(
            "height_cm IS NULL OR (height_cm >= 0 AND height_cm != 'NaN'::numeric "
            "AND height_cm < 'Infinity'::numeric)",
            name="height_valid",
        ),
        CheckConstraint("muac_mm IS NULL OR muac_mm >= 0", name="muac_nonnegative"),
        CheckConstraint(
            "wfh_value IS NULL OR (wfh_value != 'NaN'::numeric "
            "AND wfh_value < 'Infinity'::numeric AND wfh_value > '-Infinity'::numeric)",
            name="wfh_finite",
        ),
        CheckConstraint(
            "(wfh_value IS NULL) = (wfh_reference_standard IS NULL)",
            name="wfh_standard_consistent",
        ),
        CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard IN "
            "('who_z_score','nchs_percent_median')",
            name="wfh_standard_valid",
        ),
        CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard != "
            "'nchs_percent_median' OR wfh_value >= 0",
            name="wfh_nchs_nonnegative",
        ),
        CheckConstraint("remarks IS NULL OR length(btrim(remarks)) > 0", name="remarks_nonblank"),
        Index(
            "ix_sfp_follow_up_visits_admission_date",
            "sfp_admission_id",
            "visit_date",
            "created_at",
            "id",
        ),
    )

    sfp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("sfp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    visit_date: Mapped[date] = mapped_column(nullable=False)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    muac_mm: Mapped[int | None]
    wfh_value: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    wfh_reference_standard: Mapped[str | None] = mapped_column(String(32))
    remarks: Mapped[str | None] = mapped_column(String(2000))

    admission: Mapped[SfpAdmission] = relationship(back_populates="follow_up_visits", lazy="raise")


class SfpInterventionRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Source-form intervention recorded as given during one SFP admission."""

    __tablename__ = "sfp_intervention_records"
    __table_args__ = (
        CheckConstraint(
            "other_description IS NULL OR length(btrim(other_description)) > 0",
            name="other_description_nonblank",
        ),
        Index(
            "ix_sfp_intervention_records_admission_date",
            "sfp_admission_id",
            "occurred_on",
            "created_at",
            "id",
        ),
    )

    sfp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("sfp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    intervention_type_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT"), nullable=False
    )
    occurred_on: Mapped[date] = mapped_column(nullable=False)
    other_description: Mapped[str | None] = mapped_column(String(200))

    admission: Mapped[SfpAdmission] = relationship(lazy="raise")
    intervention_type: Mapped[ReferenceValue] = relationship(lazy="raise")


class SfpRationIssue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One beneficiary-level ration item issue; it has no inventory side effects."""

    __tablename__ = "sfp_ration_issues"
    __table_args__ = (
        CheckConstraint(
            "ration_type IS NOT NULL AND length(btrim(ration_type)) > 0",
            name="ration_type_nonblank",
        ),
        CheckConstraint(
            "quantity > 0 AND quantity != 'NaN'::numeric "
            "AND quantity < 'Infinity'::numeric AND quantity > '-Infinity'::numeric",
            name="quantity_valid",
        ),
        CheckConstraint(
            "quantity_unit IS NOT NULL AND length(btrim(quantity_unit)) > 0",
            name="quantity_unit_nonblank",
        ),
        Index(
            "ix_sfp_ration_issues_admission_date",
            "sfp_admission_id",
            "distribution_date",
            "created_at",
            "id",
        ),
    )

    sfp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("sfp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    distribution_date: Mapped[date] = mapped_column(nullable=False)
    ration_type: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    quantity_unit: Mapped[str] = mapped_column(String(50), nullable=False)

    admission: Mapped[SfpAdmission] = relationship(lazy="raise")


class SfpExitRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Source-form discharge values and exit category for one SFP admission."""

    __tablename__ = "sfp_exit_records"
    __table_args__ = (
        UniqueConstraint("sfp_admission_id"),
        CheckConstraint(
            "discharge_weight_kg IS NULL OR (discharge_weight_kg >= 0 "
            "AND discharge_weight_kg != 'NaN'::numeric "
            "AND discharge_weight_kg < 'Infinity'::numeric)",
            name="weight_valid",
        ),
        CheckConstraint(
            "discharge_height_cm IS NULL OR (discharge_height_cm >= 0 "
            "AND discharge_height_cm != 'NaN'::numeric "
            "AND discharge_height_cm < 'Infinity'::numeric)",
            name="height_valid",
        ),
        CheckConstraint(
            "discharge_muac_mm IS NULL OR discharge_muac_mm >= 0", name="muac_nonnegative"
        ),
        CheckConstraint(
            "discharge_wfh_value IS NULL OR (discharge_wfh_value != 'NaN'::numeric "
            "AND discharge_wfh_value < 'Infinity'::numeric "
            "AND discharge_wfh_value > '-Infinity'::numeric)",
            name="wfh_finite",
        ),
        CheckConstraint(
            "(discharge_wfh_value IS NULL) = (discharge_wfh_reference_standard IS NULL)",
            name="wfh_standard_consistent",
        ),
        CheckConstraint(
            "discharge_wfh_reference_standard IS NULL OR discharge_wfh_reference_standard IN "
            "('who_z_score','nchs_percent_median')",
            name="wfh_standard_valid",
        ),
        CheckConstraint(
            "discharge_wfh_reference_standard IS NULL OR "
            "discharge_wfh_reference_standard != 'nchs_percent_median' "
            "OR discharge_wfh_value >= 0",
            name="wfh_nchs_nonnegative",
        ),
        CheckConstraint(
            "length_of_stay_days IS NULL OR length_of_stay_days >= 0",
            name="length_of_stay_nonnegative",
        ),
        Index("ix_sfp_exit_records_category", "exit_category_reference_id"),
        Index("ix_sfp_exit_records_exit_date", "exit_date", "created_at", "id"),
    )

    sfp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("sfp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    exit_category_reference_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT"), nullable=False
    )
    exit_date: Mapped[date] = mapped_column(nullable=False)
    discharge_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    discharge_height_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    discharge_muac_mm: Mapped[int | None]
    discharge_wfh_value: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    discharge_wfh_reference_standard: Mapped[str | None] = mapped_column(String(32))
    length_of_stay_days: Mapped[int | None]

    admission: Mapped[SfpAdmission] = relationship(back_populates="exit_record", lazy="raise")
    exit_category: Mapped[ReferenceValue] = relationship(lazy="raise")
