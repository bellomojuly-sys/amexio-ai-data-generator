"use strict";
// UI v2 prototype. Plain JS, no build, no backend: open index.html in a browser.
// Every value on screen comes from window.SAMPLE (data.js), copied from real runs of the current app.
const D = window.SAMPLE;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// One date format everywhere (the current app shows three).
function day(iso) {
  if (!iso) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : iso;
}
const euro = (n, dec = 0) => "€" + Number(n).toLocaleString("en-GB", { minimumFractionDigits: dec, maximumFractionDigits: dec });
const num = (n) => Number(n).toLocaleString("en-GB");
const pct = (x) => `${Math.round(x * 100)}%`;
const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const words = (s) => cap(String(s || "").replace(/_/g, " "));
const tabNo = (n) => `<span class="tab-no">${esc(n)}</span>`;
const CARET = `<svg class="caret" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M6 4l4 4-4 4"/></svg>`;
const CHECK = `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2"><path d="M3.5 8.5l3 3 6-7"/></svg>`;
const LOCK = `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3.5" y="7" width="9" height="6.5" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 015 0v2"/></svg>`;
function marks(text) {   // show {{placeholders}} as marks (technical view only)
  return esc(text).replace(/\{\{\s*[^{}]*?\s*\}\}/g, (m) => `<mark>${m}</mark>`);
}
function table(cols, rows, opts = {}) {
  if (!rows.length) return `<p class="muted">Nothing here.</p>`;
  return `<div class="table-wrap"><table><thead><tr>${cols.map((c) => `<th class="${c.r ? "r" : ""}">${esc(c.label)}</th>`).join("")}</tr></thead><tbody>${
    rows.map((r, i) => `<tr ${opts.rowAttr ? opts.rowAttr(r, i) : ""}>${cols.map((c) => `<td class="${c.r ? "r" : ""}">${c.html ? c.html(r, i) : esc(c.get(r, i) ?? "—")}</td>`).join("")}</tr>`).join("")
  }</tbody></table></div>`;
}
function tech(title, meta, body, key) {
  const open = S.techOpen[key] ? "open" : "";
  return `<details class="tech" data-tech="${key}" ${open}><summary>${CARET}<span class="t">${esc(title)}</span><span class="meta">${esc(meta)}</span></summary><div class="tech-body">${body}</div></details>`;
}
const tokens = (c) => `≈${num(c.tokIn)} in · ≈${num(c.tokOut)} out tokens · ≈$${((c.tokIn * 2 + c.tokOut * 10) / 1e6).toFixed(4)}`;
function calls(stage) {
  const list = D.calls.filter((c) => c.stage === stage);
  return list.map((c, i) => {
    const k = `${stage}-${i}`, tab = S.callTab[k] || "Answer";
    const body = tab === "Prompt" ? `<pre class="box">${esc(c.prompt)}</pre>` : tab === "Answer" ? `<pre class="box">${esc(c.answer)}</pre>`
      : `<div class="banner ok">Code accepted the first answer: no correction.</div>`;
    return `<details class="call" ${S.callOpen[k] ? "open" : ""} data-call="${k}"><summary><b>${esc(stageName(stage))} · call ${i + 1}</b>
      <span class="chip ${c.ok ? "ok" : "err"}">${c.ok ? "valid" : "failed"}</span><span class="muted mono">${tokens(c)} · retries ${c.retries}</span></summary>
      <div class="call-body"><div class="tabs" role="tablist">${["Prompt", "Answer", "Corrections"].map((t) => `<button role="tab" aria-selected="${t === tab}" data-act="calltab" data-k="${k}" data-t="${t}">${t}</button>`).join("")}</div>${body}</div></details>`;
  }).join("");
}
const STAGE_NAMES = { personas: "Personas", cm_id: "CM ID", plot: "Plot", event_content: "Event content", dates_participants: "Dates & participants", document_plan: "Document plan", document_text: "Document text", fill: "Fill" };
const stageName = (s) => STAGE_NAMES[s] || s;

// ---------------------------------------------------------------------------
// Data shaped for the screens
// ---------------------------------------------------------------------------
const EMP = D.employees;
const empOf = (n) => EMP.find((e) => e.employeeNumber === n);
const docsOf = (n) => D.documents.filter((d) => d.employee === n);
const allEvents = Object.values(D.timeline).flat();
const VARIETY_TOTAL = D.monitor.variety.length;
const VARIETY_COVERED = D.monitor.variety.filter((v) => v.covered_by_runs).length;

const STEPS = [
  { id: "docs", label: "Example documents", optional: true },
  { id: "configure", label: "Configure" },
  { id: "personas", label: "Personas" },
  { id: "events", label: "Event content" },
  { id: "documents", label: "Document text" },
  { id: "result", label: "Result" },
];
// What runs while a step is generated: a progress indicator, not streaming JSON (feedback point 4).
const RUNS = {
  personas: [["Writing the employees", "model"], ["Giving each employee a number", "code"]],
  events: [["Planning each employee's events", "code"], ["Writing what happens in each event", "model"], ["Setting dates and participants", "code"]],
  documents: [["Planning the documents", "code"], ["Writing the document text", "model · 5 calls"], ["Filling in names, dates and amounts", "code"], ["Checking AMEXIO's import package", "code"]],
};

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const fresh = () => ({
  view: "gen", step: 0, viewing: null, running: null, confirm: false,
  docsLoaded: false, docsApplied: false, docsSkipped: false, docSel: 1, docView: "template", target: null, edits: {},
  config: "preset", custom: JSON.parse(JSON.stringify(D.config)),
  emp: 0, docEmp: 0, doc: 0, downloaded: false,
  monTab: "overview", monKpi: "pass_rate",
  techOpen: {}, callOpen: {}, callTab: {},
});
let S = fresh();

// ---------------------------------------------------------------------------
// Step list on the left: completion messages for every step, Configure included (point 2).
// Finished steps open read-only; later steps are locked (point 5: no going back).
// ---------------------------------------------------------------------------
function stepState(i) {
  const id = STEPS[i].id;
  if (i >= S.step) {
    if (i === S.step && S.running) return "Generating…";
    if (i === S.step) return id === "docs" ? "Optional" : id === "result" && S.downloaded ? "Downloaded" : "In progress";
    return "";
  }
  return {
    docs: S.docsApplied ? "Done · applied to settings" : S.docsLoaded ? "Done · templates ready" : "Skipped",
    configure: `Done · ${S.config === "preset" ? "preset settings" : "custom settings"}`,
    personas: `Done · ${EMP.length} employees`,
    events: `Done · ${allEvents.length} events`,
    documents: `Done · ${D.documents.length} documents`,
    result: "Done",
  }[id];
}
function renderRail() {
  return `<nav class="rail" aria-label="Steps"><div class="rail-title">New run</div>${STEPS.map((s, i) => {
    const done = i < S.step, cur = i === S.step, view = S.viewing === i;
    const cls = ["step", done ? "done" : "", cur ? "current" : "", view ? "viewing" : "", i > S.step ? "locked" : ""].join(" ");
    const mark = done ? CHECK : i > S.step ? LOCK : String(i + 1);
    return `<button class="${cls}" data-act="rail" data-i="${i}" ${i > S.step || S.running ? "disabled" : ""} aria-current="${cur ? "step" : "false"}">
      <span class="n">${mark}</span><span class="label">${esc(s.label)}</span><span class="state">${esc(stepState(i))}</span></button>`;
  }).join("")}
  <div class="rail-note">Finished steps are locked so the run stays consistent. Click one to look at it.</div></nav>`;
}

// ---------------------------------------------------------------------------
// The fixed action bar: the next step is always on screen (point 3).
// ---------------------------------------------------------------------------
function actionBar() {
  const i = S.viewing ?? S.step, id = STEPS[i].id;
  let status = "", buttons = "";
  const nextLabel = (j) => ({ configure: "Next: Configure", personas: "Next: generate personas", events: "Next: generate events", documents: "Next: write documents", result: "Next: check and download" }[STEPS[j].id]);
  if (S.viewing !== null) {
    status = `Looking at a finished step. It is locked.`;
    buttons = `<button class="btn primary" data-act="back">Back to ${esc(STEPS[S.step].label)}</button>`;
  } else if (S.running) {
    status = `Generating ${esc(STEPS[S.step].label.toLowerCase())}…`;
    buttons = `<button class="btn primary" disabled>Generating…</button>`;
  } else if (S.confirm) {
    status = `<b>Approve this run?</b> It writes ${D.documents.length} documents for ${EMP.length} employees and saves the run to Monitoring.`;
    buttons = `<button class="btn" data-act="cancel">Cancel</button><button class="btn primary" data-act="approve">Approve and generate</button>`;
  } else if (id === "docs") {
    if (!S.docsLoaded) { status = "Optional. With preset settings you can skip this step."; buttons = `<button class="btn primary" data-act="next">Skip to Configure</button>`; }
    else if (!S.docsApplied) { status = "2 settings in your documents differ from the preset."; buttons = `<button class="btn" data-act="next">Continue without applying</button><button class="btn primary" data-act="apply">Apply and continue</button>`; }
    else { status = "Applied to the settings."; buttons = `<button class="btn primary" data-act="next">${nextLabel(1)}</button>`; }
  } else if (id === "configure") {
    status = S.config === "preset" ? `Preset settings · ${D.config.employeeCount} employees · data as of ${day(S.docsApplied ? "2025-06-30" : D.config.asOfDate)}` : `Custom settings · ${S.custom.employeeCount} employees`;
    buttons = `<button class="btn primary" data-act="next">${nextLabel(2)}</button>`;
  } else if (id === "personas") {
    status = `${EMP.length} employees generated.`; buttons = `<button class="btn primary" data-act="next">${nextLabel(3)}</button>`;
  } else if (id === "events") {
    status = `${allEvents.length} events for ${EMP.length} employees.`; buttons = `<button class="btn primary" data-act="next">${nextLabel(4)}</button>`;
  } else if (id === "documents") {
    status = `${D.documents.length} documents written.`; buttons = `<button class="btn primary" data-act="next">${nextLabel(5)}</button>`;
  } else if (id === "result") {
    status = S.downloaded ? `Downloaded ${D.runId}.zip` : `Import package ready · ${D.package.warnings.length} thing to check`;
    buttons = `<button class="btn" data-act="monitor">Open Monitoring</button><button class="btn primary" data-act="download">${S.downloaded ? "Download again" : "Download ZIP"}</button>`;
  }
  return `<div class="actionbar"><div class="actionbar-in"><div class="where">Step ${i + 1} of ${STEPS.length}</div>
    <div class="row"><span class="status">${status}</span><span class="spacer"></span>${buttons}</div></div></div>`;
}

// ---------------------------------------------------------------------------
// Running a step: progress, then the result
// ---------------------------------------------------------------------------
function viewRunning() {
  const r = S.running, list = RUNS[r.id], done = r.k;
  const share = Math.round((done / list.length) * 100);
  return [`<div class="head"><span class="eyebrow">Step ${S.step + 1} of ${STEPS.length}</span><h1>${esc(STEPS[S.step].label)}</h1></div>`,
    `<div class="card progress-card"><div class="card-head"><h2>Generating ${esc(STEPS[S.step].label.toLowerCase())}</h2><span class="spacer"></span><span class="muted mono">${share}%</span></div>
      <div class="bar"><i style="width:${share}%"></i></div>
      <ol class="stages">${list.map(([t, who], j) => `<li class="${j < done ? "done" : j === done ? "active" : ""}"><span class="ic">${j < done ? CHECK : ""}</span><span>${esc(t)}</span><span class="who">${esc(who)}</span></li>`).join("")}</ol>
      <p class="muted">Usually takes under a minute with the Claude API. The model's raw answers are under Technical details once the step is done.</p></div>`];
}
function start(id) {
  S.running = { id, k: 0 }; render();
  const tick = () => {
    S.running.k++;
    if (S.running.k >= RUNS[id].length) { setTimeout(() => { S.running = null; render(); window.scrollTo(0, 0); }, 350); render(); return; }
    render(); setTimeout(tick, 650);
  };
  setTimeout(tick, 650);
}
function next() {
  const nextId = STEPS[S.step + 1]?.id;
  if (nextId === "documents" || nextId === "personas" || nextId === "events") {
    if (nextId === "documents" && !S.confirm) { S.confirm = true; render(); return; }
    S.confirm = false; S.step++; start(nextId); return;
  }
  if (nextId === "result") { S.step++; start("documents_check"); return; }
  if (S.step === 0 && !S.docsLoaded) S.docsSkipped = true;
  S.step++; render(); window.scrollTo(0, 0);
}
RUNS.documents_check = [["Checking AMEXIO's import package", "code"], ["Packing the ZIP", "code"]];

// ---------------------------------------------------------------------------
// 1 · Example documents (optional). The clickable template editor stays (point 5).
// ---------------------------------------------------------------------------
function viewDocs(ro) {
  const head = `<div class="head"><span class="eyebrow">Step 1 of 6 · optional</span><h1>Example documents</h1>
    <p>Add example PDFs from AMEXIO. We turn them into templates and read the company settings and seed employees from them.</p></div>`;
  if (!S.docsLoaded) {
    return [head, `<div class="card"><div class="drop">
      <h2>Drop example PDFs here</h2><p>Text PDFs only, no scans. The files stay in this browser.</p>
      <div class="card-head"><label class="btn primary" ${ro ? "hidden" : ""}>Choose PDFs<input type="file" accept=".pdf" multiple hidden data-act="files"></label>
      <button class="btn" data-act="sample" ${ro ? "disabled" : ""}>Use 3 sample PDFs</button></div></div></div>`];
  }
  const docs = D.studio.docs, d = docs[S.docSel], edits = S.edits[S.docSel] || {};
  const list = docs.map((x, i) => `<button class="docrow" data-act="doc" data-i="${i}" aria-current="${i === S.docSel}">
      <span class="nm">${esc(x.name)}</span><span class="chip ok">ready</span><span class="ty">${esc(words(x.documentType))} · ${x.fields.length} fields</span></button>`).join("");
  const img = S.docView === "template" ? d.template : d.original;
  const targets = S.docView === "template" ? d.targets.map((t, k) => {
    const e = edits[t.name] || {};
    return `<button class="target ${S.target === k ? "on" : ""}" style="left:${t.rect[0]}%;top:${t.rect[1]}%;width:${t.rect[2]}%;height:${t.rect[3]}%;${e.use === false ? "border-style:dashed;background:transparent" : ""}"
      title="${esc(e.placeholder || t.name)}" aria-label="Edit ${esc(t.name)}" data-act="target" data-k="${k}" ${ro ? "disabled" : ""}></button>`;
  }).join("") : "";
  let pop = "";
  if (S.target !== null && S.docView === "template" && !ro) {
    const t = d.targets[S.target], e = edits[t.name] || {}, f = d.fields.find((x) => x.placeholder === t.name) || {};
    const top = Math.min(t.rect[1] + t.rect[3] + 1, 70);
    pop = `<form class="pop" style="left:${Math.min(t.rect[0], 52)}%;top:${top}%" data-act="popsave">
      <div class="field"><label for="pp">Field name</label><input id="pp" name="placeholder" value="${esc(e.placeholder || t.name)}"></div>
      <div class="field"><label for="ps">Sample value</label><input id="ps" name="sample" value="${esc(e.sample ?? f.original ?? "")}"><span class="hint">In the PDF: ${esc(f.original || "—")}</span></div>
      <label class="check"><input type="checkbox" name="use" ${e.use === false ? "" : "checked"}> Use this field in the template</label>
      <div class="row"><button class="btn small primary" type="submit">Save</button><button class="btn small" type="button" data-act="popclose">Cancel</button></div></form>`;
  }
  const diffs = D.studio.analysis.filter((r) => r[1] !== r[2]);
  return [head,
    `<div class="card"><div class="studio"><div class="doclist">${list}
       <button class="btn small quiet" data-act="sample" ${ro ? "disabled" : ""} style="align-self:flex-start">Add PDFs</button></div>
     <div class="viewer"><div class="viewer-tools"><div class="switch">
        <button data-act="docview" data-v="template" aria-pressed="${S.docView === "template"}">Template</button>
        <button data-act="docview" data-v="original" aria-pressed="${S.docView === "original"}">Original</button></div>
        <span class="muted">${S.docView === "template" ? (ro ? "Template fields, locked." : "Click a highlighted field to rename it or leave it out.") : "The PDF as you added it."}</span></div>
       <div class="page">${`<img src="${esc(img)}" alt="${esc(S.docView)} of ${esc(d.name)}">`}${targets}${pop}</div></div></div></div>`,
    `<div class="card"><div class="card-head"><h2>What your documents say</h2><span class="spacer"></span><span class="muted">${D.studio.analysis.length - diffs.length} other settings match the preset</span></div>
      ${table([{ label: "Setting", html: (r) => `<b>${esc(r[0])}</b>` }, { label: "In your documents", get: (r) => /^\d{4}-/.test(r[1]) ? day(r[1]) : r[1] }, { label: "In the preset", get: (r) => /^\d{4}-/.test(r[2]) ? day(r[2]) : r[2] }], diffs, { rowAttr: () => `class="changed"` })}
      ${D.studio.warnings.map((w) => `<div class="banner warn"><b>Check</b>${esc(w.replace(/^.*?: /, "One document was skipped: ").replace("no start date found, so employee 100102 is left out", "the contract amendment of 100102 has no start date, so that employee is not used as a seed"))}</div>`).join("")}
      ${S.docsApplied ? `<div class="banner ok"><b>Applied</b> Configure now uses these settings.</div>` : ""}</div>`,
    tech("Technical details", "fields per document · full comparison · template export", `
      <div><h4>Fields in ${esc(d.name)}</h4>${table([{ label: "Use", get: (f) => ((edits[f.placeholder] || {}).use === false ? "no" : "yes") }, { label: "Field name", html: (f) => `<span class="mono">${esc((edits[f.placeholder] || {}).placeholder || f.placeholder)}</span>` }, { label: "Value in the PDF", get: (f) => f.original }], d.fields)}</div>
      <div><h4>All settings, documents vs preset</h4>${table([{ label: "Setting", get: (r) => r[0] }, { label: "In your documents", get: (r) => r[1] }, { label: "In the preset", get: (r) => r[2] }], D.studio.analysis)}</div>
      <div class="card-head"><button class="btn small" data-act="toast" data-t="templates.zip would download here (3 templates).">Export templates (ZIP)</button><button class="btn small" data-act="toast" data-t="Portkey field detection asks for an API key in the real app.">Detect fields with Portkey</button></div>`, "docs")];
}

// ---------------------------------------------------------------------------
// 2 · Configure: preset (business consultants) or customise (technical consultants) (point 1).
// ---------------------------------------------------------------------------
function deptLine(d) { return `${d.name}: ${d.positions.map((p) => p.title).join(", ")}`; }
function viewConfigure(ro) {
  const c = D.config, pre = S.config === "preset";
  const asOf = S.docsApplied ? "2025-06-30" : c.asOfDate;
  const head = `<div class="head"><span class="eyebrow">Step 2 of 6</span><h1>Configure</h1><p>Choose the settings for this run. The preset is ready for a demo; customise only when the client needs their own company set-up.</p></div>`;
  const choices = `<div class="choices" role="radiogroup" aria-label="Settings">
    <button class="choice" role="radio" aria-checked="${pre}" data-act="choose" data-v="preset" ${ro ? "disabled" : ""}><span class="radio"></span><span class="who">For business consultants</span><h2>Use preset settings</h2><p>${c.employeeCount} employees at ${esc(c.employer.replace(" (fictional)", ""))}, data as of ${day(asOf)}. Nothing to fill in.</p></button>
    <button class="choice" role="radio" aria-checked="${!pre}" data-act="choose" data-v="custom" ${ro ? "disabled" : ""}><span class="radio"></span><span class="who">For technical consultants</span><h2>Customise</h2><p>Change the company, departments, salaries, employee mix and model.</p></button></div>`;
  let body;
  if (pre) {
    body = `<div class="card"><div class="card-head"><h2>The preset</h2><span class="spacer"></span>${S.docsApplied ? `<span class="chip accent">2 values from your documents</span>` : ""}</div><dl class="summary">
      <dt>Company</dt><dd>${esc(c.employer)}</dd>
      <dt>Employees</dt><dd>${c.employeeCount} · ${pct(c.temporaryShare)} temporary · ${pct(c.partTimeShare)} part time</dd>
      <dt>Seed employee</dt><dd>${tabNo("100101")} Jan de Vries, AMEXIO's reference employee</dd>
      <dt>Data as of</dt><dd>${day(asOf)}</dd>
      <dt>Departments</dt><dd>${c.departments.map((d) => esc(deptLine(d))).join("<br>")}</dd>
      <dt>Scenario</dt><dd>${esc(c.notes)}</dd>
      <dt>Model</dt><dd>Fake model, offline</dd></dl></div>`;
  } else {
    const f = S.custom, dis = ro ? "disabled" : "";
    const inp = (k, label, type = "text", extra = "") => `<div class="field"><label for="f-${k}">${label}</label><input id="f-${k}" type="${type}" value="${esc(f[k])}" data-act="field" data-k="${k}" ${extra} ${dis}></div>`;
    const rows = f.departments.flatMap((d, di) => d.positions.map((p, pi) => ({ d, di, p, pi })));
    body = `<div class="card"><h2>Employees</h2><div class="form">
        ${inp("employeeCount", "Number of employees", "number", 'min="1" max="1000"')}
        <div class="field"><label for="f-temp">Temporary contracts</label><input id="f-temp" type="number" min="0" max="100" step="5" value="${Math.round(f.temporaryShare * 100)}" ${dis}><span class="hint">Percent of employees</span></div>
        <div class="field"><label for="f-part">Part time</label><input id="f-part" type="number" min="0" max="100" step="5" value="${Math.round(f.partTimeShare * 100)}" ${dis}><span class="hint">Percent of employees</span></div>
        ${inp("asOfDate", "Data as of", "date")}</div>
        <div class="field"><label>Seed employees</label><div class="seg">
          <label><input type="radio" name="seed" checked ${dis}> AMEXIO's reference employee (100101 Jan de Vries)</label>
          <label><input type="radio" name="seed" ${S.docsApplied ? "" : "disabled"} ${dis}> From the example documents</label>
          <label><input type="radio" name="seed" ${dis}> None</label></div></div></div>
      <div class="card"><h2>Company</h2><div class="form">${inp("employer", "Employer")}${inp("trainingProvider", "Training provider")}${inp("examiner", "Examiner")}${inp("absenceService", "Absence service")}${inp("director", "Director")}
        <div class="field wide"><label for="f-notes">Scenario notes</label><textarea id="f-notes" maxlength="600" ${dis}>${esc(f.notes)}</textarea><span class="hint">Passed to the model as background. At most 600 characters.</span></div></div></div>
      <div class="card"><div class="card-head"><h2>Departments and positions</h2><span class="spacer"></span><span class="muted">Monthly salary in euros</span></div>
        ${table([{ label: "Department", html: (r) => r.pi === 0 ? `<b>${esc(r.d.name)}</b>` : "" },
          { label: "Position", html: (r) => `<input value="${esc(r.p.title)}" ${dis}>` },
          { label: "Salary from", r: true, html: (r) => `<input class="money" value="${r.p.salaryMin}" ${dis}>` },
          { label: "Salary to", r: true, html: (r) => `<input class="money" value="${r.p.salaryMax}" ${dis}>` },
          { label: "Manager role", html: (r) => `<input type="checkbox" ${r.p.isManagerRole ? "checked" : ""} ${dis} style="height:auto;width:auto">` }], rows)}
        <div class="card-head"><button class="btn small" ${dis} data-act="toast" data-t="Adds a position row in the real build.">Add position</button><button class="btn small" ${dis} data-act="toast" data-t="Adds a department in the real build.">Add department</button></div></div>
      <div class="card"><h2>Model</h2><div class="seg"><label><input type="radio" name="model" checked ${dis}> Fake model, offline</label><label><input type="radio" name="model" disabled> Claude API · set LLM_API_KEY on the server</label></div></div>`;
  }
  return [head, choices, body,
    tech("Technical details", "run request JSON · seed", `<div class="form"><div class="field"><label>Seed (repeatable employee numbers and plot)</label><input value="0" ${ro ? "disabled" : ""}></div></div><div><h4>Run request</h4><pre class="box">${esc(JSON.stringify(D.request, null, 2))}</pre></div>`, "configure")];
}

// ---------------------------------------------------------------------------
// 3 · Personas: the readable table first; model calls under Technical details (point 4).
// ---------------------------------------------------------------------------
function viewPersonas() {
  return [`<div class="head"><span class="eyebrow">Step 3 of 6</span><h1>Personas</h1><p>The employees in this run. The model writes names and roles; code sets numbers, dates, contracts and salaries.</p></div>`,
    `<div class="card flush">${table([
      { label: "Employee", html: (e) => `${tabNo(e.employeeNumber)}&nbsp; ${esc(e.name)}` },
      { label: "Department", get: (e) => e.department }, { label: "Position", get: (e) => e.position },
      { label: "Hired", get: (e) => day(e.hireDate) }, { label: "Contract", get: (e) => e.contract },
      { label: "Hours", r: true, get: (e) => e.hours }, { label: "Monthly salary", r: true, get: (e) => euro(e.salary) },
      { label: "Manager", get: (e) => e.manager || "—" }], EMP)}</div>`,
    `<div class="banner ok">${CHECK}<span>Every employee passed the case model's checks. No corrections were needed.</span></div>`,
    tech("Technical details", "1 model call · prompt and answer", `<div><h4>Model calls</h4>${calls("personas")}</div>`, "personas")];
}

// ---------------------------------------------------------------------------
// 4 · Event content: one employee's timeline at a time (point 6). Placeholders filled.
// ---------------------------------------------------------------------------
const TYPE_LABEL = { hire: "Hired", training: "Training", appraisal: "Appraisal", contract_change: "Contract change", medical_check: "Medical check", absence: "Absence", termination: "Termination" };
function eventLine(ev, e) {
  const d = ev.details || {}, others = ev.participants.filter((p) => p !== e.name);
  const withWho = others.length ? ` · with ${others.join(", ")}` : "";
  switch (ev.type) {
    case "hire": return [`Hired as ${e.position}`, `${e.department} · ${e.contract.toLowerCase()} contract · ${e.hours} hours a week`];
    case "training": return [`Training: ${d.course}`, `${d.duration_days} day${d.duration_days > 1 ? "s" : ""} · Training Academy (fictional)`];
    case "appraisal": return [`Appraisal ${d.year} · ${d.rating}`, [d.comment, others.length ? `Signed by ${others.join(", ")}` : ""].filter(Boolean).join(" · ")];
    case "contract_change": return [d.new_position ? `Promoted to ${d.new_position}` : cap(String(d.reason || "Contract change")), [d.new_salary ? `New salary ${euro(d.new_salary.amount ?? d.new_salary, 2)} a month` : "", d.new_contract_type ? `Now ${String(d.new_contract_type).toLowerCase()}` : ""].filter(Boolean).join(" · ") || "Contract updated"];
    case "medical_check": return ["Medical check", `Result: ${(d.result || "—").toLowerCase()}${withWho}`];
    case "absence": return ["Absence", d.end_date ? `Back on ${day(d.end_date)}` : "Ongoing"];
    default: return [TYPE_LABEL[ev.type] || words(ev.type), ""];
  }
}
function viewEvents() {
  const e = EMP[S.emp], evs = D.timeline[e.employeeNumber] || [];
  const years = [...new Set(evs.map((x) => x.date.slice(0, 4)))];
  const counts = {};
  for (const x of evs) counts[x.type] = (counts[x.type] || 0) + 1;
  const people = EMP.map((p, i) => `<button class="person" data-act="emp" data-i="${i}" aria-pressed="${i === S.emp}">${tabNo(p.employeeNumber)}<span class="nm">${esc(p.name)}</span><span class="sub">${(D.timeline[p.employeeNumber] || []).length} events</span></button>`).join("");
  const items = years.map((y) => `<li class="tl year"><span></span><span></span><span class="y">${y}</span></li>` + evs.filter((x) => x.date.startsWith(y)).map((x) => {
    const [t, s] = eventLine(x, e);
    return `<li class="tl t-${esc(x.type)}"><span class="date">${esc(day(x.date).replace(/ \d{4}$/, ""))}</span><span class="mk"></span><div class="what"><b>${esc(t)}</b>${s ? `<span>${esc(s)}</span>` : ""}</div></li>`;
  }).join("")).join("");
  const slots = [];
  for (const o of D.plot) for (const s of o.slots) slots.push({ n: o.employeeNumber, s });
  return [`<div class="head"><span class="eyebrow">Step 4 of 6</span><h1>Event content</h1><p>What happens to each employee over the years: trainings, appraisals, contract changes, medical checks and absences. ${allEvents.length} events for ${EMP.length} employees.</p></div>`,
    `<div class="people">${people}</div>`,
    `<div class="card"><div class="tl-wrap"><div><div class="card-head" style="margin-bottom:8px"><h2>${esc(e.name)}</h2><span class="muted">${esc(e.position)} · ${esc(e.department)} · since ${day(e.hireDate)}</span></div><ol class="timeline">${items}</ol></div>
      <div class="legend"><h3>${evs.length} events</h3>${Object.entries(TYPE_LABEL).filter(([k]) => counts[k]).map(([k, l]) => `<div class="t-${k}"><i></i>${l}<span class="c">${counts[k]}</span></div>`).join("")}</div></div></div>`,
    tech("Technical details", "event plan · 1 model call · text with placeholders · all dated events", `
      <div><h4>Model calls</h4>${calls("event_content")}</div>
      <div><h4>Event plan (code)</h4>${table([{ label: "Employee", get: (r) => r.n }, { label: "Slot", get: (r) => r.s.slot }, { label: "Type", get: (r) => words(r.s.type) }, { label: "Plan", get: (r) => [r.s.year, r.s.rating, r.s.durationDays && `${r.s.durationDays} days`, r.s.change && words(r.s.change), r.s.newPosition].filter(Boolean).join(" · ") || "—" }], slots.filter((r) => r.n === e.employeeNumber))}</div>
      <div><h4>Dated events, as stored</h4>${table([{ label: "Event", get: (x) => x.id }, { label: "Type", get: (x) => x.type }, { label: "Date", get: (x) => x.date }, { label: "Participants", get: (x) => x.participants.join(", ") }, { label: "Details", html: (x) => `<span class="mono">${esc(JSON.stringify(x.details))}</span>` }], evs)}</div>`, "events")];
}

// ---------------------------------------------------------------------------
// 5 · Document text: one readable document at a time (point 6).
// ---------------------------------------------------------------------------
function docTitle(d) { return d.type === "performance_appraisal" ? `Performance appraisal ${d.date ? d.date.slice(0, 4) : ""}` : words(d.type); }
function viewDocuments() {
  const e = EMP[S.docEmp], list = docsOf(e.employeeNumber), d = list[Math.min(S.doc, list.length - 1)];
  const rows = list.map((x, i) => `<button class="docrow" data-act="pickdoc" data-i="${i}" aria-current="${x === d}"><span class="nm">${esc(docTitle(x))}</span><span class="muted mono">${esc(x.doc)}</span><span class="ty">${esc(day(x.date))}</span></button>`).join("");
  const plans = [];
  for (const p of D.documents) plans.push(p);
  return [`<div class="head"><span class="eyebrow">Step 5 of 6</span><h1>Document text</h1><p>The documents that go into each dossier, as AMEXIO will see them. ${D.documents.length} documents for ${EMP.length} employees.</p></div>`,
    `<div class="people">${EMP.map((p, i) => `<button class="person" data-act="docemp" data-i="${i}" aria-pressed="${i === S.docEmp}">${tabNo(p.employeeNumber)}<span class="nm">${esc(p.name)}</span><span class="sub">${docsOf(p.employeeNumber).length} documents</span></button>`).join("")}</div>`,
    `<div class="docs"><div class="card"><h3>${esc(e.name)}'s documents</h3><div class="doclist">${rows}</div></div>
      <article class="sheet" aria-label="${esc(docTitle(d))}"><div class="mockline">MOCK DATA - FICTIONAL DOCUMENT FOR TRAINING ONLY</div>
        <h2>${esc(docTitle(d))}</h2>
        <dl class="meta"><dt>Employee</dt><dd>${esc(e.name)}</dd><dt>Employee number</dt><dd class="mono">${esc(e.employeeNumber)}</dd><dt>Department</dt><dd>${esc(e.department)}</dd><dt>Date</dt><dd>${esc(day(d.date))}</dd></dl><hr>
        ${d.sections.map((s) => `<section><h3>${esc(words(s.section))}</h3><p>${esc(s.filled)}</p>${s.problems.length ? `<div class="banner warn">${esc(s.problems.join("; "))}</div>` : ""}</section>`).join("")}
        <p class="foot">All names, numbers and organisations in this document are fictional.</p></article></div>`,
    tech("Technical details", "5 model calls · text with placeholders · document plan", `
      <div><h4>This document as the model wrote it</h4>${d.sections.map((s) => `<p><b>${esc(words(s.section))}:</b> ${marks(s.text)}</p>`).join("")}</div>
      <div><h4>Model calls</h4>${calls("document_text")}</div>
      <div><h4>Document plan (code)</h4>${table([{ label: "Employee", get: (r) => r.employee }, { label: "Key", get: (r) => r.doc }, { label: "Type", get: (r) => words(r.type) }, { label: "Event", get: (r) => r.eventId }, { label: "Sections", get: (r) => r.sections.map((s) => s.section).join(", ") }], plans)}</div>`, "documents")];
}

// ---------------------------------------------------------------------------
// 6 · Result: download first, the numbers that matter, the check in plain words.
// ---------------------------------------------------------------------------
function viewResult() {
  const tIn = D.calls.reduce((a, c) => a + c.tokIn, 0), tOut = D.calls.reduce((a, c) => a + c.tokOut, 0);
  const cost = (tIn * 2 + tOut * 10) / 1e6;
  const p = D.package;
  return [`<div class="head"><span class="eyebrow">Step 6 of 6</span><h1>Result</h1><p>Everything AMEXIO needs to import this run, in one ZIP.</p></div>`,
    `<div class="card result-hero"><div class="pkg"><span class="zip" aria-hidden="true"></span><div class="lead"><h2>${esc(D.runId)}.zip</h2>
      <p class="ink-2">${p.cases} dossiers · ${p.pdfs} PDFs · import.xml · the run's case files</p>
      ${S.downloaded ? `<span class="chip ok">${CHECK} Downloaded</span>` : `<span class="muted">Use Download ZIP below. Keep this page open until the download starts.</span>`}</div></div></div>`,
    `<div class="stats">
      <div class="stat"><span class="v">${p.cases}</span><span class="l">Dossiers</span><span class="c">all passed the checks</span></div>
      <div class="stat"><span class="v">${allEvents.length}</span><span class="l">Events</span><span class="c">${(allEvents.length / p.cases).toFixed(1)} per employee</span></div>
      <div class="stat"><span class="v">${p.pdfs}</span><span class="l">Documents</span><span class="c">${p.counts.map((c) => `${c[1]} ${c[0].toLowerCase()}`).join(", ")}</span></div>
      <div class="stat"><span class="v">≈$${cost.toFixed(2)}</span><span class="l">Cost on the Claude API</span><span class="c">estimate · this run used the free fake model</span></div></div>`,
    `<div class="card"><div class="card-head"><h2>Import check</h2><span class="spacer"></span><span class="chip ok">${p.errors} errors</span><span class="chip warn">${p.warnings.length} to check</span></div>
      ${p.warnings.map(() => `<div class="banner warn"><b>Check before importing</b><span>AMEXIO's example has no “Contract amendment” document type. ${p.counts[1][1]} documents use it: confirm it exists in Content Server first.</span></div>`).join("")}
      ${table([{ label: "Document type", get: (c) => c[0] }, { label: "Documents", r: true, get: (c) => c[1] }], p.counts)}</div>`,
    tech("Technical details", `${D.calls.length} model calls · ≈${num(tIn)} tokens in · trace · case files`, `
      <div><h4>Trace</h4>${table([{ label: "Stage", get: (t) => t.stage }, { label: "Kind", get: (t) => t.kind }, { label: "OK", html: (t) => `<span class="chip ${t.ok ? "ok" : "err"}">${t.ok ? "ok" : "failed"}</span>` }, { label: "ms", r: true, get: (t) => t.ms }, { label: "Model", get: (t) => t.model }, { label: "Retries", r: true, get: (t) => t.retries }], D.trace)}</div>
      <div><h4>Tokens</h4><p class="mono">≈${num(tIn)} in · ≈${num(tOut)} out · ≈$${cost.toFixed(4)} at the Model Selection prices · 0 retries</p></div>
      <div><h4>First case, as the chain made it</h4><pre class="box">${esc(JSON.stringify(D.firstCase, null, 2))}</pre></div>`, "result")];
}

// ---------------------------------------------------------------------------
// Monitoring: the same shell, card and type style as the generator (point 5).
// ---------------------------------------------------------------------------
const KPI_FIELD = { variety: "variety_run" };
function kpiValue(k, run) {
  if (k === "variety") return VARIETY_TOTAL ? (100 * VARIETY_COVERED) / VARIETY_TOTAL : null;
  return run[KPI_FIELD[k] || k] ?? null;
}
function kpiStatus(t, v) {
  if (t.target === null || t.target === undefined || v === null || v === undefined) return "wait";
  const ok = t.op === "ge" ? v >= t.target : t.op === "lt" ? v < t.target : v <= t.target;
  return ok ? "ok" : "off";
}
function fmtKpi(k, v) {
  if (v === null || v === undefined) return "—";
  if (k === "cost_per_1k") return euro(v, v < 10 ? 2 : 0);
  const t = D.monitor.targets.find((x) => x.kpi === k);
  return (Math.round(v * 10) / 10).toLocaleString("en-GB") + (t && t.unit === "%" ? "%" : "");
}
function chart(k) {
  const runs = D.monitor.runs, t = D.monitor.targets.find((x) => x.kpi === k);
  const vals = runs.map((r) => (k === "variety" ? r.variety_run : kpiValue(k, r)));
  const real = vals.filter((v) => v !== null);
  const isPct = t && t.unit === "%";
  let lo = Math.min(...real, t?.target ?? Infinity), hi = Math.max(...real, t?.target ?? -Infinity);
  if (!isFinite(lo)) { lo = 0; hi = 100; }
  const raw = Math.max((hi - lo) / 4, 0.5), mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((v) => v >= raw);
  lo = Math.max(0, Math.floor((lo - step / 2) / step) * step); hi = Math.ceil((hi + (isPct && hi >= 100 ? 0 : step / 2)) / step) * step;
  if (isPct) hi = Math.min(hi, 100);
  const W = 1200, H = 340, L = 48, R = 16, T = 24, B = 40;
  const x = (i) => L + (runs.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (runs.length - 1));
  const y = (v) => T + ((hi - v) * (H - T - B)) / (hi - lo || 1);
  const ticks = []; for (let v = lo; v <= hi + 1e-9; v += step) ticks.push(v);
  const pts = vals.map((v, i) => (v === null ? null : [x(i), y(v)])).filter(Boolean);
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t?.label || k)} per run">
    <g class="grid">${ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/>`).join("")}</g>
    <g class="ax">${ticks.map((v) => `<text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${Math.round(v)}</text>`).join("")}
      ${runs.map((r, i) => `<text x="${x(i)}" y="${H - 12}" text-anchor="${runs.length > 1 && i === 0 ? "start" : runs.length > 1 && i === runs.length - 1 ? "end" : "middle"}">${esc(r.run_id.replace("GEN-2026-", "#"))} · ${esc(r.dossiers)} dossiers</text>`).join("")}</g>
    ${t && t.target !== null ? `<line class="target-line" x1="${L}" x2="${W - R}" y1="${y(t.target)}" y2="${y(t.target)}"/><text class="lbl" x="${W - R}" y="${y(t.target) - 6}" text-anchor="end" fill="#6b727d">target ${t.op === "ge" ? "≥" : "<"} ${t.target}</text>` : ""}
    ${pts.length > 1 ? `<polyline class="series" points="${pts.map((p) => p.join(",")).join(" ")}"/>` : ""}
    ${pts.map((p, i) => `<circle class="pt ${i === pts.length - 1 ? "last" : ""}" cx="${p[0]}" cy="${p[1]}" r="5"/>`).join("")}
    ${pts.length ? `<text class="lbl" x="${pts[pts.length - 1][0]}" y="${pts[pts.length - 1][1] - 12}" text-anchor="end">${esc(fmtKpi(k, vals[vals.length - 1]))}</text>` : ""}</svg>`;
}
function viewMonitor() {
  const runs = D.monitor.runs, last = runs[runs.length - 1], prev = runs[runs.length - 2];
  const T = D.monitor.targets;
  const st = T.map((t) => ({ t, v: kpiValue(t.kpi, last), s: kpiStatus(t, kpiValue(t.kpi, last)) }));
  const nOk = st.filter((x) => x.s === "ok").length, nOff = st.filter((x) => x.s === "off").length;
  const off = st.filter((x) => x.s === "off").map((x) => x.t.label);
  const card = (k, label, sub) => {
    const t = T.find((x) => x.kpi === k), v = kpiValue(k, last), s = kpiStatus(t, v);
    const pv = prev ? kpiValue(k, prev) : null;
    const change = k === "variety" ? `${VARIETY_COVERED} of ${VARIETY_TOTAL} combinations` : pv === null ? "first run in view" : v === pv ? "same as the run before" : `${v > pv ? "+" : ""}${fmtKpi(k, v - pv)} vs the run before`;
    return `<button class="stat" data-act="kpi" data-k="${k}" aria-pressed="${S.monKpi === k}"><span class="l">${esc(label)}</span><span class="v">${esc(fmtKpi(k, v))}</span>
      <span class="c"><span class="status-dot s-${s}"><span class="dot"></span>${s === "ok" ? "on target" : s === "off" ? "off target" : "target open"}</span> · ${esc(change)}</span></button>`;
  };
  const tabs = [["overview", "Overview"], ["kpis", `All ${T.length} KPIs`], ["runs", "Runs and dossiers"], ["targets", "Targets"]];
  let body = "";
  if (S.monTab === "overview") {
    const t = T.find((x) => x.kpi === S.monKpi);
    body = `<div class="stats">${card("pass_rate", "Pass rate")}${card("cost_per_1k", "Cost per 1,000 documents")}${card("rerun_rate", "Re-runs needed")}${card("variety", "Variety covered")}</div>
      <div class="card chart-card"><div class="card-head"><h2>${esc(t.label)} per run</h2><span class="spacer"></span><span class="muted">Click a number above to chart it · small runs (under 30 dossiers) move a lot</span></div><div class="chart">${chart(S.monKpi)}</div></div>`;
  } else if (S.monTab === "kpis") {
    body = `<div class="card flush">${table([{ label: "KPI", html: (x) => `<b>${esc(x.t.label)}</b>` }, { label: "Area", get: (x) => x.t.pillar }, { label: `Latest (${last.run_id})`, r: true, get: (x) => fmtKpi(x.t.kpi, x.v) },
      { label: "Target", r: true, get: (x) => (x.t.target === null ? "open" : `${x.t.op === "ge" ? "≥" : x.t.op === "lt" ? "<" : "≤"} ${x.t.target}`) },
      { label: "Status", html: (x) => `<span class="status-dot s-${x.s}"><span class="dot"></span>${x.s === "ok" ? "on target" : x.s === "off" ? "off target" : "waiting"}</span>` }], st)}</div>`;
  } else if (S.monTab === "runs") {
    body = `<div class="card flush">${table([{ label: "Run", html: (r) => `<span class="mono">${esc(r.run_id)}</span>` }, { label: "Date", get: (r) => day(r.date) }, { label: "Model", get: (r) => r.model },
      { label: "Dossiers", r: true, get: (r) => r.dossiers }, { label: "Documents", r: true, get: (r) => r.docs_made }, { label: "Pass rate", r: true, get: (r) => fmtKpi("pass_rate", r.pass_rate) }, { label: "Status", get: (r) => cap(r.status) }], [...runs].reverse())}</div>
      <p class="muted">${D.monitor.dossiers.length} dossiers in these ${runs.length} runs. Click a run in the real build to open its dossiers.</p>`;
  } else {
    body = `<div class="card flush">${table([{ label: "KPI", get: (t) => t.label }, { label: "Target", r: true, get: (t) => (t.target === null ? "open" : t.target) }, { label: "Where it comes from", get: (t) => t.target_source }, { label: "", get: (t) => (t.locked ? "locked" : "") }], T)}</div>`;
  }
  return `<main class="mon">
    <div class="mon-head"><div class="head"><span class="eyebrow">Monitoring</span><h1>Generator KPI monitor</h1>
      <p>How the generator is doing, measured on every run. Latest run ${esc(last.run_id)}, ${day(last.date)}, ${last.dossiers} dossiers.</p></div>
      <div class="card health"><span class="big">${nOk}</span><div><div>of ${T.length} KPIs on target</div><div class="blocks">${st.map((x) => `<i class="${x.s === "ok" ? "ok" : x.s === "off" ? "off" : ""}" title="${esc(x.t.label)}"></i>`).join("")}</div>
      <div class="muted" style="font-size:12px;margin-top:4px">${nOff ? `Needs attention: ${esc(off.join(", "))}` : "Nothing off target"}</div></div></div></div>
    <div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" aria-selected="${S.monTab === k}" data-act="montab" data-k="${k}">${esc(l)}</button>`).join("")}</div>
    ${body}</main>`;
}

// ---------------------------------------------------------------------------
// Render + events
// ---------------------------------------------------------------------------
let toastTimer = null;
function toast(text) {
  let t = document.getElementById("toast");
  if (!t) { t = document.createElement("div"); t.id = "toast"; t.className = "banner accent"; t.style.cssText = "position:fixed;left:50%;bottom:88px;transform:translateX(-50%);z-index:40;box-shadow:var(--shadow-float)"; document.body.append(t); }
  t.textContent = text; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), 2600);
}
function render() {
  document.getElementById("navGen").setAttribute("aria-pressed", String(S.view === "gen"));
  document.getElementById("navMon").setAttribute("aria-pressed", String(S.view === "mon"));
  const app = document.getElementById("app");
  if (S.view === "mon") { app.innerHTML = viewMonitor(); return; }
  const i = S.viewing ?? S.step, ro = S.viewing !== null;
  let parts;
  if (S.running && !ro) parts = viewRunning();
  else parts = ({ docs: viewDocs, configure: viewConfigure, personas: viewPersonas, events: viewEvents, documents: viewDocuments, result: viewResult })[STEPS[i].id](ro);
  if (ro) parts.splice(1, 0, `<div class="banner">${LOCK}<span><b>Finished step.</b> It is locked so the run stays consistent. To change it, start a new run.</span></div>`);
  app.innerHTML = `<div class="shell">${renderRail()}<main class="main">${parts.join("")}</main></div>${actionBar()}`;
}
document.addEventListener("click", (ev) => {
  const el = ev.target.closest("[data-act]");
  if (!el || el.tagName === "FORM") return;
  const a = el.dataset.act;
  if (a === "rail") { const i = Number(el.dataset.i); S.viewing = i === S.step ? null : i; S.target = null; render(); window.scrollTo(0, 0); }
  else if (a === "back") { S.viewing = null; render(); window.scrollTo(0, 0); }
  else if (a === "next") next();
  else if (a === "approve") { S.confirm = false; S.step++; start("documents"); }
  else if (a === "cancel") { S.confirm = false; render(); }
  else if (a === "apply") { S.docsApplied = true; next(); }
  else if (a === "sample") { S.docsLoaded = true; S.docSel = 1; render(); }
  else if (a === "doc") { S.docSel = Number(el.dataset.i); S.target = null; render(); }
  else if (a === "docview") { S.docView = el.dataset.v; S.target = null; render(); }
  else if (a === "target") { S.target = Number(el.dataset.k); render(); document.getElementById("pp")?.focus(); }
  else if (a === "popclose") { S.target = null; render(); }
  else if (a === "choose") { S.config = el.dataset.v; render(); }
  else if (a === "emp") { S.emp = Number(el.dataset.i); render(); }
  else if (a === "docemp") { S.docEmp = Number(el.dataset.i); S.doc = 0; render(); }
  else if (a === "pickdoc") { S.doc = Number(el.dataset.i); render(); }
  else if (a === "calltab") { ev.preventDefault(); S.callTab[el.dataset.k] = el.dataset.t; S.callOpen[el.dataset.k] = true; render(); }
  else if (a === "download") { S.downloaded = true; render(); toast(`${D.runId}.zip would download now (in the real app: case files, import.xml and ${D.package.pdfs} PDFs).`); }
  else if (a === "monitor") { S.view = "mon"; render(); window.scrollTo(0, 0); }
  else if (a === "kpi") { S.monKpi = el.dataset.k; render(); }
  else if (a === "montab") { S.monTab = el.dataset.k; render(); }
  else if (a === "toast") toast(el.dataset.t);
});
document.addEventListener("change", (ev) => {
  const el = ev.target;
  if (el.dataset.act === "files") { S.docsLoaded = true; S.docSel = 1; render(); toast("The prototype shows its 3 sample PDFs for any file you choose."); }
  if (el.dataset.act === "field") { S.custom[el.dataset.k] = el.type === "number" ? Number(el.value) : el.value; render(); }
});
document.addEventListener("submit", (ev) => {
  const f = ev.target;
  if (f.dataset.act !== "popsave") return;
  ev.preventDefault();
  const d = D.studio.docs[S.docSel], t = d.targets[S.target], fd = new FormData(f);
  (S.edits[S.docSel] ||= {})[t.name] = { placeholder: String(fd.get("placeholder")).trim().toUpperCase().replace(/[^A-Z0-9_]/g, "_") || t.name, sample: fd.get("sample"), use: fd.get("use") === "on" };
  S.target = null; render(); toast(`Saved ${t.name}.`);
});
document.addEventListener("toggle", (ev) => {
  const el = ev.target;
  if (el.dataset?.tech) S.techOpen[el.dataset.tech] = el.open;
  if (el.dataset?.call) S.callOpen[el.dataset.call] = el.open;
}, true);
document.getElementById("navGen").onclick = () => { S.view = "gen"; render(); };
document.getElementById("navMon").onclick = () => { S.view = "mon"; render(); };
document.getElementById("restart").onclick = () => { S = fresh(); render(); window.scrollTo(0, 0); };
// Deep links for screenshots and reviews: index.html#step=3, #monitor, #step=1&custom
(function deepLink() {
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.has("monitor")) S.view = "mon";
  if (h.has("tab")) S.monTab = h.get("tab");
  if (h.has("step")) { S.step = Math.max(0, Math.min(5, Number(h.get("step")) - 1)); S.docsSkipped = S.step > 0; }
  if (h.has("docs")) S.docsLoaded = true;
  if (h.has("applied")) S.docsApplied = true;
  if (h.has("custom")) S.config = "custom";
  if (h.has("view")) S.viewing = Number(h.get("view")) - 1;
  if (h.has("tech")) S.techOpen[h.get("tech")] = true;
  if (h.has("confirm")) S.confirm = true;
  if (h.has("downloaded")) S.downloaded = true;
})();
render();
