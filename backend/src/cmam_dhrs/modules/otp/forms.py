"""OTP source-form versions and the value lists each version uses.

Nigerian sources are authoritative (decision register D4). The Ethiopian card that Stage 14 kept as
a frozen legacy version was removed completely in Stage 15 (decision D6). The versioning mechanism
stays: every admission records its ``form_version`` and every coded field resolves against the
value list of that version, so a revised Nigerian card (for example after a 2020 IMAM update, O8)
or the future TSFP card can be added as a new version. See
docs/source_forms/NG-OTP-Card-Annex6-mapping.md.
"""

from cmam_dhrs.modules.otp.exceptions import otp_error

NIGERIAN = "ng_fmoh_2010_annex6_otp_card"
FORM_VERSIONS = (NIGERIAN,)
CURRENT = NIGERIAN

# Admission API field -> (model relationship, reference set per form version).
ADMISSION_REFERENCES = {
    "referral_source_code": ("referral_source", {NIGERIAN: "ng_otp_referral_source"}),
    "bilateral_pitting_oedema_code": (
        "bilateral_pitting_oedema",
        {NIGERIAN: "ng_otp_oedema_grade"},
    ),
    "entry_category_code": ("entry_category", {NIGERIAN: "ng_otp_entry_category"}),
    "entry_subtype_code": ("entry_subtype", {NIGERIAN: "ng_otp_entry_subtype"}),
}
# Table 4.2 (2010, p.36) states which admission sub-types are new and which are old cases.
ENTRY_SUBTYPE_CATEGORY = {
    "new_admission": "new_case",
    "relapse": "new_case",
    "from_stabilisation_care": "old_case",
    "transfer_from_other_otp": "old_case",
    "returned_defaulter": "old_case",
}
# Stage 16: an admission that receives a transferred child is an old case whose sub-type follows
# the component the child came from (Table 4.2, 2010 p.36).
INBOUND_ENTRY_CATEGORY = "old_case"
INBOUND_ENTRY_SUBTYPE = {
    "inpatient_care": "from_stabilisation_care",
    "outpatient_care": "transfer_from_other_otp",
}
VISIT_REFERENCES = {
    "bilateral_pitting_oedema_code": (
        "bilateral_pitting_oedema",
        {NIGERIAN: "ng_otp_oedema_grade"},
    ),
    "rutf_test_code": ("rutf_test", {NIGERIAN: "ng_otp_rutf_test"}),
    "visit_outcome_code": ("visit_outcome", {NIGERIAN: "ng_otp_visit_outcome"}),
}


def require_form_version(form_version):
    """Only the versions in FORM_VERSIONS can be recorded (400, never echoing the value)."""
    if form_version not in FORM_VERSIONS:
        raise otp_error(
            "OTP_FORM_VERSION_INVALID",
            f"OTP admissions are recorded on the Nigerian OTP card ({CURRENT}).",
            400,
        )
