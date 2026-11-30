
"""
Step 8 - Document record preparation.

Owner: Valentin

Prepares document records before Fill runs.

Document IDs are assigned by the case model.
Metadata follows the existing HR document
specifications, never LLM-generated values.

Integration proposal pending team approval.
"""

from __future__ import annotations

from case_model import CaseModel

from .contracts import CmIdOutput
from .document_plan import plan_case


# --------------------------------------------------
# HR document metadata rules
# --------------------------------------------------

DOCUMENT_METADATA = {
    "performance_appraisal": {
        "confidential": False,
        "tags": ["appraisal", "review"]
    },
    "contract_amendment": {
        "confidential": True,
        "tags": ["contract", "amendment"]
    },
    "termination_letter": {
        "confidential": True,
        "tags": ["termination", "legal"]
    }
}


# --------------------------------------------------
# Prepare document records
# --------------------------------------------------

def prepare_document_records(
    cm: CmIdOutput
) -> CmIdOutput:
    """
    Create missing records for planned documents.

    Existing documents remain unchanged.

    Only documents requiring LLM-generated text
    are handled here. Templated documents remain
    the responsibility of the document/export layer.
    """

    prepared_cases = []

    for case in cm.cases:

        builder = CaseModel.from_case(case)

        plan = plan_case(case)

        for planned in plan.documents:

            # Check whether the document already exists.
            matches = [
                document
                for document in builder.documents.values()
                if document.event_id == planned.event_id
                and document.type == planned.type
            ]

            if len(matches) > 1:
                raise ValueError(
                    f"Employee {case.case_number}: "
                    f"ambiguous document record "
                    f"for {planned.doc}"
                )

            # Preserve existing records.
            if matches:
                continue

            if planned.type not in DOCUMENT_METADATA:
                raise ValueError(
                    f"Missing metadata rules for "
                    f"{planned.type}"
                )

            event = case.events[planned.event_id]

            rules = DOCUMENT_METADATA[planned.type]

            document_date = event.date

            # Termination letters are dated on the
            # notice date, not the last working day.
            if planned.type == "termination_letter":

                if event.notice_date is None:
                    raise ValueError(
                        f"Employee {case.case_number}: "
                        "termination notice date missing"
                    )

                document_date = event.notice_date

            # Copy participant references from
            # the authoritative event.
            participants = list(
                event.participant_ids
            )

            # Include the actual signer if different
            # from the existing event participants.
            if (
                event.signed_by is not None
                and event.signed_by not in participants
            ):
                participants.append(
                    event.signed_by
                )

            metadata = {
                "employee_id": case.case_number,
                "document_type": planned.type,
                "document_date": document_date,
                "confidential": rules["confidential"],
                "tags": list(rules["tags"])
            }

            # The case model assigns the document ID.
            builder.add_document(
                type=planned.type,
                event_id=planned.event_id,
                participant_ids=participants,
                metadata=metadata
            )

        prepared_cases.append(
            builder.build()
        )

    return CmIdOutput(
        cases=prepared_cases,
        corrections=list(cm.corrections)
    )
