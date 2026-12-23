const TOKEN_META = document.querySelector('meta[name="tracker-token"]');
const AUTH_TOKEN = TOKEN_META ? TOKEN_META.getAttribute('content') : null;
let T = {};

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
  return String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
}
function tr(key, fallback = key) { return T[key] || fallback; }
function fmtRange(since) {
  const map = { today: tr('today','Today'), '24h': tr('24h','Last 24h'), week: tr('week','Last 7 days'), month: tr('month','Last 30 days'), all: tr('all','All time') };
  return map[since] || since;
}
function setStatus(msg) { document.getElementById('status').textContent = msg || tr('shortcuts'); }

function toast(title, message) {
  const box = document.getElementById('toasts');
  const el = document.createElement('div');
  el.className = 'toast';
  el.innerHTML = `<strong>${esc(title)}</strong><span>${esc(message)}</span>`;
  box.appendChild(el);
  setTimeout(() => el.classList.add('show'), 10);
  setTimeout(() => { el.classList.remove('show'); setTimeout(() => el.remove(), 300); }, 6500);
  if ('Notification' in window && Notification.permission === 'granted') new Notification(title, { body: message });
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
  document.getElementById('exportLink').href = `/api/export.csv?since=${encodeURIComponent(since)}`;
  document.getElementById('exportJson').href = `/api/report.json?since=${encodeURIComponent(since)}&by=${encodeURIComponent(by)}`;
  document.getElementById('exportMd').href = `/api/report.md?since=${encodeURIComponent(since)}`;
  document.getElementById('tableTitle').textContent = `${tr('by','By')} ${tr(by, by)}`;
  try {
    const [summary, recent, collections, timeline, heatmap, live, osSummary, focus, compare] = await Promise.all([
      fetchJSON(`/api/summary?since=${encodeURIComponent(since)}&by=${encodeURIComponent(by)}`),
      fetchJSON(`/api/recent?limit=30${q ? '&q=' + encodeURIComponent(q) : ''}`),
      fetchJSON(`/api/collections?since=${encodeURIComponent(since)}`),
      fetchJSON(`/api/timeline?since=${encodeURIComponent(since)}`),
      fetchJSON(`/api/heatmap?since=${encodeURIComponent(since)}`),
      fetchJSON('/api/live'),
      fetchJSON(`/api/summary?since=${encodeURIComponent(since)}&by=os`),
      fetchJSON('/api/focus'),
      fetchJSON('/api/compare')
    ]);
    renderSummary(summary);
    renderRecent(recent);
    renderCollections(collections);
    renderTimeline(timeline);
    renderWeeklyTrend(compare.weekly_trend || []);
    renderHeatmap(heatmap);
    renderOSSummary(osSummary);
    renderCompare(compare);
    renderLive(live);
    renderFocus(focus);
    checkGoalAlerts();
    setStatus(`${tr('updated','Updated')} ${new Date().toLocaleTimeString()} · ${tr('shortcuts')}`);
  } catch (e) {
    console.error(e);
    setStatus(`${tr('error_loading','Error loading data')}: ${e.message}`);
    document.getElementById('summaryBody').innerHTML = `<tr><td colspan="4" class="muted">${esc(e.message)}</td></tr>`;
  }
}

async function loadLive() {
  try {
    renderLive(await fetchJSON('/api/live'));
    renderFocus(await fetchJSON('/api/focus'));
    await loadAgent();
  } catch (e) {}
}

async function loadAgent() {
  try {
    const a = await fetchJSON('/api/agent');
    const badge = document.getElementById('agentBadge');
    badge.textContent = a.running ? tr('agent_running','Agent running') : tr('agent_not_running','Agent not running');
    badge.className = 'badge ' + (a.running ? 'badge-on' : 'badge-off');
    document.getElementById('agentHint').textContent = a.running
      ? `● ${tr('agent_active','agent active')}`
      : `○ ${tr('agent_offline','agent offline')}`;
    const installed = !!(a.autostart && (a.autostart.installed || a.autostart.enabled));
    const btn = document.getElementById('agentAutostart');
    btn.dataset.action = installed ? 'uninstall' : 'install';
    btn.textContent = installed ? `${tr('autostart','Autostart')}: ON` : tr('install_autostart','Install autostart');
    document.getElementById('autostartBtn').dataset.action = btn.dataset.action;
    document.getElementById('autostartBtn').textContent = `${tr('autostart','Autostart')}: ${installed ? 'ON' : 'OFF'}`;
  } catch (e) {}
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
      toast(tr('limit_reached','Daily limit reached'), `${g.collection_name} ${tr('exceeded','exceeded')} ${Math.round(Number(g.seconds) / 60)} ${tr('min_today','min today')}`);
    }
  }
}

function renderLive(data) {
  const active = data.active;
  document.getElementById('nowApp').textContent = active ? active.app : tr('idle_unknown','Idle / unknown');
  document.getElementById('nowMeta').textContent = data.agent_alive
    ? `● ${tr('agent_active','agent active')}${active && active.title ? ' — ' + active.title : ''}`
    : `○ ${tr('agent_offline','agent offline')}`;
}

function renderCompare(data) {
  const d = data.today_vs_yesterday || {};
  const today = d.today || 0, yest = d.yesterday || 0;
  document.getElementById('compareValue').textContent = formatSeconds(today);
  const delta = today - yest;
  const sign = delta >= 0 ? '+' : '-';
  document.getElementById('compareMeta').textContent = `${tr('today','Today')} · ${tr('week','Yesterday')}: ${formatSeconds(yest)} (${sign}${formatSeconds(Math.abs(delta))})`;
  const goal = goalsCache.find(g => g.mode === 'limit' && Number(g.seconds) > 0) || goalsCache.find(g => g.mode === 'target' && Number(g.seconds) > 0);
  if (goal) {
    const sec = Number(goal.seconds);
    const pct = Math.min(100, Math.round((today / sec) * 100));
    document.getElementById('goalCardValue').textContent = `${formatSeconds(today)} / ${formatSeconds(sec)}`;
    document.getElementById('goalCardMeta').textContent = `${goal.collection_name} · ${pct}%`;
  } else {
    document.getElementById('goalCardValue').textContent = tr('no_goal','No limit set');
    document.getElementById('goalCardMeta').textContent = tr('daily_goals','Daily goals & limits');
  }
}

function renderWeeklyTrend(rows) {
  const el = document.getElementById('weeklyTrend');
  if (!rows.length) { el.innerHTML = `<span class="muted">${tr('no_data','No data yet')}</span>`; return; }
  const max = Math.max(...rows.map(r => r.seconds), 1);
  el.innerHTML = rows.map(r => {
    const pct = Math.max(2, Math.round((r.seconds / max) * 100));
    const label = new Date(r.ts * 1000).toLocaleDateString();
    return `<div class="tl-bar" style="height:${pct}%" title="${esc(label)} — ${formatSeconds(r.seconds)}"></div>`;
  }).join('');
}

function renderOSSummary(data) {
  const el = document.getElementById('osBreakdown');
  const rows = (data && data.rows) || [];
  if (!rows.length) { el.innerHTML = ''; return; }
  const total = rows.reduce((a, r) => a + r.seconds, 0) || 1;
  el.innerHTML = `<span class="os-label">${tr('by_os','By OS')}</span>` + rows.map(r =>
    `<span class="pill os-pill">${esc(r.key)} ${percent(r.seconds, total)}%</span>`
  ).join('');
}

function renderTimeline(data) {
  const el = document.getElementById('timeline');
  const rows = data.rows || [];
  if (!rows.length) { el.innerHTML = `<span class="muted">${tr('no_data','No data yet')}</span>`; return; }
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
  el.innerHTML = html + '</div>';
}

function renderSummary(data) {
  const totals = data.totals || {};
  const rows = data.rows || [];
  document.getElementById('totalTime').textContent = totals.seconds_human || '0s';
  document.getElementById('totalMeta').textContent = `${totals.samples || 0} ${tr('samples','samples')}`;
  document.getElementById('rangeValue').textContent = fmtRange(data.since || 'today');
  document.getElementById('rangeMeta').textContent = (totals.first_dt && totals.last_dt && totals.first_dt !== '-')
    ? `${totals.first_dt} → ${totals.last_dt}` : tr('no_data','No data yet');
  if (rows.length) {
    document.getElementById('topEntry').textContent = rows[0].key || '-';
    document.getElementById('topMeta').textContent = `${rows[0].seconds_human} (${percent(rows[0].seconds, totals.seconds)}%)`;
  } else {
    document.getElementById('topEntry').textContent = '-';
    document.getElementById('topMeta').textContent = tr('no_data','No data yet');
  }
  const body = document.getElementById('summaryBody');
  if (!rows.length) { body.innerHTML = `<tr><td colspan="4" class="muted">${tr('no_data','No data yet')}</td></tr>`; return; }
  const total = totals.seconds || rows.reduce((a, r) => a + (r.seconds || 0), 0) || 1;
  body.innerHTML = rows.map(r => {
    const pct = percent(r.seconds, total);
    return `<tr><td>${esc(r.key || '(unknown)')}</td><td class="num">${esc(r.seconds_human || '')}</td><td class="num">${pct}%</td><td class="bar-col"><div class="bar"><span style="width:${pct}%"></span></div></td></tr>`;
  }).join('');
}

function renderRecent(data) {
  const rows = data.rows || [];
  const body = document.getElementById('recentBody');
  if (!rows.length) { body.innerHTML = `<tr><td colspan="6" class="muted">${tr('no_samples','No samples yet.')}</td></tr>`; return; }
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
  const allTabs = [{ id: 'all', name: tr('all_apps','All apps'), app_count: apps.length }, ...collectionsCache];
  if (!allTabs.find(t => String(t.id) === String(selectedCollectionId))) selectedCollectionId = 'all';
  tabs.innerHTML = allTabs.map(c => {
    const active = String(c.id) === String(selectedCollectionId) ? ' active' : '';
    const count = c.id === 'all' ? apps.length : (c.app_count ?? 0);
    const del = (c.id !== 'all') ? `<span class="count" data-del="${c.id}" title="Delete">×</span>` : '';
    return `<button class="tab${active}" data-col="${esc(String(c.id))}">${esc(c.name)}<span class="count">${count}</span>${del}</button>`;
  }).join('');
  tabs.querySelectorAll('[data-col]').forEach(btn => btn.addEventListener('click', (e) => {
    const del = e.target.closest('[data-del]');
    if (del) { e.stopPropagation(); deleteCollection(del.getAttribute('data-del')); return; }
    selectedCollectionId = btn.getAttribute('data-col');
    renderCollections(data);
    renderFocus({ active: activeFocus, sessions: [] });
  }));

  const select = document.getElementById('assignAppSelect');
  const selectedBefore = select.value;
  select.innerHTML = apps.map(a => `<option value="${esc(a.app)}">${esc(a.app)}${a.collection_name ? ' — ' + esc(a.collection_name) : ''}</option>`).join('') || `<option value="">(${tr('no_samples','No samples yet')})</option>`;
  if (selectedBefore && apps.some(a => a.app === selectedBefore)) select.value = selectedBefore;

  const body = document.getElementById('appsBody');
  const filtered = apps.filter(a => selectedCollectionId === 'all' || String(a.collection_id) === String(selectedCollectionId));
  if (!filtered.length) { body.innerHTML = `<tr><td colspan="4" class="muted">${tr('no_apps_here','No apps in this view yet.')}</td></tr>`; }
  else {
    body.innerHTML = filtered.map(a => `
      <tr>
        <td>${esc(a.app)}</td>
        <td>${a.collection_name ? `<span class="pill">${esc(a.collection_name)}</span>` : `<span class="muted">${tr('unassigned','Unassigned')}</span>`}</td>
        <td class="num">${esc(formatSeconds(a.seconds || 0))}</td>
        <td class="num">${a.collection_name
          ? `<button class="small-btn" data-unassign="${esc(a.app)}">${tr('unassign','Unassign')}</button>`
          : `<button class="small-btn" data-quick="${esc(a.app)}">${tr('assign','Assign')} → ${esc(collectionsCache[0]?.name || '')}</button>`}</td>
      </tr>
    `).join('');
    body.querySelectorAll('[data-unassign]').forEach(btn => btn.addEventListener('click', () => unassignApp(btn.getAttribute('data-unassign'))));
    body.querySelectorAll('[data-quick]').forEach(btn => btn.addEventListener('click', () => quickAssign(btn.getAttribute('data-quick'))));
  }
  renderGoals();
}

function renderGoals() {
  const el = document.getElementById('goalsList');
  if (!collectionsCache.length) { el.innerHTML = `<div class="muted-inline">${tr('create_collection_hint')}</div>`; return; }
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
      status = `<span class="goal-status ${over ? 'over' : 'ok'}">${over ? tr('over_limit','OVER LIMIT') : (g.mode === 'target' && ratio >= 1 ? tr('target_met','TARGET MET') : Math.round(ratio * 100) + '%')}</span>`;
    }
    const barPct = sec > 0 ? Math.min(100, Math.round((used / sec) * 100)) : 0;
    return `<div class="goal-row" data-col="${c.id}">
      <span class="goal-name">${esc(c.name)}</span>
      <select class="goal-mode"><option value="limit" ${g.mode === 'limit' ? 'selected' : ''}>${tr('max_day','Max / day')}</option><option value="target" ${g.mode === 'target' ? 'selected' : ''}>${tr('target_day','Target / day')}</option></select>
      <input class="goal-minutes" type="number" min="0" max="1440" step="5" value="${sec ? Math.round(sec / 60) : 0}" title="minutes" /> <span class="muted-inline">min</span>
      <button class="small-btn goal-save">${tr('save','Save')}</button>
      <div class="goal-progress"><div class="bar"><span style="width:${barPct}%"></span></div></div>
      <span class="muted-inline">${formatSeconds(used)} ${tr('today_short','today')}</span>
      ${status}
    </div>`;
  }).join('');
  el.querySelectorAll('.goal-row').forEach(row => {
    row.querySelector('.goal-save').addEventListener('click', () => {
      saveGoal(Number(row.getAttribute('data-col')), row.querySelector('.goal-mode').value, Math.round((Number(row.querySelector('.goal-minutes').value) || 0) * 60));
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
  if (!confirm(tr('delete_collection_confirm'))) return;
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
async function quickAssign(app) {
  if (!collectionsCache.length) { setStatus(tr('create_collection_hint')); return; }
  try { await postJSON('/api/assignments', { app, collection_id: Number(collectionsCache[0].id) }); await load(); }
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
async function refreshCollections() {
  const since = document.getElementById('since').value;
  try { renderCollections(await fetchJSON(`/api/collections?since=${encodeURIComponent(since)}`)); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}
async function importConfig(file) {
  try {
    const cfg = JSON.parse(await file.text());
    const res = await postJSON('/api/config/import', { config: cfg });
    setStatus(`Imported ${JSON.stringify(res.imported)}`);
    await loadSettings(); await load();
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
    if ('Notification' in window && Notification.permission === 'default' && s.desktop_notifications) Notification.requestPermission().catch(() => {});
    if (!s.onboarded && !sessionStorage.getItem('onboard-dismissed')) openOnboarding();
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
    setStatus(tr('settings_saved','Settings saved'));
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
  try { await postJSON('/api/focus', { collection_id: selectedCollectionId === 'all' ? null : Number(selectedCollectionId), planned_minutes: Number(document.getElementById('focusMinutes').value) || 25 }); await loadLive(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}
async function stopFocus() {
  try { const r = await postJSON('/api/focus', {}, 'DELETE'); if (r.session) toast(tr('focus_ended','Focus session ended'), `${tr('active_time','Active time')}: ${formatSeconds(r.session.actual_seconds || 0)}`); await load(); }
  catch (e) { setStatus(`Error: ${e.message}`); }
}

async function loadRules() {
  try { document.getElementById('rulesEditor').value = (await fetchJSON('/api/rules')).text || ''; }
  catch (e) { setStatus(`Rules error: ${e.message}`); }
}
async function loadAutostart() { await loadAgent(); }
async function toggleAutostart(btn) {
  try {
    const r = await postJSON('/api/autostart', { action: btn.dataset.action || 'install' });
    toast(tr('autostart','Autostart'), r.message || (btn.dataset.action === 'install' ? tr('autostart_installed') : tr('autostart_removed')));
    await loadAgent();
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

async function openOnboarding() {
  const modal = document.getElementById('onboardingModal');
  const colBox = document.getElementById('onboardCollections');
  const appBox = document.getElementById('onboardApps');
  const cols = collectionsCache.length ? collectionsCache : (await fetchJSON('/api/collections')).collections;
  const apps = (await fetchJSON('/api/collections')).apps;
  colBox.innerHTML = cols.length
    ? cols.map(c => `<label class="onboard-chip"><input type="checkbox" class="ob-col" value="${c.id}" checked /> ${esc(c.name)}</label>`).join('')
    : `<span class="muted-inline">${tr('create_collection_hint')}</span>`;
  appBox.innerHTML = apps.length
    ? apps.map(a => `<span>${esc(a.app)}</span><select class="ob-app" data-app="${esc(a.app)}"><option value="">—</option>${cols.map(c => `<option value="${c.id}" ${String(a.collection_id) === String(c.id) ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select>`).join('')
    : `<span class="muted-inline">${tr('no_samples','No samples yet.')}</span>`;
  modal.classList.remove('hidden');
}
async function finishOnboarding() {
  const assignments = {};
  document.querySelectorAll('.ob-app').forEach(sel => { if (sel.value) assignments[sel.dataset.app] = Number(sel.value); });
  try {
    const r = await postJSON('/api/onboarding', {
      assignments,
      autostart: document.getElementById('onboardAutostart').checked,
      language: document.body.dataset.lang
    });
    if (r.autostart) toast(tr('autostart','Autostart'), r.autostart);
    document.getElementById('onboardingModal').classList.add('hidden');
    sessionStorage.setItem('onboard-dismissed', '1');
    await loadAgent(); await load();
  } catch (e) { setStatus(`Error: ${e.message}`); }
}

document.getElementById('refresh').addEventListener('click', load);
document.getElementById('since').addEventListener('change', load);
document.getElementById('by').addEventListener('change', load);
document.getElementById('createCollection').addEventListener('click', createCollection);
document.getElementById('assignAppBtn').addEventListener('click', assignSelectedApp);
document.getElementById('unassignAppBtn').addEventListener('click', unassignSelectedApp);
document.getElementById('newCollectionName').addEventListener('keydown', e => { if (e.key === 'Enter') createCollection(); });
document.getElementById('configImport').addEventListener('change', e => { if (e.target.files[0]) importConfig(e.target.files[0]); });
document.getElementById('saveSettings').addEventListener('click', saveSettings);
document.getElementById('addIgnore').addEventListener('click', addIgnore);
document.getElementById('ignorePattern').addEventListener('keydown', e => { if (e.key === 'Enter') addIgnore(); });
document.getElementById('focusStart').addEventListener('click', startFocus);
document.getElementById('focusStop').addEventListener('click', stopFocus);
document.getElementById('saveRules').addEventListener('click', async () => {
  try { await postJSON('/api/rules', { text: document.getElementById('rulesEditor').value }, 'PUT'); setStatus(tr('rules_saved','Rules saved')); }
  catch (e) { setStatus(`Rules error: ${e.message}`); }
});
document.getElementById('resetRules').addEventListener('click', async () => {
  if (!confirm(tr('reset_rules_confirm'))) return;
  try { await postJSON('/api/rules', {}, 'DELETE'); await loadRules(); setStatus(tr('rules_reset','Rules reset')); }
  catch (e) { setStatus(`Rules error: ${e.message}`); }
});
document.getElementById('autostartBtn').addEventListener('click', e => toggleAutostart(e.target));
document.getElementById('agentAutostart').addEventListener('click', e => toggleAutostart(e.target));
document.getElementById('agentStart').addEventListener('click', async () => {
  try { await postJSON('/api/agent/start'); toast(tr('start_agent','Start agent'), 'spawned'); setTimeout(loadAgent, 1500); }
  catch (e) { setStatus(`Error: ${e.message}`); }
});
document.getElementById('onboardingOpen').addEventListener('click', openOnboarding);
document.getElementById('onboardingClose').addEventListener('click', () => { document.getElementById('onboardingModal').classList.add('hidden'); sessionStorage.setItem('onboard-dismissed','1'); });
document.getElementById('onboardingFinish').addEventListener('click', finishOnboarding);
document.getElementById('langSelect').addEventListener('change', async e => {
  await postJSON('/api/settings', { language: e.target.value });
  await fetchJSON('/api/i18n?lang=' + e.target.value);
  location.reload();
});
document.getElementById('themeToggle').addEventListener('click', () => {
  document.body.classList.toggle('dark');
  localStorage.setItem('tracker-theme', document.body.classList.contains('dark') ? 'dark' : 'light');
});
let searchTimer = null;
document.getElementById('recentSearch').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(load, 300); });
document.addEventListener('keydown', e => {
  if (['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)) return;
  if (e.key === 'r' || e.key === 'R') load();
  if (e.key === 'f' || e.key === 'F') startFocus();
  if (e.key === '/') { e.preventDefault(); document.getElementById('recentSearch').focus(); }
  if (e.key === 't' || e.key === 'T') document.getElementById('themeToggle').click();
});
if (localStorage.getItem('tracker-theme') === 'dark') document.body.classList.add('dark');

const liveToggle = document.getElementById('liveToggle');
liveToggle.addEventListener('change', () => { if (liveToggle.checked) loadLive(); });
setInterval(() => { if (liveToggle.checked) loadLive(); }, 5000);
setInterval(() => { if (liveToggle.checked) load(); }, 30000);

(async () => {
  try { T = (await fetchJSON('/api/i18n?lang=' + document.body.dataset.lang)).t; } catch (e) {}
  load();
  loadSettings();
  loadRules();
  loadAutostart();
})();
