# Nigerian OTP card (FMoH 2010, Annex 6) and routine medicines (Annex 7) - source-to-system mapping

Stage 14. Form version code: `ng_fmoh_2010_annex6_otp_card` (current).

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
| Referral / Admission from: Community, Self-Referral, From other centre, From inpatient | Header | `referral_source_id` (Ethiopian set) | Same column; **Nigerian set `ng_otp_referral_source`**: `community`, `self_referral`, `from_other_centre`, `from_inpatient` | REMAP | Validated per form version; Ethiopian values are not relabelled |
| Walking distance to home (hrs) | Header | `distance_to_home_hours` | Same | EXISTING | |
| Weight (kg) | Admission anthropometry | `weight_kg` | Same | EXISTING | |
| Height (cm) | Admission anthropometry | `height_length_cm` | Same | EXISTING | |
| MUAC (cm) | Admission anthropometry | `muac_cm` NUMERIC | **`muac_mm` INTEGER** (canonical, MO decision 2026-12-14) | REMAP | Breaking API change; card cm × 10 |
| Admission Criteria: Oedema | Admission criteria | `admission_criterion_oedema` | Same | EXISTING | Grade recorded in `bilateral_pitting_oedema_code`, Nigerian set `ng_otp_oedema_grade` (+, ++, +++; Box 3.1, p.31) |
| Admission Criteria: MUAC < 11.5 cm | Admission criteria | `admission_criterion_muac` | Same flag; Nigerian label documented | EXISTING | Not validated against the measurement (Stage 14 restriction) |
| Admission Criteria: WFH < -3 ZS | Admission criteria | `admission_criterion_wfh` | Same flag | EXISTING | Not validated |
| Readmission / Relapse / Defaulter (tick boxes) | Admission criteria row | `readmission_relapse` (Ethiopian Y/N) | **NEW** `card_readmission`, `card_relapse`, `card_defaulter` (nullable booleans, as ticked) | NEW + POLICY | Meaning of "Readmission" is not defined by the guideline. Not derived from or into the entry category |
| (Table 4.2 entry type: New / Old with sub-type) | Not on the card; Table 4.2 (p.36) | none | **NEW** `entry_category_code` (`ng_otp_entry_category`: `new_case`, `old_case`) and `entry_subtype_code` (`ng_otp_entry_subtype`: `new_admission`, `relapse` → new; `from_stabilisation_care`, `transfer_from_other_otp`, `returned_defaulter` → old) | NEW | Table 4.2 makes the sub-type → category rule explicit, so a mismatched pair is rejected (400 `OTP_ENTRY_CATEGORY_MISMATCH`). Neither is derived from the other or from the card ticks |
| WFH (ZS) | Admission criteria | `wfh_as_recorded` text | **NEW** `wfh_value` NUMERIC(7,3) + `wfh_reference_standard` (`who_z_score` / `nchs_percent_median`, SFP pattern); `wfh_as_recorded` kept for non-numeric entries | NEW | No z-score calculation (Stage 17) |
| History: Diarrhoea Yes/No | History | none | `otp_admission_assessments.diarrhoea` bool | NEW | |
| Stools/Day 1-3, 4-5, >5 | History | none | `stools_per_day_code` (`ng_otp_stools_per_day`: `one_to_three`, `four_to_five`, `more_than_five`) | NEW | |
| Vomiting Yes/No | History | none | `vomiting` bool | NEW | |
| Passing Urine Yes/No | History | none | `passing_urine` bool | NEW | |
| Cough Yes/No | History | none | `cough` bool | NEW | |
| If oedema, how long swollen? | History | none | `oedema_duration_as_recorded` text ≤ 100 | NEW | No unit printed: stored as written |
| Appetite Good / Poor / None | History | none | `appetite_code` (`ng_otp_appetite`: `good`, `poor`, `none`) | NEW | |
| Breastfeeding Yes/No | History | none | `breastfeeding` bool | NEW | |
| Reported Problems | History | none | `reported_problems` text ≤ 1000 | NEW | |
| Respiration Rate (# min) with bands 6-12m <50 / >50, 12-59m <40 / >40 | Physical examination | none | `respiration_rate_per_min` integer (count) **and** `respiration_rate_band_code` (`ng_otp_respiration_rate_band`: `age_6_12m_below_50`, `age_6_12m_above_50`, `age_12_59m_below_40`, `age_12_59m_above_40`) | NEW + POLICY | The card prints both a count field and band boxes. A count of exactly 50 or 40 falls in neither printed band. No band is derived from the count |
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
| On discharge: Vitamin A - Date - Dosage | Routine medication | none | Treatment record `vitamin_a`, timing `discharge` (or `admission`) | NEW | Vitamin A for oedema cases is **not** blocked (advisory, Stage 17) |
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
| Visits (1) ADM, 2 ... 12 | `week_number` (Ethiopian "Week") | **NEW** `visit_number` integer ≥ 1, optional, unbounded, not unique; `week_number` is legacy-only | NEW + POLICY | The Nigerian card numbers visits, not weeks. ADM = visit 1. Twelve printed columns are a paper layout, not a limit |
| Date | `visit_date` | Same, required | EXISTING | |
| Weight (kg) | `weight_kg` | Same | EXISTING | The card's "*" footnote (below admission weight: home visit or refer) is advisory, Stage 17 |
| Weight loss (Y/N) | none | `weight_loss` bool, as written | DERIVED-LATER | Not computed |
| No change in weight (Y/N) | none | `no_weight_change` bool, as written | DERIVED-LATER | The "**" footnote (no change by the 4th visit) is advisory, Stage 17 |
| Height (cm) | `height_length_cm` | Same | EXISTING | Table 4.12: monthly |
| WFH ZS | `wfh_as_recorded` | **NEW** `wfh_value` + `wfh_reference_standard` (SFP pattern); `wfh_as_recorded` kept | NEW | No calculation |
| MUAC (cm) | `muac_cm` | **`muac_mm`** integer | REMAP | Breaking |
| Oedema (+ ++ +++) | `bilateral_pitting_oedema_id` | Same column; set `ng_otp_oedema_grade` on Nigerian records | REMAP | Blank = not recorded; no "no oedema" value is printed (POLICY) |
| Diarrhoea / Vomiting / Fever / Cough (# days) | `*_days` | Same | EXISTING | |
| RUTF Test Good / Poor / Refused | `rutf_test_id` (Passed/Failed) | Same column; set `ng_otp_rutf_test`: `good`, `poor`, `refused` | REMAP | Passed/Failed valid for legacy records only |
| Temperature (°C) | `temperature_c` | Same | EXISTING | |
| Respiratory Rate (# / min) | `respiratory_rate_per_min` | Same | EXISTING | |
| Dehydrated (Y/N) | `dehydrated` | Same | EXISTING | |
| Palmar Pallor / Anaemia (Y/N) | `anaemia_palmar_pallor_as_recorded` text | **NEW** `palmar_pallor_anaemia` bool; verbatim text column legacy-only | NEW | The Nigerian card prints Y/N, unlike the Ethiopian card |
| Superficial Infection (Y/N) | `skin_infection` (Ethiopian "Skin infection") | **NEW** `superficial_infection` bool; `skin_infection` legacy-only | NEW | Different label, so not reused |
| Action / Medication Required (Y/N) (write details) | `action_needed`, `other_medication` | **NEW** `action_medication_required` bool + `action_medication_details` text ≤ 500; Ethiopian columns legacy-only | NEW | |
| RUTF (# sachets/units) | none | **NEW** `rutf_sachets_dispensed` integer ≥ 0 | NEW | No stock deduction; no comparison with Table 4.9 |
| OUTCOME | `visit_outcome_id` (Ethiopian legend) | Same column; set `ng_otp_visit_outcome` (below) | REMAP | Blank = continues in treatment. No outcome has any lifecycle effect |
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

## Ethiopian-card fields with no Nigerian equivalent

These fields come from the two legacy mappings (`OTP-Treatment-and-Follow-up-mapping.md`,
`OTP-Follow-up-Stage13-mapping.md`). Every column below is nullable and kept. It is readable and
correctable **only** on records whose form version is `et_otp_treatment_followup_card`. A
Nigerian-version request that sets one is rejected with 400 `OTP_FIELD_NOT_ON_FORM_VERSION`.

| Ethiopian field | System field | Decision |
|---|---|---|
| Referrer name | `referrer_name` | Kept as legacy |
| Admission type (New Case / Relapse / Returned Defaulter) | `admission_type_id` (`otp_admission_type`) | Kept as legacy. Nigerian records use entry category/sub-type and card ticks |
| Admission route (Routine/Community Health Days, Stabilisation Centre, SC refusal) | `admission_route_id` | Kept as legacy |
| Re-Admission (relapse) Y/N | `readmission_relapse` | Kept as legacy |
| Additional information | `additional_information` | Kept as legacy |
| Admission criterion "Other" | `admission_criterion_other` | Kept as legacy |
| Week (ADM = 0, 1-16) | `week_number` | Kept as legacy (Nigerian uses `visit_number`) |
| Anaemia / palmar pallor (verbatim) | `anaemia_palmar_pallor_as_recorded` | Kept as legacy |
| Skin infection Y/N | `skin_infection` | Kept as legacy |
| Action needed Y/N | `action_needed` | Kept as legacy |
| Other medication (free text) | `other_medication` | Kept as legacy |
| RUTF test Passed/Failed | `otp_rutf_test` values | Kept as legacy values |
| Ethiopian outcome legend (OK, A, DF, T, RR, C, NR, HV, D) | `otp_visit_outcome` values | Kept as legacy values |
| Ethiopian referral source (Community Volunteer, Other, Self-referred) | `otp_referral_source` values | Kept as legacy values |
| Region / Woreda / Kebele, Mother's name / Reg. No. | not stored (deferred in Stage 12) | Not applicable (Nigerian card has no such fields) |

## Validation by form version

- **Admission create** defaults to `ng_fmoh_2010_annex6_otp_card`. A request for the legacy
  version is refused (409 `OTP_FORM_VERSION_RETIRED`).
- **Value lists follow the admission's form version.** Child records (visits, assessment,
  treatments) inherit it. A Nigerian code on a legacy record, or a legacy code on a Nigerian
  record, is 400 `OTP_REFERENCE_VALUE_INVALID`. A stored Ethiopian value is never reinterpreted.
- **Legacy-only and Nigerian-only fields** are rejected on the other version (400
  `OTP_FIELD_NOT_ON_FORM_VERSION`).
- **Assessments and treatment records** exist only for Nigerian-version admissions (409
  `OTP_FORM_VERSION_UNSUPPORTED`). The legacy version is frozen.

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
