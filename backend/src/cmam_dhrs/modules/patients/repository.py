from sqlalchemy import select
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.patients.models import Patient, PatientCaregiver


def patient_query():
    return select(Patient).options(
        joinedload(Patient.sex), joinedload(Patient.registration_location)
    )


def relationships_query(patient_id, include_ended=False):
    query = select(PatientCaregiver).where(PatientCaregiver.patient_id == patient_id)
    if not include_ended:
        query = query.where(PatientCaregiver.ended_at.is_(None))
    return query.options(joinedload(PatientCaregiver.caregiver)).order_by(
        PatientCaregiver.linked_at, PatientCaregiver.id
    )
