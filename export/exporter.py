#!/usr/bin/env python3
"""
AMEXIO export: one validated case in, the OpenText Object Importer package out.

Implements docs/EXPORT_CONTRACT.md (v3). Export runs inside the one Python service
(BE-01): the pipeline calls ``export_case(case, out_dir)`` with the export input of §1,
built from a validated Case + rules.db by one backend function (BR-00a). It writes:

    <out_dir>/import.xml        the instructions file
    <out_dir>/files/*.pdf       the documents

Rules:
  * The case model is the only validator of the case (DB-01). Export checks only that
    the §1 input is complete (it never guesses a missing value) and self-checks the
    package it writes (§9 rules 1-8). A failed check raises ExportBlocked.
  * Dates come in as ISO 8601 (2026-04-14) and are written as YYYYMMDD.
  * Document types come in as the domain key (medical_check); the readable label for
    the "Document Type" attribute comes from config.document_types.
  * Every document carries DataType = SYNTHETIC (approved by AMEXIO, 30 Nov).
  * PDFs: content.source == "file" copies the PDF rendered upstream; "text" renders a
    simple watermarked PDF here, so the package can be built without the rest of the
    pipeline (demo / tests).

Standard library only.

Usage:
    python -m export.exporter export/sample_case.json out/
"""

import json
import os
import re
import sys
import datetime
import xml.etree.ElementTree as ET


# --------------------------------------------------------------------------
# Small, dependency-free PDF writer (one page, Helvetica, + fake-data mark).
# --------------------------------------------------------------------------
def _pdf_escape(s):
    return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def render_pdf(path, title, body_lines):
    """Write a minimal but valid single-page PDF with a visible watermark."""
    parts = ["BT"]
    # Watermark -- light grey, large. Honours the ethics rule: every page is
    # clearly marked as synthetic.
    parts += ["0.85 0.85 0.85 rg", "/F1 28 Tf",
              "1 0 0 1 95 430 Tm", "(AI GENERATED FAKE DATA) Tj"]
    # Title (black)
    parts += ["0 0 0 rg", "/F1 15 Tf",
              "1 0 0 1 50 790 Tm", "(%s) Tj" % _pdf_escape(title)]
    # Body
    parts += ["/F1 11 Tf"]
    y = 762
    for ln in body_lines:
        parts += ["1 0 0 1 50 %d Tm" % y, "(%s) Tj" % _pdf_escape(ln)]
        y -= 18
    parts += ["ET"]
    stream = "\n".join(parts).encode("latin-1", "replace")

    objs = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]"
        b"/Resources<</Font<</F1 4 0 R>>>>/Contents 5 0 R>>",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
        b"<</Length %d>>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]

    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % i).encode() + body + b"\nendobj\n"
    xref_pos = len(out)
    out += b"xref\n0 %d\n" % (len(objs) + 1)
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += ("%010d 00000 n \n" % off).encode()
    out += (b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF"
            % (len(objs) + 1, xref_pos))

    with open(path, "wb") as f:
        f.write(out)


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------
class ExportBlocked(Exception):
    """Raised when the case or the built package fails a contract rule."""


def require(cond, msg):
    if not cond:
        raise ExportBlocked(msg)


def valid_date(s):
    """A real date written YYYYMMDD (the import.xml format)."""
    try:
        datetime.datetime.strptime(str(s), "%Y%m%d")
        return True
    except (ValueError, TypeError):
        return False


def iso_to_import(value):
    """2026-04-14 (case model, ISO 8601) -> 20260414 (import.xml). Anything else blocks."""
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
            raise ValueError
        return datetime.date.fromisoformat(str(value)).strftime("%Y%m%d")
    except ValueError:
        raise ExportBlocked("bad document_date %r (need an ISO date, YYYY-MM-DD)" % (value,))


def file_name(employee_id, document_type, number=1):
    """{EmployeeID}_{type key}.pdf, e.g. 100101_medical_check.pdf. A type that occurs more
    than once in a dossier (monthly payslips) numbers the next ones: 100101_payslip_2.pdf."""
    suffix = "" if number == 1 else "_%d" % number
    return "%s_%s%s.pdf" % (employee_id, document_type, suffix)


# --------------------------------------------------------------------------
# Build import.xml from one case
# --------------------------------------------------------------------------
def build_import_xml(case, base_path, file_names):
    """Return the import.xml text. file_names maps doc index -> pdf filename."""
    emp = case["employee"]
    emp_id = str(emp["employee_id"])
    full = "%s %s" % (emp_id, emp["full_name"])
    category = case["config"]["category"]
    labels = case["config"]["document_types"]       # key -> readable label

    root = ET.Element("import")

    # --- folder node first (documents cannot land in a missing folder) ---
    fnode = ET.SubElement(root, "node", {"type": "folder", "action": "create"})
    ET.SubElement(fnode, "location").text = "Enterprise:HR Dossiers"
    t = ET.SubElement(fnode, "title", {"language": "en"}); t.text = full
    d = ET.SubElement(fnode, "description", {"language": "en"})
    d.text = "Personnel file of %s, %s (%s)" % (
        emp["full_name"], emp.get("job_title", ""), emp.get("department", ""))

    # --- one document node per document ---
    for i, doc in enumerate(case["documents"]):
        loc = "Enterprise:HR Dossiers:%s" % full
        dn = ET.SubElement(root, "node",
                           {"type": "document", "action": "create"})
        ET.SubElement(dn, "location").text = loc
        ti = ET.SubElement(dn, "title", {"language": "en"}); ti.text = doc["title"]
        de = ET.SubElement(dn, "description", {"language": "en"})
        de.text = doc["description"]
        ET.SubElement(dn, "file").text = "%s\\%s" % (base_path, file_names[i])
        ET.SubElement(dn, "mime").text = "application/pdf"
        date = iso_to_import(doc["document_date"])
        ET.SubElement(dn, "created").text = date
        ET.SubElement(dn, "modified").text = date
        ET.SubElement(dn, "createby").text = "hr.admin"
        ET.SubElement(dn, "owner").text = "hr.admin"

        # ACL only on restricted documents. restricted + acl_group come from the rule
        # for this document type in rules.db (filled in by BR-00a); the permission
        # strings are configurable (the mock's 9 digits by default, AMEXIO 30 Nov).
        if doc.get("restricted"):
            grp = doc.get("acl_group")
            require(grp, "doc '%s' is restricted but has no acl_group" % doc["title"])
            acl_def = case["config"].get("acl_defaults", {})
            grp_perm = doc.get("acl_permissions", acl_def.get("group", "111111100"))
            world_perm = doc.get("world_permissions", acl_def.get("world", "000000000"))
            require(set(grp_perm) <= {"0", "1"} and set(world_perm) <= {"0", "1"},
                    "permission strings must be 0/1 only (got %r / %r)"
                    % (grp_perm, world_perm))
            ET.SubElement(dn, "acl", {"group": grp, "permissions": grp_perm})
            ET.SubElement(dn, "acl", {"standard": "world", "permissions": world_perm})

        cat = ET.SubElement(dn, "category", {"name": category})
        _attr(cat, "Employee ID", emp_id)
        _attr(cat, "Document Type", labels[doc["document_type"]])
        _attr(cat, "Document Date", date)
        _attr(cat, "Confidential", "TRUE" if doc.get("confidential") else "FALSE")
        for tag in doc.get("tags", []):
            _attr(cat, "Tags", tag)
        _attr(cat, "DataType", "SYNTHETIC")

    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode")


def _attr(parent, name, value):
    a = ET.SubElement(parent, "attribute", {"name": name})
    a.text = value


# --------------------------------------------------------------------------
# Self-checks (contract section 9) -- export is BLOCKED if any fail
# --------------------------------------------------------------------------
def check_case(case):
    """§9 rule 9: the §1 input is complete. The case itself was validated by the case
    model before export; this only refuses to guess a value that is not there."""
    require(isinstance(case, dict), "the export input must be one object (§1)")
    require("employee" in case, "case is missing 'employee'")
    require(case.get("documents"), "case has no documents")
    config = case.get("config", {})
    require(config.get("category"), "config.category is missing")
    require(isinstance(config.get("document_types"), dict) and config["document_types"],
            "config.document_types (key -> label) is missing")
    emp = case["employee"]
    for k in ("employee_id", "full_name", "job_title", "department"):
        require(k in emp and str(emp[k]).strip(), "employee.%s is missing" % k)

    for doc in case["documents"]:
        for k in ("document_type", "title", "description", "document_date", "content"):
            require(k in doc and str(doc[k]).strip() != "",
                    "document missing '%s' (title=%s)" % (k, doc.get("title")))
        iso_to_import(doc["document_date"])
        require(doc["document_type"] in config["document_types"],
                "document_type '%s' has no label in config.document_types %s"
                % (doc["document_type"], sorted(config["document_types"])))


def check_package(out_dir, xml_text, category, allowed_types, emp_id):
    """Output-side checks (rules 1-8) on the written package."""
    # 1. well-formed XML
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ExportBlocked("import.xml is not well-formed: %s" % e)

    files_dir = os.path.join(out_dir, "files")
    referenced = []
    folders = set()
    for node in root.findall("node"):
        ntype = node.get("type")
        if ntype == "folder":
            folders.add(node.findtext("title"))
            continue
        # 3. document's folder must exist earlier
        loc = node.findtext("location") or ""
        folder_title = loc.split(":")[-1]
        require(folder_title in folders,
                "document placed in folder not created earlier: %r" % folder_title)
        # 8. mime
        require(node.findtext("mime") == "application/pdf", "mime must be application/pdf")
        # 4. required fields present
        for tag in ("location", "title", "description", "file", "mime",
                    "created", "modified", "createby", "owner"):
            require(node.find(tag) is not None, "document node missing <%s>" % tag)
        # 5. dates valid
        require(valid_date(node.findtext("created")), "bad <created> date")
        # 6. category + attributes
        cat = node.find("category")
        require(cat is not None and cat.get("name") == category,
                "category name must be exactly %r" % category)
        attrs = {}
        for a in cat.findall("attribute"):
            attrs.setdefault(a.get("name"), []).append(a.text)
        for req in ("Employee ID", "Document Type", "Document Date", "Confidential"):
            require(req in attrs, "attribute %r missing" % req)
        require(attrs["Confidential"][0] in ("TRUE", "FALSE"),
                "Confidential must be TRUE/FALSE")
        require(attrs["Employee ID"][0] == emp_id,
                "Employee ID attribute does not match folder employee")
        if allowed_types:
            require(attrs["Document Type"][0] in allowed_types,
                    "Document Type not in configured set")
        require(attrs.get("DataType") == ["SYNTHETIC"], "DataType must be SYNTHETIC")
        # collect <file> basename
        referenced.append(os.path.basename(node.findtext("file").replace("\\", "/")))

    # 2. every referenced file exists, and no orphan files
    on_disk = set(os.listdir(files_dir)) if os.path.isdir(files_dir) else set()
    for fn in referenced:
        require(fn in on_disk, "referenced file not found on disk: %s" % fn)
    orphans = on_disk - set(referenced)
    require(not orphans, "orphan files in files/ (not referenced): %s" % sorted(orphans))


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def export_case(case, out_dir):
    """Write the package for one export input (§1): a dict, or a path to its JSON file."""
    if not isinstance(case, dict):
        with open(case, "r", encoding="utf-8") as f:
            case = json.load(f)

    check_case(case)  # rule 9 -- block before doing any work

    emp_id = str(case["employee"]["employee_id"])
    base_path = case["config"].get("base_path", r"C:\OI\mock-import-dossier\files")
    category = case["config"]["category"]
    allowed = set(case["config"]["document_types"].values())

    files_dir = os.path.join(out_dir, "files")
    os.makedirs(files_dir, exist_ok=True)

    # produce the PDFs + the file-name map
    file_names = {}
    seen = {}
    for i, doc in enumerate(case["documents"]):
        seen[doc["document_type"]] = seen.get(doc["document_type"], 0) + 1
        fn = file_name(emp_id, doc["document_type"], seen[doc["document_type"]])
        file_names[i] = fn
        dst = os.path.join(files_dir, fn)
        content = doc["content"]
        if content.get("source") == "file":
            # real-pipeline path: the rendered PDF already exists upstream
            require(os.path.isfile(content["path"]),
                    "content.source=file but PDF not found: %s" % content["path"])
            with open(content["path"], "rb") as src, open(dst, "wb") as out:
                out.write(src.read())
        else:
            # demo path: render a simple watermarked PDF from the given text
            body = content.get("body", "").splitlines() or ["(no body text in case)"]
            header = ["Employee: %s (%s)" % (case["employee"]["full_name"], emp_id),
                      "Document type: %s" % case["config"]["document_types"][doc["document_type"]],
                      "Date: %s" % doc["document_date"], ""]
            render_pdf(dst, doc["title"], header + body)

    xml_text = build_import_xml(case, base_path, file_names)

    check_package(out_dir, xml_text, category, allowed, emp_id)  # rules 1-8

    xml_path = os.path.join(out_dir, "import.xml")
    with open(xml_path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write(xml_text)
        f.write("\n")

    return xml_path, file_names


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    case_path, out_dir = argv[1], argv[2]
    try:
        xml_path, files = export_case(case_path, out_dir)
    except ExportBlocked as e:
        print("EXPORT BLOCKED: %s" % e, file=sys.stderr)
        return 1
    print("OK -- export passed all checks.")
    print("  wrote %s" % xml_path)
    for fn in files.values():
        print("  wrote %s" % os.path.join(out_dir, "files", fn))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
