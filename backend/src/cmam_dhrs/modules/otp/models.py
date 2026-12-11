from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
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
from cmam_dhrs.modules.reference_data.models import ReferenceValue


def _finite_nonnegative(column):
    return (
        f"{column} IS NULL OR ({column} >= 0 AND {column} != 'NaN'::numeric "
        f"AND {column} < 'Infinity'::numeric)"
    )


def _nonblank(column):
    return f"{column} IS NULL OR length(btrim({column})) > 0"


class OtpAdmission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """OTP Treatment Card admission details owned by one outpatient_care ComponentEnrollment.

    Patient, Episode, admission date and OTP Site are derived from the enrollment and are not
    duplicated here. See docs/source_forms/OTP-Treatment-and-Follow-up-mapping.md.
    """

    __tablename__ = "otp_admissions"
    __table_args__ = (
        UniqueConstraint("component_enrollment_id"),
        CheckConstraint(_nonblank("otp_registration_number"), name="registration_number_nonblank"),
        CheckConstraint("age_months IS NULL OR age_months >= 0", name="age_months_nonnegative"),
        CheckConstraint(_finite_nonnegative("distance_to_home_hours"), name="distance_valid"),
        CheckConstraint(_nonblank("referrer_name"), name="referrer_name_nonblank"),
        CheckConstraint(
            "additional_information IS NULL OR (length(btrim(additional_information)) > 0 "
            "AND length(additional_information) <= 2000)",
            name="additional_information_valid",
        ),
        CheckConstraint(_finite_nonnegative("muac_cm"), name="muac_valid"),
        CheckConstraint(_finite_nonnegative("weight_kg"), name="weight_valid"),
        CheckConstraint(_finite_nonnegative("height_length_cm"), name="height_length_valid"),
        CheckConstraint(_nonblank("wfh_as_recorded"), name="wfh_as_recorded_nonblank"),
        CheckConstraint(_nonblank("admission_criterion_other"), name="criterion_other_nonblank"),
        Index(
            "ix_otp_admissions_registration_number",
            "otp_registration_number",
            postgresql_where=text("otp_registration_number IS NOT NULL"),
        ),
        Index("ix_otp_admissions_admission_type", "admission_type_id"),
        Index("ix_otp_admissions_admission_route", "admission_route_id"),
        Index("ix_otp_admissions_referral_source", "referral_source_id"),
        Index("ix_otp_admissions_oedema", "bilateral_pitting_oedema_id"),
    )

    component_enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("component_enrollments.id", ondelete="RESTRICT"), nullable=False
    )
    # Manually recorded; no generation rule or uniqueness scope is established by the form.
    otp_registration_number: Mapped[str | None] = mapped_column(String(100))
    # "Age (months)" as recorded; no date of birth is inferred and no age is calculated.
    age_months: Mapped[int | None]
    distance_to_home_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    referral_source_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    referrer_name: Mapped[str | None] = mapped_column(String(200))
    admission_type_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    admission_route_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    readmission_relapse: Mapped[bool | None] = mapped_column(Boolean)
    additional_information: Mapped[str | None] = mapped_column(Text)
    bilateral_pitting_oedema_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    # Source unit is centimetres; deliberately not converted to the SFP millimetre convention.
    muac_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    height_length_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    # The form does not define the WFH representation, so the written value is kept verbatim.
    wfh_as_recorded: Mapped[str | None] = mapped_column(String(50))
    admission_criterion_oedema: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    admission_criterion_muac: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    admission_criterion_wfh: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    admission_criterion_other: Mapped[str | None] = mapped_column(String(200))

    referral_source: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[referral_source_id], lazy="raise"
    )
    admission_type: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[admission_type_id], lazy="raise"
    )
    admission_route: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[admission_route_id], lazy="raise"
    )
    bilateral_pitting_oedema: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[bilateral_pitting_oedema_id], lazy="raise"
    )
    follow_up_visits: Mapped[list[OtpFollowUpVisit]] = relationship(
        back_populates="admission", lazy="raise"
    )


class OtpFollowUpVisit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One recorded column of the OTP follow-up card (page 2) for one OTP admission.

    Observations only: no field or outcome triggers any lifecycle, clinical or stock effect. The
    week marker is the paper column label, not a schedule. See
    docs/source_forms/OTP-Follow-up-Stage13-mapping.md.
    """

    __tablename__ = "otp_follow_up_visits"
    __table_args__ = (
        CheckConstraint("week_number IS NULL OR week_number >= 0", name="week_nonnegative"),
        CheckConstraint(_finite_nonnegative("muac_cm"), name="muac_valid"),
        CheckConstraint(_finite_nonnegative("weight_kg"), name="weight_valid"),
        CheckConstraint(_finite_nonnegative("height_length_cm"), name="height_length_valid"),
        CheckConstraint(_nonblank("wfh_as_recorded"), name="wfh_as_recorded_nonblank"),
        CheckConstraint(
            "(diarrhoea_days IS NULL OR diarrhoea_days >= 0) "
            "AND (vomiting_days IS NULL OR vomiting_days >= 0) "
            "AND (fever_days IS NULL OR fever_days >= 0) "
            "AND (cough_days IS NULL OR cough_days >= 0)",
            name="history_days_nonnegative",
        ),
        CheckConstraint(_finite_nonnegative("temperature_c"), name="temperature_valid"),
        CheckConstraint(
            "respiratory_rate_per_min IS NULL OR respiratory_rate_per_min >= 0",
            name="respiratory_rate_nonnegative",
        ),
        CheckConstraint(
            _nonblank("anaemia_palmar_pallor_as_recorded"), name="anaemia_pallor_nonblank"
        ),
        CheckConstraint(
            "other_medication IS NULL OR (length(btrim(other_medication)) > 0 "
            "AND length(other_medication) <= 500)",
            name="other_medication_valid",
        ),
        CheckConstraint(_nonblank("examiner_name"), name="examiner_name_nonblank"),
        Index("ix_otp_follow_up_visits_admission_date", "otp_admission_id", "visit_date", "id"),
        Index("ix_otp_follow_up_visits_outcome", "visit_outcome_id"),
        Index("ix_otp_follow_up_visits_oedema", "bilateral_pitting_oedema_id"),
        Index("ix_otp_follow_up_visits_rutf_test", "rutf_test_id"),
    )

    otp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    visit_date: Mapped[date] = mapped_column(nullable=False)
    week_number: Mapped[int | None]
    bilateral_pitting_oedema_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    muac_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    height_length_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    wfh_as_recorded: Mapped[str | None] = mapped_column(String(50))
    diarrhoea_days: Mapped[int | None]
    vomiting_days: Mapped[int | None]
    fever_days: Mapped[int | None]
    cough_days: Mapped[int | None]
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    respiratory_rate_per_min: Mapped[int | None]
    dehydrated: Mapped[bool | None] = mapped_column(Boolean)
    # The form gives no Y/N or value list for this row, so the written value is kept verbatim.
    anaemia_palmar_pallor_as_recorded: Mapped[str | None] = mapped_column(String(50))
    skin_infection: Mapped[bool | None] = mapped_column(Boolean)
    rutf_test_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    action_needed: Mapped[bool | None] = mapped_column(Boolean)
    other_medication: Mapped[str | None] = mapped_column(Text)
    # The examiner written on the card; the recording user is the audit actor.
    examiner_name: Mapped[str | None] = mapped_column(String(200))
    visit_outcome_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )

    admission: Mapped[OtpAdmission] = relationship(back_populates="follow_up_visits", lazy="raise")
    bilateral_pitting_oedema: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[bilateral_pitting_oedema_id], lazy="raise"
    )
    rutf_test: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[rutf_test_id], lazy="raise"
    )
    visit_outcome: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[visit_outcome_id], lazy="raise"
    )
