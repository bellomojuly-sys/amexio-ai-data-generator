/*
 * A tiny runtime for the dashboard page (window.dash).
 *
 * It loads everything from GET /api/dashboard, keeps the page state (filters, selected run),
 * runs the calculations in dashboard.js and redraws every [data-draw] element when something
 * changes. Raw data sets from the server: run_kpis, dossiers, variety, targets.
 */
window.dash = (function () {
  const defaults = { domain: 'All', model: 'All', kpi: 'pass_rate', run: '', dstatus: '', case: '' };
  let params = Object.assign({}, defaults);
  let payload = null;          // last answer of /api/dashboard
  let status = 'loading';      // loading | ok | error
  let message = '';
  const calcs = {}, draws = [], onDatas = [];
  let cache = {};
  let queued = false;

  function raw(id) {
    if (!payload) return null;
    return { run_kpis: payload.runs, dossiers: payload.dossiers, variety: payload.variety, targets: payload.targets }[id] || null;
  }

  function data(id) {
    if (status !== 'ok') return { status, data: [], message };
    const rows = raw(id);
    if (rows) return { status: 'ok', data: rows };
    if (calcs[id]) {
      if (!(id in cache)) cache[id] = calcs[id].fn(...calcs[id].inputs.map((i) => data(i).data));
      return { status: 'ok', data: cache[id] };
    }
    return { status: 'missing', data: [] };
  }

  function render() {
    queued = false;
    onDatas.forEach((f) => { try { f(); } catch (e) { console.error(e); } });
    draws.forEach(({ name, fn }) => {
      document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => {
        if (el.closest('[hidden]')) return;     // hidden tabs are drawn when they open
        try { fn(el); } catch (e) { console.error(name, e); }
      });
    });
  }
  function schedule() { if (!queued) { queued = true; requestAnimationFrame(render); } }
  window.addEventListener('resize', schedule);

  async function load() {
    try {
      const res = await fetch('/api/dashboard', { cache: 'no-store' });
      if (!res.ok) throw new Error('The server answered ' + res.status);
      payload = await res.json();
      cache = {};
      status = 'ok';
      message = '';
    } catch (e) {
      status = 'error';
      message = e.message;
      console.error(e);
    }
    schedule();
  }

  return {
    data,
    calc(id, def) { calcs[id] = def; },
    draw(name, fn) { if (fn === undefined) return schedule(); draws.push({ name, fn }); },
    onData(fn) { onDatas.push(fn); },
    params() { return Object.assign({}, params); },
    setParams(o) { Object.keys(o).forEach((k) => { if (o[k] == null) delete params[k]; else params[k] = o[k]; }); schedule(); },
    resetParams() { params = Object.assign({}, defaults); schedule(); },
    setLink(name) { if (document.readyState === 'complete') { try { history.replaceState(null, '', '#' + name); } catch (e) {} } schedule(); },
    colors: ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)'],
    info() { return payload ? { demo: payload.demo, generated_at: payload.generated_at, stages: payload.stages } : null; },
    status() { return { status, message }; },
    reload: load,
    redraw: schedule,
    start() { schedule(); return load(); }
  };
})();

if (window.location.pathname === '/monitor' && !new URLSearchParams(window.location.search).has('embedded')) {
  document.getElementById('generator-home').hidden = false;
}
