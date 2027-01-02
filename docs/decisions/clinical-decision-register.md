# Clinical and programme decision register

This register records every decision that affects clinical or programme behaviour in CMAM-DHRS:
the decisions taken, with who took them and when, and the decisions still open. A row in the
**Open** table is not an implementation choice. Nothing in the system may act on an open item
until it moves to **Decided**.

- **Decided rows:** say who decided and when.
- **Provisional implementations:** where an open item has one, the row describes it and says it
  is provisional.
- **Source references:** "2010" is the FMoH *National Operational Guidelines for CMAM* (2010),
  `docs/source_forms/NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf`. Page numbers are
  printed page numbers, with the PDF page in brackets.
- **Rule references:** a rule value is named by its `rule_key`, which is unique within a rule set,
  for example `otp.non_recovered.weeks` in the `ng_fmoh_cmam_2010` set (component
  `outpatient_care`). Values whose component is null apply to every component. The full seed is listed in
  [`../clinical-rules.md`](../clinical-rules.md).

## Source authority order (decided, MO, 2026-12-14)

Apply this order to every design decision in Stage 14 and later stages:

1. FMoH *National Operational Guidelines for CMAM* (2010) and its annexes.
2. FMoH *National Guidelines for Inpatient Management of SAM* (2016), for inpatient matters.
3. Nigerian state or sector SOPs (for example the NE Nigeria Simplified Approaches SOP 2022), only
   where they apply.
4. Where no Nigerian source answers a question, do **not** fall back to the Ethiopian card or to
   generic practice. Record it here as an open decision.

## Decided

| # | Decision | Source | Decided by | Date | Implemented in |
|---|---|---|---|---|---|
| D1 | Remap OTP to the Nigerian OTP card (2010 Annex 6) | Project owner | MO | 2026-12-14 | Stage 14 (form version `ng_fmoh_2010_annex6_otp_card`) |
| D2 | Non-recovered duration is **12 weeks**, provisionally, until confirmed. It conflicts with Table 7.2 ("after four months in treatment", p.66 [57]), which is recorded | 2010 Ch 4, "Children Non-Recovered", p.48 [39] | MO | 2026-12-14 | Rule `otp.non_recovered.weeks` = 12, PROVISIONAL |
| D3 | MUAC is stored canonically as whole **millimetres** (integer) in every component | Project owner | MO | 2026-12-14 | OTP `muac_cm` → `muac_mm` (Stage 14); SFP already uses mm |
| D4 | The project is built for Nigeria. Nigerian sources are authoritative for every field, value list, rule, threshold, label and workflow. ~~The Ethiopian card is kept **only** as a legacy form version so that existing records stay readable and correctable.~~ (This legacy clause is **superseded by D6**.) The Ethiopian card is never a source of fields, value lists, rules or behaviour | Project owner | MO | 2026-12-14 | Stage 14 (legacy form version, frozen); legacy clause removed in Stage 15 (D6) |
| D5 | The source authority order above | Project owner | MO | 2026-12-14 | This register |
| D6 | Remove the Ethiopian OTP card from the system completely: its form version, fields, value lists, error paths, source PDF and mapping documents. The system is built only for Nigeria; no deployed record depends on the card. Replaces D4's legacy clause | Project owner | MO | 2026-12-20 | Stage 15 Part A: migration `7c3e5d19a2b8` (refuses to run while any legacy record, legacy value reference or legacy column data exists); files deleted (last in commit `8fe71f6`) |

## Open

| # | Question | What the sources say | Provisional behaviour in the system | Needed before |
|---|---|---|---|---|
| O1 | **MAM MUAC upper boundary:** < 125 mm or ≤ 125 mm? | 2010 Table 3.1 (p.31 [22]): "11.5 – 12.5 cm" yellow, "> 12.5 cm" green. 2010 Fig 3.2 (p.32 [23]): "> 11.5 cm and < 12.5 cm". 2016 Table 2: "11.5 - < 12.5 cm". SOP 2022: "≥ 11.5 - < 12.5 cm" | Rule `classification.mam.muac_range_mm` (all components) = [115, 125), PROVISIONAL, with all four readings in its notes. Nothing evaluates it. **Stage 18:** the advisory warnings never label a child "moderate" and do not evaluate this value. The discharge criterion "MUAC > 12.5 cm" (Table 4.16) is evaluated as printed: exactly 125 mm is **not met** | MO decision; a classification stage |
| O2 | **MAM MUAC lower boundary and WFH MAM range inclusivity** | 2010 Fig 3.2: MUAC "> 11.5" and WFH "> -3 and < -2" (both exclusive), so exactly 115 mm or exactly -3 falls in no class. SOP 2022: "≥ -3" | MUAC: [115, 125). WFH: seeded as printed in 2010, (-3, -2) exclusive. Both PROVISIONAL with notes. **Stage 18 (P34):** weight-for-height bands come from the printed Annex 14 weights, not from these z values: a weight equal to the printed "< -3" weight is not below -3 (band `minus_3_to_minus_2`), and a weight equal to the printed "< -2" weight is reported as its own band `at_minus_2`. See O48. The MUAC MAM range is still not evaluated | MO decision (O48) |
| O3 | Requiredness of OTP assessment, treatment and visit fields | The card marks no field mandatory | Only identity, date and linkage fields are required | Any requiredness validation |
| O4 | Should "weight loss" and "no change in weight" later be derived from weights or stay as recorded? | Card prints Y/N rows plus footnotes "*" and "**" | Stored as written (`weight_loss`, `no_weight_change`). **Stage 18 (P46):** never derived or filled; the record check `WEIGHT_TICK_DIFFERS` shows when a tick and the recorded weights disagree, and the tick stays as written | MO decision on P46 |
| O5 | Representation of the community health worker (card footer) | No CHW/volunteer register exists in the system. **Stage 17 evidence:** 2010 p.29 [20]: "The outcome of follow up visits should be documented by the volunteer and noted on the OTP Card by the health worker. If the volunteer is illiterate then verbal reports should be documented by the health worker"; p.45–46 [36–37]: staff or "the community health worker/community volunteer" visit and "report back" | Free text `community_health_worker_name` on the admission. Stage 17 (P26): volunteers do not use the system; a user records `assigned_to_name_as_recorded` and `visited_by_name_as_recorded` as written | A volunteer register |
| O6 | HIV status access policy: who may read and record HIV test, ART and cotrimoxazole prophylaxis | 2010 p.41 [32] mentions HIV/TB awareness only | Separate permission `otp.hiv_status.read`, granted only to `system_administrator`; fields omitted for others | Granting to any operational role |
| O7 | Who may approve a clinical rule set or value | none | Permission `clinical_rules.approve`, granted only to `system_administrator` | Any approval |
| O8 | Does the 2020 national IMAM update change any 2010 value? | Not available in the repository | All seeded values PROVISIONAL | Approving `ng_fmoh_cmam_2010` |
| O9 | Inpatient admission criteria | 2016 Table 1 (PDF p.16) is legible in the PDF (it was not in the earlier text copy). Not seeded: inpatient care is out of scope | none | Inpatient stage |
| O10 | SFP/TSFP protocol and forms | The 2010 guideline does not define MAM treatment | SFP parked; no SFP rule values | SFP stage |
| O11 | Amoxicillin frequency and duration | Conflict: Annex 7 "3×/day for 7 days or 2×/day for 5 days"; Table 4.5 (p.39 [30]) "three times daily for 5 days"; p.38 [29] "5 days (2 times per day)" | Not seeded; amoxicillin recorded as written. **Stage 18:** still not evaluated; the advisory warnings make no dose, frequency or duration check | MO decision; a treatment-check stage |
| O12 | Registration number format | 2010 Ch 7 (p.65 [56]): LGA code / facility code / year / OTP code / serial 0-9999, relapse suffix "-2" | Recorded as written; format seeded as text, not enforced | Any generation or validation |
| O13 | Meaning of the "Readmission" tick on the Nigerian card | The 2010 guideline does not define it. **Stage 16 evidence:** the 2016 guideline (7.1, p.79 [89]) defines "Readmission" as a defaulter who returns to the IPF/OTP to resume treatment after an absence of 2 months or less, keeping the original SAM-Number. The 2010 card (Annex 6) prints Readmission and Defaulter as separate ticks, so the 2016 definition does not map one-to-one onto the card. (The Stage 15 report said no Nigerian source defines it; that was incomplete.) | Stored as ticked (`card_readmission`). Stage 15 default **P5**: all card ticks are record-only; the lifecycle uses the entry category/sub-type and the readmission link. Unchanged in Stage 16 | MO decision on P5 |
| O14 | Respiration rate band boundaries (exactly 50 or 40) | Card prints "< 50 / > 50" and "< 40 / > 40" | Band stored as ticked; count stored separately; no derivation. **Stage 18:** the record check `RESPIRATION_BAND_DIFFERS` compares the ticked band with the count; a count of exactly 50 or 40 belongs to no printed band, so it produces no record check. The referral check uses the rule value `otp.complications.respiratory_rate_by_age` (strictly above 50 / 40 / 30) | MO decision |
| O15 | Single or multiple choice for Eyes, Mouth, Lymph nodes and Skin changes | Card layout does not say | Single choice | Data-entry design |
| O16 | Oedema-negative value at follow-up | Card prints + / ++ / +++ only | Blank = not recorded. **Stage 18 (P38):** value `no_oedema` "No oedema" (2010 Fig 3.2 wording) added to `ng_otp_oedema_grade`; valid at admission, at visits and on transfers. It is not printed on the card. Blank still means not recorded; existing rows are unchanged | MO decision on P38 |
| O17 | Defaulter definition (confirm the Nigerian rule) | The Ethiopian definition (2 absences + home visit) no longer applies (D6). Nigerian: 3 consecutive absences (Table 7.2, p.66 [57]; p.48 [39]). **Stage 17 evidence:** 2010 counts visits: "absent for 3 consecutive visits" (p.36 [27]), "absent for a 3rd consecutive visit" (p.48 [39]), "3 consecutive return visits for outpatients" (p.69 [60]); 2016 7.1 (p.80 [90]) counts time: "absent … for 3 consecutive weeks (21 days in OTP and 2 days in an SC)" and splits Defaulter-Confirmed / Defaulter-Unconfirmed | Nigerian definition seeded (`otp.defaulter.consecutive_absences` = 3), shown only as guidance. Stage 17 (P21): nothing is compared with 3 or 21; staff record the exit; confirmation is a separate date (P23). See O40 | MO decision; Stage 18 |
| O18 | Home-visit trigger unit: "2 consecutive weeks" | 2010 p.48 [39] says weeks; Table 4.13 says "absences". **Stage 17 evidence:** p.47 [38]: "If a child is absent from an OTP session, ideally the child should be followed up immediately by a volunteer"; p.48 [39]: "A child absent for 2 consecutive weeks should be followed up at home by a volunteer as a matter of urgency"; Table 4.13 (p.45 [36]): "Weekly appointments are not respected or followed regularly (absences)"; Annex 6 footnotes "*" and "**" (p.82 [73]) also name a home visit | Seeded as 2 weeks (`otp.absence.home_visit_after_consecutive`; the brief listed 2 visits, the PDF wins), shown only as guidance. Stage 17 (P21): no home visit is suggested or requested; the follow-up list threshold is chosen by the caller | MO decision; Stage 18 |
| O19 | Performance targets are strict inequalities | Table 7.3 (p.69 [60]): Recovered > 75 %, Default < 15 %, Died < 10 % | Seeded as comparisons (>, <) (`reporting.target.*`). **Stage 20 (P71):** the monthly report compares the exact ratio with these values (75.0 % does not meet "> 75 %"; 74.96 % is shown as 75.0 % and does not meet it) and shows their provisional status | MO decision |
| O20 | Physical address of the child/caregiver | Card asks for it; no address field exists. **Stage 17 evidence:** home visits (2010 p.29 [20], p.45–46 [36–37], p.48 [39]) need the child's home to be found | Gap; not stored. Stage 17: the home-visit detail shows the current primary caregiver's name and phone, read live, and only to a caller who can read the Patient; lists never carry them | Identity data model change |
| O21 | Simplified approaches (SOP 2022): expanded MUAC, MUAC-band RUTF dosing, 2- and 4-week visits, CHW-led treatment | SOP 2022 (NE Nigeria) | Not seeded. The rule set model leaves room (population, component, separate rule sets per family and date) | A simplified-approaches stage |
| O22 | Does a PROVISIONAL rule set count as "in force" for the one-set-per-family rule? | No source; governance question | Yes: provisional and approved sets both count, so `ng_fmoh_cmam_2010` must be retired before another set of the `ng_fmoh_cmam` family with overlapping dates can be approved | Approving any second set |
| O23 | Rule set `effective_from` for the 2010 guideline | The PDF is dated August 2010; no day is printed | `2010-08-01`, as set by the Stage 14 brief | Approving `ng_fmoh_cmam_2010` |
| O24 | Referral for lack of progress: "4 weeks" (p.47 [38]) beside the Table 4.14 "week 3" checks | Both printed; they describe different triggers | Both seeded as written (`otp.refer_sc.no_progress_weeks` and the `otp.refer_sc.criteria` rows). **Stage 18 (P39, P40):** the week-3 checks are referral warnings; the 4-week rule is `FOUR_WEEKS`, action `information`, quoting both p.45 (~8 weeks) and p.47 (4 weeks). See O49 | MO decision |

### Stage 15 defaults (open, implemented as the default until MO decides)

| # | Question | Default implemented in Stage 15 | Source / reason |
|---|---|---|---|
| P1 | Does the system choose or validate the exit category from rule values? | No. Staff choose the category. Rule values are shown as read-only hints (`GET /api/v1/otp/guidance/exit`). The rule set is PROVISIONAL and unapproved (O8, O22) | Stage 15 brief |
| P2 | Which exits close the CMAM Episode? | Every OTP discharge category (recovered, died, defaulter, non_recovered) closes the Episode in the same transaction if no other component enrollment of the Episode is active. Otherwise the Episode stays open and the response says so (`episode_closed_by_exit`) | Stage 15 brief |
| P3 | Returned defaulter: reopen the old Episode or open a new one? | New OTP admission (entry category old / returned defaulter), linked to the defaulted admission; a new Episode when the old one is closed. Closed Episodes are never reopened | Table 4.2 (p.36) |
| P4 | Relapse | New OTP admission (entry category new / relapse), linked to the recovered admission when it exists in the system; a new Episode when the old one is closed | Table 4.2 (p.36) |
| P5 | "Readmission" card tick (O13) | Record only. Lifecycle and validation use `entry_category` / `entry_subtype` only; no rule links the card ticks to the entry category | O13 |
| P6 | Can an exit recorded in error be undone? | No undo or delete. Category and date can be corrected. Reopening an ended enrollment or closed Episode is open | Stage 15 brief |
| P7 | Discharge details beyond Table 7.2 | Optional: RUTF sachets given at discharge, referred to SFP (Y/N), cause of death as recorded (died only), reason for defaulting as recorded (defaulter only). The OTP card has no discharge section; these come from Ch 4 discharge procedures (p.49) and Ch 7 monitoring (p.67). Table 7.2 wording is used for labels; Figure 7.1 (p.66) words the same discharges "Cured, Died, Default, Non recovered" | 2010 Ch 4, Ch 7 |
| P8 | Recording a death: does it change the Patient record? | No. The Patient identity record is unchanged. A patient-level "deceased" status is open | Stage 15 brief |

### Found in Stage 15 (open)

| # | Question | What the sources or system say | Provisional behaviour in the system | Needed before |
|---|---|---|---|---|
| O25 | Episodes left open after the last enrollment ends (an SFP exit never closes an Episode) | SFP exit behaviour is unchanged in Stage 15 | Manual close `POST /api/v1/cmam/episodes/{id}/close` with permission `cmam.episodes.close` (system_administrator only). How SFP could adopt automatic closing is documented in `backend/README.md` | Granting `cmam.episodes.close` to an operational role; SFP closing behaviour |
| O26 | May a follow-up visit date be corrected to after the exit date? **Extended in Stage 16:** or to after the transfer date of a transfer out? | No source | Not checked: visit corrections stay allowed after an exit or a transfer out and are not compared with the exit or transfer date. New visits, assessments and treatments after an exit or transfer out are refused (enrollment ended). A transfer date may not be recorded or corrected to before the latest visit, but a later visit-date correction can still pass it | Data-quality rules |
| O27 | Relapse registration number suffix "-2" (see O12) | 2010 Ch 7 (p.65) | Not generated or validated; the number is recorded as written | O12 |
| O28 | Annex 5 register column "Discharge Outcome^" | The "^" legend did not extract from the PDF text layer (p.80) | Not used; Table 7.2 categories are used | Re-reading the printed annex |
| O29 | Same-day readmission | No source | A new OTP admission may be dated on the previous exit date (on or after the latest exit is allowed) | Data-entry rules |
| O30 | A new Episode may open before an earlier Episode's manual closure date | Stage 7 CMAM rules check only that one Episode is open at a time | OTP readmissions are checked against the latest OTP exit only; Episode opening dates are not compared with earlier closure dates | A CMAM date-consistency rule |
| O31 | The "admission before previous exit" check spans every site | Needed so that dates stay consistent for the Patient | The 400 `OTP_ADMISSION_BEFORE_PREVIOUS_EXIT` can tell a user at another site that an exit after that date exists somewhere (no record, category or site is revealed) | Privacy review |
| O32 | Non-recovered timing at exit | D2 (12 weeks, provisional) conflicts with Table 7.2 ("after four months in treatment") | Not validated at exit: staff choose `non_recovered` at any date. **Stage 18:** still not decided and still not validated. `TWELVE_WEEKS` (action `information`) quotes both D2 (12 weeks) and Table 7.2 ("four months"); it never suggests an exit category | Resolving D2 |

### Stage 16 defaults (open, implemented as the default until MO decides)

Referral and transfer between OTP sites and stabilisation care. Staff make every decision; the
system records it and keeps the data consistent. Source mapping:
[`../source_forms/NG-Transfer-Form-Annex11-Annex17-mapping.md`](../source_forms/NG-Transfer-Form-Annex11-Annex17-mapping.md).

| # | Question | Default implemented | Basis |
|---|---|---|---|
| P9 | When does a transfer end the OTP enrollment? | On the transfer date, when the transfer is recorded. The CMAM Episode stays open; no exit is created | 2010 Table 7.2 and Fig 7.1 (p.66 [57]): transfers "have not been discharged from therapeutic care"; 2016 6.1 (p.75 [85]) |
| P10 | One referral step or request-and-approve? | One step. The sending site records the transfer, or records that the caregiver refused. The receiving site does not approve or reject | Stage 16 brief |
| P11 | What may the receiving site see before the child arrives? | Only the transfer slip (`GET /api/v1/transfers/{id}`), for transfers addressed to it in status pending, not_arrived, arrived or died_in_transit. Full visibility starts with the receiving OTP enrollment, through the existing rule. `visible_patient_predicate` is unchanged. A cross-site opening writes `CMAM.TRANSFER_SLIP_VIEWED` | Stage 8 note in `backend/README.md`; Stage 16 brief |
| P12 | Can a transfer be cancelled? | Yes, while pending or not arrived. Cancelling an OTP transfer out restores the same enrollment (`CMAM.COMPONENT_ENROLLMENT_REINSTATED`). A transfer is not a discharge, so P6 (no undo of exits) still stands | Stage 16 brief |
| P13 | Is the 7-day missing-patient period enforced? | No. Staff record "not arrived". The system shows `days_since_transfer` as a plain number and the 7-day value only as guidance (`otp.missing_patient.transfer_days` in `GET /api/v1/otp/guidance/transfer`) | 2010 "Missing Patients", p.48 [39] |
| P14 | What happens after "not arrived"? | It is not final: the child can still be received or the transfer cancelled. The Episode stays open until staff close it manually (a not_arrived transfer does not block the close). No defaulter exit is created | No source gives a discharge category for a missing patient |
| P15 | What does the system record at the SC? | Arrival, and the transfer back to OTP. No inpatient_care enrollment, admission or treatment record | Inpatient care is a later stage |
| P16 | Death in transit | From OTP: an OTP exit "died" on the sending admission, dated the death, with the enrollment end moved to that date. From SC: the outcome only, no OTP exit. The Episode closes if no other enrollment is active. Applying the OTP rule to OTP → OTP transfers is part of this open question (see O35) | 2010 Table 7.2 ("during transit to SC"); 2016 7.1, p.80 [90] (a death in transit from OTP to an IPF is assigned to the OTP report) |
| P17 | Which reason lists? | To SC: the five Annex 11 criteria (`ng_transfer_reason_to_inpatient`). SC to OTP: the five Annex 17 reasons (`ng_transfer_reason_to_outpatient`), because Annex 11 prints none for that direction. More than one may be selected. OTP to OTP: free text, because no source prints a list | 2010 Annex 11 (p.89 [80]); 2016 Annex 17 (p.127 [137]) |
| P18 | Registration number after a transfer | Shown on the slip and carried by staff; the receiving OTP records its own entry. Not copied automatically, not enforced | 2016 7.5, p.83 [93]: new SAM numbers are not given (see O37) |
| P19 | HIV information on the slip | Never included automatically and never named as missing. Free text must not carry HIV status (warning in the mapping and `backend/README.md`) | O6; see O36 |
| P20 | A child sent to a facility that is not in the system | Allowed: the facility name is recorded as written. The sending site records the outcome; such a destination has no reader in the system | Stage 16 brief |

### Found in Stage 16 (open)

| # | Question | What the sources or system say | Provisional behaviour in the system | Needed before |
|---|---|---|---|---|
| O33 | Children sent to the SC before any OTP admission (triage at screening), or admitted directly to an SC | 2010 Annex 11 SC → OTP block (p.89 [80]) prints "Type of Admission: Direct / From OTP" | No Episode exists for them here. A return to OTP needs an arrived OTP → SC transfer. Until the inpatient and screening stages, an OTP admits such a child with the existing `from_stabilisation_care` sub-type and no transfer link | Inpatient and screening stages |
| O34 | No register of which facilities run an OTP or an SC | Not in the data model | Any active location may be named as a destination; the system cannot check that it runs the service. No facility-service model was added | A facility-service register |
| O35 | Which site a death between two OTPs belongs to | 2016 p.80 [90] covers only OTP → IPF; 2010 Table 7.2 covers "during transit to SC" | As for OTP → SC: the sending OTP's admission gets the "died" exit (P16) | MO decision; reporting stage |
| O36 | How HIV care information should follow a transferred child | O6 keeps HIV access narrow; the slip must not carry HIV data | Nothing HIV-related is on the slip, for any caller, and nothing says it was left out (P19) | HIV access policy (O6) |
| O37 | Registration number format differs between the guidelines | 2010 Ch 7 (p.65 [56]): LGA code / facility code / year / OTP code / serial, relapse suffix "-2". 2016 7.1 (p.78–79 [88–89]): State / LGA / facility / OTP or SC / year / child number, relapse suffix "-b". See O12 and O27 | Neither format is generated or validated; numbers are recorded as written and shown on the slip | O12 |
| O38 | A death in transit reported after staff closed the Episode manually (for example after "not arrived") | No source | **Answered by Stage 17 default P29, pending MO decision.** Stage 16 refused it (409 `TRANSFER_EPISODE_CLOSED`). Stage 17 records it on a `not_arrived` transfer: the Episode stays closed, its close date moves later only, and a later Episode refuses it (409 `TRANSFER_DEATH_NOT_ALLOWED`). Cancelling such a transfer is still refused (`CMAM_EPISODE_CLOSED`); receiving it still opens a new Episode | MO decision on P29 |
| O39 | Annex 9 monthly report from transfer data | 2010 Annex 9 (p.85 [76]): column C old cases (from outpatient or inpatient care or returned defaulters), E1–E4 exits, F transfers to inpatient or outpatient care, G = E + F. 2016 7.1: refusal of transfer is not in the monthly report | Not built. It could later be counted as: C from old-case OTP admissions (`inbound_transfer_id` or the old-case sub-types); F from transfers out with status other than refused and cancelled, excluding deaths in transit, which count in E2 (died) and not in F; refusals excluded. **Stage 20:** built as described, with the defaults P64–P80 (monthly report, `GET /reports/otp/monthly`). A death in transit is E2 at the sending site in the month of death (P68); cancelled and refused transfers count nowhere; `not_arrived` stays in F | MO review of the report (P64–P80) |

No open item concerned only legacy (Ethiopian-card) records, so D6 closed none. O17 stays open
for the Nigerian rule itself.

### Stage 17 defaults (open, implemented as the default until MO decides)

Absentees, defaulters, missing patients and home visits. Staff record every fact; the system
counts recorded facts on read and compares them with nothing. Source mapping:
[`../source_forms/NG-Follow-Up-Home-Visit-mapping.md`](../source_forms/NG-Follow-Up-Home-Visit-mapping.md).

| # | Question | Default implemented | Basis |
|---|---|---|---|
| P21 | What is an absence, and does the system detect absentees or defaulters? | An absence is a visit column with outcome "absent" (Annex 6 legend "A= absent"), recorded by staff (`POST …/absences` or the visit endpoint). The system counts recorded absences on read. It never creates an absence for a missed session, never compares a count with 2 or 3, never marks a child and never creates a defaulter exit; staff record the exit. Rule values are guidance only (`GET /api/v1/otp/guidance/follow-up`) | 2010 p.47–48 [38–39], Table 7.2; O17, O18 |
| P22 | What are "consecutive absences"? | The number of distinct dates with outcome absent or defaulter after the last attended date (latest of the admission date and visits not recorded as absent, defaulter or died). A date with an attended visit counts as attended. It restarts with each OTP admission | Stage 17 brief, Section 6 |
| P23 | Defaulter-Confirmed versus Defaulter-Unconfirmed | Staff enter `defaulter_confirmed_on`, the date the child was known to be alive. A date means confirmed; none means unconfirmed. Table 7.2 keeps one category, "defaulter". Nothing fills the date automatically, not even a home visit finding the child alive | 2016 7.1 (p.80 [90]); 2010 Table 7.2 |
| P24 | A defaulter later found to have died | The defaulter exit stays. A separate death report is added (`learned_on`, optional `died_on`, cause, home-visit link); it can be withdrawn and recorded again. It keeps the facts for the 2016 "change of category section". Correcting an exit recorded in error (defaulter → died) stays an exit PATCH | 2016 7.1 (p.80 [90]), 7.5 (p.83 [93]); 2010 p.69 [60] |
| P25 | Which admissions may have a home visit? | Any OTP admission, whatever its state (active, exited, transferred) | 2010 p.29 [20] lists defaulting, death and missing patients among the reasons |
| P26 | Do volunteers use the system? | No. A user with permission records the volunteer's or worker's name and what they reported. No volunteer register (O5) | 2010 p.29 [20] |
| P27 | Who follows up a missing patient? | The site holding the OTP admission the child was sent from (it holds `transfers.read` at the origin and the home-visit permissions there). The destination still sees only the slip (P11) | 2010 "Missing Patients", p.48 [39]; P11 |
| P28 | What does a home visit change? | Nothing else: no enrollment, exit, transfer, visit or Patient. When the child is reported dead the response says which record staff may need next (a hint computed on read, never stored or audited) | Stage 17 brief |
| P29 | A death reported after a not-arrived transfer's Episode was closed manually (O38) | Recorded. The Episode stays closed; its close date moves to the date of death only when the death is later than the closure. Refused when the Patient has a later Episode (409, revealing nothing). Server-set marker `death_recorded_after_closure` | O38; 2016 7.1 (p.80 [90]): deaths in transit count |
| P30 | May the date of death precede recorded absences? | Yes. For the "died" exit category the date is compared only with visits not recorded as absent or defaulter. Other categories keep the Stage 15 rule | A child may have died during the absences (2010 p.48 [39], p.69 [60]) |

### Found in Stage 17 (open)

| # | Question | What the sources or system say | Provisional behaviour in the system | Needed before |
|---|---|---|---|---|
| O40 | 3 consecutive visits (2010) or 3 consecutive weeks / 21 days (2016), especially for a child on 2-weekly visits (2010 p.48 [39]) | They give different answers once visits are not weekly: three missed 2-weekly visits span 6 weeks | Neither is evaluated; staff decide. The attendance facts give both a count of recorded absences and `days_since_last_attended` | MO decision; any automatic detection |
| O41 | Should the system hold an expected-visit calendar (session days, 2-weekly schedules)? | 2010 p.47 [38] "each OTP session"; p.48 [39] "allow 2 weekly visits" | No calendar: a missed session is not known unless staff record an absence. A count of 0 does not mean the child attended | A scheduling stage |
| O42 | Who follows up a child after arrival at the SC? | 2010 p.29 [20] lists "Children recently transferred from stabilisation care to OTP or vice versa"; inpatient care is not in the system | The sending OTP admission may have a home visit with reason `recent_transfer` (P25); no SC records exist | Inpatient stage |
| O43 | Neither reason list prints "other" | 2010 p.29 [20] (six reasons) and p.48 [39] (ten factors) | No "other" value is seeded; free text goes in the request note or findings | MO decision on extending the lists |
| O44 | A child admitted again while a death report is active | Possible when the report was wrong or the child was another child | The admission is not blocked; staff withdraw the report. A report is refused once an OTP or SFP admission dated on or after the exit date exists | MO decision; data-quality review |
| O45 | How the 2016 "change of category section" could be counted | 2016 7.1 (p.80 [90]), 7.5 (p.83 [93]) | Not built. It could later count the original exit in the month of `exit_date` and the change in the month of `learned_on` (died) or `defaulter_confirmed_on` (confirmed). **Stage 20 (P72):** built as a separate section "Changes to earlier reports": exits of an earlier month confirmed alive in this month, and active death reports learned in this month. E3 and the rates do not change; a withdrawn death report does not count | MO review of P72 |
| O46 | Audit of death-report corrections | The audit trail must not reveal that a child died | `OTP.EXIT_FOLLOW_UP_CORRECTED` carries ids only, without changed field names (they would name `died_on` or the cause). Home-visit corrections carry field names (`child_status` names the field, not its value) | Privacy review |

### Stage 18 defaults (open, implemented as the default until MO decides)

Advisory warnings and weight-for-height. The system compares recorded OTP data with the
provisional rule values and shows the result on read. Staff decide; a warning never records,
changes, blocks or requests anything. Source mapping:
[`../source_forms/NG-Warnings-WFH-mapping.md`](../source_forms/NG-Warnings-WFH-mapping.md).

| # | Question | Default implemented | Basis |
|---|---|---|---|
| P31 | Are warnings stored, acknowledged or audited? | No. They are computed on every read of `GET /api/v1/otp/admissions/{id}/warnings`; nothing is stored, no acknowledgement exists, and the read writes no audit event. See O55 | Stage 18 brief |
| P32 | Does the system compute a numeric weight-for-height z-score? | No. It gives a band from the printed table. A recorded z-score (`wfh_value`) stays as written and is only compared with the band (P46) | Stage 18 brief |
| P33 | Which weight-for-height table? | 2010 Annex 14, by sex (boys p.95 [86], girls p.96 [87]), seeded as rule values `classification.wfh_table.boys` / `.girls`. The 2016 unisex table (Annex 2) is documented, not used. See O47 | Source authority order |
| P34 | Height rounding and band limits | Height rounded to 0.1 cm (half up), then to the nearest 0.5 cm as 2016 p.11 [21] prints (.1, .2 down; .3, .4, .6, .7 to .5; .8, .9 up). ≤ 84.5 cm uses the length part, ≥ 85 cm the height part. "Below -3" means weight strictly below the printed "< -3" weight; "above -2" means strictly above the printed "< -2" weight; equal to it is `at_minus_2`. Outside 55–115 cm after rounding: no band. Never extrapolated | 2016 p.11 [21]; Annex 14 |
| P35 | What is "weight loss at N visits" and "static weight at N visits"? | Loss at N visits = N decreases in a row between consecutive weighed entries up to the latest (N + 1 weights). Static at N visits = N equal weights in a row up to the latest. The admission is visit 1 (Annex 6 "by the 4th visit"). Absences are not entries and do not interrupt a run; an attended visit without a weight is skipped and flagged | Table 4.13, Table 4.14; Annex 6 |
| P36 | Tolerance for "static weight" | None: 6.5 and 6.500 are equal; 6.5 and 6.6 are not. See O50 | No source |
| P37 | Weight loss while oedema is reducing | Still shown, with flag `possible_oedema_loss` when any oedema grade is recorded in the window; `LOW_WEIGHT_GAIN` then becomes `information`, not `investigate` | 2010 p.45 [36] (sooner discharge with oedema) |
| P38 | How is "no oedema" recorded? (O16) | Value `no_oedema` "No oedema" in `ng_otp_oedema_grade`. Blank means not recorded and is never read as "no oedema" | 2010 Fig 3.2 p.32 [23] |
| P39 | What is "week 3"? | 3 full weeks (21 days) after this OTP admission; counted from this admission also for a child transferred in, and the response says so. See O51 | Table 4.14 |
| P40 | The 4-week rule (p.47 [38]) | Information only (`FOUR_WEEKS`), quoting p.45 (~8 weeks) and p.47 (4 weeks); never a referral warning. See O49 | O24 |
| P41 | Discharge | No "can be discharged" statement. `DISCHARGE_CRITERIA` lists each Table 4.16 criterion for the ticked admission criteria as met / not_met / cannot_be_checked; sustained weight gain and clinically well are always `staff_judge`. Never names an exit category (P1) | Table 4.16; P1 |
| P42 | Which temperature and respiratory limits? | Table 3.2 (axillary 38.5 / 35.5) for the admission assessment; Table 4.14 (39 / 35, no site) for follow-up visits. The card records no site; the message says so. See O53 | Table 3.2; Table 4.14 |
| P43 | RUTF appetite test results that warn | Poor and Refused; the message gives the recorded word | Table 4.14 "Failed appetite test" |
| P44 | Are absences evaluated? | No. Listed under `not_covered`; the attendance view shows the facts (P21) | P21 |
| P45 | Who sees the warnings? | Anyone who may read the admission's visits (`otp.visits.read` in scope). A check that needs data the caller may not read (assessment, treatments, transfers) is listed as `not_visible` with the check code only | Stage 18 brief |
| P46 | A recorded value disagrees with the measurements (O4) | The recorded value stays as written; a `record_check` item shows the difference (`WEIGHT_TICK_DIFFERS`, `WFH_DIFFERS` with a 0.05 rounding allowance, `CRITERION_TICK_DIFFERS`, `RESPIRATION_BAND_DIFFERS`) | O4 |

### Found in Stage 18 (open)

| # | Question | What the sources or system say | Provisional behaviour in the system | Needed before |
|---|---|---|---|---|
| O47 | 2010 sex-specific WFH tables or the 2016 unisex table? | 2010 Annex 14 (p.95–96 [86–87]): boys and girls, length to 84.5 cm, height from 85 cm. 2016 Annex 2 (p.94–97 [104–107]): one table "derived from the WHO boys' standards", length to 86.5 cm (position changes at 87 cm, 2016 p.9–10 [19–20]), recommended for all children. For girls the unisex table puts more children below -3: a girl of 80.5 cm and 7.9 kg is `minus_3_to_minus_2` on the 2010 girls table (7.9 is the printed "< -3" weight) and below -3 on the boys / unisex weights (8.3) | 2010 tables by sex (P33). The 2016 table is not seeded | MO decision |
| O48 | Is a weight equal to the printed "< -3" weight severe? | 2010 Fig 3.2 prints "< -3 Z" for SAM and "> -3 and < -2" for MAM (O2), so exactly -3 falls in neither. 2016 Table 4 (p.11 [21]): "< -3" SAM, "≥ -3 to < -2" MAM | Not severe: band `minus_3_to_minus_2` (P34) | MO decision |
| O49 | 4 weeks (p.47 [38]) or ~8 weeks (p.45 [36])? | p.45: discharge after about 8 weeks (sooner with oedema). p.47: a child not responding after 4 weeks is transferred | Both quoted in an `information` item (P40); neither is a referral warning | MO decision |
| O50 | Tolerance for "static weight" | Scales round differently; no source gives a tolerance | No tolerance (P36) | MO decision |
| O51 | Weeks since admission for a transferred child | Table 4.14 counts weeks in OTP; a child transferred in has an earlier admission elsewhere | Counted from this OTP admission (P39) | MO decision |
| O52 | Stricter criteria for a child returned from inpatient care | 2016 6.2 (p.76 [86]): back to inpatient care when the child does not gain weight over 2 weeks, loses weight between two measurements, loses appetite or develops oedema | Not evaluated; the 2010 checks apply to every child. `FROM_SC_FIRST_WEEK` only covers the home visit in the first week (Table 4.13) | MO decision |
| O53 | Temperature measurement site | Table 3.2 (p.33 [24]) prints axillary ≥ 38.5 / < 35.5 and rectal ≥ 39 / < 36; Table 4.14 (p.46 [37]) prints > 39 / < 35 without a site. The card records no site | P42; the rectal limits are not seeded | MO decision; card change |
| O54 | WFH discharge criterion -2 or -1.5 Z? | 2010 Table 4.16: "WFH > -2 SD". 2016 Annex 2 note (p.97 [107]): discharge at -1.5 Z | -2 (above_minus_2) as printed in 2010 | MO decision |
| O55 | Should warnings be stored or acknowledged for supervision? | No source | Not stored (P31) | A supervision stage |
| O56 | Reading Table 4.16 | As printed (p.48 [39]): MUAC admissions an empty bullet, "MUAC >12.5cm (for 2 consecutive weeks)", "Sustained weight gain", "Clinically well"; oedema admissions "MUAC > 12.5cm" and "No oedema for 2 consecutive visits", clinically well; WFH admissions "MUAC >12.5cm and WFH > -2 SD for 2 consecutive visits", clinically well. The brief listed fewer criteria; the PDF wins | Each printed criterion is listed: MUAC row MUAC at the last `otp.discharge.consecutive_visits` (2) attended entries (the MUAC row prints weeks, the others visits; equal for weekly visits); oedema row MUAC at the latest entry; WFH row MUAC and WFH at the last 2 entries; sustained weight gain only in the MUAC row; the empty bullet is ignored | MO decision |
| O57 | Annex 6 mark "*" (below admission weight) | Printed at visits 3 and 5 only (p.82 [73]); "**" at visit 4 | Applied from visit 3 onward (`otp.card.below_admission_weight_from_visit` = 3) | MO decision |
| O58 | Weight-gain formula | Table 4.12 footnote (p.44 [35]): 35–100 g/kg/week; "5 kg × 35 = 175 g" | Gain between the last two weights, in grams per kg of the earlier weight per 7 days | MO decision |
| O59 | Marasmic kwashiorkor oedema grade | Fig 3.2 footnote (p.32 [23]) prints "oedema of any grade (+++)" | Any grade (+, ++, +++) with severe MUAC or WFH on the same entry | MO decision |

### Stage 19 defaults (open, implemented as the default until MO decides)

The OTP web front end (`frontend/`). The backend stays the authority for every rule: the front
end shows what the server returns and never decides, calculates a clinical result or repeats a
threshold. Screen list: [`../design/screens.md`](../design/screens.md).

| # | Question | Default implemented | Basis |
|---|---|---|---|
| P47 | One app or three (public, field, admin)? | One app in `frontend/`. The layout adapts to the screen, and permissions decide what is shown | Stage 19 brief; V1 guide named three |
| P48 | Which administration screens? | Sites only: list, add, rename. No screens for staff, roles, reference data, audit or rule sets | Stage 19 brief |
| P49 | How does the user say where they are working? | A "Working at" choice, kept on the device by location id only. It fills in the site on new records and filters lists. "All sites" is possible | Stage 19 brief |
| P50 | How is MUAC typed? | In whole millimetres, with the value in cm shown beside it. "11.4" is refused with "Enter millimetres, for example 114". Never converted silently. See O64 | Card prints cm; the API stores `muac_mm` |
| P51 | What does the form do with weight-for-height? | Shows the band from `GET /otp/weight-for-height` beside the measurements. It does not fill the z-score or tick a criterion. The z-score written on the card stays an optional field | P32, P46 |
| P52 | Must staff acknowledge warnings? | No. They are shown on the child's OTP page and after each saved visit. They never block (P31) | P31 |
| P53 | Is unsaved work kept after a reload or power cut? | No. Patient data is not stored on the device. The app warns before unsaved work is left. See O61 | Privacy |
| P54 | How are HIV fields shown? | In their own section, closed by default, only when the server sends `hiv_status_visible: true`. Never in lists, summaries, titles or messages | Privacy |
| P55 | What does the demo say about offline? | A "Features in development" page lists it. No service worker, no offline storage | Stage 19 brief |
| P56 | Language | English. All text in one place (`frontend/src/text`), so that Hausa and other languages can be added. See O65 | Stage 19 brief |
| P57 | Printing (slip, card) | Not in this stage. See O66 | Stage 19 brief |
| P58 | SFP | No SFP screens. An SFP enrollment in a child's history is shown as one plain line | Stage 19 brief |
| P59 | Automatic sign-out on a shared device | None. The session lasts up to 14 days, as on the server. "Sign out" is always easy to reach. See O60 | Stage 19 brief |
| P60 | A second visit on the same date | Allowed by the server. The app shows the existing visit first and asks the user to confirm | Stage 19 brief |
| P61 | How is a saved record corrected? | The form opens with the saved values. Only changed fields are sent, with the record's exact `expected_updated_at`. If someone else saved first, each field both people changed is shown with "Your value" and "Saved now", and nothing is chosen for the user | Stage 19 brief |
| P62 | What happens on a double tap of Save? | The record is saved once. A second press while a save is being sent is ignored, on every save in the app | Stage 19 brief |
| P63 | Do the exit and transfer forms choose anything? | No. No exit category, transfer type or reason is selected in advance. A summary of what the save will do (for example, that OTP care ends) is shown before an exit or transfer is saved. The server decides whether the category fits the record | Stage 19 brief |

### Found in Stage 19 (open)

| # | Question | What the sources or system say | Provisional behaviour in the system | Needed before |
|---|---|---|---|---|
| O60 | Automatic sign-out on shared devices | Facility devices may be shared | None (P59) | Field deployment |
| O61 | Keeping unsaved work after a power cut | Storing it on the device would put patient data at rest | Not kept (P53) | Offline stage |
| O62 | A facility OTP / SC register | See O34 | Any active location may be chosen | A facility-service register (O34) |
| O63 | Search by caregiver phone | The patient search does not take a phone number | Search by name, sex, date of birth and registration site only | A search change in the API |
| O64 | MUAC in mm or cm on screen | The card prints cm; staff may type either | mm with cm beside it (P50) | MO decision |
| O65 | Other languages | Hausa and other local languages may be needed | English only (P56) | A translation stage |
| O66 | Printing the transfer slip | Annex 11 / 17 is a paper slip | No printing (P57) | MO decision |
| O67 | Account activation and password reset without email | Many facilities have no email | Accounts are set up by an administrator script | An account-management stage |
| O68 | Visit due dates | See O41 | Not shown | A scheduling stage (O41) |
| O69 | Programme logo and colours | The V1 guide gives neutral tokens only | Neutral teal and slate, no logo | Programme decision |

### Stage 20 defaults (open, implemented as the default until MO decides)

The national monthly CMAM report (2010 Annex 9, p.85 [76]; Annex 10, p.86–87 [77–78]) and the
overview dashboard. The backend counts; the front end shows what it sends. Mapping of every
printed cell: [`../source_forms/NG-Monthly-Report-Annex9-Annex10-mapping.md`](../source_forms/NG-Monthly-Report-Annex9-Annex10-mapping.md).

| # | Question | Default implemented | Basis |
|---|---|---|---|
| P64 | Is a report stored, submitted or locked? | No. It is calculated on every read from the records as they are now. The page says when it was calculated, and that later corrections change earlier months. See O70, O71 | Stage 20 brief |
| P65 | Which date puts a record in a month? | The date of the event (`enrolled_on`, `ended_on`, `learned_on`, `defaulter_confirmed_on`, visit date, exit date, HIV test date), never the date of entry. Calendar months; "today" is the UTC date | Stage 20 brief |
| P66 | 6–59 months or other? | The recorded `age_months` at admission: 6 to 59 inclusive is B1, any other recorded age is B2. No age is calculated from a date of birth | Annex 9 B1/B2 |
| P67 | Admission without category, or new case without age | Counted in D and shown as "Not classified", beside B1, B2 and C, with a list of the children. Never guessed, never dropped. The sub-type alone gives the category (`ENTRY_SUBTYPE_CATEGORY`) | Stage 20 brief |
| P68 | Death in transit | E2 at the sending site, in the month of death. Not in F | 2016 p.79–81 [89–91] |
| P69 | Transfers between two OTPs in one LGA | In F at one site and in C at the other. An LGA or State report is the sum of its sites, as in Annex 10. A child on the way is in no site's total | Annex 10 |
| P70 | Rates | Each of E1–E4 divided by E1+E2+E3+E4. Transfers are never in the denominator. No discharges: no rate ("No discharges", never 0 %). Always with the count: "33.3 % (1 of 3)". Rounded half up to one decimal. OTP only: inpatient outcomes are not included (see O74) | 2010 p.68–69 [59–60] |
| P71 | Targets | From the rule values `reporting.target.*`, with their provisional status. The exact ratio is compared, not the rounded percentage. Words: "Meets the target", "Does not meet the target". No target for non-recovered | 2010 Table 7.3; O19 |
| P72 | Later news about defaulters | A section "Changes to earlier reports": exits from an earlier month confirmed alive in this month (`defaulter_confirmed_on`), and active death reports learned in this month (`learned_on`). E3 and the rates do not change. See O45 | 2016 7.1, 7.5 |
| P73 | RUTF | Consumption = sachets recorded as given: `rutf_sachets_dispensed` by visit date plus `discharge_rutf_sachets` by exit date. Boxes use `otp.rutf.sachets_per_carton`. Stock at the start, received and stock at the end say "Not in the system yet", never 0. The number of attended visits with no sachets recorded is shown beside it. See O72, O73 | Annex 9 RUTF block |
| P74 | HIV totals | By test date and result, a child once per test date and result. In a closed section, only for a caller with `otp.hiv_status.read` at the chosen place; otherwise the fields are absent. No list of children. Printed only when the user ticks "Include HIV totals". Results without a test date for admissions of the month are shown as "no test date". See O77 | Annex 9; privacy |
| P75 | Which places? | One site, any ward, LGA or State, or all places the caller may see. Rows: all places by State; a State by LGA; an LGA and below by site. A record made directly on an LGA or ward is a row of its own | Annex 10 |
| P76 | Permission | New permission `reports.read`, granted to `system_administrator` only | Stage 20 brief |
| P77 | Can a number be opened? | Yes, except HIV: a list of the children behind it. It also needs `otp.admissions.read`; deaths, other exits and their changes also need `otp.exits.read`; transfers also need `transfers.read` | Stage 20 brief |
| P78 | Paper and files | A print view in the layout of Annex 9, printed by the browser. No Excel or CSV file (O79) | Stage 20 brief |
| P79 | Weekly tally sheet (Annex 8) | Not built. The counting function takes a start and an end date, so that weeks can be added (O78) | Stage 20 brief |
| P80 | Is a report late? | Never stated. The guideline's sending date for the level (5th, 10th or 15th of the next month, `reporting.deadline_day.*`) is shown as information | 2010 Figure 7.2 |

### Found in Stage 20 (open)

| # | Question | What the sources or system say | Provisional behaviour in the system | Needed before |
|---|---|---|---|---|
| O70 | Submitting and locking a monthly report, and who approves it | Figure 7.2 sends the report up the chain by set days; the system has no submission | Calculated on every read (P64) | A reporting workflow stage |
| O71 | Corrections after a report was sent | A corrected exit date or death in transit changes the earlier month | Earlier months change; the page says so (P64) | O70 |
| O72 | RUTF given on the admission day has no field | The admission form has no sachets field | Counted only if recorded on a visit; the page says so (P73) | MO decision; a form change |
| O73 | Which RUTF record is right when the last visit and the exit both carry sachets | Both are optional fields | Both are counted (can be twice); the mapping document says so | MO decision |
| O74 | Combining OTP and stabilisation care outcomes in the rates | 2010 p.69 combines them | OTP only (P70); no inpatient module | An inpatient stage |
| O75 | Which facilities run an OTP | See O34. Annex 10 "number of OTP sites functional" and "reports received" need it | "Sites with OTP records in this month" is shown instead, with what it means | A facility-service register (O34) |
| O76 | Does today's national form (DHIS2/NHMIS) still match the 2010 Annex 9? | Only the 2010 form is in the repository | The 2010 Annex 9 layout | Programme confirmation |
| O77 | Who may see HIV totals | A count of 1 in a small site can point to one child | `otp.hiv_status.read` at the place; closed; not printed by default (P74) | MO / data-protection decision |
| O78 | The weekly tally sheet, quarterly and annual reports | Annex 8; Figure 7.2 (federal quarterly) | Not built (P79) | A reporting stage |
| O79 | An Excel or CSV file | Partners may ask for one | None (P78) | Programme decision |

