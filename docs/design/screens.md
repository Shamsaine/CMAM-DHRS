# CMAM-DHRS OTP front end: screen list (Stages 19 and 20)

This list covers the screens of the OTP web front end in `frontend/`. It keeps the
codes and layout of the V1 design guide
([`CMAM_DHRS_Frontend_Design_V1.docx`](CMAM_DHRS_Frontend_Design_V1.docx)) where they still fit,
and records what this stage changes. Decisions referred to as P47–P60 and O60–O69 are in the
[decision register](../decisions/clinical-decision-register.md).

## Rules for every screen

- The server decides every rule and returns every check result. A screen shows what the server
  returns and never calculates a clinical result, repeats a threshold or suggests a category or action.
- Warnings are shown as the server returns them. They never block saving and need no
  acknowledgement (P52).
- The administrator is the only role in this stage (P47). The app works online only; nothing about
  a patient is stored on the device (P53).
- HIV fields appear only in their own section, which is closed by default (P54), and only when
  the server sends `hiv_status_visible: true`. Every free-text field says
  "Do not write HIV information here."
- Phones (from 360 px wide) use a bottom bar. Wider screens use a side rail. Touch targets are at
  least 44 px.

## Changes from the V1 design guide

| V1 | Stage 19 | Why |
|---|---|---|
| Three apps (field, supervisor, admin) | One app at `/app` (P47) | One role in this stage |
| `/admin/locations` (ALOC-01) | `/app/sites`: list, add, rename (P48) | Brief |
| SCR-01 Screening | Not built | No screening API |
| Due and overdue visits on FLD-01 | Not shown (O68) | No visit calendar (O41) |
| SYNC-01 Sync Centre, offline work | Not built | Offline use is out of scope |
| AUTH-02 to AUTH-05 (activation, reset, re-authentication) | Not built (O67) | No such API. An expired session returns the user to AUTH-01 |
| Routes under `/app/patients/:id/...` for visits and referral | Visits, checks, transfers and exit sit under the OTP admission: `/app/otp/:admissionId/...` | The API keys them by admission. A child may have several admissions |
| REF-01 Referral, DIS-01 Discharge | REF-01 becomes the transfer form. DIS-01 becomes the exit form, with the four card exit categories | The OTP card and the API |

## Screens

Part A was the first review point. Part B is built; its look and order are reviewed with Part A
in the adjustment round. Every Part B correction sends only the changed fields with the exact
`expected_updated_at`, and a version conflict opens a field-by-field review (see *Corrections* below).

| Code | Screen | Route | Part | What it shows and does | API | Permissions | Card or form section |
|---|---|---|---|---|---|---|---|
| AUTH-01 | Sign in | `/login` | A | Email and password; show or hide the password. Generic error text; "try again in N minutes" on 429 | `POST /auth/login`, `/auth/refresh` | none | — |
| FLD-01 | Home | `/app` | A | "Working at" site chooser (P49); search box; "Register a child"; four short lists with totals and a link to the full list: children in OTP, children on the way here, children sent and not yet arrived, open home visits. No rates or charts. With no facility yet, it leads to Sites | `/otp/follow-up-list`, `/transfers`, `/otp/home-visits`, `/locations` | `otp.admissions.read`, `transfers.read`, `otp.home_visits.read`, `locations.read`; search needs `patients.read` | — |
| ALOC-01 | Sites | `/app/sites` | A | List of locations under their parent; add one; rename one | `/locations`, `/locations/{id}/children` | `locations.read`; add and rename need `locations.manage` | — |
| PAT-01 | Children | `/app/patients` | A | Search by name (`q`) or by exact OTP registration number (a separate choice). Results show name, sex, date of birth and registration site. The search text stays out of the address bar | `GET /patients`, `GET /otp/admissions` | `patients.read`; number search also `otp.admissions.read` | — |
| PAT-02 | Register a child | `/app/patients/new` | A | Child and primary caregiver. Saving sends the child, and the server runs the duplicate check | `POST /patients` (a 409 `PATIENT_DUPLICATE_REVIEW_REQUIRED` carries the candidates) | `patients.create` | Card page 1, child identity and caregiver (Annex 6) |
| PAT-03 | Possible duplicates | step of PAT-02 | A | Strong and possible matches with their reasons. Open a match, or confirm with a note and save (`duplicate_review_confirmed`) | `POST /patients` again, with the confirmation | `patients.create` | — |
| PAT-04 | Child record | `/app/patients/:patientId` | A | Child, caregiver, admissions history (open first); start an admission | `/patients/{id}`, `/otp/patients/{id}/admissions-history` | `patients.read`, `otp.admissions.read` | — |
| PAT-05 | Edit child | `/app/patients/:patientId/edit` | B | Correct the child's details (only changed fields are sent) | `PATCH /patients/{id}` | `patients.update` | Card page 1, child identity |
| CG-01 | Caregivers | section of PAT-04 | B | Add, edit, make main caregiver, remove (history kept) | `/patients/{id}/caregivers`, `PATCH /patients/{id}/caregivers/{caregiver_id}` | `patients.update` | Card page 1, caregiver |
| EPI-01 | Care episodes | section of PAT-04 | B | Episodes with status; close an episode with a date. The server decides whether it can be closed | `GET /patients/{id}/cmam-episodes`, `POST /cmam/episodes/{id}/close` | `cmam.episodes.close` | — |
| ADM-01 | OTP admission | `/app/patients/:patientId/admissions/new` | A | Card admission fields. MUAC in mm with cm beside it (P50). The WFH band from the server is shown beside weight and height (P51). All entry sub-types are listed with their descriptions, and the server refuses a sub-type that does not match the category | `POST /otp/admissions`, `/otp/weight-for-height` | `otp.admissions.create` | Card page 1, admission details (Annex 6) |
| ADM-02 | Correct the admission | `/app/otp/:admissionId/correct` | B | Admission fields that can be corrected (no site, date or child); tri-state criteria | `PATCH /otp/admissions/{id}` | `otp.admissions.correct` | Card page 1, admission details |
| OTP-01 | OTP record | `/app/otp/:admissionId` | A | Summary zone, attendance facts, visit table (oldest first), checks panel, actions. Exit and transfers when present | `/otp/admissions/{id}`, `/visits`, `/attendance`, `/warnings` | `otp.admissions.read`, `otp.visits.read`; transfers and exit need `transfers.read`, `otp.exits.read` | Card pages 1 and 2 |
| VIS-01 | New visit | `/app/otp/:admissionId/visits/new` | A | Card visit fields. A second visit on the same date shows the existing visit and asks for confirmation (P60). Checks are shown after saving | `POST /otp/admissions/{id}/visits` | `otp.visits.create` | Card page 2, follow-up columns and outcome legend |
| VIS-02 | Visit | `/app/otp/:admissionId/visits/:visitId` | A | Visit as recorded; "Correct this visit" when allowed | `GET /otp/visits/{id}` | `otp.visits.read` | Card page 2 |
| VIS-03 | Correct the visit | `/app/otp/:admissionId/visits/:visitId/correct` | B | The visit form filled with the saved values; only changes are sent | `PATCH /otp/visits/{id}` | `otp.visits.correct` | Card page 2 |
| ABS-01 | Record absence | dialog on OTP-01 | A | Absence date and visit number | `POST /otp/admissions/{id}/absences` | `otp.visits.create` | Card page 2, outcome A = absent |
| WRN-01 | Checks | panel on OTP-01, also `/app/otp/:admissionId/checks` | A | Warnings, record checks, information, cannot be checked, checked without warning, not covered, each with its source reference. Never a suggested decision | `GET /otp/admissions/{id}/warnings` | `otp.admissions.read` (each group also reads visits, assessment, medicines and transfers it can see) | Guideline 2010 and SOP 2022 (see NG-Warnings-WFH-mapping.md) |
| ASM-01 | Admission assessment | `/app/otp/:admissionId/assessment` | B | History and examination; closed HIV section (P54) | `/otp/admissions/{id}/assessment` | `otp.assessments.read`, `.create`, `.correct`; HIV section `otp.hiv_status.read` | Card page 1, history and physical examination |
| MED-01 | Medicines | `/app/otp/:admissionId/treatments` | B | Medicines as recorded; HIV-related medicines only in their own closed section | `/otp/admissions/{id}/treatments`, `/otp/treatments/{id}` | `otp.treatments.read`, `.create`, `.correct` | Annex 7, routine medicines |
| MED-02 | Record a medicine | `/app/otp/:admissionId/treatments/new` | B | Medicine, date, timing, dosage as given, optional visit. The name of the medicine is asked for "Other" | `POST /otp/admissions/{id}/treatments` | `otp.treatments.create` | Annex 7 |
| MED-03 | Medicine | `/app/otp/:admissionId/treatments/:treatmentId` | B | One medicine as recorded; correct it | `GET`, `PATCH /otp/treatments/{id}` | `otp.treatments.read`, `.correct` | Annex 7 |
| REF-01 | Transfer a child | `/app/otp/:admissionId/transfers/new` | B | Transfer to inpatient or outpatient care, with the reasons from the reference set and the slip fields; or record that the caregiver refused inpatient care | `POST /otp/admissions/{id}/transfers`, `/transfer-refusals`, `/otp/guidance/transfer` | `transfers.create` | Transfer form (Annex 11 and Annex 17) |
| TRF-01 | Transfers | `/app/transfers` | B | Incoming and outgoing, filtered by status and date. The API has no site filter | `GET /transfers` | `transfers.read` | — |
| TRF-02 | Transfer slip | `/app/transfers/:transferId` | B | Slip as recorded; arrival, not arrived, death in transit, cancel, return to OTP, correct | `/transfers/{id}/...` | `transfers.read`; actions `transfers.receive`, `transfers.record_outcome`, `transfers.correct` | Transfer form (Annex 11 and Annex 17) |
| TRF-03 | Receive a transferred child | `/app/transfers/:transferId/receive` | B | Admission form without child or site; the server fills in the entry type from the transfer | `POST /transfers/{id}/otp-admission` | `transfers.receive`, `otp.admissions.create` | Card page 1, admission details |
| TRF-04 | Return to OTP, correct a transfer | `/app/transfers/:transferId/return`, `/app/transfers/:transferId/correct` | B | Record the move back from inpatient care to an OTP site; correct a slip | `POST /transfers/{id}/return-to-otp`, `PATCH /transfers/{id}` | `transfers.create`, `transfers.correct` | Transfer form (Annex 11) |
| HV-01 | Home visit | `/app/otp/:admissionId/home-visits/new`, `/app/home-visits/:id` | B | Request, result, cancel, correct; follow the server hints | `/otp/admissions/{id}/home-visits`, `/otp/home-visits/{id}/...` | `otp.home_visits.read`, `.create`, `.correct` | Follow-up home visit form (NG-Follow-Up-Home-Visit-mapping.md) |
| HV-02 | Home visits of an admission | `/app/otp/:admissionId/home-visits` | B | Requested, completed and cancelled visits | `GET /otp/admissions/{id}/home-visits` | `otp.home_visits.read` | — |
| HV-03 | Request or record a home visit | `/app/otp/:admissionId/home-visits/new` | B | A request, or a visit already made, with the reasons from the reference set | `POST /otp/admissions/{id}/home-visits` | `otp.home_visits.create` | Follow-up home visit form |
| FUP-01 | Follow-up list | `/app/follow-up` | B | Children with recorded absences, using the API filters | `/otp/follow-up-list`, `/otp/guidance/follow-up` | `otp.admissions.read` | — |
| DEF-01 | Defaulters | `/app/defaulters` | B | Defaulter exits; confirmation and death reports | `/otp/defaulters`, `/otp/exits/{id}/death-report` | `otp.exits.read`; death report `otp.exits.correct` | — |
| DEF-02 | Death report | section of DIS-01 | B | Report a death learned of after the exit; withdraw a wrong report (kept in the record) | `/otp/exits/{id}/death-report` | `otp.exits.correct` | — |
| DIS-01 | Exit | `/app/otp/:admissionId/exit` | B | Exit category, date, final visit and the fields for that category; guidance text from the server | `POST /otp/admissions/{id}/exit`, `/otp/exits/{id}`, `/otp/guidance/exit` | `otp.exits.create`, `otp.exits.correct`; closing the episode `cmam.episodes.close` | Card page 2, outcome; Table 7.2 discharge categories |
| RAD-01 | Readmission | ADM-01 opened from a closed admission | B | Links `previous_otp_admission_id`; guidance text from the server | `/otp/guidance/readmission` | `otp.admissions.create` | Table 4.2, readmission |
| PRF-01 | Account | `/app/profile` | B | Change password (at least 15 characters; this signs out everywhere). Sign out everywhere is in the account menu | `/access/me`, `/auth/...` | signed in | — |
| DEV-01 | Features in development | `/app/in-development` | B | What is not built yet (P55) | none | signed in | — |
| RPT-01 | Monthly report | `/app/reports?month=&place=` | 20 | Annex 9 lines A to H (a list on a phone), rates with targets in words, new cases by sex, RUTF, changes to earlier reports, closed HIV section, rows by place, what is not included. Alerts for unexplained exits and for admissions not classified | `GET /reports/otp/monthly` | `reports.read`; links need `otp.admissions.read` (and `otp.exits.read` or `transfers.read`); HIV section `otp.hiv_status.read` | Annex 9 and 10 (NG-Monthly-Report-Annex9-Annex10-mapping.md) |
| RPT-02 | Children behind a number | `/app/reports/children?month=&place=&line=` | 20 | The children the server counts on one line, with a link to each OTP record; paged | `GET /reports/otp/monthly/children` | `reports.read`, `otp.admissions.read`; exit lines `otp.exits.read`; transfer lines `transfers.read` | — |
| RPT-03 | Print view | `/app/reports/print?month=&place=` | 20 | A4 landscape Annex 9 sheet; no names; HIV only when ticked; officer, signature and date lines; "Not final" for an unfinished month | `GET /reports/otp/monthly` | `reports.read` | Annex 9 and 10 |
| DSH-01 | Overview | `/app/reports/overview?month=&place=` | 20 | Figures of the month, three SVG charts with table views, new cases by sex, age, criterion and referral, places sortable. No HIV | `GET /reports/otp/monthly`, `GET /reports/otp/trend` | `reports.read` | — |
| ERR-01 | Not found / no access | any unknown route | A | Plain message, no record details | none | none | — |

## Corrections

All Part B correction screens (ADM-02, VIS-03, ASM-01, MED-03, DIS-01, HV-01, TRF-04, PAT-05,
CG-01) work the same way:

- The form opens with the saved values. Only fields that were changed are sent, with the
  record's exact `expected_updated_at`. If nothing changed, nothing is sent.
- If someone else saved the record first (`*_VERSION_CONFLICT`), a review lists each field that
  both people changed, with "Your value" and "Saved now". Nothing is chosen for the user; saving
  is possible once every field has a choice. Fields only one person changed are kept.
- Every save is sent once: a second press while saving is ignored (`src/lib/mutation.ts`).
