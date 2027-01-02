# Annex 9 and Annex 10 — how each printed cell is counted

Source: FMoH CMAM National Operational Guidelines 2010 (`NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf`),
Annex 9 "Monthly CMAM summary" p.85 [PDF 76] and Annex 10 "LGA / State / Federal format"
p.86–87 [PDF 77–78]. Where 2010 is silent, the 2016 inpatient guideline
(`NG-FMoH-Inpatient-SAM-Guidelines-2016.pdf`) p.79–83 [89–93]. Printed page first, PDF page in
brackets.

The report is calculated on every read from the records as they are now (decision register
P64). It is not stored, submitted or locked. A correction changes earlier months.

Endpoints: `GET /api/v1/reports/otp/monthly`, `GET /api/v1/reports/otp/trend`,
`GET /api/v1/reports/otp/monthly/children` (module `backend/src/cmam_dhrs/modules/reports`).
One counting function (`reports/counting.py`) serves all three, for a start date, an end date
and a set of places, so that the report, the trend and the lists cannot disagree.

## Records used

| Record | Table | Used for |
|---|---|---|
| OTP enrollment | `component_enrollments` with component `outpatient_care` | Being in OTP. `service_location_id` is the site, `enrolled_on` the admission date, `ended_on` the exit or transfer date. An SFP enrollment of the same child is a different component and never counted |
| OTP admission | `otp_admissions` | `age_months`, `entry_category_id`, `entry_subtype_id`, `referral_source_id`, the three admission criteria, the registration number |
| Patient | `patients` | Sex (optional); the name only in the list of children (RPT-02) |
| OTP exit | `otp_exit_records` | E1–E4 by `exit_category` (recovered, died, defaulter, non_recovered); `defaulter_confirmed_on`; `discharge_rutf_sachets` |
| Transfer | `component_transfers` | F: a transfer out of the enrollment (`source_enrollment_id`) whose status is not `cancelled` or `refused`. `to_component_id` gives inpatient or outpatient |
| Death report | `otp_exit_follow_up_reports` | "Changes to earlier reports": active (not withdrawn) reports, by `learned_on` |
| Visit | `otp_follow_up_visits` | RUTF: `rutf_sachets_dispensed` by `visit_date`; visits with no sachets recorded |
| Assessment | `otp_admission_assessments` | HIV totals: `hiv_test_date`, `hiv_test_result_id` |
| Rule values | `clinical_rule_values` (through `reports/targets.py` only) | `reporting.target.*`, `reporting.deadline_day.*`, `otp.rutf.sachets_per_carton` |

A month is a calendar month. The date of the event places a record in a month, never the date it
was entered (P65). "Today" is the UTC date; a month that has not ended is counted up to today and
marked "not finished".

## Annex 9 cells

| Printed cell | Definition here | Notes |
|---|---|---|
| Facility, LGA, State, month | The chosen place, its LGA and State ancestors, the month | For an LGA or State the rows follow Annex 10 |
| **A** Total beginning of the month | Enrollments with `enrolled_on` < first day and (`ended_on` is empty or `ended_on` ≥ first day) | |
| **B1** New cases 6–59 months | Admissions in the month whose category is "New case" and whose recorded `age_months` is 6 to 59 inclusive. Includes relapses (the sub-type "Relapse" is a new case, Table 4.2) | No age is calculated from a date of birth (P66). When only the sub-type is recorded, its category is used |
| **B2** New cases, other | New cases with any other recorded age | |
| Not classified (not printed) | Admissions with no category and no sub-type, or new cases with no age | Counted in D, shown beside B1, B2 and C with a list of the children (P67). Never guessed or dropped |
| **C** Old cases | Admissions in the month whose category is "Old case": from stabilisation care, transfer from another OTP, returned defaulter | A child received from another OTP is in F there and in C here (P69) |
| **D** Total admissions | Enrollments with `enrolled_on` in the month | D = B1 + B2 + C + not classified |
| **E1** Recovered, **E2** Death, **E3** Defaulter, **E4** Non-recovered | Enrollments with `ended_on` in the month and an exit of that category | A death in transit (transfer status `died_in_transit`) has an exit "died": it is E2 at the sending site in the month of death, not F (P68, 2016 p.79–81) |
| % beside E1–E4 | Count ÷ (E1+E2+E3+E4), rounded half up to one decimal, with the count: "33.3 % (1 of 3)" | Transfers are never in the denominator. With no discharges there is no rate ("No discharges"), never 0 % (P70). OTP only: stabilisation care outcomes are not combined (O74) |
| Targets | `reporting.target.recovered_rate_min` (> 75 %), `death_rate_max` (< 10 %), `defaulter_rate_max` (< 15 %) | The exact ratio is compared: 75.0 % does not meet "> 75 %", and 74.96 % (shown 75.0 %) does not either (P71). No target for non-recovered |
| **F** Transfer to inpatient or outpatient care | Enrollments with `ended_on` in the month, no exit, and a transfer out whose status is `pending`, `not_arrived` or `arrived` | Split into "to inpatient care" and "to another OTP". A cancelled transfer restores the enrollment: it is in no month. A refused transfer changes nothing. `not_arrived` stays in F. A child on the way is in no site's H |
| **G** Total exits | Enrollments with `ended_on` in the month | G = E1+E2+E3+E4 + F + unexplained |
| **H** Total end of month | Enrollments with `enrolled_on` ≤ last day and (`ended_on` empty or `ended_on` > last day) | A + D − G = H always holds, also for a child admitted and discharged on one day. H of one month is A of the next |
| Unexplained (not printed) | An ended enrollment with neither an exit nor a counting transfer | Must not exist. Returned as `unexplained_exits`, never hidden. If not zero the page says the report does not add up and asks the user to report it |
| Sex (new cases only) | New cases (category "New case", with or without age) by the patient's sex: male, female, not recorded | Sex is optional: the third line is needed |
| Relapses among new cases | New cases whose sub-type is "Relapse" | "Other useful information", p.67 [58] |
| HIV tested, positive, negative | Assessments of enrollments at the place with `hiv_test_date` in the month, a child counted once per test date and result | Only for a caller with `otp.hiv_status.read` at the place; absent otherwise. Closed on screen; printed only when ticked (P74). No list of children. Results without a test date for admissions of the month are shown as "no test date" |
| RUTF stock at start, received, stock at end | — | **Cannot be filled in**: there is no stock module. Shown as "Not in the system yet", never 0 |
| RUTF consumption (sachets) | Sum of `rutf_sachets_dispensed` of visits in the month plus `discharge_rutf_sachets` of exits in the month | Can be too low: the admission has no sachets field (O72), and the visit field is optional (the number of attended visits with no sachets recorded is shown). Sachets recorded both on the last visit and on the exit are counted twice (O73); the system does not guess which is right |
| RUTF consumption (boxes) | Sachets ÷ `otp.rutf.sachets_per_carton` (150), one decimal, rounded half up | |
| Name and signature of the officer | An empty line on the print view | Never filled in by the system |

## Annex 10 cells (LGA, State, Federal)

| Printed cell | Definition here | Notes |
|---|---|---|
| Rows | All places: by State. A State: by LGA. An LGA or below: by site. A record made directly on an LGA or ward is a row of its own | The totals are the sum of the rows (P75) |
| Columns A–H, E%, targets | As in Annex 9, for each row | |
| Number of OTP sites functional | — | **Cannot be filled in**: the system does not know which facilities run an OTP (O34, O75). "Sites with OTP records in this month" is shown instead: places with at least one child in OTP at some time in the month |
| Reports received, completeness, timeliness | — | **Cannot be filled in**: reports are not submitted (P64, O70) |
| Sending date | `reporting.deadline_day.facility_to_lga` (5), `lga_to_state` (10), `state_to_federal` (15) of the next month, by the level of the chosen place | Information only; a report is never called late (P80) |

## Changes to earlier reports (2016 p.80 [90], p.83 [93])

| Line | Definition | Notes |
|---|---|---|
| Defaulters confirmed alive | Defaulter exits from an earlier month with `defaulter_confirmed_on` in this month | E3 and the rates of the earlier month do not change (P72) |
| Defaulters reported to have died | Active death reports with `learned_on` in this month | A withdrawn report does not count. The exit is not changed |

## List of children behind a number (RPT-02)

`line` is one of `a, b1, b2, c, nc, d, e1, e2, e3, e4, f, g, h, ux, k1, k2` (`nc` not classified,
`ux` unexplained, `k1` confirmed alive, `k2` death reported later). The code for deaths is
neutral (`e2`): "died" is never written with a child's name in an address, title or log. There is
no list for HIV. The list's total always equals the number in the report for the same caller:
both come from the same counting function and neither is filtered by patient visibility (totals
are by site). It needs `otp.admissions.read`; exits and their changes also need
`otp.exits.read`; transfers also need `transfers.read` (P77).
