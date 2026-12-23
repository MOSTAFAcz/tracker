async function fetchJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return await res.json();
}

function esc(s) {
  return String(s ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function fmtRange(since) {
  const map = { today: 'Today', '24h': 'Last 24 hours', week: 'Last 7 days', month: 'Last 30 days', all: 'All time' };
  return map[since] || since;
}

function setStatus(msg) {
  const el = document.getElementById('status');
  el.textContent = msg;
}

let selectedCollectionId = 'all';
let collectionsCache = [];

async function postJSON(url, body, method = 'POST') {
  const res = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.ok === false) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

async function load() {
  const since = document.getElementById('since').value;
  const by = document.getElementById('by').value;
  const exportLink = document.getElementById('exportLink');
  exportLink.href = `/api/export.csv?since=${encodeURIComponent(since)}`;

  document.getElementById('tableTitle').textContent = `By ${by}`;
  setStatus('Loading...');

  try {
    const [summary, recent, collections] = await Promise.all([
      fetchJSON(`/api/summary?since=${encodeURIComponent(since)}&by=${encodeURIComponent(by)}`),
      fetchJSON(`/api/recent?limit=30`),
      fetchJSON(`/api/collections?since=${encodeURIComponent(since)}`)
    ]);
    renderSummary(summary);
    renderRecent(recent);
    renderCollections(collections);
    setStatus(`Updated ${new Date().toLocaleTimeString()}`);
  } catch (e) {
    console.error(e);
    setStatus('Error loading data');
    document.getElementById('summaryBody').innerHTML = `<tr><td colspan="4" class="muted">Error: ${esc(e.message)}</td></tr>`;
    document.getElementById('recentBody').innerHTML = `<tr><td colspan="6" class="muted">Error: ${esc(e.message)}</td></tr>`;
  }
}

function renderSummary(data) {
  const totals = data.totals || {};
  const rows = data.rows || [];
  document.getElementById('totalTime').textContent = totals.seconds_human || '0s';
  document.getElementById('totalMeta').textContent = `${totals.samples || 0} samples`;
  document.getElementById('rangeValue').textContent = fmtRange(data.since || 'today');
  document.getElementById('rangeMeta').textContent = (totals.first_dt && totals.last_dt && totals.first_dt !== '-')
    ? `${totals.first_dt} → ${totals.last_dt}`
    : 'No data in range';

  if (rows.length > 0) {
    const top = rows[0];
    document.getElementById('topEntry').textContent = top.key || '-';
    document.getElementById('topMeta').textContent = `${top.seconds_human} (${percent(top.seconds, totals.seconds)}%)`;
  } else {
    document.getElementById('topEntry').textContent = '-';
    document.getElementById('topMeta').textContent = 'No data';
  }

  const body = document.getElementById('summaryBody');
  if (!rows.length) {
    body.innerHTML = '<tr><td colspan="4" class="muted">No data yet. Start the agent with <code>tracker run</code>.</td></tr>';
    return;
  }
  const total = totals.seconds || rows.reduce((a, r) => a + (r.seconds || 0), 0) || 1;
  body.innerHTML = rows.map(r => {
    const pct = percent(r.seconds, total);
    return `
      <tr>
        <td>${esc(r.key || '(unknown)')}</td>
        <td class="num">${esc(r.seconds_human || '')}</td>
        <td class="num">${pct}%</td>
        <td class="bar-col"><div class="bar"><span style="width:${pct}%"></span></div></td>
      </tr>
    `;
  }).join('');
}

function renderRecent(data) {
  const rows = data.rows || [];
  const body = document.getElementById('recentBody');
  if (!rows.length) {
    body.innerHTML = '<tr><td colspan="6" class="muted">No samples yet.</td></tr>';
    return;
  }
  body.innerHTML = rows.map(r => `
    <tr>
      <td class="muted">${esc(r.datetime || '')}</td>
      <td><span class="pill">${esc(r.os_name || '')}</span></td>
      <td>${esc(r.app || '')}</td>
      <td>${esc(r.category || '')}</td>
      <td class="title-cell" title="${esc(r.title || '')}">${esc(r.title || '')}</td>
      <td class="num">${esc(r.seconds_human || '')}</td>
    </tr>
  `).join('');
}

function percent(value, total) {
  if (!total) return '0.0';
  return ((value / total) * 100).toFixed(1);
}

function renderCollections(data) {
  collectionsCache = data.collections || [];
  const apps = data.apps || [];
  const tabs = document.getElementById('collectionsTabs');
  const totalApps = apps.length;
  const allTabs = [{ id: 'all', name: 'All apps', app_count: totalApps }, ...collectionsCache];
  if (!allTabs.find(t => String(t.id) === String(selectedCollectionId))) selectedCollectionId = 'all';
  tabs.innerHTML = allTabs.map(c => {
    const active = String(c.id) === String(selectedCollectionId) ? ' active' : '';
    const count = c.id === 'all' ? totalApps : (c.app_count ?? 0);
    const del = (c.id !== 'all') ? `<span class="count" data-del="${c.id}" title="Delete">×</span>` : '';
    return `<button class="tab${active}" data-col="${esc(String(c.id))}">${esc(c.name)}<span class="count">${count}</span>${del}</button>`;
  }).join('');

  tabs.querySelectorAll('[data-col]').forEach(btn => {
    btn.addEventListener('click', (e) => {
      const del = e.target.closest('[data-del]');
      if (del) {
        e.stopPropagation();
        deleteCollection(del.getAttribute('data-del'));
        return;
      }
      selectedCollectionId = btn.getAttribute('data-col');
      renderCollections(data);
    });
  });

  const select = document.getElementById('assignAppSelect');
  const selectedBefore = select.value;
  select.innerHTML = apps.map(a => `<option value="${esc(a.app)}">${esc(a.app)}${a.collection_name ? ' — ' + esc(a.collection_name) : ''}</option>`).join('') || '<option value="">(no tracked apps yet)</option>';
  if (selectedBefore && apps.some(a => a.app === selectedBefore)) select.value = selectedBefore;

  const body = document.getElementById('appsBody');
  const filtered = apps.filter(a => selectedCollectionId === 'all' || String(a.collection_id) === String(selectedCollectionId));
  if (!filtered.length) {
    body.innerHTML = '<tr><td colspan="4" class="muted">No apps in this view yet.</td></tr>';
    return;
  }
  body.innerHTML = filtered.map(a => `
    <tr>
      <td>${esc(a.app)}</td>
      <td>${a.collection_name ? `<span class="pill">${esc(a.collection_name)}</span>` : '<span class="muted">Unassigned</span>'}</td>
      <td class="num">${esc(formatSeconds(a.seconds || 0))}</td>
      <td class="num">${a.collection_name ? `<button class="small-btn" data-unassign="${esc(a.app)}">Unassign</button>` : `<button class="small-btn" data-pick="${esc(a.app)}">Select</button>`}</td>
    </tr>
  `).join('');
  body.querySelectorAll('[data-unassign]').forEach(btn => btn.addEventListener('click', () => unassignApp(btn.getAttribute('data-unassign'))));
  body.querySelectorAll('[data-pick]').forEach(btn => btn.addEventListener('click', () => { select.value = btn.getAttribute('data-pick'); }));
}

function formatSeconds(sec) {
  sec = Math.max(0, Math.round(sec));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (h) return `${h}h ${String(m).padStart(2,'0')}m`;
  if (m) return `${m}m ${String(s).padStart(2,'0')}s`;
  return `${s}s`;
}

async function createCollection() {
  const input = document.getElementById('newCollectionName');
  const name = input.value.trim();
  if (!name) return;
  try {
    await postJSON('/api/collections', { name });
    input.value = '';
    await load();
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

async function deleteCollection(id) {
  if (!confirm('Delete this collection? Apps will become unassigned.')) return;
  try {
    await postJSON(`/api/collections/${id}`, {}, 'DELETE');
    if (String(selectedCollectionId) === String(id)) selectedCollectionId = 'all';
    await load();
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

async function assignSelectedApp() {
  const app = document.getElementById('assignAppSelect').value;
  if (!app) return setStatus('No app selected');
  if (selectedCollectionId === 'all') return setStatus('Select a collection tab first');
  try {
    await postJSON('/api/assignments', { app, collection_id: Number(selectedCollectionId) });
    await load();
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

async function unassignSelectedApp() {
  const app = document.getElementById('assignAppSelect').value;
  if (!app) return;
  await unassignApp(app);
}

async function unassignApp(app) {
  try {
    await postJSON('/api/assignments', { app }, 'DELETE');
    await load();
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

document.getElementById('refresh').addEventListener('click', load);
document.getElementById('since').addEventListener('change', load);
document.getElementById('by').addEventListener('change', load);
document.getElementById('createCollection').addEventListener('click', createCollection);
document.getElementById('assignAppBtn').addEventListener('click', assignSelectedApp);
document.getElementById('unassignAppBtn').addEventListener('click', unassignSelectedApp);
document.getElementById('newCollectionName').addEventListener('keydown', (e) => { if (e.key === 'Enter') createCollection(); });
load();
