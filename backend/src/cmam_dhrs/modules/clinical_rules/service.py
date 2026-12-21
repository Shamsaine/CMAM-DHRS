from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.clinical_rules.models import (
    IN_FORCE_STATUSES,
    ClinicalRuleSet,
    ClinicalRuleValue,
)
from cmam_dhrs.modules.clinical_rules.schemas import (
    RuleSetCreate,
    RuleSetDetail,
    RuleSetFilters,
    RuleSetPage,
    RuleSetSummary,
    RuleValueFilters,
    RuleValuePatch,
    RuleValueView,
    VersionToken,
    validate_rule_value,
)
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

READ = "clinical_rules.read"
MANAGE = "clinical_rules.manage"
APPROVE = "clinical_rules.approve"
EDITABLE_SET_STATUSES = ("draft", "provisional")
VALUE_COPY_FIELDS = (
    "rule_key",
    "component_code",
    "population",
    "value_type",
    "value",
    "unit",
    "source_reference",
    "notes",
)


def rule_error(code, message, status=409):
    return ApplicationError(code, message, status_code=status)


def _escape_like(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ClinicalRuleService:
    """Governed, versioned clinical reference values. Rule sets are global (not location scoped).

    Governance: approved sets and approved values are immutable; at most one provisional or
    approved set per family is in force for any date (checked under a per-family advisory lock);
    approving needs clinical_rules.approve; nothing is hard-deleted (sets are retired).
    No other module reads these values in Stage 14.
    """

    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.audit = AuditService(db)

    # Loading -------------------------------------------------------------------------------

    async def _set(self, rule_set_id, *, lock=False):
        query = select(ClinicalRuleSet).where(ClinicalRuleSet.id == rule_set_id)
        if lock:
            query = query.with_for_update()
        rule_set = await self.db.scalar(query.execution_options(populate_existing=True))
        if rule_set is None:
            raise rule_error("CLINICAL_RULE_SET_NOT_FOUND", "Clinical rule set not found.", 404)
        return rule_set

    async def _value(self, rule_set_id, rule_key, *, lock=False):
        query = select(ClinicalRuleValue).where(
            ClinicalRuleValue.rule_key == rule_key, ClinicalRuleValue.rule_set_id == rule_set_id
        )
        if lock:
            query = query.with_for_update()
        value = await self.db.scalar(query.execution_options(populate_existing=True))
        if value is None:
            raise rule_error("CLINICAL_RULE_VALUE_NOT_FOUND", "Clinical rule value not found.", 404)
        return value

    async def _values(self, rule_set_id, filters: RuleValueFilters | None = None):
        conditions = [ClinicalRuleValue.rule_set_id == rule_set_id]
        if filters is not None and filters.component_code is not None:
            # A component's values include the values that apply to every component (null).
            conditions.append(
                or_(
                    ClinicalRuleValue.component_code == filters.component_code,
                    ClinicalRuleValue.component_code.is_(None),
                )
            )
        if filters is not None and filters.rule_key_prefix:
            conditions.append(
                ClinicalRuleValue.rule_key.like(
                    _escape_like(filters.rule_key_prefix) + "%", escape="\\"
                )
            )
        return list(
            await self.db.scalars(
                select(ClinicalRuleValue)
                .where(*conditions)
                .order_by(ClinicalRuleValue.rule_key)
                .execution_options(populate_existing=True)
            )
        )

    @staticmethod
    def _summary(rule_set):
        return RuleSetSummary.model_validate(rule_set, from_attributes=True)

    async def _detail(self, rule_set, filters=None):
        return RuleSetDetail(
            **self._summary(rule_set).model_dump(),
            values=[
                RuleValueView.model_validate(value, from_attributes=True)
                for value in await self._values(rule_set.id, filters)
            ],
        )

    @staticmethod
    def _check_version(record, token, code):
        if record.updated_at != token:
            raise rule_error(code, "The record changed after it was read. Reload it and retry.")

    @staticmethod
    def _require_editable(rule_set):
        if rule_set.status not in EDITABLE_SET_STATUSES:
            raise rule_error(
                "CLINICAL_RULE_SET_IMMUTABLE",
                f"A {rule_set.status} clinical rule set cannot be changed.",
            )

    async def _audit(self, code, actor, rule_set, **extra):
        # Minimal metadata: identifiers, codes and status only; no rule values or notes.
        await self.audit.record_event(
            code,
            actor_user_id=actor.user.id,
            resource_type="clinical_rule_set",
            resource_id=rule_set.id,
            details={
                "clinical_rule_set_id": str(rule_set.id),
                "rule_set_code": rule_set.code,
                "family_code": rule_set.family_code,
                **extra,
            },
        )

    # Reads ---------------------------------------------------------------------------------

    async def list_sets(self, actor, pagination: PaginationParams, filters: RuleSetFilters):
        async with self.db.begin():
            await self.access.require(actor.user.id, READ)
            conditions = []
            if filters.family_code is not None:
                conditions.append(ClinicalRuleSet.family_code == filters.family_code)
            if filters.status is not None:
                conditions.append(ClinicalRuleSet.status == filters.status)
            total = await self.db.scalar(select(func.count(ClinicalRuleSet.id)).where(*conditions))
            sets = await self.db.scalars(
                select(ClinicalRuleSet)
                .where(*conditions)
                .order_by(
                    ClinicalRuleSet.family_code,
                    ClinicalRuleSet.effective_from.desc(),
                    ClinicalRuleSet.code,
                )
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
            return RuleSetPage(
                items=[self._summary(rule_set) for rule_set in sets],
                total=total,
                **pagination.model_dump(),
            )

    async def detail(self, actor, rule_set_id, filters: RuleValueFilters):
        async with self.db.begin():
            await self.access.require(actor.user.id, READ)
            return await self._detail(await self._set(rule_set_id), filters)

    async def value_detail(self, actor, rule_set_id, rule_key):
        async with self.db.begin():
            await self.access.require(actor.user.id, READ)
            await self._set(rule_set_id)
            value = await self._value(rule_set_id, rule_key)
            return RuleValueView.model_validate(value, from_attributes=True)

    # Writes --------------------------------------------------------------------------------

    async def create_draft(self, actor, body: RuleSetCreate):
        async with self.access.scoped_mutation(actor):
            await self.access.require(actor.user.id, MANAGE)
            rule_set = ClinicalRuleSet(
                status="draft",
                created_by_user_id=actor.user.id,
                cloned_from_rule_set_id=body.clone_from_rule_set_id,
                **body.model_dump(exclude={"values", "clone_from_rule_set_id"}),
            )
            values = []
            if body.clone_from_rule_set_id is not None:
                source = await self._set(body.clone_from_rule_set_id)
                values = [
                    {field: getattr(value, field) for field in VALUE_COPY_FIELDS}
                    for value in await self._values(source.id)
                ]
            cloned = {value["rule_key"] for value in values}
            for value in body.values:
                if value.rule_key in cloned:
                    raise rule_error(
                        "CLINICAL_RULE_VALUE_DUPLICATE",
                        f"{value.rule_key} is already in the cloned set;"
                        " change it with PATCH after creating the draft.",
                    )
                values.append(value.model_dump())
            self.db.add(rule_set)
            try:
                await self.db.flush()
            except IntegrityError as error:
                raise rule_error(
                    "CLINICAL_RULE_SET_CODE_EXISTS", "A clinical rule set with this code exists."
                ) from error
            self.db.add_all(
                ClinicalRuleValue(rule_set_id=rule_set.id, status="provisional", **value)
                for value in values
            )
            await self.db.flush()
            await self._audit(
                EventCode.CLINICAL_RULES_SET_CREATED,
                actor,
                rule_set,
                status="draft",
                value_count=len(values),
                cloned_from_rule_set_id=(
                    str(body.clone_from_rule_set_id) if body.clone_from_rule_set_id else None
                ),
            )
            return await self._detail(await self._set(rule_set.id))

    async def update_value(self, actor, rule_set_id, rule_key, body: RuleValuePatch):
        async with self.access.scoped_mutation(actor):
            await self.access.require(actor.user.id, MANAGE)
            rule_set = await self._set(rule_set_id, lock=True)
            self._require_editable(rule_set)
            value = await self._value(rule_set_id, rule_key, lock=True)
            if value.status == "approved":
                raise rule_error(
                    "CLINICAL_RULE_VALUE_IMMUTABLE", "An approved clinical rule value is frozen."
                )
            self._check_version(value, body.expected_updated_at, "CLINICAL_RULE_VERSION_CONFLICT")
            changes = body.model_dump(exclude_unset=True)
            changes.pop("expected_updated_at")
            merged = {
                field: changes.get(field, getattr(value, field))
                for field in ("value_type", "value", "unit")
            }
            try:
                validate_rule_value(merged["value_type"], merged["value"], merged["unit"])
            except ValueError as error:
                raise rule_error("CLINICAL_RULE_VALUE_INVALID", str(error), 400) from error
            changed_fields = sorted(
                field for field, new in changes.items() if getattr(value, field) != new
            )
            if not changed_fields:
                return RuleValueView.model_validate(value, from_attributes=True)
            for field in changed_fields:
                setattr(value, field, changes[field])
            value.updated_at = utc_now()
            await self.db.flush()
            await self._audit(
                EventCode.CLINICAL_RULES_VALUE_UPDATED,
                actor,
                rule_set,
                clinical_rule_value_id=str(value.id),
                component_code=value.component_code,
                rule_key=value.rule_key,
                changed_fields=changed_fields,
            )
            return RuleValueView.model_validate(
                await self._value(rule_set_id, rule_key), from_attributes=True
            )

    async def approve_value(self, actor, rule_set_id, rule_key, body: VersionToken):
        async with self.access.scoped_mutation(actor):
            await self.access.require(actor.user.id, APPROVE)
            rule_set = await self._set(rule_set_id, lock=True)
            self._require_editable(rule_set)
            value = await self._value(rule_set_id, rule_key, lock=True)
            self._check_version(value, body.expected_updated_at, "CLINICAL_RULE_VERSION_CONFLICT")
            if value.status == "approved":
                raise rule_error(
                    "CLINICAL_RULE_VALUE_ALREADY_APPROVED", "This value is already approved."
                )
            previous = value.status
            now = utc_now()
            value.status, value.approved_at, value.approved_by_user_id = (
                "approved",
                now,
                actor.user.id,
            )
            value.updated_at = now
            await self.db.flush()
            await self._audit(
                EventCode.CLINICAL_RULES_VALUE_APPROVED,
                actor,
                rule_set,
                clinical_rule_value_id=str(value.id),
                component_code=value.component_code,
                rule_key=value.rule_key,
                previous_status=previous,
            )
            return RuleValueView.model_validate(
                await self._value(rule_set_id, rule_key), from_attributes=True
            )

    async def _lock_family(self, family_code):
        await self.db.execute(select(func.pg_advisory_xact_lock(func.hashtext(family_code))))

    async def _overlapping_in_force(self, rule_set):
        far_future = func.date("9999-12-31")
        return await self.db.scalar(
            select(ClinicalRuleSet.code)
            .where(
                ClinicalRuleSet.family_code == rule_set.family_code,
                ClinicalRuleSet.id != rule_set.id,
                ClinicalRuleSet.status.in_(IN_FORCE_STATUSES),
                ClinicalRuleSet.effective_from <= (rule_set.effective_to or far_future),
                or_(
                    ClinicalRuleSet.effective_to.is_(None),
                    ClinicalRuleSet.effective_to >= rule_set.effective_from,
                ),
            )
            .order_by(ClinicalRuleSet.code)
            .limit(1)
        )

    async def approve_set(self, actor, rule_set_id, body: VersionToken):
        async with self.access.scoped_mutation(actor):
            await self.access.require(actor.user.id, APPROVE)
            probe = await self._set(rule_set_id)
            await self._lock_family(probe.family_code)
            rule_set = await self._set(rule_set_id, lock=True)
            self._require_editable(rule_set)
            self._check_version(
                rule_set, body.expected_updated_at, "CLINICAL_RULE_VERSION_CONFLICT"
            )
            values = await self._values(rule_set.id)
            if not values:
                raise rule_error(
                    "CLINICAL_RULE_SET_EMPTY", "A clinical rule set needs values to be approved."
                )
            pending = sum(value.status != "approved" for value in values)
            if pending:
                raise rule_error(
                    "CLINICAL_RULE_SET_VALUES_UNAPPROVED",
                    f"{pending} value(s) in this set are not approved yet.",
                )
            overlap = await self._overlapping_in_force(rule_set)
            if overlap is not None:
                raise rule_error(
                    "CLINICAL_RULE_SET_OVERLAP",
                    f"Rule set {overlap} of the same family is in force for overlapping dates;"
                    " retire it first.",
                )
            previous = rule_set.status
            now = utc_now()
            rule_set.status, rule_set.approved_at = "approved", now
            rule_set.approved_by_user_id, rule_set.updated_at = actor.user.id, now
            await self.db.flush()
            await self._audit(
                EventCode.CLINICAL_RULES_SET_APPROVED, actor, rule_set, previous_status=previous
            )
            return await self._detail(await self._set(rule_set.id))

    async def retire_set(self, actor, rule_set_id, body: VersionToken):
        async with self.access.scoped_mutation(actor):
            await self.access.require(actor.user.id, APPROVE)
            rule_set = await self._set(rule_set_id, lock=True)
            if rule_set.status == "retired":
                raise rule_error(
                    "CLINICAL_RULE_SET_ALREADY_RETIRED", "This clinical rule set is retired."
                )
            self._check_version(
                rule_set, body.expected_updated_at, "CLINICAL_RULE_VERSION_CONFLICT"
            )
            previous = rule_set.status
            now = utc_now()
            rule_set.status, rule_set.retired_at = "retired", now
            rule_set.retired_by_user_id, rule_set.updated_at = actor.user.id, now
            await self.db.flush()
            await self._audit(
                EventCode.CLINICAL_RULES_SET_RETIRED, actor, rule_set, previous_status=previous
            )
            return await self._detail(await self._set(rule_set.id))
