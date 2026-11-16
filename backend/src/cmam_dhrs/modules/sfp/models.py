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
