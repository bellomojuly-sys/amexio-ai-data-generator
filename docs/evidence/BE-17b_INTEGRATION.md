# BE-17b — Integration trial: generator v2 (PR #14) on `main`

Date: 8 Dec 2026 · Branch: `claude/sleepy-bardeen-d3hzyy` · Owner of the trial: Giulia

Goal: Robin's generator v2 (`Demo-Generator`, PR #14) on top of today's `main`
(case model v2.2, database with DB-03, Valentin's steps 5 and 8), so that the
whole chain can be shown on Monday 14 Dec. Robin's branch is **not** changed:
this branch is a trial merge of `origin/main` (`5160bc8`) and
`origin/Demo-Generator` (`3d82320`).

## What was done

1. `git merge origin/Demo-Generator` on a branch from `origin/main`.
2. Conflicts: only in `database/` (5 files, add/add). Robin's branch carries
   the first copy of Stylianos' database (`6cac80c`, before the review of
   PR #17). `main` has the reviewed version (`6aff018`, PR #21) and DB-03
   (PR #22). **Resolution: `database/` taken whole from `main`** (this also
   drops `database/test_database.py` and `database/conftest.py`, which `main`
   removed in `6aff018`).
3. Everything else from PR #14 merged without conflict: `generator/Second_demo_generator/`,
   `pipeline/llm.py`, `pipeline/generation.py`, `pipeline/placeholders.py` and their tests.

## Checks

| Check | Result |
|---|---|
| `python3 -m pytest` from the root | 717 passed, 1 skipped, 1 xfailed |
| Demo v1: `tsc --noEmit` | clean |
| Demo v1: `vitest run` | 60 passed, 7 skipped (golden: AMEXIO's package is not in git) |
| Offline run of the bridge (`demo_bridge.export_zip`, fake LLM, last step `documents`) | ZIP with 50 files, 10 cases |
| Every case of the ZIP loads with `load_case` | 10/10 (100101 … 100110) |
| Every filled document text has no `{{` left and no reported problem | 79/79 |

## Breaks found, each with an owner

| # | Break | Owner | What to do |
|---|---|---|---|
| 1 | PR #14 conflicts with `main` in `database/` (old copy of the database) | Robin | Merge `main` into `Demo-Generator`, take `database/` from `main` (as done here) |
| 2 | PR #14 says "rebased on main (2 Dec)", but it is 18 commits behind: PR #21 and #22 (DB-03) came on 3 Dec | Robin | Same merge as #1; then CI green on the PR |
| 3 | The bridge calls `run_chain` without `conn`: runs of the demo are not saved in `case.db` (DB-03) | Robin, Mike | **Decided 8 Dec (Giulia):** for Monday the demo only exports the ZIP; saving demo runs in `case.db` comes after the demo, with DB-04 (the page runs in the browser and has no approved run in `case.db`) |
| 4 | `test_studio_bridge.py` is skipped: `pymupdf` is not in `requirements.txt`, so CI never runs the studio step | Robin, Giulia | **Decided 8 Dec (Giulia):** `pymupdf==1.26.3` added to `requirements.txt` (the version Pyodide ships, so CI runs what the page runs); studio tests now 20 passed, 1 skipped (AMEXIO's package not in git) |
| 5 | `test_document_text_sees_no_names` is xfail: step 5 fills placeholders in event texts, so Part 3 sees names | Valentin | Leave the placeholders for Fill (step 8), as asked on 2 Dec; then remove the marker |
| 6 | Not tried here: Daniel's studio templates in the run, AMEXIO's import package (PDFs + `import.xml`, made in JS by `v1_export/`), a run with the real model (BE-11, needs `LLM_API_KEY`) | Daniel, Robin, Giulia | Full trial with the three of us before Friday 11 Dec |
| 7 | BR-09 still open: `signed_by: P002` on EVT-004 in 100101 must come from Robin's AMEXIO preset too | Robin, Giulia | After #1, together |

## Not changed

- The case model (v2.2) and the pipeline contract: no change was needed for the merge.
- Robin's branch `Demo-Generator`: untouched.
