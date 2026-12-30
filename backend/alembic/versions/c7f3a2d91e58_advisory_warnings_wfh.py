"""Advisory warning thresholds, the Annex 14 weight-for-height tables and "No oedema" (Stage 18).

Revision ID: c7f3a2d91e58
Revises: b6d2e8f4a913

Seeds 14 PROVISIONAL values into the existing PROVISIONAL rule set ``ng_fmoh_cmam_2010`` (FMoH
CMAM National Operational Guidelines 2010): the home-visit and referral thresholds of Tables 4.13
and 4.14 (p.45-46 [PDF 36-37]), the Annex 6 card marks (p.82 [PDF 73]), the Table 3.2
complication limits (p.33 [PDF 24]) and the two Annex 14 weight-for-height tables, copied from
the printed pages (p.95-96 [PDF 86-87]) and not calculated. Adds the controlled value
``no_oedema`` ("No oedema", wording of Figure 3.2, p.32 [PDF 23]) to ``ng_otp_oedema_grade`` so
that the absence of oedema can be recorded; a blank still means "not recorded". The value is
not printed on the Annex 6 card (decision register O16).

No table or column is added, no existing row changes and no audit event is written. Rule values
are read only by the advisory warnings service (decision register P31-P46); nothing here
records, ticks, refuses or triggers anything.
"""

import json
from collections.abc import Sequence
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision: str = "c7f3a2d91e58"
down_revision: str | Sequence[str] | None = "b6d2e8f4a913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RULE_SET_CODE = "ng_fmoh_cmam_2010"
RULE_SET_ID = uuid5(NAMESPACE_URL, "cmam-dhrs:clinical-rule-set:" + RULE_SET_CODE)
OEDEMA_SET = "ng_otp_oedema_grade"
OEDEMA_SET_ID = uuid5(NAMESPACE_URL, "cmam-dhrs:reference-set:" + OEDEMA_SET)
NO_OEDEMA = {
    "code": "no_oedema",
    "label": "No oedema",
    "description": (
        "Source meaning: no bilateral pitting oedema found (wording of FMoH CMAM 2010 Figure 3.2, "
        "p.32 [PDF 23]). Not printed on the Annex 6 card, which lists only + ++ +++ (decision "
        "register O16, P38). A blank means that oedema was not recorded. Recording only."
    ),
    "sort_order": 40,
}
NO_OEDEMA_ID = uuid5(NAMESPACE_URL, f"cmam-dhrs:reference-value:{OEDEMA_SET}:no_oedema")
# Columns holding an ng_otp_oedema_grade value (admission, visit and transfer slip).
OEDEMA_COLUMNS = (
    ("otp_admissions", "bilateral_pitting_oedema_id"),
    ("otp_follow_up_visits", "bilateral_pitting_oedema_id"),
    ("component_transfers", "oedema_id"),
)
ALL = None
OTP = "outpatient_care"
WFH_COLUMNS = ("position", "cm", "below_minus_3_kg", "below_minus_2_kg", "median_kg")
WFH_NOTE = (
    "Copied from the printed Annex 14 table (WHO 2006, z-score columns '< -3', '< -2' and '0'); "
    "lying down 55-84.5 cm, standing up 85-115 cm, steps of 0.5 cm. Numbers are as printed; "
    "values printed without a decimal (e.g. '4') are written '4.0'. Verified: 121 rows, -3 < -2 < "
    "median in every row, columns never decrease, column sums as printed. The 2016 inpatient "
    "guideline (Annex 2, p.94-97 [PDF 104-107]) recommends one table for both sexes derived from "
    "the boys' standard, with the position change at 87 cm; it is documented, not used "
    "(decision register P33)."
)

WFH_BOYS_ROWS = (
    ("length", "55.0", "3.6", "3.8", "4.5"),
    ("length", "55.5", "3.7", "4.0", "4.7"),
    ("length", "56.0", "3.8", "4.1", "4.8"),
    ("length", "56.5", "3.9", "4.2", "5.0"),
    ("length", "57.0", "4.0", "4.3", "5.1"),
    ("length", "57.5", "4.1", "4.5", "5.3"),
    ("length", "58.0", "4.3", "4.6", "5.4"),
    ("length", "58.5", "4.4", "4.7", "5.6"),
    ("length", "59.0", "4.5", "4.8", "5.7"),
    ("length", "59.5", "4.6", "5.0", "5.9"),
    ("length", "60.0", "4.7", "5.1", "6.0"),
    ("length", "60.5", "4.8", "5.2", "6.1"),
    ("length", "61.0", "4.9", "5.3", "6.3"),
    ("length", "61.5", "5.0", "5.4", "6.4"),
    ("length", "62.0", "5.1", "5.6", "6.5"),
    ("length", "62.5", "5.2", "5.7", "6.7"),
    ("length", "63.0", "5.3", "5.8", "6.8"),
    ("length", "63.5", "5.4", "5.9", "6.9"),
    ("length", "64.0", "5.5", "6.0", "7.0"),
    ("length", "64.5", "5.6", "6.1", "7.1"),
    ("length", "65.0", "5.7", "6.2", "7.3"),
    ("length", "65.5", "5.8", "6.3", "7.4"),
    ("length", "66.0", "5.9", "6.4", "7.5"),
    ("length", "66.5", "6.0", "6.5", "7.6"),
    ("length", "67.0", "6.1", "6.6", "7.7"),
    ("length", "67.5", "6.2", "6.7", "7.9"),
    ("length", "68.0", "6.3", "6.8", "8.0"),
    ("length", "68.5", "6.4", "6.9", "8.1"),
    ("length", "69.0", "6.5", "7.0", "8.2"),
    ("length", "69.5", "6.6", "7.1", "8.3"),
    ("length", "70.0", "6.6", "7.2", "8.4"),
    ("length", "70.5", "6.7", "7.3", "8.5"),
    ("length", "71.0", "6.8", "7.4", "8.6"),
    ("length", "71.5", "6.9", "7.5", "8.8"),
    ("length", "72.0", "7.0", "7.6", "8.9"),
    ("length", "72.5", "7.1", "7.6", "9.0"),
    ("length", "73.0", "7.2", "7.7", "9.1"),
    ("length", "73.5", "7.2", "7.8", "9.2"),
    ("length", "74.0", "7.3", "7.9", "9.3"),
    ("length", "74.5", "7.4", "8.0", "9.4"),
    ("length", "75.0", "7.5", "8.1", "9.5"),
    ("length", "75.5", "7.6", "8.2", "9.6"),
    ("length", "76.0", "7.6", "8.3", "9.7"),
    ("length", "76.5", "7.7", "8.3", "9.8"),
    ("length", "77.0", "7.8", "8.4", "9.9"),
    ("length", "77.5", "7.9", "8.5", "10.0"),
    ("length", "78.0", "7.9", "8.6", "10.1"),
    ("length", "78.5", "8.0", "8.7", "10.2"),
    ("length", "79.0", "8.1", "8.7", "10.3"),
    ("length", "79.5", "8.2", "8.8", "10.4"),
    ("length", "80.0", "8.2", "8.9", "10.4"),
    ("length", "80.5", "8.3", "9.0", "10.5"),
    ("length", "81.0", "8.4", "9.1", "10.6"),
    ("length", "81.5", "8.5", "9.1", "10.7"),
    ("length", "82.0", "8.5", "9.2", "10.8"),
    ("length", "82.5", "8.6", "9.3", "10.9"),
    ("length", "83.0", "8.7", "9.4", "11.0"),
    ("length", "83.5", "8.8", "9.5", "11.2"),
    ("length", "84.0", "8.9", "9.6", "11.3"),
    ("length", "84.5", "9.0", "9.7", "11.4"),
    ("height", "85.0", "9.2", "10.0", "11.7"),
    ("height", "85.5", "9.3", "10.1", "11.8"),
    ("height", "86.0", "9.4", "10.2", "11.9"),
    ("height", "86.5", "9.5", "10.3", "12.0"),
    ("height", "87.0", "9.6", "10.4", "12.2"),
    ("height", "87.5", "9.7", "10.5", "12.3"),
    ("height", "88.0", "9.8", "10.6", "12.4"),
    ("height", "88.5", "9.9", "10.7", "12.5"),
    ("height", "89.0", "10.0", "10.8", "12.6"),
    ("height", "89.5", "10.1", "10.9", "12.8"),
    ("height", "90.0", "10.2", "11.0", "12.9"),
    ("height", "90.5", "10.3", "11.1", "13.0"),
    ("height", "91.0", "10.4", "11.2", "13.1"),
    ("height", "91.5", "10.5", "11.3", "13.2"),
    ("height", "92.0", "10.6", "11.4", "13.4"),
    ("height", "92.5", "10.7", "11.5", "13.5"),
    ("height", "93.0", "10.8", "11.6", "13.6"),
    ("height", "93.5", "10.9", "11.7", "13.7"),
    ("height", "94.0", "11.0", "11.8", "13.8"),
    ("height", "94.5", "11.1", "11.9", "13.9"),
    ("height", "95.0", "11.1", "12.0", "14.1"),
    ("height", "95.5", "11.2", "12.1", "14.2"),
    ("height", "96.0", "11.3", "12.2", "14.3"),
    ("height", "96.5", "11.4", "12.3", "14.4"),
    ("height", "97.0", "11.5", "12.4", "14.6"),
    ("height", "97.5", "11.6", "12.5", "14.7"),
    ("height", "98.0", "11.7", "12.6", "14.8"),
    ("height", "98.5", "11.8", "12.8", "14.9"),
    ("height", "99.0", "11.9", "12.9", "15.1"),
    ("height", "99.5", "12.0", "13.0", "15.2"),
    ("height", "100.0", "12.1", "13.1", "15.4"),
    ("height", "100.5", "12.2", "13.2", "15.5"),
    ("height", "101.0", "12.3", "13.3", "15.6"),
    ("height", "101.5", "12.4", "13.4", "15.8"),
    ("height", "102.0", "12.5", "13.6", "15.9"),
    ("height", "102.5", "12.6", "13.7", "16.1"),
    ("height", "103.0", "12.8", "13.8", "16.2"),
    ("height", "103.5", "12.9", "13.9", "16.4"),
    ("height", "104.0", "13.0", "14.0", "16.5"),
    ("height", "104.5", "13.1", "14.2", "16.7"),
    ("height", "105.0", "13.2", "14.3", "16.8"),
    ("height", "105.5", "13.3", "14.4", "17.0"),
    ("height", "106.0", "13.4", "14.5", "17.2"),
    ("height", "106.5", "13.5", "14.7", "17.3"),
    ("height", "107.0", "13.7", "14.8", "17.5"),
    ("height", "107.5", "13.8", "14.9", "17.7"),
    ("height", "108.0", "13.9", "15.1", "17.8"),
    ("height", "108.5", "14.0", "15.2", "18.0"),
    ("height", "109.0", "14.1", "15.3", "18.2"),
    ("height", "109.5", "14.3", "15.5", "18.3"),
    ("height", "110.0", "14.4", "15.6", "18.5"),
    ("height", "110.5", "14.5", "15.8", "18.7"),
    ("height", "111.0", "14.6", "15.9", "18.9"),
    ("height", "111.5", "14.8", "16.0", "19.1"),
    ("height", "112.0", "14.9", "16.2", "19.2"),
    ("height", "112.5", "15.0", "16.3", "19.4"),
    ("height", "113.0", "15.2", "16.5", "19.6"),
    ("height", "113.5", "15.3", "16.6", "19.8"),
    ("height", "114.0", "15.4", "16.8", "20.0"),
    ("height", "114.5", "15.6", "16.9", "20.2"),
    ("height", "115.0", "15.7", "17.1", "20.4"),
)
WFH_GIRLS_ROWS = (
    ("length", "55.0", "3.5", "3.8", "4.5"),
    ("length", "55.5", "3.6", "3.9", "4.7"),
    ("length", "56.0", "3.7", "4.0", "4.8"),
    ("length", "56.5", "3.8", "4.1", "5.0"),
    ("length", "57.0", "3.9", "4.3", "5.1"),
    ("length", "57.5", "4.0", "4.4", "5.2"),
    ("length", "58.0", "4.1", "4.5", "5.4"),
    ("length", "58.5", "4.2", "4.6", "5.5"),
    ("length", "59.0", "4.3", "4.7", "5.6"),
    ("length", "59.5", "4.4", "4.8", "5.7"),
    ("length", "60.0", "4.5", "4.9", "5.9"),
    ("length", "60.5", "4.6", "5.0", "6.0"),
    ("length", "61.0", "4.7", "5.1", "6.1"),
    ("length", "61.5", "4.8", "5.2", "6.3"),
    ("length", "62.0", "4.9", "5.3", "6.4"),
    ("length", "62.5", "5.0", "5.4", "6.5"),
    ("length", "63.0", "5.1", "5.5", "6.6"),
    ("length", "63.5", "5.2", "5.6", "6.7"),
    ("length", "64.0", "5.3", "5.7", "6.9"),
    ("length", "64.5", "5.4", "5.8", "7.0"),
    ("length", "65.0", "5.5", "5.9", "7.1"),
    ("length", "65.5", "5.5", "6.0", "7.2"),
    ("length", "66.0", "5.6", "6.1", "7.3"),
    ("length", "66.5", "5.7", "6.2", "7.4"),
    ("length", "67.0", "5.8", "6.3", "7.5"),
    ("length", "67.5", "5.9", "6.4", "7.6"),
    ("length", "68.0", "6.0", "6.5", "7.7"),
    ("length", "68.5", "6.1", "6.6", "7.9"),
    ("length", "69.0", "6.1", "6.7", "8.0"),
    ("length", "69.5", "6.2", "6.8", "8.1"),
    ("length", "70.0", "6.3", "6.9", "8.2"),
    ("length", "70.5", "6.4", "6.9", "8.3"),
    ("length", "71.0", "6.5", "7.0", "8.4"),
    ("length", "71.5", "6.5", "7.1", "8.5"),
    ("length", "72.0", "6.6", "7.2", "8.6"),
    ("length", "72.5", "6.7", "7.3", "8.7"),
    ("length", "73.0", "6.8", "7.4", "8.8"),
    ("length", "73.5", "6.9", "7.4", "8.9"),
    ("length", "74.0", "6.9", "7.5", "9.0"),
    ("length", "74.5", "7.0", "7.6", "9.1"),
    ("length", "75.0", "7.1", "7.7", "9.1"),
    ("length", "75.5", "7.1", "7.8", "9.2"),
    ("length", "76.0", "7.2", "7.8", "9.3"),
    ("length", "76.5", "7.3", "7.9", "9.4"),
    ("length", "77.0", "7.4", "8.0", "9.5"),
    ("length", "77.5", "7.4", "8.1", "9.6"),
    ("length", "78.0", "7.5", "8.2", "9.7"),
    ("length", "78.5", "7.6", "8.2", "9.8"),
    ("length", "79.0", "7.7", "8.3", "9.9"),
    ("length", "79.5", "7.7", "8.4", "10.0"),
    ("length", "80.0", "7.8", "8.5", "10.1"),
    ("length", "80.5", "7.9", "8.6", "10.2"),
    ("length", "81.0", "8.0", "8.7", "10.3"),
    ("length", "81.5", "8.1", "8.8", "10.4"),
    ("length", "82.0", "8.1", "8.8", "10.5"),
    ("length", "82.5", "8.2", "8.9", "10.6"),
    ("length", "83.0", "8.3", "9.0", "10.7"),
    ("length", "83.5", "8.4", "9.1", "10.9"),
    ("length", "84.0", "8.5", "9.2", "11.0"),
    ("length", "84.5", "8.6", "9.3", "11.1"),
    ("height", "85.0", "8.8", "9.6", "11.4"),
    ("height", "85.5", "8.9", "9.7", "11.5"),
    ("height", "86.0", "9.0", "9.8", "11.6"),
    ("height", "86.5", "9.1", "9.9", "11.8"),
    ("height", "87.0", "9.2", "10.0", "11.9"),
    ("height", "87.5", "9.3", "10.1", "12.0"),
    ("height", "88.0", "9.4", "10.2", "12.1"),
    ("height", "88.5", "9.5", "10.3", "12.3"),
    ("height", "89.0", "9.6", "10.4", "12.4"),
    ("height", "89.5", "9.7", "10.5", "12.5"),
    ("height", "90.0", "9.8", "10.6", "12.6"),
    ("height", "90.5", "9.9", "10.7", "12.8"),
    ("height", "91.0", "10.0", "10.9", "12.9"),
    ("height", "91.5", "10.1", "11.0", "13.0"),
    ("height", "92.0", "10.2", "11.1", "13.1"),
    ("height", "92.5", "10.3", "11.2", "13.3"),
    ("height", "93.0", "10.4", "11.3", "13.4"),
    ("height", "93.5", "10.5", "11.4", "13.5"),
    ("height", "94.0", "10.6", "11.5", "13.6"),
    ("height", "94.5", "10.7", "11.6", "13.8"),
    ("height", "95.0", "10.8", "11.7", "13.9"),
    ("height", "95.5", "10.8", "11.8", "14.0"),
    ("height", "96.0", "10.9", "11.9", "14.1"),
    ("height", "96.5", "11.0", "12.0", "14.3"),
    ("height", "97.0", "11.1", "12.1", "14.4"),
    ("height", "97.5", "11.2", "12.2", "14.5"),
    ("height", "98.0", "11.3", "12.3", "14.7"),
    ("height", "98.5", "11.4", "12.4", "14.8"),
    ("height", "99.0", "11.5", "12.5", "14.9"),
    ("height", "99.5", "11.6", "12.7", "15.1"),
    ("height", "100.0", "11.7", "12.8", "15.2"),
    ("height", "100.5", "11.9", "12.9", "15.4"),
    ("height", "101.0", "12.0", "13.0", "15.5"),
    ("height", "101.5", "12.1", "13.1", "15.7"),
    ("height", "102.0", "12.2", "13.3", "15.8"),
    ("height", "102.5", "12.3", "13.4", "16.0"),
    ("height", "103.0", "12.4", "13.5", "16.1"),
    ("height", "103.5", "12.5", "13.6", "16.3"),
    ("height", "104.0", "12.6", "13.8", "16.4"),
    ("height", "104.5", "12.8", "13.9", "16.6"),
    ("height", "105.0", "12.9", "14.0", "16.8"),
    ("height", "105.5", "13.0", "14.2", "16.9"),
    ("height", "106.0", "13.1", "14.3", "17.1"),
    ("height", "106.5", "13.3", "14.5", "17.3"),
    ("height", "107.0", "13.4", "14.6", "17.5"),
    ("height", "107.5", "13.5", "14.7", "17.7"),
    ("height", "108.0", "13.7", "14.9", "17.8"),
    ("height", "108.5", "13.8", "15.0", "18.0"),
    ("height", "109.0", "13.9", "15.2", "18.2"),
    ("height", "109.5", "14.1", "15.4", "18.4"),
    ("height", "110.0", "14.2", "15.5", "18.6"),
    ("height", "110.5", "14.4", "15.7", "18.8"),
    ("height", "111.0", "14.5", "15.8", "19.0"),
    ("height", "111.5", "14.7", "16.0", "19.2"),
    ("height", "112.0", "14.8", "16.2", "19.4"),
    ("height", "112.5", "15.0", "16.3", "19.6"),
    ("height", "113.0", "15.1", "16.5", "19.8"),
    ("height", "113.5", "15.3", "16.7", "20.0"),
    ("height", "114.0", "15.4", "16.8", "20.2"),
    ("height", "114.5", "15.6", "17.0", "20.5"),
    ("height", "115.0", "15.7", "17.2", "20.7"),
)


def _table(columns, rows):
    return {"columns": list(columns), "rows": [list(row) for row in rows]}


def _cmp(operator, value):
    return {"operator": operator, "value": value}


# (rule_key, component_code, value_type, value, unit, source location in the 2010 guideline,
#  notes or None). Page numbers are printed pages; [PDF n] is the PDF page.
RULE_VALUES = (
    (
        "otp.home_visit.weight_loss_visits",
        OTP,
        "integer",
        2,
        "visits",
        "Table 4.13, p.45 [PDF 36]",
        'Printed: "Weight loss during two consecutive visits". Loss at N visits means N visits '
        "in a row, each lighter than the one before (N+1 weights; decision register P35).",
    ),
    (
        "otp.home_visit.static_weight_visits",
        OTP,
        "integer",
        3,
        "visits",
        "Table 4.13, p.45 [PDF 36]",
        'Printed: "Static weight during three consecutive visits". Static at N visits means N '
        "equal recorded weights in a row, with no tolerance (decision register P35, P36).",
    ),
    (
        "otp.home_visit.after_sc_weeks",
        OTP,
        "duration",
        1,
        "weeks",
        "Table 4.13, p.45 [PDF 36]",
        'Printed: "All transferred from Stabilisation care (during first week)".',
    ),
    (
        "otp.card.below_admission_weight_from_visit",
        OTP,
        "integer",
        3,
        "visits",
        "Annex 6 follow-up page, p.82 [PDF 73]",
        'Printed: "* if below admission weight arrange home visit or refer to inpatient care". '
        'The "*" is printed in the Weight loss row at visits 3 and 5 (ADM is visit 1); the value '
        "is read as from visit 3 onward.",
    ),
    (
        "otp.refer_sc.weight_loss_visits",
        OTP,
        "integer",
        3,
        "visits",
        "Table 4.14, p.46 [PDF 37]",
        'Printed: "Weight loss during three consecutive visits (not related to loss of oedema)".',
    ),
    (
        "otp.refer_sc.static_weight_visits",
        OTP,
        "integer",
        4,
        "visits",
        "Table 4.14, p.46 [PDF 37]; Annex 6, p.82 [PDF 73]",
        'Printed: "Static weight during four consecutive visits"; Annex 6 "** if the weight does '
        'not change by the 4th visit, arrange home visit or refer to inpatient care" (visit 4, '
        "ADM is visit 1).",
    ),
    (
        "otp.refer_sc.week_check",
        OTP,
        "duration",
        3,
        "weeks",
        "Table 4.14, p.46 [PDF 37]",
        'Printed: "weight at week 3 lower than weight at admission" and "Oedema is not '
        'disappearing at week 3". Week 3 is read as 3 full weeks from this OTP admission '
        "(decision register P39).",
    ),
    (
        "otp.refer_sc.temperature_above_c",
        OTP,
        "comparison",
        _cmp(">", 39),
        "celsius",
        "Table 4.14, p.46 [PDF 37]",
        'Printed: "Fever > 39°C"; no measuring site is named (decision register P42).',
    ),
    (
        "otp.refer_sc.temperature_below_c",
        OTP,
        "comparison",
        _cmp("<", 35),
        "celsius",
        "Table 4.14, p.46 [PDF 37]",
        'Printed: "hypothermia < 35°C"; no measuring site is named (decision register P42).',
    ),
    (
        "otp.complications.axillary_temperature_high_c",
        OTP,
        "comparison",
        _cmp(">=", "38.5"),
        "celsius",
        "Table 3.2, p.33 [PDF 24]",
        'Printed: "axillary temperature ≥ 38.5°C" (rectal ≥ 39°C is not seeded: the card does '
        "not record the site).",
    ),
    (
        "otp.complications.axillary_temperature_low_c",
        OTP,
        "comparison",
        _cmp("<", "35.5"),
        "celsius",
        "Table 3.2, p.33 [PDF 24]",
        'Printed: "axillary temperature < 35.5°C" (rectal < 36 C is not seeded).',
    ),
    (
        "otp.complications.respiratory_rate_by_age",
        OTP,
        "table",
        _table(
            ("age_from_months", "age_below_months", "above_per_minute"),
            ((2, 12, 50), (12, 60, 40), (60, None, 30)),
        ),
        None,
        "Table 3.2, p.33 [PDF 24]; Table 4.14, p.46 [PDF 37]",
        'Printed: "> 50 respirations/minute (child between 2 and 12 months old)", "> 40 (child '
        'between 1 and 5 years old)", "> 30 (child older than 5 years)". A child of exactly 12 '
        "months is in the second band, as on the card (12-59 months).",
    ),
    (
        "classification.wfh_table.boys",
        ALL,
        "table",
        _table(WFH_COLUMNS, WFH_BOYS_ROWS),
        None,
        "Annex 14 (boys), p.95 [PDF 86]",
        WFH_NOTE,
    ),
    (
        "classification.wfh_table.girls",
        ALL,
        "table",
        _table(WFH_COLUMNS, WFH_GIRLS_ROWS),
        None,
        "Annex 14 (girls), p.96 [PDF 87]",
        WFH_NOTE,
    ),
)
RULE_VALUE_IDS = {
    key: uuid5(NAMESPACE_URL, f"cmam-dhrs:clinical-rule-value:{RULE_SET_CODE}:{key}")
    for key, *_ in RULE_VALUES
}


def _source_reference(location):
    return f"2010 guideline, {location}"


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


def _stored_rule_values(connection):
    rows = (
        connection.execute(
            sa.text(
                "SELECT id, rule_set_id, rule_key, component_code, population, value_type, "
                "CAST(value AS TEXT) AS value, unit, status, source_reference, notes, "
                "approved_at, approved_by_user_id FROM clinical_rule_values "
                "WHERE rule_set_id = CAST(:set_id AS UUID) AND (rule_key IN :keys "
                "OR id IN :ids)"
            ).bindparams(sa.bindparam("keys", expanding=True), sa.bindparam("ids", expanding=True)),
            {
                "set_id": str(RULE_SET_ID),
                "keys": [key for key, *_ in RULE_VALUES],
                "ids": [str(identifier) for identifier in RULE_VALUE_IDS.values()],
            },
        )
        .mappings()
        .all()
    )
    return {row["id"]: {**row, "value": json.loads(row["value"])} for row in rows}


def _rule_set_status(connection):
    return connection.scalar(
        sa.text(
            "SELECT status FROM clinical_rule_sets WHERE id = CAST(:id AS UUID) AND code = :code"
        ),
        {"id": str(RULE_SET_ID), "code": RULE_SET_CODE},
    )


def seed_rule_values(connection):
    """Add the Stage 18 values to the provisional set; idempotent, conflict-checked."""
    status = _rule_set_status(connection)
    if status is None:
        raise RuntimeError(f"Stage 18 upgrade refused: the rule set {RULE_SET_CODE!r} is missing.")
    if status != "provisional":
        raise RuntimeError(
            f"Stage 18 upgrade refused: the rule set {RULE_SET_CODE!r} is {status}, "
            "not provisional."
        )
    expected = _expected_rule_values()
    stored = _stored_rule_values(connection)
    for identifier, row in stored.items():
        if expected.get(identifier) != row:
            raise RuntimeError(
                f"Stage 18 upgrade refused: the rule value {row['rule_key']!r} already exists "
                "with other content."
            )
    for identifier, value in expected.items():
        if identifier in stored:
            continue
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


def seed_no_oedema(connection):
    """Add ng_otp_oedema_grade.no_oedema; idempotent, conflict-checked."""
    if not connection.scalar(
        sa.text("SELECT count(*) FROM reference_sets WHERE id = CAST(:id AS UUID) AND code = :c"),
        {"id": str(OEDEMA_SET_ID), "c": OEDEMA_SET},
    ):
        raise RuntimeError(
            f"Stage 18 upgrade refused: the reference set {OEDEMA_SET!r} is missing."
        )
    rows = (
        connection.execute(
            sa.text(
                "SELECT id, reference_set_id, code, label, description, sort_order, is_active, "
                "valid_from, valid_to FROM reference_values WHERE (reference_set_id = "
                "CAST(:set_id AS UUID) AND code = :code) OR id = CAST(:id AS UUID)"
            ),
            {"set_id": str(OEDEMA_SET_ID), "code": NO_OEDEMA["code"], "id": str(NO_OEDEMA_ID)},
        )
        .mappings()
        .all()
    )
    expected = {
        "id": NO_OEDEMA_ID,
        "reference_set_id": OEDEMA_SET_ID,
        **NO_OEDEMA,
        "is_active": True,
        "valid_from": None,
        "valid_to": None,
    }
    if rows:
        if len(rows) != 1 or dict(rows[0]) != expected:
            raise RuntimeError(
                f"Stage 18 upgrade refused: the controlled value {OEDEMA_SET}.no_oedema "
                "conflicts with data."
            )
        return
    connection.execute(
        sa.text(
            "INSERT INTO reference_values (id, reference_set_id, code, label, description, "
            "sort_order, is_active) VALUES (CAST(:id AS UUID), CAST(:set_id AS UUID), :code, "
            ":label, :description, :sort_order, true)"
        ),
        {"id": str(NO_OEDEMA_ID), "set_id": str(OEDEMA_SET_ID), **NO_OEDEMA},
    )


def upgrade() -> None:
    connection = op.get_bind()
    seed_rule_values(connection)
    seed_no_oedema(connection)


def _refuse_downgrade(connection):
    uses = " OR ".join(
        f"EXISTS (SELECT 1 FROM {table} WHERE {column} = CAST(:value AS UUID))"
        for table, column in OEDEMA_COLUMNS
    )
    if connection.scalar(sa.text(f"SELECT {uses}"), {"value": str(NO_OEDEMA_ID)}):
        reason = 'records use the value "No oedema"'
    elif (_rule_set_status(connection) or "provisional") != "provisional":
        reason = f"the rule set {RULE_SET_CODE} is no longer provisional"
    elif any(
        _expected_rule_values().get(identifier) != row
        for identifier, row in _stored_rule_values(connection).items()
    ):
        reason = "Stage 18 rule values were edited or approved"
    else:
        return
    raise RuntimeError(f"Stage 18 downgrade refused: {reason}; preserve them first.")


def downgrade() -> None:
    connection = op.get_bind()
    _refuse_downgrade(connection)
    connection.execute(
        sa.text("DELETE FROM clinical_rule_values WHERE id IN :ids").bindparams(
            sa.bindparam("ids", expanding=True)
        ),
        {"ids": [str(identifier) for identifier in RULE_VALUE_IDS.values()]},
    )
    connection.execute(
        sa.text("DELETE FROM reference_values WHERE id = CAST(:id AS UUID)"),
        {"id": str(NO_OEDEMA_ID)},
    )
