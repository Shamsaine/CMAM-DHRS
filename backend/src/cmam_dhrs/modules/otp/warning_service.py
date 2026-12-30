"""Read-only OTP warnings and the weight-for-height lookup (Stage 18, decision register P31-P46).

Loads one OTP admission's recorded data within the caller's scope, reads the rule values of the
set in force through ``clinical_rules.evaluation.get_values_for_evaluation`` (this module is its
single permitted consumer; tests/unit/test_clinical_rules_isolation.py) and calls the pure
functions of ``warning_checks`` and ``wfh``. Nothing is written: no record, tick, request,
exit or audit event, and no warning content is logged (P31).

Visibility (P45): the warnings need ``otp.visits.read`` with the usual scope; assessment
fields need ``otp.assessments.read``, vitamin A records ``otp.treatments.read`` and refused
transfers ``transfers.read`` at the admission's site, otherwise the dependent check is listed as
``not_visible`` (naming the check only). HIV fields and HIV-related treatment records are never
read, also when the caller may read HIV status: the assessment query selects named
non-HIV columns and the treatment query selects vitamin A records only.

Statements per warnings request (fixed): the access scope checks, the admission, the
permissions at the site, the sex code, the inbound transfer's component, the visits, the
assessment, the vitamin A dates, the refused transfers and the two rule-set statements.
"""

from sqlalchemy import select
from sqlalchemy.orm import aliased

from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.clinical_rules.evaluation import get_values_for_evaluation
from cmam_dhrs.modules.cmam.models import ComponentTransfer, ProgrammeComponent
from cmam_dhrs.modules.otp import warning_checks as checks
from cmam_dhrs.modules.otp import wfh
from cmam_dhrs.modules.otp.models import (
    OtpAdmissionAssessment,
    OtpFollowUpVisit,
    OtpTreatmentRecord,
)
from cmam_dhrs.modules.otp.visits import OtpFollowUpVisitService
from cmam_dhrs.modules.otp.warning_schemas import (
    NotCoveredItem,
    OtpWarnings,
    UncheckedItem,
    WarningItem,
    WfhLookup,
)
from cmam_dhrs.modules.reference_data.models import ReferenceValue
from cmam_dhrs.shared.datetime import utc_now

COMPONENT_CODE = "outpatient_care"
INPATIENT = "inpatient_care"
VISITS_READ = "otp.visits.read"
ADMISSIONS_READ = "otp.admissions.read"
ASSESSMENTS_READ = "otp.assessments.read"
TREATMENTS_READ = "otp.treatments.read"
TRANSFERS_READ = "transfers.read"
VITAMIN_A = "vitamin_a"
REFUSED = "refused"
FROM_SC_SUBTYPE = "from_stabilisation_care"
FROM_INPATIENT_SOURCE = "from_inpatient"
WFH_NOTE = (
    "Band read from the printed 2010 Annex 14 table for the recorded sex (decision register "
    "P32-P34). No numeric z-score is calculated and nothing is recorded; the z-score written on "
    "the card stays as recorded. Provisional guideline value: staff decide."
)


class OtpWarningService:
    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)
        self.visits = OtpFollowUpVisitService(db, settings)

    async def _require_somewhere(self, user_id, permission):
        """Held globally or at any location (as for guidance); otherwise 403."""
        repo = self.access.repo
        if permission in await repo.effective_permissions(user_id):
            return
        if await self.db.scalar(repo.scope_roots(user_id, permission).limit(1)) is not None:
            return
        await self.access.require(user_id, permission)

    async def _rules(self, keys):
        return await get_values_for_evaluation(
            self.db, COMPONENT_CODE, keys, on_date=utc_now().date()
        )

    # Weight-for-height lookup -------------------------------------------------------------

    async def weight_for_height(self, actor, query):
        async with self.db.begin():
            await self._require_somewhere(actor.user.id, ADMISSIONS_READ)
            found = await self._rules(tuple(wfh.TABLE_KEYS.values()))
        tables = {
            key: rule.value for key, rule in found.values.items() if rule.value_type == "table"
        }
        result = wfh.lookup(tables, query.sex, query.height_length_cm, query.weight_kg)
        rule = found.values.get(result.table_key) if result.table_key else None
        return WfhLookup(
            sex=query.sex,
            height_length_cm=query.height_length_cm,
            weight_kg=query.weight_kg,
            rounded_height_cm=result.rounded_height_cm,
            position=result.row.position if result.row else None,
            band=result.band,
            reason=result.reason,
            below_minus_3_kg=result.row.below_minus_3_kg if result.row else None,
            below_minus_2_kg=result.row.below_minus_2_kg if result.row else None,
            median_kg=result.row.median_kg if result.row else None,
            table_rule_key=result.table_key,
            rule_set_code=found.rule_set_code,
            rule_set_status=found.rule_set_status,
            source_reference=rule.source_reference if rule else None,
            note=WFH_NOTE,
        )

    # Warnings -----------------------------------------------------------------------------

    async def _visit_inputs(self, admission_id):
        oedema, rutf, outcome = (
            aliased(ReferenceValue),
            aliased(ReferenceValue),
            aliased(ReferenceValue),
        )
        rows = await self.db.execute(
            select(
                OtpFollowUpVisit,
                oedema.code,
                oedema.label,
                rutf.code,
                rutf.label,
                outcome.code,
            )
            .outerjoin(oedema, oedema.id == OtpFollowUpVisit.bilateral_pitting_oedema_id)
            .outerjoin(rutf, rutf.id == OtpFollowUpVisit.rutf_test_id)
            .outerjoin(outcome, outcome.id == OtpFollowUpVisit.visit_outcome_id)
            .where(OtpFollowUpVisit.otp_admission_id == admission_id)
            .order_by(OtpFollowUpVisit.created_at, OtpFollowUpVisit.id)
        )
        return [
            checks.VisitInput(
                visit_date=visit.visit_date,
                created_order=order,
                outcome_code=outcome_code,
                weight_kg=visit.weight_kg,
                muac_mm=visit.muac_mm,
                oedema_code=oedema_code,
                oedema_label=oedema_label,
                height_cm=visit.height_length_cm,
                wfh_value=visit.wfh_value,
                wfh_standard=visit.wfh_reference_standard,
                weight_loss=visit.weight_loss,
                no_weight_change=visit.no_weight_change,
                temperature_c=visit.temperature_c,
                respiratory_rate=visit.respiratory_rate_per_min,
                dehydrated=visit.dehydrated,
                palmar_pallor=visit.palmar_pallor_anaemia,
                rutf_test_code=rutf_code,
                rutf_test_label=rutf_label,
            )
            for order, (visit, oedema_code, oedema_label, rutf_code, rutf_label, outcome_code) in (
                enumerate(rows)
            )
        ]

    async def _assessment(self, admission_id):
        """Named non-HIV columns only."""
        band, dehydration = aliased(ReferenceValue), aliased(ReferenceValue)
        row = (
            await self.db.execute(
                select(
                    OtpAdmissionAssessment.temperature_c,
                    OtpAdmissionAssessment.respiration_rate_per_min,
                    band.code,
                    dehydration.code,
                    OtpAdmissionAssessment.chest_indrawing,
                )
                .outerjoin(band, band.id == OtpAdmissionAssessment.respiration_rate_band_id)
                .outerjoin(dehydration, dehydration.id == OtpAdmissionAssessment.dehydration_id)
                .where(OtpAdmissionAssessment.otp_admission_id == admission_id)
            )
        ).first()
        if row is None:
            return None
        temperature, rate, band_code, dehydration_code, chest = row
        return checks.AssessmentInput(
            temperature_c=temperature,
            respiratory_rate=rate,
            respiration_band_code=band_code,
            dehydration_code=dehydration_code,
            chest_indrawing=chest,
        )

    async def _vitamin_a_dates(self, admission_id):
        return tuple(
            await self.db.scalars(
                select(OtpTreatmentRecord.given_on)
                .join(ReferenceValue, ReferenceValue.id == OtpTreatmentRecord.medication_id)
                .where(
                    OtpTreatmentRecord.otp_admission_id == admission_id,
                    ReferenceValue.code == VITAMIN_A,
                )
            )
        )

    async def _refused_sc_dates(self, enrollment_id):
        return tuple(
            await self.db.scalars(
                select(ComponentTransfer.transfer_date)
                .join(
                    ProgrammeComponent, ProgrammeComponent.id == ComponentTransfer.to_component_id
                )
                .where(
                    ComponentTransfer.source_enrollment_id == enrollment_id,
                    ComponentTransfer.status == REFUSED,
                    ProgrammeComponent.code == INPATIENT,
                )
            )
        )

    async def _inbound_from_sc(self, admission):
        if admission.inbound_transfer_id is None:
            return False
        code = await self.db.scalar(
            select(ProgrammeComponent.code)
            .join(ComponentTransfer, ComponentTransfer.from_component_id == ProgrammeComponent.id)
            .where(ComponentTransfer.id == admission.inbound_transfer_id)
        )
        return code == INPATIENT

    @staticmethod
    def _code(choice):
        return choice.code if choice is not None else None

    async def warnings(self, actor, admission_id):
        async with self.db.begin():
            row = await self.visits.visible_admission(actor.user.id, admission_id, VISITS_READ)
            admission, enrollment, _episode, patient, _component, location = row
            today = utc_now().date()
            if enrollment.ended_on is not None:
                return OtpWarnings(
                    otp_admission_id=admission.id,
                    enrollment_status="ended",
                    evaluated_on=today,
                    rule_set_code=None,
                    rule_set_status=None,
                    note=checks.ENDED_NOTE,
                    facts=None,
                    warnings=[],
                    cannot_be_checked=[],
                    checked_without_warning=[],
                    not_covered=[],
                )
            permissions = set(
                await self.access.repo.effective_permissions(actor.user.id, location.id)
            )
            assessment_visible = ASSESSMENTS_READ in permissions
            treatments_visible = TREATMENTS_READ in permissions
            transfers_visible = TRANSFERS_READ in permissions
            visits = await self._visit_inputs(admission.id)
            assessment = await self._assessment(admission.id) if assessment_visible else None
            vitamin_a = await self._vitamin_a_dates(admission.id) if treatments_visible else ()
            refused = await self._refused_sc_dates(enrollment.id) if transfers_visible else ()
            inbound_from_sc = await self._inbound_from_sc(admission)
            found = await self._rules(checks.RULE_KEYS)
        subtype = self._code(admission.entry_subtype)
        source = self._code(admission.referral_source)
        if inbound_from_sc or subtype == FROM_SC_SUBTYPE or source == FROM_INPATIENT_SOURCE:
            from_sc = True
        elif subtype is None and source is None:
            from_sc = None
        else:
            from_sc = False
        oedema = admission.bilateral_pitting_oedema
        card = checks.AdmissionCard(
            admission_date=enrollment.enrolled_on,
            weight_kg=admission.weight_kg,
            muac_mm=admission.muac_mm,
            oedema_code=self._code(oedema),
            oedema_label=oedema.label if oedema is not None else None,
            height_cm=admission.height_length_cm,
            wfh_value=admission.wfh_value,
            wfh_standard=admission.wfh_reference_standard,
        )
        context = checks.Context(
            evaluated_on=today,
            series=checks.build_series(card, visits),
            sex=self._code(patient.sex),
            date_of_birth=patient.date_of_birth,
            age_months_at_admission=admission.age_months,
            criterion_muac=admission.admission_criterion_muac,
            criterion_oedema=admission.admission_criterion_oedema,
            criterion_wfh=admission.admission_criterion_wfh,
            entry_category=self._code(admission.entry_category),
            entry_subtype=subtype,
            from_sc=from_sc,
            assessment_visible=assessment_visible,
            assessment=assessment,
            treatments_visible=treatments_visible,
            vitamin_a_dates=vitamin_a,
            transfers_visible=transfers_visible,
            refused_sc_dates=refused,
        )
        result = checks.evaluate(context, found.values)
        return OtpWarnings(
            otp_admission_id=admission.id,
            enrollment_status="active",
            evaluated_on=today,
            rule_set_code=found.rule_set_code,
            rule_set_status=found.rule_set_status,
            note=checks.NOTE,
            facts=result.facts,
            warnings=[
                WarningItem(
                    code=item.code,
                    action=item.action,
                    message=item.message,
                    values=item.values,
                    rule_keys=list(item.rule_keys),
                    source_reference=item.source_reference,
                    flags=item.flags,
                )
                for item in result.warnings
            ],
            cannot_be_checked=[
                UncheckedItem(code=item.code, reason=item.reason)
                for item in result.cannot_be_checked
            ],
            checked_without_warning=result.checked_without_warning,
            not_covered=[NotCoveredItem(**item) for item in checks.NOT_COVERED],
        )
