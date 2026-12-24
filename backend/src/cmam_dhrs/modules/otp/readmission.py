"""OTP readmission rules (Stage 15): source definitions only, never thresholds.

Table 4.2 and its notes (FMoH CMAM 2010, p.36-37) define a relapse as a child previously
discharged recovered and a returned defaulter as a child who previously defaulted. Those
definitions are enforced when a readmission is linked to the earlier admission. The 2-month
windows and the admission criteria are not checked here (guidance only, Stage 17 advisory).
The card ticks (card_readmission, card_relapse, card_defaulter) stay record-only (P5).
"""

from sqlalchemy import func, select

from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment
from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.otp.models import OtpAdmission, OtpExitRecord
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.reference_data.models import ReferenceValue

# Entry sub-type code -> the exit category its linked earlier admission must have.
REQUIRED_PREVIOUS_EXIT = {"relapse": "recovered", "returned_defaulter": "defaulter"}


def patient_admissions(patient_id):
    """Every OTP admission id of a Patient (all sites, ignoring read scope)."""
    return (
        select(OtpAdmission.id)
        .join(ComponentEnrollment, ComponentEnrollment.id == OtpAdmission.component_enrollment_id)
        .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
        .where(CmamEpisode.patient_id == patient_id)
    )


async def latest_exit_date(db, patient_id, *, exclude_admission_id=None):
    query = select(func.max(OtpExitRecord.exit_date)).where(
        OtpExitRecord.otp_admission_id.in_(patient_admissions(patient_id))
    )
    if exclude_admission_id is not None:
        query = query.where(OtpExitRecord.otp_admission_id != exclude_admission_id)
    return await db.scalar(query)


async def check_admission_after_previous_exit(db, patient_id, admission_date):
    latest = await latest_exit_date(db, patient_id)
    if latest is not None and admission_date < latest:
        raise otp_error(
            "OTP_ADMISSION_BEFORE_PREVIOUS_EXIT",
            "A new OTP admission cannot precede the exit date of the Patient's earlier OTP "
            "admission.",
            400,
        )


def _invalid_previous():
    return otp_error(
        "OTP_PREVIOUS_ADMISSION_INVALID",
        "previous_otp_admission_id must be another readable OTP admission of the same Patient "
        "that has an exit.",
        400,
    )


async def check_previous_link(
    db, *, patient_id, admission_id, admission_date, previous_id, subtype_code, read_predicates
):
    """Validate the readmission link; a hidden admission is indistinguishable from a missing one.

    The linked admission must be another readable OTP admission of the same Patient whose exit
    is on or before this admission's date (a link never points forward in time).
    """
    if previous_id is None:
        return
    if previous_id == admission_id:
        raise _invalid_previous()
    patient_predicate, location_predicate = read_predicates
    row = (
        await db.execute(
            select(CmamEpisode.patient_id, ReferenceValue.code, OtpExitRecord.exit_date)
            .select_from(OtpAdmission)
            .join(
                ComponentEnrollment, ComponentEnrollment.id == OtpAdmission.component_enrollment_id
            )
            .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
            .join(OtpExitRecord, OtpExitRecord.otp_admission_id == OtpAdmission.id)
            .join(ReferenceValue, ReferenceValue.id == OtpExitRecord.exit_category_id)
            .join(Patient, Patient.id == CmamEpisode.patient_id)
            .where(OtpAdmission.id == previous_id, patient_predicate, location_predicate)
        )
    ).first()
    if row is None or row[0] != patient_id or row[2] > admission_date:
        raise _invalid_previous()
    required = REQUIRED_PREVIOUS_EXIT.get(subtype_code)
    if required is not None and row[1] != required:
        raise otp_error(
            "OTP_PREVIOUS_EXIT_CATEGORY_MISMATCH",
            "The linked admission's exit category does not match the entry sub-type: a relapse "
            "follows a recovered discharge and a returned defaulter follows a defaulter exit "
            "(Table 4.2).",
            400,
        )
