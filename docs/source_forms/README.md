# Source forms and guidelines

Every file in this folder is listed here. The source documents (PDFs) are reference copies and
must not be edited; a test checks the SHA-256 of each one. Mapping documents explain how a source
maps to the CMAM-DHRS data model.

## Authority

The project is built for Nigeria only (decision register D4, D6). Use the sources in this order
(D5):

1. FMoH *National Operational Guidelines for CMAM* (2010) and its annexes.
2. FMoH *National Guidelines for Inpatient Management of SAM* (2016), for inpatient matters.
3. Nigerian state or sector SOPs, such as the NE Nigeria Simplified Approaches SOP (2022), only
   where they apply.
4. Never fall back to the removed Ethiopian card or to generic practice. Record unanswered
   questions as open decisions in
   [`../decisions/clinical-decision-register.md`](../decisions/clinical-decision-register.md).

## Nigerian sources (authoritative)

| File | What it is | SHA-256 | Used for |
|---|---|---|---|
| `NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf` | Federal Ministry of Health Nigeria, *National Operational Guidelines for Community-Based Management of Acute Malnutrition*, August 2010 | `298907cfcc273cebbe537c14b358fd320762b65af6922d3214c9bd62e5494ab0` | The OTP card (Annex 6), the OTP routine medicines summary (Annex 7), the `ng_fmoh_cmam_2010` rule set, and from Stage 16 the transfer rules (Table 4.2, Table 4.14 and note, Table 4.15, "Missing Patients", Table 5.2, Ch 7, Table 7.2) and the Annex 11 referral form (`ng_transfer_reason_to_inpatient`), and from Stage 17 the follow-up passages (p.29, Table 4.13, p.45–48, Ch 7, Annex 13) and the two reason sets `ng_home_visit_reason` and `ng_non_attendance_reason` |
| `NG-FMoH-Inpatient-SAM-Guidelines-2016.pdf` | FMoH *National Guidelines for Inpatient Management of Severe Acute Malnutrition*, 2016 | `3763a7eba82d57d75e7c3c8c9ce0a45bcb4aa82f6d5008d8ca04b8f3a8a1ceb2` | Cross-checking classification boundaries (decision register O1, O9). From Stage 16 also the transfer rules: 6.1–6.2 (p.75–76 [85–86]), the 7.1 definitions (p.78–81 [88–91]), 7.5 (p.83 [93]) and the Annex 17 internal transfer form (p.127 [137]). Annex 17 is the source of the `ng_transfer_reason_to_outpatient` labels; nothing else is seeded from it. From Stage 17, 4.2.6 (p.65 [75]) and the 7.1 Defaulter-Confirmed / Unconfirmed definitions (p.80 [90]); nothing is seeded from them. The Stage 14 brief named a `.txt` copy; the repository holds this PDF |
| `NG-NE-Simplified-Approaches-SOP-2022.pdf` | NE Nigeria *Simplified Approaches for the Treatment of Acute Malnutrition*, SOP, 2022 | `84d06da4d5e8ba6257f569c9e2202483362f313bc954879c1b3fa31c56e5b482` | Cross-checking boundaries (O1, O2). Simplified approaches are not seeded (O21) |
| `NG-OTP-Card-Annex6-mapping.md` | Stage 14 mapping of the Nigerian OTP card (2010 Annex 6) and Annex 7, plus the Stage 15 exit mapping (Table 7.2, Annex 5, Annex 9) | changes with edits | The only OTP form version, `ng_fmoh_2010_annex6_otp_card` |
| `NG-Transfer-Form-Annex11-Annex17-mapping.md` | Stage 16 mapping of the transfer forms: 2010 Annex 11 (both blocks) and 2016 Annex 17, read from rendered page images | changes with edits | `component_transfers`, `component_transfer_reasons` and the transfer slip |
| `NG-Follow-Up-Home-Visit-mapping.md` | Stage 17 mapping of the follow-up passages: 2010 p.29, Table 4.2, Table 4.13 and "Home Visits", p.47–48, Ch 7, Annex 6 legend and footnotes, Annex 13; 2016 4.2.6, 7.1, 7.5 | changes with edits | Absences, attendance facts, `otp_home_visits` and its reason sets (`ng_home_visit_reason`, `ng_non_attendance_reason`), `defaulter_confirmed_on`, `otp_exit_follow_up_reports` |
| `NG-Warnings-WFH-mapping.md` | Stage 18 mapping of the advisory warnings and weight-for-height: 2010 Table 3.2, Figure 3.3, Tables 4.1, 4.12 (footnote), 4.13, 4.14, 4.16, Annex 6 marks "*" and "**", Annex 7 (vitamin A), Annex 14 (both tables); 2016 p.9–11 and Annex 2 (documented, not used) | changes with edits | `GET /api/v1/otp/weight-for-height`, `GET /api/v1/otp/admissions/{id}/warnings`, rule values `classification.wfh_table.*` and the Stage 18 `otp.*` values, `ng_otp_oedema_grade.no_oedema` |

Page references in the mapping and the register give the printed page first and the PDF page in
brackets, for example "p.36 [27]".

## Removed sources

On 2026-12-20 the MO decided (decision register D6) to remove the Ethiopian OTP card from the
system completely: CMAM-DHRS is built only for Nigeria and no deployed record depended on it. In
Stage 15 these files were deleted from this folder:

| File | What it was |
|---|---|
| `OTP-Treatment-and-Follow-up.pdf` | Ethiopian OTP Treatment and Follow-up Card (SHA-256 `9121404a35dfc01240da96c0db232af1528d64ccbefac6d2d0be35669c44e91d`) |
| `OTP-Treatment-and-Follow-up-mapping.md` | Stage 12 mapping of the card's admission page |
| `OTP-Follow-up-Stage13-mapping.md` | Stage 13 mapping of the card's follow-up page |

The last commit that contains them is `8fe71f6` ("stage 14"); use `git show 8fe71f6:<path>` to
read them. They are not a source for any field, value or rule.

## Adding a source

1. Add the file under a name that starts with its country or organisation code (`NG-...`).
2. Add a row above with its SHA-256 (`sha256sum <file>`) and what it is used for.
3. Add its checksum to the test in `backend/tests/unit/test_clinical_rules_isolation.py`.
4. Record any conflict with an existing source in the decision register before using it.
