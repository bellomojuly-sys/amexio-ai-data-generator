
"""
Pipeline integration tests for Stage 8.

Owner: Valentin

Tests document record preparation, metadata,
placeholder resolution, persistence and
rejection of invalid AI-generated output.
"""

import datetime as dt
from pathlib import Path

import pytest

from case_model import CaseModel
from case_model.storage import load_case

from pipeline import fake_answers
from pipeline.chain import ChainError, run_chain
from pipeline.contracts import CmIdOutput, DocumentTexts
from pipeline.document_plan import plan_case
from pipeline.document_records import (
    prepare_document_records,
)
from pipeline.fill import fill_stage
from pipeline.generation import write_document_text
from pipeline.llm import FakeLLM


# --------------------------------------------------
# Reference case fixture
# --------------------------------------------------

@pytest.fixture
def stored_case():

    path = (
        Path(__file__).resolve().parents[1]
        / "case_model"
        / "fixtures"
        / "demo_cases"
        / "amexio_example"
        / "100101"
    )

    return load_case(path)


# --------------------------------------------------
# Existing document preservation
# --------------------------------------------------

def test_document_preparation_preserves_existing_records(
    stored_case
):

    cm = CmIdOutput(
        cases=[stored_case],
        corrections=[]
    )

    original = cm.model_dump_json()

    result = prepare_document_records(cm)

    assert result.cases[0] == stored_case

    assert cm.model_dump_json() == original


# --------------------------------------------------
# Missing document creation
# --------------------------------------------------

def test_document_preparation_creates_missing_records(
    stored_case
):

    builder = CaseModel.from_case(stored_case)

    builder.documents = {}

    case = builder.build()

    cm = CmIdOutput(
        cases=[case],
        corrections=[]
    )

    result = prepare_document_records(cm)

    completed = result.cases[0]

    assert len(completed.documents) == 1

    document = next(
        iter(completed.documents.values())
    )

    assert document.id == "DOC-001"

    assert document.type == (
        "performance_appraisal"
    )

    assert document.event_id == "EVT-004"

    assert document.metadata.employee_id == (
        "100101"
    )

    assert document.metadata.document_date == (
        dt.date(2026, 6, 30)
    )

    assert document.metadata.confidential is False

    assert document.metadata.tags == [
        "appraisal",
        "review"
    ]

    assert document.text is None

    # Original input remains unchanged.
    assert case.documents == {}


# --------------------------------------------------
# Duplicate prevention
# --------------------------------------------------

def test_document_preparation_is_idempotent(
    stored_case
):

    builder = CaseModel.from_case(stored_case)

    builder.documents = {}

    cm = CmIdOutput(
        cases=[builder.build()],
        corrections=[]
    )

    first = prepare_document_records(cm)

    second = prepare_document_records(first)

    assert first.cases == second.cases


# --------------------------------------------------
# Termination letter metadata
# --------------------------------------------------

def test_termination_letter_uses_notice_date(
    stored_case
):

    builder = CaseModel.from_case(stored_case)

    event_id = builder.add_event(
        type="termination",
        date="2026-10-31",
        participant_ids=[
            stored_case.employments[0].persona_id
        ],
        reason="Resignation",
        notice_date="2026-09-30"
    )

    cm = CmIdOutput(
        cases=[builder.build()],
        corrections=[]
    )

    result = prepare_document_records(cm)

    document = next(
        doc
        for doc in result.cases[0].documents.values()
        if doc.type == "termination_letter"
    )

    assert document.event_id == event_id

    assert document.metadata.document_date == (
        dt.date(2026, 9, 30)
    )

    assert document.metadata.confidential is True

    assert document.metadata.tags == [
        "termination",
        "legal"
    ]


# --------------------------------------------------
# Complete pipeline: successful generation
# --------------------------------------------------

def test_pipeline_stores_resolved_document_text(
    run_request,
    tmp_path
):

    result = run_chain(
        run_request,
        out_dir=tmp_path
    )

    assert result.status == "ok"

    assert len(result.cases) == 10

    document_count = 0

    for case in result.cases:

        plan = plan_case(case)

        employee = case.personas[
            case.employments[0].persona_id
        ]

        for planned in plan.documents:

            matches = [
                document
                for document in case.documents.values()
                if document.event_id == planned.event_id
                and document.type == planned.type
            ]

            assert len(matches) == 1

            document = matches[0]

            document_count += 1

            assert document.text

            assert employee.name in document.text

            assert "{{" not in document.text

            assert "}}" not in document.text

            assert (
                document.metadata.employee_id
                == case.case_number
            )

            assert (
                document.metadata.document_type
                == document.type
            )

            for participant in document.participant_ids:

                assert participant in case.personas

        # Verify that the entire generated case
        # survives saving and loading.
        loaded = load_case(
            tmp_path / case.case_number
        )

        assert loaded == case

    assert document_count > 0


# --------------------------------------------------
# Complete pipeline: invalid AI-generated output
# --------------------------------------------------

def test_invalid_placeholder_blocks_generation(
    run_request,
    tmp_path
):

    def bad_answer(prompt):

        answer = fake_answers.answer(prompt)

        if "documents" in answer:

            for document in answer["documents"]:

                section = next(
                    iter(document["sections"])
                )

                document["sections"][section] = (
                    "{{personas.P999.name}}"
                )

        return answer

    llm = FakeLLM(bad_answer)

    with pytest.raises(ChainError) as exc:

        run_chain(
            run_request,
            llm=llm,
            out_dir=tmp_path
        )

    # Contract §7: the placeholder check runs inside complete_as for Part 3, so the
    # bad placeholder gets one retry there and then stops the run at document_text,
    # before Fill sees it. Fill's own refusal is tested directly in test_fill.py
    # (test_invalid_placeholders_are_rejected).
    assert exc.value.stage == "document_text"

    assert exc.value.kind == "llm"

    assert "P999" in str(exc.value)

    # No partially generated dossiers may be saved.
    assert list(tmp_path.iterdir()) == []

    # Monitoring must record the failure: the failed Part 3 call.
    assert exc.value.trace[-1].stage == "document_text"

    assert exc.value.trace[-1].ok is False


# --------------------------------------------------
# Regression: termination letter date consistency
# --------------------------------------------------

def test_termination_document_text_uses_notice_date(
    stored_case
):

    builder = CaseModel.from_case(stored_case)

    builder.add_event(
        type="termination",
        date="2026-10-31",
        participant_ids=[
            stored_case.employments[0].persona_id
        ],
        reason="Resignation",
        notice_date="2026-09-30"
    )

    case = builder.build()

    cm = CmIdOutput(
        cases=[case],
        corrections=[]
    )

    plan = plan_case(case)

    llm = FakeLLM(fake_answers.answer)

    response = write_document_text(
        case,
        plan,
        llm
    )

    texts = DocumentTexts(
        texts=[response]
    )

    result = fill_stage(cm, texts)

    completed = result.cases[0]

    document = next(
        doc
        for doc in completed.documents.values()
        if doc.type == "termination_letter"
    )

    # The letter date matches the notice date.
    assert document.metadata.document_date == (
        dt.date(2026, 9, 30)
    )

    assert "30-09-2026" in document.text

    # The fake answer must not use the final
    # working day as the document date.
    assert "31-10-2026" not in document.text

    # The original termination event remains
    # unchanged.
    event = completed.events[document.event_id]

    assert event.date == dt.date(
        2026, 10, 31
    )

    assert event.notice_date == dt.date(
        2026, 9, 30
    )


# --------------------------------------------------
# Regression: normal document dates stay unchanged
# --------------------------------------------------

def test_appraisal_document_text_keeps_event_date(
    stored_case
):

    cm = CmIdOutput(
        cases=[stored_case],
        corrections=[]
    )

    plan = plan_case(stored_case)

    llm = FakeLLM(fake_answers.answer)

    response = write_document_text(
        stored_case,
        plan,
        llm
    )

    texts = DocumentTexts(
        texts=[response]
    )

    result = fill_stage(cm, texts)

    case = result.cases[0]

    document = next(
        doc
        for doc in case.documents.values()
        if doc.type == "performance_appraisal"
    )

    event = case.events[document.event_id]

    assert event.date == dt.date(
        2026, 6, 30
    )

    assert (
        document.metadata.document_date
        == event.date
    )

    assert "30-06-2026" in document.text

    assert "{{" not in document.text

    assert "}}" not in document.text
