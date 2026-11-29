
"""
Step 8 - Fill document placeholders.

Owner: Valentin

Resolves AI-generated placeholders using
validated facts from the case model.
"""

from case_model.fill import (
    PLACEHOLDER,
    fact_paths,
    fill_text,
    UnresolvedPlaceholders,
)

from case_model.format_rules import Money
from case_model.lookup import get_fact

from .contracts import (
    CmIdOutput,
    DocumentTexts,
    check_document_texts,
)

from .document_plan import plan_case


def resolve_document_sections(
    cm: CmIdOutput,
    texts: DocumentTexts,
) -> dict:

    # Index existing cases by employee number
    cases = {
        case.case_number: case
        for case in cm.cases
    }

    received = {}

    # Validate incoming document responses
    for case_texts in texts.texts:

        number = case_texts.employee_number

        if number not in cases:
            raise ValueError(
                f"Unknown employee: {number}"
            )

        if number in received:
            raise ValueError(
                f"Duplicate document texts: {number}"
            )

        received[number] = case_texts

    result = {}

    # Process every case
    for number, case in cases.items():

        plan = plan_case(case)

        if not plan.documents:

            if number in received:
                check_document_texts(
                    plan,
                    received[number]
                )

            continue

        if number not in received:
            raise ValueError(
                f"Missing document texts: {number}"
            )

        case_texts = received[number]

        # Check document keys and required sections
        check_document_texts(
            plan,
            case_texts
        )

        # Only permit printable case-model facts
        allowed_paths = set(fact_paths(case))

        # Support explicit salary.amount paths
        # defined in the pipeline contract
        for path in list(allowed_paths):
            if isinstance(get_fact(case, path), Money):
                allowed_paths.add(
                    f"{path}.amount"
                )

        result[number] = {}

        for document in case_texts.documents:

            sections = {}

            for section, text in document.sections.items():

                # Detect invalid placeholders
                unknown = {
                    path: "Not an allowed printable fact"
                    for path in PLACEHOLDER.findall(text)
                    if path not in allowed_paths
                }

                if unknown:
                    raise UnresolvedPlaceholders(unknown)

                # Resolve and format authoritative facts
                sections[section] = fill_text(
                    case,
                    text
                )

            result[number][document.doc] = sections

    return result
