
"""
Tests for Step 5 - Participants and signers.

Owner: Valentin

Tests signer selection, participant references,
batch validation and case-model integration.
"""

import datetime as dt

import pytest

from case_model import CaseModel
from case_model.ingest import ingest_employees

from pipeline.contracts import (
    CmIdOutput,
    PlotOutline,
    EventContentIn,
)

from pipeline.dates import BusinessRuleError

from pipeline.participants import (
    build_manager_history,
    select_appraisal_signer,
    is_active,
    dates_and_participants,
)


# --------------------------------------------------
# Fixtures
# --------------------------------------------------

@pytest.fixture
def batch(config):

    data = {
        "company": config.company.model_dump(
            by_alias=True,
            exclude_none=True
        ),
        "employees": [
            {
                "firstName": "Jan",
                "lastName": "de Vries",
                "department": "IT",
                "position": "Software Developer",
                "hireDate": "2021-03-01",
                "startSalary": 4350,
                "contractType": "Permanent",
                "hoursPerWeek": 40,
                "managerName": "M. Bakker"
            },
            {
                "firstName": "M.",
                "lastName": "Bakker",
                "department": "IT",
                "position": "IT Manager",
                "hireDate": "2020-01-01",
                "startSalary": 6000,
                "contractType": "Permanent",
                "hoursPerWeek": 40,
                "isManager": True
            }
        ]
    }

    cases, corrections = ingest_employees(data)

    return CmIdOutput(
        cases=cases,
        corrections=corrections
    )


def make_inputs(batch):

    outlines = []
    contents = []

    for case in batch.cases:

        number = case.case_number

        if number == "100101":

            slots = [
                {
                    "slot": "S01",
                    "type": "appraisal",
                    "year": 2026,
                    "rating": "Meets expectations"
                },
                {
                    "slot": "S02",
                    "type": "training",
                    "durationDays": 2
                },
                {
                    "slot": "S03",
                    "type": "medical_check"
                }
            ]

            texts = [
                {
                    "slot": "S01",
                    "summary": "Annual appraisal.",
                    "comment": (
                        "{{personas.P001.name}} "
                        "met the objectives."
                    )
                },
                {
                    "slot": "S02",
                    "summary": "Training.",
                    "course": "Secure Coding"
                },
                {
                    "slot": "S03",
                    "summary": "Medical check."
                }
            ]

        else:

            slots = [
                {
                    "slot": "S01",
                    "type": "medical_check"
                }
            ]

            texts = [
                {
                    "slot": "S01",
                    "summary": "Medical check."
                }
            ]

        outlines.append({
            "employeeNumber": number,
            "slots": slots
        })

        contents.append({
            "employeeNumber": number,
            "slots": texts
        })

    return (
        PlotOutline.model_validate({
            "outlines": outlines
        }),
        EventContentIn.model_validate({
            "content": contents
        })
    )


def remove_manager(batch):

    case = batch.cases[0]

    builder = CaseModel.from_case(case)

    builder.personas = {
        key: persona
        for key, persona
        in builder.personas.items()
        if persona.role != "manager"
    }

    return CmIdOutput(
        cases=[
            builder.build(),
            *batch.cases[1:]
        ],
        corrections=batch.corrections
    )


# --------------------------------------------------
# Full Stage 5 integration
# --------------------------------------------------

def test_stage_assigns_participants_and_signer(
    batch,
    config
):

    original = batch.model_dump_json()

    outline, content = make_inputs(batch)

    result = dates_and_participants(
        batch,
        outline,
        content,
        config
    )

    case = result.cases[0]

    appraisal = next(
        event
        for event in case.events.values()
        if event.type == "appraisal"
    )

    manager = case.personas[
        appraisal.signed_by
    ]

    assert manager.name == "M. Bakker"

    assert appraisal.date == dt.date(
        2026, 6, 30
    )

    assert "P001" in appraisal.participant_ids

    assert manager.id in (
        appraisal.participant_ids
    )

    assert appraisal.comment == (
        "Jan de Vries met the objectives."
    )

    training = next(
        event
        for event in case.events.values()
        if event.type == "training"
    )

    assert training.duration_days == 2

    assert case.organisations[
        training.provider_id
    ].kind == "training_provider"

    medical = next(
        event
        for event in case.events.values()
        if event.type == "medical_check"
    )

    roles = {
        case.personas[pid].role
        for pid in medical.participant_ids
    }

    assert roles == {"employee", "examiner"}

    # The original hire + three new events.
    assert len(case.events) == 4

    # The case model assigns the event IDs.
    assert set(case.events) == {
        "EVT-001",
        "EVT-002",
        "EVT-003",
        "EVT-004"
    }

    # Stage 5 must not mutate its input.
    assert batch.model_dump_json() == original


# --------------------------------------------------
# Director fallback
# --------------------------------------------------

def test_manager_missing_uses_director(
    batch,
    config
):

    batch = remove_manager(batch)

    outline, content = make_inputs(batch)

    result = dates_and_participants(
        batch,
        outline,
        content,
        config
    )

    case = result.cases[0]

    appraisal = next(
        event
        for event in case.events.values()
        if event.type == "appraisal"
    )

    signer = case.personas[
        appraisal.signed_by
    ]

    assert signer.name == (
        config.company.director_name
    )


def test_manager_has_left_uses_director(
    batch,
    config
):

    employee_case = batch.cases[0]
    manager_case = batch.cases[1]

    manager_builder = CaseModel.from_case(
        manager_case
    )

    manager_builder.add_event(
        type="termination",
        date="2026-05-31",
        participant_ids=[
            manager_case.employments[0].persona_id
        ],
        reason="Resignation"
    )

    history = build_manager_history(
        [
            employee_case,
            manager_builder.build()
        ],
        []
    )

    builder = CaseModel.from_case(
        employee_case
    )

    signer_id = select_appraisal_signer(
        employee_case,
        builder,
        dt.date(2026, 6, 30),
        history,
        config.company.director_name
    )

    assert builder.personas[
        signer_id
    ].name == config.company.director_name


def test_external_manager_remains_signer(
    batch,
    config
):

    # Only Jan's dossier is in this batch.
    # His assigned manager remains a known
    # persona without an employment history.
    batch = CmIdOutput(
        cases=[batch.cases[0]],
        corrections=batch.corrections
    )

    outline, content = make_inputs(batch)

    result = dates_and_participants(
        batch,
        outline,
        content,
        config
    )

    case = result.cases[0]

    appraisal = next(
        event
        for event in case.events.values()
        if event.type == "appraisal"
    )

    assert case.personas[
        appraisal.signed_by
    ].name == "M. Bakker"


def test_manager_active_on_last_working_day():

    history = {
        "m. bakker": [
            (
                dt.date(2020, 1, 1),
                dt.date(2026, 6, 30)
            )
        ]
    }

    assert is_active(
        "M. Bakker",
        dt.date(2026, 6, 30),
        history
    )

    assert not is_active(
        "M. Bakker",
        dt.date(2026, 7, 1),
        history
    )


# --------------------------------------------------
# Non-happy flow
# --------------------------------------------------

def test_no_manager_or_director_fails(
    batch,
    config
):

    batch = remove_manager(batch)

    company = config.company.model_copy(
        update={"director_name": None}
    )

    config = config.model_copy(
        update={"company": company}
    )

    outline, content = make_inputs(batch)

    with pytest.raises(
        BusinessRuleError,
        match="no active manager"
    ):
        dates_and_participants(
            batch,
            outline,
            content,
            config
        )


def test_duplicate_content_is_rejected(
    batch,
    config
):

    outline, content = make_inputs(batch)

    content.content.append(
        content.content[0]
    )

    with pytest.raises(
        BusinessRuleError,
        match="Duplicate employee content"
    ):
        dates_and_participants(
            batch,
            outline,
            content,
            config
        )


def test_missing_outline_is_rejected(
    batch,
    config
):

    outline, content = make_inputs(batch)

    outline.outlines.pop()

    with pytest.raises(
        BusinessRuleError,
        match="Outline coverage"
    ):
        dates_and_participants(
            batch,
            outline,
            content,
            config
        )


def test_missing_content_is_rejected(
    batch,
    config
):

    outline, content = make_inputs(batch)

    content.content.pop()

    with pytest.raises(
        BusinessRuleError,
        match="Content coverage"
    ):
        dates_and_participants(
            batch,
            outline,
            content,
            config
        )
