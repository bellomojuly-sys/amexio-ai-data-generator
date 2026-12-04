"""Exporter tests (docs/EXPORT_CONTRACT.md v3). Run: python -m pytest export"""

import copy
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from export.exporter import ExportBlocked, export_case, file_name

SAMPLE = json.loads((Path(__file__).parent / "sample_case.json").read_text(encoding="utf-8"))


@pytest.fixture
def case():
    return copy.deepcopy(SAMPLE)


def build(case, tmp_path):
    xml_path, files = export_case(case, tmp_path)
    return ET.parse(xml_path).getroot(), files


def documents(root):
    return [n for n in root.findall("node") if n.get("type") == "document"]


def attrs(node):
    out = {}
    for a in node.find("category").findall("attribute"):
        out.setdefault(a.get("name"), []).append(a.text)
    return out


# ---------- the package ----------

def test_the_sample_case_exports_with_five_pdfs(case, tmp_path):
    root, files = build(case, tmp_path)
    assert len(documents(root)) == 5
    assert sorted(p.name for p in (tmp_path / "files").iterdir()) == sorted(files.values())


def test_the_folder_comes_before_the_documents(case, tmp_path):
    root, _ = build(case, tmp_path)
    assert root.findall("node")[0].get("type") == "folder"


def test_the_export_takes_the_input_as_an_object_or_a_file(case, tmp_path):
    path = tmp_path / "case.json"
    path.write_text(json.dumps(case))
    export_case(str(path), tmp_path / "from_file")
    export_case(case, tmp_path / "from_dict")
    assert (tmp_path / "from_file" / "import.xml").read_text() == (tmp_path / "from_dict" / "import.xml").read_text()


# ---------- v3 changes ----------

def test_iso_dates_are_written_as_yyyymmdd(case, tmp_path):
    root, _ = build(case, tmp_path)
    medical = documents(root)[2]
    assert medical.findtext("created") == "20260414"
    assert medical.findtext("modified") == "20260414"
    assert attrs(medical)["Document Date"] == ["20260414"]


def test_the_type_key_names_the_file_and_the_label_fills_the_attribute(case, tmp_path):
    root, files = build(case, tmp_path)
    assert files[2] == "100101_medical_check.pdf"
    assert attrs(documents(root)[2])["Document Type"] == ["Medical Check"]


def test_every_document_is_marked_synthetic(case, tmp_path):
    root, _ = build(case, tmp_path)
    assert all(attrs(d)["DataType"] == ["SYNTHETIC"] for d in documents(root))


def test_a_repeated_type_gets_numbered_file_names(case, tmp_path):
    second = copy.deepcopy(case["documents"][1])          # a second payslip
    second.update(title="Payslip October 2026", document_date="2026-10-31")
    case["documents"].append(second)
    _, files = build(case, tmp_path)
    assert files[1] == "100101_payslip.pdf"
    assert files[5] == "100101_payslip_2.pdf"


def test_file_name_rule():
    assert file_name("100101", "medical_check") == "100101_medical_check.pdf"
    assert file_name("100101", "payslip", 3) == "100101_payslip_3.pdf"


# ---------- permissions ----------

def test_only_the_restricted_document_gets_an_acl(case, tmp_path):
    root, _ = build(case, tmp_path)
    acls = [[(a.get("group") or a.get("standard"), a.get("permissions")) for a in d.findall("acl")]
            for d in documents(root)]
    assert acls[2] == [("HR Medical", "111111100"), ("world", "000000000")]
    assert all(a == [] for i, a in enumerate(acls) if i != 2)


def test_the_permission_strings_come_from_config(case, tmp_path):
    case["config"]["acl_defaults"] = {"group": "1111111000", "world": "0000000000"}   # 10 digits
    root, _ = build(case, tmp_path)
    assert documents(root)[2].find("acl").get("permissions") == "1111111000"


# ---------- blocks on an incomplete input (§9 rule 9) ----------

def _drop(path):
    def change(c):
        *parents, last = path
        target = c
        for p in parents:
            target = target[p]
        target.pop(last)
    return change


BLOCKS = [
    ("missing document_date", _drop(["documents", 0, "document_date"]), "missing 'document_date'"),
    ("date not ISO", lambda c: c["documents"][0].update(document_date="20260101"), "need an ISO date"),
    ("impossible date", lambda c: c["documents"][2].update(document_date="2026-13-50"), "need an ISO date"),
    ("type without a label", lambda c: c["documents"][0].update(document_type="invoice"), "has no label"),
    ("no type labels in config", _drop(["config", "document_types"]), "config.document_types"),
    ("restricted without group", _drop(["documents", 2, "acl_group"]), "no acl_group"),
    ("no documents", lambda c: c.update(documents=[]), "no documents"),
    ("missing employee name", _drop(["employee", "full_name"]), "employee.full_name"),
    ("permission string not 0/1", lambda c: c["config"].update(acl_defaults={"group": "11x", "world": "0"}),
     "0/1 only"),
]


@pytest.mark.parametrize("name,change,match", BLOCKS, ids=[b[0] for b in BLOCKS])
def test_an_incomplete_input_blocks_the_export(case, tmp_path, name, change, match):
    change(case)
    with pytest.raises(ExportBlocked, match=match):
        export_case(case, tmp_path)
