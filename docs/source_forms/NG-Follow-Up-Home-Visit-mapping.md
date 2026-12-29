# Nigerian follow-up of absentees, defaulters and missing patients, and home visits, mapped to the system

Stage 17. This file lists every passage of the Nigerian sources on absences, defaulters, missing
patients and home visits. For each passage it says whether the system **stores** it (staff record
the fact), shows it only as **guidance** (rule value displayed verbatim and never evaluated), or
does **not implement** it, and why.

Sources, both in this folder:

- "2010": FMoH *National Operational Guidelines for CMAM* (2010),
  `NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf`.
- "2016": FMoH *National Guidelines for Inpatient Management of SAM* (2016),
  `NG-FMoH-Inpatient-SAM-Guidelines-2016.pdf`.

Page references give the printed page first and the PDF page in brackets. Text was extracted with
`pdftotext -enc UTF-8 -layout` and checked against the extract line by line. Quotations keep the
printed spelling and punctuation (for example the curly apostrophe in "health worker’s advice").

Records are stored in these places:

| Name used below | Table and columns |
|---|---|
| visit | `otp_follow_up_visits` (one row per OTP card visit column); an absence is a visit with outcome `absent` |
| home visit | `otp_home_visits`, with `otp_home_visit_reasons` (why it was requested) and `otp_home_visit_absence_reasons` (reasons for not attending found at the visit) |
| exit | `otp_exit_records`, with `defaulter_confirmed_on` (Stage 17) |
| death report | `otp_exit_follow_up_reports` (a death learned after a defaulter exit) |
| transfer | `component_transfers` (Stage 16), with the server-set marker `death_recorded_after_closure` (Stage 17) |

> **Nothing is automatic.** The system never records an absence for a missed session, never marks a
> child as absentee, defaulter or missing, never compares a count or a date with 2, 3, 7 or 21 or
> with the 2-month window, never suggests or requests a home visit, never creates or changes an
> exit, and never changes the Patient record. Staff record each fact. Rule values are shown only in
> `GET /api/v1/otp/guidance/follow-up` (decision register P21).

> **Warning: free text must never carry HIV status.** Home-visit notes, findings, agreed plans,
> cancellation reasons and death-report causes are shown as written to every reader of the record.
> Staff must not write HIV information in them (decision register O6, P19).

## 2010, Chapter 2: "Follow up activities", p.29 [20]

| Passage | Mapping | Notes |
|---|---|---|
| "Follow up may be requested by the OTP staff for the following reasons; • Absenteeism • Defaulting • Death • Missing patients • Children recently transferred from stabilisation care to OTP or vice versa • Children not progressing as expected during treatment in OTP" | **Stored.** Reference set `ng_home_visit_reason`, codes `absenteeism`, `defaulting`, `death`, `missing_patient`, `recent_transfer`, `not_progressing`, labels as printed. At least one reason per home visit | "Requested by the OTP staff": a home visit is requested by a user with `otp.home_visits.create` (P26) |
| "The outcome of follow up visits should be documented by the volunteer and noted on the OTP Card by the health worker. If the volunteer is illiterate then verbal reports should be documented by the health worker." | **Stored.** The result (`visited_on`, `visited_by_name_as_recorded`, `child_status`, `findings_as_recorded`, `agreed_plan_as_recorded`) is recorded by a user on the volunteer's behalf | Volunteers do not use the system; there is no volunteer register (P26, O5) |

## 2010, Table 4.2 and notes, p.36 [27]

| Passage | Mapping | Notes |
|---|---|---|
| "Returned Defaulters: children who defaulted from treatment before recovery return to continue treatment within 2 months of defaulting" | **Guidance only.** Rule `otp.returned_defaulter.window_months` = 2, shown in `GET /api/v1/otp/guidance/follow-up` (and readmission guidance) | Not compared with any date. The defaulter list shows `days_since_exit` as a plain number |
| "A return defaulter has defaulted from the programme (absent for 3 consecutive visits)" | **Guidance only.** Rule `otp.defaulter.consecutive_absences` = 3 | Staff record the defaulter exit (P21). See the difference with 2016 below (O17) |

## 2010, Table 4.13 "Criteria for Home Visits" and "Home Visits", p.45–46 [36–37]

| Passage | Mapping | Notes |
|---|---|---|
| "The home visit should be made at the request of the clinician according to the following criteria (table 4.13)" | **Guidance only.** Rule `otp.home_visit.criteria` (table) | Never evaluated; no visit is suggested |
| Row "All transferred from Stabilisation care (during first week)" | Guidance; staff may choose reason `recent_transfer` | |
| Row "Weekly appointments are not respected or followed regularly (absences)" | Guidance; staff may choose reason `absenteeism` | The word "absences" differs from p.48 "2 consecutive weeks" (O18) |
| Row "Family refuses Stabilisation care despite health worker’s advice" | **Stored** as reason `refused_stabilisation_care` (the only reason not printed on p.29) | Label as printed |
| Rows "Weight loss during two consecutive visits", "Static weight during three consecutive visits", "Eats less than ¾ of the prescribed daily ration of RUTF" | Guidance; staff may choose reason `not_progressing` | No weight comparison is made (advisory rules are Stage 18) |
| "Health facility staff will identify problem cases and they or the community health worker/community volunteer (as appropriate), can visit the home of the child to investigate and report back to the facility." | **Stored.** Request, then result; or both in one step when the visit was already made | `assigned_to_name_as_recorded`, `visited_by_name_as_recorded` are names as written |
| "those findings from the visit are documented, particularly with respect to reasons for defaulting or a child not progressing well" | **Stored.** `findings_as_recorded`, and reasons for not attending (`ng_non_attendance_reason`, see p.48) | |
| The two methods to "notify case finders of the name of a child requiring follow-up" (volunteers collect names at the facility; a message through a caregiver or community member) | **Supported, not automated.** `GET /api/v1/otp/home-visits?status=requested` lists open requests with the child's name and site, no phone. The detail shows the current primary caregiver's name and phone | No notifications, printing or messaging (out of scope) |
| "Criteria for referral during treatment in OTP are noted in table 4.13 below" | Not applicable | **Extraction difference:** the table that follows is numbered Table 4.14. The text means Table 4.14 (referral, Stage 16), not Table 4.13 |

## 2010, "Children who are Absentees and Defaulters", p.47–48 [38–39]

| Passage | Mapping | Notes |
|---|---|---|
| "If a child is absent from an OTP session, ideally the child should be followed up immediately by a volunteer" | **Stored when staff record it.** Absence: `POST /api/v1/otp/admissions/{id}/absences` (a visit with outcome `absent`). A home visit may be requested at any time | The system does not know the session calendar (out of scope), so it never records an absence by itself (P21) |
| "A child absent for 2 consecutive weeks should be followed up at home by a volunteer as a matter of urgency." | **Guidance only.** Rule `otp.absence.home_visit_after_consecutive` = 2 | The attendance facts give `recorded_consecutive_absences` and `days_since_last_attended`; neither is compared with 2 or 14. The follow-up list threshold is chosen by the caller (`min_recorded_consecutive_absences`, `last_attended_before`) |
| "the reason for non-attendance identified; the clinician may be able to suggest a plan of continued care which is acceptable to the caregiver" | **Stored.** Reasons for not attending, and `agreed_plan_as_recorded` | |
| "Identification of reasons for non-attendance will assist managers to improve the CMAM service" | Stored reasons can be counted later | Reporting is a later stage |
| "A child absent for a 3rd consecutive visit is considered a defaulter and is discharged from the programme as such." | **Guidance only** (`otp.defaulter.consecutive_absences` = 3). Staff record the exit "defaulter" | Never created by the system (P21) |
| "It is essential that defaulters are followed up since this may be hiding excess mortality in the OTP service." | **Stored.** Home visits after a defaulter exit; death reports (P24); `GET /api/v1/otp/defaulters` | |
| The ten factors: "Clinic schedules making OTP service inaccessible", "Poor attitude of health care staff", "Lack of understanding by caregiver", "Cultural barriers (e.g. male permission / male relative needed to attend OTP)", "Migration to another location", "Death of the child", "Physical or climatic barriers", "Harvesting / planting season", "Distance", "Cost of transport" | **Stored.** Reference set `ng_non_attendance_reason`, ten codes in printed order: `clinic_schedule`, `staff_attitude`, `lack_of_understanding`, `cultural_barriers`, `migration`, `death_of_child`, `physical_or_climatic_barriers`, `harvesting_or_planting_season`, `distance`, `cost_of_transport`. Recorded only on a completed home visit | `death_of_child` needs `child_status` = `died` (400). No "other" value is printed, so none is seeded (open item O43) |
| "Alternative plans of care … adjust the clinic schedule or allow 2 weekly visits to OTP for stable children", with the note on criteria for 2-weekly visits | **Not implemented.** The agreed plan is free text | 2-weekly schedules and an expected-visit calendar are out of scope (O40, O41) |
| "Missing Patients: Patients that are transferred to another facility and fail to attend the receiving facility to which they have been transferred within 7 days." | **Stored** as a transfer status (`not_arrived`, Stage 16). Guidance: `otp.missing_patient.transfer_days` = 7 | Missing patients come from `GET /api/v1/transfers?status=not_arrived`, never from the follow-up list. The sending site follows them up (P27). The destination still sees only the slip (P11) |

## 2010, Chapter 7: monitoring, p.66–71 [57–62]

| Passage | Mapping | Notes |
|---|---|---|
| Table 7.2, Defaulter: "Absent during three consecutive visits (declared DEFAULTER at third absence)" (p.66 [57]) | Exit category `defaulter` (Stage 15), recorded by staff | One category; 2016 splits it (see below) |
| "Reasons for defaulting" (p.67 [58], additional monthly information) | `default_reason_as_recorded` on the exit (Stage 15) and the structured reasons on home visits | Monthly reports are out of scope |
| "All defaults could be potential deaths so need to be followed up." (p.69 [60]) | Death report on a defaulter exit (P24) | |
| Defaulter rate: "3 consecutive return visits for outpatients" (p.69 [60]) | Guidance only (same rule as p.48) | |
| "The number of absentees tracked and brought back by CVs" and "the reasons for defaulting" (p.71 [62]) | Countable later from home visits (`child_status`, reasons) and readmissions | Reporting stage |

## 2010, Annex 6 OTP card, p.82 [73]

| Printed item | Mapping | Notes |
|---|---|---|
| Outcome legend "A= absent" | Visit outcome `absent` (`A = Absent`); the absence route writes it | See [`NG-OTP-Card-Annex6-mapping.md`](NG-OTP-Card-Annex6-mapping.md) |
| Outcome legend "D= defaulter (3 consecutive absences )" | Visit outcome `defaulter` (`D = Defaulter`); counted as an absence in the attendance facts | The exit is still recorded by staff |
| Footnote "* if below admission weight arrange home visit or refer to inpatient care" | **Not implemented** (advisory) | Stage 18 advisory rules; no warning is shown |
| Footnote "** if the weight does not change by the 4 th visit, arrange home visit or refer to inpatient care" | **Not implemented** (advisory) | Stage 18. **Extraction note:** the card prints "**" both for this weight footnote and before the outcome legend ("OUTCOME **" / "** A= absent …") |

## 2010, Annex 13 supervision checklist, p.93 [84]

| Printed line | Mapping | Notes |
|---|---|---|
| Community outreach: "Children absent, defaulted are followed up" | Home visits and the follow-up list support the check | Supervision checklists are not built |
| OTP: "Children absent or defaulted followed up in community" | Same | |

## 2016 guideline

| Passage | Mapping | Notes |
|---|---|---|
| 4.2.6 (p.65 [75]): follow-up at home for "Children who have defaulted for more than 48 hrs from IPF", caregivers who refused admission to the IPF, outpatient-rehabilitation children "who do not return for appointments (to determine if they have moved away, defaulted or died)", and children with social problems | **Not implemented** for inpatient care | Inpatient defaulters are out of scope. Used only as evidence that home follow-up separates moved away, defaulted and died |
| 7.1 (p.80 [90]), "Died": "This includes children who died in transit from one facility to another." | Death in transit (Stage 16, P16); after a manual closure (P29) | |
| 7.1 (p.80 [90]): "If the child was previously reported as “defaulter unconfirmed” and is subsequently found to have died, this should be notified in a subsequent monthly report in the “change of category section”; a note is made in the registration book and the IPF/OTP chart." | **Stored.** Death report (`otp_exit_follow_up_reports`): the defaulter exit stays; `learned_on`, optional `died_on`, cause and home-visit link are recorded (P24) | The report itself is a later stage (O45) |
| 7.1 (p.80 [90]), "Defaulter-Confirmed": "absent, without making any arrangements with the staff, for 3 consecutive weeks (21 days in OTP and 2 days in an SC) and without being officially discharged, who is known to be still alive (from home visit, neighbour, volunteer or outreach worker's feedback)" | **Stored.** `defaulter_confirmed_on` on a defaulter exit, entered by staff: a date means confirmed (P23) | A home visit with `child_status` alive never fills it. "21 days" is not compared with anything (O17) |
| 7.1 (p.80 [90]), "Defaulter-Unconfirmed": "fulfils the definition for defaulter, but it is uncertain whether they are in fact alive or dead" | **Derived on read:** a defaulter exit with no `defaulter_confirmed_on` is `unconfirmed` | Not stored |
| 7.5 (p.83 [93]): "reclassification of children previously classified as “defaulters-unconfirmed” into those that have been confirmed as defaulters and those that have died" | **Stored facts** that make it countable later: `defaulter_confirmed_on` and death reports | **Difference:** 7.5 also covers later confirmation, not only death. A later confirmation is an exit PATCH of `defaulter_confirmed_on` (recorded with `OTP.EXIT_CORRECTED`) |

## Differences between the sources (the PDF wins)

| # | Difference | Behaviour |
|---|---|---|
| 1 | Defaulter: 2010 "3 consecutive visits" (p.36, p.48, Table 7.2) and "3 consecutive return visits" (p.69); 2016 "3 consecutive weeks (21 days in OTP)" | Both shown as written. Rule value 3 (visits) only; nothing compared (O17, O40) |
| 2 | Home visit: p.48 "absent for 2 consecutive weeks"; Table 4.13 "(absences)" | Rule value 2 kept as seeded in Stage 14 (weeks); nothing compared (O18) |
| 3 | "Defaulter" (2010, one category) versus "Defaulter-Confirmed" / "Defaulter-Unconfirmed" (2016) | One exit category; confirmation is a separate date (P23) |
| 4 | p.46 text refers to "table 4.13 below" for referral criteria; the table is Table 4.14 | Recorded here; no effect |
| 5 | Annex 6 uses "**" for two different notes | Recorded here; no effect |
| 6 | 2016 7.5 covers both reclassifications (confirmed and died); 2016 7.1 names only the death | Both facts are stored separately |

## Not implemented, by design

- Session calendar, expected visit dates and 2-weekly schedules (O41).
- Advisory warnings from weights (the Annex 6 footnotes and Table 4.13 weight rows) and WFH tables:
  Stage 18.
- Volunteer register (O5), physical address (O20), notifications, offline use, printing, monthly and
  change-of-category reports, inpatient defaulters.
