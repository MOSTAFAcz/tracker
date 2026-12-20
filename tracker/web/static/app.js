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

async function load() {
  const since = document.getElementById('since').value;
  const by = document.getElementById('by').value;
  const exportLink = document.getElementById('exportLink');
  exportLink.href = `/api/export.csv?since=${encodeURIComponent(since)}`;

  document.getElementById('tableTitle').textContent = `By ${by}`;
  setStatus('Loading...');

  try {
    const [summary, recent] = await Promise.all([
      fetchJSON(`/api/summary?since=${encodeURIComponent(since)}&by=${encodeURIComponent(by)}`),
      fetchJSON(`/api/recent?limit=30`)
    ]);
    renderSummary(summary);
    renderRecent(recent);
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

document.getElementById('refresh').addEventListener('click', load);
document.getElementById('since').addEventListener('change', load);
document.getElementById('by').addEventListener('change', load);
load();
