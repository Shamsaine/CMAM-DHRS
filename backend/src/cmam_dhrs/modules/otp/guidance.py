"""Read-only guidance for the OTP exit, readmission, transfer and follow-up forms (hints only).

Shows staff the provisional guideline values from the clinical rule set in force for
outpatient_care, verbatim, next to the form. No patient id is accepted, no patient data is read
and nothing is compared or applied: the values are never evaluated against a child's data
(decision register P1; the rule set is PROVISIONAL and unapproved, O8 and O22). If no rule set is
in force the list is empty; guidance never blocks an exit or an admission.

This is the single permitted consumer of ``clinical_rules.display.get_values_for_display``
(tests/unit/test_clinical_rules_isolation.py).
"""

from typing import Any, Literal

from pydantic import BaseModel

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.clinical_rules.display import get_values_for_display
from cmam_dhrs.shared.datetime import utc_now

COMPONENT_CODE = "outpatient_care"
TOPICS = {
    "exit": (
        "otp.exits.read",
        (
            "otp.discharge.recovered_criteria",
            "otp.discharge.muac_above_mm",
            "otp.discharge.consecutive_visits",
            "otp.discharge.rutf_sachets",
            "otp.defaulter.consecutive_absences",
            "otp.non_recovered.weeks",
        ),
    ),
    "readmission": (
        "otp.admissions.read",
        ("otp.relapse.window_months", "otp.returned_defaulter.window_months"),
    ),
    # Stage 16: shown beside the transfer form; never evaluated (decision register P13).
    "transfer": (
        "transfers.read",
        (
            "otp.refer_sc.criteria",
            "otp.refer_sc.no_progress_weeks",
            "otp.missing_patient.transfer_days",
        ),
    ),
    # Stage 17: shown beside absences and home visits; never evaluated (P21).
    "follow-up": (
        "otp.visits.read",
        (
            "otp.absence.home_visit_after_consecutive",
            "otp.defaulter.consecutive_absences",
            "otp.home_visit.criteria",
            "otp.missing_patient.transfer_days",
            "otp.returned_defaulter.window_months",
        ),
    ),
}
NOTE = (
    "Provisional guidance from the clinical rule set in force, shown verbatim for reference. "
    "These values were not applied to this child: the system does not choose, suggest or "
    "validate an exit category, a readmission or a transfer from them, and it does not record "
    "an absence, count it against them, mark a child absent, defaulter or missing, or request a "
    "home visit."
)


class GuidanceValue(BaseModel):
    rule_key: str
    value_type: str
    value: Any
    unit: str | None
    status: str
    source_reference: str
    notes: str | None


class OtpGuidance(BaseModel):
    topic: Literal["exit", "readmission", "transfer", "follow-up"]
    component_code: str
    rule_set_code: str | None
    rule_set_status: str | None
    note: str
    values: list[GuidanceValue]


class OtpGuidanceService:
    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)

    async def _require_somewhere(self, user_id, permission):
        """Guidance is global data: the permission held globally or at any location is enough.

        Stage 14 checks clinical_rules.* without a location, which only global grants satisfy;
        OTP staff usually hold site-scoped roles, so here any grant of the topic permission
        qualifies. Without one the request is 403.
        """
        repo = self.access.repo
        if permission in await repo.effective_permissions(user_id):
            return
        if await self.db.scalar(repo.scope_roots(user_id, permission).limit(1)) is not None:
            return
        await self.access.require(user_id, permission)

    async def guidance(self, actor, topic):
        permission, rule_keys = TOPICS[topic]
        async with self.db.begin():
            await self._require_somewhere(actor.user.id, permission)
            found = await get_values_for_display(
                self.db, COMPONENT_CODE, rule_keys, on_date=utc_now().date()
            )
            return OtpGuidance(
                topic=topic,
                component_code=COMPONENT_CODE,
                rule_set_code=found.rule_set_code,
                rule_set_status=found.rule_set_status,
                note=NOTE,
                values=[
                    GuidanceValue(
                        rule_key=value.rule_key,
                        value_type=value.value_type,
                        value=value.value,
                        unit=value.unit,
                        status=value.status,
                        source_reference=value.source_reference,
                        notes=value.notes,
                    )
                    for value in found.values
                ],
            )
