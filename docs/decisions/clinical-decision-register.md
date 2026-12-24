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
| O1 | **MAM MUAC upper boundary:** < 125 mm or ≤ 125 mm? | 2010 Table 3.1 (p.31 [22]): "11.5 – 12.5 cm" yellow, "> 12.5 cm" green. 2010 Fig 3.2 (p.32 [23]): "> 11.5 cm and < 12.5 cm". 2016 Table 2: "11.5 - < 12.5 cm". SOP 2022: "≥ 11.5 - < 12.5 cm" | Rule `classification.mam.muac_range_mm` (all components) = [115, 125), PROVISIONAL, with all four readings in its notes. Nothing evaluates it | Stage 17 (classification) |
| O2 | **MAM MUAC lower boundary and WFH MAM range inclusivity** | 2010 Fig 3.2: MUAC "> 11.5" and WFH "> -3 and < -2" (both exclusive), so exactly 115 mm or exactly -3 falls in no class. SOP 2022: "≥ -3" | MUAC: [115, 125). WFH: seeded as printed in 2010, (-3, -2) exclusive. Both PROVISIONAL with notes | Stage 17 |
| O3 | Requiredness of OTP assessment, treatment and visit fields | The card marks no field mandatory | Only identity, date and linkage fields are required | Any requiredness validation |
| O4 | Should "weight loss" and "no change in weight" later be derived from weights or stay as recorded? | Card prints Y/N rows plus footnotes "*" and "**" | Stored as written (`weight_loss`, `no_weight_change`) | Stage 17 |
| O5 | Representation of the community health worker (card footer) | No CHW/volunteer register exists in the system | Free text `community_health_worker_name` on the admission | A volunteer register |
| O6 | HIV status access policy: who may read and record HIV test, ART and cotrimoxazole prophylaxis | 2010 p.41 [32] mentions HIV/TB awareness only | Separate permission `otp.hiv_status.read`, granted only to `system_administrator`; fields omitted for others | Granting to any operational role |
| O7 | Who may approve a clinical rule set or value | none | Permission `clinical_rules.approve`, granted only to `system_administrator` | Any approval |
| O8 | Does the 2020 national IMAM update change any 2010 value? | Not available in the repository | All seeded values PROVISIONAL | Approving `ng_fmoh_cmam_2010` |
| O9 | Inpatient admission criteria | 2016 Table 1 (PDF p.16) is legible in the PDF (it was not in the earlier text copy). Not seeded: inpatient care is out of scope | none | Inpatient stage |
| O10 | SFP/TSFP protocol and forms | The 2010 guideline does not define MAM treatment | SFP parked; no SFP rule values | SFP stage |
| O11 | Amoxicillin frequency and duration | Conflict: Annex 7 "3×/day for 7 days or 2×/day for 5 days"; Table 4.5 (p.39 [30]) "three times daily for 5 days"; p.38 [29] "5 days (2 times per day)" | Not seeded; amoxicillin recorded as written | Stage 17 (advisory) |
| O12 | Registration number format | 2010 Ch 7 (p.65 [56]): LGA code / facility code / year / OTP code / serial 0-9999, relapse suffix "-2" | Recorded as written; format seeded as text, not enforced | Any generation or validation |
| O13 | Meaning of the "Readmission" tick on the Nigerian card | Not defined | Stored as ticked (`card_readmission`). Stage 15 default **P5**: all card ticks are record-only; the lifecycle uses the entry category/sub-type and the readmission link | MO decision on P5 |
| O14 | Respiration rate band boundaries (exactly 50 or 40) | Card prints "< 50 / > 50" and "< 40 / > 40" | Band stored as ticked; count stored separately; no derivation | Stage 17 |
| O15 | Single or multiple choice for Eyes, Mouth, Lymph nodes and Skin changes | Card layout does not say | Single choice | Data-entry design |
| O16 | Oedema-negative value at follow-up | Card prints + / ++ / +++ only | Blank = not recorded | Stage 17 |
| O17 | Defaulter definition (confirm the Nigerian rule) | The Ethiopian definition (2 absences + home visit) no longer applies (D6). Nigerian: 3 consecutive absences (Table 7.2, p.66 [57]; p.48 [39]) | Nigerian definition seeded (`otp.defaulter.consecutive_absences` = 3) | Stage 17 |
| O18 | Home-visit trigger unit: "2 consecutive weeks" | 2010 p.48 [39] says weeks; Table 4.13 says "absences" | Seeded as 2 weeks (`otp.absence.home_visit_after_consecutive`; the brief listed 2 visits, the PDF wins) | Stage 17 |
| O19 | Performance targets are strict inequalities | Table 7.3 (p.69 [60]): Recovered > 75 %, Default < 15 %, Died < 10 % | Seeded as comparisons (>, <) (`reporting.target.*`) | Reporting stage |
| O20 | Physical address of the child/caregiver | Card asks for it; no address field exists | Gap; not stored | Identity data model change |
| O21 | Simplified approaches (SOP 2022): expanded MUAC, MUAC-band RUTF dosing, 2- and 4-week visits, CHW-led treatment | SOP 2022 (NE Nigeria) | Not seeded. The rule set model leaves room (population, component, separate rule sets per family and date) | A simplified-approaches stage |
| O22 | Does a PROVISIONAL rule set count as "in force" for the one-set-per-family rule? | No source; governance question | Yes: provisional and approved sets both count, so `ng_fmoh_cmam_2010` must be retired before another set of the `ng_fmoh_cmam` family with overlapping dates can be approved | Approving any second set |
| O23 | Rule set `effective_from` for the 2010 guideline | The PDF is dated August 2010; no day is printed | `2010-08-01`, as set by the Stage 14 brief | Approving `ng_fmoh_cmam_2010` |
| O24 | Referral for lack of progress: "4 weeks" (p.47 [38]) beside the Table 4.14 "week 3" checks | Both printed; they describe different triggers | Both seeded as written (`otp.refer_sc.no_progress_weeks` and the `otp.refer_sc.criteria` rows) | Stage 17 |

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
| O26 | May a follow-up visit date be corrected to after the exit date? | No source | Not checked: visit corrections stay allowed after an exit and are not compared with the exit date. New visits after an exit are refused (enrollment ended) | Data-quality rules |
| O27 | Relapse registration number suffix "-2" (see O12) | 2010 Ch 7 (p.65) | Not generated or validated; the number is recorded as written | O12 |
| O28 | Annex 5 register column "Discharge Outcome^" | The "^" legend did not extract from the PDF text layer (p.80) | Not used; Table 7.2 categories are used | Re-reading the printed annex |
| O29 | Same-day readmission | No source | A new OTP admission may be dated on the previous exit date (on or after the latest exit is allowed) | Data-entry rules |
| O30 | A new Episode may open before an earlier Episode's manual closure date | Stage 7 CMAM rules check only that one Episode is open at a time | OTP readmissions are checked against the latest OTP exit only; Episode opening dates are not compared with earlier closure dates | A CMAM date-consistency rule |
| O31 | The "admission before previous exit" check spans every site | Needed so that dates stay consistent for the Patient | The 400 `OTP_ADMISSION_BEFORE_PREVIOUS_EXIT` can tell a user at another site that an exit after that date exists somewhere (no record, category or site is revealed) | Privacy review |
| O32 | Non-recovered timing at exit | D2 (12 weeks, provisional) conflicts with Table 7.2 ("after four months in treatment") | Not validated at exit: staff choose `non_recovered` at any date | Resolving D2 / Stage 17 |

No open item concerned only legacy (Ethiopian-card) records, so D6 closed none. O17 stays open
for the Nigerian rule itself.
