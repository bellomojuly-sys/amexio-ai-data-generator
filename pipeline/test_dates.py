
"""
Tests for Step 5 - Dates & Participants.

Owner: Valentin

Tests deterministic event scheduling,
employment boundaries, business rules,
salary calculations and storyline generation.

Includes happy-flow and non-happy-flow
tests for hallucination mitigation.
"""

import datetime as dt
import json

from decimal import Decimal
from pathlib import Path

import pytest

from case_model import Case
from case_model.ingest import StorylinesIn

from pipeline.contracts import (
    CaseOutline,
    CaseContent,
)

from pipeline.dates import (
    TimelineError,
    BusinessRuleError,
    add_years,
    choose_date,
    schedule_dates,
    absence_end,
    calculate_salary,
    previous_month,
    build_storyline,
)


# --------------------------------------------------
# Test configuration
# --------------------------------------------------

HIRE = dt.date(2021, 3, 1)
AS_OF = dt.date(2026, 10, 31)


# --------------------------------------------------
# Test fixtures and helpers
# --------------------------------------------------

def make_outline(*slots):

    return CaseOutline.model_validate({
        "employeeNumber": "100101",
        "slots": list(slots)
    })


def make_content(*slots):

    return CaseContent.model_validate({
        "employeeNumber": "100101",
        "slots": list(slots)
    })


@pytest.fixture
def reference_case():
    """Load the existing AMEXIO reference dossier."""

    path = (
        Path(__file__).resolve().parents[1]
        / "case_model"
        / "reference_dossier.golden.json"
    )

    return Case.model_validate(
        json.loads(
            path.read_text(encoding="utf-8")
        )
    )


# --------------------------------------------------
# Calendar helpers
# --------------------------------------------------

def test_add_years_handles_leap_year():

    result = add_years(
        dt.date(2024, 2, 29), 1
    )

    assert result == dt.date(2025, 2, 28)


def test_choose_date_stays_inside_interval():

    result = choose_date(HIRE, AS_OF)

    assert HIRE <= result <= AS_OF


def test_invalid_date_interval_is_rejected():

    with pytest.raises(
        TimelineError,
        match="No valid date"
    ):
        choose_date(AS_OF, HIRE)


# --------------------------------------------------
# Appraisal dates
# --------------------------------------------------

def test_appraisal_is_dated_30_june():

    outline = make_outline({
        "slot": "S01",
        "type": "appraisal",
        "year": 2026,
        "rating": "Meets expectations"
    })

    dates = schedule_dates(
        outline, HIRE, AS_OF
    )

    assert dates["S01"] == dt.date(
        2026, 6, 30
    )


@pytest.mark.parametrize("year", [2020, 2027])
def test_appraisal_outside_employment_is_rejected(
    year
):

    outline = make_outline({
        "slot": "S01",
        "type": "appraisal",
        "year": year,
        "rating": "Meets expectations"
    })

    with pytest.raises(
        TimelineError,
        match="appraisal outside employment"
    ):
        schedule_dates(outline, HIRE, AS_OF)


# --------------------------------------------------
# Contract changes
# --------------------------------------------------

def test_permanent_contract_after_one_year():

    outline = make_outline({
        "slot": "S01",
        "type": "contract_change",
        "change": "made_permanent"
    })

    dates = schedule_dates(
        outline, HIRE, AS_OF
    )

    assert dates["S01"] >= dt.date(
        2022, 3, 1
    )


def test_salary_review_after_one_year():

    outline = make_outline({
        "slot": "S01",
        "type": "contract_change",
        "change": "salary_review"
    })

    dates = schedule_dates(
        outline, HIRE, AS_OF
    )

    assert dates["S01"] >= dt.date(
        2022, 3, 1
    )


def test_promotion_follows_qualifying_appraisal():

    outline = make_outline(
        {
            "slot": "S01",
            "type": "appraisal",
            "year": 2026,
            "rating": "Exceeds expectations"
        },
        {
            "slot": "S02",
            "type": "contract_change",
            "change": "promotion",
            "newPosition": "Senior Software Developer"
        }
    )

    dates = schedule_dates(
        outline, HIRE, AS_OF
    )

    assert dates["S02"] > dates["S01"]


def test_promotion_without_qualifying_appraisal_fails():

    outline = make_outline(
        {
            "slot": "S01",
            "type": "appraisal",
            "year": 2026,
            "rating": "Meets expectations"
        },
        {
            "slot": "S02",
            "type": "contract_change",
            "change": "promotion",
            "newPosition": "Senior Software Developer"
        }
    )

    with pytest.raises(
        TimelineError,
        match="qualifying appraisal"
    ):
        schedule_dates(outline, HIRE, AS_OF)


# --------------------------------------------------
# Medical checks
# --------------------------------------------------

def test_regular_medical_check_after_two_years():

    outline = make_outline({
        "slot": "S01",
        "type": "medical_check"
    })

    dates = schedule_dates(
        outline, HIRE, AS_OF
    )

    assert dates["S01"] >= dt.date(
        2023, 3, 1
    )


def test_initial_medical_check_for_new_employee():

    hire = dt.date(2026, 10, 1)

    outline = make_outline({
        "slot": "S01",
        "type": "medical_check"
    })

    dates = schedule_dates(
        outline, hire, AS_OF
    )

    assert hire <= dates["S01"] <= AS_OF


# --------------------------------------------------
# Training
# --------------------------------------------------

def test_training_fits_inside_employment():

    outline = make_outline({
        "slot": "S01",
        "type": "training",
        "durationDays": 5
    })

    dates = schedule_dates(
        outline, HIRE, AS_OF
    )

    end = dates["S01"] + dt.timedelta(days=4)

    assert end <= AS_OF


def test_training_that_cannot_fit_is_rejected():

    outline = make_outline({
        "slot": "S01",
        "type": "training",
        "durationDays": 5
    })

    hire = AS_OF - dt.timedelta(days=1)

    with pytest.raises(
        TimelineError,
        match="no valid date"
    ):
        schedule_dates(outline, hire, AS_OF)


# --------------------------------------------------
# Absence and termination
# --------------------------------------------------

def test_absence_end_stays_inside_employment():

    start = AS_OF - dt.timedelta(days=2)

    assert absence_end(start, AS_OF) == AS_OF


def test_absence_after_employment_is_rejected():

    start = AS_OF + dt.timedelta(days=1)

    with pytest.raises(
        TimelineError,
        match="Absence starts after"
    ):
        absence_end(start, AS_OF)


def test_termination_does_not_exceed_as_of():

    outline = make_outline({
        "slot": "S01",
        "type": "termination",
        "reason": "Resignation"
    })

    dates = schedule_dates(
        outline, HIRE, AS_OF
    )

    assert dates["S01"] == AS_OF


# --------------------------------------------------
# General timeline validation and repeatability
# --------------------------------------------------

def test_hire_after_as_of_is_rejected():

    outline = make_outline({
        "slot": "S01",
        "type": "medical_check"
    })

    with pytest.raises(
        TimelineError,
        match="hire date is after"
    ):
        schedule_dates(outline, AS_OF, HIRE)


def test_scheduling_is_deterministic():

    outline = make_outline(
        {
            "slot": "S01",
            "type": "training",
            "durationDays": 2
        },
        {
            "slot": "S02",
            "type": "appraisal",
            "year": 2026,
            "rating": "Meets expectations"
        },
        {
            "slot": "S03",
            "type": "medical_check"
        }
    )

    first = schedule_dates(
        outline, HIRE, AS_OF
    )

    second = schedule_dates(
        outline, HIRE, AS_OF
    )

    assert first == second

    assert all(
        HIRE <= day <= AS_OF
        for day in first.values()
    )


# --------------------------------------------------
# Business rules - salary calculations
# --------------------------------------------------

def test_salary_review_calculation():

    result = calculate_salary(
        Decimal("4350"),
        Decimal("3800"),
        Decimal("5200"),
        Decimal("1.03")
    )

    assert result == Decimal("4480.50")


def test_promotion_salary_calculation():

    result = calculate_salary(
        Decimal("4480.50"),
        Decimal("4800"),
        Decimal("6200"),
        Decimal("1.08")
    )

    assert result == Decimal("4838.94")


def test_salary_is_capped_at_position_maximum():

    result = calculate_salary(
        Decimal("5100"),
        Decimal("3800"),
        Decimal("5200"),
        Decimal("1.03")
    )

    assert result == Decimal("5200")


def test_salary_respects_position_minimum():

    result = calculate_salary(
        Decimal("4350"),
        Decimal("4800"),
        Decimal("6200"),
        Decimal("1.08")
    )

    assert result == Decimal("4800")


# --------------------------------------------------
# Business rules - invalid salary inputs
# --------------------------------------------------

def test_invalid_salary_range_is_rejected():

    with pytest.raises(
        BusinessRuleError,
        match="Invalid salary range"
    ):
        calculate_salary(
            Decimal("4350"),
            Decimal("6000"),
            Decimal("4000"),
            Decimal("1.03")
        )


def test_negative_salary_is_rejected():

    with pytest.raises(
        BusinessRuleError,
        match="Current salary must be positive"
    ):
        calculate_salary(
            Decimal("-4350"),
            Decimal("3800"),
            Decimal("5200"),
            Decimal("1.03")
        )


def test_salary_above_maximum_is_rejected():

    with pytest.raises(
        BusinessRuleError,
        match="Current salary exceeds"
    ):
        calculate_salary(
            Decimal("6000"),
            Decimal("3800"),
            Decimal("5200"),
            Decimal("1.03")
        )


def test_salary_reduction_is_rejected():

    with pytest.raises(
        BusinessRuleError,
        match="cannot reduce salary"
    ):
        calculate_salary(
            Decimal("4350"),
            Decimal("3800"),
            Decimal("5200"),
            Decimal("0.90")
        )


# --------------------------------------------------
# Notice date calculations
# --------------------------------------------------

def test_previous_month_handles_short_month():

    assert previous_month(
        dt.date(2026, 3, 31)
    ) == dt.date(2026, 2, 28)


def test_previous_month_handles_year_boundary():

    assert previous_month(
        dt.date(2026, 1, 31)
    ) == dt.date(2025, 12, 31)


# --------------------------------------------------
# Storyline generation - salary review
# --------------------------------------------------

def test_storyline_salary_review(
    reference_case,
    config
):

    outline = make_outline({
        "slot": "S01",
        "type": "contract_change",
        "change": "salary_review"
    })

    content = make_content({
        "slot": "S01",
        "summary": "Salary review.",
        "reason": "Annual salary review."
    })

    original = reference_case.model_dump_json()

    result = build_storyline(
        reference_case,
        outline,
        content,
        config
    )

    event = result["events"][0]

    assert event["type"] == "contract_change"

    assert Decimal(
        event["newSalary"]
    ) == Decimal("4480.50")

    # The case model must assign event IDs later.
    assert "id" not in event

    # Check compatibility with Giulia's input schema.
    StorylinesIn.model_validate({
        "storylines": [result]
    })

    # Original employment facts remain unchanged.
    assert reference_case.model_dump_json() == original


# --------------------------------------------------
# Storyline generation - appraisal
# --------------------------------------------------

def test_storyline_appraisal_resolves_name(
    reference_case,
    config
):

    outline = make_outline({
        "slot": "S01",
        "type": "appraisal",
        "year": 2026,
        "rating": "Meets expectations"
    })

    content = make_content({
        "slot": "S01",
        "summary": "Annual appraisal.",
        "comment": (
            "{{personas.P001.name}} "
            "met the objectives."
        )
    })

    result = build_storyline(
        reference_case,
        outline,
        content,
        config
    )

    event = result["events"][0]

    assert event["date"] == "2026-06-30"

    assert event["rating"] == (
        "Meets expectations"
    )

    assert event["comment"] == (
        "Jan de Vries met the objectives."
    )


# --------------------------------------------------
# Storyline generation - training
# --------------------------------------------------

def test_storyline_training_preserves_duration(
    reference_case,
    config
):

    outline = make_outline({
        "slot": "S01",
        "type": "training",
        "durationDays": 2
    })

    content = make_content({
        "slot": "S01",
        "summary": "Training event.",
        "course": "Secure Coding"
    })

    result = build_storyline(
        reference_case,
        outline,
        content,
        config
    )

    event = result["events"][0]

    assert event["course"] == "Secure Coding"
    assert event["durationDays"] == 2

    StorylinesIn.model_validate({
        "storylines": [result]
    })


def test_storyline_training_without_provider_fails(
    reference_case,
    config
):

    # Deliberately inject a missing provider.
    case = reference_case.model_copy(deep=True)

    case.organisations = {
        key: org
        for key, org in case.organisations.items()
        if org.kind != "training_provider"
    }

    outline = make_outline({
        "slot": "S01",
        "type": "training",
        "durationDays": 2
    })

    content = make_content({
        "slot": "S01",
        "summary": "Training event.",
        "course": "Secure Coding"
    })

    with pytest.raises(
        BusinessRuleError,
        match="training provider is missing"
    ):
        build_storyline(
            case,
            outline,
            content,
            config
        )


# --------------------------------------------------
# Storyline generation - termination
# --------------------------------------------------

def test_storyline_termination_notice(
    reference_case,
    config
):

    outline = make_outline({
        "slot": "S01",
        "type": "termination",
        "reason": "Resignation"
    })

    content = make_content({
        "slot": "S01",
        "summary": "Employment ends."
    })

    result = build_storyline(
        reference_case,
        outline,
        content,
        config
    )

    event = result["events"][0]

    assert event["date"] == "2026-10-31"
    assert event["noticeDate"] == "2026-09-30"

    StorylinesIn.model_validate({
        "storylines": [result]
    })


# --------------------------------------------------
# Storyline generation - invalid LLM response
# --------------------------------------------------

def test_storyline_missing_slot_is_rejected(
    reference_case,
    config
):

    outline = make_outline({
        "slot": "S01",
        "type": "medical_check"
    })

    content = make_content()

    with pytest.raises(
        ValueError,
        match="not answered"
    ):
        build_storyline(
            reference_case,
            outline,
            content,
            config
        )
