# Nigerian transfer forms: Annex 11 (2010) and Annex 17 (2016), mapped to the system

Stage 16. This file lists every printed field of the two transfer forms and says where the system
stores it, derives it, or does not store it, and why.

Sources, both in this folder:

- **Annex 11**, "Referral form", in *FMoH CMAM National Operational Guidelines 2010*, PDF p.80
  (footer "Page 89 of 87"). It has two blocks: OTP → SC and SC → OTP.
- **Annex 17**, "Internal transfer form during SAM treatment", in *FMoH National Guidelines for
  CMAM 2016*, PDF p.137 (printed p.127). The page is a raster image with no text layer.

Both pages were rendered to images and read visually, because their layout does not survive text
extraction. The Annex 17 scan is low resolution. Its reason labels below were read at the limit of
legibility (for example "Failure-to-Responses in OTP" and "IFP" for IPF appear as printed).

Records are stored in these places:

| Name used below | Table and columns |
|---|---|
| transfer row | `component_transfers` (one row per transfer or refusal) |
| reason rows | `component_transfer_reasons` (reason codes) |
| source admission | the OTP admission the child was sent from, reached through `component_transfers.source_enrollment_id`, or for an SC → OTP transfer through `parent_transfer_id` |
| slip | `GET /api/v1/transfers/{id}` (`TransferSlip`) |

The slip reads patient and admission data live from the source records. Nothing about the patient
is copied into the transfer row.

> **Warning: free text must never carry HIV status.** The slip leaves out every HIV-related
> treatment record (`HIV_MEDICATION_CODES`: ART, cotrimoxazole prophylaxis) for every caller, and it
> does not say that anything was left out. Treatment given, comments, transport and reason texts
> are shown to the receiving site as written. Staff must not write HIV information in them.
> Decision register P19.

## Annex 11, block 1: OTP → SC

| Printed field | Stored as / shown as | Notes |
|---|---|---|
| Name | Slip `child.first_name`, `middle_name`, `last_name` (live from the Patient) | Not copied |
| Age | Slip `child.date_of_birth` and `child.age_months_at_otp_admission` (from the source admission) | Not recalculated |
| Sex | Slip `child.sex` (Patient) | |
| Date of Admission | Slip `otp_admission_date` (the source enrollment's start date) | |
| Admission Data: Weight (kg), Height (cm) | Slip `otp_admission_data.weight_kg`, `height_length_cm` (source admission) | Read live, so later corrections show |
| Admission Data: Oedema + / ++ / +++ | Slip `otp_admission_data.oedema` (source admission, `ng_otp_oedema_grade`) | |
| Admission Data: MUAC (cm) | Slip `otp_admission_data.muac_mm` | Stored in whole mm (D3); the form prints cm |
| Admission Data: WHZ/WHM | Slip `otp_admission_data.wfh_value` and `wfh_reference_standard` | Same pair rule as OTP; not calculated |
| Facility | Slip `origin` (registered location name, or the name as written) | |
| REG. No | Slip `otp_registration_number` (live from the source admission) | Never copied or generated (P18) |
| Date of Transfer | transfer row `transfer_date` | Ends the OTP enrollment on this date (P9) |
| Criteria for Transfer: Anorexia, Acutely Ill, Oedema, No Weight Gain, Other | reason rows; set `ng_transfer_reason_to_inpatient` (codes `anorexia`, `acutely_ill`, `oedema`, `no_weight_gain`, `other`) | Labels as printed. At least one is required. More than one may be chosen (P17). "Other" requires `other_reason_as_recorded` |
| Other: (text) | transfer row `other_reason_as_recorded` | |
| Treatment given | transfer row `treatment_given_as_recorded` | 2010 Table 4.15 (p.47 [38]): "medicines provided and action already given". See the HIV warning |
| Comments | transfer row `comments_as_recorded` | |

The OTP → SC block prints no measurements for the day of transfer. The optional condition fields
come from Annex 17 (see below).

## Annex 11, block 2: SC → OTP

| Printed field | Stored as / shown as | Notes |
|---|---|---|
| Name, Age, Sex | Slip `child` (Patient, and the original OTP admission through the parent transfer) | |
| Date of Admission (at the SC) | Not stored | Inpatient care is not recorded until the inpatient stage (P15). The arrival date at the SC is the parent transfer's `outcome_date` |
| Type of Admission: Direct / From OTP | Not stored | Only "From OTP" can exist here, because a return needs an arrived OTP → SC parent transfer. Direct SC admissions are an open item (register O33) |
| Admission Data (Weight, Height, Oedema + ++ +++, MUAC (cm), WHZ score, Facility, REG No) | Slip `otp_admission_data` and `otp_registration_number`, from the original OTP admission through the parent | SC admission measurements are not stored (P15) |
| Date of Discharge (from the SC) | transfer row `transfer_date` of the SC → OTP transfer | Must not be before the parent's arrival date |
| Discharge Data: Weight, Height, MUAC, "WFZ score" | transfer row `weight_kg`, `height_length_cm`, `muac_mm`, `wfh_value` + `wfh_reference_standard` | Optional. "WFZ" is printed as written; it is treated as the weight-for-height value |
| Discharge Data: Oedema + / ++ | transfer row `oedema_id` (`ng_otp_oedema_grade`) | Only two grades are printed; the full set is allowed |
| Treatment given, Comments | transfer row `treatment_given_as_recorded`, `comments_as_recorded` | |
| (no reason list printed) | reason rows from Annex 17's "Reason for Transfer to OTP" (`ng_transfer_reason_to_outpatient`) | P17. At least one is required |

## Annex 17: internal transfer form (2016)

| Printed field | Stored as / shown as | Notes |
|---|---|---|
| SAM-Number | Slip `otp_registration_number` | 2016 7.5 (p.83 [93]): new SAM numbers are not given on transfer. Not copied or enforced (P18). Format differences: register O37 |
| Transfer FROM OTP / IPF, CODE, Facility Name, Reg No | `from_component_id` + `origin_location_id` or `origin_name_as_recorded`; Slip `origin` | No facility code is stored or shown |
| Transfer TO OTP / IFP (sic), CODE, Facility Name | `to_component_id` + `destination_location_id` or `destination_name_as_recorded`; Slip `destination` | A facility not in the system is written as named (P20) |
| Phone call Made Y/N | transfer row `receiving_facility_called` | |
| "If returning patient reg no in receiving facility" | Not stored on the transfer | The receiving OTP records its own number on the inbound admission (`otp_registration_number`). The response gives `registration_number_on_slip` so a client can prefill it; nothing is copied |
| Patient's Name, Family Name | Slip `child` | |
| Address, Phone No | **Not stored, not shown** | No address field exists (O20). Caregiver contact details are deliberately left off the slip (P11) |
| Name of the caretaker | **Not shown** | Caregiver details are deliberately left off the slip (P11) |
| Date of Transfer | transfer row `transfer_date` | |
| Sex M/F, Age (mo.) | Slip `child.sex`, `child.age_months_at_otp_admission` | |
| Time & condition of transport | transfer row `transport_as_recorded` | Free text |
| Follow-up table, row "Admission": Date, Weight, Height/Length, WHZ, MUAC, Oedema | Slip `otp_admission_date`, `otp_admission_data` | From the source OTP admission |
| Follow-up table, row "Minimum Weight": Date, Weight | Not stored | It would have to be derived from visit weights. The system derives no clinical values |
| Follow-up table, row "Day of Transfer": Date, Weight, Height/Length, WHZ, MUAC, Oedema, Result of Appetite Test | transfer row `weight_kg`, `height_length_cm`, `wfh_value` + `wfh_reference_standard`, `muac_mm`, `oedema_id`, `appetite_test_id` (`ng_otp_rutf_test`) | All optional |
| Diet table (F75, F100, F100 dilute, RUTF by phase, date at beginning) | Not stored | Inpatient feeding is out of scope (P15). RUTF is never deducted |
| Routine treatment: Amoxycillin, Mebendazole, Measles vac., other ×2, with dates | Slip `routine_medicines` (medicine, date, dosage as recorded), read live from the source admission's OTP treatment records | 2010 p.38 [29]: medicines already given must not be repeated. HIV-related records are never included |
| Other Specific treatment given / Date | transfer row `treatment_given_as_recorded` | |
| Reason for Transfer to IPF: Failure of appetite test, Complications (If Y ……), Oedema, Failure-to-Responses in OTP, SPECIFY | Not a separate list. Recorded with the Annex 11 criteria (`ng_transfer_reason_to_inpatient`) and `other_reason_as_recorded` | See the relation below |
| Reason for Transfer to OTP: Good appetite, No complications, Ready for recovery phase, Return to OTP, Other | reason rows; set `ng_transfer_reason_to_outpatient` (codes `good_appetite`, `no_complications`, `ready_for_recovery_phase`, `return_to_otp`, `other`) | Labels as printed; the form's Y/N boxes become "selected or not" |
| Any Specific treatment Given or other important items | transfer row `comments_as_recorded` | |
| Laboratory test results | Not stored | No laboratory model. Staff may write results in the comments; see the HIV warning |
| Name and function of the staff | `recorded_by_user_id` (the account) | The function is not stored separately |
| Date and signature | `created_at`, `recorded_by_user_id` | No electronic signature |
| Note: copies to patient, centre, file | Not modelled | Printing is out of scope |

## How the Annex 17 reasons for transfer to IPF relate to Annex 11

The two lists are **not merged**. Only the Annex 11 list is seeded for OTP → SC, because the 2010
guideline is the first source for outpatient care (D5).

| Annex 17 (2016) "Reason for Transfer to IPF" | Nearest Annex 11 (2010) criterion | How staff record it |
|---|---|---|
| Failure of appetite test | Anorexia | `anorexia`. The appetite test result itself can also go in `appetite_test_code` |
| Complications (If Y ……) | Acutely Ill | `acutely_ill`; details in `other_reason_as_recorded` with `other` if needed |
| Oedema | Oedema | `oedema` |
| Failure-to-Responses in OTP | No Weight Gain (partly) | `no_weight_gain`, or `other` with the text. 2010 p.47 [38] also requires transfer after 4 weeks without reaching discharge criteria |
| SPECIFY | Other | `other` + `other_reason_as_recorded` |

This table is an aid to recording, not an equivalence. No reason is derived from another, and
nothing checks reasons against Table 4.14.

## OTP → OTP

Neither form prints a reason list for a transfer to another OTP (Table 7.2, "Transfer to another
outpatient unit"). The reason is stored as free text in `other_reason_as_recorded`, which is
required, and coded reasons are refused (P17). The other fields are the same as OTP → SC.

## Refusal of transfer

2010 p.46 [37] (note below Table 4.14): the caregiver who declines referral is recorded as
REFUSAL-OF-TRANSFER with the referral date, and "the child will continue in treatment in OTP".

| Item | Stored as |
|---|---|
| Referral date | transfer row `transfer_date` |
| Status | `refused` (final; set only at creation) |
| Reasons, condition, texts | Same fields as a transfer. Reasons are optional for a refusal |
| Refusal reason as recorded | transfer row `refusal_reason_as_recorded` (only on refused rows) |
| Destination | Optional for a refusal |

A refusal has no effect on the enrollment, Episode, admission or visits. 2016 p.80–81 also
describes refusal of transfer from the SC to OTP. That direction needs the inpatient module and is
not recorded.
