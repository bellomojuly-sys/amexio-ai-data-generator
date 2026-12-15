# UI v2 — current app next to the proposal

A redesign **proposal** for the AMEXIO Dossier Generator, built as a separate clickable prototype so the team and AMEXIO can compare it with the current app before anything is built for real. It changes nothing in the current app.

- **Open the prototype:** open [`index.html`](index.html) in a browser. No server, no install, nothing is generated. *Start over* in the dark strip at the top resets it.
- **Sample data:** copied from real runs of the current app on `main` (fake model, offline, 15 Dec 2026): run `GEN-2026-0001` for the wizard (5 employees, 49 events, 27 documents), runs `GEN-2026-0001` to `0004` for Monitoring. See [`data.js`](data.js).
- **Screenshots:** `screenshots/current/` is the app on `main`; `screenshots/new/` is this prototype. All at 1440 × 900.

## The feedback this answers (AMEXIO, 19 Nov and 14 Dec)

| # | Feedback | Where the proposal answers it |
|---|---|---|
| **1** | Two kinds of users: technical consultants change the configuration, business consultants use presets. Configure should be skippable. | Configure opens with a choice, *Use preset settings* or *Customise* ([§3](#3-configure)) |
| **2** | Step 2's "done" message is missing in the step list. | Every step, Configure included, shows a completion line ([§4](#4-the-step-list)) |
| **3** | The Next button is at the top and easy to miss after scrolling. | A fixed action bar at the bottom of every step ([§7](#7-event-content)) |
| **4** | The raw JSON above the readable table confuses non-technical users. | A progress indicator while a step runs; prompts, answers and JSON in a collapsed *Technical details* panel ([§5](#5-while-a-step-runs), [§6](#6-personas)) |
| **5** | Keep: the step list with completion messages, no going back, the clickable template editor, one style for generator and monitoring. | Kept and tightened ([§2](#2-example-documents-template-editor), [§4](#4-the-step-list), [§11](#11-a-finished-step), [§12](#12-monitoring)) |
| **6** | "Keep it simple": fewer things on screen, clear for a non-technical user. | One employee or one document at a time; the Result step leads with the download ([§7](#7-event-content)–[§10](#10-result)) |

---

## 1. Example documents, before any PDF

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td><img src="screenshots/current/01-example-documents-empty.png" width="480"></td>
<td><img src="screenshots/new/01-example-documents-empty.png" width="480"></td></tr></table>

**What changed:** the step says what the PDFs are used for and that it is optional. The skip moved from a button inside the card to the action bar (*Skip to Configure*), the same place as every other step's next action.
**Answers:** 1 (optional for business consultants), 3.

## 2. Example documents, template editor

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td><img src="screenshots/current/01b-example-documents-loaded.png" width="480"></td>
<td><img src="screenshots/new/01b-example-documents-loaded.png" width="480"><br><img src="screenshots/new/01c-template-editor-click.png" width="480"></td></tr></table>

**What changed:**
- The clickable template editor stays, with the same previews (made by the studio's own code). Clicking a field now opens a small editor in place: field name, sample value, *use this field*.
- Five cards become two: the documents with the page, and *What your documents say*, which lists only the **2 settings that differ** from the preset instead of all 7.
- The fields table, the full comparison, *Export templates* and *Detect fields with Portkey* move to *Technical details*.
- *Apply* is the main button in the action bar.

**Answers:** 5 (template editor kept), 6.

## 3. Configure

<table><tr><th>Current</th><th>Proposal: preset</th><th>Proposal: customise</th></tr><tr>
<td><img src="screenshots/current/02-configure.png" width="320"></td>
<td><img src="screenshots/new/02-configure-preset.png" width="320"></td>
<td><img src="screenshots/new/02b-configure-customise.png" width="320"></td></tr></table>

**What changed:**
- The step opens with one choice. **Use preset settings** (for business consultants) shows the run's settings as a short read-only summary, so you see what you are running and press Next. **Customise** (for technical consultants) opens the full form.
- The departments JSON box becomes a table (department, position, salary from, salary to, manager role). The JSON is still under *Technical details*.
- Shares are typed as percentages (20, not 0.2). *Run all steps* is gone: the run goes step by step, as the client asked.

**Answers:** 1, 6.

## 4. The step list

<table><tr><th>Current</th><th>Proposal (end of a run)</th></tr><tr>
<td><img src="screenshots/current/02c-rail-configure-no-done.png" width="300"></td>
<td><img src="screenshots/new/02d-rail-all-done.png" width="300"></td></tr></table>

**What changed:** every finished step shows a check and what it produced (*Done · preset settings*, *Done · 5 employees*, *Done · 49 events*). Configure has one now. Later steps show a lock until you reach them.
**Answers:** 2, 5.

## 5. While a step runs

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td>When the page asks Claude from the browser, a box streams the model's raw JSON answer above the step. The local fake model answers at once, so there was nothing to capture.</td>
<td><img src="screenshots/new/03a-running-progress.png" width="480"></td></tr></table>

**What changed:** a progress bar and the stages in plain words (*Writing the employees*, *Giving each employee a number*), marked *model* or *code*. The raw answers can be read afterwards under *Technical details*.
**Answers:** 4.

## 6. Personas

<table><tr><th>Current (call opened)</th><th>Proposal</th><th>Proposal, technical details opened</th></tr><tr>
<td><img src="screenshots/current/03c-personas-llm-call-open.png" width="320"></td>
<td><img src="screenshots/new/03-personas.png" width="320"></td>
<td><img src="screenshots/new/03c-personas-technical-details-open.png" width="320"></td></tr></table>

**What changed:** the employee table comes first, with salaries as euros and one date format. The "LLM calls" card with prompt, answer and token counts moved from above the table into the collapsed *Technical details* panel at the bottom. Technical consultants keep everything; business consultants are not shown it.
**Answers:** 4, 6.

## 7. Event content

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td><img src="screenshots/current/04-event-content.png" width="300"></td>
<td><img src="screenshots/new/04-event-content-full.png" width="480"></td></tr>
<tr><th>Current, scrolled to the end</th><th>Proposal, scrolled to the end</th></tr><tr>
<td><img src="screenshots/current/04b-event-content-scrolled-viewport.png" width="480"></td>
<td><img src="screenshots/new/04b-event-content-scrolled-viewport.png" width="480"></td></tr></table>

**What changed:**
- Four long tables (event plan, summaries, 49 dated events, all employees at once) become **one timeline per employee**. Pick an employee at the top; the timeline reads by year in plain sentences (*Appraisal 2024 · Meets expectations · Signed by M. Bakker*).
- Placeholders such as `{{personas.P001.name}}` are shown filled in; the raw text is under *Technical details*.
- At the end of the page the next action is still on screen. In the current app it is about 5,800 pixels up.

**Answers:** 3, 4, 6.

## 8. Approving the run

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td>A browser pop-up: "Approve this configuration and generate dossiers? The run will appear in Monitoring."</td>
<td><img src="screenshots/new/05a-approve-before-documents.png" width="480"></td></tr></table>

**What changed:** the human check before generation stays (system design v2). It now sits in the action bar, saying what will happen (*27 documents for 5 employees, saved to Monitoring*), instead of a browser pop-up.
**Answers:** 3, 6.

## 9. Document text

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td><img src="screenshots/current/05-document-text.png" width="300"></td>
<td><img src="screenshots/new/05-document-text.png" width="480"></td></tr></table>

**What changed:** 27 documents in one long page become **one document at a time**, shown as a page the way AMEXIO will see it. Pick the employee at the top and the document on the left. The "as written" text with placeholders, the 5 model calls and the document plan are under *Technical details*.
**Answers:** 4, 6.

## 10. Result

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td><img src="screenshots/current/06b-result-after-export.png" width="320"></td>
<td><img src="screenshots/new/06b-result-after-download.png" width="480"></td></tr></table>

**What changed:**
- The step leads with the file: what is in the ZIP, and *Download ZIP* in the action bar.
- Seven equal number tiles become four that matter to a consultant: dossiers, events, documents, and an estimate of the Claude cost.
- The import check is written as one plain sentence (*confirm the "Contract amendment" type exists in Content Server first*).
- The case JSON, the trace table and the token counts are under *Technical details*. The header's *Export files* button is gone: one place to download.

**Answers:** 4, 6.

## 11. A finished step

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td>Clicking an earlier step in the list opens it with all its controls working, so settings can be changed after later steps ran.</td>
<td><img src="screenshots/new/02c-configure-finished-locked.png" width="480"></td></tr></table>

**What changed:** finished steps can be opened to look at, but are **locked**, with a note saying so and a button back to the current step. This is the "no going back" the client wants to keep. The current app actually lets you go back and change things.
**Answers:** 5.

## 12. Monitoring

<table><tr><th>Current</th><th>Proposal</th></tr><tr>
<td><img src="screenshots/current/07b-monitoring-full.png" width="480"></td>
<td><img src="screenshots/new/07-monitoring.png" width="480"><br><img src="screenshots/new/07b-monitoring-all-kpis.png" width="480"></td></tr></table>

**What changed:**
- Monitoring now uses the generator's own top bar, cards, type and colours. Before, it was a separate page in a frame with its own header and a *Back to generator* link.
- The content is the same (12 KPIs, the four that matter most, the chart, runs, targets). The chart is now the largest thing on the page.
- The KPI cards show the number, the target status and the change against the previous run. The *How to read this page* box is gone: the page explains itself.

**Answers:** 5, 6.

---

## Visual polish (all screens)

The brand stays: cobalt `#23439b`, IBM Plex Sans, Archivo and IBM Plex Mono. The polish follows the [unslop](https://github.com/heydamir/unslop) method by Damir Sokolovsky (CC BY 4.0). Its audit of the current app found *light slop*, so only the signs it found were fixed:

| Sign in the current app | Change |
|---|---|
| Headings at weight 700–800 | 600 at most; hierarchy from size |
| Uppercase spaced labels (`FEEDBACK · AS WRITTEN`, `AMEXIO DATA GENERATOR · DATANOVA`) | Sentence case |
| Italic empty states | Plain text |
| Three date formats (`31/10/2026`, `2026-10-31`, `30-06-2024`) | One format in the interface: `30 Jun 2024` |
| Raw `{{placeholders}}` shown to users | Filled in; raw text under Technical details |
| Rows of 7 equal tiles (Result) and 4 equal cards (Monitoring) | 4 numbers; one main chart below |
| Spacing off the 4 px grid (18 px, 14 px, 7/9 px) | 4 px grid |
| One 6 px corner for everything | 8 px controls, 12 px cards |

One recurring detail: the **employee number as a dossier tab** (`100101`) wherever an employee appears.

## Found while comparing (outside this proposal)

- **Apply to Configure breaks the run.** On `main`, after *Apply to Configure* with example PDFs (which sets *Data as of* to 30 Jun 2025), Event content stops with `no valid date between 2025-07-01 and 2025-06-30`. The prototype only shows the intended flow.
- **Date format inside the documents.** The generated document text writes dates as `30-06-2023`. The prototype shows the text as the pipeline wrote it; aligning it is a pipeline choice.

## What the prototype does not do

It runs nothing. Every number comes from `data.js`. File upload always shows the 3 sample PDFs. Customise fields can be edited but don't change the sample run. *Add position*, template export, Portkey detection and the download show a short message instead of doing the work. Claude mode is not shown.

## Feedback form

Per screen: keep it, change it, or drop it?

| # | Screen | Keep / change / drop | Why |
|---|---|---|---|
| 1 | Example documents, empty | | |
| 2 | Template editor | | |
| 3 | Configure: preset or customise | | |
| 4 | Step list with completion lines and locks | | |
| 5 | Progress indicator while running | | |
| 6 | Personas | | |
| 7 | Event content timeline | | |
| 8 | Approve in the action bar | | |
| 9 | Document text, one page at a time | | |
| 10 | Result | | |
| 11 | Locked finished steps | | |
| 12 | Monitoring in the same style | | |
| — | Fixed action bar at the bottom | | |
| — | Technical details collapsed by default | | |
