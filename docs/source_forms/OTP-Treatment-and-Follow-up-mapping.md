# OTP Treatment and Follow-up Card: source-to-system mapping

> **Legacy (Stage 14).** This mapping describes the Ethiopian card, now the frozen legacy form
> version `et_otp_treatment_followup_card`. It applies only to records captured before Stage 14.
> New OTP records use the Nigerian OTP card: see
> [NG-OTP-Card-Annex6-mapping.md](NG-OTP-Card-Annex6-mapping.md). OTP MUAC is now stored in whole
> millimetres (`muac_mm`), not `muac_cm`. The rest of this document is unchanged.

Source: [OTP-Treatment-and-Follow-up.pdf](OTP-Treatment-and-Follow-up.pdf), two pages, preserved
unmodified (SHA-256 `9121404a35dfc01240da96c0db232af1528d64ccbefac6d2d0be35669c44e91d`).
Page 1 is "ADMISSION DETAILS: OTP Treatment Card"; page 2 is "FOLLOW UP: OTP". (A third PDF page
is blank.) Both pages were inspected visually as rendered images, not only through extracted
text.

This card is field-mapping evidence. It is **not** approved current Nigerian programme policy.
It uses Ethiopian administrative terms (Region, Woreda, Kebele), which is further evidence that it
needs validation against the forms used in the Nigerian deployment.

Status key:

- **Implemented (Stage 12)**: stored by the OTP admission record or derived from existing records.
- **Existing record**: already held by the Patient or generic CMAM architecture; not duplicated.
- **Deferred**: documented only; needs a later stage or a stakeholder decision.

Wherever the system's representation is a technical choice not stated on the form (type, bound,
precision), it is marked *technical*.

## Rendering notes

Several labels are clipped by the printed table, so the extracted text is misleading:

| Extracted text | Visible / most likely label | Treatment |
|---|---|---|
| `e-Admission (relapse)` | "Re-Admission (relapse)" (first letter clipped by the cell edge) | Stored as a yes/no field; reading flagged for confirmation |
| `lateral pitting oedema` | "Bilateral pitting oedema" | Mapped as bilateral pitting oedema |
| `Admission criteria al pitting` | "Admission criteria: Bilateral pitting [oedema]" | Mapped as one admission-criterion tick box |
| `From Routine or Community Health` + `Days` | One cell: "From Routine or Community Health Days" | `Days` is part of this label, **not** a separate numeric field |
| `ISSION:` | "ADMISSION:" (Routine Medications row header) | Deferred with medications |

## Page 1: admission details

### A. Patient identification

| Source label | System representation | Type / unit | Status | Rationale / unresolved |
|---|---|---|---|---|
| Full Name | `Patient` first/middle/last names | existing | Existing record | Not duplicated; Patient identity stays in Stage 6 |
| Registration No. | `otp_admissions.otp_registration_number` | text ≤100 (*technical*), optional, non-blank | Implemented | Manually entered. No generation, format or uniqueness scope is implied. Indexed for lookup only |
| Age (months) | `otp_admissions.age_months` | integer ≥ 0, optional | Implemented | Stored as recorded. No date of birth is inferred and no age is calculated |
| Sex (M / F) | `Patient.sex` | existing | Existing record | Not duplicated |
| Date of admission | `ComponentEnrollment.enrolled_on` (shown as `admission_date`) | date, required | Implemented | Same convention as SFP. Not in the future and not before the Episode start |
| Mother's Name | none | n/a | Deferred | The caregiver model has no relationship type, so a linked caregiver cannot be recorded as the mother. Needs a caregiver relationship-type extension |
| Reg. No. (beside Mother's Name) | none | n/a | Deferred | Meaning unclear: the mother's own registration in another programme, or the child's number repeated? |

### B. Geographic and service information

| Source label | System representation | Type / unit | Status | Rationale / unresolved |
|---|---|---|---|---|
| Region | none | n/a | Deferred | Ethiopian administrative level. Not translated to State. Needs a stakeholder decision on whether it means the patient's residence and how it maps to the Nigerian hierarchy |
| Woreda | none | n/a | Deferred | Not translated to LGA; same decision |
| Kebele | none | n/a | Deferred | Not translated to Ward; same decision |
| OTP Site | `ComponentEnrollment.service_location_id` (shown as `service_location`) | existing location | Implemented | Reuses the existing location hierarchy and service-location scope. No second hierarchy |
| Distance to the house (hours) | `otp_admissions.distance_to_home_hours` | decimal hours, ≥ 0, up to 2 decimal places (*technical*), optional | Implemented | Kept in hours. Not converted to minutes or kilometres |

### C. Referral source ("Referred by")

| Source label | System representation | Type | Status | Rationale / unresolved |
|---|---|---|---|---|
| Community Volunteer | `referral_source` = `community_volunteer` | reference value | Implemented | Reference set `otp_referral_source` |
| Other (neighbours etc.) | `referral_source` = `other` | reference value | Implemented | Label preserved |
| Self-referred | `referral_source` = `self_referred` | reference value | Implemented | |
| Name: | `otp_admissions.referrer_name` | text ≤200 (*technical*), optional | Implemented | Stored separately from the source. On the form "Name:" sits inside the Community Volunteer cell. The system does not restrict it to that source; confirm whether it applies only to volunteers |

No referral workflow, destination or receiving-facility record is created.

### D. Admission classification and route

The six options below share one printed row headed "Admission (circle)". The form does not say
whether one option in total or one per group is circled. The first three describe the case type
and the last three the route or source, so they are stored as **two separate optional fields**.
Either or both can be recorded, and the ambiguity is left for confirmation.

| Source label | System representation | Status |
|---|---|---|
| New Case | `admission_type` = `new_case` (set `otp_admission_type`) | Implemented |
| Relapse | `admission_type` = `relapse` | Implemented |
| Returned Defaulter | `admission_type` = `returned_defaulter` | Implemented |
| From Routine or Community Health Days | `admission_route` = `from_routine_or_community_health_days` (set `otp_admission_route`) | Implemented |
| From Stabilisation Centre | `admission_route` = `from_stabilisation_centre` | Implemented |
| Stabilisation Centre Refusal | `admission_route` = `stabilisation_centre_refusal` | Implemented |
| (Re-)Admission (relapse): No / Yes | `otp_admissions.readmission_relapse` boolean, optional | Implemented |
| Additional information (same row) | `otp_admissions.additional_information` text ≤2000 (*technical*), optional | Implemented |

SFP entry categories are **not** reused. No other categories were added. The relationship between
"Relapse" (admission type) and "Re-Admission (relapse)" is not defined by the form. Both are
stored as recorded, with no cross-validation.

### E. Admission anthropometry

| Source label | System representation | Type / unit | Status | Rationale / unresolved |
|---|---|---|---|---|
| Bilateral pitting oedema: + / ++ / +++ | `bilateral_pitting_oedema` (set `otp_bilateral_pitting_oedema`: `plus` "+", `plus_plus` "++", `plus_plus_plus` "+++") | reference value, optional | Implemented | The form has no "absent" value, so blank cannot tell "no oedema" from "not recorded". Needs confirmation |
| MUAC (cm) | `otp_admissions.muac_cm` | decimal **cm**, ≥ 0, up to 2 dp (*technical*) | Implemented | Kept in centimetres. **Not** converted to mm (SFP uses mm) |
| Weight (kg) | `otp_admissions.weight_kg` | decimal kg, ≥ 0, 3 dp | Implemented | Same precision as SFP |
| Height/length (cm) | `otp_admissions.height_length_cm` | decimal cm, ≥ 0, 2 dp | Implemented | One field, because the form records height or length in one cell |
| Weight for height/length (WFH) | `otp_admissions.wfh_as_recorded` | text ≤50 (*technical*) | Implemented | The form does not say whether WFH is a z-score, % of median or a category. Stored as written, with no reference standard. **Not** the SFP numeric+standard representation. Never calculated |
| Admission criteria: Bilateral pitting [oedema] | `admission_criterion_oedema` boolean | tick box | Implemented | Records what was ticked; never derived from measurements |
| Admission criteria: MUAC | `admission_criterion_muac` boolean | tick box | Implemented | As above |
| Admission criteria: Weight for height | `admission_criterion_wfh` boolean | tick box | Implemented | As above |
| Admission criteria: Other: | `admission_criterion_other` text ≤200 (*technical*) | free text | Implemented | |

No thresholds, SAM/MAM classification, eligibility decision or z-score calculation exist.

### F. Page 1 sections documented and deferred

These sections are **not** implemented in Stage 12. No clinical recording, treatment protocol,
dosage, schedule or rule was created for them.

**History**: Diarrhoea yes/no; # Stools/day 1-3 / 4-5 / >5; Vomiting yes/no; Passing urine
yes/no; Cough yes/no; "If bilateral pitting oedema, how long swollen?"; Appetite good / poor /
none; Breastfeeding status (children 6 to 23 months) yes/no; Additional information.

**Physical examination**: Respir. rate (# min) <30 / 30-39 / 40-49 / 50+; Chest indrawing
yes/no; Temperature °C; Conjunctiva normal/pale; Eyes normal / sunken / discharge; Ears normal /
discharge; Dehydration none / moderate / severe; Mouth normal / sores / candida; Enlarged lymph
nodes none / neck / axilla / groin; Hands & feet normal/cold; Skin changes none / scabies /
peeling / ulcers / abscesses; Disability yes/no; Additional information.

**Routine medications**: Admission: Amoxicillin (drug, date, dosage); Malaria treatment; Measles
immunisation No/Yes and date; Fully immunised No/Yes; 2nd visit: Mebendazole/Albendazole yes/no,
date. **Other medication**: Drug, Date, Dosage (two column groups).

**Transfer-in and Transfer-out during treatment for SAM**: Transfer In: Location, Date, Reg No of
other Facility. Transfer Out: Reason, Location, Date, Reg No.

**Home visit**: Date; Reason for home visit; Date of home visit; Findings.

## Page 2: OTP follow-up (deferred to a later stage)

Nothing on page 2 is implemented in Stage 12. It is recorded here as evidence for a future OTP
follow-up stage.

| Section | Source labels |
|---|---|
| Header | NAME; Registration No. |
| Schedule | Week: ADM (=0), 1 to 16; Date per column |
| Anthropometry | Bilateral Pitting Oedema (+ ++ +++); MUAC (cm); Weight (kg), with an unexplained `*` printed under weeks 3 and 5; Height/length (cm); Weight for Height/length |
| History | Diarrhoea (# days); Vomiting (# days); Fever (# days); Cough (# days) |
| Physical examination | Temperature (°C); Respiratory rate (# /min); Dehydrated (Y/N); Anaemia / palmar pallor; Skin infection (Y/N) |
| Appetite test / feeding | RUTF test (Passed/Failed) |
| Action / follow up | ACTION NEEDED (Y/N); Other medication (see [page 1 Other Medication]) |
| Visit | Name of examiner; VISIT OUTCOME |

Visit-outcome legend, verbatim meanings:

| Code | Meaning on the form |
|---|---|
| OK | Continue |
| A | Absent |
| DF | Defaulter (Absent for 2 consecutive visits and confirmed by a home visit) |
| T | Transfer |
| RR | Refused referral |
| C | Cured |
| NR | Non-responder |
| HV | Home visit |
| D | Died |

Interpretation limits for a future stage:

- The 16 week columns are the **paper layout**. They do not establish a 16-week maximum stay or a
  mandatory weekly attendance rule.
- The DF definition is source evidence. It does **not** authorise an automatic defaulting engine.
- The meaning of the `*` marks under weeks 3 and 5 of the weight row is not stated.
- Page 2's outcomes overlap page 1 and the SFP exit categories but are not the same set. They need
  their own programme validation.

## Questions for programme stakeholders

1. How OTP registration numbers are generated and whether they are unique (national, per
   facility, per programme), reusable, or changed on readmission.
2. Whether Region / Woreda / Kebele describe the patient's residence, and their Nigerian
   equivalents (State / LGA / Ward / community), if any.
3. Whether "Admission (circle)" allows one option in total or one case type plus one route.
4. Confirm the clipped label reads "Re-Admission (relapse)", and how it relates to the "Relapse"
   admission type.
5. Whether "Name:" under "Referred by" applies only to community volunteers.
6. Whether an "absent" oedema value is required.
7. Which WFH representation the Nigerian OTP card uses (z-score, % of median, category).
8. Which admission fields are mandatory.
9. How to record Mother's Name (a caregiver relationship type) and what "Reg. No." beside it means.
10. Whether this card matches current Nigerian OTP forms and programme policy.
