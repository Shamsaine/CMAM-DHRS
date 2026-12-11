from sqlalchemy import and_, case, false, or_, select

from cmam_dhrs.modules.patients.models import Caregiver, Patient, PatientCaregiver
from cmam_dhrs.modules.patients.normalization import normalize_name, normalize_phone
from cmam_dhrs.modules.patients.repository import patient_query
from cmam_dhrs.modules.patients.schemas import DuplicateCandidate, DuplicateResult, PatientSummary

CANDIDATE_LIMIT = 25


def duplicate_query(predicate, identity, sex_id, caregiver=None):
    first = Patient.first_name_normalized == normalize_name(identity.first_name)
    last = Patient.last_name_normalized == normalize_name(identity.last_name)
    dob = (
        Patient.date_of_birth == identity.date_of_birth
        if identity.date_of_birth is not None
        else false()
    )
    contact = (
        select(PatientCaregiver.id)
        .join(Caregiver, Caregiver.id == PatientCaregiver.caregiver_id)
        .where(PatientCaregiver.patient_id == Patient.id, PatientCaregiver.ended_at.is_(None))
    )
    phone = (
        contact.where(
            Caregiver.phone_normalized == normalize_phone(caregiver.phone_number)
        ).exists()
        if caregiver and caregiver.phone_number
        else false()
    )
    contact_name = (
        contact.where(
            Caregiver.first_name_normalized == normalize_name(caregiver.first_name),
            Caregiver.last_name_normalized == normalize_name(caregiver.last_name),
        ).exists()
        if caregiver
        else false()
    )
    full_name = and_(first, last)
    strong = and_(full_name, or_(dob, phone))
    eligible = or_(full_name, and_(or_(first, last), or_(dob, phone, contact_name)))
    signals = {
        "same_first_name": first,
        "same_last_name": last,
        "same_middle_name": (
            Patient.middle_name_normalized == normalize_name(identity.middle_name)
            if identity.middle_name
            else false()
        ),
        "same_date_of_birth": dob,
        "same_caregiver_phone": phone,
        "same_caregiver_name": contact_name,
        "same_sex": Patient.sex_reference_value_id == sex_id if sex_id else false(),
        "different_sex": (
            and_(
                Patient.sex_reference_value_id.is_not(None),
                Patient.sex_reference_value_id != sex_id,
            )
            if sex_id
            else false()
        ),
    }
    return (
        patient_query()
        .add_columns(strong.label("strong"), *(value.label(key) for key, value in signals.items()))
        .where(predicate, eligible)
        .order_by(case((strong, 0), else_=1), Patient.created_at.desc(), Patient.id.desc())
        .limit(CANDIDATE_LIMIT + 1)
    )


async def find_candidates(db, predicate, identity, sex_id, caregiver=None):
    rows = (await db.execute(duplicate_query(predicate, identity, sex_id, caregiver))).all()
    return DuplicateResult(
        candidates=[
            DuplicateCandidate(
                patient=PatientSummary.model_validate(row.Patient),
                match_level="strong" if row.strong else "possible",
                reasons=[
                    key
                    for key, value in row._mapping.items()
                    if key not in {"Patient", "strong"} and value
                ],
            )
            for row in rows[:CANDIDATE_LIMIT]
        ],
        has_more=len(rows) > CANDIDATE_LIMIT,
    )
