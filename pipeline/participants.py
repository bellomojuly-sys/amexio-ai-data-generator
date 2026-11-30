
"""
Step 5 - Participants, signers and ingestion.

Owner: Valentin

Assigns appraisal signers using known employment
facts and delegates event IDs and participant
relationships to the case model.
"""

from __future__ import annotations

import datetime as dt

from case_model import Case, CaseModel
from case_model.ingest import ingest_storylines

from .contracts import (
    CmIdOutput,
    PlotOutline,
    EventContentIn,
    RunConfig,
    check_event_content,
)

from .dates import (
    BusinessRuleError,
    build_storyline,
)


# --------------------------------------------------
# Employment history
# --------------------------------------------------

def normalize_name(name: str) -> str:
    """Normalize names for comparison."""

    return " ".join(name.split()).casefold()


def build_manager_history(
    cases: list[Case],
    storylines: list[dict],
) -> dict:

    planned = {
        story["employeeId"]: story
        for story in storylines
    }

    history = {}

    for case in cases:

        if len(case.employments) != 1:
            raise BusinessRuleError(
                f"Employee {case.case_number}: "
                "expected one employment",
                field="employments"
            )

        job = case.employments[0]

        employee = case.personas[
            job.persona_id
        ]

        termination_dates = [
            event.date
            for event in case.events.values()
            if event.type == "termination"
        ]

        storyline = planned.get(
            case.case_number, {}
        )

        for event in storyline.get("events", []):

            if event["type"] == "termination":

                termination_dates.append(
                    dt.date.fromisoformat(
                        event["date"]
                    )
                )

        last_day = (
            min(termination_dates)
            if termination_dates
            else None
        )

        key = normalize_name(employee.name)

        history.setdefault(key, []).append(
            (job.start_date, last_day)
        )

    return history


def is_active(
    name: str,
    day: dt.date,
    history: dict,
) -> bool:
    """
    Check whether a known employee was employed
    on the event date.

    External managers without a dossier are
    assumed available under the current contract.
    """

    records = history.get(
        normalize_name(name), []
    )

    if not records:
        return True

    if len(records) > 1:
        raise BusinessRuleError(
            f"Ambiguous employment history: {name}",
            field="signedBy"
        )

    start, end = records[0]

    if day < start:
        return False

    if end is not None and day > end:
        return False

    return True


# --------------------------------------------------
# Appraisal signer selection
# --------------------------------------------------

def select_appraisal_signer(
    case: Case,
    builder: CaseModel,
    day: dt.date,
    history: dict,
    director_name: str | None,
) -> str:

    number = case.case_number

    job = case.employments[0]

    employee = case.personas[
        job.persona_id
    ]

    managers = [
        persona
        for persona in case.personas.values()
        if persona.role == "manager"
    ]

    if len(managers) > 1:
        raise BusinessRuleError(
            f"Employee {number}: "
            "ambiguous manager assignment",
            field="signedBy"
        )

    # Prefer the assigned manager.
    if managers:

        manager = managers[0]

        if (
            normalize_name(manager.name)
            != normalize_name(employee.name)
            and is_active(
                manager.name,
                day,
                history
            )
        ):
            return manager.id

    # If no active manager exists, use
    # the director supplied by configuration.
    if not director_name or not director_name.strip():

        raise BusinessRuleError(
            f"Employee {number}: "
            "no active manager or configured director",
            field="signedBy"
        )

    if normalize_name(director_name) == (
        normalize_name(employee.name)
    ):
        raise BusinessRuleError(
            f"Employee {number}: "
            "employee cannot sign own appraisal",
            field="signedBy"
        )

    if not is_active(
        director_name,
        day,
        history
    ):
        raise BusinessRuleError(
            f"Employee {number}: "
            "configured director is not active",
            field="signedBy"
        )

    # Reuse an existing director reference.
    for persona in builder.personas.values():

        if (
            persona.role == "manager"
            and normalize_name(persona.name)
            == normalize_name(director_name)
            and persona.organisation_id
            == job.organisation_id
        ):
            return persona.id

    # The case model assigns the new persona ID.
    # HR currently has no separate director role.
    return builder.add_persona(
        name=director_name,
        role="manager",
        organisation_id=job.organisation_id
    )


# --------------------------------------------------
# Pipeline stage 5
# --------------------------------------------------

def dates_and_participants(
    cm: CmIdOutput,
    outline: PlotOutline,
    content: EventContentIn,
    config: RunConfig,
) -> CmIdOutput:
    """
    Complete the Dates & Participants stage.

    1. Validate batch coverage.
    2. Build deterministic storylines.
    3. Determine employment histories.
    4. Assign appraisal signers.
    5. Ingest through the case model.
    """

    case_numbers = [
        case.case_number
        for case in cm.cases
    ]

    if len(case_numbers) != len(set(case_numbers)):
        raise BusinessRuleError(
            "Duplicate employee cases",
            field="cases"
        )

    outlines = {
        item.employee_number: item
        for item in outline.outlines
    }

    contents = {
        item.employee_number: item
        for item in content.content
    }

    if len(outlines) != len(outline.outlines):
        raise BusinessRuleError(
            "Duplicate employee outlines",
            field="outlines"
        )

    if len(contents) != len(content.content):
        raise BusinessRuleError(
            "Duplicate employee content",
            field="content"
        )

    expected = set(case_numbers)

    if set(outlines) != expected:
        raise BusinessRuleError(
            "Outline coverage does not match cases",
            field="outlines"
        )

    if set(contents) != expected:
        raise BusinessRuleError(
            "Content coverage does not match cases",
            field="content"
        )

    check_event_content(
        outline,
        content
    )

    # Generate all storylines before assigning
    # signers so batch termination dates are known.
    storylines = []

    for case in cm.cases:

        number = case.case_number

        storyline = build_storyline(
            case,
            outlines[number],
            contents[number],
            config
        )

        storylines.append(storyline)

    history = build_manager_history(
        cm.cases,
        storylines
    )

    prepared_cases = []

    for case, storyline in zip(
        cm.cases,
        storylines
    ):

        builder = CaseModel.from_case(case)

        for event in storyline["events"]:

            if event["type"] == "appraisal":

                day = dt.date.fromisoformat(
                    event["date"]
                )

                event["signedBy"] = (
                    select_appraisal_signer(
                        case,
                        builder,
                        day,
                        history,
                        config.company.director_name
                    )
                )

        prepared_cases.append(
            builder.build()
        )

    # The case model owns IDs and validates
    # participant references and event facts.
    cases, corrections = ingest_storylines(
        prepared_cases,
        {"storylines": storylines}
    )

    return CmIdOutput(
        cases=cases,
        corrections=[
            *cm.corrections,
            *corrections
        ]
    )
