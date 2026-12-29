from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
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


# Stage 16: movements of a child under treatment between programme components (2010 Table 7.2,
# p.66; 2016 7.1, p.79). A transfer is not a discharge: it ends the sending enrollment (OTP) but
# keeps the CMAM Episode open. The model lives here because Episode closure must check it.
TRANSFER_STATUSES = (
    "pending",
    "not_arrived",
    "arrived",
    "died_in_transit",
    "cancelled",
    "refused",
)
UNRESOLVED_TRANSFER_STATUSES = ("pending", "not_arrived")
TRANSFER_WFH_STANDARDS = ("who_z_score", "nchs_percent_median")


def _sql_in(column, values):
    return f"{column} IN ({','.join(repr(value) for value in values)})"


def _bounded_text(column, maximum):
    return f"{column} IS NULL OR (length(btrim({column})) > 0 AND length({column}) <= {maximum})"


def _finite_nonnegative(column):
    return (
        f"{column} IS NULL OR ({column} >= 0 AND {column} != 'NaN'::numeric "
        f"AND {column} < 'Infinity'::numeric)"
    )


TRANSFER_TEXT_LIMITS = {
    "origin_name_as_recorded": 200,
    "destination_name_as_recorded": 200,
    "treatment_given_as_recorded": 1000,
    "comments_as_recorded": 1000,
    "transport_as_recorded": 500,
    "other_reason_as_recorded": 500,
    "refusal_reason_as_recorded": 500,
    "cancellation_reason_as_recorded": 500,
}


class ComponentTransfer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One referral or transfer of a child between CMAM sites, or a refusal of transfer.

    Patient data is never copied here: the slip reads the source admission live. Statuses change
    only through the transfer workflows (modules/transfers); nothing here is derived.
    """

    __tablename__ = "component_transfers"
    __table_args__ = (
        CheckConstraint(_sql_in("status", TRANSFER_STATUSES), name="status_valid"),
        CheckConstraint(
            "(origin_location_id IS NULL) != (origin_name_as_recorded IS NULL)",
            name="origin_exactly_one",
        ),
        CheckConstraint(
            "(destination_location_id IS NULL) != (destination_name_as_recorded IS NULL) "
            "OR (status = 'refused' AND destination_location_id IS NULL "
            "AND destination_name_as_recorded IS NULL)",
            name="destination_one",
        ),
        CheckConstraint(
            "parent_transfer_id IS NULL OR parent_transfer_id != id", name="parent_not_self"
        ),
        CheckConstraint(
            "(source_enrollment_id IS NULL) != (parent_transfer_id IS NULL)",
            name="source_or_parent",
        ),
        CheckConstraint(
            "outcome_date IS NULL OR outcome_date >= transfer_date", name="outcome_date_ordered"
        ),
        CheckConstraint(
            "(status IN ('arrived','died_in_transit','cancelled') AND outcome_date IS NOT NULL) "
            "OR (status IN ('pending','refused') AND outcome_date IS NULL) "
            "OR status = 'not_arrived'",
            name="outcome_date_by_status",
        ),
        CheckConstraint(
            "(outcome_recorded_by_user_id IS NULL) = (status IN ('pending','refused'))",
            name="outcome_actor_consistent",
        ),
        CheckConstraint(
            "refusal_reason_as_recorded IS NULL OR status = 'refused'",
            name="refusal_reason_only_refused",
        ),
        CheckConstraint(
            "(cancellation_reason_as_recorded IS NOT NULL) = (status = 'cancelled')",
            name="cancellation_reason_consistent",
        ),
        CheckConstraint(
            "NOT episode_closed_by_outcome OR status = 'died_in_transit'",
            name="closed_by_outcome_only_death",
        ),
        # Stage 17 (P29): a death recorded after staff had closed the Episode manually.
        CheckConstraint(
            "NOT death_recorded_after_closure OR "
            "(status = 'died_in_transit' AND NOT episode_closed_by_outcome)",
            name="death_after_closure_consistent",
        ),
        CheckConstraint("muac_mm IS NULL OR muac_mm >= 0", name="muac_nonnegative"),
        CheckConstraint(_finite_nonnegative("weight_kg"), name="weight_valid"),
        CheckConstraint(_finite_nonnegative("height_length_cm"), name="height_length_valid"),
        CheckConstraint(
            "wfh_value IS NULL OR (wfh_value != 'NaN'::numeric "
            "AND wfh_value < 'Infinity'::numeric AND wfh_value > '-Infinity'::numeric)",
            name="wfh_finite",
        ),
        CheckConstraint(
            "(wfh_value IS NULL) = (wfh_reference_standard IS NULL)", name="wfh_pair_consistent"
        ),
        CheckConstraint(
            "wfh_reference_standard IS NULL OR "
            + _sql_in("wfh_reference_standard", TRANSFER_WFH_STANDARDS),
            name="wfh_standard_valid",
        ),
        CheckConstraint(
            "wfh_reference_standard IS NULL OR wfh_reference_standard != "
            "'nchs_percent_median' OR wfh_value >= 0",
            name="wfh_nchs_nonnegative",
        ),
        *(
            CheckConstraint(_bounded_text(column, limit), name=f"{column}_valid")
            for column, limit in TRANSFER_TEXT_LIMITS.items()
        ),
        Index(
            "uq_component_transfers_episode_unresolved",
            "episode_id",
            unique=True,
            postgresql_where=text("status IN ('pending','not_arrived')"),
        ),
        Index(
            "uq_component_transfers_source_enrollment_active",
            "source_enrollment_id",
            unique=True,
            postgresql_where=text(
                "source_enrollment_id IS NOT NULL AND status NOT IN ('cancelled','refused')"
            ),
        ),
        Index(
            "uq_component_transfers_parent_onward",
            "parent_transfer_id",
            unique=True,
            postgresql_where=text("parent_transfer_id IS NOT NULL AND status != 'cancelled'"),
        ),
        Index("ix_component_transfers_origin", "origin_location_id", "transfer_date", "id"),
        Index(
            "ix_component_transfers_destination", "destination_location_id", "transfer_date", "id"
        ),
        Index("ix_component_transfers_status", "status", "transfer_date"),
        Index("ix_component_transfers_parent", "parent_transfer_id"),
        Index("ix_component_transfers_episode", "episode_id", "transfer_date", "id"),
        Index("ix_component_transfers_source_enrollment", "source_enrollment_id"),
    )

    episode_id: Mapped[UUID] = mapped_column(
        ForeignKey("cmam_episodes.id", ondelete="RESTRICT"), nullable=False
    )
    from_component_id: Mapped[UUID] = mapped_column(
        ForeignKey("programme_components.id", ondelete="RESTRICT"), nullable=False
    )
    to_component_id: Mapped[UUID] = mapped_column(
        ForeignKey("programme_components.id", ondelete="RESTRICT"), nullable=False
    )
    # The OTP enrollment the child left; null when the origin is the SC (no inpatient
    # enrollment exists yet, decision register P15).
    source_enrollment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("component_enrollments.id", ondelete="RESTRICT")
    )
    # For a return from SC: the arrived OTP -> SC transfer that took the child there.
    parent_transfer_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("component_transfers.id", ondelete="RESTRICT")
    )
    origin_location_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT")
    )
    origin_name_as_recorded: Mapped[str | None] = mapped_column(String(200))
    destination_location_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT")
    )
    destination_name_as_recorded: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    # For a refusal this is the referral date (2010 p.46).
    transfer_date: Mapped[date] = mapped_column(Date, nullable=False)
    outcome_date: Mapped[date | None] = mapped_column(Date)
    # Condition on the day of transfer (Annex 17 "Day of Transfer" row); all optional.
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    height_length_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    muac_mm: Mapped[int | None]
    wfh_value: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    wfh_reference_standard: Mapped[str | None] = mapped_column(String(32))
    oedema_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    appetite_test_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT")
    )
    treatment_given_as_recorded: Mapped[str | None] = mapped_column(String(1000))
    comments_as_recorded: Mapped[str | None] = mapped_column(String(1000))
    transport_as_recorded: Mapped[str | None] = mapped_column(String(500))
    receiving_facility_called: Mapped[bool | None] = mapped_column(Boolean)
    other_reason_as_recorded: Mapped[str | None] = mapped_column(String(500))
    refusal_reason_as_recorded: Mapped[str | None] = mapped_column(String(500))
    cancellation_reason_as_recorded: Mapped[str | None] = mapped_column(String(500))
    follow_up_visit_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("otp_follow_up_visits.id", ondelete="RESTRICT")
    )
    # True when recording a death in transit from the SC closed the Episode (an OTP-origin death
    # records this on its OTP exit instead); drives close-date corrections.
    episode_closed_by_outcome: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # Stage 17 (P29, O38): server-set when the death in transit was recorded after staff had
    # closed the Episode manually (after "not arrived"). Such an Episode keeps its closure; its
    # date only moves later, to the date of death. The stored data cannot otherwise tell this
    # closure from a manual close after another workflow (an SFP exit) ended the last enrollment.
    death_recorded_after_closure: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    recorded_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    outcome_recorded_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )


class ComponentTransferReason(UUIDPrimaryKeyMixin, Base):
    """A reason ticked on the referral form (Annex 11 criteria or Annex 17 reasons)."""

    __tablename__ = "component_transfer_reasons"
    __table_args__ = (
        UniqueConstraint("transfer_id", "reason_id"),
        Index("ix_component_transfer_reasons_reason", "reason_id"),
    )

    transfer_id: Mapped[UUID] = mapped_column(
        ForeignKey("component_transfers.id", ondelete="RESTRICT"), nullable=False
    )
    reason_id: Mapped[UUID] = mapped_column(
        ForeignKey("reference_values.id", ondelete="RESTRICT"), nullable=False
    )
