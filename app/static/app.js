const $ = selector => document.querySelector(selector);
const incidentList = $('#incident-list');
let incidents = [];
let selectedId = null;
let detailLoadedId = null;
const savedFilter = (() => { try { return localStorage.getItem('traceback.incidentFilter') || 'all'; } catch { return 'all'; } })();
let activeFilter = ['all', 'open', 'critical', 'resolved'].includes(savedFilter) ? savedFilter : 'all';
let searchTerm = (() => { try { return localStorage.getItem('traceback.incidentSearch') || ''; } catch { return ''; } })();
let overview = null;
let loading = false;
let refreshTimer = null;
let requestGeneration = 0;

const icons = {
  gateway: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 5h14v3H3zm0 7h14v3H3zM6 6.5h.01M6 13.5h.01"/></svg>',
  inventory: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m10 2.5 7 4v7l-7 4-7-4v-7l7-4Zm-7 4 7 4 7-4m-7 4v8"/></svg>',
  payment: '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2.5" y="4" width="15" height="12" rx="2"/><path d="M3 8h14m-11 4h3"/></svg>'
};
const serviceNames = {gateway:'API gateway', inventory:'Inventory', payment:'Payment provider'};

function esc(value = '') {
  return String(value).replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
}
function dateLabel(value, options = {}) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat([], {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit', ...options}).format(date);
}
function relativeTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h`;
  return `${Math.floor(seconds / 86400)}d`;
}
function showToast(message, error = false) {
  const toast = $('#toast');
  toast.textContent = message;
  toast.classList.toggle('error', error);
  toast.classList.add('show');
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove('show'), 3000);
}
let sessionKey = (() => { try { return sessionStorage.getItem('traceback.apiKey') || ''; } catch { return ''; } })();
let currentRole = '';
function setRoleVisibility(role) {
  currentRole = role;
  $('#role-badge').textContent = `${role} access`;
  $('#trigger').hidden = role !== 'admin';
  document.querySelectorAll('#toggle-status,#reinvestigate').forEach(button => { button.hidden = role === 'viewer'; });
}
function lockDashboard(message = '') {
  sessionKey = '';
  currentRole = '';
  try { sessionStorage.removeItem('traceback.apiKey'); } catch {}
  $('#app-shell').hidden = true;
  $('#auth-gate').hidden = false;
  $('#auth-error').textContent = message;
  $('#api-key-input').value = '';
  $('#api-key-input').focus();
}
async function authorize(key) {
  const response = await fetch('/auth/me', {headers:{'Accept':'application/json','Authorization':`Bearer ${key}`} });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || 'Could not authenticate this key');
  sessionKey = key;
  currentRole = data.role;
  try { sessionStorage.setItem('traceback.apiKey', key); } catch {}
  $('#auth-gate').hidden = true;
  $('#app-shell').hidden = false;
  setRoleVisibility(data.role);
  refreshDashboard(true);
}
async function api(path, options = {}) {
  const response = await fetch(path, {...options, headers:{'Accept':'application/json', ...(sessionKey ? {'Authorization':`Bearer ${sessionKey}`} : {}), ...(options.headers || {})}});
  let data;
  try { data = await response.json(); } catch { data = {}; }
  if (response.status === 401 && path !== '/auth/me') lockDashboard('Your session expired. Sign in again.');
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}
function visibleIncidents() {
  return incidents.filter(incident => {
    const severity = String(incident.severity || '').toLowerCase();
    const status = String(incident.status || '').toLowerCase();
    const matchesFilter = activeFilter === 'all' || (activeFilter === 'critical' ? severity === 'critical' : activeFilter === 'resolved' ? ['resolved','closed'].includes(status) : !['resolved','closed'].includes(status));
    const query = searchTerm.trim().toLowerCase();
    const matchesSearch = !query || [incident.title, incident.service, incident.summary, incident.severity, incident.status].join(' ').toLowerCase().includes(query);
    return matchesFilter && matchesSearch;
  });
}
function renderIncidentList() {
  const searchInput = $('#search-input');
  if (searchInput && searchInput.value !== searchTerm) searchInput.value = searchTerm;
  const rows = visibleIncidents();
  $('#queue-total').textContent = rows.length;
  $('#queue-page').textContent = rows.length ? `1–${rows.length} of ${rows.length}` : '0 incidents';
  $('#nav-count').textContent = incidents.filter(i => !['resolved','closed'].includes(String(i.status).toLowerCase())).length;
  if (!rows.length) {
    const hasFilters = incidents.length > 0;
    incidentList.innerHTML = `<div class="empty-state"><strong>${hasFilters ? 'No matching incidents' : 'All clear'}</strong><span>${hasFilters ? 'Try changing your filters or search terms.' : 'No incidents are currently in the queue. Run an incident drill to see the investigation workflow.'}</span>${hasFilters ? '<button class="secondary-button" id="clear-filters">Clear filters</button>' : ''}</div>`;
    $('#clear-filters')?.addEventListener('click', () => { searchTerm = ''; $('#search-input').value = ''; setFilter('all'); });
    return;
  }
  incidentList.innerHTML = rows.map(incident => {
    const severity = String(incident.severity || 'info').toLowerCase();
    const selected = incident.id === selectedId;
    const age = relativeTime(incident.started_at || incident.detected_at);
    return `<button type="button" class="incident-item ${selected ? 'selected' : ''}" data-id="${esc(incident.id)}" aria-pressed="${selected}" aria-label="${esc(severity)} incident: ${esc(incident.title)}">
      <span class="incident-grid"><span class="incident-primary"><span class="incident-title">${esc(incident.title)}</span><span class="incident-service"><i class="service-mini-dot"></i>${esc(incident.service || 'unknown service')}</span></span><span class="severity-badge ${esc(severity)}">${esc(severity)}</span><span class="incident-age">${esc(age)}</span></span>
      <span class="incident-status-line"><span>${esc(incident.status || 'open')}</span><span>${dateLabel(incident.detected_at, {year:undefined})}</span></span>
    </button>`;
  }).join('');
  incidentList.querySelectorAll('.incident-item').forEach(button => button.addEventListener('click', () => showIncident(button.dataset.id)));
}
function renderOverview() {
  if (!overview) return;
  const open = incidents.filter(i => !['resolved','closed'].includes(String(i.status).toLowerCase()));
  const critical = open.filter(i => String(i.severity).toLowerCase() === 'critical').length;
  const services = overview.services || [];
  const healthy = services.filter(s => s.status === 'healthy').length;
  const configured = services.filter(s => s.status !== 'unconfigured').length;
  $('#metric-open').textContent = open.length;
  $('#metric-critical').textContent = critical;
  $('#metric-services').innerHTML = `${healthy}<small> / ${configured || 3}</small>`;
  $('#metric-events').textContent = Number(overview.events_last_hour || 0).toLocaleString();
  renderActivity(overview.activity || []);
  $('#open-foot').textContent = open.length ? `${open.length} require attention` : 'No active incidents';
  $('#critical-foot').textContent = critical ? 'Immediate response recommended' : 'No critical incidents';
  $('#services-foot').textContent = configured ? `${healthy} healthy · ${configured - healthy} need attention` : 'Service probes not configured';
  $('#storage-label').textContent = String(overview.storage || 'unknown').toUpperCase();
  $('#updated-at').textContent = new Intl.DateTimeFormat([], {hour:'2-digit', minute:'2-digit', second:'2-digit'}).format(new Date(overview.generated_at));
  $('#last-signal').textContent = overview.latest_event_at ? `Latest signal ${relativeTime(overview.latest_event_at)} ago` : 'No signals received yet';
  const allHealthy = configured > 0 && healthy === configured;
  const apiState = configured === 0 ? 'API connected · probes not configured' : allHealthy ? 'All systems operational' : `${healthy}/${configured} services healthy`;
  $('#health-text').textContent = apiState;
  $('#sidebar-pulse').className = `status-pulse ${allHealthy ? 'healthy' : configured ? 'unavailable' : ''}`;
  $('#footer-api-state').textContent = `API status: ${allHealthy ? 'operational' : configured ? 'degraded' : 'connected'}`;
  renderServiceHealth(services);
}
function renderActivity(buckets) {
  const chart = $('#activity-chart');
  if (!chart) return;
  if (!buckets.length) {
    chart.setAttribute('aria-label', 'No telemetry activity in the last hour');
    chart.innerHTML = '<div class="activity-empty">No telemetry received in the last hour</div>';
    return;
  }
  const peak = Math.max(1, ...buckets.map(bucket => Number(bucket.total) || 0));
  chart.setAttribute('aria-label', `${buckets.reduce((sum, bucket) => sum + (Number(bucket.total) || 0), 0)} events in the last hour, grouped into five-minute intervals`);
  chart.innerHTML = buckets.map((bucket, index) => {
    const total = Math.max(0, Number(bucket.total) || 0);
    const errors = Math.min(total, Math.max(0, Number(bucket.errors) || 0));
    const height = total ? Math.max(4, Math.round(total / peak * 100)) : 0;
    const errorHeight = total ? Math.round(errors / peak * 100) : 0;
    const label = dateLabel(bucket.start, {month:'short', day:'numeric', minute:'2-digit'});
    return `<div class="activity-column" title="${esc(label)} · ${total} events · ${errors} errors"><span class="activity-bar-stack"><i class="activity-bar-total" style="height:${height}%"></i><i class="activity-bar-errors" style="height:${errorHeight}%"></i></span><span class="activity-tick">${index % 3 === 0 ? esc(new Intl.DateTimeFormat([], {hour:'2-digit', minute:'2-digit'}).format(new Date(bucket.start))) : ''}</span></div>`;
  }).join('');
}
function renderServiceHealth(services) {
  const host = $('#service-health-list');
  host.innerHTML = services.map(service => {
    const status = service.status || 'unconfigured';
    const stateLabel = status === 'healthy' ? 'Healthy' : status === 'unavailable' ? 'Unavailable' : status === 'degraded' ? 'Degraded' : 'Not configured';
    const latency = service.latency_ms == null ? 'health probe' : `${service.latency_ms} ms probe`;
    document.querySelector(`[data-node-status="${service.name}"]`)?.classList.add(status);
    const node = document.querySelector(`[data-node-status="${service.name}"]`);
    if (node) { node.className = `node-status ${status}`; node.setAttribute('aria-label', stateLabel); }
    return `<article class="service-health-item"><span class="service-health-icon">${icons[service.name] || ''}</span><span class="service-health-copy"><b>${esc(serviceNames[service.name] || service.name)}</b><small>${esc(latency)}</small></span><span class="health-state ${esc(status)}"><i></i>${esc(stateLabel)}</span></article>`;
  }).join('') || '<div class="service-health-placeholder">No service health data configured.</div>';
  const scope = document.querySelector('.topology-scope');
  if (scope) scope.innerHTML = `<i></i> ${services.filter(s => s.status === 'healthy').length}/${services.length || 3} HEALTHY`;
}
function parseAttributes(value) {
  if (!value || typeof value === 'object') return value || {};
  try { return JSON.parse(value); } catch { return {}; }
}
function renderTimeline(events) {
  if (!events.length) return '<div class="muted">No timeline events attached to this incident.</div>';
  return `<div class="timeline">${events.slice(0, 8).map(event => {
    const severity = String(event.severity || '').toLowerCase();
    const attrs = parseAttributes(event.attributes);
    const trace = event.trace_id ? ` · trace ${esc(String(event.trace_id).slice(0, 12))}` : '';
    const latency = attrs.latency_ms != null ? ` · ${esc(attrs.latency_ms)} ms` : '';
    return `<div class="timeline-row"><span class="timeline-time">${dateLabel(event.timestamp, {month:undefined, day:undefined, year:undefined})}</span><i class="timeline-point ${esc(severity)}"></i><span class="timeline-message"><b>${esc(event.service)}</b> · ${esc(event.message)}${latency}${trace}</span></div>`;
  }).join('')}</div>`;
}
async function showIncident(id) {
  const generation = ++requestGeneration;
  selectedId = id;
  detailLoadedId = null;
  renderIncidentList();
  $('#detail').innerHTML = '<div class="loading-state detail-loading"><span class="spinner"></span>Loading investigation evidence</div>';
  try {
    const incident = await api(`/incidents/${encodeURIComponent(id)}`);
    if (generation !== requestGeneration || selectedId !== id) return;
    const report = incident.report || {};
    const severity = String(incident.severity || 'info').toLowerCase();
    const evidence = (incident.evidence || []).map(item => `<div class="evidence-row"><span class="evidence-tag">${esc(item.source_type)}</span><span class="evidence-detail">${esc(item.explanation)}<span class="evidence-source">Source ${esc(item.source_id)}</span></span><span class="evidence-score">${Number(item.relevance || 0).toFixed(2)}</span></div>`).join('') || '<div class="muted">No evidence sources attached.</div>';
    const runbooks = (report.runbooks || []).map(book => `<article class="runbook"><b>${esc(book.title)}</b> <span class="runbook-source">· ${esc(book.source)}</span><p>${esc(book.text)}</p></article>`).join('') || '<div class="muted">No matching runbook guidance.</div>';
    const confirm = (report.confirm || []).map(item => `<li>${esc(item)}</li>`).join('') || '<li>Evidence is being collected.</li>';
    const disconfirm = (report.disconfirm || []).map(item => `<li>${esc(item)}</li>`).join('') || '<li>No counter-checks available yet.</li>';
    const eventRows = incident.timeline || [];
    const traceIds = [...new Set(eventRows.map(e => e.trace_id).filter(Boolean))];
    detailLoadedId = id;
    const isResolved = ['resolved','closed'].includes(String(incident.status || '').toLowerCase());
    $('#detail').innerHTML = `<div data-detail-ready="true" class="detail-topline"><div class="detail-breadcrumb"><span>Incident queue</span><span>›</span><strong>Investigation</strong><span class="count-pill">${esc(incident.id.slice(0, 12))}</span></div><div class="detail-actions"><button class="status-button ${isResolved ? 'reopen-button' : 'resolve-button'}" id="toggle-status" type="button">${isResolved ? 'Reopen incident' : 'Resolve incident'}</button><button class="secondary-button" id="copy-incident" type="button">Copy ID</button><button class="action-button" id="reinvestigate" type="button"><svg viewBox="0 0 20 20"><path d="M16.5 8A6.7 6.7 0 0 0 4.9 5.7L3.5 7M3.5 7V3.5M3.5 7H7m-3.5 5a6.7 6.7 0 0 0 11.6 2.3l1.4-1.3"/></svg>Re-run analysis</button></div></div>
      <div class="detail-head"><div class="detail-heading-row"><div><div class="detail-kicker"><i class="detail-severity-dot ${severity}"></i>${esc(severity.toUpperCase())} SEVERITY <span>·</span> ${esc(String(incident.status || 'open').toUpperCase())}</div><h2 class="detail-title">${esc(incident.title)}</h2></div></div><div class="detail-summary">${esc(incident.summary)}</div><div class="detail-meta"><span>SERVICE <b>${esc(incident.service)}</b></span><span>STARTED <b>${dateLabel(incident.started_at)}</b></span><span>DETECTED <b>${dateLabel(incident.detected_at)}</b></span>${traceIds.length ? `<span>TRACE <b>${traceIds.length} correlated</b></span>` : ''}</div></div>
      <div class="detail-body"><section class="detail-section"><div class="block-title">LEADING ASSESSMENT <span class="confidence ${esc(report.confidence || '')}">${esc(report.confidence || 'pending')} confidence</span></div><div class="assessment-card"><div class="assessment-label">Most likely cause</div><div class="assessment-copy">${esc(report.assessment || 'Investigation report is being generated.')}</div></div></section>
      <section class="detail-section hypothesis-grid"><article class="hypothesis-card"><h3><i></i>Supporting signals</h3><ul>${confirm}</ul></article><article class="hypothesis-card disconfirm"><h3><i></i>Counter-checks</h3><ul>${disconfirm}</ul></article></section>
      <section class="detail-section"><div class="block-title">EVENT TIMELINE <span class="count-pill">${eventRows.length} events</span></div>${renderTimeline(eventRows)}</section>
      <section class="detail-section"><div class="block-title">LINKED EVIDENCE <span class="count-pill">${(incident.evidence || []).length} sources</span></div><div class="evidence-list">${evidence}</div></section>
      <section class="detail-section"><div class="block-title">RUNBOOK GUIDANCE</div>${runbooks}</section><div class="detail-attribution">Analysis generated by ${esc(report.generated_by || 'Traceback deterministic investigator')} · Recommendations require operator review.</div></div>`;
    $('#toggle-status').hidden = currentRole === 'viewer';
    $('#reinvestigate').hidden = currentRole === 'viewer';
    $('#toggle-status').addEventListener('click', async event => {
      const button = event.currentTarget;
      const nextStatus = isResolved ? 'open' : 'resolved';
      button.disabled = true;
      try {
        await api(`/incidents/${encodeURIComponent(id)}/status`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({status:nextStatus})});
        const current = incidents.find(item => item.id === id);
        if (current) current.status = nextStatus;
        showToast(nextStatus === 'resolved' ? 'Incident resolved' : 'Incident reopened');
        await refreshDashboard(true);
      } catch (error) { showToast(error.message || 'Could not update incident status', true); }
      finally { button.disabled = false; }
    });
    $('#copy-incident').addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(incident.id); showToast('Incident ID copied'); }
      catch { showToast(`Incident ID: ${incident.id}`); }
    });
    $('#reinvestigate').addEventListener('click', async event => {
      const button = event.currentTarget;
      button.disabled = true;
      try { await api(`/incidents/${encodeURIComponent(id)}/investigate`, {method:'POST'}); showToast('Investigation queued'); window.setTimeout(() => showIncident(id), 1400); }
      catch (error) { showToast(error.message, true); }
      finally { button.disabled = false; }
    });
  } catch (error) {
    if (generation !== requestGeneration || selectedId !== id) return;
    $('#detail').innerHTML = `<div class="empty-state detail-empty"><strong>Could not load this incident</strong><span>${esc(error.message)}</span><button class="secondary-button" id="retry-detail">Retry</button></div>`;
    $('#retry-detail')?.addEventListener('click', () => showIncident(id));
  }
}
function setFilter(filter) {
  activeFilter = filter;
  try { localStorage.setItem('traceback.incidentFilter', filter); } catch {}
  document.querySelectorAll('.filter-tab').forEach(button => {
    const active = button.dataset.filter === filter;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  });
  renderIncidentList();
  if (!visibleIncidents().some(item => item.id === selectedId)) {
    const next = visibleIncidents()[0];
    if (next) showIncident(next.id);
  }
}
async function refreshDashboard(forceDetail = false) {
  if (loading) {
    if (forceDetail) {
      window.clearTimeout(refreshTimer);
      refreshTimer = window.setTimeout(() => refreshDashboard(true), 250);
    }
    return;
  }
  loading = true;
  $('#refresh').classList.add('is-loading');
  try {
    const [nextIncidents, nextOverview] = await Promise.all([api('/incidents'), api('/ops/overview')]);
    incidents = nextIncidents;
    overview = nextOverview;
    renderOverview();
    renderIncidentList();
    if (!selectedId || !incidents.some(i => i.id === selectedId)) selectedId = visibleIncidents()[0]?.id || incidents[0]?.id || null;
    if (selectedId && (forceDetail || detailLoadedId !== selectedId)) await showIncident(selectedId);
    else if (!selectedId) { detailLoadedId = null; requestGeneration++; renderEmptyDetail(); }
  } catch (error) {
    $('#health-text').textContent = 'API unavailable';
    $('#sidebar-pulse').className = 'status-pulse unavailable';
    $('#footer-api-state').textContent = 'API status: unavailable';
    showToast(error.message || 'Unable to refresh dashboard', true);
  } finally {
    loading = false;
    $('#refresh').classList.remove('is-loading');
    if (refreshTimer) {
      window.clearTimeout(refreshTimer);
      refreshTimer = null;
      window.setTimeout(() => refreshDashboard(true), 250);
    }
  }
}
function renderEmptyDetail() {
  $('#detail').innerHTML = '<div class="empty-state detail-empty"><strong>Select an incident</strong><span>Choose an item from the queue to inspect its timeline, investigation, and evidence.</span></div>';
}
$('#auth-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector('button[type="submit"]');
  button.disabled = true;
  $('#auth-error').textContent = '';
  try { await authorize($('#api-key-input').value.trim()); }
  catch (error) { $('#auth-error').textContent = error.message; }
  finally { button.disabled = false; }
});
$('#sign-out').addEventListener('click', () => lockDashboard());
$('#trigger').addEventListener('click', async event => {
  const button = event.currentTarget;
  button.disabled = true;
  button.querySelector('span').textContent = 'Running incident drill…';
  try {
    const result = await api('/demo/scenarios/bad-deploy/trigger', {method:'POST'});
    selectedId = result.incident_ids?.at(-1) || null;
    await refreshDashboard(true);
    showToast(`Analysis queued · ${result.events_written} events ingested`);
  } catch (error) { showToast(error.message || 'Incident drill failed', true); }
  finally { button.disabled = false; button.querySelector('span').textContent = 'Run incident drill'; }
});
$('#refresh').addEventListener('click', () => refreshDashboard(true));
$('#search-input').addEventListener('input', event => { searchTerm = event.target.value; try { localStorage.setItem('traceback.incidentSearch', searchTerm); } catch {} renderIncidentList(); });
document.querySelectorAll('.filter-tab').forEach(button => button.addEventListener('click', () => setFilter(button.dataset.filter)));
const resolvedFilterButton = document.querySelector('[data-filter="resolved"]');
if (resolvedFilterButton) resolvedFilterButton.setAttribute('aria-pressed', String(activeFilter === 'resolved'));
document.querySelectorAll('.filter-tab').forEach(button => button.classList.toggle('active', button.dataset.filter === activeFilter));
$('#search-input').value = searchTerm;
document.addEventListener('keydown', event => {
  if (event.key === '/' && !['INPUT','TEXTAREA'].includes(document.activeElement.tagName)) { event.preventDefault(); $('#search-input').focus(); }
  if (event.key === 'Escape' && document.activeElement === $('#search-input')) { $('#search-input').value = ''; searchTerm = ''; renderIncidentList(); $('#search-input').blur(); }
});
if (sessionKey) {
  authorize(sessionKey).catch(() => lockDashboard('Session expired. Enter your API key again.'));
} else {
  lockDashboard();
}
window.setInterval(() => { if (sessionKey) refreshDashboard(); }, 15000);
