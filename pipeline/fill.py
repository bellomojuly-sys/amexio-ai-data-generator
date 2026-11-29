
"""
Step 8 - Fill document placeholders.

Owner: Valentin

Resolves AI-generated placeholders using
validated facts from the case model.

Prepares missing document records and stores
resolved document text while preserving
authoritative metadata and relationships.
"""

from case_model.fill import (
    PLACEHOLDER,
    fact_paths,
    fill_text,
    UnresolvedPlaceholders,
)

from case_model.case_model import CaseModel
from case_model.format_rules import Money
from case_model.lookup import get_fact

from .contracts import (
    CmIdOutput,
    DocumentTexts,
    check_document_texts,
)

from .document_plan import plan_case
from .document_records import prepare_document_records


# --------------------------------------------------
# Resolve document placeholders
# --------------------------------------------------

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


# --------------------------------------------------
# Store resolved document text
# --------------------------------------------------

def fill(
    cm: CmIdOutput,
    texts: DocumentTexts,
) -> CmIdOutput:
    """
    Resolve and store document text using the
    authoritative case model.

    Existing IDs and metadata remain unchanged.
    """

    resolved = resolve_document_sections(cm, texts)

    completed_cases = []

    for case in cm.cases:

        builder = CaseModel.from_case(case)

        plan = plan_case(case)

        case_sections = resolved.get(
            case.case_number, {}
        )

        for planned in plan.documents:

            # Match the planned document to an
            # existing document in the case model.
            matches = [
                document
                for document in case.documents.values()
                if document.event_id == planned.event_id
                and document.type == planned.type
            ]

            if not matches:
                raise ValueError(
                    f"Employee {case.case_number}: "
                    f"missing document record for "
                    f"{planned.doc} "
                    f"({planned.type}, {planned.event_id})"
                )

            if len(matches) > 1:
                raise ValueError(
                    f"Employee {case.case_number}: "
                    f"ambiguous document record for "
                    f"{planned.doc}"
                )

            document = matches[0]

            sections = case_sections[planned.doc]

            # Preserve the section order from the
            # document plan.
            final_text = "\n\n".join(
                sections[section]
                for section in planned.sections
            )

            # Update only the document text.
            builder.documents[document.id] = (
                document.model_copy(
                    update={"text": final_text}
                )
            )

        # Validate the completed case.
        completed_cases.append(builder.build())

    return CmIdOutput(
        cases=completed_cases,
        corrections=list(cm.corrections)
    )


# --------------------------------------------------
# Complete pipeline Fill stage
# --------------------------------------------------

def fill_stage(
    cm: CmIdOutput,
    texts: DocumentTexts
) -> CmIdOutput:
    """
    Prepare missing document records and
    resolve all document text.

    No case is returned if validation fails.
    """

    prepared = prepare_document_records(cm)

    return fill(
        prepared,
        texts
    )
