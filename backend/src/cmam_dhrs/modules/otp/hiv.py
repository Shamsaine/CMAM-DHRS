"""HIV status gating for OTP assessments and treatment records.

HIV test date and result, ART and cotrimoxazole prophylaxis are visible and writable only with
``otp.hiv_status.read`` at the admission's site (decision register O6 keeps the wider policy open).
Without it the fields are omitted from responses (never sent as null), HIV-sensitive treatment
records are left out of lists and answer 404, and writes are refused with 403. These values are
never put in audit metadata, logs or error messages.
"""

from cmam_dhrs.modules.otp.exceptions import otp_error

HIV_PERMISSION = "otp.hiv_status.read"
# Assessment API fields gated by HIV_PERMISSION (on_tb_therapy is not gated).
HIV_ASSESSMENT_FIELDS = (
    "hiv_test_date",
    "hiv_test_result_code",
    "on_art",
    "on_cotrimoxazole_prophylaxis",
)
# Treatment medication codes whose existence discloses HIV status.
HIV_MEDICATION_CODES = frozenset({"art", "cotrimoxazole_prophylaxis"})


async def can_read_hiv(access, user_id, location_id):
    """Check inside the caller's transaction (AccessService.has_permission opens its own)."""
    return HIV_PERMISSION in await access.repo.effective_permissions(user_id, location_id)


def hiv_forbidden():
    return otp_error(
        "OTP_HIV_STATUS_FORBIDDEN",
        "Recording HIV status requires the otp.hiv_status.read permission at this site.",
        403,
    )
