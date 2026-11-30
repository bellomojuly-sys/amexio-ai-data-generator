
"""
Tests for Step 8 - Fill document placeholders.

Owner: Valentin

Tests valid output and deliberately injected
errors to verify hallucination mitigation,
document storage and case-model integrity.
"""

import json
from pathlib import Path

import pytest

from case_model import Case
from case_model.case_model import CaseModel
from case_model.fill import UnresolvedPlaceholders
from case_model.storage import load_case, save_case

from pipeline.contracts import (
    CmIdOutput,
    DocumentTexts,
    DocumentTextsIn,
)

from pipeline.fill import (
    resolve_document_sections,
    fill,
)


# --------------------------------------------------
# Test fixtures
# --------------------------------------------------

@pytest.fixture
def cm():
    """Load the existing AMEXIO reference dossier."""

    path = (
        Path(__file__).resolve().parents[1]
        / "case_model"
        / "reference_dossier.golden.json"
    )

    case = Case.model_validate(
        json.loads(path.read_text(encoding="utf-8"))
    )

    return CmIdOutput(
        cases=[case],
        corrections=[]
    )


@pytest.fixture
def stored_cm():
    """Load a reference case with document records."""

    path = (
        Path(__file__).resolve().parents[1]
        / "case_model"
        / "fixtures"
        / "demo_cases"
        / "amexio_example"
        / "100101"
    )

    return CmIdOutput(
        cases=[load_case(path)],
        corrections=[]
    )


def make_texts(text, employee_number="100101"):
    """Create a valid document response."""

    return DocumentTexts(
        texts=[
            DocumentTextsIn.model_validate({
                "employeeNumber": employee_number,
                "documents": [
                    {
                        "doc": "D01",
                        "sections": {
                            "feedback": text,
                            "summary": "Performance review."
                        }
                    }
                ]
            })
        ]
    )


# --------------------------------------------------
# Happy flow
# --------------------------------------------------

def test_valid_placeholders_are_resolved(cm):

    texts = make_texts(
        "Employee {{personas.P001.name}} "
        "was reviewed on {{events.EVT-004.date}}. "
        "Salary: {{employments.P001.salary}}."
    )

    result = resolve_document_sections(cm, texts)

    feedback = result["100101"]["D01"]["feedback"]

    assert feedback == (
        "Employee Jan de Vries "
        "was reviewed on 30-06-2026. "
        "Salary: EUR 4.350."
    )

    assert "{{" not in feedback
    assert "}}" not in feedback


# --------------------------------------------------
# Non-happy flow: invalid placeholders
# --------------------------------------------------

@pytest.mark.parametrize("placeholder", [
    "{{personas.P999.name}}",
    "{{events.EVT-999.date}}",
    "{{personas.P001.unknown_field}}",
    "{{personas.P001.id}}",
    "{{personas.P001}}",
    "{{personas.P001.name",
])
def test_invalid_placeholders_are_rejected(
    cm, placeholder
):

    texts = make_texts(placeholder)

    with pytest.raises(UnresolvedPlaceholders):
        resolve_document_sections(cm, texts)


# --------------------------------------------------
# Unknown employee
# --------------------------------------------------

def test_unknown_employee_is_rejected(cm):

    texts = make_texts(
        "Performance review.",
        employee_number="999999"
    )

    with pytest.raises(
        ValueError,
        match="Unknown employee"
    ):
        resolve_document_sections(cm, texts)


# --------------------------------------------------
# Duplicate responses
# --------------------------------------------------

def test_duplicate_employee_response_is_rejected(cm):

    texts = make_texts("Performance review.")

    texts.texts.append(texts.texts[0])

    with pytest.raises(
        ValueError,
        match="Duplicate document texts"
    ):
        resolve_document_sections(cm, texts)


# --------------------------------------------------
# Missing employee response
# --------------------------------------------------

def test_missing_employee_response_is_rejected(cm):

    texts = DocumentTexts(texts=[])

    with pytest.raises(
        ValueError,
        match="Missing document texts"
    ):
        resolve_document_sections(cm, texts)


# --------------------------------------------------
# Missing document
# --------------------------------------------------

def test_missing_document_is_rejected(cm):

    texts = make_texts("Performance review.")

    texts.texts[0].documents.clear()

    with pytest.raises(
        ValueError,
        match="not written"
    ):
        resolve_document_sections(cm, texts)


# --------------------------------------------------
# Incorrect document sections
# --------------------------------------------------

def test_incorrect_sections_are_rejected(cm):

    texts = make_texts("Performance review.")

    texts.texts[0].documents[0].sections = {
        "unknown_section": "Invalid section."
    }

    with pytest.raises(
        ValueError,
        match="sections"
    ):
        resolve_document_sections(cm, texts)


# --------------------------------------------------
# Source of truth remains unchanged
# --------------------------------------------------

def test_fill_does_not_modify_case_facts(cm):

    original = cm.model_dump_json()

    texts = make_texts(
        "{{personas.P001.name}}"
    )

    resolve_document_sections(cm, texts)

    assert cm.model_dump_json() == original


# --------------------------------------------------
# Document storage: happy flow
# --------------------------------------------------

def test_fill_stores_document_text(stored_cm):

    original = stored_cm.model_dump_json()

    texts = make_texts(
        "Employee {{personas.P001.name}}"
    )

    result = fill(stored_cm, texts)

    case = result.cases[0]

    document = case.documents["DOC-004"]

    assert document.text == (
        "Employee Jan de Vries\n\n"
        "Performance review."
    )

    # All other document fields stay unchanged.
    old_document = (
        stored_cm.cases[0].documents["DOC-004"]
    )

    assert document.model_dump(
        exclude={"text"}
    ) == old_document.model_dump(
        exclude={"text"}
    )

    # Unrelated documents stay unchanged.
    for doc_id in case.documents:

        if doc_id != "DOC-004":

            assert case.documents[doc_id] == (
                stored_cm.cases[0].documents[doc_id]
            )

    # Original case must not be modified.
    assert stored_cm.model_dump_json() == original


# --------------------------------------------------
# Document storage: missing document record
# --------------------------------------------------

def test_fill_rejects_missing_document_record(cm):

    texts = make_texts(
        "{{personas.P001.name}}"
    )

    original = cm.model_dump_json()

    with pytest.raises(
        ValueError,
        match="missing document record"
    ):
        fill(cm, texts)

    assert cm.model_dump_json() == original


# --------------------------------------------------
# Document storage: ambiguous document records
# --------------------------------------------------

def test_fill_rejects_ambiguous_documents(stored_cm):

    case = stored_cm.cases[0]

    builder = CaseModel.from_case(case)

    document = case.documents["DOC-004"]

    builder.add_document(
        type=document.type,
        event_id=document.event_id,
        participant_ids=list(
            document.participant_ids
        ),
        metadata=document.metadata
    )

    duplicate_cm = CmIdOutput(
        cases=[builder.build()],
        corrections=[]
    )

    original = duplicate_cm.model_dump_json()

    texts = make_texts("Performance review.")

    with pytest.raises(
        ValueError,
        match="ambiguous document record"
    ):
        fill(duplicate_cm, texts)

    assert duplicate_cm.model_dump_json() == original


# --------------------------------------------------
# Failed Fill must not change original data
# --------------------------------------------------

def test_invalid_fill_does_not_modify_case(stored_cm):

    original = stored_cm.model_dump_json()

    texts = make_texts(
        "{{personas.P999.name}}"
    )

    with pytest.raises(UnresolvedPlaceholders):
        fill(stored_cm, texts)

    assert stored_cm.model_dump_json() == original


# --------------------------------------------------
# Storage integration: save and reload
# --------------------------------------------------

def test_filled_case_can_be_saved_and_loaded(
    stored_cm,
    tmp_path
):

    texts = make_texts(
        "Employee {{personas.P001.name}}"
    )

    result = fill(stored_cm, texts)

    case = result.cases[0]

    save_case(case, tmp_path)

    loaded = load_case(tmp_path)

    assert loaded == case

    assert (
        "Jan de Vries"
        in loaded.documents["DOC-004"].text
    )
