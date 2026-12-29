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
from cmam_dhrs.modules.otp.forms import FORM_VERSIONS, NIGERIAN
from cmam_dhrs.modules.reference_data.models import ReferenceValue

WFH_STANDARDS = ("who_z_score", "nchs_percent_median")


def _finite_nonnegative(column):
    return (
        f"{column} IS NULL OR ({column} >= 0 AND {column} != 'NaN'::numeric "
        f"AND {column} < 'Infinity'::numeric)"
    )


def _nonblank(column):
    return f"{column} IS NULL OR length(btrim({column})) > 0"


def _bounded_text(column, maximum):
    return f"{column} IS NULL OR (length(btrim({column})) > 0 AND length({column}) <= {maximum})"


def _nonnegative(column):
    return f"{column} IS NULL OR {column} >= 0"


def _in(column, values):
    return f"{column} IN ({','.join(repr(value) for value in values)})"


def _wfh_checks():
    """WFH value + reference standard, as in SFP (Stage 8): stored, never calculated."""
    return (
        CheckConstraint(
            "wfh_value IS NULL OR (wfh_value != 'NaN'::numeric "
            "AND wfh_value < 'Infinity'::numeric AND wfh_value > '-Infinity'::numeric)",
            name="wfh_finite",
        ),
        CheckConstraint(
            "(wfh_value IS NULL) = (wfh_reference_standard IS NULL)", name="wfh_pair_consistent"
        ),
        CheckConstraint(
            "wfh_reference_standard IS NULL OR " + _in("wfh_reference_standard", WFH_STANDARDS),
            name="wfh_standard_valid",
        ),
        CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard != "
            "'nchs_percent_median' OR wfh_value >= 0",
            name="wfh_nchs_nonnegative",
        ),
    )


def _reference_fk():
    return mapped_column(ForeignKey("reference_values.id", ondelete="RESTRICT"))


class OtpAdmission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """OTP card admission details owned by one outpatient_care ComponentEnrollment.

    Patient, Episode, admission date and OTP Site are derived from the enrollment and are not
    duplicated. ``form_version`` records the source card the admission was captured on and
    decides which value lists apply; only the Nigerian card is valid since Stage 15 (D6). See
    docs/source_forms/NG-OTP-Card-Annex6-mapping.md.
    """

    __tablename__ = "otp_admissions"
    __table_args__ = (
        UniqueConstraint("component_enrollment_id"),
        UniqueConstraint("inbound_transfer_id"),
        CheckConstraint(_in("form_version", FORM_VERSIONS), name="form_version_valid"),
        CheckConstraint(_nonblank("otp_registration_number"), name="registration_number_nonblank"),
        CheckConstraint("age_months IS NULL OR age_months >= 0", name="age_months_nonnegative"),
        CheckConstraint(_finite_nonnegative("distance_to_home_hours"), name="distance_valid"),
        CheckConstraint(_nonnegative("muac_mm"), name="muac_nonnegative"),
        CheckConstraint(_finite_nonnegative("weight_kg"), name="weight_valid"),
        CheckConstraint(_finite_nonnegative("height_length_cm"), name="height_length_valid"),
        CheckConstraint(_nonblank("community_health_worker_name"), name="chw_name_nonblank"),
        CheckConstraint(
            "previous_otp_admission_id IS NULL OR previous_otp_admission_id != id",
            name="previous_not_self",
        ),
        *_wfh_checks(),
        Index(
            "ix_otp_admissions_registration_number",
            "otp_registration_number",
            postgresql_where=text("otp_registration_number IS NOT NULL"),
        ),
        Index("ix_otp_admissions_referral_source", "referral_source_id"),
        Index("ix_otp_admissions_oedema", "bilateral_pitting_oedema_id"),
        Index("ix_otp_admissions_form_version", "form_version"),
        Index("ix_otp_admissions_entry_category", "entry_category_id"),
        Index("ix_otp_admissions_entry_subtype", "entry_subtype_id"),
        Index("ix_otp_admissions_previous", "previous_otp_admission_id"),
    )

    component_enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("component_enrollments.id", ondelete="RESTRICT"), nullable=False
    )
    form_version: Mapped[str] = mapped_column(String(64), nullable=False, default=NIGERIAN)
    # Manually recorded; generation and uniqueness are open decisions (register O12).
    otp_registration_number: Mapped[str | None] = mapped_column(String(100))
    # "Age (months)" as recorded; no date of birth is inferred and no age is calculated.
    age_months: Mapped[int | None]
    distance_to_home_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    referral_source_id: Mapped[UUID | None] = _reference_fk()
    bilateral_pitting_oedema_id: Mapped[UUID | None] = _reference_fk()
    # Canonical whole millimetres in every component (decision register D3).
    muac_mm: Mapped[int | None]
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    height_length_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    wfh_value: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    wfh_reference_standard: Mapped[str | None] = mapped_column(String(32))
    admission_criterion_oedema: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    admission_criterion_muac: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    admission_criterion_wfh: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # Nigerian card tick boxes, stored as ticked; never derived from or into the entry category.
    card_readmission: Mapped[bool | None] = mapped_column(Boolean)
    card_relapse: Mapped[bool | None] = mapped_column(Boolean)
    card_defaulter: Mapped[bool | None] = mapped_column(Boolean)
    # Table 4.2 (2010, p.36) entry category (new/old) and sub-type.
    entry_category_id: Mapped[UUID | None] = _reference_fk()
    entry_subtype_id: Mapped[UUID | None] = _reference_fk()
    # Card footer; no volunteer register exists yet (decision register O5).
    community_health_worker_name: Mapped[str | None] = mapped_column(String(200))
    # Readmission link (Stage 15): the earlier OTP admission of the same Patient, with an exit.
    previous_otp_admission_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("otp_admissions.id", ondelete="RESTRICT")
    )
    # Transfer in (Stage 16): the transfer through which this admission received the child.
    # Server-set by the receiving workflow; never accepted in a create or correction body.
    inbound_transfer_id: Mapped[UUID | None] = mapped_column(
        # use_alter breaks the otp_admissions <-> component_transfers FK cycle for sorting.
        ForeignKey("component_transfers.id", ondelete="RESTRICT", use_alter=True)
    )

    referral_source: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[referral_source_id], lazy="raise"
    )
    bilateral_pitting_oedema: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[bilateral_pitting_oedema_id], lazy="raise"
    )
    entry_category: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[entry_category_id], lazy="raise"
    )
    entry_subtype: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[entry_subtype_id], lazy="raise"
    )
    follow_up_visits: Mapped[list[OtpFollowUpVisit]] = relationship(
        back_populates="admission",
        lazy="raise",
        foreign_keys="OtpFollowUpVisit.otp_admission_id",
    )


class OtpFollowUpVisit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One recorded column of the OTP follow-up card for one OTP admission.

    Observations only: no field or outcome triggers any lifecycle, clinical or stock effect. The
    visit inherits its admission's form version, which decides the valid fields and value lists.
    """

    __tablename__ = "otp_follow_up_visits"
    __table_args__ = (
        CheckConstraint("visit_number IS NULL OR visit_number >= 1", name="visit_number_valid"),
        CheckConstraint(_nonnegative("muac_mm"), name="muac_nonnegative"),
        CheckConstraint(_finite_nonnegative("weight_kg"), name="weight_valid"),
        CheckConstraint(_finite_nonnegative("height_length_cm"), name="height_length_valid"),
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
        CheckConstraint(_nonblank("examiner_name"), name="examiner_name_nonblank"),
        CheckConstraint(
            _bounded_text("action_medication_details", 500), name="action_details_valid"
        ),
        CheckConstraint(_nonnegative("rutf_sachets_dispensed"), name="rutf_sachets_nonnegative"),
        *_wfh_checks(),
        Index("ix_otp_follow_up_visits_admission_date", "otp_admission_id", "visit_date", "id"),
        Index("ix_otp_follow_up_visits_outcome", "visit_outcome_id"),
        Index("ix_otp_follow_up_visits_oedema", "bilateral_pitting_oedema_id"),
        Index("ix_otp_follow_up_visits_rutf_test", "rutf_test_id"),
    )

    otp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    visit_date: Mapped[date] = mapped_column(nullable=False)
    visit_number: Mapped[int | None]
    bilateral_pitting_oedema_id: Mapped[UUID | None] = _reference_fk()
    muac_mm: Mapped[int | None]
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    height_length_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    wfh_value: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    wfh_reference_standard: Mapped[str | None] = mapped_column(String(32))
    # Recorded by the health worker, never computed in Stage 14 (decision register O4).
    weight_loss: Mapped[bool | None] = mapped_column(Boolean)
    no_weight_change: Mapped[bool | None] = mapped_column(Boolean)
    diarrhoea_days: Mapped[int | None]
    vomiting_days: Mapped[int | None]
    fever_days: Mapped[int | None]
    cough_days: Mapped[int | None]
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    respiratory_rate_per_min: Mapped[int | None]
    dehydrated: Mapped[bool | None] = mapped_column(Boolean)
    palmar_pallor_anaemia: Mapped[bool | None] = mapped_column(Boolean)
    superficial_infection: Mapped[bool | None] = mapped_column(Boolean)
    rutf_test_id: Mapped[UUID | None] = _reference_fk()
    action_medication_required: Mapped[bool | None] = mapped_column(Boolean)
    action_medication_details: Mapped[str | None] = mapped_column(Text)
    # Recording only: no stock deduction and no comparison with the Table 4.9 ration.
    rutf_sachets_dispensed: Mapped[int | None]
    # Examiner's name or initials as written; the recording user is the audit actor.
    examiner_name: Mapped[str | None] = mapped_column(String(200))
    visit_outcome_id: Mapped[UUID | None] = _reference_fk()

    admission: Mapped[OtpAdmission] = relationship(
        back_populates="follow_up_visits", lazy="raise", foreign_keys=[otp_admission_id]
    )
    bilateral_pitting_oedema: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[bilateral_pitting_oedema_id], lazy="raise"
    )
    rutf_test: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[rutf_test_id], lazy="raise"
    )
    visit_outcome: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[visit_outcome_id], lazy="raise"
    )


# Assessment API field -> (relationship attribute, reference set). Nigerian card only.
ASSESSMENT_REFERENCES = {
    "stools_per_day_code": ("stools_per_day", "ng_otp_stools_per_day"),
    "appetite_code": ("appetite", "ng_otp_appetite"),
    "respiration_rate_band_code": ("respiration_rate_band", "ng_otp_respiration_rate_band"),
    "conjunctivae_palmar_coloration_code": (
        "conjunctivae_palmar_coloration",
        "ng_otp_conjunctivae_palmar_coloration",
    ),
    "eyes_code": ("eyes", "ng_otp_eyes"),
    "dehydration_code": ("dehydration", "ng_otp_dehydration"),
    "consciousness_code": ("consciousness", "ng_otp_consciousness"),
    "extremities_code": ("extremities", "ng_otp_extremities"),
    "ears_code": ("ears", "ng_otp_ears"),
    "mouth_code": ("mouth", "ng_otp_mouth"),
    "lymph_nodes_code": ("lymph_nodes", "ng_otp_lymph_nodes"),
    "skin_changes_code": ("skin_changes", "ng_otp_skin_changes"),
    "paracheck_code": ("paracheck", "ng_otp_paracheck"),
    "hiv_test_result_code": ("hiv_test_result", "ng_otp_hiv_test_result"),
}


class OtpAdmissionAssessment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Nigerian OTP card admission history, physical examination, immunisation and HIV/TB.

    One-to-one with an OtpAdmission, kept separate so the admission row stays the enrolment
    anchor and the sensitive HIV fields live in one gated record. Every field is optional: the
    card marks none as mandatory (decision register O3).
    """

    __tablename__ = "otp_admission_assessments"
    __table_args__ = (
        UniqueConstraint("otp_admission_id"),
        CheckConstraint(_bounded_text("oedema_duration_as_recorded", 100), name="oedema_duration"),
        CheckConstraint(_bounded_text("reported_problems", 1000), name="reported_problems_valid"),
        CheckConstraint(_nonnegative("respiration_rate_per_min"), name="respiration_nonnegative"),
        CheckConstraint(_finite_nonnegative("temperature_c"), name="temperature_valid"),
    )

    otp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    # History
    diarrhoea: Mapped[bool | None] = mapped_column(Boolean)
    stools_per_day_id: Mapped[UUID | None] = _reference_fk()
    vomiting: Mapped[bool | None] = mapped_column(Boolean)
    passing_urine: Mapped[bool | None] = mapped_column(Boolean)
    cough: Mapped[bool | None] = mapped_column(Boolean)
    oedema_duration_as_recorded: Mapped[str | None] = mapped_column(String(100))
    appetite_id: Mapped[UUID | None] = _reference_fk()
    breastfeeding: Mapped[bool | None] = mapped_column(Boolean)
    reported_problems: Mapped[str | None] = mapped_column(Text)
    # Physical examination at admission
    respiration_rate_per_min: Mapped[int | None]
    respiration_rate_band_id: Mapped[UUID | None] = _reference_fk()
    chest_indrawing: Mapped[bool | None] = mapped_column(Boolean)
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    conjunctivae_palmar_coloration_id: Mapped[UUID | None] = _reference_fk()
    eyes_id: Mapped[UUID | None] = _reference_fk()
    thirsty: Mapped[bool | None] = mapped_column(Boolean)
    dehydration_id: Mapped[UUID | None] = _reference_fk()
    consciousness_id: Mapped[UUID | None] = _reference_fk()
    extremities_id: Mapped[UUID | None] = _reference_fk()
    ears_id: Mapped[UUID | None] = _reference_fk()
    mouth_id: Mapped[UUID | None] = _reference_fk()
    lymph_nodes_id: Mapped[UUID | None] = _reference_fk()
    disability: Mapped[bool | None] = mapped_column(Boolean)
    skin_changes_id: Mapped[UUID | None] = _reference_fk()
    paracheck_id: Mapped[UUID | None] = _reference_fk()
    # Immunisation at admission
    measles_given: Mapped[bool | None] = mapped_column(Boolean)
    fully_immunised: Mapped[bool | None] = mapped_column(Boolean)
    # HIV/TB (HIV fields, ART and cotrimoxazole prophylaxis are gated by otp.hiv_status.read)
    hiv_test_date: Mapped[date | None]
    hiv_test_result_id: Mapped[UUID | None] = _reference_fk()
    on_art: Mapped[bool | None] = mapped_column(Boolean)
    on_tb_therapy: Mapped[bool | None] = mapped_column(Boolean)
    on_cotrimoxazole_prophylaxis: Mapped[bool | None] = mapped_column(Boolean)

    stools_per_day: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[stools_per_day_id], lazy="raise"
    )
    appetite: Mapped[ReferenceValue | None] = relationship(foreign_keys=[appetite_id], lazy="raise")
    respiration_rate_band: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[respiration_rate_band_id], lazy="raise"
    )
    conjunctivae_palmar_coloration: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[conjunctivae_palmar_coloration_id], lazy="raise"
    )
    eyes: Mapped[ReferenceValue | None] = relationship(foreign_keys=[eyes_id], lazy="raise")
    dehydration: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[dehydration_id], lazy="raise"
    )
    consciousness: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[consciousness_id], lazy="raise"
    )
    extremities: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[extremities_id], lazy="raise"
    )
    ears: Mapped[ReferenceValue | None] = relationship(foreign_keys=[ears_id], lazy="raise")
    mouth: Mapped[ReferenceValue | None] = relationship(foreign_keys=[mouth_id], lazy="raise")
    lymph_nodes: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[lymph_nodes_id], lazy="raise"
    )
    skin_changes: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[skin_changes_id], lazy="raise"
    )
    paracheck: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[paracheck_id], lazy="raise"
    )
    hiv_test_result: Mapped[ReferenceValue | None] = relationship(
        foreign_keys=[hiv_test_result_id], lazy="raise"
    )


class OtpTreatmentRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One routine medicine, vaccination or HIV/TB treatment written on the Nigerian OTP card.

    Recording only: doses are stored as written and never calculated or checked (Stage 17).
    """

    __tablename__ = "otp_treatment_records"
    __table_args__ = (
        CheckConstraint(_bounded_text("dosage_as_recorded", 200), name="dosage_valid"),
        CheckConstraint(_bounded_text("drug_name", 200), name="drug_name_valid"),
        Index("ix_otp_treatment_records_admission_date", "otp_admission_id", "given_on", "id"),
        Index("ix_otp_treatment_records_medication", "medication_id"),
        Index("ix_otp_treatment_records_visit", "otp_follow_up_visit_id"),
    )

    otp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    medication_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT"), nullable=False
    )
    timing_id: Mapped[UUID | None] = _reference_fk()
    given_on: Mapped[date] = mapped_column(nullable=False)
    dosage_as_recorded: Mapped[str | None] = mapped_column(String(200))
    # Required when the medication code is "other"; rejected otherwise.
    drug_name: Mapped[str | None] = mapped_column(String(200))
    otp_follow_up_visit_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("otp_follow_up_visits.id", ondelete="RESTRICT")
    )

    medication: Mapped[ReferenceValue] = relationship(foreign_keys=[medication_id], lazy="raise")
    timing: Mapped[ReferenceValue | None] = relationship(foreign_keys=[timing_id], lazy="raise")


class OtpExitRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The discharge of one OTP admission (Table 7.2, 2010 p.66), recorded by staff.

    Recording an exit ends the outpatient_care enrollment and, when no other component
    enrollment of the Episode is active, closes the Episode (decision register P2). The category
    is chosen by staff and never derived from measurements, visits or rule values (P1).
    Discharge anthropometry is read from ``final_visit_id``, not duplicated.
    """

    __tablename__ = "otp_exit_records"
    __table_args__ = (
        UniqueConstraint("otp_admission_id"),
        CheckConstraint(_nonnegative("discharge_rutf_sachets"), name="rutf_sachets_nonnegative"),
        CheckConstraint(
            _bounded_text("cause_of_death_as_recorded", 500), name="cause_of_death_valid"
        ),
        CheckConstraint(
            _bounded_text("default_reason_as_recorded", 500), name="default_reason_valid"
        ),
        Index("ix_otp_exit_records_category", "exit_category_id"),
        Index("ix_otp_exit_records_final_visit", "final_visit_id"),
        Index("ix_otp_exit_records_exit_date", "exit_date", "id"),
    )

    otp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    exit_category_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT"), nullable=False
    )
    exit_date: Mapped[date] = mapped_column(nullable=False)
    final_visit_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("otp_follow_up_visits.id", ondelete="RESTRICT")
    )
    # Ch 4 discharge procedures (p.49): recording only; no stock deduction, no check against 7.
    discharge_rutf_sachets: Mapped[int | None]
    # Recording only: creates no SFP enrollment and no referral record.
    referred_to_sfp: Mapped[bool | None] = mapped_column(Boolean)
    # Ch 7 (p.67) monitoring items, as written; allowed only for the matching category.
    cause_of_death_as_recorded: Mapped[str | None] = mapped_column(String(500))
    default_reason_as_recorded: Mapped[str | None] = mapped_column(String(500))
    # Stage 17 (P23): the date on which a defaulter was known to be alive (2016 7.1, p.80
    # "Defaulter-Confirmed"). Entered by staff, only for the defaulter category; never filled
    # from a home visit. A date means confirmed, no date means unconfirmed.
    defaulter_confirmed_on: Mapped[date | None]
    # True when recording this exit closed the CMAM Episode (P2); drives close-date corrections.
    episode_closed_by_exit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    recorded_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT"), nullable=False
    )

    exit_category: Mapped[ReferenceValue] = relationship(
        foreign_keys=[exit_category_id], lazy="raise"
    )


HOME_VISIT_STATUSES = ("requested", "completed", "cancelled")
HOME_VISIT_CHILD_STATUSES = ("alive", "died", "not_known")
HOME_VISIT_TEXT_LIMITS = {
    "request_note_as_recorded": 1000,
    "assigned_to_name_as_recorded": 200,
    "visited_by_name_as_recorded": 200,
    "findings_as_recorded": 1000,
    "agreed_plan_as_recorded": 1000,
    "cancellation_reason_as_recorded": 500,
}


class OtpHomeVisit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A home follow-up of one OTP admission (2010 p.29, Table 4.13 and p.45-48).

    Not an OTP visit: ``otp_follow_up_visits`` are visits to the OTP. Requested, made and
    reported by people outside the system (P26); a user records the names and what they reported.
    Recording a home visit never changes an enrollment, exit, transfer or visit (P28).
    """

    __tablename__ = "otp_home_visits"
    __table_args__ = (
        CheckConstraint(_in("status", HOME_VISIT_STATUSES), name="status_valid"),
        CheckConstraint(
            "child_status IS NULL OR " + _in("child_status", HOME_VISIT_CHILD_STATUSES),
            name="child_status_valid",
        ),
        CheckConstraint(
            "(status = 'completed') = (visited_on IS NOT NULL) "
            "AND (status = 'completed') = (visited_by_name_as_recorded IS NOT NULL) "
            "AND (status = 'completed') = (child_status IS NOT NULL)",
            name="completed_fields_consistent",
        ),
        CheckConstraint(
            "status = 'completed' OR "
            "(findings_as_recorded IS NULL AND agreed_plan_as_recorded IS NULL)",
            name="result_text_only_completed",
        ),
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_on IS NOT NULL) "
            "AND (status = 'cancelled') = (cancellation_reason_as_recorded IS NOT NULL)",
            name="cancelled_fields_consistent",
        ),
        CheckConstraint(
            "(status = 'requested') = (closed_by_user_id IS NULL)", name="closed_by_consistent"
        ),
        CheckConstraint(
            "visited_on IS NULL OR visited_on >= requested_on", name="visited_on_ordered"
        ),
        CheckConstraint(
            "cancelled_on IS NULL OR cancelled_on >= requested_on", name="cancelled_on_ordered"
        ),
        *(
            CheckConstraint(_bounded_text(column, limit), name=f"{column}_valid")
            for column, limit in HOME_VISIT_TEXT_LIMITS.items()
        ),
        Index(
            "uq_otp_home_visits_admission_requested",
            "otp_admission_id",
            unique=True,
            postgresql_where=text("status = 'requested'"),
        ),
        Index("ix_otp_home_visits_admission", "otp_admission_id", "requested_on", "id"),
        Index("ix_otp_home_visits_status", "status", "requested_on"),
        Index("ix_otp_home_visits_transfer", "component_transfer_id"),
        Index("ix_otp_home_visits_visit", "otp_follow_up_visit_id"),
    )

    otp_admission_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_admissions.id", ondelete="RESTRICT"), nullable=False
    )
    # Missing patient (P27): the transfer the child was sent on from this admission.
    component_transfer_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("component_transfers.id", ondelete="RESTRICT")
    )
    # The OTP visit (for example an "absent" column) that led to the request.
    otp_follow_up_visit_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("otp_follow_up_visits.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    requested_on: Mapped[date] = mapped_column(nullable=False)
    request_note_as_recorded: Mapped[str | None] = mapped_column(String(1000))
    assigned_to_name_as_recorded: Mapped[str | None] = mapped_column(String(200))
    visited_on: Mapped[date | None]
    visited_by_name_as_recorded: Mapped[str | None] = mapped_column(String(200))
    child_status: Mapped[str | None] = mapped_column(String(16))
    findings_as_recorded: Mapped[str | None] = mapped_column(String(1000))
    # 2010 p.48: "a plan of continued care which is acceptable to the caregiver".
    agreed_plan_as_recorded: Mapped[str | None] = mapped_column(String(1000))
    cancelled_on: Mapped[date | None]
    cancellation_reason_as_recorded: Mapped[str | None] = mapped_column(String(500))
    requested_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    closed_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )


class OtpHomeVisitReason(UUIDPrimaryKeyMixin, Base):
    """Why the home visit was requested (ng_home_visit_reason); at least one per visit."""

    __tablename__ = "otp_home_visit_reasons"
    __table_args__ = (
        UniqueConstraint("home_visit_id", "reason_id"),
        Index("ix_otp_home_visit_reasons_reason", "reason_id"),
    )

    home_visit_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_home_visits.id", ondelete="RESTRICT"), nullable=False
    )
    reason_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT"), nullable=False
    )


class OtpHomeVisitAbsenceReason(UUIDPrimaryKeyMixin, Base):
    """A reason for not attending found at a completed visit (ng_non_attendance_reason)."""

    __tablename__ = "otp_home_visit_absence_reasons"
    __table_args__ = (
        UniqueConstraint("home_visit_id", "reason_id"),
        Index("ix_otp_home_visit_absence_reasons_reason", "reason_id"),
    )

    home_visit_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_home_visits.id", ondelete="RESTRICT"), nullable=False
    )
    reason_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT"), nullable=False
    )


class OtpExitFollowUpReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Later news about an exit: an unconfirmed defaulter found to have died (P24).

    2016 7.1 (p.80) and 7.5 (p.83): reported in the "change of category" section, not by
    changing the exit. The exit, enrollment, Episode and Patient do not change. A report entered
    in error is withdrawn, never deleted. The neutral table name keeps audit events from
    revealing a death.
    """

    __tablename__ = "otp_exit_follow_up_reports"
    __table_args__ = (
        CheckConstraint("died_on IS NULL OR died_on <= learned_on", name="died_on_ordered"),
        CheckConstraint(
            "(withdrawn_on IS NULL) = (withdrawn_by_user_id IS NULL) "
            "AND (withdrawn_on IS NULL) = (withdrawal_reason_as_recorded IS NULL)",
            name="withdrawal_consistent",
        ),
        CheckConstraint(
            _bounded_text("cause_of_death_as_recorded", 500), name="cause_of_death_valid"
        ),
        CheckConstraint(
            _bounded_text("withdrawal_reason_as_recorded", 500), name="withdrawal_reason_valid"
        ),
        Index(
            "uq_otp_exit_follow_up_reports_exit_active",
            "otp_exit_record_id",
            unique=True,
            postgresql_where=text("withdrawn_on IS NULL"),
        ),
        Index("ix_otp_exit_follow_up_reports_exit", "otp_exit_record_id", "created_at", "id"),
        Index("ix_otp_exit_follow_up_reports_home_visit", "otp_home_visit_id"),
    )

    otp_exit_record_id: Mapped[UUID] = mapped_column(
        ForeignKey("otp_exit_records.id", ondelete="RESTRICT"), nullable=False
    )
    learned_on: Mapped[date] = mapped_column(nullable=False)
    # Optional: the family may not know the date.
    died_on: Mapped[date | None]
    cause_of_death_as_recorded: Mapped[str | None] = mapped_column(String(500))
    otp_home_visit_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("otp_home_visits.id", ondelete="RESTRICT")
    )
    withdrawn_on: Mapped[date | None]
    withdrawn_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    withdrawal_reason_as_recorded: Mapped[str | None] = mapped_column(String(500))
    recorded_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT"), nullable=False
    )
