"""Align OTP with the Nigerian OTP card (FMoH CMAM 2010 Annex 6) and add clinical rule sets.

- OTP form versions: existing admissions are backfilled to the frozen legacy Ethiopian card
  version; new admissions default to the Nigerian card.
- OTP MUAC becomes whole millimetres. The backfill is exact or the migration fails, listing the
  row ids that hold fractional millimetres. No audit event is written.
- Nigerian admission, assessment, treatment and follow-up fields, with 22 Nigerian value lists.
- Clinical rule set tables, seeded with ng_fmoh_cmam_2010 as PROVISIONAL reference data that no
  workflow reads.

Revision ID: 5e7c2a91d4f3
Revises: b587906074b5
"""

import json
from collections.abc import Sequence
from datetime import date
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "5e7c2a91d4f3"
down_revision: str | Sequence[str] | None = "b587906074b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEGACY = "et_otp_treatment_followup_card"
NIGERIAN = "ng_fmoh_2010_annex6_otp_card"
PRIOR_AUDIT_CATEGORIES = (
    "'authentication','staff','access','location','reference_data','system','cmam','sfp','otp'"
)
CARD_NOTE = (
    "Recording value from the Nigerian OTP card (FMoH CMAM National Operational Guidelines 2010, "
    "Annex 6). Not a clinical rule and has no automatic effect."
)
SET_DESCRIPTION = "Nigerian OTP card (FMoH 2010 Annex 6) value list. Recording only."

# Set code -> (name, values as (code, label, verbatim source meaning or None)).
REFERENCE_SETS = {
    "ng_otp_referral_source": (
        "Nigerian OTP referral sources",
        (
            ("community", "Community", None),
            ("self_referral", "Self-referral", None),
            ("from_other_centre", "From other centre", None),
            ("from_inpatient", "From inpatient", None),
        ),
    ),
    "ng_otp_entry_category": (
        "Nigerian OTP admission categories (2010 Table 4.2)",
        (
            ("new_case", "New case", "New admission or relapse (Table 4.2, p.36)"),
            ("old_case", "Old case", "Admitted from SC, transfer or returned defaulter"),
        ),
    ),
    "ng_otp_entry_subtype": (
        "Nigerian OTP admission sub-types (2010 Table 4.2)",
        (
            ("new_admission", "New admission", "New case"),
            ("relapse", "Relapse", "New case: relapse within 2 months of discharge"),
            ("from_stabilisation_care", "From stabilisation care", "Old case: from SC"),
            ("transfer_from_other_otp", "Transfer from another OTP", "Old case: transfer"),
            (
                "returned_defaulter",
                "Returned defaulter",
                "Old case: defaulter returning within 2 months",
            ),
        ),
    ),
    "ng_otp_oedema_grade": (
        "Nigerian bilateral pitting oedema grades (2010 Box 3.1)",
        (
            ("plus", "+", "Both feet"),
            ("plus_plus", "++", "Both feet and legs"),
            ("plus_plus_plus", "+++", "Both feet, legs and hands or face (generalised)"),
        ),
    ),
    "ng_otp_stools_per_day": (
        "Nigerian OTP stools per day",
        (
            ("one_to_three", "1-3", None),
            ("four_to_five", "4-5", None),
            ("more_than_five", ">5", None),
        ),
    ),
    "ng_otp_appetite": (
        "Nigerian OTP appetite (history)",
        (("good", "Good", None), ("poor", "Poor", None), ("none", "None", None)),
    ),
    "ng_otp_respiration_rate_band": (
        "Nigerian OTP respiration rate bands as printed on the card",
        (
            ("age_6_12m_below_50", "6-12 months: < 50", None),
            ("age_6_12m_above_50", "6-12 months: > 50", None),
            ("age_12_59m_below_40", "12-59 months: < 40", None),
            ("age_12_59m_above_40", "12-59 months: > 40", None),
        ),
    ),
    "ng_otp_conjunctivae_palmar_coloration": (
        "Nigerian OTP conjunctivae / palmar coloration",
        (("normal", "Normal", None), ("pale", "Pale", None)),
    ),
    "ng_otp_eyes": (
        "Nigerian OTP eyes",
        (("normal", "Normal", None), ("sunken", "Sunken", None), ("discharge", "Discharge", None)),
    ),
    "ng_otp_dehydration": (
        "Nigerian OTP dehydration",
        (("none", "None", None), ("moderate", "Moderate", None), ("severe", "Severe", None)),
    ),
    "ng_otp_consciousness": (
        "Nigerian OTP state of consciousness",
        (
            ("normal", "Normal", None),
            ("agitated", "Agitated", None),
            ("irritable", "Irritable", None),
            ("apathetic_passive", "Apathetic / Passive", None),
        ),
    ),
    "ng_otp_extremities": (
        "Nigerian OTP extremities",
        (("normal", "Normal", None), ("cold", "Cold", None)),
    ),
    "ng_otp_ears": (
        "Nigerian OTP ears",
        (("normal", "Normal", None), ("discharge", "Discharge", None)),
    ),
    "ng_otp_mouth": (
        "Nigerian OTP mouth",
        (("normal", "Normal", None), ("sores", "Sores", None), ("candida", "Candida", None)),
    ),
    "ng_otp_lymph_nodes": (
        "Nigerian OTP lymph nodes",
        (
            ("none", "None", None),
            ("neck", "Neck", None),
            ("axilla", "Axilla", None),
            ("groin", "Groin", None),
        ),
    ),
    "ng_otp_skin_changes": (
        "Nigerian OTP skin changes",
        (
            ("none", "None", None),
            ("scabies", "Scabies", None),
            ("peeling", "Peeling", None),
            ("ulcers_abscesses", "Ulcers / Abscesses", None),
        ),
    ),
    "ng_otp_paracheck": (
        "Nigerian OTP Paracheck (malaria rapid test) result",
        (("positive", "+ve", None), ("negative", "-ve", None)),
    ),
    "ng_otp_hiv_test_result": (
        "Nigerian OTP HIV test result (restricted)",
        (("positive", "+ve", None), ("negative", "-ve", None)),
    ),
    "ng_otp_treatment_medication": (
        "Nigerian OTP routine and other treatments",
        (
            ("amoxicillin", "Amoxicillin", None),
            ("other_antibiotic", "Other antibiotic", None),
            ("antimalarial_act", "Antimalarial (ACT)", None),
            ("vitamin_a", "Vitamin A", None),
            ("albendazole", "Albendazole", None),
            ("mebendazole", "Mebendazole", None),
            ("measles_vaccination", "Measles vaccination", None),
            ("cotrimoxazole_prophylaxis", "Cotrimoxazole prophylaxis", None),
            ("art", "ART", None),
            ("tb_therapy", "TB therapy", None),
            ("other", "Other drug", None),
        ),
    ),
    "ng_otp_treatment_timing": (
        "Nigerian OTP treatment timing as printed on the card",
        (
            ("admission", "Admission", None),
            ("second_visit", "Second visit", None),
            ("discharge", "On discharge", None),
            ("follow_up_other", "Other follow-up visit", None),
        ),
    ),
    "ng_otp_rutf_test": (
        "Nigerian OTP RUTF test results",
        (("good", "Good", None), ("poor", "Poor", None), ("refused", "Refused", None)),
    ),
    "ng_otp_visit_outcome": (
        "Nigerian OTP follow-up outcome legend",
        (
            ("absent", "A = Absent", "A= absent"),
            ("defaulter", "D = Defaulter", "D= defaulter (3 consecutive absences)"),
            ("transferred_to_inpatient", "T = Transfer to inpatient", "T= transfer to inpatient"),
            (
                "refused_inpatient_care",
                "R = Refused inpatient care",
                "R = Refused inpatient care",
            ),
            ("died", "X = Died", "X= died"),
            ("recovered", "R = Recovered", "R= Recovered"),
            ("non_recovered", "NR = Non-recovered", "NR= non-recovered"),
        ),
    ),
}
SET_IDS = {code: uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + code) for code in REFERENCE_SETS}
VALUE_IDS = {
    (set_code, code): uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{set_code}:{code}")
    for set_code, (_, values) in REFERENCE_SETS.items()
    for code, _, _ in values
}
PERMISSIONS = {
    "otp.assessments.read": "Read OTP admission assessments",
    "otp.assessments.create": "Record OTP admission assessments",
    "otp.assessments.correct": "Correct OTP admission assessments",
    "otp.treatments.read": "Read OTP treatment records",
    "otp.treatments.create": "Record OTP treatment records",
    "otp.treatments.correct": "Correct OTP treatment records",
    "otp.hiv_status.read": "Read and record OTP HIV status, ART and cotrimoxazole prophylaxis",
    "clinical_rules.read": "Read clinical rule sets",
    "clinical_rules.manage": "Draft and edit clinical rule sets",
    "clinical_rules.approve": "Approve and retire clinical rule sets",
}
PERMISSION_IDS = {
    code: uuid5(NAMESPACE_URL, "cmam-dhrs:permission:" + code) for code in PERMISSIONS
}

# Clinical rule set seed ----------------------------------------------------------------------
RULE_SET_CODE = "ng_fmoh_cmam_2010"
RULE_SET = {
    "code": RULE_SET_CODE,
    "family_code": "ng_fmoh_cmam",
    "name": "FMoH National Operational Guidelines for CMAM (2010)",
    "status": "provisional",
    "effective_from": date(2010, 8, 1),
    "source_document": (
        "Federal Ministry of Health Nigeria, National Operational Guidelines for Community-Based "
        "Management of Acute Malnutrition, August 2010"
    ),
    "source_path": "docs/source_forms/NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf",
    "notes": (
        "PROVISIONAL reference data transcribed in Stage 14 and checked against the PDF text. "
        "Not approved and not applied by any workflow. Open questions: "
        "docs/decisions/clinical-decision-register.md."
    ),
}
RULE_SET_ID = uuid5(NAMESPACE_URL, "cmam-dhrs:clinical-rule-set:" + RULE_SET_CODE)
ALL = None  # component_code NULL: the value applies to every programme component.
OTP = "outpatient_care"


def _cmp(operator, value):
    return {"operator": operator, "value": value}


def _range(low, high, low_inclusive, high_inclusive):
    return {
        "min": low,
        "max": high,
        "min_inclusive": low_inclusive,
        "max_inclusive": high_inclusive,
    }


def _table(columns, *rows):
    return {"columns": list(columns), "rows": [list(row) for row in rows]}


# (rule_key, component_code, value_type, value, unit, source location in the 2010 guideline,
#  notes or None). Page numbers are printed pages; [PDF n] is the PDF page.
RULE_VALUES = (
    # Classification (Table 3.1, Box 3.1, Figure 3.2) - all components
    (
        "classification.sam.muac_below_mm",
        ALL,
        "comparison",
        _cmp("<", 115),
        "mm",
        "Table 3.1, p.31 [PDF 22]; Figure 3.2, p.32 [PDF 23]",
        'Printed as "< 11.5 cm" (red).',
    ),
    (
        "classification.mam.muac_range_mm",
        ALL,
        "range",
        _range(115, 125, True, False),
        "mm",
        "Table 3.1, p.31 [PDF 22]; Figure 3.2, p.32 [PDF 23]",
        'Decision register O1/O2. Readings: Table 3.1 "11.5 - 12.5cm"; Figure 3.2 "> 11.5cm and '
        '< 12.5cm"; 2016 Table 2 "11.5 - < 12.5 cm"; SOP 2022 ">= 11.5 - < 12.5 cm".',
    ),
    (
        "classification.normal.muac_above_mm",
        ALL,
        "comparison",
        _cmp(">", 125),
        "mm",
        "Table 3.1, p.31 [PDF 22]; Figure 3.2, p.32 [PDF 23]",
        'Printed as "> 12.5 cm" (green). Exactly 125 mm is unresolved (O1).',
    ),
    (
        "classification.sam.whz_below",
        ALL,
        "comparison",
        _cmp("<", "-3"),
        "z_score",
        "Figure 3.2, p.32 [PDF 23]",
        None,
    ),
    (
        "classification.mam.whz_range",
        ALL,
        "range",
        _range("-3", "-2", False, False),
        "z_score",
        "Figure 3.2, p.32 [PDF 23]",
        'Seeded as printed: "WFH > -3 and < -2" (both exclusive). The brief and SOP 2022 read '
        '">= -3". Decision register O2.',
    ),
    (
        "classification.normal.whz_above",
        ALL,
        "comparison",
        _cmp(">", "-2"),
        "z_score",
        "Figure 3.2, p.32 [PDF 23]",
        None,
    ),
    (
        "classification.sam.bilateral_oedema",
        ALL,
        "boolean",
        True,
        None,
        "Figure 3.2, p.32 [PDF 23]",
        "Bilateral pitting oedema classifies SAM.",
    ),
    (
        "classification.wfh_reference_standard",
        ALL,
        "text",
        "WHO Child Growth Standards (2006)",
        None,
        "Figure 3.2, p.32 [PDF 23]; Annex 14",
        None,
    ),
    (
        "classification.oedema.grades",
        ALL,
        "table",
        _table(
            ("grade", "definition"),
            ("+", "Both feet"),
            ("++", "Both feet and legs"),
            ("+++", "Both feet, legs and hands or face (generalised)"),
        ),
        None,
        "Box 3.1, p.31 [PDF 22]",
        None,
    ),
    # Medical complications (Table 3.2)
    (
        "otp.complications.case_definitions",
        OTP,
        "table",
        _table(
            ("sign", "threshold"),
            ("High fever", "Axillary >= 38.5 C or rectal >= 39 C"),
            ("Hypothermia", "Axillary < 35.5 C or rectal < 36 C"),
            ("Fast breathing, 2-12 months", "> 50 breaths per minute"),
            ("Fast breathing, 1-5 years", "> 40 breaths per minute"),
            ("Fast breathing, over 5 years", "> 30 breaths per minute"),
            ("Severe anaemia", "Palmar pallor or Hb < 7 g/dl"),
            ("Hypoglycaemia", "Blood glucose < 75 mg/dl"),
        ),
        None,
        "Table 3.2, p.33 [PDF 24]",
        "Only thresholds read with certainty are seeded; the table text is misaligned.",
    ),
    # OTP admission (Table 4.1, Table 4.2) and triage (Figure 3.3)
    (
        "otp.admission.muac_mm",
        OTP,
        "comparison",
        _cmp("<", 115),
        "mm",
        "Table 4.1, p.36 [PDF 27]",
        None,
    ),
    (
        "otp.admission.oedema_grades_eligible",
        OTP,
        "table",
        _table(("grade",), ("+",), ("++",)),
        None,
        "Table 4.1, p.36 [PDF 27]; Figure 3.3, p.35 [PDF 26]",
        "+++ is referred to stabilisation care.",
    ),
    (
        "otp.admission.whz",
        OTP,
        "comparison",
        _cmp("<", "-3"),
        "z_score",
        "Table 4.1, p.36 [PDF 27]",
        'Printed "(if used)".',
    ),
    (
        "otp.admission.appetite_test_passed",
        OTP,
        "boolean",
        True,
        None,
        "Table 4.1, p.36 [PDF 27]",
        None,
    ),
    (
        "otp.admission.no_medical_complications",
        OTP,
        "boolean",
        True,
        None,
        "Table 4.1, p.36 [PDF 27]",
        None,
    ),
    (
        "otp.triage.refer_sc.oedema_grade",
        OTP,
        "text",
        "+++",
        None,
        "Figure 3.3, p.35 [PDF 26]",
        None,
    ),
    (
        "otp.triage.refer_sc.marasmic_kwashiorkor",
        OTP,
        "boolean",
        True,
        None,
        "Figure 3.3, p.35 [PDF 26]",
        None,
    ),
    (
        "otp.triage.refer_sc.age_below_months",
        OTP,
        "duration",
        6,
        "months",
        "Figure 3.3, p.35 [PDF 26]",
        "Infants under 6 months are referred to stabilisation care.",
    ),
    (
        "otp.triage.refer_sc.weight_below_kg_if_over_6_months",
        OTP,
        "comparison",
        _cmp("<", "3.5"),
        "kg",
        "Figure 3.3, p.35 [PDF 26]",
        None,
    ),
    (
        "otp.triage.refer_sc.criteria",
        OTP,
        "table",
        _table(
            ("criterion",),
            ("Oedema +++",),
            ("Marasmic kwashiorkor",),
            ("Infant under 6 months",),
            ("Over 6 months and under 3.5 kg",),
            ("Medical complications",),
            ("Lack of appetite (failed appetite test)",),
        ),
        None,
        "Figure 3.3, p.35 [PDF 26]",
        "The full triage list; the four keys above are its single-value parts.",
    ),
    (
        "otp.relapse.window_months",
        OTP,
        "duration",
        2,
        "months",
        "Table 4.2, p.36 [PDF 27]",
        "A relapse within 2 months of discharge is a new case.",
    ),
    (
        "otp.returned_defaulter.window_months",
        OTP,
        "duration",
        2,
        "months",
        "Table 4.2, p.36 [PDF 27]",
        "A defaulter returning within 2 months is an old case.",
    ),
    # Appetite test and RUTF (p.34, Table 4.9, p.43, p.49)
    (
        "otp.appetite_test.pass_min_fraction_of_sachet",
        OTP,
        "table",
        _table(("min_fraction_of_sachet", "sachet_weight_g"), ("1/3", 92)),
        None,
        "Chapter 3, Appetite Test, p.34 [PDF 25]",
        "Passes when the child eats at least 1/3 of a 92 g RUTF sachet.",
    ),
    (
        "otp.appetite_test.max_observation_minutes",
        OTP,
        "duration",
        30,
        "minutes",
        "Chapter 3, Appetite Test, p.34 [PDF 25]",
        None,
    ),
    (
        "otp.rutf.sachet_weight_g",
        OTP,
        "integer",
        92,
        "g",
        "Table 4.9, p.42 [PDF 33]",
        None,
    ),
    (
        "otp.rutf.ration_by_weight",
        OTP,
        "table",
        _table(
            ("weight_min_kg", "weight_max_kg", "sachets_per_day", "sachets_per_week"),
            ("3.5", "3.9", "1.5", 11),
            ("4.0", "5.4", "2", 14),
            ("5.5", "6.9", "2.5", 18),
            ("7.0", "8.4", "3", 21),
            ("8.5", "9.4", "3.5", 25),
            ("9.5", "10.4", "4", 28),
            ("10.5", "11.9", "4.5", 32),
            ("12.0", None, "5", 35),
        ),
        None,
        "Table 4.9, p.42 [PDF 33]",
        "Columns are shifted in the extracted text; reconstructed and checked: every weekly "
        "amount is 7 x the daily amount, rounded. Last band is >= 12 kg.",
    ),
    (
        "otp.rutf.max_sachets_per_day",
        OTP,
        "integer",
        5,
        "sachets",
        "Table 4.9, p.42 [PDF 33]",
        None,
    ),
    (
        "otp.discharge.rutf_sachets",
        OTP,
        "integer",
        7,
        "sachets",
        "Chapter 4, p.43 [PDF 34]; p.49 [PDF 40]",
        None,
    ),
    # Follow-up (p.37-38, p.44, Tables 4.13 and 4.14, p.47-48)
    (
        "otp.visit.interval_days",
        OTP,
        "duration",
        7,
        "days",
        "Chapter 4, admission procedures, p.37-38 [PDF 28-29]",
        "Printed: next visit on the same day each week.",
    ),
    (
        "otp.visit.biweekly_min_weight_gain_g_per_kg_week",
        OTP,
        "comparison",
        _cmp(">=", 35),
        "g_per_kg_per_week",
        "Chapter 4, p.48 [PDF 39]",
        "Visits every 2 weeks are allowed when gain is at least this.",
    ),
    (
        "otp.progress.expected_weight_gain_range",
        OTP,
        "range",
        _range(35, 100, True, True),
        "g_per_kg_per_week",
        "Table 4.12 footnote, p.44 [PDF 35]",
        None,
    ),
    (
        "otp.home_visit.criteria",
        OTP,
        "table",
        _table(
            ("criterion",),
            ("All children transferred from SC (first week)",),
            ("Absences",),
            ("Family refuses SC",),
            ("Weight loss over 2 consecutive visits",),
            ("Static weight over 3 consecutive visits",),
            ("Eats less than 3/4 of the RUTF ration",),
        ),
        None,
        "Table 4.13, p.45 [PDF 36]",
        None,
    ),
    (
        "otp.absence.home_visit_after_consecutive",
        OTP,
        "duration",
        2,
        "weeks",
        "Chapter 4, absentees and defaulters, p.48 [PDF 39]",
        'The brief lists "2 visits"; the PDF text says "2 consecutive weeks" and Table 4.13 says '
        '"absences". Seeded as printed (the PDF wins). Decision register O18.',
    ),
    (
        "otp.refer_sc.criteria",
        OTP,
        "table",
        _table(
            ("criterion",),
            ("Weight loss over 3 consecutive visits (not oedema loss)",),
            ("Static weight over 4 consecutive visits",),
            ("Onset of oedema",),
            ("Admitted on WFH or MUAC: weight at week 3 below admission weight",),
            ("Oedema not reducing by week 3",),
            ("Failed appetite test",),
            ("Fever > 39 C or hypothermia < 35 C",),
            ("Severe dehydration",),
            ("Repeated vomiting",),
            ("Respiratory rate (IMCI): > 50 (2-12 m), > 40 (1-5 y), > 30 (> 5 y)",),
            ("Chest in-drawing",),
            ("Severe pallor with respiratory distress",),
            ("Malaria with signs of severity",),
            ("Abscess or extended skin lesions",),
            ("Very weak, apathetic or unconscious",),
            ("Convulsions",),
        ),
        None,
        "Table 4.14, p.46 [PDF 37]",
        None,
    ),
    (
        "otp.refer_sc.no_progress_weeks",
        OTP,
        "duration",
        4,
        "weeks",
        "Chapter 4, non-response, p.47 [PDF 38]",
        "Printed: after 4 weeks in OTP without reaching discharge criteria for cure, transfer "
        "to SC for investigation. Decision register O24.",
    ),
    (
        "otp.defaulter.consecutive_absences",
        OTP,
        "integer",
        3,
        "visits",
        "Chapter 4, p.48 [PDF 39]; Table 7.2, p.66 [PDF 57]",
        "Decision register O17.",
    ),
    (
        "otp.non_recovered.weeks",
        OTP,
        "duration",
        12,
        "weeks",
        "Chapter 4, p.48 [PDF 39]",
        "PROVISIONAL, MO decision 2026-12-14 (decision register D2). Conflicts with Table 7.2 "
        '(p.66 [PDF 57]), which says "after four months".',
    ),
    (
        "otp.missing_patient.transfer_days",
        OTP,
        "duration",
        7,
        "days",
        "Chapter 4, missing patients, p.48 [PDF 39]",
        None,
    ),
    # Discharge (Table 4.16)
    (
        "otp.discharge.recovered_criteria",
        OTP,
        "table",
        _table(
            ("admission_basis", "criteria"),
            (
                "MUAC",
                "MUAC > 12.5 cm for 2 consecutive weeks, sustained weight gain, clinically well",
            ),
            ("Oedema", "MUAC > 12.5 cm, no oedema for 2 consecutive visits, clinically well"),
            ("WFH", "MUAC > 12.5 cm and WFH > -2 SD for 2 consecutive visits, clinically well"),
        ),
        None,
        "Table 4.16, p.48 [PDF 39]",
        None,
    ),
    (
        "otp.discharge.muac_above_mm",
        OTP,
        "comparison",
        _cmp(">", 125),
        "mm",
        "Table 4.16, p.48 [PDF 39]",
        None,
    ),
    (
        "otp.discharge.consecutive_visits",
        OTP,
        "integer",
        2,
        "visits",
        "Table 4.16, p.48 [PDF 39]",
        None,
    ),
    # Routine medicines (Table 4.4, Table 4.8, Annex 7)
    (
        "otp.routine_medicines.schedule",
        OTP,
        "table",
        _table(
            ("medicine", "timing", "rule"),
            ("Amoxicillin", "Admission", "Dose and duration not seeded (decision register O11)"),
            (
                "Vitamin A",
                "Admission",
                "Not with oedema; not if received in the last month",
            ),
            ("Antimalarial", "Admission", "Test at admission; treat if positive"),
            ("Measles vaccination", "Admission", "If not given at 9 months"),
            ("Deworming", "Second visit", "Single dose"),
        ),
        None,
        "Table 4.4, p.38 [PDF 29]; Annex 7, p.83 [PDF 74]",
        None,
    ),
    (
        "otp.routine_medicines.vitamin_a_dose",
        OTP,
        "table",
        _table(
            ("age", "dose"),
            ("6-11 months", "100 000 IU (blue capsule)"),
            ("12-59 months", "200 000 IU (red capsule)"),
        ),
        None,
        "Annex 7, p.83 [PDF 74]",
        "Single dose. Not with oedema; not if received in the last month.",
    ),
    (
        "otp.routine_medicines.deworming_dose",
        OTP,
        "table",
        _table(
            ("medicine", "age_or_weight", "dose"),
            ("Albendazole", "Under 12 months", "Do not give"),
            ("Albendazole", "12-23 months (or under 10 kg)", "200 mg (1/2 tablet)"),
            ("Albendazole", "24 months and over (10 kg and over)", "400 mg"),
            ("Mebendazole", "12 months and over", "500 mg"),
        ),
        None,
        "Table 4.8, p.40 [PDF 31]; Annex 7, p.83 [PDF 74]",
        None,
    ),
    # Registration, supply and reporting (Chapter 7)
    (
        "otp.registration_number.format",
        OTP,
        "text",
        "LGA code / health facility code / year / OTP code (3 letters) / beneficiary serial "
        "number (0-9999); a relapse adds the suffix -2",
        None,
        "Chapter 7, p.65 [PDF 56]",
        "Recorded as written; not generated or validated (decision register O12).",
    ),
    (
        "otp.rutf.sachets_per_carton",
        OTP,
        "integer",
        150,
        "sachets",
        "Table 7.4, p.72 [PDF 63]",
        "Carton 13.8 kg net, 14.7 kg gross.",
    ),
    (
        "otp.rutf.sachets_per_child_per_week",
        OTP,
        "integer",
        20,
        "sachets",
        "Table 7.4, p.72 [PDF 63]",
        "Planning figure.",
    ),
    (
        "reporting.deadline_day.facility_to_lga",
        ALL,
        "integer",
        5,
        "day_of_following_month",
        "Figure 7.2, p.68 [PDF 59]",
        None,
    ),
    (
        "reporting.deadline_day.lga_to_state",
        ALL,
        "integer",
        10,
        "day_of_following_month",
        "Figure 7.2, p.68 [PDF 59]",
        None,
    ),
    (
        "reporting.deadline_day.state_to_federal",
        ALL,
        "integer",
        15,
        "day_of_following_month",
        "Figure 7.2, p.68 [PDF 59]",
        "Federal level reports quarterly.",
    ),
    (
        "reporting.target.recovered_rate_min",
        ALL,
        "comparison",
        _cmp(">", 75),
        "percent",
        "Table 7.3, p.69 [PDF 60]",
        "Printed as a strict inequality (> 75 %). Decision register O19.",
    ),
    (
        "reporting.target.death_rate_max",
        ALL,
        "comparison",
        _cmp("<", 10),
        "percent",
        "Table 7.3, p.69 [PDF 60]",
        "Printed as a strict inequality (< 10 %). Decision register O19. No standard is given "
        "for non-recovered.",
    ),
    (
        "reporting.target.defaulter_rate_max",
        ALL,
        "comparison",
        _cmp("<", 15),
        "percent",
        "Table 7.3, p.69 [PDF 60]",
        "Printed as a strict inequality (< 15 %). Decision register O19.",
    ),
)
RULE_VALUE_IDS = {
    key: uuid5(NAMESPACE_URL, f"cmam-dhrs:clinical-rule-value:{RULE_SET_CODE}:{key}")
    for key, *_ in RULE_VALUES
}


def _source_reference(location):
    return f"2010 guideline, {location}"


def _description(meaning):
    return f"Source meaning: {meaning}. {CARD_NOTE}" if meaning else CARD_NOTE


def seed_reference_sets(connection):
    for set_code, (name, values) in REFERENCE_SETS.items():
        set_id = SET_IDS[set_code]
        rows = (
            connection.execute(
                sa.text(
                    "SELECT id, code, name, description, is_system FROM reference_sets "
                    "WHERE code = :code OR id = CAST(:id AS UUID)"
                ),
                {"code": set_code, "id": str(set_id)},
            )
            .mappings()
            .all()
        )
        expected_set = {
            "id": set_id,
            "code": set_code,
            "name": name,
            "description": SET_DESCRIPTION,
            "is_system": True,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected_set):
            raise RuntimeError(f"The controlled reference set {set_code!r} conflicts with data.")
        connection.execute(
            sa.text(
                "INSERT INTO reference_sets (id, code, name, description, is_system, is_active) "
                "VALUES (CAST(:id AS UUID), :code, :name, :description, true, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(set_id), "code": set_code, "name": name, "description": SET_DESCRIPTION},
        )
        for position, (code, label, meaning) in enumerate(values, start=1):
            identifier = VALUE_IDS[(set_code, code)]
            description = _description(meaning)
            sort_order = position * 10
            rows = (
                connection.execute(
                    sa.text(
                        "SELECT id, reference_set_id, code, label, description, sort_order, "
                        "is_active, valid_from, valid_to FROM reference_values "
                        "WHERE (reference_set_id = CAST(:set_id AS UUID) AND code = :code) "
                        "OR id = CAST(:id AS UUID)"
                    ),
                    {"set_id": str(set_id), "code": code, "id": str(identifier)},
                )
                .mappings()
                .all()
            )
            expected_value = {
                "id": identifier,
                "reference_set_id": set_id,
                "code": code,
                "label": label,
                "description": description,
                "sort_order": sort_order,
                "is_active": True,
                "valid_from": None,
                "valid_to": None,
            }
            if rows and (len(rows) != 1 or dict(rows[0]) != expected_value):
                raise RuntimeError(f"The controlled value {set_code}.{code} conflicts with data.")
            connection.execute(
                sa.text(
                    "INSERT INTO reference_values "
                    "(id, reference_set_id, code, label, description, sort_order, is_active) "
                    "VALUES (CAST(:id AS UUID), CAST(:set_id AS UUID), :code, :label, "
                    ":description, :sort_order, true) ON CONFLICT (id) DO NOTHING"
                ),
                {
                    "id": str(identifier),
                    "set_id": str(set_id),
                    "code": code,
                    "label": label,
                    "description": description,
                    "sort_order": sort_order,
                },
            )


def seed_permissions(connection):
    for code, name in PERMISSIONS.items():
        identifier = PERMISSION_IDS[code]
        rows = (
            connection.execute(
                sa.text(
                    "SELECT id, code, name, description, is_system FROM permissions "
                    "WHERE code = :code OR id = CAST(:id AS UUID)"
                ),
                {"code": code, "id": str(identifier)},
            )
            .mappings()
            .all()
        )
        expected = {
            "id": identifier,
            "code": code,
            "name": name,
            "description": name,
            "is_system": True,
        }
        if rows and (len(rows) != 1 or dict(rows[0]) != expected):
            raise RuntimeError(f"The controlled permission {code!r} conflicts with data.")
        connection.execute(
            sa.text(
                "INSERT INTO permissions (id, code, name, description, is_system) "
                "VALUES (CAST(:id AS UUID), :code, :name, :name, true) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": str(identifier), "code": code, "name": name},
        )
        # Granted to system_administrator only (decision register O6, O7).
        connection.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
                "WHERE r.code = 'system_administrator' AND p.code = :code "
                "ON CONFLICT DO NOTHING"
            ),
            {"code": code},
        )


def _expected_rule_values():
    return {
        RULE_VALUE_IDS[key]: {
            "id": RULE_VALUE_IDS[key],
            "rule_set_id": RULE_SET_ID,
            "rule_key": key,
            "component_code": component,
            "population": None,
            "value_type": value_type,
            "value": value,
            "unit": unit,
            "status": "provisional",
            "source_reference": _source_reference(location),
            "notes": notes,
            "approved_at": None,
            "approved_by_user_id": None,
        }
        for key, component, value_type, value, unit, location, notes in RULE_VALUES
    }


def _seeded_rule_set_unchanged(connection):
    """True when the seeded set and its values are exactly as this migration wrote them."""
    row = (
        connection.execute(
            sa.text(
                "SELECT code, family_code, name, status, effective_from, effective_to, "
                "source_document, source_path, notes, cloned_from_rule_set_id, "
                "created_by_user_id, approved_at, approved_by_user_id, retired_at, "
                "retired_by_user_id FROM clinical_rule_sets WHERE id = CAST(:id AS UUID)"
            ),
            {"id": str(RULE_SET_ID)},
        )
        .mappings()
        .first()
    )
    expected_set = {
        **RULE_SET,
        "effective_to": None,
        "cloned_from_rule_set_id": None,
        "created_by_user_id": None,
        "approved_at": None,
        "approved_by_user_id": None,
        "retired_at": None,
        "retired_by_user_id": None,
    }
    if row is None or dict(row) != expected_set:
        return row is None
    values = (
        connection.execute(
            sa.text(
                "SELECT id, rule_set_id, rule_key, component_code, population, value_type, "
                "CAST(value AS TEXT) AS value, unit, status, source_reference, notes, "
                "approved_at, approved_by_user_id FROM clinical_rule_values "
                "WHERE rule_set_id = CAST(:id AS UUID)"
            ),
            {"id": str(RULE_SET_ID)},
        )
        .mappings()
        .all()
    )
    stored = {row["id"]: {**row, "value": json.loads(row["value"])} for row in values}
    return stored == _expected_rule_values()


def seed_rule_set(connection):
    rows = (
        connection.execute(
            sa.text(
                "SELECT id FROM clinical_rule_sets WHERE code = :code OR id = CAST(:id AS UUID)"
            ),
            {"code": RULE_SET_CODE, "id": str(RULE_SET_ID)},
        )
        .scalars()
        .all()
    )
    if rows:
        if rows != [RULE_SET_ID] or not _seeded_rule_set_unchanged(connection):
            raise RuntimeError(f"The clinical rule set {RULE_SET_CODE!r} conflicts with data.")
        return
    connection.execute(
        sa.text(
            "INSERT INTO clinical_rule_sets (id, code, family_code, name, status, effective_from, "
            "source_document, source_path, notes) VALUES (CAST(:id AS UUID), :code, "
            ":family_code, :name, :status, :effective_from, :source_document, :source_path, "
            ":notes)"
        ),
        {"id": str(RULE_SET_ID), **RULE_SET},
    )
    for identifier, value in _expected_rule_values().items():
        connection.execute(
            sa.text(
                "INSERT INTO clinical_rule_values (id, rule_set_id, rule_key, component_code, "
                "population, value_type, value, unit, status, source_reference, notes) "
                "VALUES (CAST(:id AS UUID), CAST(:rule_set_id AS UUID), :rule_key, "
                ":component_code, :population, :value_type, CAST(:value AS JSONB), :unit, "
                ":status, :source_reference, :notes)"
            ),
            {
                **value,
                "id": str(identifier),
                "rule_set_id": str(RULE_SET_ID),
                "value": json.dumps(value["value"]),
            },
        )


# Schema helpers ------------------------------------------------------------------------------


def _audit_categories(allowed):
    op.drop_constraint(op.f("ck_audit_events_category_valid"), "audit_events", type_="check")
    op.create_check_constraint("category_valid", "audit_events", f"category IN ({allowed})")


def _wfh_checks(table):
    op.create_check_constraint(
        "wfh_finite",
        table,
        "wfh_value IS NULL OR (wfh_value != 'NaN'::numeric "
        "AND wfh_value < 'Infinity'::numeric AND wfh_value > '-Infinity'::numeric)",
    )
    op.create_check_constraint(
        "wfh_pair_consistent", table, "(wfh_value IS NULL) = (wfh_reference_standard IS NULL)"
    )
    op.create_check_constraint(
        "wfh_standard_valid",
        table,
        "wfh_reference_standard IS NULL OR "
        "wfh_reference_standard IN ('who_z_score', 'nchs_percent_median')",
    )
    op.create_check_constraint(
        "wfh_nchs_nonnegative",
        table,
        "wfh_reference_standard IS NULL OR wfh_reference_standard != "
        "'nchs_percent_median' OR wfh_value >= 0",
    )


def _convert_muac_to_mm(connection, table):
    """Exact conversion only: fail, listing row ids (never values), on fractional millimetres."""
    fractional = (
        connection.execute(
            sa.text(
                f"SELECT id FROM {table} WHERE muac_cm IS NOT NULL "  # noqa: S608 - fixed names
                "AND muac_cm * 10 != trunc(muac_cm * 10) ORDER BY id"
            )
        )
        .scalars()
        .all()
    )
    if fractional:
        raise RuntimeError(
            f"Stage 14 upgrade refused: {table} rows hold MUAC values that are not whole "
            f"millimetres; correct them first: {', '.join(str(row) for row in fractional)}"
        )
    op.add_column(table, sa.Column("muac_mm", sa.Integer(), nullable=True))
    connection.execute(
        sa.text(f"UPDATE {table} SET muac_mm = CAST(muac_cm * 10 AS INTEGER)")  # noqa: S608
    )
    op.drop_constraint(op.f(f"ck_{table}_muac_valid"), table, type_="check")
    op.drop_column(table, "muac_cm")
    op.create_check_constraint("muac_nonnegative", table, "muac_mm IS NULL OR muac_mm >= 0")


def _reference_fk(table, column, name=None):
    return sa.ForeignKeyConstraint(
        [column],
        ["reference_values.id"],
        name=op.f(name or f"fk_{table}_{column}_reference_values"),
        ondelete="RESTRICT",
    )


def _timestamps():
    return (
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def _bounded(column, maximum):
    return f"{column} IS NULL OR (length(btrim({column})) > 0 AND length({column}) <= {maximum})"


def _rule_text(column, maximum):
    return f"{column} IS NULL OR (length(btrim({column})) BETWEEN 1 AND {maximum})"


def upgrade() -> None:
    connection = op.get_bind()
    _audit_categories(PRIOR_AUDIT_CATEGORIES + ",'clinical_rules'")

    # Form version: every existing admission was captured on the Ethiopian card.
    op.add_column("otp_admissions", sa.Column("form_version", sa.String(64), nullable=True))
    connection.execute(
        sa.text("UPDATE otp_admissions SET form_version = :legacy"), {"legacy": LEGACY}
    )
    op.alter_column("otp_admissions", "form_version", nullable=False)
    op.create_check_constraint(
        "form_version_valid", "otp_admissions", f"form_version IN ('{LEGACY}', '{NIGERIAN}')"
    )
    op.create_index("ix_otp_admissions_form_version", "otp_admissions", ["form_version"])

    # MUAC in whole millimetres (decision register D3). No audit event: a unit change only.
    _convert_muac_to_mm(connection, "otp_admissions")
    _convert_muac_to_mm(connection, "otp_follow_up_visits")

    # Nigerian admission fields.
    op.add_column("otp_admissions", sa.Column("wfh_value", sa.Numeric(7, 3), nullable=True))
    op.add_column(
        "otp_admissions", sa.Column("wfh_reference_standard", sa.String(32), nullable=True)
    )
    for column in ("card_readmission", "card_relapse", "card_defaulter"):
        op.add_column("otp_admissions", sa.Column(column, sa.Boolean(), nullable=True))
    op.add_column("otp_admissions", sa.Column("entry_category_id", sa.Uuid(), nullable=True))
    op.add_column("otp_admissions", sa.Column("entry_subtype_id", sa.Uuid(), nullable=True))
    op.add_column(
        "otp_admissions",
        sa.Column("community_health_worker_name", sa.String(200), nullable=True),
    )
    _wfh_checks("otp_admissions")
    op.create_check_constraint(
        "chw_name_nonblank",
        "otp_admissions",
        "community_health_worker_name IS NULL OR length(btrim(community_health_worker_name)) > 0",
    )
    for column in ("entry_category_id", "entry_subtype_id"):
        op.create_foreign_key(
            op.f(f"fk_otp_admissions_{column}_reference_values"),
            "otp_admissions",
            "reference_values",
            [column],
            ["id"],
            ondelete="RESTRICT",
        )
    op.create_index("ix_otp_admissions_entry_category", "otp_admissions", ["entry_category_id"])
    op.create_index("ix_otp_admissions_entry_subtype", "otp_admissions", ["entry_subtype_id"])

    # Nigerian follow-up fields.
    visits = "otp_follow_up_visits"
    op.add_column(visits, sa.Column("visit_number", sa.Integer(), nullable=True))
    op.add_column(visits, sa.Column("wfh_value", sa.Numeric(7, 3), nullable=True))
    op.add_column(visits, sa.Column("wfh_reference_standard", sa.String(32), nullable=True))
    for column in (
        "weight_loss",
        "no_weight_change",
        "palmar_pallor_anaemia",
        "superficial_infection",
        "action_medication_required",
    ):
        op.add_column(visits, sa.Column(column, sa.Boolean(), nullable=True))
    op.add_column(visits, sa.Column("action_medication_details", sa.Text(), nullable=True))
    op.add_column(visits, sa.Column("rutf_sachets_dispensed", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "visit_number_valid", visits, "visit_number IS NULL OR visit_number >= 1"
    )
    _wfh_checks(visits)
    op.create_check_constraint(
        "action_details_valid", visits, _bounded("action_medication_details", 500)
    )
    op.create_check_constraint(
        "rutf_sachets_nonnegative",
        visits,
        "rutf_sachets_dispensed IS NULL OR rutf_sachets_dispensed >= 0",
    )

    # Admission assessment (one per Nigerian admission).
    assessments = "otp_admission_assessments"
    coded = (
        "stools_per_day_id",
        "appetite_id",
        "respiration_rate_band_id",
        "conjunctivae_palmar_coloration_id",
        "eyes_id",
        "dehydration_id",
        "consciousness_id",
        "extremities_id",
        "ears_id",
        "mouth_id",
        "lymph_nodes_id",
        "skin_changes_id",
        "paracheck_id",
        "hiv_test_result_id",
    )
    # Names over 63 characters are the ones SQLAlchemy's naming convention truncates.
    long_names = {
        "conjunctivae_palmar_coloration_id": (
            "fk_otp_admission_assessments_conjunctivae_palmar_colora_1bb5"
        ),
        "hiv_test_result_id": "fk_otp_admission_assessments_hiv_test_result_id_referen_7594",
        "respiration_rate_band_id": (
            "fk_otp_admission_assessments_respiration_rate_band_id_r_901c"
        ),
    }
    op.create_table(
        assessments,
        sa.Column("otp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("diarrhoea", sa.Boolean(), nullable=True),
        sa.Column("stools_per_day_id", sa.Uuid(), nullable=True),
        sa.Column("vomiting", sa.Boolean(), nullable=True),
        sa.Column("passing_urine", sa.Boolean(), nullable=True),
        sa.Column("cough", sa.Boolean(), nullable=True),
        sa.Column("oedema_duration_as_recorded", sa.String(100), nullable=True),
        sa.Column("appetite_id", sa.Uuid(), nullable=True),
        sa.Column("breastfeeding", sa.Boolean(), nullable=True),
        sa.Column("reported_problems", sa.Text(), nullable=True),
        sa.Column("respiration_rate_per_min", sa.Integer(), nullable=True),
        sa.Column("respiration_rate_band_id", sa.Uuid(), nullable=True),
        sa.Column("chest_indrawing", sa.Boolean(), nullable=True),
        sa.Column("temperature_c", sa.Numeric(4, 1), nullable=True),
        sa.Column("conjunctivae_palmar_coloration_id", sa.Uuid(), nullable=True),
        sa.Column("eyes_id", sa.Uuid(), nullable=True),
        sa.Column("thirsty", sa.Boolean(), nullable=True),
        sa.Column("dehydration_id", sa.Uuid(), nullable=True),
        sa.Column("consciousness_id", sa.Uuid(), nullable=True),
        sa.Column("extremities_id", sa.Uuid(), nullable=True),
        sa.Column("ears_id", sa.Uuid(), nullable=True),
        sa.Column("mouth_id", sa.Uuid(), nullable=True),
        sa.Column("lymph_nodes_id", sa.Uuid(), nullable=True),
        sa.Column("disability", sa.Boolean(), nullable=True),
        sa.Column("skin_changes_id", sa.Uuid(), nullable=True),
        sa.Column("paracheck_id", sa.Uuid(), nullable=True),
        sa.Column("measles_given", sa.Boolean(), nullable=True),
        sa.Column("fully_immunised", sa.Boolean(), nullable=True),
        sa.Column("hiv_test_date", sa.Date(), nullable=True),
        sa.Column("hiv_test_result_id", sa.Uuid(), nullable=True),
        sa.Column("on_art", sa.Boolean(), nullable=True),
        sa.Column("on_tb_therapy", sa.Boolean(), nullable=True),
        sa.Column("on_cotrimoxazole_prophylaxis", sa.Boolean(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "temperature_c IS NULL OR (temperature_c >= 0 AND temperature_c != 'NaN'::numeric "
            "AND temperature_c < 'Infinity'::numeric)",
            name=op.f("ck_otp_admission_assessments_temperature_valid"),
        ),
        sa.CheckConstraint(
            _bounded("oedema_duration_as_recorded", 100),
            name=op.f("ck_otp_admission_assessments_oedema_duration"),
        ),
        sa.CheckConstraint(
            _bounded("reported_problems", 1000),
            name=op.f("ck_otp_admission_assessments_reported_problems_valid"),
        ),
        sa.CheckConstraint(
            "respiration_rate_per_min IS NULL OR respiration_rate_per_min >= 0",
            name=op.f("ck_otp_admission_assessments_respiration_nonnegative"),
        ),
        *(_reference_fk(assessments, column, long_names.get(column)) for column in coded),
        sa.ForeignKeyConstraint(
            ["otp_admission_id"],
            ["otp_admissions.id"],
            name=op.f("fk_otp_admission_assessments_otp_admission_id_otp_admissions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_admission_assessments")),
        sa.UniqueConstraint(
            "otp_admission_id", name=op.f("uq_otp_admission_assessments_otp_admission_id")
        ),
    )

    # Treatment records (many per Nigerian admission).
    treatments = "otp_treatment_records"
    op.create_table(
        treatments,
        sa.Column("otp_admission_id", sa.Uuid(), nullable=False),
        sa.Column("medication_id", sa.Uuid(), nullable=False),
        sa.Column("timing_id", sa.Uuid(), nullable=True),
        sa.Column("given_on", sa.Date(), nullable=False),
        sa.Column("dosage_as_recorded", sa.String(200), nullable=True),
        sa.Column("drug_name", sa.String(200), nullable=True),
        sa.Column("otp_follow_up_visit_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            _bounded("dosage_as_recorded", 200), name=op.f("ck_otp_treatment_records_dosage_valid")
        ),
        sa.CheckConstraint(
            _bounded("drug_name", 200), name=op.f("ck_otp_treatment_records_drug_name_valid")
        ),
        _reference_fk(treatments, "medication_id"),
        _reference_fk(treatments, "timing_id"),
        sa.ForeignKeyConstraint(
            ["otp_admission_id"],
            ["otp_admissions.id"],
            name=op.f("fk_otp_treatment_records_otp_admission_id_otp_admissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["otp_follow_up_visit_id"],
            ["otp_follow_up_visits.id"],
            name=op.f("fk_otp_treatment_records_otp_follow_up_visit_id_otp_fol_a9cd"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_otp_treatment_records")),
    )
    op.create_index(
        "ix_otp_treatment_records_admission_date",
        treatments,
        ["otp_admission_id", "given_on", "id"],
    )
    op.create_index("ix_otp_treatment_records_medication", treatments, ["medication_id"])
    op.create_index("ix_otp_treatment_records_visit", treatments, ["otp_follow_up_visit_id"])

    # Clinical rule sets.
    code_pattern = "'^[a-z][a-z0-9_]{0,99}$'"
    op.create_table(
        "clinical_rule_sets",
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("family_code", sa.String(100), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("source_document", sa.String(500), nullable=True),
        sa.Column("source_path", sa.String(300), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cloned_from_rule_set_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "(status = 'approved') = (approved_at IS NOT NULL) OR status = 'retired'",
            name=op.f("ck_clinical_rule_sets_approval_consistent"),
        ),
        sa.CheckConstraint(
            "(status = 'retired') = (retired_at IS NOT NULL)",
            name=op.f("ck_clinical_rule_sets_retired_consistent"),
        ),
        sa.CheckConstraint(f"code ~ {code_pattern}", name=op.f("ck_clinical_rule_sets_code_valid")),
        sa.CheckConstraint(
            f"family_code ~ {code_pattern}", name=op.f("ck_clinical_rule_sets_family_code_valid")
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'provisional', 'approved', 'retired')",
            name=op.f("ck_clinical_rule_sets_status_valid"),
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name=op.f("ck_clinical_rule_sets_effective_range_valid"),
        ),
        sa.CheckConstraint(_rule_text("name", 200), name=op.f("ck_clinical_rule_sets_name_valid")),
        sa.CheckConstraint(
            _rule_text("notes", 4000), name=op.f("ck_clinical_rule_sets_notes_valid")
        ),
        sa.CheckConstraint(
            _rule_text("source_document", 500),
            name=op.f("ck_clinical_rule_sets_source_document_valid"),
        ),
        sa.CheckConstraint(
            _rule_text("source_path", 300), name=op.f("ck_clinical_rule_sets_source_path_valid")
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_clinical_rule_sets_approved_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cloned_from_rule_set_id"],
            ["clinical_rule_sets.id"],
            name=op.f("fk_clinical_rule_sets_cloned_from_rule_set_id_clinical__c47e"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_clinical_rule_sets_created_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["retired_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_clinical_rule_sets_retired_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clinical_rule_sets")),
        sa.UniqueConstraint("code", name=op.f("uq_clinical_rule_sets_code")),
    )
    op.create_index(
        "ix_clinical_rule_sets_family_status", "clinical_rule_sets", ["family_code", "status"]
    )
    op.create_table(
        "clinical_rule_values",
        sa.Column("rule_set_id", sa.Uuid(), nullable=False),
        sa.Column("rule_key", sa.String(200), nullable=False),
        sa.Column("component_code", sa.String(32), nullable=True),
        sa.Column("population", sa.String(100), nullable=True),
        sa.Column("value_type", sa.String(16), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("unit", sa.String(32), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "(status = 'approved') = (approved_at IS NOT NULL)",
            name=op.f("ck_clinical_rule_values_approval_consistent"),
        ),
        sa.CheckConstraint(
            "component_code IS NULL OR component_code IN "
            "('outpatient_care', 'inpatient_care', 'supplementary_feeding')",
            name=op.f("ck_clinical_rule_values_component_code_valid"),
        ),
        sa.CheckConstraint(
            f"population IS NULL OR population ~ {code_pattern}",
            name=op.f("ck_clinical_rule_values_population_valid"),
        ),
        sa.CheckConstraint(
            "rule_key ~ '^[a-z][a-z0-9_]*(\\.[a-z0-9_]+)*$' AND length(rule_key) <= 200",
            name=op.f("ck_clinical_rule_values_rule_key_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('provisional', 'approved')",
            name=op.f("ck_clinical_rule_values_status_valid"),
        ),
        sa.CheckConstraint(
            "value_type IN ('integer', 'decimal', 'boolean', 'text', 'duration', 'comparison', "
            "'range', 'table')",
            name=op.f("ck_clinical_rule_values_value_type_valid"),
        ),
        sa.CheckConstraint(
            _rule_text("notes", 4000), name=op.f("ck_clinical_rule_values_notes_valid")
        ),
        sa.CheckConstraint(
            "length(btrim(source_reference)) BETWEEN 1 AND 500",
            name=op.f("ck_clinical_rule_values_source_reference_valid"),
        ),
        sa.CheckConstraint(_rule_text("unit", 32), name=op.f("ck_clinical_rule_values_unit_valid")),
        sa.ForeignKeyConstraint(
            ["approved_by_user_id"],
            ["user_accounts.id"],
            name=op.f("fk_clinical_rule_values_approved_by_user_id_user_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rule_set_id"],
            ["clinical_rule_sets.id"],
            name=op.f("fk_clinical_rule_values_rule_set_id_clinical_rule_sets"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clinical_rule_values")),
        sa.UniqueConstraint(
            "rule_set_id", "rule_key", name=op.f("uq_clinical_rule_values_rule_set_id")
        ),
    )
    op.create_index(
        "ix_clinical_rule_values_set_component",
        "clinical_rule_values",
        ["rule_set_id", "component_code"],
    )

    seed_reference_sets(connection)
    seed_permissions(connection)
    seed_rule_set(connection)


def _refuse_downgrade(connection):
    checks = (
        (
            "SELECT count(*) FROM otp_admissions WHERE form_version != :legacy",
            "Nigerian-card OTP admissions exist",
        ),
        ("SELECT count(*) FROM otp_admission_assessments", "OTP admission assessments exist"),
        ("SELECT count(*) FROM otp_treatment_records", "OTP treatment records exist"),
        (
            "SELECT count(*) FROM otp_follow_up_visits WHERE visit_number IS NOT NULL "
            "OR wfh_value IS NOT NULL OR weight_loss IS NOT NULL OR no_weight_change IS NOT NULL "
            "OR palmar_pallor_anaemia IS NOT NULL OR superficial_infection IS NOT NULL "
            "OR action_medication_required IS NOT NULL OR action_medication_details IS NOT NULL "
            "OR rutf_sachets_dispensed IS NOT NULL",
            "OTP visits hold Nigerian-card fields",
        ),
        (
            "SELECT (SELECT count(*) FROM otp_admissions WHERE muac_mm > 9999) "
            "+ (SELECT count(*) FROM otp_follow_up_visits WHERE muac_mm > 9999)",
            "MUAC values exceed the legacy NUMERIC(5,2) centimetre column",
        ),
        (
            "SELECT count(*) FROM clinical_rule_sets WHERE id != CAST(:seed AS UUID)",
            "clinical rule sets other than the Stage 14 seed exist",
        ),
        (
            "SELECT count(*) FROM audit_events WHERE category = 'clinical_rules'",
            "clinical rule audit history exists",
        ),
    )
    for query, reason in checks:
        if connection.scalar(sa.text(query), {"legacy": LEGACY, "seed": str(RULE_SET_ID)}):
            raise RuntimeError(f"Stage 14 downgrade refused: {reason}; preserve them first.")
    if not _seeded_rule_set_unchanged(connection):
        raise RuntimeError(
            "Stage 14 downgrade refused: the seeded clinical rule set was changed; "
            "preserve it first."
        )


def downgrade() -> None:
    connection = op.get_bind()
    _refuse_downgrade(connection)

    op.drop_index("ix_clinical_rule_values_set_component", table_name="clinical_rule_values")
    op.drop_table("clinical_rule_values")
    op.drop_index("ix_clinical_rule_sets_family_status", table_name="clinical_rule_sets")
    op.drop_table("clinical_rule_sets")
    for index in (
        "ix_otp_treatment_records_visit",
        "ix_otp_treatment_records_medication",
        "ix_otp_treatment_records_admission_date",
    ):
        op.drop_index(index, table_name="otp_treatment_records")
    op.drop_table("otp_treatment_records")
    op.drop_table("otp_admission_assessments")

    visits = "otp_follow_up_visits"
    for name in (
        "rutf_sachets_nonnegative",
        "action_details_valid",
        "wfh_nchs_nonnegative",
        "wfh_standard_valid",
        "wfh_pair_consistent",
        "wfh_finite",
        "visit_number_valid",
    ):
        op.drop_constraint(op.f(f"ck_{visits}_{name}"), visits, type_="check")
    for column in (
        "rutf_sachets_dispensed",
        "action_medication_details",
        "action_medication_required",
        "superficial_infection",
        "palmar_pallor_anaemia",
        "no_weight_change",
        "weight_loss",
        "wfh_reference_standard",
        "wfh_value",
        "visit_number",
    ):
        op.drop_column(visits, column)

    admissions = "otp_admissions"
    op.drop_index("ix_otp_admissions_entry_subtype", table_name=admissions)
    op.drop_index("ix_otp_admissions_entry_category", table_name=admissions)
    for column in ("entry_subtype_id", "entry_category_id"):
        op.drop_constraint(
            op.f(f"fk_otp_admissions_{column}_reference_values"), admissions, type_="foreignkey"
        )
    for name in (
        "chw_name_nonblank",
        "wfh_nchs_nonnegative",
        "wfh_standard_valid",
        "wfh_pair_consistent",
        "wfh_finite",
    ):
        op.drop_constraint(op.f(f"ck_{admissions}_{name}"), admissions, type_="check")
    for column in (
        "community_health_worker_name",
        "entry_subtype_id",
        "entry_category_id",
        "card_defaulter",
        "card_relapse",
        "card_readmission",
        "wfh_reference_standard",
        "wfh_value",
    ):
        op.drop_column(admissions, column)

    # Restore centimetres exactly: muac_cm = muac_mm / 10.
    for table in (admissions, visits):
        op.add_column(table, sa.Column("muac_cm", sa.Numeric(5, 2), nullable=True))
        connection.execute(
            sa.text(f"UPDATE {table} SET muac_cm = CAST(muac_mm AS NUMERIC) / 10")  # noqa: S608
        )
        op.drop_constraint(op.f(f"ck_{table}_muac_nonnegative"), table, type_="check")
        op.drop_column(table, "muac_mm")
        op.create_check_constraint(
            "muac_valid",
            table,
            "muac_cm IS NULL OR (muac_cm >= 0 AND muac_cm != 'NaN'::numeric "
            "AND muac_cm < 'Infinity'::numeric)",
        )

    op.drop_index("ix_otp_admissions_form_version", table_name=admissions)
    op.drop_constraint(op.f("ck_otp_admissions_form_version_valid"), admissions, type_="check")
    op.drop_column(admissions, "form_version")

    connection.execute(
        sa.text("DELETE FROM reference_values WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": [str(value) for value in VALUE_IDS.values()]},
    )
    connection.execute(
        sa.text("DELETE FROM reference_sets WHERE id = ANY(CAST(:ids AS UUID[]))"),
        {"ids": [str(value) for value in SET_IDS.values()]},
    )
    for identifier in PERMISSION_IDS.values():
        connection.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_id = :id"), {"id": identifier}
        )
        connection.execute(sa.text("DELETE FROM permissions WHERE id = :id"), {"id": identifier})
    _audit_categories(PRIOR_AUDIT_CATEGORIES)
