
# Dates & Participants and Fill Implementation

**Author:** Valentin Mirchev
**Project:** AMEXIO AI Data Generator
**Team:** Datanova
**Branch:** valentin/dates-and-fill
**Pipeline contract:** v1.1

## 1. Purpose

This document describes the implementation of my two assigned
stages within the AMEXIO Data Generator backend:

- Stage 5: Dates & Participants.
- Stage 8: Fill.

The implementation addresses two major risks identified
during our project risk analysis: AI hallucinations and
incorrect or inconsistent metadata.

The main architectural principle is that AI proposes
content, while deterministic application code controls
important facts, relationships and validation.

## 2. Stage 5 - Dates & Participants

Stage 5 receives validated employee cases, storyline
outlines and AI-generated event content.

The implementation is responsible for:

- Deterministic event scheduling.
- Employment timeline validation.
- Appraisal dates and ratings.
- Salary calculations and salary boundaries.
- Promotions and contract changes.
- Medical check scheduling.
- Training and absence periods.
- Termination and notice dates.
- Participant and appraisal signer selection.
- Integration with the existing case model.

Event IDs and participant references are assigned
through the existing case model.

The LLM does not independently determine these values.

### Implementation files

| File | Responsibility |
|---|---|
| pipeline/dates.py | Event scheduling and business rules |
| pipeline/participants.py | Participants, signers and case-model ingestion |

## 3. Stage 8 - Fill

Stage 8 receives validated cases and AI-generated
document text containing placeholders.

The implementation resolves placeholders using
authoritative facts from the case model.

For example:

Input:
`Employee {{personas.P001.name}}`

Output:
`Employee Jan de Vries`

Unknown persona IDs, invalid fact paths and malformed
placeholders are rejected.

The Fill implementation also validates document
coverage, document keys and required sections.

Missing document records are prepared through the
case-model builder. Existing IDs and metadata are
preserved during placeholder resolution.

### Implementation files

| File | Responsibility |
|---|---|
| pipeline/fill.py | Placeholder validation, resolution and text storage |
| pipeline/document_records.py | Document preparation and metadata rules |

Document record preparation currently handles the
document types requiring LLM-generated text.

The remaining templated documents are outside
the scope of this implementation.

## 4. Hallucination Mitigation

The implementation separates AI-generated narrative
content from deterministic data management.

Application code controls:

- IDs and references.
- Event dates.
- Salary calculations.
- Employment boundaries.
- Participant selection.
- Appraisal signers.
- Document metadata.

Invalid placeholders and references cause validation
to fail rather than being silently accepted.

When a validation error occurs during the generation
pipeline, the existing ChainError and monitoring
mechanisms record the responsible stage and error.

Cases are saved only after all pipeline stages
have completed successfully.

This reduces the risk of inconsistent generated data,
but does not guarantee that every semantic hallucination
inside free-form text can be detected.

## 5. Testing and Validation

Testing was performed using pytest and the existing
FakeLLM implementation.

The original repository contained 396 passing tests.

My implementation adds 96 passing tests, bringing
the complete regression suite to 492 tests.

### Test breakdown

| Test file | Tests |
|---|---:|
| pipeline/test_fill.py | 18 |
| pipeline/test_dates.py | 35 |
| pipeline/test_participants.py | 9 |
| pipeline/test_dates_pipeline.py | 6 |
| pipeline/test_fill_pipeline.py | 8 |
| pipeline/test_stress.py | 20 |
| Total additional tests | 96 |

### Final local test result

- Tests passed: 492
- Tests failed: 0
- Execution time: 3.27 seconds
- Test environment: Windows, Python, pytest, FakeLLM
- Verification date: 29 November 2026

### Multi-seed testing

The complete generation pipeline was tested using
20 different deterministic generation seeds.

Each run generated 10 employee dossiers, resulting
in 200 dossier generations across the tested runs.

The tests verified:

- Employment boundaries.
- Event date consistency.
- Participant references.
- Appraisal signer references.
- Document metadata.
- Placeholder resolution.
- Case persistence.
- Monitoring traces.

### Non-happy-flow testing

Deliberately introduced invalid inputs included:

- Unknown persona IDs.
- Unsupported placeholder paths.
- Missing document responses.
- Duplicate employee responses.
- Invalid employment dates.
- Invalid salary ranges.
- Missing appraisal signers.
- Missing document records.

The tests verify that specific known invalid inputs
are rejected and that a tested Fill failure prevents
the generated cases from being saved.

These results demonstrate the behaviour of the
implemented controls in the tested scenarios.

They should not be interpreted as a measured
hallucination detection rate for real LLM output.

## 6. Pipeline Integration

Both assigned stages replace the temporary
implementations previously used by the pipeline.

Stage 5 now calls:

`participants.dates_and_participants`

Stage 8 now calls:

`fill.fill_stage`

Both stages retain the existing input and output
contracts and use the team's existing orchestration
and monitoring functionality.

## 7. Collaborative Integration Changes

Changes to other team members' files were
deliberately kept minimal.

### Plot compatibility

A single condition was modified in pipeline/plot.py
to prevent salary reviews for employee positions
without configured salary limits.

This resolved an integration failure involving
reference employees with unconfigured positions.

The change preserves strict salary validation
instead of inventing missing salary ranges.

### Termination letter consistency

A small modification was made to pipeline/generation.py
so termination letters receive the notice date as
their document-date placeholder.

This aligns the document date with its metadata
while preserving the actual employment end date.

Both changes are subject to review by the
responsible team members.

### Windows compatibility

A small change was made to case_model/storage.py
to ensure consistent JSON line endings across
operating systems.

### Cleanup

The obsolete temporary implementations were removed
after checking that no tracked references remained.

The backend handoff documentation and pipeline
implementation status were updated accordingly.

## 8. Known Limitations and Open Decisions

- External manager employment histories are not
  always available.

- Manager identity matching currently relies on names
  rather than shared employee identifiers.

- External managers without employment histories
  are assumed available.

- Director fallback behaviour requires team review.

- Proposed salary increases, medical results,
  notice periods and working-hours rules require
  stakeholder confirmation.

- Document record creation ownership requires
  team agreement.

- HR document metadata rules should eventually
  be maintained in shared configuration.

- Event summary preservation requires further
  coordination with the case-model implementation.

- Real Claude output has not been verified through
  these offline tests.

- OpenText import compatibility requires separate
  integration testing.

The implementation is therefore an integrated
and tested prototype, not a production-ready system.

## 9. Conclusion

The Dates & Participants and Fill implementations
translate the project's hallucination mitigation
strategy into working backend functionality.

Both stages are integrated into the existing
generation pipeline and supported by unit,
regression and end-to-end tests.

The implementation maintains the case model as
the authoritative source of truth while allowing
the AI to generate realistic narrative content.
