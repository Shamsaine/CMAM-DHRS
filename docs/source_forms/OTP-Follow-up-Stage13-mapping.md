# OTP follow-up (page 2): Stage 13 source-to-system mapping

> **Legacy (Stage 14).** This mapping describes the Ethiopian card, now the frozen legacy form
> version `et_otp_treatment_followup_card`. It applies only to records captured before Stage 14.
> New OTP records use the Nigerian OTP card: see
> [NG-OTP-Card-Annex6-mapping.md](NG-OTP-Card-Annex6-mapping.md). OTP MUAC is now stored in whole
> millimetres (`muac_mm`), not `muac_cm`. The rest of this document is unchanged.

Source: [OTP-Treatment-and-Follow-up.pdf](OTP-Treatment-and-Follow-up.pdf), page 2, "FOLLOW UP: OTP"
(SHA-256 `9121404a35dfc01240da96c0db232af1528d64ccbefac6d2d0be35669c44e91d`, unchanged). Page 2
was inspected visually as a rendered image. The Stage 12 admission mapping is
[OTP-Treatment-and-Follow-up-mapping.md](OTP-Treatment-and-Follow-up-mapping.md) and is left
unchanged; this document adds the Stage 13 field decisions.

The card is field-mapping evidence, not approved current Nigerian programme policy.

Each row is classified as:

- **F (form)**: explicitly supported by the form.
- **T (technical)**: a representation choice needed to store the value, not stated on the form.
- **P (policy)**: a clinical or programme decision that needs stakeholder confirmation.

All observation fields are **optional**. The form does not establish requiredness (P). Only the
visit date is required, because a visit record needs a date to exist (T).

Model: `OtpFollowUpVisit`, table `otp_follow_up_visits`. Many visits belong to one
`OtpAdmission` (`otp_admission_id`, `ON DELETE RESTRICT`).

## Header

| Section | Source label | System representation | Status | Notes |
|---|---|---|---|---|
| Header | NAME | `Patient` names via admission, enrollment and Episode | Existing record | Not duplicated |
| Header | Registration No. | `OtpAdmission.otp_registration_number` | Existing record | Not duplicated |

## A. Schedule

| Source label | System field | Type / values | Class | Validation | Unresolved |
|---|---|---|---|---|---|
| Date (per column) | `visit_date` | date, **required** | F + T | Not before the OTP admission date (`ComponentEnrollment.enrolled_on`); not in the future (same as SFP Stages 9-11) | None |
| Week: ADM (=0), 1-16 | `week_number` | integer ≥ 0, optional | F (labels) + T (integer) | Non-negative only. **No upper limit, no uniqueness, not derived from dates, no spacing or sequence rule** | Whether the week marker is needed, and how it relates to dates (P) |

The 16 columns are the paper layout. They do **not** establish a 16-week maximum, a 16-visit
maximum, weekly cadence, a visit sequence or a defaulter timer. None is enforced.

### ADM (=0) column and the admission baseline

Stage 12 already stores the admission anthropometry (oedema, MUAC, weight, height/length, WFH) on
`OtpAdmission`. Page 2's ADM column also has History, Physical examination, RUTF test, Action,
Examiner and Outcome rows, which the admission record does not hold. Chosen approach (T):

- The admission baseline stays on `OtpAdmission`. Nothing is copied or moved.
- A user may record an optional visit with `week_number = 0`, dated on or after the admission
  date, to capture the ADM-column rows that the admission record lacks. Anthropometry may also be
  entered on that visit. It is **not** cross-checked against the admission values, so the two can
  differ if entered differently.
- No visit is created automatically on admission.

Whether week 0 should be a visit or part of the admission record is open (P).

## B. Anthropometry

| Source label | System field | Type / unit | Class | Validation | Unresolved |
|---|---|---|---|---|---|
| Bilateral Pitting Oedema (+ ++ +++) | `bilateral_pitting_oedema` (reference set `otp_bilateral_pitting_oedema`, reused from Stage 12) | `+`, `++`, `+++` | F | Active system value only | No "absent" value on the form; blank cannot tell "none" from "not recorded" (P) |
| MUAC (cm) | `muac_cm` | NUMERIC(5,2) cm | F unit, T precision | Finite, ≥ 0; **not** converted to mm | |
| Weight (kg) | `weight_kg` | NUMERIC(7,3) kg | F unit, T precision | Finite, ≥ 0 | The `*` printed under weeks 3 and 5 is unexplained (P) |
| Height/length (cm) | `height_length_cm` | NUMERIC(7,2) cm | F unit, T precision | Finite, ≥ 0 | |
| Weight for Height/length | `wfh_as_recorded` | text ≤ 50 | T | Non-blank if given; never calculated or converted | WFH representation (z-score, % of median, category) not stated (P). Same choice as Stage 12 |

Reusing the Stage 12 oedema set is justified: page 2 prints the same three grades under the same
label. No SAM/MAM classification, threshold, recovery or z-score logic exists.

## C. History

| Source label | System field | Type | Class | Validation |
|---|---|---|---|---|
| Diarrhoea (# days) | `diarrhoea_days` | integer | F | ≥ 0, no upper limit |
| Vomiting (# days) | `vomiting_days` | integer | F | ≥ 0 |
| Fever (# days) | `fever_days` | integer | F | ≥ 0 |
| Cough (# days) | `cough_days` | integer | F | ≥ 0 |

These are recorded counts, not diagnoses or severities. No alerts.

## D. Physical examination

| Source label | System field | Type / unit | Class | Validation | Unresolved |
|---|---|---|---|---|---|
| Temperature (°C) | `temperature_c` | NUMERIC(4,1) °C | F unit, T precision | Finite, ≥ 0 | |
| Respiratory rate (# /min) | `respiratory_rate_per_min` | integer | F | ≥ 0 | |
| Dehydrated (Y/N) | `dehydrated` | boolean | F | true/false or blank | |
| Anaemia / palmar pallor | `anaemia_palmar_pallor_as_recorded` | text ≤ 50 | T | Non-blank if given | **Unlike the neighbouring rows, this label has no "(Y/N)" or value list** on the form. It is stored as the text written, not as a boolean, so no meaning is invented. Whether it is Y/N or graded needs confirmation (P) |
| Skin infection (Y/N) | `skin_infection` | boolean | F | true/false or blank | |

## E. Appetite test / feeding

| Source label | System field | Values | Class | Notes |
|---|---|---|---|---|
| RUTF test (Passed/ Failed) | `rutf_test` (reference set `otp_rutf_test`) | `passed` "Passed", `failed` "Failed" | F | Recorded observation only. No admission or discharge, treatment, quantity, stock or alert effect |

## F. Action / follow up

| Source label | System field | Type | Class | Unresolved |
|---|---|---|---|---|
| ACTION NEEDED (Y/N) | `action_needed` | boolean | F | No action workflow exists |
| Other medication (see …) | `other_medication` | text ≤ 500 | F label, T type | The printed label is clipped after "(see", which most likely refers to page 1 "Other Medication". Stored as free text. No drug, dose, route or schedule fields and no medication workflow |

## G. Visit information

| Source label | System field | Type | Class | Unresolved |
|---|---|---|---|---|
| Name of examiner | `examiner_name` | text ≤ 200, optional | T | The examiner on paper may differ from the logged-in user who records it, so the written name is stored separately. The recording user is kept in the audit `actor_user_id` and not duplicated. Whether examiners must be system users is open (P) |
| VISIT OUTCOME | `visit_outcome` (reference set `otp_visit_outcome`) | see below | F | Separate from admission type, route and referral source |

Visit-outcome reference values. Labels keep the abbreviation and descriptions keep the exact
legend text:

| Code | Label | Source meaning (verbatim) |
|---|---|---|
| `ok_continue` | OK = Continue | Continue |
| `absent` | A = Absent | Absent |
| `defaulter` | DF = Defaulter | Defaulter (Absent for 2 consecutive visits and confirmed by a home visit) |
| `transfer` | T = Transfer | Transfer |
| `refused_referral` | RR = Refused referral | Refused referral |
| `cured` | C = Cured | Cured |
| `non_responder` | NR = Non-responder | Non-responder |
| `home_visit` | HV = Home visit | Home visit |
| `died` | D = Died | Died |

**No outcome has any automatic effect.** Recording any outcome, including DF, C, D, T or HV,
does not:

- close the OTP enrollment or the CMAM Episode;
- create an exit, discharge, transfer, referral or home visit;
- change the Patient record;
- start or end any other enrollment;
- raise an alert;
- determine recovery or defaulting;
- block later corrections.

The DF definition is source evidence only; there is no defaulter calculation.

## Stakeholder decisions for Stage 13

1. Confirm the outcome legend and that all nine values suit the current Nigerian programme.
2. Requiredness of follow-up fields, including whether an outcome is mandatory.
3. Week-zero representation: a visit, or part of the admission record.
4. An oedema-negative ("absent") value.
5. Anaemia / palmar pallor representation.
6. WFH representation.
7. Whether a week marker is needed and its convention.
8. Examiner identity: free-text name or a linked system user.
9. Medication recording requirements beyond free text.
10. Facility role permissions for `otp.visits.*`.
11. A future OTP exit/discharge lifecycle (how C, D, DF, T and NR are acted upon).
12. Meaning of the `*` marks under weeks 3 and 5 of the weight row.
