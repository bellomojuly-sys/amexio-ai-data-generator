/* ---------- Calculations (readers can open these in Sources) ---------- */
/* The KPIs per run come from the server (GET /api/dashboard, worked out by db.kpis in
   database/db.py). The calculations below only group those rows by the dashboard's filters. */
function domainsOf(runs) { return ['All', ...[...new Set(runs.map((r) => r.domain))].sort()]; }
function modelsOf(runs) { return ['All', ...[...new Set(runs.map((r) => r.model))].sort()]; }

dash.calc('step_rates', {
  inputs: ['run_kpis'],
  title: 'Step success rate',
  description: 'Share of logged steps (step_log) that finished without an error, per filter and per run.',
  fn: (run_kpis) => {
    const order = (dash.info() && dash.info().stages) || [];
    const tally = (rs, scope) => {
      const acc = {};
      rs.forEach((r) => Object.entries(r.stages || {}).forEach(([stage, v]) => {
        acc[stage] = acc[stage] || { ok: 0, n: 0 };
        acc[stage].ok += v.ok; acc[stage].n += v.n;
      }));
      const names = Object.keys(acc).sort((a, b) => (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99));
      return names.map((step) => ({ scope, step, attempted: acc[step].n, ok: acc[step].ok,
        rate: acc[step].n ? Math.round((acc[step].ok / acc[step].n) * 1000) / 10 : null }));
    };
    const rows = [];
    domainsOf(run_kpis).forEach((dom) => modelsOf(run_kpis).forEach((mod) => {
      const rs = run_kpis.filter((r) => (dom === 'All' || r.domain === dom) && (mod === 'All' || r.model === mod));
      if (rs.length) rows.push(...tally(rs, dom + '|' + mod));
    }));
    run_kpis.forEach((r) => rows.push(...tally([r], 'run:' + r.run_id)));
    return rows;
  }
});

dash.calc('scorecard', {
  inputs: ['run_kpis', 'variety'],
  title: 'Scorecard per filter',
  description: 'For each domain and model filter: the latest run, its change from the run before, and variety and import errors over all runs in view.',
  fn: (run_kpis, variety) => {
    const perRun = ['pass_rate', 'fixes_per_dossier', 'step_min', 'synthetic', 'retries_per_call', 'made_vs_asked', 'docs_per_hour', 'cost_per_1k', 'tokens_per_doc', 'rerun_rate'];
    const round = (v) => Math.round(v * 100) / 100;
    const domains = domainsOf(run_kpis);
    const models = modelsOf(run_kpis);
    const rows = [];
    domains.forEach((dom) => models.forEach((mod) => {
      const scope = dom + '|' + mod;
      const rs = run_kpis
        .filter((r) => (dom === 'All' || r.domain === dom) && (mod === 'All' || r.model === mod))
        .sort((a, b) => (a.date + a.run_id).localeCompare(b.date + b.run_id));
      if (!rs.length) { rows.push({ scope, runs: 0 }); return; }
      const last = rs[rs.length - 1], prev = rs.length > 1 ? rs[rs.length - 2] : null;
      const row = { scope, latest_passed: last.passed, latest_reruns: last.reruns, runs: rs.length, dossiers: rs.reduce((a, r) => a + r.dossiers, 0), latest_run: last.run_id, latest_date: last.date, latest_domain: last.domain, latest_model: last.model, latest_dossiers: last.dossiers, prev_run: prev ? prev.run_id : null, step_min_name: last.step_min_name };
      perRun.forEach((k) => {
        row[k] = last[k];
        row[k + '_delta'] = prev && last[k] != null && prev[k] != null ? round(last[k] - prev[k]) : null;
      });
      const ids = new Set(rs.map((r) => r.run_id));
      const combos = variety.filter((v) => dom === 'All' || v.domain === dom);
      const covered = combos.filter((v) => (v.covered_by_runs || '').split(';').some((id) => ids.has(id))).length;
      row.variety = Math.round((covered / combos.length) * 1000) / 10;
      row.variety_covered = covered;
      row.variety_total = combos.length;
      const tested = rs.filter((r) => r.import_errors != null);
      row.import_errors = tested.length ? tested[tested.length - 1].import_errors : null;
      row.import_run = tested.length ? tested[tested.length - 1].run_id : null;
      // Short values for the cards: whole percentages (one decimal between 99 and 100), whole euros from €10
      const pct = ['pass_rate', 'step_min', 'synthetic', 'made_vs_asked', 'rerun_rate', 'variety'];
      const short = (k, v) => {
        if (v == null) return null;
        if (pct.includes(k)) return v >= 99 && v < 100 ? Math.floor(v * 10) / 10 : Math.round(v);
        if (k === 'cost_per_1k') return v >= 10 ? Math.round(v) : Math.round(v * 10) / 10;
        const a = Math.abs(v);
        return a < 1 ? Math.round(v * 100) / 100 : a < 10 ? Math.round(v * 10) / 10 : Math.round(v);
      };
      perRun.concat(['variety']).forEach((k) => { row[k + '_r'] = short(k, row[k]); });
      rows.push(row);
    }));
    return rows;
  }
});

dash.calc('model_compare', {
  inputs: ['run_kpis'],
  title: 'AI model comparison',
  description: 'Pass rate and cost per 1,000 documents for each AI model, over all runs per domain.',
  fn: (run_kpis) => {
    const rows = [];
    domainsOf(run_kpis).forEach((dom) => {
      modelsOf(run_kpis).slice(1).forEach((model) => {
        const rs = run_kpis.filter((r) => r.model === model && (dom === 'All' || r.domain === dom));
        if (!rs.length) return;
        if (!rs.some((r) => r.docs_made)) return;
        const n = rs.reduce((a, r) => a + r.dossiers, 0);
        const passed = rs.reduce((a, r) => a + r.passed, 0);
        const made = rs.reduce((a, r) => a + r.docs_made, 0);
        const cost = rs.reduce((a, r) => a + r.cost_eur, 0);
        rows.push({ domain: dom, model, runs: rs.length, dossiers: n,
          pass_rate: Math.round((passed / n) * 1000) / 10,
          cost_per_1k: Math.round((cost / made) * 1000 * 100) / 100 });
      });
    });
    return rows;
  }
});

/* ---------- Shared helpers ---------- */
const KPI_ORDER = ['pass_rate', 'fixes_per_dossier', 'step_min', 'variety', 'synthetic', 'retries_per_call', 'import_errors', 'made_vs_asked', 'docs_per_hour', 'cost_per_1k', 'tokens_per_doc', 'rerun_rate'];
const KPI = {
  pass_rate: { label: 'Pass rate', unit: '%', dec: 1, better: 'up' },
  fixes_per_dossier: { label: 'AI fixes per 100 dossiers', dec: 0, better: 'down' },
  step_min: { label: 'Step success rate', unit: '%', dec: 1, better: 'up' },
  variety: { label: 'Variety covered', field: 'variety_run', unit: '%', dec: 1, better: 'up', note: 'Per run: the share of its own domain\u2019s combinations that run made. The card counts all runs in view together.' },
  synthetic: { label: 'Documents marked SYNTHETIC', note: 'Shown per run as a share; the card shows it as a yes/no check.', unit: '%', dec: 1, better: 'up' },
  retries_per_call: { label: 'Retries per 100 AI calls', dec: 1, better: 'down' },
  import_errors: { label: 'Import errors', dec: 0, better: 'down', note: 'Only runs with a Content Server import test have a point.' },
  made_vs_asked: { label: 'Documents made vs. asked', unit: '%', dec: 1, better: 'up' },
  docs_per_hour: { label: 'Documents per hour', dec: 0, better: 'up' },
  cost_per_1k: { label: 'Cost per 1,000 documents', unit: '€', dec: 2, better: 'down' },
  tokens_per_doc: { label: 'Tokens per document', dec: 0, better: 'down' },
  rerun_rate: { label: 'Re-runs needed', unit: '%', dec: 1, better: 'down' }
};
const SMALL_RUN = 30; // runs with fewer dossiers than this get a 'read with care' note
const STATUS_TEXT = { ok: 'On target', bad: 'Off target', open: 'Target open', na: 'Not measured' };
// The pipeline stages as the trace names them (db.STAGES)
const STEP_NAME = { personas: 'Personas', cm_id: 'Case model IDs', plot: 'Plot', event_content: 'Event content',
  dates_participants: 'Dates & participants', document_plan: 'Document plan', document_text: 'Document text',
  fill: 'Fill', export: 'Export' };
// GEN-2026-0016 -> #16 on chart axes (the full run id is in the tooltip and tables)
function shortRun(id) { const m = /^GEN-\d{4}-0*(\d+)$/.exec(id || ''); return m ? '#' + m[1] : id; }
function niceDomain(d) {
  if (!d) return '—';
  if (d === 'hr') return 'HR';
  const t = d.replace(/_/g, ' ');
  return t.charAt(0).toUpperCase() + t.slice(1);
}
const OP_TEXT = { ge: '≥', le: '≤', lt: '<', down: 'Going down every run' };

function fmt(k, v) {
  if (v == null || Number.isNaN(v)) return '—';
  const m = KPI[k] || { dec: 0 };
  if (m.unit === '%') return v.toFixed(m.dec) + '%';
  if (m.unit === '€') return '€' + v.toFixed(m.dec);
  return d3.format(',.' + m.dec + 'f')(v);
}
function fmtShort(k, v) {
  if (v == null || Number.isNaN(v)) return '—';
  const m = KPI[k] || {};
  if (m.unit === '%') return d3.format(',~')(v) + '%';
  if (m.unit === '€') return '€' + d3.format(',~')(v);
  return d3.format(',~')(v);
}
function fmtClean(k, v) {
  if (v == null || Number.isNaN(v)) return '—';
  const m = KPI[k] || {};
  const n = d3.format(',~')(+(+v).toFixed(2));
  return m.unit === '%' ? n + '%' : m.unit === '€' ? '€' + n : n;
}
function params() {
  const p = dash.params();
  return { domain: p.domain || 'All', model: p.model || 'All', kpi: KPI[p.kpi] ? p.kpi : 'pass_rate', run: p.run || '', dstatus: p.dstatus || '', case: p.case || '', tgt: p.tgt || '' };
}
function overrides() { return {}; }   // targets are saved in the database; nobody has a private copy
function savedTargets() {
  const t = dash.data('targets');
  return t.status === 'ok' && Array.isArray(t.data) ? t.data : null;
}
/* The target in force for one KPI: the viewer's own value from Settings, or the saved one. */
function target(k) {
  const rows = savedTargets();
  const t = rows && rows.find((r) => r.kpi === k);
  if (!t) return null;
  const saved = t.target == null || t.target === '' ? null : Number(t.target);
  const ov = overrides()[k];
  const has = typeof ov === 'number' && Number.isFinite(ov);
  return { op: t.op, value: has ? ov : saved, saved, custom: has };
}
function meets(k, v) {
  const t = target(k);
  if (!t || t.op === 'down' || t.value == null || v == null) return null;
  if (t.op === 'ge') return v >= t.value;
  if (t.op === 'le') return v <= t.value;
  if (t.op === 'lt') return v < t.value;
  return null;
}
function statusOf(k, row) {
  const t = target(k);
  if (!t || !row) return 'na';
  if (t.op === 'down') { const d = row[k + '_delta']; return d == null ? 'na' : d < 0 ? 'ok' : 'bad'; }
  if (t.value == null) return 'open';
  if (row[k] == null) return 'na';
  return meets(k, row[k]) ? 'ok' : 'bad';
}
function targetText(k) {
  const t = target(k);
  if (!t) return '—';
  if (t.op === 'down') return 'Target: going down every run';
  if (t.value == null) return 'Target open';
  return 'Target ' + OP_TEXT[t.op] + ' ' + fmtClean(k, t.value);
}
function scopeKey() { const p = params(); return p.domain + '|' + p.model; }
function inScope(r) { const p = params(); return (p.domain === 'All' || r.domain === p.domain) && (p.model === 'All' || r.model === p.model); }
function scoreRow() {
  const s = dash.data('scorecard');
  if (s.status !== 'ok' || !Array.isArray(s.data)) return { status: s.status, row: null };
  return { status: 'ok', row: s.data.find((r) => r.scope === scopeKey()) || null };
}
function runsInView() {
  const d = dash.data('run_kpis');
  if (d.status !== 'ok' || !Array.isArray(d.data)) return { status: d.status, rows: [] };
  return { status: 'ok', rows: d.data.filter(inScope).sort((a, b) => ((a.date || '') + a.run_id).localeCompare((b.date || '') + b.run_id)) };
}
function selectedRun() {
  const { rows } = runsInView();
  if (!rows.length) return null;
  const p = params();
  return rows.find((r) => r.run_id === p.run) || rows[rows.length - 1];
}
function markSpan(text, source, field, where) {
  const s = document.createElement('span');
  s.textContent = text;
  s.dataset.source = source;
  if (field) s.dataset.field = field;
  if (where) s.dataset.where = where;
  return s;
}
function counts(row) {
  const c = { ok: 0, bad: 0, wait: 0 };
  KPI_ORDER.forEach((k) => { const s = statusOf(k, row); if (s === 'ok') c.ok++; else if (s === 'bad') c.bad++; else c.wait++; });
  return c;
}
const dateFmt = d3.utcFormat('%-d %b %Y');
const shortDate = d3.utcFormat('%-d %b');
const parseDate = (s) => new Date((s || '1970-01-01') + 'T00:00:00Z');
const fmtDay = (s, f) => (s ? (f || dateFmt)(parseDate(s)) : 'no date');
function setDash(el) { el.replaceChildren(document.createTextNode('—')); }
function emptyNote(el, text) { const p = document.createElement('p'); p.className = 'amx-empty'; p.textContent = text; el.replaceChildren(p); }
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/* ---------- Tabs ---------- */
const TABS = ['overview', 'all', 'runs', 'targets'];
function showTab(name, scroll) {
  if (!TABS.includes(name)) name = 'overview';
  TABS.forEach((t) => {
    document.querySelectorAll('#' + t).forEach((s) => { s.hidden = t !== name; });
    document.querySelectorAll('.amx-tab[data-tab="' + t + '"]').forEach((b) => b.setAttribute('aria-selected', t === name ? 'true' : 'false'));
  });
  document.querySelectorAll('#filters').forEach((f) => { f.hidden = name === 'overview'; });
  dash.setLink(name);
  window.amxTab = name;
  if (scroll) requestAnimationFrame(() => document.querySelectorAll(scroll).forEach((el) => el.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' })));
}
document.querySelectorAll('.amx-tab').forEach((b) => b.addEventListener('click', () => showTab(b.dataset.tab)));
showTab((location.hash || '').replace('#', ''));
window.addEventListener('hashchange', () => { const h = (location.hash || '').replace('#', ''); if (TABS.includes(h) && h !== window.amxTab) showTab(h); });

/* ---------- Controls (listen only) ---------- */
document.querySelectorAll('#f-domain').forEach((el) => el.addEventListener('change', () => dash.setParams({ domain: el.value, run: '', case: '' })));
document.querySelectorAll('#f-model').forEach((el) => el.addEventListener('change', () => dash.setParams({ model: el.value, run: '', case: '' })));
document.querySelectorAll('#f-reset').forEach((el) => el.addEventListener('click', () => dash.setParams({ domain: 'All', model: 'All', run: '', case: '', dstatus: '' })));
document.querySelectorAll('#t-reset').forEach((el) => el.addEventListener('click', async () => {
  setTargetStatus('Restoring the KPI Overview targets…');
  try {
    const res = await fetch('/api/targets/reset', { method: 'POST' });
    if (!res.ok) throw new Error('The server answered ' + res.status);
    await dash.reload();
    setTargetStatus('Restored the KPI Overview targets.');
  } catch (e) { setTargetStatus('Could not restore the targets: ' + e.message); }
}));
document.querySelectorAll('#reload').forEach((el) => el.addEventListener('click', () => dash.reload()));
let targetStatus = '';
function setTargetStatus(text) { targetStatus = text; dash.redraw(); }
async function saveTarget(kpi, value) {
  setTargetStatus('Saving…');
  try {
    const res = await fetch('/api/targets/' + encodeURIComponent(kpi), {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ target: value }) });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || ('the server answered ' + res.status));
    await dash.reload();
    setTargetStatus('Saved: ' + body.label + (value == null ? ' is open again.' : ' is now ' + OP_TEXT[body.op] + ' ' + fmtClean(kpi, value) + '.'));
  } catch (e) { setTargetStatus('Not saved: ' + e.message); }
}
function pickKpi(k) {
  dash.setParams({ kpi: k });
  // On the All 12 KPIs tab the chart sits under the cards, so stay there
  if (window.amxTab === 'all') showTab('all', '#trend-all');
  else showTab('overview', '#trend');
}
function setGuide(open) {
  document.querySelectorAll('#guide').forEach((g) => { g.hidden = !open; });
  document.querySelectorAll('#guide-open').forEach((b) => { b.hidden = open; });
}
document.querySelectorAll('#guide-close').forEach((b) => b.addEventListener('click', () => setGuide(false)));
document.querySelectorAll('#guide-open').forEach((b) => b.addEventListener('click', () => { setGuide(true); showTab('overview', '#top'); }));
document.querySelectorAll('.amx-info').forEach((b) => { b.addEventListener('click', (e) => e.stopPropagation()); b.addEventListener('keydown', (e) => e.stopPropagation()); });
document.querySelectorAll('[data-goto]').forEach((b) => b.addEventListener('click', () => showTab(b.dataset.goto, '#top')));

document.querySelectorAll('.amx-tile').forEach((tile) => {
  tile.addEventListener('click', () => pickKpi(tile.dataset.kpi));
  tile.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickKpi(tile.dataset.kpi); } });
});
document.querySelectorAll('#status-chips .amx-btn').forEach((b) => b.addEventListener('click', () => dash.setParams({ dstatus: b.dataset.status, case: '' })));

function fillSelect(sel, values, allLabel, label) {
  const want = values.join('|');
  if (sel.dataset.values === want) return;
  sel.dataset.values = want;
  sel.replaceChildren(...values.map((v) => new Option(v === 'All' ? allLabel : label(v), v)));
}

dash.onData(() => {
  const p = params();
  const st = dash.status();
  const info = dash.info();
  const runs = dash.data('run_kpis').data || [];
  document.querySelectorAll('#load-error').forEach((el) => { el.hidden = st.status !== 'error'; });
  document.querySelectorAll('#empty-note').forEach((el) => { el.hidden = !(st.status === 'ok' && runs.length === 0); });
  document.querySelectorAll('#demo-badge, #demo-note').forEach((el) => { el.hidden = !(info && info.demo); });
  document.querySelectorAll('#f-domain').forEach((el) => fillSelect(el, domainsOf(runs), 'All domains', niceDomain));
  document.querySelectorAll('#f-model').forEach((el) => fillSelect(el, modelsOf(runs), 'All AI models', (m) => m));
  document.querySelectorAll('#f-domain').forEach((el) => { if (document.activeElement !== el) el.value = p.domain; });
  document.querySelectorAll('#f-model').forEach((el) => { if (document.activeElement !== el) el.value = p.model; });
  document.querySelectorAll('.amx-tile').forEach((t) => { const on = t.dataset.kpi === p.kpi; t.classList.toggle('is-on', on); t.setAttribute('aria-pressed', on ? 'true' : 'false'); });
  document.querySelectorAll('#status-chips .amx-btn').forEach((b) => { const on = b.dataset.status === p.dstatus; b.classList.toggle('is-on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); });
  const run = selectedRun();
  const dd = dash.data('dossiers');
  const hasCase = !!(p.case && run && dd.status === 'ok' && dd.data.some((d) => d.case_id === p.case && d.run_id === run.run_id));
  document.querySelectorAll('#case-detail').forEach((el) => { el.hidden = !hasCase; });
  document.querySelectorAll('#case-hint').forEach((el) => { el.hidden = hasCase; });
});

/* ---------- Header + health ---------- */
dash.draw('lede-run', (el) => {
  const { row } = scoreRow();
  if (!row || !row.runs) return setDash(el);
  el.replaceChildren(markSpan(row.latest_run, 'scorecard', 'latest_run', 'scope=' + row.scope), document.createTextNode(', ' + fmtDay(row.latest_date)));
});
dash.draw('health-on', (el) => {
  const { row } = scoreRow();
  if (!row || !row.runs || !savedTargets()) return setDash(el);
  el.textContent = String(counts(row).ok);
});
dash.draw('health-bar', (el) => {
  const { row } = scoreRow();
  if (!row || !row.runs || !savedTargets()) return el.replaceChildren();
  const bar = document.createElement('div'); bar.className = 'amx-bar'; bar.setAttribute('role', 'group'); bar.setAttribute('aria-label', 'Status of each KPI');
  const cap = document.createElement('div'); cap.className = 'amx-segcap'; cap.textContent = 'Point at a block to see its KPI; click to chart it.';
  bar.replaceChildren(...KPI_ORDER.map((k) => {
    const s = statusOf(k, row);
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'amx-seg st-' + s;
    b.setAttribute('aria-label', KPI[k].label + ': ' + (k === 'synthetic' ? (row[k] >= 100 ? 'yes' : 'no') : fmt(k, row[k])) + ', ' + STATUS_TEXT[s]);
    const show = () => { cap.textContent = KPI[k].label + ' · ' + (k === 'synthetic' ? (row[k] >= 100 ? 'yes' : 'no') : fmt(k, row[k])) + ' · ' + STATUS_TEXT[s]; };
    b.onmouseenter = show; b.onfocus = show;
    b.onclick = () => pickKpi(k);
    return b;
  }));
  el.replaceChildren(bar, cap);
});
dash.draw('health-legend', (el) => {
  const { row } = scoreRow();
  if (!row || !row.runs || !savedTargets()) return el.replaceChildren();
  const c = counts(row);
  const item = (n, cls, text) => { const s = document.createElement('span'); const d = document.createElement('span'); d.className = 'amx-dot ' + cls; const b = document.createElement('b'); b.textContent = n; s.append(d, b, document.createTextNode(' ' + text)); return s; };
  el.replaceChildren(item(c.ok, 'st-ok', 'on target'), item(c.bad, 'st-bad', 'off target'), item(c.wait, 'st-open', 'waiting for a target or a first measurement'));
});
dash.draw('ov-filter', (el) => {
  const p = params();
  const parts = [];
  if (p.domain !== 'All') parts.push(niceDomain(p.domain));
  if (p.model !== 'All') parts.push(p.model);
  if (!parts.length) return el.replaceChildren();
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'amx-btn'; b.textContent = 'Show all runs';
  b.onclick = () => dash.setParams({ domain: 'All', model: 'All', run: '', case: '' });
  el.replaceChildren(document.createTextNode('Showing only ' + parts.join(' · ') + '.'), b);
});
dash.draw('health-attn', (el) => {
  const { row } = scoreRow();
  if (!row || !row.runs || !savedTargets()) return el.replaceChildren();
  const bad = KPI_ORDER.filter((k) => statusOf(k, row) === 'bad');
  if (!bad.length) { el.textContent = 'Every KPI with a target is on target.'; return; }
  el.replaceChildren(document.createTextNode('Needs attention:'), ...bad.map((k) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = KPI[k].label.replace(' per run', ''); b.onclick = () => pickKpi(k); return b; }));
});
dash.draw('health-latest', (el) => {
  const { row } = scoreRow();
  if (!row || !row.runs) return el.replaceChildren();
  const w = 'scope=' + row.scope;
  const part = (label, node) => { const s = document.createElement('span'); s.append(document.createTextNode(label + ' ')); const b = document.createElement('b'); b.append(node); s.append(b); return s; };
  el.replaceChildren(
    part('Run', markSpan(row.latest_run, 'scorecard', 'latest_run', w)),
    part('Domain', markSpan(niceDomain(row.latest_domain), 'scorecard', 'latest_domain', w)),
    part('Model', markSpan(row.latest_model, 'scorecard', 'latest_model', w)),
    part('Dossiers', markSpan(d3.format(',')(row.latest_dossiers), 'scorecard', 'latest_dossiers', w))
  );
});
dash.draw('scope-note', (el) => {
  const { row } = scoreRow();
  if (!row) return el.replaceChildren();
  if (!row.runs) { el.replaceChildren(document.createTextNode('No runs for this filter yet')); return; }
  el.replaceChildren(markSpan(String(row.runs), 'scorecard', 'runs', 'scope=' + row.scope), document.createTextNode(' runs · '), markSpan(d3.format(',')(row.dossiers), 'scorecard', 'dossiers', 'scope=' + row.scope), document.createTextNode(' dossiers'));
});

/* ---------- KPI cards ---------- */
dash.draw('kv', (el) => {
  const k = el.dataset.kpi;
  const { row } = scoreRow();
  if (!row || !row.runs) return setDash(el);
  const w = 'scope=' + row.scope;
  if (k === 'synthetic') {
    const ok = row.synthetic != null && row.synthetic >= 100;
    const v = document.createElement('span'); v.className = ok ? 'st-ok' : 'st-bad'; v.textContent = ok ? '✓ Yes' : '✗ No';
    el.replaceChildren(v);
    return;
  }
  const r = row[k + '_r'];
  // Use the short value unless rounding would change which side of the target it lands on
  if (r === undefined || r == null || meets(k, r) !== meets(k, row[k]) || fmtShort(k, r) === fmt(k, row[k])) {
    el.replaceChildren(markSpan(fmt(k, row[k]), 'scorecard', k, w));
    return;
  }
  const tip = document.createElement('span');
  tip.className = 'amx-vtip';
  tip.append(document.createTextNode('Exact: '), markSpan(fmt(k, row[k]), 'scorecard', k, w));
  el.replaceChildren(markSpan(fmtShort(k, r), 'scorecard', k + '_r', w), tip);
});
dash.draw('kpill', (el) => {
  const k = el.dataset.kpi;
  const { row } = scoreRow();
  if (!row || !row.runs || !savedTargets()) { el.className = 'amx-pill'; return el.replaceChildren(); }
  const s = statusOf(k, row);
  el.className = 'amx-pill st-' + s;
  el.textContent = STATUS_TEXT[s];
});
dash.draw('ktarget', (el) => {
  const k = el.dataset.kpi;
  if (!savedTargets()) return setDash(el);
  const t = target(k);
  if (k === 'synthetic') { el.textContent = 'Must always be yes'; return; }
  el.replaceChildren(document.createTextNode(targetText(k)));
  if (t && t.custom) { const tag = document.createElement('span'); tag.className = 'amx-tag'; tag.textContent = 'yours'; el.append(tag); }
});
dash.draw('kdelta', (el) => {
  const k = el.dataset.kpi;
  const { row } = scoreRow();
  if (!row || !row.runs) return el.replaceChildren();
  const where = 'scope=' + row.scope;
  if (k === 'variety') {
    el.replaceChildren(markSpan(String(row.variety_covered), 'scorecard', 'variety_covered', where), document.createTextNode(' of '), markSpan(String(row.variety_total), 'scorecard', 'variety_total', where), document.createTextNode(' combinations'));
    return;
  }
  if (k === 'synthetic') {
    if (row.synthetic != null && row.synthetic >= 100) el.replaceChildren(document.createTextNode('Every document in '), markSpan(row.latest_run, 'scorecard', 'latest_run', where));
    else el.replaceChildren(markSpan(fmt(k, row.synthetic), 'scorecard', 'synthetic', where), document.createTextNode(' marked in ' + row.latest_run));
    return;
  }
  if (k === 'import_errors') {
    if (row.import_run) el.replaceChildren(document.createTextNode('Test in '), markSpan(row.import_run, 'scorecard', 'import_run', where));
    else el.replaceChildren(document.createTextNode('No import test yet'));
    return;
  }
  const d = row[k + '_delta'];
  if (d == null || !row.prev_run) { el.replaceChildren(document.createTextNode('First run in view')); return; }
  const m = KPI[k];
  const good = d === 0 ? null : (m.better === 'up') === (d > 0);
  const sign = d > 0 ? '+' : d < 0 ? '−' : '±';
  const abs = Math.abs(d);
  const txt = sign + (m.unit === '%' ? abs.toFixed(m.dec) + ' pts' : m.unit === '€' ? '€' + abs.toFixed(m.dec) : d3.format(',.' + m.dec + 'f')(abs));
  const span = markSpan(txt, 'scorecard', k + '_delta', where);
  span.className = good == null ? '' : good ? 'st-ok' : 'st-bad';
  el.replaceChildren(span, document.createTextNode(' vs ' + row.prev_run));
});
dash.draw('kspark', (el) => {
  const k = el.dataset.kpi, m = KPI[k], field = m.field || k;
  const { status, rows } = runsInView();
  if (status !== 'ok') return el.replaceChildren();
  const pts = rows.filter((r) => r[field] != null);
  if (pts.length < 2) return el.replaceChildren();
  const W = 120, H = 34;
  const vals = pts.map((r) => r[field]);
  let lo = d3.min(vals), hi = d3.max(vals);
  if (lo === hi) { lo -= 1; hi += 1; }
  const x = d3.scaleLinear().domain([0, pts.length - 1]).range([2, W - 4]);
  const y = d3.scaleLinear().domain([lo, hi]).range([H - 3, 3]);
  const svg = d3.create('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('preserveAspectRatio', 'none').attr('role', 'img').attr('aria-label', m.label + ' over the last ' + pts.length + ' runs');
  svg.append('path').datum(pts).attr('d', d3.area().x((r, i) => x(i)).y0(H).y1((r) => y(r[field]))).style('fill', dash.colors[0]).style('opacity', 0.12);
  svg.append('path').datum(pts).attr('d', d3.line().x((r, i) => x(i)).y((r) => y(r[field]))).attr('fill', 'none').style('stroke', dash.colors[0]).attr('stroke-width', 1.5).attr('vector-effect', 'non-scaling-stroke');
  const last = pts[pts.length - 1];
  const ok = meets(k, last[field]);
  svg.append('circle').attr('cx', x(pts.length - 1)).attr('cy', y(last[field])).attr('r', 2.8).style('fill', ok === false ? 'var(--cds-chart-status-critical)' : dash.colors[0]);
  el.replaceChildren(svg.node());
});

dash.draw('kcount', (el) => {
  const k = el.dataset.kpi;
  const { row } = scoreRow();
  if (!row || !row.runs) return el.replaceChildren();
  const w = 'scope=' + row.scope;
  const n = markSpan(String(k === 'pass_rate' ? row.latest_passed : row.latest_reruns), 'scorecard', k === 'pass_rate' ? 'latest_passed' : 'latest_reruns', w);
  const total = markSpan(d3.format(',')(row.latest_dossiers), 'scorecard', 'latest_dossiers', w);
  const parts = [n, document.createTextNode(' of '), total, document.createTextNode(k === 'pass_rate' ? ' dossiers passed' : ' dossiers re-run')];
  if (row.latest_dossiers < SMALL_RUN) {
    const s = document.createElement('span'); s.className = 'amx-small'; s.textContent = 'Small run, read with care';
    parts.push(s);
  }
  el.replaceChildren(...parts);
});

/* ---------- Trend per run ---------- */
dash.draw('trend-title', (el) => { el.textContent = KPI[params().kpi].label + ' per run'; });
dash.draw('trend-sub', (el) => {
  const k = params().kpi;
  el.textContent = (savedTargets() ? targetText(k) + '. ' : '') + (KPI[k].note ? KPI[k].note + ' ' : '') + 'Hollow points are small runs (under ' + SMALL_RUN + ' dossiers): one dossier moves them a lot. Click a point to open that run.';
});
dash.draw('trend', (el) => {
  const { status, rows } = runsInView();
  if (status === 'loading') return el.replaceChildren();
  if (status !== 'ok') return emptyNote(el, 'Failed to load');
  const k = params().kpi, m = KPI[k], field = m.field || k;
  const pts = rows.filter((r) => r[field] != null);
  if (!pts.length) return emptyNote(el, 'No runs in view have a value for this KPI yet.');
  const t = target(k);
  const tv = t && t.op !== 'down' ? t.value : null;
  const sel = selectedRun();
  const W = el.clientWidth || 600, H = 260;
  const svg = d3.create('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', m.label + ' for each run in view');
  const vals = pts.map((r) => r[field]).concat(tv != null ? [tv] : []);
  let lo = d3.min(vals), hi = d3.max(vals);
  if (m.unit === '%' && m.better === 'up') { lo = Math.max(0, Math.floor((lo - 5) / 5) * 5); hi = 100; } else { lo = 0; hi = Math.min(m.unit === '%' ? 100 : Infinity, hi * 1.12) || 1; }
  const y = d3.scaleLinear().domain([lo, hi]).nice(5);
  const left = d3.max(y.ticks(5).map((v) => fmt(k, v).length)) * 7;
  const M = { t: 16, r: 16, b: 34, l: Math.max(36, left + 14) };
  y.range([H - M.b, M.t]);
  svg.append('g').attr('class', 'amx-grid-l').attr('transform', `translate(${M.l},0)`).call(d3.axisLeft(y).ticks(5).tickSize(-(W - M.l - M.r)).tickPadding(8).tickFormat((v) => fmt(k, v)));
  const x = d3.scalePoint().domain(rows.map((r) => r.run_id)).range([M.l + 12, W - M.r - 12]);
  const every = Math.max(1, Math.ceil(rows.length / Math.max(2, Math.floor((W - M.l) / 44))));
  svg.append('g').attr('transform', `translate(0,${H - M.b})`).call(d3.axisBottom(x).tickSize(0).tickPadding(10).tickFormat(shortRun).tickValues(rows.map((r) => r.run_id).filter((_, i) => i % every === 0))).call((g) => g.select('.domain').remove());
  if (tv != null && tv >= y.domain()[0] && tv <= y.domain()[1]) {
    svg.append('line').attr('class', 'amx-ref').attr('x1', M.l).attr('x2', W - M.r).attr('y1', y(tv)).attr('y2', y(tv));
    svg.append('text').attr('class', 'amx-reftext').attr('x', M.l + 6).attr('y', y(tv) - 5).attr('text-anchor', 'start').text('Target ' + fmtClean(k, tv) + (t.custom ? ' (yours)' : ''));
  }
  svg.append('path').datum(pts).style('fill', dash.colors[0]).style('opacity', 0.08)
    .attr('d', d3.area().x((r) => x(r.run_id)).y0(H - M.b).y1((r) => y(r[field])));
  const path = svg.append('path').datum(pts).attr('fill', 'none').attr('stroke-width', 2).style('stroke', dash.colors[0]).attr('d', d3.line().x((r) => x(r.run_id)).y((r) => y(r[field])));
  const tip = document.createElement('div'); tip.className = 'amx-tip'; tip.hidden = true;
  svg.append('g').selectAll('circle').data(pts).join('circle')
    .attr('class', 'amx-pt').attr('cx', (r) => x(r.run_id)).attr('cy', (r) => y(r[field]))
    .attr('r', (r) => (sel && r.run_id === sel.run_id ? 7 : 4.5))
    .style('fill', (r) => (r.dossiers < SMALL_RUN ? 'var(--color-panel)' : meets(k, r[field]) === false ? 'var(--cds-chart-status-critical)' : dash.colors[0]))
    .style('stroke', (r) => (r.dossiers < SMALL_RUN ? (meets(k, r[field]) === false ? 'var(--cds-chart-status-critical)' : dash.colors[0]) : 'var(--color-panel)')).attr('stroke-width', 2)
    .attr('data-source', 'run_kpis').attr('data-field', field).attr('data-where', (r) => 'run_id=' + r.run_id)
    .on('mouseenter', (ev, r) => {
      tip.hidden = false;
      tip.replaceChildren();
      const b = document.createElement('b'); b.textContent = r.run_id + ' · ' + fmt(k, r[field]);
      const s = document.createElement('span'); s.textContent = fmtDay(r.date, shortDate) + ' · ' + niceDomain(r.domain) + ' · ' + r.model + ' · ' + r.dossiers + ' dossiers' + (r.dossiers < SMALL_RUN ? ' · small run, read with care' : '');
      tip.append(b, document.createElement('br'), s);
      const px = x(r.run_id) / W * el.clientWidth, py = y(r[field]) / H * el.clientHeight;
      const tw = tip.offsetWidth;
      tip.style.left = Math.max(0, Math.min(el.clientWidth - tw, px - tw / 2)) + 'px';
      tip.style.top = Math.max(0, py - tip.offsetHeight - 12) + 'px';
    })
    .on('mouseleave', () => { tip.hidden = true; })
    .on('click', (ev, r) => { dash.setParams({ run: r.run_id, case: '' }); showTab('runs', '#run'); });
  if (sel && pts.some((r) => r.run_id === sel.run_id)) {
    const r = pts.find((p) => p.run_id === sel.run_id);
    svg.append('text').attr('class', 'amx-lbl').attr('x', x(r.run_id)).attr('y', y(r[field]) - 13).attr('text-anchor', x(r.run_id) > W - 60 ? 'end' : 'middle').text(fmt(k, r[field]));
  }
  el.replaceChildren(svg.node(), tip);
  if (!reduceMotion && !el.dataset.played) {
    el.dataset.played = '1';
    const len = path.node().getTotalLength();
    path.attr('stroke-dasharray', len + ' ' + len).attr('stroke-dashoffset', len).transition().duration(700).attr('stroke-dashoffset', 0);
  }
});

/* ---------- Step success (dot plot) ---------- */
function drawSteps(el, scope, note) {
  const d = dash.data('step_rates');
  if (d.status === 'loading') return el.replaceChildren();
  if (d.status !== 'ok' || !Array.isArray(d.data)) return emptyNote(el, 'Failed to load');
  const rows = d.data.filter((r) => r.scope === scope && r.rate != null);
  if (!rows.length) return emptyNote(el, note);
  const st = target('step_min');
  const tv = st && st.value != null ? st.value : null;
  const W = el.clientWidth || 400, rowH = 34, M = { t: 10, r: 118, b: 26, l: 140 };
  const H = M.t + M.b + rows.length * rowH;
  const lo = Math.max(0, Math.min(80, tv != null ? Math.floor(tv / 5) * 5 - 5 : 80, Math.floor(d3.min(rows, (r) => r.rate) / 5) * 5));
  const x = d3.scaleLinear().domain([lo, 100]).range([M.l, W - M.r]);
  const y = d3.scaleBand().domain(rows.map((r) => r.step)).range([M.t, H - M.b]).padding(0.4);
  const svg = d3.create('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', 'Success rate per pipeline step');
  svg.append('g').attr('class', 'amx-grid-l').attr('transform', `translate(0,${H - M.b})`).call(d3.axisBottom(x).ticks(4).tickSize(-(H - M.t - M.b)).tickFormat((v) => v + '%'));
  if (tv != null && tv >= lo) svg.append('line').attr('class', 'amx-ref').attr('x1', x(tv)).attr('x2', x(tv)).attr('y1', M.t - 4).attr('y2', H - M.b);
  const g = svg.append('g').selectAll('g').data(rows).join('g').attr('transform', (r) => `translate(0,${y(r.step) + y.bandwidth() / 2})`);
  g.append('text').attr('class', 'amx-axl').attr('x', 0).attr('dy', '0.35em').text((r) => STEP_NAME[r.step] || r.step);
  g.append('line').attr('x1', x(lo)).attr('x2', (r) => x(r.rate)).style('stroke', 'var(--cds-chart-muted)').attr('stroke-width', 2);
  g.append('circle').attr('cx', (r) => x(r.rate)).attr('r', 6)
    .style('fill', (r) => (tv != null && r.rate < tv ? 'var(--cds-chart-status-critical)' : dash.colors[0]))
    .attr('data-source', 'step_rates').attr('data-field', 'rate').attr('data-where', (r) => 'scope=' + scope + '&step=' + r.step);
  g.append('text').attr('class', 'amx-lbl').attr('x', W - M.r + 10).attr('dy', '0.35em')
    .text((r) => r.rate.toFixed(1) + '%  ·  ' + d3.format(',')(r.ok) + '/' + d3.format(',')(r.attempted));
  el.replaceChildren(svg.node());
}
dash.draw('steps', (el) => drawSteps(el, scopeKey(), 'No runs for this filter yet.'));
dash.draw('run-steps', (el) => { const r = selectedRun(); if (!r) return emptyNote(el, 'No run selected.'); drawSteps(el, 'run:' + r.run_id, 'No steps recorded for this run.'); });

/* ---------- Model comparison (scatter) ---------- */
dash.draw('models', (el) => {
  const d = dash.data('model_compare');
  if (d.status === 'loading') return el.replaceChildren();
  if (d.status !== 'ok' || !Array.isArray(d.data)) return emptyNote(el, 'Failed to load');
  const p = params();
  const rows = d.data.filter((r) => r.domain === p.domain);
  if (!rows.length) return emptyNote(el, 'No runs in this domain yet.');
  const pt = target('pass_rate'), ct = target('cost_per_1k');
  const W = el.clientWidth || 400, H = 210, M = { t: 14, r: 24, b: 40, l: 48 };
  const maxX = Math.max(d3.max(rows, (r) => r.cost_per_1k), ct && ct.value != null ? ct.value : 0) * 1.25;
  const x = d3.scaleLinear().domain([0, maxX]).nice().range([M.l, W - M.r]);
  const yLo = Math.max(0, Math.floor((d3.min(rows, (r) => r.pass_rate) - 10) / 10) * 10);
  const y = d3.scaleLinear().domain([yLo, 100]).range([H - M.b, M.t]);
  const svg = d3.create('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('role', 'img').attr('aria-label', 'Pass rate against cost per 1,000 documents for each AI model');
  svg.append('g').attr('class', 'amx-grid-l').attr('transform', `translate(${M.l},0)`).call(d3.axisLeft(y).ticks(4).tickSize(-(W - M.l - M.r)).tickPadding(6).tickFormat((v) => v + '%'));
  svg.append('g').attr('class', 'amx-grid-l').attr('transform', `translate(0,${H - M.b})`).call(d3.axisBottom(x).ticks(5).tickSize(-(H - M.t - M.b)).tickPadding(6).tickFormat((v) => '€' + v));
  svg.append('text').attr('class', 'amx-axl').attr('x', W - M.r).attr('y', H - 4).attr('text-anchor', 'end').text('€ per 1,000 documents →');
  if (pt && pt.value != null && pt.value >= yLo) svg.append('line').attr('class', 'amx-ref').attr('x1', M.l).attr('x2', W - M.r).attr('y1', y(pt.value)).attr('y2', y(pt.value));
  if (ct && ct.value != null) svg.append('line').attr('class', 'amx-ref').attr('x1', x(ct.value)).attr('x2', x(ct.value)).attr('y1', M.t).attr('y2', H - M.b);
  const g = svg.append('g').selectAll('g').data(rows).join('g').attr('transform', (r) => `translate(${x(r.cost_per_1k)},${y(r.pass_rate)})`).style('cursor', 'pointer')
    .on('click', (ev, r) => dash.setParams({ model: p.model === r.model ? 'All' : r.model, run: '', case: '' }));
  g.append('circle').attr('r', (r) => (p.model === r.model ? 8 : 6))
    .style('fill', (r) => dash.colors[Math.max(0, modelsOf(dash.data('run_kpis').data).indexOf(r.model) - 1) % dash.colors.length])
    .style('stroke', (r) => (p.model === r.model ? 'var(--color-fg)' : 'var(--color-panel)')).attr('stroke-width', 2)
    .attr('data-source', 'model_compare').attr('data-field', 'pass_rate').attr('data-where', (r) => 'domain=' + r.domain + '&model=' + r.model);
  g.append('text').attr('class', 'amx-lbl').attr('dy', '0.35em')
    .attr('x', (r) => (x(r.cost_per_1k) > W - 150 ? -12 : 12)).attr('text-anchor', (r) => (x(r.cost_per_1k) > W - 150 ? 'end' : 'start'))
    .text((r) => r.model + ' · ' + r.pass_rate.toFixed(1) + '% · €' + r.cost_per_1k.toFixed(2));
  el.replaceChildren(svg.node());
  const placed = rows.map((r) => ({ x0: x(r.cost_per_1k) - 9, x1: x(r.cost_per_1k) + 9, y0: y(r.pass_rate) - 9, y1: y(r.pass_rate) + 9 }));
  g.each(function (r) {
    const t = this.querySelector('text');
    let dy = 0;
    const box = () => { const bb = t.getBBox(); return { x0: x(r.cost_per_1k) + bb.x, x1: x(r.cost_per_1k) + bb.x + bb.width, y0: y(r.pass_rate) + bb.y, y1: y(r.pass_rate) + bb.y + bb.height }; };
    for (let tries = 0; tries < 6; tries++) {
      const b0 = box();
      if (!placed.some((q) => b0.x0 < q.x1 && b0.x1 > q.x0 && b0.y0 < q.y1 && b0.y1 > q.y0)) break;
      dy = dy > 0 ? -dy : -dy + 14; t.setAttribute('y', dy);
    }
    placed.push(box());
  });
});

/* ---------- Runs table ---------- */
dash.draw('runs-body', (el) => {
  const { status, rows } = runsInView();
  if (status !== 'ok') return el.replaceChildren();
  const sel = selectedRun();
  const td = (text, cls, ok) => {
    const c = document.createElement('td'); if (cls) c.className = cls;
    if (ok === true || ok === false) { const s = document.createElement('span'); s.className = ok ? 'st-ok' : 'st-bad'; s.textContent = text; c.append(s); } else c.textContent = text;
    return c;
  };
  const trs = rows.slice().reverse().map((r) => {
    const tr = document.createElement('tr');
    tr.dataset.key = r.run_id;
    tr.tabIndex = 0;
    tr.className = sel && sel.run_id === r.run_id ? 'is-on' : '';
    tr.append(
      td(r.run_id), td(fmtDay(r.date, shortDate)), td(niceDomain(r.domain)), td(r.model), td(r.template),
      (() => { const c = td(String(r.dossiers), 'n'); if (r.dossiers < SMALL_RUN) { const s = document.createElement('span'); s.className = 'amx-small'; s.textContent = 'small'; c.prepend(s); } return c; })(),
      td(fmt('pass_rate', r.pass_rate), 'n', meets('pass_rate', r.pass_rate)),
      td(fmt('fixes_per_dossier', r.fixes_per_dossier), 'n'),
      td(fmt('step_min', r.step_min), 'n', meets('step_min', r.step_min)),
      td(fmt('docs_per_hour', r.docs_per_hour), 'n', meets('docs_per_hour', r.docs_per_hour)),
      td(fmt('cost_per_1k', r.cost_per_1k), 'n', meets('cost_per_1k', r.cost_per_1k)),
      td(fmt('tokens_per_doc', r.tokens_per_doc), 'n'),
      td(fmt('rerun_rate', r.rerun_rate), 'n', meets('rerun_rate', r.rerun_rate))
    );
    const open = () => { dash.setParams({ run: r.run_id, case: '' }); document.querySelectorAll('#run').forEach((s) => s.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' })); };
    tr.onclick = open;
    tr.onkeydown = (e) => { if (e.key === 'Enter') open(); };
    return tr;
  });
  el.replaceChildren(...trs);
});

/* ---------- Run detail ---------- */
dash.draw('run-id', (el) => { const r = selectedRun(); if (!r) return setDash(el); el.replaceChildren(markSpan(r.run_id, 'run_kpis', 'run_id', 'run_id=' + r.run_id)); });
dash.draw('run-sub', (el) => {
  const r = selectedRun();
  if (!r) return setDash(el);
  el.textContent = fmtDay(r.date) + ' · ' + niceDomain(r.domain) + ' · ' + r.model + ' · template ' + r.template + ' · status ' + r.status;
});
dash.draw('run-stats', (el) => {
  const r = selectedRun();
  if (!r) return el.replaceChildren();
  const w = 'run_id=' + r.run_id;
  const stat = (label, k, text, ok) => {
    const box = document.createElement('div'); box.className = 'amx-stat';
    const l = document.createElement('span'); l.className = 'amx-stat-l'; l.textContent = label;
    const v = markSpan(text, 'run_kpis', k, w); v.className = 'amx-stat-v' + (ok === false ? ' st-bad' : '');
    box.append(l, v); return box;
  };
  el.replaceChildren(
    stat('Dossiers', 'dossiers', d3.format(',')(r.dossiers)),
    stat('Pass rate', 'pass_rate', fmt('pass_rate', r.pass_rate), meets('pass_rate', r.pass_rate)),
    stat('Documents made', 'docs_made', d3.format(',')(r.docs_made)),
    stat('Run time (hours)', 'duration_h', r.duration_h == null ? '—' : r.duration_h.toFixed(2)),
    stat('AI cost (€)', 'cost_eur', '€' + r.cost_eur.toFixed(2)),
    stat('Re-runs', 'rerun_rate', fmt('rerun_rate', r.rerun_rate), meets('rerun_rate', r.rerun_rate))
  );
});
function runDossiers() {
  const r = selectedRun();
  const d = dash.data('dossiers');
  if (!r || d.status !== 'ok') return [];
  const st = params().dstatus;
  return d.data.filter((x) => x.run_id === r.run_id && (!st || (st === 'rerun' ? x.rerun : x.result === st)));
}
dash.draw('dossier-body', (el) => {
  const rows = runDossiers();
  const p = params();
  const trs = rows.map((x) => {
    const tr = document.createElement('tr');
    tr.dataset.key = x.case_id; tr.tabIndex = 0;
    tr.className = p.case === x.case_id ? 'is-on' : '';
    const td = (t, cls) => { const c = document.createElement('td'); if (cls) c.className = cls; c.textContent = t; return c; };
    const res = document.createElement('td');
    const s = document.createElement('span'); s.className = x.result === 'passed' ? 'st-ok' : 'st-bad';
    const dot = document.createElement('span'); dot.className = 'amx-dot'; s.append(dot, document.createTextNode(x.result)); res.append(s);
    const review = x.review ? x.review.decision + ' (' + x.review.picked_as.replace('_', ' ') + ')' : '—';
    tr.append(td(x.case_number), res, td(x.status), td(String(x.documents), 'n'), td(String(x.validator_errors), 'n'),
      td(x.case_model_ok ? 'clean' : 'not clean'), td(String(x.ai_fixes), 'n'), td(String(x.attempt), 'n'), td(review));
    const open = () => dash.setParams({ case: x.case_id });
    tr.onclick = open; tr.onkeydown = (e) => { if (e.key === 'Enter') open(); };
    return tr;
  });
  if (!trs.length && selectedRun()) {
    const tr = document.createElement('tr'); const c = document.createElement('td'); c.colSpan = 9; c.className = 'amx-empty'; c.textContent = 'No dossiers in this run match this filter.'; tr.append(c); trs.push(tr);
  }
  el.replaceChildren(...trs);
});
function selectedCase() {
  const p = params(), r = selectedRun(), d = dash.data('dossiers');
  if (!p.case || !r || d.status !== 'ok') return null;
  return d.data.find((x) => x.case_id === p.case && x.run_id === r.run_id) || null;
}
dash.draw('case-id', (el) => { const c = selectedCase(); if (!c) return setDash(el); el.textContent = c.case_number + ' · ' + c.case_id; });
dash.draw('case-facts', (el) => {
  const c = selectedCase();
  if (!c) return el.replaceChildren();
  const fact = (label, text, bad) => { const div = document.createElement('div'); const dt = document.createElement('dt'); dt.textContent = label; const dd = document.createElement('dd'); dd.textContent = text; if (bad) dd.className = 'st-bad'; div.append(dt, dd); return div; };
  el.replaceChildren(
    fact('Result', c.result === 'passed' ? 'Passed' : 'Failed the checks', c.result !== 'passed'),
    fact('Validator errors', String(c.validator_errors), c.validator_errors > 0),
    fact('Case model build', c.case_model_ok ? 'Clean' : 'Not clean', !c.case_model_ok),
    fact('AI fixes', String(c.ai_fixes)),
    fact('Attempt', c.attempt > 1 ? c.attempt + ' (re-run)' : '1'),
    fact('Review (check 2)', c.review ? c.review.decision + ', ' + c.review.picked_as.replace('_', ' ') : 'Not reviewed')
  );
});
// The documents of one dossier are loaded when it is opened (GET /api/dossier)
const caseDetails = {};
dash.draw('case-docs', (el) => {
  const c = selectedCase();
  if (!c) return el.replaceChildren();
  const got = caseDetails[c.case_id];
  if (!got) {
    caseDetails[c.case_id] = 'loading';
    fetch('/api/dossier?case_id=' + encodeURIComponent(c.case_id))
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error('The server answered ' + r.status))))
      .then((d) => { caseDetails[c.case_id] = d; dash.redraw(); })
      .catch((e) => { caseDetails[c.case_id] = { error: e.message }; dash.redraw(); });
    return emptyNote(el, 'Loading documents…');
  }
  if (got === 'loading') return emptyNote(el, 'Loading documents…');
  if (got.error) return emptyNote(el, 'Could not load the documents: ' + got.error);
  if (!got.documents.length) return emptyNote(el, 'This dossier has no documents.');
  const table = document.createElement('table'); table.className = 'amx-table';
  const head = document.createElement('thead'); const hr = document.createElement('tr');
  ['Document', 'Type', 'Date', 'Data type', 'People'].forEach((h, i) => { const th = document.createElement('th'); th.textContent = h; if (i === 4) th.className = 'n'; hr.append(th); });
  head.append(hr);
  const body = document.createElement('tbody');
  got.documents.forEach((d) => {
    const tr = document.createElement('tr');
    [d.document_id, d.type.replace(/_/g, ' '), d.document_date, d.data_type, String(d.participants)].forEach((v, i) => {
      const td = document.createElement('td'); td.textContent = v;
      if (i === 3) td.className = d.data_type === 'SYNTHETIC' ? 'st-ok' : 'st-bad';
      if (i === 4) td.className = 'n';
      tr.append(td);
    });
    body.append(tr);
  });
  table.append(head, body);
  el.replaceChildren(table);
});

/* ---------- Settings: KPI targets ---------- */
dash.draw('t-status', (el) => { el.textContent = targetStatus; });
dash.draw('targets-body', (el) => {
  const rows = savedTargets();
  if (!rows) return el.replaceChildren();
  const { row } = scoreRow();
  const trs = KPI_ORDER.map((k) => rows.find((r) => r.kpi === k)).filter(Boolean).map((t) => {
    const k = t.kpi, m = KPI[k];
    const tr = document.createElement('tr');
    tr.dataset.key = k;
    const td = (text, cls) => { const c = document.createElement('td'); if (cls) c.className = cls; if (text != null) c.textContent = text; return c; };
    const unitPre = t.unit === '€' ? '€' : '';
    const unitPost = t.unit === '%' ? '%' : '';
    const inputCell = td(null);
    if (t.locked) {
      inputCell.textContent = 'Must always be yes';
      inputCell.className = 'amx-sub';
    } else if (t.op === 'down') {
      inputCell.textContent = 'Going down every run';
      inputCell.className = 'amx-sub';
    } else {
      const wrap = document.createElement('label'); wrap.className = 'amx-input';
      const inp = document.createElement('input');
      inp.type = 'number'; inp.id = 'tgt-' + k; inp.step = 'any'; inp.min = '0';
      if (t.unit === '%') inp.max = '100';
      inp.setAttribute('aria-label', 'Target for ' + t.label);
      inp.placeholder = 'Open';
      inp.value = t.target == null ? '' : String(+(+t.target).toFixed(2));
      inp.onchange = () => {
        const v = inp.value === '' ? null : Number(inp.value);
        if (v != null && (!Number.isFinite(v) || v < 0 || (t.unit === '%' && v > 100))) {
          setTargetStatus('Not saved: a target is 0 or more' + (t.unit === '%' ? ', and at most 100%.' : '.'));
          return;
        }
        saveTarget(k, v);
      };
      inp.onkeydown = (e) => { if (e.key === 'Enter') inp.blur(); };
      const pre = document.createElement('span'); pre.textContent = unitPre;
      const post = document.createElement('span'); post.textContent = unitPost;
      wrap.append(pre, inp, post);
      inputCell.append(wrap);
    }
    const s = row && row.runs ? statusOf(k, row) : 'na';
    const stCell = td(null); const pill = document.createElement('span'); pill.className = 'amx-pill st-' + s;
    pill.textContent = (row && row.runs ? (k === 'synthetic' ? (row[k] >= 100 ? 'Yes' : 'No') : fmt(k, row[k])) + ' · ' : '') + STATUS_TEXT[s];
    stCell.append(pill);
    const changed = t.updated_at ? fmtDay(t.updated_at.slice(0, 10)) + (t.updated_by ? ' · ' + t.updated_by : '') : 'Not changed';
    tr.append(td(t.label), td(t.pillar), td(t.locked ? 'Always' : OP_TEXT[t.op] || t.op), inputCell, stCell, td(t.target_source, 'wrap'), td(changed));
    return tr;
  });
  el.replaceChildren(...trs);
});

dash.draw('data-source', (el) => {
  const st = dash.status(), info = dash.info();
  if (st.status === 'loading') { el.textContent = 'Loading data from the database…'; return; }
  if (st.status === 'error') { el.textContent = 'The data could not be loaded.'; return; }
  el.textContent = 'Data from case.db, loaded ' + d3.timeFormat('%-d %b %Y, %H:%M')(new Date(info.generated_at)) + '.';
});
dash.draw('load-error', (el) => { el.textContent = dash.status().message || '—'; });

dash.start();
