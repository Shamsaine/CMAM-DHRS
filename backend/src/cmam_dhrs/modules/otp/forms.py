"""OTP source-form versions and the fields and value lists each version supports.

Nigerian sources are authoritative (decision register D4). The Ethiopian card is kept only as a
frozen legacy version so records captured on it stay readable and correctable with their original
value lists. Nothing new is added to it. See docs/source_forms/NG-OTP-Card-Annex6-mapping.md.
"""

from cmam_dhrs.modules.otp.exceptions import otp_error

LEGACY = "et_otp_treatment_followup_card"
NIGERIAN = "ng_fmoh_2010_annex6_otp_card"
FORM_VERSIONS = (LEGACY, NIGERIAN)
CURRENT = NIGERIAN
RETIRED = frozenset({LEGACY})

# Admission fields present on only one card. Every other admission field is on both.
ADMISSION_ONLY_ON = {
    LEGACY: frozenset(
        {
            "referrer_name",
            "admission_type_code",
            "admission_route_code",
            "readmission_relapse",
            "additional_information",
            "admission_criterion_other",
        }
    ),
    NIGERIAN: frozenset(
        {
            "wfh_value",
            "wfh_reference_standard",
            "card_readmission",
            "card_relapse",
            "card_defaulter",
            "entry_category_code",
            "entry_subtype_code",
            "community_health_worker_name",
        }
    ),
}
# Admission API field -> (model relationship, reference set per form version).
ADMISSION_REFERENCES = {
    "referral_source_code": (
        "referral_source",
        {LEGACY: "otp_referral_source", NIGERIAN: "ng_otp_referral_source"},
    ),
    "admission_type_code": ("admission_type", {LEGACY: "otp_admission_type"}),
    "admission_route_code": ("admission_route", {LEGACY: "otp_admission_route"}),
    "bilateral_pitting_oedema_code": (
        "bilateral_pitting_oedema",
        {LEGACY: "otp_bilateral_pitting_oedema", NIGERIAN: "ng_otp_oedema_grade"},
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

VISIT_ONLY_ON = {
    LEGACY: frozenset(
        {
            "week_number",
            "anaemia_palmar_pallor_as_recorded",
            "skin_infection",
            "action_needed",
            "other_medication",
        }
    ),
    NIGERIAN: frozenset(
        {
            "visit_number",
            "wfh_value",
            "wfh_reference_standard",
            "weight_loss",
            "no_weight_change",
            "palmar_pallor_anaemia",
            "superficial_infection",
            "action_medication_required",
            "action_medication_details",
            "rutf_sachets_dispensed",
        }
    ),
}
VISIT_REFERENCES = {
    "bilateral_pitting_oedema_code": (
        "bilateral_pitting_oedema",
        {LEGACY: "otp_bilateral_pitting_oedema", NIGERIAN: "ng_otp_oedema_grade"},
    ),
    "rutf_test_code": ("rutf_test", {LEGACY: "otp_rutf_test", NIGERIAN: "ng_otp_rutf_test"}),
    "visit_outcome_code": (
        "visit_outcome",
        {LEGACY: "otp_visit_outcome", NIGERIAN: "ng_otp_visit_outcome"},
    ),
}


def reject_other_version_fields(form_version, values, only_on):
    """Reject a non-null value for a field that belongs only to the other card version."""
    for version, fields in only_on.items():
        if version == form_version:
            continue
        offending = sorted(field for field in fields if values.get(field) is not None)
        if offending:
            raise otp_error(
                "OTP_FIELD_NOT_ON_FORM_VERSION",
                f"These fields are not on the {form_version} form: {', '.join(offending)}.",
                400,
            )


def require_supported_child_records(form_version):
    """Assessments and treatment records exist only on the Nigerian card; legacy is frozen."""
    if form_version != NIGERIAN:
        raise otp_error(
            "OTP_FORM_VERSION_UNSUPPORTED",
            "This record type is only available for admissions on the Nigerian OTP card.",
        )
