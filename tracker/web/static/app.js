const TOKEN_META = document.querySelector('meta[name="tracker-token"]');
const AUTH_TOKEN = TOKEN_META ? TOKEN_META.getAttribute('content') : null;

async function fetchJSON(url) {
  const res = await fetch(url, AUTH_TOKEN ? { headers: { 'X-Auth-Token': AUTH_TOKEN } } : undefined);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return await res.json();
}

async function postJSON(url, body, method = 'POST') {
  const headers = { 'Content-Type': 'application/json' };
  if (AUTH_TOKEN) headers['X-Auth-Token'] = AUTH_TOKEN;
  const res = await fetch(url, { method, headers, body: JSON.stringify(body || {}) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.ok === false) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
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
  document.getElementById('status').textContent = msg;
}

function toast(title, message) {
  const box = document.getElementById('toasts');
  const el = document.createElement('div');
  el.className = 'toast';
  el.innerHTML = `<strong>${esc(title)}</strong><span>${esc(message)}</span>`;
  box.appendChild(el);
  setTimeout(() => el.classList.add('show'), 10);
  setTimeout(() => { el.classList.remove('show'); setTimeout(() => el.remove(), 300); }, 6500);
  if ('Notification' in window && Notification.permission === 'granted') {
    new Notification(title, { body: message });
  }
}

let selectedCollectionId = 'all';
let collectionsCache = [];
let goalsCache = [];
let todaySeconds = {};
let activeFocus = null;
let notifiedLimits = JSON.parse(localStorage.getItem('tracker-notified-limits') || '{}');

async function load() {
  const since = document.getElementById('since').value;
  const by = document.getElementById('by').value;
  const q = document.getElementById('recentSearch').value.trim();
  const exportParams = `since=${encodeURIComponent(since)}&by=${encodeURIComponent(by)}`;
  document.getElementById('exportLink').href = `/api/export.csv?since=${encodeURIComponent(since)}`;
  document.getElementById('exportJson').href = `/api/report.json?${exportParams}`;
  document.getElementById('exportMd').href = `/api/report.md?since=${encodeURIComponent(since)}`;

  document.getElementById('tableTitle').textContent = `By ${by}`;
  setStatus('Loading...');

  try {
    const [summary, recent, collections, timeline, heatmap, live, osSummary, focus] = await Promise.all([
      fetchJSON(`/api/summary?since=${encodeURIComponent(since)}&by=${encodeURIComponent(by)}`),
      fetchJSON(`/api/recent?limit=30${q ? '&q=' + encodeURIComponent(q) : ''}`),
      fetchJSON(`/api/collections?since=${encodeURIComponent(since)}`),
      fetchJSON(`/api/timeline?since=${encodeURIComponent(since)}`),
      fetchJSON(`/api/heatmap?since=${encodeURIComponent(since)}`),
      fetchJSON('/api/live'),
      fetchJSON(`/api/summary?since=${encodeURIComponent(since)}&by=os`),
      fetchJSON('/api/focus')
    ]);
    renderSummary(summary);
    renderRecent(recent);
    renderCollections(collections);
    renderTimeline(timeline);
    renderHeatmap(heatmap);
    renderOSSummary(osSummary);
    renderLive(live);
    renderFocus(focus);
    checkGoalAlerts();
    setStatus(`Updated ${new Date().toLocaleTimeString()}`);
  } catch (e) {
    console.error(e);
    setStatus('Error loading data');
    document.getElementById('summaryBody').innerHTML = `<tr><td colspan="4" class="muted">Error: ${esc(e.message)}</td></tr>`;
  }
}

async function loadLive() {
  try {
    renderLive(await fetchJSON('/api/live'));
    const focus = await fetchJSON('/api/focus');
    renderFocus(focus);
  } catch (e) { /* ignore transient */ }
}

async function refreshCollections() {
  const since = document.getElementById('since').value;
  try {
    renderCollections(await fetchJSON(`/api/collections?since=${encodeURIComponent(since)}`));
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

function checkGoalAlerts() {
  const todayKey = new Date().toISOString().slice(0, 10);
  for (const g of goalsCache) {
    if (g.mode !== 'limit' || Number(g.seconds) <= 0) continue;
    const used = todaySeconds[g.collection_name] || 0;
    const key = `${todayKey}:${g.collection_id}`;
    if (used > Number(g.seconds) && !notifiedLimits[key]) {
      notifiedLimits[key] = true;
      localStorage.setItem('tracker-notified-limits', JSON.stringify(notifiedLimits));
      toast('Daily limit reached', `${g.collection_name} exceeded ${Math.round(Number(g.seconds) / 60)} min today`);
    }
  }
}

function renderLive(data) {
  const active = data.active;
  const agentAlive = data.agent_alive;
  document.getElementById('nowApp').textContent = active ? active.app : 'Idle / unknown';
  const dot = agentAlive ? '● agent active' : '○ agent offline';
  const title = active && active.title ? ` — ${active.title}` : '';
  document.getElementById('nowMeta').textContent = `${dot}${title}`;
}

function renderFocus(data) {
  activeFocus = data.active || null;
  const sel = document.getElementById('focusCollection');
  const target = activeFocus ? String(activeFocus.collection_id ?? 'all') : selectedCollectionId;
  sel.innerHTML = '<option value="all">General</option>' +
    collectionsCache.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
  if ([...sel.options].some(o => o.value === target)) sel.value = target;
  const timer = document.getElementById('focusTimer');
  if (!activeFocus) {
    timer.textContent = 'Not running';
  } else {
    const elapsed = Math.max(0, Math.floor(Date.now() / 1000 - activeFocus.started_at));
    const remaining = activeFocus.planned_seconds - elapsed;
    const mm = String(Math.floor(Math.abs(remaining) / 60)).padStart(2, '0');
    const ss = String(Math.abs(remaining) % 60).padStart(2, '0');
    timer.textContent = remaining > 0 ? `Focus ${mm}:${ss} left` : `Overtime ${mm}:${ss}`;
  }
}

function renderOSSummary(data) {
  const el = document.getElementById('osBreakdown');
  const rows = (data && data.rows) || [];
  if (!rows.length) { el.innerHTML = ''; return; }
  const total = rows.reduce((a, r) => a + r.seconds, 0) || 1;
  el.innerHTML = '<span class="os-label">By OS</span>' + rows.map(r =>
    `<span class="pill os-pill">${esc(r.key)} ${percent(r.seconds, total)}%</span>`
  ).join('');
}

function renderTimeline(data) {
  const el = document.getElementById('timeline');
  const rows = data.rows || [];
  if (!rows.length) {
    el.innerHTML = '<span class="muted">No timeline data yet.</span>';
    return;
  }
  const byBucket = {};
  for (const r of rows) byBucket[r.ts] = (byBucket[r.ts] || 0) + (r.seconds || 0);
  const keys = Object.keys(byBucket).map(Number).sort((a, b) => a - b);
  const max = Math.max(...keys.map(k => byBucket[k]), 1);
  el.innerHTML = keys.map(k => {
    const pct = Math.max(2, Math.round((byBucket[k] / max) * 100));
    return `<div class="tl-bar" style="height:${pct}%" title="${esc(new Date(k * 1000).toLocaleString())} — ${formatSeconds(byBucket[k])}"></div>`;
  }).join('');
}

function renderHeatmap(data) {
  const el = document.getElementById('heatmap');
  const map = {};
  for (const r of (data.rows || [])) map[`${r.weekday}:${r.hour}`] = r.seconds;
  const max = Math.max(...Object.values(map), 1);
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  let html = '<div class="hm-grid"><div></div>';
  for (let h = 0; h < 24; h += 2) html += `<span class="hm-hour">${h}</span>`;
  for (let d = 0; d < 7; d++) {
    html += `<span class="hm-day">${days[d]}</span>`;
    for (let h = 0; h < 24; h++) {
      const sec = map[`${d}:${h}`] || 0;
      const level = sec === 0 ? 0 : Math.min(4, Math.ceil((sec / max) * 4));
      html += `<span class="hm-cell l${level}" title="${days[d]} ${h}:00 — ${formatSeconds(sec)}"></span>`;
    }
  }
  html += '</div>';
  el.innerHTML = html;
}

function renderSummary(data) {
  const totals = data.totals || {};
  const rows = data.rows || [];
  document.getElementById('totalTime').textContent = totals.seconds_human || '0s';
  document.getElementById('totalMeta').textContent = `${totals.samples || 0} samples`;
  document.getElementById('rangeValue').textContent = fmtRange(data.since || 'today');
  document.getElementById('rangeMeta').textContent = (totals.first_dt && totals.last_dt && totals.first_dt !== '-')
    ? `${totals.first_dt} → ${totals.last_dt}` : 'No data in range';

  if (rows.length > 0) {
    document.getElementById('topEntry').textContent = rows[0].key || '-';
    document.getElementById('topMeta').textContent = `${rows[0].seconds_human} (${percent(rows[0].seconds, totals.seconds)}%)`;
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
    return `<tr><td>${esc(r.key || '(unknown)')}</td><td class="num">${esc(r.seconds_human || '')}</td><td class="num">${pct}%</td><td class="bar-col"><div class="bar"><span style="width:${pct}%"></span></div></td></tr>`;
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

function renderCollections(data) {
  collectionsCache = data.collections || [];
  goalsCache = data.goals || [];
  todaySeconds = data.today_seconds || {};
  const apps = data.apps || [];
  const tabs = document.getElementById('collectionsTabs');
  const allTabs = [{ id: 'all', name: 'All apps', app_count: apps.length }, ...collectionsCache];
  if (!allTabs.find(t => String(t.id) === String(selectedCollectionId))) selectedCollectionId = 'all';
  tabs.innerHTML = allTabs.map(c => {
    const active = String(c.id) === String(selectedCollectionId) ? ' active' : '';
    const count = c.id === 'all' ? apps.length : (c.app_count ?? 0);
    const del = (c.id !== 'all') ? `<span class="count" data-del="${c.id}" title="Delete">×</span>` : '';
    return `<button class="tab${active}" data-col="${esc(String(c.id))}">${esc(c.name)}<span class="count">${count}</span>${del}</button>`;
  }).join('');
  tabs.querySelectorAll('[data-col]').forEach(btn => {
    btn.addEventListener('click', (e) => {
      const del = e.target.closest('[data-del]');
      if (del) { e.stopPropagation(); deleteCollection(del.getAttribute('data-del')); return; }
      selectedCollectionId = btn.getAttribute('data-col');
      renderCollections(data);
      renderFocus({ active: activeFocus, sessions: [] });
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
  } else {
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
  renderGoals();
}

function renderGoals() {
  const el = document.getElementById('goalsList');
  if (!collectionsCache.length) {
    el.innerHTML = '<div class="muted-inline">Create a collection to set a daily goal or limit.</div>';
    return;
  }
  const goalByCol = {};
  goalsCache.forEach(g => { goalByCol[g.collection_id] = g; });
  el.innerHTML = collectionsCache.map(c => {
    const g = goalByCol[c.id] || { mode: 'limit', seconds: 0 };
    const used = todaySeconds[c.name] || 0;
    const sec = Number(g.seconds) || 0;
    let status = '';
    if (sec > 0) {
      const ratio = used / sec;
      const over = g.mode === 'limit' && ratio > 1;
      status = `<span class="goal-status ${over ? 'over' : 'ok'}">${over ? 'OVER LIMIT' : (g.mode === 'target' && ratio >= 1 ? 'TARGET MET' : Math.round(ratio * 100) + '%')}</span>`;
    }
    const barPct = sec > 0 ? Math.min(100, Math.round((used / sec) * 100)) : 0;
    return `<div class="goal-row" data-col="${c.id}">
      <span class="goal-name">${esc(c.name)}</span>
      <select class="goal-mode"><option value="limit" ${g.mode === 'limit' ? 'selected' : ''}>Max / day</option><option value="target" ${g.mode === 'target' ? 'selected' : ''}>Target / day</option></select>
      <input class="goal-seconds" type="number" min="0" max="86400" step="60" value="${sec}" />
      <button class="small-btn goal-save">Save</button>
      <div class="goal-progress"><div class="bar"><span style="width:${barPct}%"></span></div></div>
      <span class="muted-inline">${formatSeconds(used)} today</span>
      ${status}
    </div>`;
  }).join('');
  el.querySelectorAll('.goal-row').forEach(row => {
    row.querySelector('.goal-save').addEventListener('click', () => {
      saveGoal(Number(row.getAttribute('data-col')), row.querySelector('.goal-mode').value, Number(row.querySelector('.goal-seconds').value) || 0);
    });
  });
}

function percent(value, total) { return total ? ((value / total) * 100).toFixed(1) : '0.0'; }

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
  try { await postJSON('/api/collections', { name }); input.value = ''; await load(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}

async function deleteCollection(id) {
  if (!confirm('Delete this collection? Apps will become unassigned.')) return;
  try { await postJSON(`/api/collections/${id}`, {}, 'DELETE'); if (String(selectedCollectionId) === String(id)) selectedCollectionId = 'all'; await load(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}

async function assignSelectedApp() {
  const app = document.getElementById('assignAppSelect').value;
  if (!app) return setStatus('No app selected');
  if (selectedCollectionId === 'all') return setStatus('Select a collection tab first');
  try { await postJSON('/api/assignments', { app, collection_id: Number(selectedCollectionId) }); await load(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}

async function unassignSelectedApp() {
  const app = document.getElementById('assignAppSelect').value;
  if (app) await unassignApp(app);
}

async function unassignApp(app) {
  try { await postJSON('/api/assignments', { app }, 'DELETE'); await load(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}

async function saveGoal(collection_id, mode, seconds) {
  try { await postJSON('/api/goals', { collection_id, mode, seconds }); await refreshCollections(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}

async function importConfig(file) {
  try {
    const cfg = JSON.parse(await file.text());
    const res = await postJSON('/api/config/import', { config: cfg });
    setStatus(`Imported ${JSON.stringify(res.imported)}`);
    await loadSettings();
    await load();
  } catch (e) { setStatus(`Import error: ${e.message}`); }
}

async function loadSettings() {
  try {
    const data = await fetchJSON('/api/settings');
    const s = data.settings;
    document.getElementById('setInterval').value = s.interval;
    document.getElementById('setIdle').value = s.idle_threshold;
    document.getElementById('setRedact').checked = !!s.redact_titles;
    document.getElementById('setNotify').checked = !!s.desktop_notifications;
    if (s.theme === 'dark') document.body.classList.add('dark');
    renderIgnorePatterns(data.ignore_patterns || []);
    if ('Notification' in window && Notification.permission === 'default' && s.desktop_notifications) {
      Notification.requestPermission().catch(() => {});
    }
  } catch (e) { setStatus(`Settings error: ${e.message}`); }
}

function renderIgnorePatterns(patterns) {
  const el = document.getElementById('ignoreList');
  if (!patterns.length) { el.innerHTML = '<span class="muted-inline">No privacy patterns.</span>'; return; }
  el.innerHTML = patterns.map(p => `<div class="pattern-row"><span class="pill">${esc(p.kind)}</span><code>${esc(p.pattern)}</code><span class="pill">${esc(p.action)}</span><button class="small-btn" data-del="${p.id}">Delete</button></div>`).join('');
  el.querySelectorAll('[data-del]').forEach(btn => btn.addEventListener('click', () => deleteIgnore(btn.getAttribute('data-del'))));
}

async function saveSettings() {
  try {
    await postJSON('/api/settings', {
      interval: Number(document.getElementById('setInterval').value),
      idle_threshold: Number(document.getElementById('setIdle').value),
      redact_titles: document.getElementById('setRedact').checked,
      desktop_notifications: document.getElementById('setNotify').checked,
      theme: document.body.classList.contains('dark') ? 'dark' : 'light'
    });
    setStatus('Settings saved');
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

async function addIgnore() {
  try {
    await postJSON('/api/ignore', {
      kind: document.getElementById('ignoreKind').value,
      action: document.getElementById('ignoreAction').value,
      pattern: document.getElementById('ignorePattern').value.trim()
    });
    document.getElementById('ignorePattern').value = '';
    await loadSettings();
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

async function deleteIgnore(id) {
  try { await postJSON(`/api/ignore/${id}`, {}, 'DELETE'); await loadSettings(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}

async function startFocus() {
  try {
    await postJSON('/api/focus', {
      collection_id: selectedCollectionId === 'all' ? null : Number(selectedCollectionId),
      planned_minutes: Number(document.getElementById('focusMinutes').value) || 25
    });
    await loadLive();
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

async function stopFocus() {
  try { const r = await postJSON('/api/focus', {}, 'DELETE'); if (r.session) toast('Focus session ended', `Active time: ${formatSeconds(r.session.actual_seconds || 0)}`); await load(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}

async function loadRules() {
  try { const r = await fetchJSON('/api/rules'); document.getElementById('rulesEditor').value = r.text || ''; }
  catch (e) { setStatus(`Rules error: ${e.message}`); }
}

async function loadAutostart() {
  try {
    const r = await fetchJSON('/api/autostart');
    const installed = !!(r.status && (r.status.installed || r.status.enabled));
    const btn = document.getElementById('autostartBtn');
    btn.textContent = installed ? 'Autostart: installed (click to remove)' : 'Autostart: off (click to install)';
    btn.dataset.action = installed ? 'uninstall' : 'install';
  } catch (e) { setStatus(`Autostart error: ${e.message}`); }
}

document.getElementById('refresh').addEventListener('click', load);
document.getElementById('since').addEventListener('change', load);
document.getElementById('by').addEventListener('change', load);
document.getElementById('createCollection').addEventListener('click', createCollection);
document.getElementById('assignAppBtn').addEventListener('click', assignSelectedApp);
document.getElementById('unassignAppBtn').addEventListener('click', unassignSelectedApp);
document.getElementById('newCollectionName').addEventListener('keydown', (e) => { if (e.key === 'Enter') createCollection(); });
document.getElementById('configImport').addEventListener('change', (e) => { if (e.target.files[0]) importConfig(e.target.files[0]); });
document.getElementById('saveSettings').addEventListener('click', saveSettings);
document.getElementById('addIgnore').addEventListener('click', addIgnore);
document.getElementById('ignorePattern').addEventListener('keydown', (e) => { if (e.key === 'Enter') addIgnore(); });
document.getElementById('focusStart').addEventListener('click', startFocus);
document.getElementById('focusStop').addEventListener('click', stopFocus);
document.getElementById('saveRules').addEventListener('click', async () => {
  try { await postJSON('/api/rules', { text: document.getElementById('rulesEditor').value }, 'PUT'); setStatus('Rules saved'); }
  catch (e) { setStatus(`Rules error: ${e.message}`); }
});
document.getElementById('resetRules').addEventListener('click', async () => {
  if (!confirm('Reset category rules to default?')) return;
  try { await postJSON('/api/rules', {}, 'DELETE'); await loadRules(); setStatus('Rules reset'); }
  catch (e) { setStatus(`Rules error: ${e.message}`); }
});
document.getElementById('autostartBtn').addEventListener('click', async () => {
  const btn = document.getElementById('autostartBtn');
  try {
    const r = await postJSON('/api/autostart', { action: btn.dataset.action || 'install' });
    toast('Autostart', r.message || 'Done');
    await loadAutostart();
  } catch (e) { setStatus(`Error: ${e.message}`); }
});
document.getElementById('themeToggle').addEventListener('click', async () => {
  document.body.classList.toggle('dark');
  localStorage.setItem('tracker-theme', document.body.classList.contains('dark') ? 'dark' : 'light');
});
let searchTimer = null;
document.getElementById('recentSearch').addEventListener('input', () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(load, 300);
});
if (localStorage.getItem('tracker-theme') === 'dark') document.body.classList.add('dark');

const liveToggle = document.getElementById('liveToggle');
liveToggle.addEventListener('change', () => { if (liveToggle.checked) loadLive(); });
setInterval(() => { if (liveToggle.checked) loadLive(); }, 5000);
setInterval(() => { if (liveToggle.checked) load(); }, 30000);

load();
loadSettings();
loadRules();
loadAutostart();
