
"""
Multi-seed integration tests.

Owner: Valentin

Tests the complete generation pipeline across
different deterministic generation seeds.

Verifies timeline consistency, participant
references, document metadata, placeholder
resolution and case persistence.
"""

import datetime as dt

import pytest

from case_model.storage import load_case

from pipeline.chain import run_chain
from pipeline.document_plan import plan_case


# --------------------------------------------------
# Multi-seed generation
# --------------------------------------------------

@pytest.mark.parametrize("seed", range(20))
def test_complete_pipeline_across_seeds(
    run_request,
    tmp_path,
    seed
):

    result = run_chain(
        run_request,
        seed=seed,
        out_dir=tmp_path
    )

    assert result.status == "ok"

    assert len(result.cases) == (
        run_request.config.employee_count
    )

    cutoff = run_request.config.as_of_date

    document_count = 0

    # Employee numbers must be unique.
    numbers = [
        case.case_number
        for case in result.cases
    ]

    assert len(numbers) == len(set(numbers))

    for case in result.cases:

        job = case.employments[0]

        hire = job.start_date

        employee = case.personas[
            job.persona_id
        ]

        # ------------------------------------------
        # Employment boundaries
        # ------------------------------------------

        termination_dates = [
            event.date
            for event in case.events.values()
            if event.type == "termination"
        ]

        assert len(termination_dates) <= 1

        last_day = (
            min(termination_dates)
            if termination_dates
            else cutoff
        )

        assert hire <= last_day <= cutoff

        appraisal_years = set()

        # ------------------------------------------
        # Event validation
        # ------------------------------------------

        for event_id, event in case.events.items():

            assert event.id == event_id

            assert hire <= event.date <= last_day

            # Every participant must exist.
            for participant in event.participant_ids:

                assert participant in case.personas

            # --------------------------------------
            # Appraisals
            # --------------------------------------

            if event.type == "appraisal":

                assert event.date == dt.date(
                    event.year, 6, 30
                )

                assert event.year not in appraisal_years

                appraisal_years.add(event.year)

                assert event.signed_by is not None

                assert event.signed_by in case.personas

                signer = case.personas[
                    event.signed_by
                ]

                assert signer.role == "manager"

                assert signer.name != employee.name

            # --------------------------------------
            # Training
            # --------------------------------------

            elif event.type == "training":

                assert event.duration_days > 0

                training_end = (
                    event.date
                    + dt.timedelta(
                        days=event.duration_days - 1
                    )
                )

                assert training_end <= last_day

                assert event.provider_id in (
                    case.organisations
                )

                assert case.organisations[
                    event.provider_id
                ].kind == "training_provider"

            # --------------------------------------
            # Absence
            # --------------------------------------

            elif event.type == "absence":

                assert (
                    event.date
                    <= event.end_date
                    <= last_day
                )

            # --------------------------------------
            # Contract changes
            # --------------------------------------

            elif event.type == "contract_change":

                if event.new_salary is not None:

                    assert event.new_salary.amount > 0

            # --------------------------------------
            # Termination
            # --------------------------------------

            elif event.type == "termination":

                if event.notice_date is not None:

                    assert (
                        hire
                        <= event.notice_date
                        <= event.date
                    )

        # ------------------------------------------
        # Document plan coverage
        # ------------------------------------------

        plan = plan_case(case)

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

        # ------------------------------------------
        # Metadata and document references
        # ------------------------------------------

        for document_id, document in (
            case.documents.items()
        ):

            assert document.id == document_id

            assert (
                document.metadata.employee_id
                == case.case_number
            )

            assert (
                document.metadata.document_type
                == document.type
            )

            assert (
                hire
                <= document.metadata.document_date
                <= cutoff
            )

            for participant in document.participant_ids:

                assert participant in case.personas

            if document.event_id is not None:

                assert document.event_id in case.events

        # ------------------------------------------
        # Persistence
        # ------------------------------------------

        loaded = load_case(
            tmp_path / case.case_number
        )

        assert loaded == case

    # Prevent the test from passing without
    # generating any planned documents.
    assert document_count > 0

    # ----------------------------------------------
    # Monitoring
    # ----------------------------------------------

    assert all(
        trace.ok
        for trace in result.trace
    )

    for stage in [
        "dates_participants",
        "fill"
    ]:

        traces = [
            trace
            for trace in result.trace
            if trace.stage == stage
        ]

        assert len(traces) == 1

        assert traces[0].kind == "code"

        assert traces[0].ok is True
