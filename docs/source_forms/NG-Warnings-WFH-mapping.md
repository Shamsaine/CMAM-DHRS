# Nigerian referral, home-visit, discharge and weight-for-height criteria, mapped to the advisory warnings

Stage 18. This file lists every row of the Nigerian tables that the advisory warnings read: Table
3.2, Table 4.1, Table 4.12 (footnote), Table 4.13, Table 4.14, Table 4.16, Figure 3.3, both
footnote marks of the Annex 6 follow-up page and Annex 14. For each row it says whether the
system **checks** it (warning code), leaves it to **staff judgement**, or does **not cover** it,
and why.

Sources, both in this folder:

- "2010": FMoH *National Operational Guidelines for CMAM* (2010),
  `NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf`.
- "2016": FMoH *National Guidelines for Inpatient Management of SAM* (2016),
  `NG-FMoH-Inpatient-SAM-Guidelines-2016.pdf`.

Page references give the printed page first and the PDF page in brackets. Text was extracted with
`pdftotext -enc UTF-8 -layout`. Annex 6 (p.82 [73]), Annex 14 (p.95–96 [86–87]) and Tables 3.2,
4.14 and 4.16 were also rendered as images and read from the images, because the text layer
interleaves their columns.

> **A warning is advice only.** `GET /api/v1/otp/admissions/{admission_id}/warnings` compares
> the recorded data with the provisional rule values on every read. It never records, changes or
> blocks anything; never ticks a card field or fills `wfh_value`, `weight_loss` or
> `no_weight_change`; never requests a home visit, transfer or exit; never names an exit
> category; and never marks a child absentee, defaulter, missing, recovered or non-recovered.
> Warnings are not stored and reading them writes no audit event (decision register P31).

> **No warning does not mean the child is well.** Blank fields cannot be checked, and some
> printed criteria are not on the card. Every response lists them under `not_covered`.

Actions used below: `refer_sc` (the guideline lists this for referral to stabilisation care),
`home_visit`, `investigate`, `admission_check`, `discharge_check`, `record_check`,
`information`. Response order is the same.

## The series the checks read

- **Entries:** the admission (visit 1, Annex 6 "ADM") and every attended follow-up visit (visit
  outcome not absent, defaulter or died, as `modules/otp/attendance.py` defines it), one entry per
  date, by date. `visit_number` is not used. Absences are not entries.
- **Same date:** for the admission date the admission card value wins when it is set; for two
  visits on one date the most recently created visit that has the value wins (weight and its
  date, oedema code and label, and the WFH value and its standard travel together).
- **Missing weight:** an attended visit without a weight is skipped by the weight checks, and the
  item says a weight is missing in between (`weight_missing_between`).
- **Age for the respiratory limit:** whole months from the date of birth when it is known,
  otherwise the recorded age at admission plus whole months since admission; the response says
  which was used. Unknown age: cannot be checked.
- **Height for weight-for-height:** the entry's own height, or the latest earlier height in this
  admission (height is measured monthly, Table 4.12); the response gives the height date.
- **Weeks:** counted from this OTP admission, also for a child transferred in (P39, O51).

## 2010 Table 3.2: Case definitions of medical complications, p.33 [24]

Used for the **admission assessment** (P42). Code `ADMISSION_COMPLICATION` (`refer_sc`); needs
`otp.assessments.read`, otherwise `not_visible`.

| Printed row | Case definition (as printed) | System |
|---|---|---|
| Intractable vomiting* | "Child vomits after every oral intake" | Not covered: the assessment records no such field |
| High fever (Hyperthermia) | "axillary temperature ≥ 38.5°C, rectal temperature ≥ 39°C" | Checked: assessment temperature against `otp.complications.axillary_temperature_high_c` (>= 38.5). The card records no site; the message says so. Rectal limits not seeded (O53) |
| Hypothermia | "axillary temperature < 35.5°C, rectal temperature < 36 C" | Checked: `otp.complications.axillary_temperature_low_c` (< 35.5). Same note |
| Lower respiratory tract infection | "> 50 respirations/minute (child between 2 and 12 months old)", "> 40 … (between 1 and 5 years old)", "> 30 … (older than 5 years)" | Checked: assessment respiratory rate against `otp.complications.respiratory_rate_by_age` (strictly above; 12 months in the second band, as the card prints) |
| Severe anaemia | "palmer pallor or unusual paleness of the skin … or Hb < 7g/dl" | Not checked at admission: the assessment has no pallor field. At visits see Table 4.14 "Severe pallor with respiratory distress" |
| Skin lesion | "Broken skin, fissures, ulceration of skin" | Not covered: staff judgement |
| Unconsciousness* | "Child does not respond to painful stimuli" | Not covered (`not_covered`: "Very weak, apathy, unconscious") |
| Lethargy, not alert* | "Child is difficult to awake …" | Not covered (same item) |
| Hypoglycaemia | "Drowsiness is often the only sign … or < 75mg/dl" | Not covered: not on the card |
| Convulsions* | "During a convulsion, child's arms and legs stiffen …" | Not covered (`not_covered`: "Convulsions or fits") |
| Severe dehydration | "diagnosis of severe hydration is based on clinical signs …" | Checked: assessment dehydration recorded as `severe` |
| (Table 4.14) Chest in-drawing | — | Checked at admission only (assessment `chest_indrawing`); the follow-up page has no row for it |

## 2010 Figure 3.3: Criteria for outpatient or stabilisation care, p.35 [26]

| Printed criterion | System |
|---|---|
| "MUAC < 11.5cm / WFH <-3 Z scores", "Oedema +1 / +2" (OTP) | See Table 4.1 |
| "Free of medical complications", "Good appetite for RUTF" (OTP) | See Table 3.2 and `APPETITE_TEST` |
| "Marasmus Kwashiorkor" (SC) | `MARASMIC_KWASHIORKOR` (`refer_sc`): any oedema grade with MUAC or WFH in the severe range on the same entry (admission or latest), using `classification.sam.muac_below_mm` and the WFH band below -3. The Fig 3.2 footnote prints "oedema of any grade (+++)" (O59) |
| "Oedema (+++)" (SC) | `OEDEMA_GRADE_3` (`refer_sc`), at admission or the latest entry; `otp.triage.refer_sc.oedema_grade` |
| "< 6 months" (SC) | `AGE_BELOW_6_MONTHS` (`refer_sc`), `otp.triage.refer_sc.age_below_months` |
| "> 6 months and < 3.5kg" (SC) | `WEIGHT_BELOW_MINIMUM` (`refer_sc`), `otp.triage.refer_sc.weight_below_kg_if_over_6_months` |
| "Severe Acute Malnutrition with Medical complications and / or Lack of appetite for RUTF" (SC) | `ADMISSION_COMPLICATION`, `APPETITE_TEST` |
| Criteria for referral of children < 6 months | Not covered: OTP serves 6–59 months; `AGE_BELOW_6_MONTHS` already applies |

## 2010 Table 4.1: Criteria for new admissions to OTP, p.36 [27]

Code `ADMISSION_CRITERIA_NOT_MET` (`admission_check`), only for a new case or a returned
defaulter. "Meeting any one of these three criteria is sufficient" (p.36): one met, no item; none
met but one blank, cannot be checked.

| Printed criterion | System |
|---|---|
| "MUAC < 11.5 cm" | `otp.admission.muac_mm` (< 115) |
| "Bilateral pitting oedema (+) or (++)" | `otp.admission.oedema_grades_eligible`. "No oedema" is not met; blank is not recorded |
| "WFH < - 3 SD (if used)" | WFH band from Annex 14 strictly below the printed "< -3" weight (P34) |
| "Pass the appetite test for RUTF" | `APPETITE_TEST` at visits; the admission appetite test is a staff decision |
| "No medical complications" | `ADMISSION_COMPLICATION` |

`CRITERION_TICK_DIFFERS` (`record_check`) compares each ticked admission criterion with the
measurement (ticked but not met, or met but not ticked). The oedema tick is compared with any
recorded grade; a tick with "No oedema" is a record check, not refused.

## 2010 Table 4.12 footnote: weight gain, p.44 [35]

"A child consuming all of the RUTF ration can be expected to gain 35 – 100 g per kg in one week
(Example: Child weighs 5kg – Minimum expected weight gain is – 5 x 35 = 175g) If less than this,
the reason should be investigated".

`LOW_WEIGHT_GAIN` (`investigate`): gain between the last two weights in grams per kg of the
earlier weight per 7 days, below the minimum of `otp.progress.expected_weight_gain_range`
(35 is not below 35). 5.000 → 5.175 kg in 7 days = 35, no item; in 14 days = 17.5, item. When
any oedema grade is recorded in the window it is `information` instead (P37). Formula: O58.
"Height / length (if used): Once a month" (Table 4.12) is why WFH reuses the latest earlier height.

## 2010 Table 4.13: Criteria for home visits, p.45 [36]

| Printed row | System |
|---|---|
| "All transferred from Stabilisation care (during first week)" | `FROM_SC_FIRST_WEEK` (`home_visit`): admitted from stabilisation care (an arrived inbound transfer, the sub-type `from_stabilisation_care` or the referral source from inpatient care) and within `otp.home_visit.after_sc_weeks` of admission. Both blank: cannot be checked |
| "Weekly appointments are not respected or followed regularly (absences)" | Not covered: absences are not evaluated (P44); the attendance view shows the facts |
| "Family refuses Stabilisation care despite health worker's advice" | `REFUSED_SC` (`home_visit`): a refused transfer to inpatient care for this admission; needs `transfers.read`, otherwise `not_visible` |
| "Weight loss during two consecutive visits" | `WEIGHT_LOSS_HOME_VISIT` (`home_visit`), `otp.home_visit.weight_loss_visits` (P35). Not shown when `WEIGHT_LOSS_REFER` applies |
| "Static weight during three consecutive visits" | `STATIC_WEIGHT_HOME_VISIT` (`home_visit`), `otp.home_visit.static_weight_visits`, no tolerance (P36). Not shown when `STATIC_WEIGHT_REFER` applies |
| "Eats less than ¾ of the prescribed daily ration of RUTF" | Not covered: the card records sachets dispensed, not eaten |

## 2010 Table 4.14: Criteria for referral to stabilisation care, p.46 [37]

Used for **follow-up visits** (the latest attended visit for clinical signs).

| Printed row | System |
|---|---|
| "Weight loss during three consecutive visits (not related to loss of oedema)" | `WEIGHT_LOSS_REFER` (`refer_sc`), `otp.refer_sc.weight_loss_visits`. Any oedema in the window sets `possible_oedema_loss` (P37) |
| "Static weight during four consecutive visits" | `STATIC_WEIGHT_REFER` (`refer_sc`), `otp.refer_sc.static_weight_visits` |
| "Onset of oedema when previously absent" | `OEDEMA_ONSET` (`refer_sc`): any grade at the latest entry after "No oedema" at an earlier entry. Only blanks before: cannot be checked |
| "For cases admitted on WFH or MUAC: weight at week 3 lower than weight at admission" | `WEEK3_BELOW_ADMISSION_WEIGHT` (`refer_sc`): latest weight at least `otp.refer_sc.week_check` after admission below the admission weight; MUAC or WFH criterion ticked |
| "Oedema is not disappearing at week 3" | `OEDEMA_WEEK3` (`refer_sc`): any grade at the latest entry at least 3 weeks after admission, oedema at admission. The message uses the printed wording; the seeded `otp.refer_sc.criteria` text says "Oedema not reducing by week 3" and is not edited |
| "Failed appetite test" | `APPETITE_TEST` (`refer_sc`): RUTF test Poor or Refused, the recorded word in the message (P43) |
| "Fever > 39°C or hypothermia < 35°C" | `TEMPERATURE` (`refer_sc`), `otp.refer_sc.temperature_above_c` / `_below_c`. No site printed (P42, O53) |
| "Severe dehydration" | `DEHYDRATED` (`refer_sc`): the visit records dehydrated yes; the message says Table 4.14 means severe and the card does not record severity |
| "Repeated vomiting" | Not covered: the card records days of vomiting, not "repeated" |
| "Severe respiratory distress (IMCI criteria)": > 50 / > 40 / > 30 by age | `RESPIRATORY_RATE` (`refer_sc`), `otp.complications.respiratory_rate_by_age` |
| "Chest in-drawing" | Admission assessment only (`ADMISSION_COMPLICATION`); no follow-up row |
| "Severe pallor with respiratory distress (signs of anaemia)" | `PALLOR_WITH_FAST_BREATHING` (`refer_sc`): palmar pallor ticked and the respiratory limit exceeded at the latest visit |
| "Malaria with signs of severity" | Not covered |
| "Abscess or extended skin lesions (needing IM or IV treatment)" | Not covered |
| "Very weak, apathy, unconscious" | Not covered |
| "Convulsions or fits" | Not covered |

Text below Table 4.15 (p.47 [38]): a child not responding after 4 weeks → `FOUR_WEEKS`
(`information`), with p.45 [36] "~8 weeks (sooner with oedema)" quoted beside it (P40, O49).
"Children Non-Recovered" (p.48 [39]) and Table 7.2 (p.66 [57], "after four months in
treatment") → `TWELVE_WEEKS` (`information`, D2, O32). Both are skipped when every measurable
discharge criterion is met.

Note on p.45 [36]: the text refers to "table 4.13 below" for the referral criteria; the referral
criteria are Table 4.14.

## 2010 Table 4.16: Criteria for discharge as recovered, p.48 [39]

One item `DISCHARGE_CRITERIA` (`discharge_check`), only when at least one attended visit follows
the admission. It lists each criterion of every ticked admission criterion (all rows when several
are ticked; cannot be checked when none). Status per criterion: `met`, `not_met`,
`cannot_be_checked` (a blank is never "no") or `staff_judge`. It never says ready, recovered or
non-recovered, and never names an exit category (P41). The printed layout differs from the brief;
the PDF wins (O56).

| Admission criterion | Printed discharge criteria | System |
|---|---|---|
| "MUAC < 11.5cm" | (empty bullet); "MUAC >12.5cm (for 2 consecutive weeks)"; "Sustained weight gain"; "Clinically well" | MUAC > `otp.discharge.muac_above_mm` (125 is not met, O1) at the last `otp.discharge.consecutive_visits` entries; sustained weight gain and clinically well: `staff_judge`; the empty bullet is ignored |
| "Bilateral oedema" | "MUAC > 12.5cm"; "No oedema for 2 consecutive visits"; "Clinically well" | MUAC at the latest entry; "No oedema" recorded at the last 2 entries (blank is cannot be checked); clinically well: `staff_judge` |
| "WFH <- 3 Z scores (if used)" | "MUAC >12.5cm and"; "WFH > -2 SD for 2 consecutive visits"; "Clinically well" | MUAC and WFH band `above_minus_2` at the last 2 entries; clinically well: `staff_judge`. 2016 p.97 [107] uses -1.5 Z (O54) |

## 2010 Annex 6, OTP card follow-up page, p.82 [73]

| Printed mark | Where printed | System |
|---|---|---|
| "* if below admission weight arrange home visit or refer to inpatient care" | Weight row, visit columns 3 and 5 | `BELOW_ADMISSION_WEIGHT` (`home_visit`): latest weight below the admission weight, from visit `otp.card.below_admission_weight_from_visit` (3) onward (O57) |
| "** if the weight does not change by the 4 th visit, arrange home visit or refer to inpatient care" | "No change in weight" row, visit column 4 | Same rule as `STATIC_WEIGHT_REFER` (`otp.refer_sc.static_weight_visits` = 4, admission = visit 1) |
| Rows "Weight loss" and "No change in weight" (Y/N) | Every visit | Stored as ticked, never filled (O4). `WEIGHT_TICK_DIFFERS` (`record_check`) when a tick disagrees with the weights (P46) |
| Height row | Shaded (not measured) at visits 2–5, 8–10 and 12 | WFH reuses the latest earlier height |
| WFH row | Every visit | Stored as written. `WFH_DIFFERS` (`record_check`) when a recorded WHO z-score falls in another band than the table gives; within 0.05 of -3 or -2 agrees |
| Respiration rate band ticks "< 50 / > 50", "< 40 / > 40" | Admission | `RESPIRATION_BAND_DIFFERS` (`record_check`); a count of exactly 50 or 40 is in no printed band, so no item (O14) |
| Oedema row "+ / ++ / +++" | Every visit | "No oedema" (`no_oedema`) is added to `ng_otp_oedema_grade` but **is not printed on the card**; staff choose it when they checked and found none (P38, O16). Blank means not recorded |

## 2010 Annex 7, vitamin A, p.83 [74]; p.39 [30]

`VITAMIN_A_WITH_OEDEMA` (`information`) when oedema is recorded at admission: quotes "Do NOT give
to children with oedema" and the p.39 exceptions (signs of vitamin A deficiency, measles). With
`otp.treatments.read`, it also says when a vitamin A treatment record is dated while oedema was
recorded; without it, `VITAMIN_A_RECORD` is listed as `not_visible`. It never says a dose was
wrong.

## 2010 Table 4.9, RUTF ration by weight, p.42 [33]

Shown as a fact only: the ration row for the latest weight (rounded to 0.1 kg); below the first
band it cannot be checked. Sachets dispensed are not compared.

## 2010 Annex 14, weight-for-height tables, p.95–96 [86–87]

Seeded as `classification.wfh_table.boys` and `classification.wfh_table.girls` (all components).
Each has 121 rows from 55.0 to 115.0 cm in 0.5 cm steps: 60 "length" rows (55.0–84.5 cm, lying)
and 61 "height" rows (85.0–115.0 cm, standing). Columns as printed: "< -3", "< -2" and "0"
(median), in kg, copied as decimal strings ("4" is stored as "4.0"). Every row has
-3 < -2 < median, each column is non-decreasing, and the column sums match the brief:

| Table | Part | Sum "< -3" | Sum "< -2" | Sum median |
|---|---|---|---|---|
| Boys | length | 388.3 | 420.0 | 493.3 |
| Boys | height | 747.0 | 808.4 | 952.3 |
| Girls | length | 369.9 | 401.7 | 479.5 |
| Girls | height | 728.5 | 793.2 | 946.7 |

Lookup (`GET /api/v1/otp/weight-for-height`, `modules/otp/wfh.py`):

- Height rounded to 0.1 cm half up, then to the nearest 0.5 cm as 2016 p.11 [21] prints (.1, .2
  down to .0; .3, .4, .6, .7 to .5; .8, .9 up). 84.7 → 84.5 (length part); 84.8 → 85.0 (height
  part). The position assumed is returned.
- Bands: `below_minus_3` (weight strictly below the "< -3" weight), `minus_3_to_minus_2` (from
  the "< -3" weight up to, not including, the "< -2" weight), `at_minus_2` (equal to the "< -2"
  weight), `above_minus_2`.
- Outside 55–115 cm after rounding, or sex missing: no band and a reason. Never extrapolated; sex
  is never assumed. Decimal arithmetic throughout.
- Examples: boy 80.4 cm, 7.9 kg → 80.5 cm, `below_minus_3` ("< -3" = 8.3). Girl 80.4 cm, 7.9 kg
  → 80.5 cm, `minus_3_to_minus_2` (7.9 is the printed "< -3" weight).

The 2016 unisex table (Annex 2, p.94–97 [104–107], derived from the boys' standards, position
change at 87 cm) is documented, not used (P33, O47). 2016 Figure 5 (p.11 [21]) gives the example
80.4 cm / 7.9 kg as "< -3" on that table, which agrees with the boys' table here.

## Not covered (fixed list in every response)

Absences (Table 4.13; P44); eats less than ¾ of the ration (Table 4.13); repeated vomiting,
malaria with signs of severity, abscess or extended skin lesions, very weak / apathy /
unconscious, convulsions or fits (Table 4.14). Also not evaluated: amoxicillin and other doses
(O11), deworming, measles and malaria reminders, RUTF stock, 2-weekly visits, 2016 inpatient
criteria, 2016 6.2 criteria for a child returned from inpatient care (O52), simplified
approaches (O21).

## Privacy

The warnings never read or use any HIV field or HIV treatment record, also when the caller may
read HIV status, and do not list them as missing. A `not_visible` item names the check only. No
warning content is written to logs.
