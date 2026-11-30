
"""
Pipeline integration tests for Stage 5.

Owner: Valentin

Verifies that the real Dates & Participants
implementation runs inside the complete
generation pipeline using FakeLLM.
"""

import datetime as dt

from pipeline.chain import run_chain
from pipeline.contracts import RunRequest


# --------------------------------------------------
# Appraisal signers
# --------------------------------------------------

def test_pipeline_assigns_appraisal_signers(
    run_request
):

    result = run_chain(run_request)

    assert result.status == "ok"

    appraisal_count = 0

    for case in result.cases:

        for event in case.events.values():

            if event.type != "appraisal":
                continue

            appraisal_count += 1

            assert event.signed_by is not None

            assert event.signed_by in case.personas

            signer = case.personas[event.signed_by]

            assert signer.role == "manager"

            employee = case.personas[
                case.employments[0].persona_id
            ]

            assert signer.name != employee.name

    assert appraisal_count > 0


# --------------------------------------------------
# Employment boundaries
# --------------------------------------------------

def test_pipeline_respects_employment_boundaries(
    run_request
):

    result = run_chain(run_request)

    cutoff = run_request.config.as_of_date

    for case in result.cases:

        hire = case.employments[0].start_date

        for event in case.events.values():

            assert hire <= event.date <= cutoff

            if event.type == "appraisal":

                assert event.date == dt.date(
                    event.year, 6, 30
                )

            elif event.type == "absence":

                assert event.date <= event.end_date

                assert event.end_date <= cutoff

            elif event.type == "training":

                end = event.date + dt.timedelta(
                    days=event.duration_days - 1
                )

                assert end <= cutoff


# --------------------------------------------------
# Case-model reference integrity
# --------------------------------------------------

def test_pipeline_preserves_event_references(
    run_request
):

    result = run_chain(run_request)

    for case in result.cases:

        for event_id, event in case.events.items():

            assert event.id == event_id

            for participant in event.participant_ids:

                assert participant in case.personas

            if event.signed_by is not None:

                assert event.signed_by in case.personas

            if event.type == "training":

                assert event.provider_id in (
                    case.organisations
                )

                provider = case.organisations[
                    event.provider_id
                ]

                assert provider.kind == (
                    "training_provider"
                )


# --------------------------------------------------
# Monitoring integration
# --------------------------------------------------

def test_dates_stage_is_traced_as_code(
    run_request
):

    result = run_chain(run_request)

    traces = [
        trace
        for trace in result.trace
        if trace.stage == "dates_participants"
    ]

    assert len(traces) == 1

    trace = traces[0]

    assert trace.kind == "code"

    assert trace.ok is True


# --------------------------------------------------
# Deterministic generation
# --------------------------------------------------

def test_pipeline_dates_are_deterministic(
    run_request
):

    first = run_chain(
        run_request,
        seed=0
    )

    second = run_chain(
        run_request,
        seed=0
    )

    assert first.cases == second.cases

    assert first.corrections == second.corrections


# --------------------------------------------------
# Regression test: unconfigured seed positions
# --------------------------------------------------

def test_unconfigured_seed_positions_skip_salary_reviews(
    request_data,
    amexio_employees
):

    request_data["config"]["employeeCount"] = 4

    request_data["seedEmployees"] = (
        amexio_employees["employees"]
    )

    request = RunRequest.model_validate(
        request_data
    )

    result = run_chain(request)

    assert result.status == "ok"

    unconfigured_count = 0

    for case in result.cases:

        job = case.employments[0]

        position = request.config.position(
            job.department,
            job.position
        )

        if position is not None:
            continue

        unconfigured_count += 1

        for event in case.events.values():

            if event.type == "contract_change":

                assert event.new_salary is None

    assert unconfigured_count > 0
