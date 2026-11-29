
"""
Tests for Step 5 - Dates & Participants.

Owner: Valentin

Tests deterministic event scheduling,
employment boundaries and invalid timelines.
"""

import datetime as dt

import pytest

from pipeline.contracts import CaseOutline

from pipeline.dates import (
    TimelineError,
    add_years,
    choose_date,
    schedule_dates,
    absence_end,
)


HIRE = dt.date(2021, 3, 1)
AS_OF = dt.date(2026, 10, 31)


def make_outline(*slots):

    return CaseOutline.model_validate({
        "employeeNumber": "100101",
        "slots": list(slots)
    })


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
# General validation and repeatability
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
