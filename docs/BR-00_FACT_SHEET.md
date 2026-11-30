# BR-00 — Fact sheet of AMEXIO's dossier 100101 (Jan de Vries)

Every value printed in AMEXIO's five mock PDFs and in `import.xml` for
employee 100101, with its source and the place that holds it.

- **Case:** `case_model/fixtures/demo_cases/amexio_example/100101` (case model v2.2).
- **Kind:** *stored* = a fact in the case (one copy); *derived* = computed from
  stored facts by a rule, never stored; *constant* = the same text in every
  dossier; *export* = only in `import.xml`, made by the export (Stylianos);
  *gap* = no place yet.
- **Path** = the fact path that `fill_text` resolves (`fact_paths(case)`).
  Printed formats are checked with `fill_text` on the reference case: `40`,
  `EUR 4.350` (`eurGrouped`), `EUR 4350` (`eurPlain`), `20-02-2026` (`date`),
  `September 2026` (`monthYear`), `2 days` (`days`).
- Rows marked (G) were written by Giulia; the others follow the same logic.

Made on 30 Nov 2026 from the files AMEXIO gave the team (not committed: they
are AMEXIO's).

## 1. Values on every PDF

| File | Printed value | Kind | Path or rule |
|---|---|---|---|
| all five | MOCK DATA - FICTIONAL DOCUMENT FOR TRAINING ONLY | constant | template header |
| all five | All names, numbers and organisations in this document are fictional. | constant | template footer |
| all five | Employee: Jan de Vries | stored | `personas.P001.name` |
| all five | Employee ID: 100101 | stored | `dossier.employee_number` |
| all five | Department: IT | stored | `employments.P001.department` |

## 2. Employment contract (`100101_employment_contract.pdf`)

| Printed value | Kind | Path or rule |
|---|---|---|
| Employment Contract | constant | document title of `employment_contract` |
| Employer: Acme Logistics B.V. (fictional) | stored | `organisations.ORG-01.name` (kind `employer`) |
| Position: Software Developer | stored | `employments.P001.position` |
| Department: IT | stored | `employments.P001.department` |
| Start date: 01-03-2021 | stored | `employments.P001.start_date` (= `events.EVT-001.date`, hire), format `date` |
| Contract type: Permanent | stored | `employments.P001.contract_type` |
| Hours per week: 40 (G) | stored | `employments.P001.hours` |
| Gross monthly salary: EUR 4.350 | stored | `employments.P001.salary`, format `eurGrouped` |

## 3. Payslip (`100101_payslip.pdf`)

A payslip has no event (D3a): its period comes from the document date.

| Printed value | Kind | Path or rule |
|---|---|---|
| Payslip September 2026 | derived | "Payslip " + `documents.DOC-005.metadata.document_date`, format `monthYear` |
| Period: September 2026 | derived | `documents.DOC-005.metadata.document_date`, format `monthYear` |
| Payment date: 25-09-2026 | stored + rule | `documents.DOC-005.metadata.document_date`; rule: pay day = the 25th → **gap G1** |
| Gross salary: EUR 4350 | stored | `employments.P001.salary`, format `eurPlain` (the contract prints the same amount grouped: template rule, not a second fact) |
| Wage tax: EUR 1610 (G) | derived | 37 % of `employments.P001.salary`, rounded half to even (1609.5 → 1610) → **gap G1** |
| Net salary: EUR 2740 | derived | gross − wage tax (4350 − 1610) → **gap G1** |

## 4. Medical check (`100101_medical_check.pdf`)

| Printed value | Kind | Path or rule |
|---|---|---|
| Medical Check | constant | document title of `medical_check` |
| Examination date: 14-04-2026 | stored | `events.EVT-003.date` |
| Examined by: Occupational physician (fictional) | stored | `personas.P003.name` (role `examiner`, participant of EVT-003) |
| Result: Fit for work | stored | `events.EVT-003.result` (closed value) |
| Next check: 14-04-2028 | derived | examination date + 2 years → **gap G1** |

## 5. Performance appraisal (`100101_performance_appraisal.pdf`)

| Printed value | Kind | Path or rule |
|---|---|---|
| Performance Appraisal 2026 | derived | "Performance Appraisal " + `events.EVT-004.year` |
| Review period: 01-01-2026 to 30-06-2026 | derived | from `events.EVT-004.year`: 1 Jan to 30 Jun → **gap G1** |
| Manager: M. Bakker (fictional) | stored | `personas.P002.name` (role `manager`, participant of EVT-004) → see **G5** |
| Overall rating: Exceeds expectations | stored | `events.EVT-004.rating` (closed value) |
| Review date: 30-06-2026 | stored | `events.EVT-004.date` (= last day of the review period) |

## 6. Training certificate (`100101_training_certificate.pdf`)

| Printed value | Kind | Path or rule |
|---|---|---|
| Training Certificate | derived | title by course: "Training Certificate" by default, "… Health & Safety" for a health and safety course (100103); template rule |
| Course: Secure Coding Fundamentals | stored | `events.EVT-002.course` |
| Completed on: 20-02-2026 | stored | `events.EVT-002.date` |
| Provider: Training Academy (fictional) | stored | `organisations.ORG-02.name` (kind `training_provider`, `provider_id` of EVT-002) |
| Duration: 2 days | stored | `events.EVT-002.duration_days`, format `days` |

## 7. `import.xml` — folder of 100101

| Value | Kind | Path or rule |
|---|---|---|
| location `Enterprise:HR Dossiers` (and parent folder "HR Dossiers", "Personnel files of all employees") | export | constant of the target system |
| title `100101 Jan de Vries` | stored | `dossier.folder_title` |
| description `Personnel file of Jan de Vries, Software Developer (IT)` | derived | name + `employments.P001.position` + `employments.P001.department` (`dossier.description` is null) |

## 8. `import.xml` — the five documents of 100101

The same fields repeat for each document. Values are checked against
`documents.DOC-00n.metadata` of the case: all equal.

| Field in `import.xml` | Kind | Path or rule |
|---|---|---|
| `Employee ID` 100101 | stored | `documents.DOC-00n.metadata.employee_id` |
| `Document Type` (e.g. "Employment Contract") | stored + label | `documents.DOC-00n.metadata.document_type` (`employment_contract`); the readable label is a domain-config/export rule |
| `Document Date`, `created`, `modified` (YYYYMMDD) | stored | `documents.DOC-00n.metadata.document_date`, written as YYYYMMDD by the export |
| `Confidential` TRUE / FALSE | stored | `documents.DOC-00n.metadata.confidential` (contract, payslip, medical TRUE; appraisal, training FALSE) |
| `Tags` (two per document) | stored | `documents.DOC-00n.metadata.tags` (a list: stored, not printable by `fill_text`) |
| `title` (e.g. "Payslip September 2026") | derived | same rule as the title printed on the PDF (sections 2–6) |
| `description` (e.g. "Signed employment contract of Jan de Vries") | derived | one sentence per document type + `personas.P001.name` |
| `file` `…\100101_<document_type>.pdf`, `mime` | export | employee number + document type |
| `createby` / `owner` `hr.admin` | export | constant |
| `versioncontrol` / `versiontype MAJOR` (contract only) | export | rule per document type |
| `acl` group `HR Medical`, world `000000000` (medical check only) | export | rule per document type → **gap G3** |
| step 3 `update`: payslip description "… (checked by payroll)" | export | an import action, not a fact of the dossier |

## 9. Gaps and findings

| # | Finding | Who | Proposed next step |
|---|---|---|---|
| G1 | Five derived rules have no place in the Python backend: pay day 25th, wage tax 37 % half to even, net = gross − tax, next medical check + 2 years, review period 1 Jan–30 Jun. They exist only in Robin's TypeScript demo (`generator/demo_dossier_generator/src/spec/rules.ts`). The case model README says they belong to the run configuration | Giulia, Robin | New row: rules as data in the run configuration (`RunConfig` / `rules.db`), one test per rule against the values above |
| G2 | `organisations.ORG-03` "Occupational health service (fictional)" is printed nowhere: the case model needs it because the examiner belongs to an organisation | Giulia | Keep it (needed by the model) and mark it as a generated value, or make the examiner's organisation optional. **Decided 30 Nov: kept** as a generated value; no schema change |
| G3 | Export-only values (`hr.admin`, location, version control, ACL, file names, the `update` action) are nowhere in the case model, the database or a configuration | Stylianos, Giulia | Ask Stylianos how his export builds them; proposal: one function that gives him every `import.xml` value ready (BR-00a) |
| G4 | Document titles and descriptions are derived but their sentences live only in templates and the TS demo | Daniel, Stylianos | Same source for PDF and `import.xml` (template contract / domain configuration) |
| G5 | The appraisal prints its manager, but EVT-004 has no `signed_by` (case model v1.2). The manager is found only as a participant with role `manager` | Giulia | Set `signed_by: P002` in the reference case when BR-09 regenerates it. **30 Nov:** tried; the demo's vitest compares Robin's AMEXIO preset with this fixture (4 tests fail), so BR-09 is done with Robin after PR #14 |

## Status of the gaps (30 Nov)

BR-00 is closed: the sheet is complete. The gaps stay open as their own work: G1 → new row BR-00b (rules as data, with Robin); G2 decided; G3 → BR-00a (with Stylianos); G4 → GD-07 (with Daniel); G5 → BR-09 (with Robin).

## Verify

Every row names a file and a path or a rule (BR-00 Verify). Of the 25 paths
named above, 23 appear in `fact_paths(case)` of the reference case; the other
two are `dossier.description` (null in 100101, so not printable) and the
entity `organisations.ORG-03` (finding G2). The
derived values match AMEXIO's numbers (1610, 2740, 14-04-2028, 01-01-2026 to
30-06-2026).
