# Clinical rule sets

Stage 14 adds versioned, governed **clinical rule sets**: thresholds, ranges, tables and text taken
from a source guideline, each with its citation. They are **reference data only**. No admission,
visit, treatment, exit or report evaluates them, and no service outside
`backend/src/cmam_dhrs/modules/clinical_rules/` may import them, with one narrow, display-only
exception added in Stage 15 (below). A unit test (`tests/unit/test_clinical_rules_isolation.py`)
fails if anything else imports the module or names its tables. Applying rules is a later stage
(Stage 18; Stage 17 only shows the follow-up values as guidance).

## Display-only read (Stage 15)

`clinical_rules.display.get_values_for_display(db, component_code, rule_keys, *, on_date)`
returns plain frozen data objects (`DisplayRuleSet` with `rule_set_code`, `rule_set_status` and a
tuple of `DisplayRuleValue`: `rule_key`, `component_code`, `value_type`, `value`, `unit`,
`status`, `source_reference`, `notes`) for a fixed list of keys:

- **Which set:** the set in force for `on_date` (status `provisional` or `approved`, within its
  effective dates). If several are in force, an approved set wins over a provisional one, then
  the latest `effective_from`. If none is in force the result is empty, with a null code and
  status.
- **Which values:** values of the requested keys whose `component_code` is the requested
  component or null, returned in the requested key order.
- **What it never does:** it takes no patient and compares nothing. It writes nothing and no
  audit event.

Its **single permitted consumer** is `cmam_dhrs.modules.otp.guidance`, which serves
`GET /api/v1/otp/guidance/exit` (permission `otp.exits.read`),
`GET /api/v1/otp/guidance/readmission` (permission `otp.admissions.read`) and, from Stage 16,
`GET /api/v1/otp/guidance/transfer` (permission `transfers.read`) and, from Stage 17,
`GET /api/v1/otp/guidance/follow-up` (permission `otp.visits.read`). They return the values
verbatim with a fixed note that they are provisional guidance and were not applied to this child
(decision register P1). The isolation test allows exactly that module to import exactly that
function; any other import, or any reference to the rule tables or models outside
`clinical_rules`, still fails.

| Topic | Rule keys (in order) |
|---|---|
| `exit` | `otp.discharge.recovered_criteria`, `otp.discharge.muac_above_mm`, `otp.discharge.consecutive_visits`, `otp.discharge.rutf_sachets`, `otp.defaulter.consecutive_absences`, `otp.non_recovered.weeks` |
| `readmission` | `otp.relapse.window_months`, `otp.returned_defaulter.window_months` |
| `transfer` (Stage 16) | `otp.refer_sc.criteria`, `otp.refer_sc.no_progress_weeks`, `otp.missing_patient.transfer_days` |
| `follow-up` (Stage 17) | `otp.absence.home_visit_after_consecutive`, `otp.defaulter.consecutive_absences`, `otp.home_visit.criteria`, `otp.missing_patient.transfer_days`, `otp.returned_defaulter.window_months` |

Stage 16 transfers never evaluate these values. Table 4.14, the 4-week value and the 7-day value
are shown only as guidance. Nothing suggests or decides a transfer, and nothing marks a child
missing: staff record "not arrived", and the slip shows `days_since_transfer` as a plain number
(decision register P13). `modules/transfers` does not import `clinical_rules`.

Stage 17 absences, home visits and defaulter follow-up never evaluate these values either. The
follow-up list, the attendance facts and the defaulter list show plain counts and days; every
threshold in a filter is chosen by the caller, and nothing is compared with 2, 3, 7, 14 or 21 or
with the 2-month window (decision register P21). `modules/otp/attendance.py`,
`modules/otp/home_visits.py` and `modules/otp/defaulters.py` do not import `clinical_rules`; a
test checks that they contain none of those numbers.

Guidance is global data: holding the topic permission globally **or at any location** is enough.
This differs from the Stage 14 `clinical_rules.*` endpoints, which check the permission without
a location (only a global grant satisfies them), because OTP staff normally hold site-scoped
roles.

## Model

| Table | Purpose |
|---|---|
| `clinical_rule_sets` | One dated version of a family of rules: `code` (unique), `family_code`, `name`, `status`, `effective_from`, `effective_to` (open when null), `source_document` (title, publisher, edition), `source_path` (repository path of the source file), `notes`, `cloned_from_rule_set_id`, who created, approved and retired it, and when |
| `clinical_rule_values` | One value: `rule_key` (dotted, lower case, **unique within the set**), `component_code`, `population`, `value_type`, `value` (JSONB), `unit`, `status` (`provisional` or `approved`), `source_reference` (required), `notes`, approval time and user |

`component_code` is one of the existing ProgrammeComponent codes (`outpatient_care`,
`inpatient_care`, `supplementary_feeding`), or **null when the value applies to every
component**. This is how SFP and inpatient values plug in later without a schema change: a test
stores a `supplementary_feeding` value in a draft set. `population` (optional) narrows a value,
for example `children_6_59_months`; the 2010 seed leaves it null.

Naming deviations from the Stage 14 brief, kept on purpose:

- The brief's `value_status` is the column `status`, matching every other table.
- `family_code` is added to sets: it is the "code family" in which only one set may be in force.
- Sets also record `cloned_from_rule_set_id` and who retired them, for history.

### Value types

| `value_type` | JSON `value` | Example |
|---|---|---|
| `integer` | JSON integer | `3` |
| `decimal` | decimal string, no exponent | `"-2.5"` |
| `boolean` | `true` / `false` (no unit) | `true` |
| `text` | 1-4000 characters (no unit) | `"WHO Child Growth Standards (2006)"` |
| `duration` | non-negative integer; `unit` is `minutes`, `hours`, `days`, `weeks`, `months` or `years` | `12` + `weeks` |
| `comparison` | `{"operator": "<" / "<=" / ">" / ">=" / "=", "value": integer or decimal string}` | `{"operator": "<", "value": 115}` + `mm` |
| `range` | `{"min", "max", "min_inclusive", "max_inclusive"}`; a bound may be null, not both; min ≤ max | `{"min": 115, "max": 125, "min_inclusive": true, "max_inclusive": false}` |
| `table` | `{"columns": [distinct names], "rows": [[one scalar per column], ...]}` | Table 4.9 RUTF ration |

Decimals are strings so no precision is lost. Shapes are checked by
`clinical_rules.schemas.validate_rule_value` on create and on every edit.

## Governance

| Status | Set | Value |
|---|---|---|
| `draft` | Editable; not in force | Values are `provisional` until approved |
| `provisional` | In force pending sign-off; values editable | Editable |
| `approved` | In force; **immutable** | **Immutable** |
| `retired` | Not in force; kept for history | (set status governs) |

- **Create** (`clinical_rules.manage`): always a `draft` set, optionally cloning every value of
  another set; new and cloned values start `provisional`. Extra values may be supplied; a key already in the clone is
  refused (`CLINICAL_RULE_VALUE_DUPLICATE`) and should be changed with PATCH instead.
- **Edit a value** (`clinical_rules.manage`): only unapproved values of a draft or provisional set,
  with `expected_updated_at` (optimistic concurrency).
- **Approve a value** (`clinical_rules.approve`): draft or provisional set only.
- **Approve a set** (`clinical_rules.approve`): every value approved, at least one value, and no
  other **provisional or approved** set of the same family in force on overlapping dates
  (`CLINICAL_RULE_SET_OVERLAP`). The check runs under a per-family PostgreSQL advisory lock, so
  two concurrent approvals cannot both succeed. (A database exclusion constraint would need the
  `btree_gist` extension, which the project does not require.)
- **Retire** (`clinical_rules.approve`): any set that is not already retired. Nothing is ever
  deleted; there is no DELETE route.
- Rule sets are **global**: permissions are checked without a location, and only global roles
  grant them. All three permissions are granted to `system_administrator` only (decision register
  O7).

## API

All routes need authentication.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/clinical-rule-sets` | read | Paginated; filters `family_code`, `status` |
| `GET /api/v1/clinical-rule-sets/{id}` | read | With values; filters `component_code` (that component's values **plus** the all-component values) and `rule_key_prefix` (wildcards are literal) |
| `GET /api/v1/clinical-rule-sets/{id}/values/{rule_key}` | read | One value by its `rule_key` |
| `POST /api/v1/clinical-rule-sets` | manage | New draft; `source_document`, `source_path`, `clone_from_rule_set_id` and `values` optional; each value needs `source_reference` |
| `PATCH /api/v1/clinical-rule-sets/{id}/values/{rule_key}` | manage | `expected_updated_at` + any of `value_type`, `value`, `unit`, `component_code`, `population`, `source_reference`, `notes` |
| `POST /api/v1/clinical-rule-sets/{id}/values/{rule_key}/approve` | approve | `expected_updated_at` |
| `POST /api/v1/clinical-rule-sets/{id}/approve` | approve | `expected_updated_at` |
| `POST /api/v1/clinical-rule-sets/{id}/retire` | approve | `expected_updated_at` |

Error codes: `CLINICAL_RULE_SET_NOT_FOUND`, `CLINICAL_RULE_VALUE_NOT_FOUND` (404);
`CLINICAL_RULE_VALUE_INVALID` (400); `CLINICAL_RULE_SET_CODE_EXISTS`,
`CLINICAL_RULE_VALUE_DUPLICATE`, `CLINICAL_RULE_SET_IMMUTABLE`, `CLINICAL_RULE_VALUE_IMMUTABLE`,
`CLINICAL_RULE_VERSION_CONFLICT`, `CLINICAL_RULE_VALUE_ALREADY_APPROVED`,
`CLINICAL_RULE_SET_EMPTY`, `CLINICAL_RULE_SET_VALUES_UNAPPROVED`, `CLINICAL_RULE_SET_OVERLAP`,
`CLINICAL_RULE_SET_ALREADY_RETIRED` (409).

## Audit

Category `clinical_rules`. Events: `CLINICAL_RULES.SET_CREATED`, `.VALUE_UPDATED`,
`.VALUE_APPROVED`, `.SET_APPROVED`, `.SET_RETIRED`. Metadata holds identifiers, codes, statuses,
the value count and changed field names only: never a rule value or a note. Each event is written
in the same transaction as the change, so a failed audit write rolls the change back.

## Seed: `ng_fmoh_cmam_2010` (PROVISIONAL)

Family `ng_fmoh_cmam`, effective from 2010-08-01 (decision register O23), `source_path`
`docs/source_forms/NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf`. 53 values, every
one PROVISIONAL and checked against the PDF text. Each `source_reference` gives the table or
section, the printed page and the PDF page. The 38 keys listed in the Stage 14 brief are all
present; the other 15 are single-value parts of a table, or details from the same pages.
Seeded with deterministic identifiers (uuid5 of the set code and the rule key), repeat-safe and
conflict-refusing. Notes on each value record alternative readings; see the decision register
for the open questions (O1, O2, O17-O19, O22-O24, D2).

Where the PDF differs from the brief, the PDF wins:

- `otp.absence.home_visit_after_consecutive`: the brief says 2 visits; the text says
  "2 consecutive weeks". Seeded as 2 weeks (O18).
- `classification.mam.whz_range`: the brief says >= -3; Figure 3.2 prints "> -3 and < -2".
  Seeded as printed (O2).
- Reporting targets are printed as strict inequalities (> 75 %, < 10 %, < 15 %) and seeded as
  comparisons (O19).

| Rule key | Component | Type | Value | Unit | Source (2010 guideline) |
|---|---|---|---|---|---|
| `classification.sam.muac_below_mm` | all (null) | comparison | < 115 | mm | Table 3.1, p.31 [PDF 22]; Figure 3.2, p.32 [PDF 23] |
| `classification.mam.muac_range_mm` | all (null) | range | [115, 125) | mm | Table 3.1, p.31 [PDF 22]; Figure 3.2, p.32 [PDF 23] |
| `classification.normal.muac_above_mm` | all (null) | comparison | > 125 | mm | Table 3.1, p.31 [PDF 22]; Figure 3.2, p.32 [PDF 23] |
| `classification.sam.whz_below` | all (null) | comparison | < -3 | z_score | Figure 3.2, p.32 [PDF 23] |
| `classification.mam.whz_range` | all (null) | range | (-3, -2) | z_score | Figure 3.2, p.32 [PDF 23] |
| `classification.normal.whz_above` | all (null) | comparison | > -2 | z_score | Figure 3.2, p.32 [PDF 23] |
| `classification.sam.bilateral_oedema` | all (null) | boolean | true |  | Figure 3.2, p.32 [PDF 23] |
| `classification.wfh_reference_standard` | all (null) | text | "WHO Child Growth Standards (2006)" |  | Figure 3.2, p.32 [PDF 23]; Annex 14 |
| `classification.oedema.grades` | all (null) | table | table: grade, definition (3 rows) |  | Box 3.1, p.31 [PDF 22] |
| `otp.complications.case_definitions` | outpatient_care | table | table: sign, threshold (7 rows) |  | Table 3.2, p.33 [PDF 24] |
| `otp.admission.muac_mm` | outpatient_care | comparison | < 115 | mm | Table 4.1, p.36 [PDF 27] |
| `otp.admission.oedema_grades_eligible` | outpatient_care | table | table: grade (2 rows) |  | Table 4.1, p.36 [PDF 27]; Figure 3.3, p.35 [PDF 26] |
| `otp.admission.whz` | outpatient_care | comparison | < -3 | z_score | Table 4.1, p.36 [PDF 27] |
| `otp.admission.appetite_test_passed` | outpatient_care | boolean | true |  | Table 4.1, p.36 [PDF 27] |
| `otp.admission.no_medical_complications` | outpatient_care | boolean | true |  | Table 4.1, p.36 [PDF 27] |
| `otp.triage.refer_sc.oedema_grade` | outpatient_care | text | "+++" |  | Figure 3.3, p.35 [PDF 26] |
| `otp.triage.refer_sc.marasmic_kwashiorkor` | outpatient_care | boolean | true |  | Figure 3.3, p.35 [PDF 26] |
| `otp.triage.refer_sc.age_below_months` | outpatient_care | duration | 6 | months | Figure 3.3, p.35 [PDF 26] |
| `otp.triage.refer_sc.weight_below_kg_if_over_6_months` | outpatient_care | comparison | < 3.5 | kg | Figure 3.3, p.35 [PDF 26] |
| `otp.triage.refer_sc.criteria` | outpatient_care | table | table: criterion (6 rows) |  | Figure 3.3, p.35 [PDF 26] |
| `otp.relapse.window_months` | outpatient_care | duration | 2 | months | Table 4.2, p.36 [PDF 27] |
| `otp.returned_defaulter.window_months` | outpatient_care | duration | 2 | months | Table 4.2, p.36 [PDF 27] |
| `otp.appetite_test.pass_min_fraction_of_sachet` | outpatient_care | table | table: min_fraction_of_sachet, sachet_weight_g (1 rows) |  | Chapter 3, Appetite Test, p.34 [PDF 25] |
| `otp.appetite_test.max_observation_minutes` | outpatient_care | duration | 30 | minutes | Chapter 3, Appetite Test, p.34 [PDF 25] |
| `otp.rutf.sachet_weight_g` | outpatient_care | integer | 92 | g | Table 4.9, p.42 [PDF 33] |
| `otp.rutf.ration_by_weight` | outpatient_care | table | table: weight_min_kg, weight_max_kg, sachets_per_day, sachets_per_week (8 rows) |  | Table 4.9, p.42 [PDF 33] |
| `otp.rutf.max_sachets_per_day` | outpatient_care | integer | 5 | sachets | Table 4.9, p.42 [PDF 33] |
| `otp.discharge.rutf_sachets` | outpatient_care | integer | 7 | sachets | Chapter 4, p.43 [PDF 34]; p.49 [PDF 40] |
| `otp.visit.interval_days` | outpatient_care | duration | 7 | days | Chapter 4, admission procedures, p.37-38 [PDF 28-29] |
| `otp.visit.biweekly_min_weight_gain_g_per_kg_week` | outpatient_care | comparison | >= 35 | g_per_kg_per_week | Chapter 4, p.48 [PDF 39] |
| `otp.progress.expected_weight_gain_range` | outpatient_care | range | [35, 100] | g_per_kg_per_week | Table 4.12 footnote, p.44 [PDF 35] |
| `otp.home_visit.criteria` | outpatient_care | table | table: criterion (6 rows) |  | Table 4.13, p.45 [PDF 36] |
| `otp.absence.home_visit_after_consecutive` | outpatient_care | duration | 2 | weeks | Chapter 4, absentees and defaulters, p.48 [PDF 39] |
| `otp.refer_sc.criteria` | outpatient_care | table | table: criterion (16 rows) |  | Table 4.14, p.46 [PDF 37] |
| `otp.refer_sc.no_progress_weeks` | outpatient_care | duration | 4 | weeks | Chapter 4, non-response, p.47 [PDF 38] |
| `otp.defaulter.consecutive_absences` | outpatient_care | integer | 3 | visits | Chapter 4, p.48 [PDF 39]; Table 7.2, p.66 [PDF 57] |
| `otp.non_recovered.weeks` | outpatient_care | duration | 12 | weeks | Chapter 4, p.48 [PDF 39] |
| `otp.missing_patient.transfer_days` | outpatient_care | duration | 7 | days | Chapter 4, missing patients, p.48 [PDF 39] |
| `otp.discharge.recovered_criteria` | outpatient_care | table | table: admission_basis, criteria (3 rows) |  | Table 4.16, p.48 [PDF 39] |
| `otp.discharge.muac_above_mm` | outpatient_care | comparison | > 125 | mm | Table 4.16, p.48 [PDF 39] |
| `otp.discharge.consecutive_visits` | outpatient_care | integer | 2 | visits | Table 4.16, p.48 [PDF 39] |
| `otp.routine_medicines.schedule` | outpatient_care | table | table: medicine, timing, rule (5 rows) |  | Table 4.4, p.38 [PDF 29]; Annex 7, p.83 [PDF 74] |
| `otp.routine_medicines.vitamin_a_dose` | outpatient_care | table | table: age, dose (2 rows) |  | Annex 7, p.83 [PDF 74] |
| `otp.routine_medicines.deworming_dose` | outpatient_care | table | table: medicine, age_or_weight, dose (4 rows) |  | Table 4.8, p.40 [PDF 31]; Annex 7, p.83 [PDF 74] |
| `otp.registration_number.format` | outpatient_care | text | "LGA code / health facility code / year / OTP code (3 letters) / beneficiary serial number (0-9999); a relapse adds the suffix -2" |  | Chapter 7, p.65 [PDF 56] |
| `otp.rutf.sachets_per_carton` | outpatient_care | integer | 150 | sachets | Table 7.4, p.72 [PDF 63] |
| `otp.rutf.sachets_per_child_per_week` | outpatient_care | integer | 20 | sachets | Table 7.4, p.72 [PDF 63] |
| `reporting.deadline_day.facility_to_lga` | all (null) | integer | 5 | day_of_following_month | Figure 7.2, p.68 [PDF 59] |
| `reporting.deadline_day.lga_to_state` | all (null) | integer | 10 | day_of_following_month | Figure 7.2, p.68 [PDF 59] |
| `reporting.deadline_day.state_to_federal` | all (null) | integer | 15 | day_of_following_month | Figure 7.2, p.68 [PDF 59] |
| `reporting.target.recovered_rate_min` | all (null) | comparison | > 75 | percent | Table 7.3, p.69 [PDF 60] |
| `reporting.target.death_rate_max` | all (null) | comparison | < 10 | percent | Table 7.3, p.69 [PDF 60] |
| `reporting.target.defaulter_rate_max` | all (null) | comparison | < 15 | percent | Table 7.3, p.69 [PDF 60] |

### Not seeded (stakeholder decisions)

| Item | Why | Register |
|---|---|---|
| Amoxicillin dose, frequency and duration | Three conflicting readings in the 2010 guideline | O11 |
| Inpatient (stabilisation centre) admission criteria | Out of scope for Stage 14 | O9 |
| SFP/TSFP protocol values | The 2010 guideline does not define MAM treatment | O10 |
| Simplified approaches (expanded MUAC, MUAC-band dosing, 2- and 4-week visits) | SOP 2022 applies to NE Nigeria only | O21 |
| WHO 2006 weight-for-height tables (Annex 14) | Reference tables, not programme rules | none |
| Table 3.2 cells whose alignment in the PDF text could not be read with certainty | Not guessed | none |
