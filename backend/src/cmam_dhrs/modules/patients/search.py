from sqlalchemy import or_

from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.patients.normalization import normalize_name


def apply_filters(query, filters, sex_id=None):
    if filters.q is not None:
        # Each normalized word must occur literally in at least one name component.
        for word in normalize_name(filters.q).split():
            query = query.where(
                or_(
                    *[
                        column.contains(word, autoescape=True)
                        for column in (
                            Patient.first_name_normalized,
                            Patient.middle_name_normalized,
                            Patient.last_name_normalized,
                        )
                    ]
                )
            )
    for field in ("first_name", "last_name"):
        value = getattr(filters, field)
        if value is not None:
            query = query.where(getattr(Patient, field + "_normalized") == normalize_name(value))
    if filters.sex_code is not None:
        query = query.where(Patient.sex_reference_value_id == sex_id)
    for field in ("date_of_birth", "registration_location_id"):
        value = getattr(filters, field)
        if value is not None:
            query = query.where(getattr(Patient, field) == value)
    return query.order_by(Patient.created_at.desc(), Patient.id.desc())
