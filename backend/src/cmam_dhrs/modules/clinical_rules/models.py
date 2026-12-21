from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from cmam_dhrs.db.base import Base
from cmam_dhrs.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin

SET_STATUSES = ("draft", "provisional", "approved", "retired")
# Statuses that put a set "in force" for its family: at most one at a time (service-enforced).
IN_FORCE_STATUSES = ("provisional", "approved")
VALUE_STATUSES = ("provisional", "approved")
# The existing ProgrammeComponent codes; a NULL component_code means "applies to all components".
COMPONENT_CODES = ("outpatient_care", "inpatient_care", "supplementary_feeding")
VALUE_TYPES = (
    "integer",
    "decimal",
    "boolean",
    "text",
    "duration",
    "comparison",
    "range",
    "table",
)
CODE_PATTERN = "^[a-z][a-z0-9_]{0,99}$"
RULE_KEY_PATTERN = "^[a-z][a-z0-9_]*(\\.[a-z0-9_]+)*$"


def _in(column, values):
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _bounded_text(column, maximum):
    return f"{column} IS NULL OR (length(btrim({column})) BETWEEN 1 AND {maximum})"


class ClinicalRuleSet(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One dated version of a family of clinical thresholds taken from a source guideline.

    Approved sets are immutable. Sets are never hard-deleted; they are retired.
    """

    __tablename__ = "clinical_rule_sets"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint(f"code ~ '{CODE_PATTERN}'", name="code_valid"),
        CheckConstraint(f"family_code ~ '{CODE_PATTERN}'", name="family_code_valid"),
        CheckConstraint(_in("status", SET_STATUSES), name="status_valid"),
        CheckConstraint(_bounded_text("name", 200), name="name_valid"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from", name="effective_range_valid"
        ),
        CheckConstraint(
            "(status = 'approved') = (approved_at IS NOT NULL) OR status = 'retired'",
            name="approval_consistent",
        ),
        CheckConstraint(
            "(status = 'retired') = (retired_at IS NOT NULL)", name="retired_consistent"
        ),
        CheckConstraint(_bounded_text("source_document", 500), name="source_document_valid"),
        CheckConstraint(_bounded_text("source_path", 300), name="source_path_valid"),
        CheckConstraint(_bounded_text("notes", 4000), name="notes_valid"),
        Index("ix_clinical_rule_sets_family_status", "family_code", "status"),
    )

    code: Mapped[str] = mapped_column(String(100), nullable=False)
    family_code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    effective_from: Mapped[date] = mapped_column(nullable=False)
    effective_to: Mapped[date | None]
    source_document: Mapped[str | None] = mapped_column(String(500))
    source_path: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(Text)
    cloned_from_rule_set_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("clinical_rule_sets.id", ondelete="RESTRICT")
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )

    values: Mapped[list[ClinicalRuleValue]] = relationship(
        back_populates="rule_set", lazy="raise", order_by="ClinicalRuleValue.rule_key"
    )


class ClinicalRuleValue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One threshold, range, table or text from a rule set, with its source citation.

    ``rule_key`` is unique within a set. ``component_code`` is a ProgrammeComponent code, or NULL
    for a value that applies to every component, so SFP or inpatient values need no schema change.
    ``value`` is JSON validated per ``value_type`` by the service.
    """

    __tablename__ = "clinical_rule_values"
    __table_args__ = (
        UniqueConstraint("rule_set_id", "rule_key"),
        CheckConstraint(
            f"component_code IS NULL OR {_in('component_code', COMPONENT_CODES)}",
            name="component_code_valid",
        ),
        CheckConstraint(
            f"population IS NULL OR population ~ '{CODE_PATTERN}'", name="population_valid"
        ),
        CheckConstraint(
            f"rule_key ~ '{RULE_KEY_PATTERN}' AND length(rule_key) <= 200", name="rule_key_valid"
        ),
        CheckConstraint(_in("value_type", VALUE_TYPES), name="value_type_valid"),
        CheckConstraint(_in("status", VALUE_STATUSES), name="status_valid"),
        CheckConstraint(
            "(status = 'approved') = (approved_at IS NOT NULL)", name="approval_consistent"
        ),
        CheckConstraint(_bounded_text("unit", 32), name="unit_valid"),
        CheckConstraint(
            "length(btrim(source_reference)) BETWEEN 1 AND 500", name="source_reference_valid"
        ),
        CheckConstraint(_bounded_text("notes", 4000), name="notes_valid"),
        Index("ix_clinical_rule_values_set_component", "rule_set_id", "component_code"),
    )

    rule_set_id: Mapped[UUID] = mapped_column(
        ForeignKey("clinical_rule_sets.id", ondelete="RESTRICT"), nullable=False
    )
    rule_key: Mapped[str] = mapped_column(String(200), nullable=False)
    component_code: Mapped[str | None] = mapped_column(String(32))
    population: Mapped[str | None] = mapped_column(String(100))
    value_type: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[dict | list | int | str | bool] = mapped_column(JSONB, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="provisional")
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_accounts.id", ondelete="RESTRICT")
    )

    rule_set: Mapped[ClinicalRuleSet] = relationship(back_populates="values", lazy="raise")
