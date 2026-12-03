# Export Contract — HR Dossier → OpenText Object Importer (v3)

**Owner:** Stylianos (A2 — Integration & Export) · **Status:** v3 for team review · **Date:** 2026-12-03
**Supersedes:** v2 (2026-11-03). *What changed in v3* (Giulia's review of PR #19, 1 Dec): export runs inside the one Python service (§0); one backend function builds the export input from the case and `rules.db` (§1, BR-00a); dates come in as ISO 8601 and are written as `YYYYMMDD`; document types come in as the domain key with a readable label from config; the placeholder syntax is the agreed one; the case model is the only validator of the case (§9); permissions, titles and descriptions have a named source (§1, §7); every document carries `DataType = SYNTHETIC` (AMEXIO, 30 Nov); repeated document types get numbered file names; the mock features still missing are listed (§8); the reference implementation is in the repo (`export/`, §12).
**Source of truth:** the client's `mock-import-dossier/import.xml` (received 2 Oct 2026) for the output shape; the official **OpenText Object Importer docs** for the control-file syntax; `docs/BR-00_FACT_SHEET.md` §8 for where each `import.xml` value comes from; `docs/PIPELINE_CONTRACT.md` for the chain.

---

## 0. Where export sits

The backend is **one Python service**; the stages are functions called in process (Decision Log BE-01, `docs/PIPELINE_CONTRACT.md` §2–3). Export is the last step:

```
run_chain (steps 1–8)  →  validated Case  →  build_export_input (BR-00a)  →  export_case  →  OpenText package
                                         ↑
                                     rules.db
```

- **Case model** (Giulia): holds the facts of the dossier and **validates** them. Only a validated `Case` leaves the chain.
- **LLM steps** (Robin) write document text with placeholders in the agreed syntax, e.g. `{{personas.P001.name}}` (AX-021, `docs/PIPELINE_CONTRACT.md`); Fill (Valentin) swaps in the values from the case, so the AI never writes the facts that end up in the files.
- **BR-00a** (Giulia + Stylianos): one backend function that turns a validated `Case` plus `rules.db` into the export input of §1. It is the **only producer** of that input.
- **Export** (Stylianos): `export_case(export_input, out_dir)` writes the package below. It reads nothing else: no database, no other module's internals.

Export can still be built and tested on its own against a sample input (`export/sample_case.json`).

---

## 1. The export input

One object per dossier, built by BR-00a. Worked example (`export/sample_case.json`, one of five documents shown):

```json
{
  "employee": {
    "employee_id": "100101",
    "full_name": "Jan de Vries",
    "job_title": "Software Developer",
    "department": "IT"
  },
  "documents": [
    {
      "document_type": "medical_check",
      "title": "Medical Check",
      "description": "Occupational health check result of Jan de Vries",
      "document_date": "2026-04-14",
      "confidential": true,
      "restricted": true,
      "acl_group": "HR Medical",
      "tags": ["medical", "health"],
      "content": { "source": "file", "path": "…/100101_medical_check.pdf" }
    }
  ],
  "config": {
    "category": "Content Server Categories:HR Document",
    "base_path": "C:\\OI\\mock-import-dossier\\files",
    "document_types": { "medical_check": "Medical Check", "payslip": "Payslip" },
    "acl_defaults": { "group": "111111100", "world": "000000000" }
  }
}
```

**Field contract — and where each value comes from:**

| Field | Required? | Meaning | Source (filled by BR-00a) |
|---|---|---|---|
| `employee.employee_id` | yes | the dossier's number, matches the folder | case: `dossier.employee_number` |
| `employee.full_name` / `job_title` / `department` | yes | folder title + description | case: the employee persona and their employment |
| `documents[]` | yes | one entry per document | case: `documents` |
| `documents[].document_type` | yes | the domain **key**, e.g. `medical_check` | case: `metadata.document_type` |
| `documents[].title` / `description` | yes | document node title + description | derived: the **same source as the PDF templates** (BR-00 gap G4 → GD-07) — not stored in the case model |
| `documents[].document_date` | yes | **ISO 8601** `YYYY-MM-DD` | case: `metadata.document_date` |
| `documents[].confidential` | yes | `true`/`false` metadata flag (a label only) | case: `metadata.confidential` |
| `documents[].restricted` | yes | `true` → restricted ACL (§7); `false` → inherit | `rules.db`: the rule for this document type |
| `documents[].acl_group` | if restricted | the group allowed to open it | `rules.db`: the rule for this document type |
| `documents[].tags[]` | optional | free-text tags, may repeat | case: `metadata.tags` |
| `documents[].content` | yes | the rendered PDF (`source: "file"`, `path`) — or `source: "text"` + `body` for the demo/tests | the render step after Fill |
| `config.category` | yes | Content Server category (§6) | `rules.db`: `domain.oc_category` |
| `config.document_types` | yes | key → readable label for the `Document Type` attribute | domain configuration |
| `config.acl_defaults` | optional | permission strings (§7) | `rules.db`; default = the mock's values |
| `config.base_path` | yes | where the import server finds the PDFs | environment setting |

`restricted`, `acl_group`, titles and descriptions are **not** in the case model: they are rules or derived text, not facts of the dossier (database decision, 30 Nov). If a field export needs is missing, export **blocks** — it never guesses.

---

## 2. What this document is

The **contract** for the package our generator writes so it imports cleanly into OpenText Content Server: the case model validates the dossier, BR-00a builds the §1 input, the exporter writes the shape below and self-checks it against §9.

"Import" happens through **OpenText Object Importer**, which reads one `import.xml` and creates the folders, documents and their metadata (the data *about* each document) in Content Server. So export produces that `import.xml` plus the PDF files it points to.

---

## 3. The output package

```
<out_dir>/
├── import.xml          the instructions file
└── files/              the PDF documents
    ├── 100101_employment_contract.pdf
    ├── 100101_payslip.pdf
    ├── 100101_payslip_2.pdf          ← a second payslip in the same dossier
    ├── 100101_medical_check.pdf
    ├── 100101_performance_appraisal.pdf
    └── 100101_training_certificate.pdf
```

- **PDF file name rule:** `{EmployeeID}_{document type key}.pdf` (e.g. `100101_medical_check.pdf`). A type that occurs more than once in a dossier (monthly payslips) numbers the next ones: `_2`, `_3`, …
- `import.xml` creates the folders first, then the documents.

**Target structure after a successful import:**

```
Enterprise
└── HR Dossiers
    └── 100101 Jan de Vries
        ├── Employment Contract
        ├── Payslip September 2026
        ├── Medical Check
        ├── Performance Appraisal 2026
        └── Training Certificate
```

One **HR Dossier** (an employee's personnel file) = one folder. The PoC must generate one dossier that imports without errors; the design allows many.

---

## 4. The XML shape — one worked example

**A folder node:**

```xml
<node type="folder" action="create">
  <location>Enterprise:HR Dossiers</location>
  <title language="en">100101 Jan de Vries</title>
  <description language="en">Personnel file of Jan de Vries, Software Developer (IT)</description>
</node>
```

**A document node:**

```xml
<node type="document" action="create">
  <location>Enterprise:HR Dossiers:100101 Jan de Vries</location>
  <title language="en">Medical Check</title>
  <description language="en">Occupational health check result of Jan de Vries</description>
  <file>{BASE_PATH}\100101_medical_check.pdf</file>
  <mime>application/pdf</mime>
  <created>20260414</created>
  <modified>20260414</modified>
  <createby>hr.admin</createby>
  <owner>hr.admin</owner>
  <acl group="HR Medical" permissions="111111100"></acl>   <!-- only on restricted docs -->
  <acl standard="world" permissions="000000000"></acl>      <!-- only on restricted docs -->
  <category name="Content Server Categories:HR Document">
    <attribute name="Employee ID">100101</attribute>
    <attribute name="Document Type">Medical Check</attribute>
    <attribute name="Document Date">20260414</attribute>
    <attribute name="Confidential">TRUE</attribute>
    <attribute name="Tags">medical</attribute>
    <attribute name="Tags">health</attribute>
    <attribute name="DataType">SYNTHETIC</attribute>
  </category>
</node>
```

`{BASE_PATH}` comes from `config.base_path`: a setting per environment, not a fixed value.

---

## 5. Field reference — document node (output)

The colon `:` in a location means folder-inside-folder.

| Field | Required? | Format / allowed values | Source |
|---|---|---|---|
| `type` | yes | always `document` | fixed |
| `action` | yes | always `create` (PoC) | fixed |
| `location` | yes | `Enterprise:HR Dossiers:{EmployeeID} {Full Name}` | input |
| `title` | yes | the document's title | input |
| `description` | yes | one short line | input |
| `file` | yes | `{BASE_PATH}\{file name, §3}` | exporter |
| `mime` | yes | always `application/pdf` | fixed |
| `created` / `modified` | yes | `YYYYMMDD`, converted from the ISO `document_date` | exporter |
| `createby` / `owner` | yes | `hr.admin` (PoC default) | fixed |
| `acl` | only if `restricted` | see §7 | input |
| `category` + `attribute` | yes | see §6 | input + config |

---

## 6. The metadata

"Metadata" = the fields *about* each document, held in a **category**. For the HR domain the category is `Content Server Categories:HR Document`, and every document carries:

| Attribute | Format / values | Source |
|---|---|---|
| Employee ID | the dossier number (HR: 6 digits, e.g. 100101) | input `employee.employee_id` |
| Document Type | the readable **label** of the type key, e.g. `Medical Check` | `config.document_types[key]` |
| Document Date | `YYYYMMDD` | input `document_date`, converted |
| Confidential | `TRUE` / `FALSE` | input |
| Tags | free text, **can repeat** | input |
| DataType | always `SYNTHETIC` | fixed — approved by AMEXIO (30 Nov) so generated data can never be mistaken for real data |

The category, the document types and their labels come from the **domain configuration** (`rules.db`), not from code: a new domain is a new configuration, not an exporter change.

**HR document types:** `employment_contract` · `payslip` · `medical_check` · `performance_appraisal` · `training_certificate` (the mock's five; the case model's full HR list may add more, each needs a label).

**Still owed by AMEXIO:** the real category, attribute, user and group names of their live Content Server (§10). Until then we use the mock's names, kept configurable.

**Confidential is not a lock.** It is a label in the metadata; access is locked by the ACL (§7). In the mock, contracts and payslips are `Confidential=TRUE`, but only the medical check gets the restricted ACL.

---

## 7. Permissions (ACLs)

"ACL" = access control list = who may open the document. An `<acl>` line names **who** (a `group`, a `user`, or `standard="world"` for everyone) and a **permission string** of `1`/`0` switches.

**Permissions come from the document type, not per document** (Terence, 26 Oct): every *Medical Check* gets the same permissions. That rule lives in **`rules.db`**; BR-00a writes it into the input as `restricted` + `acl_group`, and the exporter writes what it receives. The default `world` group gets no access unless a rule grants it.

**The permission string (OpenText 26.2, §5.1) — ten positions:**

| Pos | Right | | Pos | Right |
|---|---|---|---|---|
| 1 | See node | | 6 | Add items — containers only; 0 for documents |
| 2 | See contents (open/view) | | 7 | Delete versions |
| 3 | Modify | | 8 | Delete node |
| 4 | Edit permissions | | 9 | Reserve node |
| 5 | Edit attributes | | 10 | Add major version |

**9 or 10 digits:** the mock uses 9 (`111111100`), the 26.2 docs list 10. AMEXIO (30 Nov): keep 9 for now; it is configurable. The exporter uses `config.acl_defaults`, so a change is one setting, not code.

**Two patterns:**

- **Restricted** (HR default: Medical Check): only the named group may open it; `world` gets nothing.
  ```xml
  <acl group="HR Medical" permissions="111111100"></acl>
  <acl standard="world" permissions="000000000"></acl>
  ```
- **Normal** (the other types): no `<acl>` line — the document inherits the folder's permissions.

---

## 8. Scope — supported now vs later

**Supported (PoC):**
- `create` for folders and documents.
- Any configured document types, with labels and category from configuration.
- The two ACL patterns, from the rule per document type.
- ISO dates in, `YYYYMMDD` out; `DataType = SYNTHETIC` on every document.
- Numbered file names for repeated types.
- Configurable `BASE_PATH` and permission strings.

**Deferred:**
- `versioncontrol` / `versiontype MAJOR` (the mock uses it on the contract).
- Other actions: `update` (the mock's third step changes the payslip description), `sync`, `addversion`, `delete`.
- Second-language (Dutch) titles.

**Consequence:** until `versioncontrol` and the `update` step are built, **the 100101 package does not match the mock `import.xml` one-to-one.** The difference is exactly those two items (BR-00 §8); everything else is reproduced.

---

## 9. Validation rules

**The case model is the only validator of the case** (DB-01, 30 Nov): only a validated `Case` reaches BR-00a and export. The exporter then checks two things and **blocks** if either fails.

**Input (rule 9):** the §1 input is complete — every required field is there, `document_date` is an ISO date, and every `document_type` has a label. This does not re-validate the case; it only refuses to guess a missing value.

**Package (rules 1–8)** — the exporter's self-check on what it wrote:

1. `import.xml` is well-formed XML.
2. Every `<file>` exists in `files/`, and every PDF in `files/` is referenced — no orphans.
3. Every folder used in a document's `<location>` is created earlier in the file.
4. Every required field of §5 is present on every node.
5. All dates are real dates in `YYYYMMDD`.
6. The category name matches the configured category; all attributes are present; `Confidential` is `TRUE`/`FALSE`; `Document Type` is a configured label; `Employee ID` matches the folder; `DataType` is `SYNTHETIC`.
7. Titles and descriptions are XML-safe (the XML writer escapes them).
8. `mime` is `application/pdf`.

**No real test import yet.** There is no sandbox; a test import depends on AMEXIO's infrastructure. Until then "valid" means it passes §9 and matches the Object Importer spec. The `import_errors` KPI stays empty until AMEXIO runs one.

---

## 10. Open items with AMEXIO (my action, as client contact)

1. **The real names** of their live Content Server: category, attributes, users, groups (or an example export / XSD). Owed.
2. **Access rights for payslips and contracts** — configurable per type; which rule does AMEXIO want?
3. **A test import** of a delivered package, to get the import errors (KPI) and prove the package.

**Answered:**
- Permission string: keep 9 digits, configurable (30 Nov).
- `DataType = SYNTHETIC` attribute: approved (30 Nov).
- Content Server can store and search our document types once they are configured there (26 Oct).
- Document count must be configurable from 10 to 1,000,000 (26 Oct).
- "Good enough" = cover as many different dossiers, roles and configurations as possible (26 Oct).

---

## 11. What this asks of the team

- **Giulia + Stylianos (BR-00a):** the one function from validated `Case` + `rules.db` to the §1 input, with a test on reference dossier 100101. Who writes and who tests: to agree.
- **Daniel (GD-07):** titles and descriptions from the same source as the PDF templates (BR-00 gap G4), so the PDF and `import.xml` say the same thing.
- **Mike (orchestration):** call `export_case` after the chain, then `save_export` in the database.
- **Stylianos:** the deferred mock features (§8) and the open items with AMEXIO (§10).

---

## 12. Reference implementation

`export/` in the team repo (standard library only):

| File | What |
|---|---|
| `export/exporter.py` | `export_case(input, out_dir)`: PDF writer, `import.xml` builder, §9 checks |
| `export/sample_case.json` | the §1 input for 100101 |
| `export/test_exporter.py` | pytest: the package, the v3 changes, permissions, 9 blocked inputs — runs in CI |

```bash
python -m export.exporter export/sample_case.json out/
python -m pytest export
```
