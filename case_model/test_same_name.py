"""AX-067 — two personas with the same name stay distinct by ID."""

from case_model import CaseModel, Money
from case_model.storage import load_case, save_case


def _two_jans():
    """Jan de Vries the employee (P001) and Jan de Vries the manager (P002)."""
    case = CaseModel("100101")
    case.set_dossier(employee_number="100101")
    employer = case.add_organisation(name="Acme Logistics B.V.", kind="employer")
    employee = case.add_persona(name="Jan de Vries", role="employee", organisation_id=employer)
    manager = case.add_persona(name="Jan de Vries", role="manager", organisation_id=employer)
    case.add_employment(
        persona_id=employee, organisation_id=employer, position="Software Developer",
        department="IT", start_date="2021-03-01", contract_type="Permanent", hours=40,
        salary=Money(amount="4350.00", currency="EUR"),
    )
    case.add_event(type="hire", date="2021-03-01", participant_ids=[employee])
    appraisal = case.add_event(type="appraisal", date="2026-06-30", year=2026,
                               rating="Exceeds expectations",
                               participant_ids=[employee, manager], signed_by=manager)
    return case.build(), employee, manager, appraisal


def test_two_personas_with_the_same_name_stay_distinct(tmp_path):
    case, employee, manager, appraisal = _two_jans()

    assert employee != manager
    assert case.events[appraisal].signed_by == manager

    save_case(case, tmp_path)
    loaded = load_case(tmp_path)
    assert loaded.personas[employee].role == "employee"
    assert loaded.personas[manager].role == "manager"
