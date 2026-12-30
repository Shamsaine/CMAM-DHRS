# Nigerian OTP card (FMoH 2010, Annex 6) and routine medicines (Annex 7) - source-to-system mapping

Stage 14, updated in Stage 15 (decision D6 and the exit mapping). Form version code:
`ng_fmoh_2010_annex6_otp_card`, the only form version since D6.

## Source

- **Document:** `docs/source_forms/NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf`,
  Federal Ministry of Health, *National Operational Guidelines for Community Management of Acute
  Malnutrition (CMAM)*, 2010. SHA-256
  `298907cfcc273cebbe537c14b358fd320762b65af6922d3214c9bd62e5494ab0`.
- **Annex 6, OTP card:**
  - Page 1: "Admission details" (PDF page 72, printed page 81 of 87).
  - Page 2: "Follow up" (PDF page 73, printed page 82).
- **Annex 7:** "Summary of OTP routine medicines" (PDF page 74, printed page 83).
- **Extraction:** `pdftotext -enc UTF-8 -layout`. The default Latin-1 extraction loses ≥, ½ and ¾,
  so UTF-8 must be used. Columns of Annex 6 and Annex 7 interleave in the text layer (see
  "Ambiguities").

Classifications: **EXISTING** (stored with the same meaning), **REMAP** (stored, but name, unit or
value list changes), **NEW** (added in Stage 14), **IDENTITY** (Patient/Caregiver, linked, not
duplicated), **DERIVED-LATER** (recorded as written, derivation deferred), **POLICY** (needs a
stakeholder decision before it becomes validation or behaviour).

All reference sets below are system-controlled, seeded with deterministic UUIDv5 identifiers and
marked provisional. Labels keep the card's wording.

## Page 1 - Admission details

| Nigerian card label | Card section | Existing system field | Stage 14 representation | Classification | Notes / ambiguity |
|---|---|---|---|---|---|
| Child's Name | Header | `Patient` names | Linked through `OtpAdmission → ComponentEnrollment → CmamEpisode → Patient` | IDENTITY | Not duplicated |
| REG. No ( / / ) | Header | `otp_admissions.otp_registration_number` | Same column (text ≤ 100) | EXISTING | Ch 7 (p.65) formula: LGA code / facility code / year / OTP code / serial (0-9999), relapse suffix "-2". Recorded as written; no generation or format validation (POLICY) |
| Physical address / Mobile No. | Header | `Caregiver.phone_number` only | Mobile: linked Caregiver phone. Address: **gap**, nothing stored | IDENTITY | No address field exists on Patient or Caregiver. Listed as a gap, not added to OTP |
| Caregiver's Name | Header | `Caregiver` names via `PatientCaregiver` | Linked | IDENTITY | Not duplicated |
| Age (months) | Header | `age_months` | Same | EXISTING | Recorded as written, not derived |
| Sex M / F | Header | `Patient.sex` | Linked | IDENTITY | |
| Date of Admission | Header | `ComponentEnrollment.enrolled_on` | Same | EXISTING | |
| Referral / Admission from: Community, Self-Referral, From other centre, From inpatient | Header | `referral_source_id` (Ethiopian set) | Same column; **Nigerian set `ng_otp_referral_source`**: `community`, `self_referral`, `from_other_centre`, `from_inpatient` | REMAP | Only the Nigerian list is valid (the earlier list was removed with D6, Stage 15) |
| Walking distance to home (hrs) | Header | `distance_to_home_hours` | Same | EXISTING | |
| Weight (kg) | Admission anthropometry | `weight_kg` | Same | EXISTING | |
| Height (cm) | Admission anthropometry | `height_length_cm` | Same | EXISTING | |
| MUAC (cm) | Admission anthropometry | `muac_cm` NUMERIC | **`muac_mm` INTEGER** (canonical, MO decision 2026-12-14) | REMAP | Breaking API change; card cm × 10 |
| Admission Criteria: Oedema | Admission criteria | `admission_criterion_oedema` | Same | EXISTING | Grade recorded in `bilateral_pitting_oedema_code`, Nigerian set `ng_otp_oedema_grade` (+, ++, +++; Box 3.1, p.31; Stage 18 adds `no_oedema` "No oedema", not printed on the card, P38). Ticked with "No oedema" is accepted; the warnings show it as a record check (`CRITERION_TICK_DIFFERS`) |
| Admission Criteria: MUAC < 11.5 cm | Admission criteria | `admission_criterion_muac` | Same flag; Nigerian label documented | EXISTING | Not validated against the measurement (Stage 14 restriction) |
| Admission Criteria: WFH < -3 ZS | Admission criteria | `admission_criterion_wfh` | Same flag | EXISTING | Not validated or filled. Stage 18: compared with the Annex 14 band on read (`CRITERION_TICK_DIFFERS`, advisory) |
| Readmission / Relapse / Defaulter (tick boxes) | Admission criteria row | `readmission_relapse` (Ethiopian Y/N, removed with D6) | **NEW** `card_readmission`, `card_relapse`, `card_defaulter` (nullable booleans, as ticked) | NEW + POLICY | Meaning of "Readmission" is not defined by the guideline. Not derived from or into the entry category. Record-only in Stage 15 (P5); the readmission link is `previous_otp_admission_id` (see "Exit and readmission") |
| (Table 4.2 entry type: New / Old with sub-type) | Not on the card; Table 4.2 (p.36) | none | **NEW** `entry_category_code` (`ng_otp_entry_category`: `new_case`, `old_case`) and `entry_subtype_code` (`ng_otp_entry_subtype`: `new_admission`, `relapse` → new; `from_stabilisation_care`, `transfer_from_other_otp`, `returned_defaulter` → old) | NEW | Table 4.2 makes the sub-type → category rule explicit, so a mismatched pair is rejected (400 `OTP_ENTRY_CATEGORY_MISMATCH`). Neither is derived from the other or from the card ticks |
| WFH (ZS) | Admission criteria | `wfh_as_recorded` text | **NEW** `wfh_value` NUMERIC(7,3) + `wfh_reference_standard` (`who_z_score` / `nchs_percent_median`, SFP pattern); `wfh_as_recorded` removed with D6 (Stage 15) | NEW | No z-score calculation (P32). Stage 18: the band from the Annex 14 table is shown on read; a recorded WHO z-score in another band gives `WFH_DIFFERS` (advisory). Never filled |
| History: Diarrhoea Yes/No | History | none | `otp_admission_assessments.diarrhoea` bool | NEW | |
| Stools/Day 1-3, 4-5, >5 | History | none | `stools_per_day_code` (`ng_otp_stools_per_day`: `one_to_three`, `four_to_five`, `more_than_five`) | NEW | |
| Vomiting Yes/No | History | none | `vomiting` bool | NEW | |
| Passing Urine Yes/No | History | none | `passing_urine` bool | NEW | |
| Cough Yes/No | History | none | `cough` bool | NEW | |
| If oedema, how long swollen? | History | none | `oedema_duration_as_recorded` text ≤ 100 | NEW | No unit printed: stored as written |
| Appetite Good / Poor / None | History | none | `appetite_code` (`ng_otp_appetite`: `good`, `poor`, `none`) | NEW | |
| Breastfeeding Yes/No | History | none | `breastfeeding` bool | NEW | |
| Reported Problems | History | none | `reported_problems` text ≤ 1000 | NEW | |
| Respiration Rate (# min) with bands 6-12m <50 / >50, 12-59m <40 / >40 | Physical examination | none | `respiration_rate_per_min` integer (count) **and** `respiration_rate_band_code` (`ng_otp_respiration_rate_band`: `age_6_12m_below_50`, `age_6_12m_above_50`, `age_12_59m_below_40`, `age_12_59m_above_40`) | NEW + POLICY | The card prints both a count field and band boxes. A count of exactly 50 or 40 falls in neither printed band. No band is derived from the count. Stage 18: `RESPIRATION_BAND_DIFFERS` (advisory) when the ticked band disagrees with the count; 50 or 40 gives nothing (O14) |
| Chest Indrawing Yes/No | Physical examination | none | `chest_indrawing` bool | NEW | |
| Temperature (°C) | Physical examination | none | `temperature_c` NUMERIC(4,1) | NEW | |
| Conjunctivae/Palmar Coloration Normal / Pale | Physical examination | none | `conjunctivae_palmar_coloration_code` (`normal`, `pale`) | NEW | |
| Eyes Normal / Sunken / Discharge | Physical examination | none | `eyes_code` (`normal`, `sunken`, `discharge`) | NEW + POLICY | Single choice; whether more than one may be ticked is not stated |
| Thirsty Yes/No | Physical examination | none | `thirsty` bool | NEW | |
| Dehydration None / Moderate / Severe | Physical examination | none | `dehydration_code` | NEW | |
| State of Consciousness Normal / Agitated / Irritable / Apathetic / Passive | Physical examination | none | `consciousness_code` (`normal`, `agitated`, `irritable`, `apathetic_passive`) | NEW | "Apathetic / Passive" is one box |
| Extremities Normal / Cold | Physical examination | none | `extremities_code` | NEW | |
| Ears Normal / Discharge | Physical examination | none | `ears_code` | NEW | |
| Mouth Normal / Sores / Candida | Physical examination | none | `mouth_code` | NEW + POLICY | Single choice (as Eyes) |
| Lymph Nodes None / Neck / Axilla / Groin | Physical examination | none | `lymph_nodes_code` | NEW + POLICY | Single choice; multi-site recording unresolved |
| Disability Yes/No | Physical examination | none | `disability` bool | NEW | |
| Skin Changes None / Scabies / Peeling / Ulcers / Abscesses | Physical examination | none | `skin_changes_code` (`none`, `scabies`, `peeling`, `ulcers_abscesses`) | NEW + POLICY | Single choice |
| Paracheck +ve / -ve | Physical examination | none | `paracheck_code` (`positive`, `negative`) | NEW | |
| Admission: Antibiotic - Date - Dosage (& type) | Routine medication | none | `otp_treatment_records` row: `medication_code` `amoxicillin` or `other_antibiotic`, `timing_code` `admission`, `given_on`, `dosage_as_recorded` | NEW | Recording only; no dose check |
| Antimalarial (ACT) - Date - Dosage | Routine medication | none | Treatment record `antimalarial_act` | NEW | |
| On discharge: Vitamin A - Date - Dosage | Routine medication | none | Treatment record `vitamin_a`, timing `discharge` (or `admission`) | NEW | Vitamin A for oedema cases is **not** blocked. Stage 18: `VITAMIN_A_WITH_OEDEMA` (information) quotes Annex 7 and the p.39 exceptions |
| 2nd visit: Albendazole/mebendazole - Date - Dosage | Routine medication | none | Treatment record `albendazole` or `mebendazole`, timing `second_visit`, optional visit link | NEW | Not scheduled |
| Immunization: Measles Yes/No | Immunisation | none | `otp_admission_assessments.measles_given` bool; a dated vaccination may also be a `measles_vaccination` treatment record | NEW | |
| Fully Immunised Yes/No | Immunisation | none | `fully_immunised` bool | NEW | |
| HIV Test - Date - +ve/-ve | Other treatment | none | `hiv_test_date`, `hiv_test_result_code` (`ng_otp_hiv_test_result`: `positive`, `negative`) on the assessment | NEW, sensitive | Gated by `otp.hiv_status.read`; never audited or logged |
| ART Yes/No | Other treatment | none | `on_art` bool (assessment, HIV-gated); dated ART may be an `art` treatment record (HIV-gated) | NEW, sensitive | ART implies HIV status, so it is gated |
| TB therapy Yes/No | Other treatment | none | `on_tb_therapy` bool; dated record `tb_therapy` | NEW | |
| Cotrimoxazole prophylaxis Yes/No | Other treatment | none | `on_cotrimoxazole_prophylaxis` bool (HIV-gated); record `cotrimoxazole_prophylaxis` (HIV-gated) | NEW, sensitive | Prophylaxis can imply HIV status, so it is gated |
| Other Drugs - Date - Dosage | Other treatment | none | Treatment record `other` + required `drug_name` | NEW | |

## Page 2 - Follow up

One `otp_follow_up_visits` row per recorded column. The visit inherits its admission's form
version.

| Nigerian card label | Existing system field | Stage 14 representation | Classification | Notes / ambiguity |
|---|---|---|---|---|
| Name / REG. No. | Admission | Linked | IDENTITY | |
| Visits (1) ADM, 2 ... 12 | `week_number` (Ethiopian "Week") | **NEW** `visit_number` integer ≥ 1, optional, unbounded, not unique; `week_number` removed with D6 | NEW + POLICY | The Nigerian card numbers visits, not weeks. ADM = visit 1. Twelve printed columns are a paper layout, not a limit |
| Date | `visit_date` | Same, required | EXISTING | |
| Weight (kg) | `weight_kg` | Same | EXISTING | The card's "*" footnote ("if below admission weight arrange home visit or refer to inpatient care"), printed at visits 3 and 5: Stage 18 `BELOW_ADMISSION_WEIGHT` (home_visit, advisory) from visit 3 onward (O57) |
| Weight loss (Y/N) | none | `weight_loss` bool, as written | DERIVED-LATER | Not computed or filled (O4). Stage 18: `WEIGHT_TICK_DIFFERS` (record check) when the tick disagrees with the weights (P46) |
| No change in weight (Y/N) | none | `no_weight_change` bool, as written | DERIVED-LATER | Not filled. The "**" footnote ("if the weight does not change by the 4 th visit, arrange home visit or refer to inpatient care"), printed at visit 4: Stage 18 `STATIC_WEIGHT_REFER` (`otp.refer_sc.static_weight_visits` = 4, ADM = visit 1). `WEIGHT_TICK_DIFFERS` compares the tick with the weights |
| Height (cm) | `height_length_cm` | Same | EXISTING | Table 4.12: monthly |
| WFH ZS | `wfh_as_recorded` | **NEW** `wfh_value` + `wfh_reference_standard` (SFP pattern); `wfh_as_recorded` removed with D6 | NEW | No calculation; never filled. Stage 18: `WFH_DIFFERS` (record check) against the Annex 14 band, using the visit's height or the latest earlier height (the card shades Height at visits 2–5, 8–10 and 12) |
| MUAC (cm) | `muac_cm` | **`muac_mm`** integer | REMAP | Breaking |
| Oedema (+ ++ +++) | `bilateral_pitting_oedema_id` | Same column; set `ng_otp_oedema_grade` on Nigerian records | REMAP | Blank = not recorded. Stage 18 adds `no_oedema` "No oedema" (2010 Fig 3.2 wording) to the set; it is **not printed on the card** (P38, O16). Existing rows are unchanged |
| Diarrhoea / Vomiting / Fever / Cough (# days) | `*_days` | Same | EXISTING | |
| RUTF Test Good / Poor / Refused | `rutf_test_id` (Passed/Failed) | Same column; set `ng_otp_rutf_test`: `good`, `poor`, `refused` | REMAP | Passed/Failed removed with D6 |
| Temperature (°C) | `temperature_c` | Same | EXISTING | |
| Respiratory Rate (# / min) | `respiratory_rate_per_min` | Same | EXISTING | |
| Dehydrated (Y/N) | `dehydrated` | Same | EXISTING | |
| Palmar Pallor / Anaemia (Y/N) | `anaemia_palmar_pallor_as_recorded` text | **NEW** `palmar_pallor_anaemia` bool; verbatim text column removed with D6 | NEW | The Nigerian card prints Y/N |
| Superficial Infection (Y/N) | `skin_infection` (Ethiopian "Skin infection") | **NEW** `superficial_infection` bool; `skin_infection` removed with D6 | NEW | Different label, so not reused |
| Action / Medication Required (Y/N) (write details) | `action_needed`, `other_medication` | **NEW** `action_medication_required` bool + `action_medication_details` text ≤ 500; the earlier columns removed with D6 | NEW | |
| RUTF (# sachets/units) | none | **NEW** `rutf_sachets_dispensed` integer ≥ 0 | NEW | No stock deduction; no comparison with Table 4.9 |
| OUTCOME | `visit_outcome_id` (Ethiopian legend) | Same column; set `ng_otp_visit_outcome` (below) | REMAP | Blank = continues in treatment. No outcome has any lifecycle effect; an exit is recorded only through the Stage 15 exit record (a differing final-visit outcome produces a hint, never a block) |
| Initials of Examiner | `examiner_name` | Same column holds the initials as written | EXISTING | The audit actor is the recording user |
| Community Health Worker: (footer) | none | **NEW** admission-level `community_health_worker_name` text ≤ 200 | NEW + POLICY | No volunteer or CHW record exists in the system; free text until one is approved |

### Outcome legend

The legend is printed under the follow-up grid. Codes are stable and the card letters are kept as
labels:

| Code | Label | Card text |
|---|---|---|
| `absent` | A = Absent | A= absent |
| `defaulter` | D = Defaulter | D= defaulter (3 consecutive absences) |
| `transferred_to_inpatient` | T = Transfer to inpatient | T= transfer to inpatient |
| `refused_inpatient_care` | R = Refused inpatient care | R = Refused inpatient care |
| `died` | X = Died | X= died |
| `recovered` | R = Recovered | R= Recovered |
| `non_recovered` | NR = Non-recovered | NR= non-recovered |

**Ambiguity:** the card uses the letter **R** for two outcomes. The system stores two distinct
codes (`refused_inpatient_care`, `recovered`), so a stored record is never ambiguous. A paper "R"
cannot be transcribed without knowing which was meant; that is a data-entry decision for the
health worker.

**Stage 17, absences and defaulters.** "A" is recorded by staff, through the visit endpoint or
`POST /api/v1/otp/admissions/{id}/absences`, which writes a visit with outcome `absent` (one per
date). "D" (`defaulter`, "3 consecutive absences") is a visit outcome recorded by staff; it counts
as an absence in the attendance facts and does **not** create a defaulter exit, which staff record
separately (decision register P21, P22). Nothing records "A" or "D" for a missed session. The two
weight footnotes, "* if below admission weight arrange home visit or refer to inpatient care" and
"** if the weight does not change by the 4 th visit, arrange home visit or refer to inpatient
care", are advisory and not evaluated (Stage 18); staff may request a home visit at any time. The
card prints "**" both for the second footnote and before the outcome legend. Follow-up mapping:
[`NG-Follow-Up-Home-Visit-mapping.md`](NG-Follow-Up-Home-Visit-mapping.md).

## Annex 7 - Summary of OTP routine medicines

| Annex 7 row | Readable content | Stage 14 representation | Classification | Notes |
|---|---|---|---|---|
| Vitamin A | At admission; 6-11 months 100 000 IU (blue capsule); ≥12-59 months 200 000 IU (red capsule); single dose; do not give to children with oedema; not if received in the last 1 month | Treatment code `vitamin_a`; rule value `otp.routine_medicines.schedule` | NEW (recording) + rule data | Not enforced |
| Amoxicillin | At admission. Frequency **conflicts**: Annex 7 "3 times per day for 7 days or 2 times per day for 5 days"; Table 4.5 (p.39) "three times daily for 5 days"; text (p.38) "5 days (2 times per day)" | Treatment code `amoxicillin` | NEW + POLICY | Dose not seeded |
| Anti malarial | Test at admission if malarial area; ACT per national malaria protocol; treat only if test positive | `antimalarial_act` | NEW | |
| Deworming: Albendazole | Single dose at second visit; < 12 months do not give; 12-24 months 200 mg; ≥ 24 months 400 mg | `albendazole`, timing `second_visit` | NEW | Table 4.8 (p.40) agrees |
| Mebendazole (footnote) | ≥ 12 months 500 mg | `mebendazole` | NEW | |
| Immunisations: Measles | At admission, ≥ 9 months, per national calendar | `measles_vaccination`; assessment `measles_given` | NEW | |
| Immunisations (other) | Per national EPI protocol; update calendar during treatment | `fully_immunised`; `other` records | NEW | |

## Removed card (D6)

Stage 14 kept the Ethiopian OTP card as a frozen legacy form version, with its own fields and
value lists. On 2026-12-20 the MO decided (decision register D6) to remove it completely, because
the system is built only for Nigeria and no deployed record used it. Stage 15 dropped its columns
(admission: referrer name, admission type, admission route, re-admission Y/N, additional
information, other admission criterion, verbatim WFH; visit: week, verbatim anaemia/pallor, skin
infection, action needed, other medication, verbatim WFH), its six value lists and its mapping
documents (last present in commit `8fe71f6`, see `README.md`). Nothing in this mapping is derived
from that card.

## Validation by form version

- **The mechanism stays, with one value.** `form_version` is stored on every admission and shown
  in responses (child records show their admission's version). On create it is optional and
  defaults to `ng_fmoh_2010_annex6_otp_card`; any other value is 400 `OTP_FORM_VERSION_INVALID`.
  A revised Nigerian card or a future card can add a version later.
- **Value lists** are the Nigerian sets above. Any other code is 400
  `OTP_REFERENCE_VALUE_INVALID`.
- **Unknown fields**, including the removed card's field names, are 422 (strict request models).
  Stage 14's `OTP_FORM_VERSION_RETIRED`, `OTP_FORM_VERSION_UNSUPPORTED` and
  `OTP_FIELD_NOT_ON_FORM_VERSION` no longer exist.

## Exit and readmission (Stage 15)

### Discharge categories: Table 7.2 → `ng_otp_exit_category`

Source: 2010 guideline, Chapter 7, Table 7.2 "Discharge categories from OTP", p.66 [PDF 57]. The
labels below keep the table's wording. Staff choose the category; nothing derives it.

| Table 7.2 category | Table 7.2 definition | Code | Label |
|---|---|---|---|
| Recovered | Meet the discharge criteria | `recovered` | Recovered |
| Defaulter | Absent during three consecutive visits (declared DEFAULTER at third absence) | `defaulter` | Defaulter |
| Death | Died during treatment in OTP or during transit to SC | `died` | Death |
| Non recovered | Did not meet the discharge recovered criteria after four months in treatment | `non_recovered` | Non recovered |

Transfers are not discharges. Below Table 7.2 the guideline says "Transfers between services have
not been discharged from therapeutic care" (referred to inpatient; transfer to another outpatient
unit), and Figure 7.1 (p.66) separates referrals from discharges. The refusal-of-transfer note
says "The child will continue in treatment in OTP." So the visit outcomes
`transferred_to_inpatient` and `refused_inpatient_care` are not exit categories (400
`OTP_EXIT_CATEGORY_INVALID`).

Figure 7.1 labels the same discharges "Cured, Died, Default, Non recovered". The system keeps the
Table 7.2 wording, which is the defining table; the difference is recorded in the decision
register (P7).

### Other sources checked

| Source | What it shows | Use in Stage 15 |
|---|---|---|
| Annex 5, OTP register (p.80) | Columns "Discharge Date" and "Discharge Outcome^" | `exit_date` and `exit_category_code`. The "^" legend did not extract from the PDF text layer, so its codes are not used (decision register, extraction item) |
| Annex 8, tally sheet (p.84) | Recovered, Death, Defaulter, Non-Recovered, To Outpatient/Inpatient care | Agrees with Table 7.2; transfers are a separate column, not a discharge |
| Annex 9, monthly report (p.85) | E1 recovered, E2 death, E3 defaulter, E4 non-recovered; F transfer to inpatient/outpatient care | Agrees with Table 7.2. Reporting itself is Stage 16 |
| Chapter 7 monthly reporting (p.67) | Causes of death and reasons for defaulting are reported | `cause_of_death_as_recorded` (died only) and `default_reason_as_recorded` (defaulter only), free text ≤ 500, as recorded |
| Discharge procedures (p.49) | RUTF ration on discharge; referral slip to SFP; recovered children may be referred to SFP | `discharge_rutf_sachets` (integer ≥ 0, no comparison) and `referred_to_sfp` (as recorded; nothing is created in SFP) |
| 2016 inpatient guideline, Table 15 (p.81) | Inpatient exit categories (cured, defaulter confirmed/unconfirmed, medical referral) | Awareness only, for Stage 16 reporting. Not an OTP list |

### Exit record fields

| Field | Meaning | Rule |
|---|---|---|
| `exit_category_code` | Table 7.2 category, chosen by staff | Required; one of the four codes |
| `exit_date` | Discharge date (Annex 5) | Required; not before the admission date or the latest visit; not in the future; not after the Patient's next OTP admission |
| `final_visit_id` | The last follow-up visit, if staff link one | Optional; a visit of the same admission. A differing visit outcome gives the hint `FINAL_VISIT_OUTCOME_DIFFERS`; the exit is still saved |
| `discharge_rutf_sachets` | RUTF given on discharge | Optional integer ≥ 0 |
| `referred_to_sfp` | Referral slip to SFP given | Optional boolean, record-only |
| `cause_of_death_as_recorded` | Cause of death as written | Only with `died` |
| `default_reason_as_recorded` | Reason for defaulting as written | Only with `defaulter` |

### Readmission (Table 4.2, p.36-37)

- `entry_category_code` / `entry_subtype_code` keep their Stage 14 meaning.
- `previous_otp_admission_id` links a readmission to the Patient's earlier OTP admission. It must
  have an exit on or before the new admission date. A `relapse` link needs a `recovered` exit and a
  `returned_defaulter` link needs a `defaulter` exit (Table 4.2 definitions). Unlinked
  readmissions are allowed.
- The 2-month windows are not enforced; they are shown as read-only guidance
  (`GET /api/v1/otp/guidance/readmission`). The card ticks stay record-only (P5).
- Registration-number suffixes for relapse (p.65, "-2") are not generated (open item O12).

## Ambiguities (open, see `docs/decisions/clinical-decision-register.md`)

1. **Duplicate "R":** the outcome legend uses R for both refused inpatient care and recovered.
2. **"Readmission" tick:** its meaning is not defined beside Relapse and Defaulter.
3. **Respiration rate bands:** the counts 50 (6-12 m) and 40 (12-59 m) fall in neither printed
   band.
4. **Single or multiple choice:** Eyes, Mouth, Lymph nodes and Skin changes.
5. **"If oedema, how long swollen?":** no unit is printed.
6. **Oedema at follow-up:** no "absent" value is printed.
7. **Column extraction:** Annex 6 and Annex 7 columns interleave in the text layer. Values were
   accepted only where row/column attribution is unambiguous (see the amoxicillin conflict).
8. **Physical address:** the card asks for one; the system has no address field.
9. **Visit numbering:** visits are numbered ADM, 2-12 with no stated meaning beyond 12.
10. **Annex 5 "Discharge Outcome^":** the legend for "^" did not extract from the PDF text layer.
    Its codes are not guessed; Table 7.2 is used instead.
