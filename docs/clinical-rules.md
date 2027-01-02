# Clinical rule sets

Stage 14 adds versioned, governed **clinical rule sets**: thresholds, ranges, tables and text taken
from a source guideline, each with its citation. They are **reference data only**. No admission,
visit, treatment, exit or report evaluates them, and no service outside
`backend/src/cmam_dhrs/modules/clinical_rules/` may import them, with two narrow exceptions: a
display-only read added in Stage 15 and an evaluation read for the advisory warnings added in
Stage 18 (both below). A unit test (`tests/unit/test_clinical_rules_isolation.py`) fails if
anything else imports the module or names its tables. Stage 18 is the first stage that compares
recorded data with rule values, and only to show advisory warnings: nothing is recorded,
changed, blocked or requested because of a rule value.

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

## Evaluation read for advisory warnings (Stage 18)

`clinical_rules.evaluation.get_values_for_evaluation(db, component_code, rule_keys, *, on_date)`
returns an `EvaluationRuleSet` (`rule_set_code`, `rule_set_status` and a read-only mapping from
rule key to `EvaluationRuleValue`: `rule_key`, `value_type`, `value`, `unit`, `status`,
`source_reference`). It uses the **same set selection** as the display read: both call
`display.rule_set_in_force` and `display.values_of`, so guidance and warnings can never read
different sets.

Its **single permitted consumer** is `cmam_dhrs.modules.otp.warning_service`, which serves
`GET /api/v1/otp/admissions/{admission_id}/warnings` (permission `otp.visits.read`) and
`GET /api/v1/otp/weight-for-height` (permission `otp.admissions.read`, globally or at any
location). The isolation test allows exactly two consumers, each importing exactly its own
function (`otp/guidance.py` → `get_values_for_display`, `otp/warning_service.py` →
`get_values_for_evaluation`).

The checks themselves are pure functions in `modules/otp/warning_checks.py` and
`modules/otp/wfh.py`. They take the recorded series and the rule values and return items; they
contain **no threshold**. The only literals are named constants for unit conversion and rounding
(`GRAMS_PER_KG`, `DAYS_PER_WEEK`, `MONTHS_PER_YEAR`, the 0.1 and 0.5 rounding steps of 2016
p.11 and the 0.05 allowance of `WFH_DIFFERS`); `tests/unit/test_stage18_static.py` fails on any
other number. Limits of the evaluation:

- **No set in force, a missing key or a value of the wrong type:** the check is listed under
  `cannot_be_checked` with reason `no_rule_value`. There is never a fallback constant.
- **Changing the guideline without code:** a new rule set of the same family (for example an
  approved national update), or an edited provisional value, changes the results on the next read:
  the set in force for the evaluation date is chosen as above. No code or migration is needed
  unless a new kind of check is wanted.
- **Reused Stage 14 values:** MUAC, oedema and WFH admission and classification values, triage,
  discharge (`otp.discharge.*`), the RUTF ration table, the expected weight gain range, the 4-week
  (`otp.refer_sc.no_progress_weeks`) and 12-week (`otp.non_recovered.weeks`) values. None were
  duplicated or edited.
- **Not evaluated:** absences (P44), amoxicillin and other doses (O11), the MAM MUAC range (O1),
  2016 inpatient criteria, simplified approaches (O21) and the free-text Table 4.13 / 4.14 rows
  that the card cannot record (listed in each response under `not_covered`).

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
`docs/source_forms/NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf`. 67 values since Stage
18 (53 from Stage 14, listed first; 14 from Stage 18, listed after them), every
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

### Added in Stage 18 (migration `c7f3a2d91e58`)

Seeded into the same PROVISIONAL set, with the same deterministic identifiers, conflict checks
and `validate_rule_value`. The upgrade refuses to run if the set is missing or no longer
provisional, or if a key already exists with other content; the downgrade refuses while a record
uses "No oedema", while the set is no longer provisional, or once a Stage 18 value was edited or
approved. Source mapping:
[`source_forms/NG-Warnings-WFH-mapping.md`](source_forms/NG-Warnings-WFH-mapping.md).

| Rule key | Component | Type | Value | Unit | Source (2010 guideline) |
|---|---|---|---|---|---|
| `otp.home_visit.weight_loss_visits` | outpatient_care | integer | 2 | visits | Table 4.13, p.45 [PDF 36] |
| `otp.home_visit.static_weight_visits` | outpatient_care | integer | 3 | visits | Table 4.13, p.45 [PDF 36] |
| `otp.home_visit.after_sc_weeks` | outpatient_care | duration | 1 | weeks | Table 4.13, p.45 [PDF 36] |
| `otp.card.below_admission_weight_from_visit` | outpatient_care | integer | 3 | visits | Annex 6 follow-up page, p.82 [PDF 73] ("*" printed at visits 3 and 5; O57) |
| `otp.refer_sc.weight_loss_visits` | outpatient_care | integer | 3 | visits | Table 4.14, p.46 [PDF 37] |
| `otp.refer_sc.static_weight_visits` | outpatient_care | integer | 4 | visits | Table 4.14, p.46 [PDF 37]; Annex 6 "**", p.82 [PDF 73] |
| `otp.refer_sc.week_check` | outpatient_care | duration | 3 | weeks | Table 4.14, p.46 [PDF 37] |
| `otp.refer_sc.temperature_above_c` | outpatient_care | comparison | > 39 | celsius | Table 4.14, p.46 [PDF 37] |
| `otp.refer_sc.temperature_below_c` | outpatient_care | comparison | < 35 | celsius | Table 4.14, p.46 [PDF 37] |
| `otp.complications.axillary_temperature_high_c` | outpatient_care | comparison | >= 38.5 | celsius | Table 3.2, p.33 [PDF 24] |
| `otp.complications.axillary_temperature_low_c` | outpatient_care | comparison | < 35.5 | celsius | Table 3.2, p.33 [PDF 24] |
| `otp.complications.respiratory_rate_by_age` | outpatient_care | table | age_from_months, age_below_months, above_per_minute: (2, 12, 50), (12, 60, 40), (60, null, 30) |  | Table 3.2, p.33 [PDF 24]; Table 4.14, p.46 [PDF 37] |
| `classification.wfh_table.boys` | all (null) | table | position, cm, below_minus_3_kg, below_minus_2_kg, median_kg (121 rows, 55.0–115.0 cm) |  | Annex 14 (boys), p.95 [PDF 86] |
| `classification.wfh_table.girls` | all (null) | table | position, cm, below_minus_3_kg, below_minus_2_kg, median_kg (121 rows, 55.0–115.0 cm) |  | Annex 14 (girls), p.96 [PDF 87] |

Each WFH table has 60 length rows (55.0–84.5 cm) and 61 height rows (85.0–115.0 cm), weights as
printed, as decimal strings. Column sums (-3, -2, median) were checked against the PDF: boys
length 388.3 / 420.0 / 493.3, boys height 747.0 / 808.4 / 952.3, girls length 369.9 / 401.7 /
479.5, girls height 728.5 / 793.2 / 946.7. The rectal limits of Table 3.2 (>= 39 / < 36) are not
seeded, because the card records no measurement site (O53).

### Not seeded (stakeholder decisions)

| Item | Why | Register |
|---|---|---|
| Amoxicillin dose, frequency and duration | Three conflicting readings in the 2010 guideline | O11 |
| Inpatient (stabilisation centre) admission criteria | Out of scope for Stage 14 | O9 |
| SFP/TSFP protocol values | The 2010 guideline does not define MAM treatment | O10 |
| Simplified approaches (expanded MUAC, MUAC-band dosing, 2- and 4-week visits) | SOP 2022 applies to NE Nigeria only | O21 |
| ~~WHO 2006 weight-for-height tables (Annex 14)~~ | Seeded in Stage 18 as `classification.wfh_table.boys` / `.girls` (P33) | P33 |
| 2016 unisex weight-for-height table (Annex 2) | Documented, not used (P33) | O47 |
| Table 3.2 rectal temperature limits | The card records no measurement site | O53 |
| Table 3.2 cells whose alignment in the PDF text could not be read with certainty | Not guessed | none |

### Used by the monthly report (Stage 20)

The report module reads these values through the clinical rules service
(`get_values_for_evaluation`), like the warnings. No value is written into report code, and a
static test keeps them out of the front end.

| Rule key | Used for |
|---|---|
| `reporting.target.recovered_rate_min` | The recovered-rate target and "meets / does not meet" |
| `reporting.target.death_rate_max` | The death-rate target |
| `reporting.target.defaulter_rate_max` | The defaulter-rate target |
| `reporting.deadline_day.facility_to_lga`, `.lga_to_state`, `.state_to_federal` | The sentence "The guideline asks for this report … by …" for the level of the place |
| `otp.rutf.sachets_per_carton` | RUTF consumption in boxes beside sachets |

A rate is compared with its target on the exact ratio, never on the rounded percentage (P71);
for example 74.96 % is shown as 75.0 % and does not meet "> 75 %". The non-recovered rate has no
target in Table 7.3, so none is shown. The targets stay PROVISIONAL with the rest of the set (O19).
