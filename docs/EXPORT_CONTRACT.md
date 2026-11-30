# Export Contract — HR Dossier → OpenText Object Importer (v2)

**Owner:** Stylianos (A2 — Integration & Export) · **Status:** Draft for team review · **Date:** 2026-11-03
**Supersedes:** v1 (2026-10-13). *What changed:* the project is now a **multi-service build**, so this adds (a) where export sits in that architecture, (b) the **backend → export input contract** — the one JSON case my module receives — and (c) the move from a *fixed* set of document types/attributes toward a **configurable** one. *Updated 3 Nov after Terence's 26 Oct reply + the OpenText docs he sent:* the real ACL/permission model (§7), a flagged 9-vs-10-digit permission discrepancy, the sandbox now uncertain (§9), and his answers folded into the open items (§10).
**Source of truth:** the client's `mock-import-dossier/import.xml` (received 2 Oct 2026) for the output shape; the official **OpenText Object Importer docs** in `Amexio/opentext-documentation/` for the control-file syntax; the team's backend-decisions meeting (30 Oct 2026) for the input.

---

## 0. Where export sits in the architecture (new in v2)

The system is built as **separate services that talk over HTTP with JSON**, not one program sharing data in memory:

```
Frontend  →  Backend (case model + rules, SQLite)  →  LLM step (writes document text)
                                   │
                                   ▼
                              EXPORT  (my module)  →  OpenText import package
```

- **Backend** (Giulia + Valentin) holds the structured **case model** and the **rules/templates**, stored in **SQLite** (`case.db`, `rules.db`). It assembles and **validates** one complete case.
- **LLM step** (Robin) writes the human-readable document text using **ID placeholders** (e.g. `employee_001`); the case model swaps in the real values and rejects any ID it doesn't recognise. This is the "AI proposes, code decides" guard — the AI never invents the facts that end up in the files.
- **Export** (me) receives **one finished, validated case** and turns it into the OpenText package below. Export does **not** read any other service's internals — its only input is the case object defined in §1.

This boundary is deliberate: export can be built and tested on its own against a sample case, and integration later is a *swap of the stub for the real call*, not a rewrite. (Reasoning: [[2026-10-30 — Export integration contract (backend to export)|Decision Log Entry 5]].)

---

## 1. The backend → export input contract (new in v2)

The backend hands export **exactly one** JSON object: a complete, already-validated case. Validation happens **before** the hand-off — by the time export sees a case, it is assumed correct, and export's job is faithful formatting, not re-checking the facts. Worked example (`case.json`):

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
      "document_type": "Medical Check",
      "title": "Medical Check",
      "description": "Occupational health check result of Jan de Vries",
      "document_date": "20260414",
      "confidential": true,
      "restricted": true,
      "acl_group": "HR Medical",
      "tags": ["medical", "health"],
      "content": { "source": "pdf", "path": "100101_medical_check.pdf" }
    }
  ],
  "config": {
    "category": "Content Server Categories:HR Document",
    "base_path": "C:\\OI\\mock-import-dossier\\files"
  }
}
```

**Field contract (input side):**

| Field | Required? | Meaning | Who fills it |
|---|---|---|---|
| `employee.employee_id` | yes | 6-digit ID, matches the folder | backend (case model) |
| `employee.full_name` / `job_title` / `department` | yes | folder title + description | backend |
| `documents[]` | yes | one entry per document in the dossier | backend |
| `documents[].document_type` | yes | one of the **configured** types for this domain (§6) | backend / rules |
| `documents[].title` / `description` | yes | document node title + description | backend |
| `documents[].document_date` | yes | `YYYYMMDD` | backend |
| `documents[].confidential` | yes | `true`/`false` metadata flag (a label only) | backend |
| `documents[].restricted` | yes | `true` → export writes the restricted ACL (§7); `false` → inherit | backend / rules |
| `documents[].acl_group` | if restricted | the group allowed to open it (e.g. `HR Medical`) | backend / rules |
| `documents[].tags[]` | optional | free-text tags, may repeat | backend |
| `documents[].content` | yes | where the PDF content comes from (the LLM-written text / rendered PDF) | backend / LLM step |
| `config.category` | yes | the Content Server category to file under (§6) | rules config |
| `config.base_path` | yes | where the import server finds the PDFs on its own disk | environment setting |

Everything export needs is in this one object. If a field it needs is missing, export **blocks** — it never guesses (same principle as the validation layer).

---

## 2. What this document is

This is the **contract** our generator must follow so the data it produces imports cleanly into OpenText Content Server. It is the single agreed target: the backend produces a case that matches §1; the exporter (me) writes it out in the shape below; validation (Valentin) checks against the rules in §9.

"Import" happens through **OpenText Object Importer** — a tool that reads one `import.xml` file and creates the folders, documents and their metadata (the data *about* each document) inside Content Server. So our job is to produce that `import.xml` plus the PDF files it points to.

---

## 3. The output package

The exporter produces one folder:

```
export/
├── import.xml          the instructions file
└── files/              the generated PDF documents
    ├── 100101_employment_contract.pdf
    ├── 100101_payslip.pdf
    ├── 100101_medical_check.pdf
    ├── 100101_performance_appraisal.pdf
    └── 100101_training_certificate.pdf
```

- **PDF file name rule:** `{EmployeeID}_{document_type}.pdf`, lower-case, words joined by `_` (e.g. `100101_medical_check.pdf`).
- `import.xml` creates the folders first, then the documents (order matters — a document can't be placed in a folder that doesn't exist yet).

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

One **HR Dossier** (an employee's personnel file) = one folder. The PoC must generate **one** such dossier that imports without errors; the design must allow many.

---

## 4. The XML shape — one worked example

Everything sits inside one `<import> … </import>` block. Each `<node>` is one instruction (one folder or one document).

**A folder node:**

```xml
<node type="folder" action="create">
  <location>Enterprise:HR Dossiers</location>
  <title language="en">100101 Jan de Vries</title>
  <description language="en">Personnel file of Jan de Vries, Software Developer (IT)</description>
</node>
```

**A document node (the full shape we must produce):**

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
  </category>
</node>
```

`{BASE_PATH}` comes from `config.base_path` in the input case (§1) — the client's example uses `C:\OI\mock-import-dossier\files`. It is a **setting**, not a fixed value, so it changes per environment.

---

## 5. Field reference — document node (output)

"Location level separator" is the colon `:` — it means folder-inside-folder.

| Field | Required? | Format / allowed values | Source |
|---|---|---|---|
| `type` | yes | always `document` | fixed |
| `action` | yes | always `create` (PoC) | fixed |
| `location` | yes | `Enterprise:HR Dossiers:{EmployeeID} {Full Name}` | from case |
| `title` | yes | the document type name | from case |
| `description` | yes | one short line | from case |
| `file` | yes | `{BASE_PATH}\{EmployeeID}_{type}.pdf` | exporter |
| `mime` | yes | always `application/pdf` | fixed |
| `created` / `modified` | yes | `YYYYMMDD` | from case |
| `createby` / `owner` | yes | `hr.admin` (PoC default) | fixed |
| `acl` | only if `restricted` | see §7 | from case `restricted` + `acl_group` |
| `category` + `attribute` | yes | see §6 | from case + rules config |

---

## 6. The metadata — now configurable (changed in v2)

"Metadata" = the fields *about* each document, held in a **category** (a form with fields). For the **HR domain** the category is:

`Content Server Categories:HR Document`

and every document carries these attributes:

| Attribute | Format / values | Notes |
|---|---|---|
| Employee ID | 6 digits (e.g. 100101) | must match the folder's employee |
| Document Type | one of the configured types (HR default below) | from the domain config |
| Document Date | `YYYYMMDD` | the real date on the document |
| Confidential | `TRUE` / `FALSE` | a flag only — does **not** by itself restrict access |
| Tags | free text, **can repeat** | e.g. two `<attribute name="Tags">` lines |

**v2 change — configurable, not hard-coded.** Terence's direction is that the generator should be driven by configuration rather than a fixed HR schema: the **document types, the category, and the attribute list** are read from the **rules config** (stored in `rules.db`), so a new domain is a new config entry, not a code change. The exporter treats the category + attribute list as **data it is handed**, not values baked in.

- **HR default document types** (the set we build and prove first): Employment Contract · Payslip · Medical Check · Performance Appraisal · Training Certificate.
- **The concrete attribute list and real category/group names for the client's live Content Server are still owed by Amexio** (see §10) — until those arrive we build against the mock import package's names and keep them configurable.

**Important distinction (unchanged):** `Confidential` is just a label in the metadata — it does **not** lock the file. Actual access locking is done by the ACL (§7). In the client's mock example, contracts and payslips are marked `Confidential=TRUE` but only **medical** documents get the restricted ACL.

---

## 7. Permissions (ACLs) — the real model (updated from OpenText docs + Terence)

"ACL" = access control list = who may open the document. An `<acl>` line names **who** (a `user`, a `group`, or `standard="world"` for everyone) and a **permission string** of `1`/`0` switches.

**Permissions come from the document TYPE, not per document.** Terence confirmed: each document type is auto-linked to a rule, so e.g. every *Medical Check* gets the same permissions. In our build that mapping lives in the **rules config** (`rules.db`); the exporter just writes whatever the rule resolved to. The default `world` group gets no access unless a rule grants it.

**The permission string (OpenText 26.2, §5.1) — ten positions:**

| Pos | Right | | Pos | Right |
|---|---|---|---|---|
| 1 | See node (it exists) | | 6 | Add items — **containers only; 0 for documents** |
| 2 | See contents (open/view) | | 7 | Delete versions |
| 3 | Modify | | 8 | Delete node |
| 4 | Edit permissions | | 9 | Reserve node |
| 5 | Edit attributes | | 10 | Add major version / open-download latest |

So a group that may open a document needs at least positions 1–2 on.

> **⚠ Open discrepancy (for Terence — §10).** The client's mock `import.xml` uses a **9-digit** string (`111111100`); the OpenText 26.2 spec above says **ten** positions. The two don't agree. The exporter **reproduces the mock (9 digits) by default** so it rebuilds the example one-to-one, but the value is configurable — once Terence confirms the correct length and the exact bits for `HR Medical`, we change one config line, not code.

**Two patterns we build (both rule-driven):**

- **Restricted** (default example: **Medical Check**): only the named group may open it; `world` gets nothing.
  ```xml
  <acl group="HR Medical" permissions="111111100"></acl>
  <acl standard="world" permissions="000000000"></acl>
  ```
- **Normal** (other types): no `<acl>` line — the document inherits the folder's permissions. *(Confirm with Terence whether inherit is acceptable — §10.)*

The permission string is set in `config.acl_defaults` (or per-document), so it is never baked into the exporter.

---

## 8. Scope — supported now vs later

**Supported in v2 (PoC):**
- `create` action for folders and documents.
- The HR document types (configurable set; English titles).
- A category + attribute list **read from config**, not hard-coded.
- The two ACL patterns (restricted / normal), driven by the case.
- Configurable `BASE_PATH` for the `<file>` location.
- A frozen **backend → export JSON contract** (§1) so export builds independently.

**Deferred (listed so nothing is lost):**
- Other actions: `sync`, `update`, `addversion`, `delete`.
- Second-language (Dutch) titles.
- Version control (`<versioncontrol>` / major versions).
- Other domains (insurance, criminal) — plug in via a new rules config (category + attributes), no exporter rewrite.
- Async/queued hand-off between services (synchronous is enough at PoC volume).

---

## 9. Validation rules (what makes our output valid)

The exporter self-checks these before saving, and Valentin's validation layer verifies them. Export is **blocked** if any fail:

1. `import.xml` is well-formed and parses as XML.
2. Every `<file>` referenced exists in `files/`, and every PDF in `files/` is referenced — no orphans.
3. All folders used in a document's `<location>` are created earlier in the file (folders before documents).
4. Every required field in §5 is present on every node.
5. All dates are valid real dates in `YYYYMMDD` form.
6. Category name matches the configured category; all configured attributes present; `Confidential` is `TRUE`/`FALSE`; `Document Type` is one of the configured types; `Employee ID` matches its folder.
7. Special characters in titles/descriptions are XML-safe (`&` → `&amp;`, or wrapped in `<![CDATA[ … ]]>`).
8. `mime` is `application/pdf`.
9. **(input-side)** the incoming `case.json` has every field §1 marks required; a missing field blocks export rather than being guessed.

> **No sandbox — and a real test import is now uncertain.** Terence's latest reply: there's no easy way to stand up a Content Server without a demo licence, so even an on-request test import is not guaranteed — he is checking what their infrastructure allows. So for now "valid" means it passes §9 here and matches the OpenText control-file spec (the docs are in `Amexio/opentext-documentation/`). Treat a real import as owed, not scheduled.

---

## 10. Open items — to confirm with the client (my action, as AMEXIO contact)

**Most time-sensitive (Terence asked for a reminder if not sent by end of week):**
1. **An example export / the attribute schema (XSD or "maximum" attribute set)** and the real category, attribute, user and group names for their live Content Server. Confirmed owed; the AI will propose the attribute list from an example export, so this unblocks the configurable-schema step. *(The import-side schema = the `import.xml` we already have.)*

**Needed to lock permissions:**
2. **Permission string length — 9 vs 10 digits** (see §7). The mock uses 9; the 26.2 docs say 10. Confirm the correct length and the exact bits for `HR Medical` (and whatever other restricted types exist).
3. **Which access rights apply to payslips and contracts** — Terence noted these must be configurable (not every client has those types).

**Lower priority:**
4. **Employee ID rules** — any required range/format beyond "6 digits"?
5. **`BASE_PATH` at import time** — confirm the server expects Windows `C:\OI\…` paths (we default to that, kept configurable).

**Answered by Terence (26 Oct reply) — folded in, no longer open:**
- Content Server *can* store/search our document types — it's a matter of configuring the types there, then filling them. ✅
- Document count must be configurable across extremes (10 → 1,000,000). ✅ design accommodates this.
- "Good enough" = cover as many different dossiers / roles / configurations as possible, not manual review of every file. ✅
- AI = Claude, but **minimise API calls / token spend** (token optimisation is a later-sprint topic) → reinforces the `rules.db` "write the rule once, reuse it" approach.
- Sandbox test import — uncertain (see §9).

---

## 11. What this unlocks for the team

- **Backend (Giulia + Valentin):** the case it must emit is now fixed — the `case.json` in §1. Build the case model and validation to produce exactly that object.
- **LLM step (Robin):** write document text with ID placeholders; the real values come from the case model, and the content feeds `documents[].content`.
- **Validation (Valentin):** §9 is the checklist, now including the input-side check (rule 9).
- **Me (export):** build the exporter against the frozen `case.json` behind a stub, prove it produces a package that passes §9, then swap the stub for the real backend call and run a client test import.

---

## 12. Reference implementation (built 1 Nov)

A runnable, **zero-dependency** exporter now implements this contract — `Amexio/exporter/`:
`exporter.py` (the module), `sample_case.json` (the frozen §1 case), `self_test.py`, and a generated `export/` package.
It builds `import.xml` + the 5 watermarked PDFs from the sample case, enforces the §9 checks, and **blocks on bad input** (missing fields, impossible dates, malformed IDs, unknown document types, restricted-without-group). No backend needed.

```bash
python3 exporter.py sample_case.json export   # build the package
python3 self_test.py                          # prove the checks pass AND block bad cases
```

Integration later = swap the sample case for the real backend call. Still owed before this is "done": a real OpenText test import by Amexio, and the real category / attribute / group names.
