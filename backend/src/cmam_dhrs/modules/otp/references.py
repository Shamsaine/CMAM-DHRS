"""Resolve OTP coded fields against controlled system reference sets, per form version."""

from sqlalchemy import select

from cmam_dhrs.modules.otp.exceptions import otp_error
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue


def choice(value):
    return {"code": value.code, "label": value.label} if value is not None else None


async def resolve_reference(db, field, code, set_code, form_version=None):
    """Return the active value ``code`` of system set ``set_code`` or raise a 400 error.

    ``set_code`` is None when the field has no value list on ``form_version``. Error messages
    name only the field and the set, never the submitted value.
    """
    if code is None:
        return None
    if set_code is None:
        raise otp_error(
            "OTP_FIELD_NOT_ON_FORM_VERSION",
            f"These fields are not on the {form_version} form: {field}.",
            400,
        )
    value = await db.scalar(
        select(ReferenceValue)
        .join(ReferenceSet, ReferenceSet.id == ReferenceValue.reference_set_id)
        .where(
            ReferenceSet.code == set_code,
            ReferenceSet.is_system.is_(True),
            ReferenceSet.is_active.is_(True),
            ReferenceValue.code == code,
            ReferenceValue.is_active.is_(True),
        )
    )
    if value is None:
        raise otp_error(
            "OTP_REFERENCE_VALUE_INVALID",
            f"Select an active value from the {set_code} reference set for {field}.",
            400,
        )
    return value
