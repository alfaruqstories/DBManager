/* ==========================================================================
   DB Manager — Frontend Application
   Vanilla JS, no framework, no dependencies.
   Communicates with Python via window.pywebview.api (PyWebView bridge).
   ========================================================================== */

'use strict';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const state = {
  connections: [],          // [{id, name, type, color, group}]
  expanded: {
    conns: new Set(),       // expanded conn ids
    dbs: new Map(),         // connId -> Set of expanded db names
  },
  loaded: {
    dbs: new Map(),         // connId -> [db names] (cached)
    colls: new Map(),       // "connId/db" -> [coll names] (cached)
  },
  active: {
    connId: null,
    db: null,
    collection: null,
    tab: 'table',
  },
  table: {
    docs: [],
    total: 0,
    limit: 50,
    offset: 0,
    filter: '',
  },
  query: {
    history: [],            // [{id, prompt, query, timestamp, db, collection}]
    historyVisible: false,
  },
  loading: new Set(),       // spinner tokens
  connSearch: '',
  aiConfig: { endpoint: '', model: 'gpt-4o', has_key: false },
  darkMode: false,
};

// ---------------------------------------------------------------------------
// DB type → sidebar icon class mapping
// ---------------------------------------------------------------------------
const DB_ICON_MAP = {
  mongodb: 'tree-icon--mongo',
  mongo: 'tree-icon--mongo',
  postgresql: 'tree-icon--pg',
  postgres: 'tree-icon--pg',
  mysql: 'tree-icon--mysql',
  mariadb: 'tree-icon--mysql',
  sqlite: 'tree-icon--sqlite',
  redis: 'tree-icon--redis',
};

const DB_ICON_LABEL = {
  mongodb: 'M',
  mongo: 'M',
  postgresql: 'PG',
  postgres: 'PG',
  mysql: 'MY',
  mariadb: 'MA',
  sqlite: 'SL',
  redis: 'RE',
};

// DB type catalogue — loaded from Python on init via get_db_types()
let DB_CATALOGUE = {};
let ALL_DB_OPTIONS = [];
let URI_PLACEHOLDERS = {};

function loadDbCatalogue(catalogue) {
  DB_CATALOGUE = catalogue;
  ALL_DB_OPTIONS = Object.values(catalogue).flat();
  URI_PLACEHOLDERS = {};
  ALL_DB_OPTIONS.forEach(db => {
    URI_PLACEHOLDERS[db.id] = db.placeholder || '';
  });
}

// ---------------------------------------------------------------------------
// Python API wrapper
// ---------------------------------------------------------------------------
async function pyapi(method, ...args) {
  if (!window.pywebview || !window.pywebview.api) {
    throw new Error('Not running inside PyWebView — run with: python3 main.py');
  }
  const fn = window.pywebview.api[method];
  if (!fn) {
    throw new Error(`API method '${method}' not implemented`);
  }
  const result = await fn(...args);
  return result;
}

// ---------------------------------------------------------------------------
// Dark Mode
// ---------------------------------------------------------------------------
function initDarkMode() {
  const saved = localStorage.getItem('dbmanager-dark-mode');
  state.darkMode = saved === 'true';
  applyDarkMode();
}

function applyDarkMode() {
  if (state.darkMode) {
    document.documentElement.setAttribute('data-theme', 'dark');
  } else {
    document.documentElement.removeAttribute('data-theme');
  }
  updateDarkModeIcon();
}

function toggleDarkMode() {
  state.darkMode = !state.darkMode;
  localStorage.setItem('dbmanager-dark-mode', String(state.darkMode));
  applyDarkMode();
}

function updateDarkModeIcon() {
  const icon = document.getElementById('dark-mode-icon');
  if (!icon) return;
  if (state.darkMode) {
    // Sun icon
    icon.innerHTML = `<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>`;
  } else {
    // Moon icon
    icon.innerHTML = `<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>`;
  }
}

// ---------------------------------------------------------------------------
// Initialisation
// ---------------------------------------------------------------------------
async function init() {
  if (window._dbmInitDone) return;
  window._dbmInitDone = true;

  initDarkMode();
  bindStaticEvents();
  bindKeyboardShortcuts();

  try {
    const typesRes = await pyapi('get_db_types');
    if (typesRes.success) loadDbCatalogue(typesRes.data);
  } catch (e) {
    console.error('get_db_types failed:', e);
  }

  await loadConnections();

  renderSidebar();
  renderContent();

  pyapi('get_ai_config').then(res => {
    if (res.success) state.aiConfig = res.data;
  }).catch(() => {});

  pyapi('check_for_updates').then(res => {
    if (res.success && res.data && res.data.has_update) {
      showUpdateBanner(res.data.latest, res.data.url);
    }
  }).catch(() => {});
}

// ---------------------------------------------------------------------------
// Load connections from backend
// ---------------------------------------------------------------------------
async function loadConnections() {
  const res = await pyapi('get_connections');
  if (res.success) {
    state.connections = res.data || [];
    updateConnectionsLabel();
  }
}

function updateConnectionsLabel() {
  const el = document.getElementById('connections-label');
  if (el) el.textContent = `CONNECTIONS`;
}

function showUpdateBanner(version, url) {
  const banner = document.getElementById('update-banner');
  const text = document.getElementById('update-banner-text');
  const link = document.getElementById('update-banner-link');
  if (!banner) return;
  text.textContent = `v${version} available`;
  if (url) {
    link.onclick = (e) => { e.preventDefault(); window.pywebview.api.open_url(url); };
  }
  banner.removeAttribute('hidden');
}

// ---------------------------------------------------------------------------
// Static event bindings
// ---------------------------------------------------------------------------
function bindStaticEvents() {
  document.getElementById('new-conn-btn').addEventListener('click', openNewConnectionModal);
  document.getElementById('settings-btn').addEventListener('click', openSettingsModal);
  document.getElementById('dark-mode-btn').addEventListener('click', toggleDarkMode);

  document.getElementById('conn-search').addEventListener('input', e => {
    state.connSearch = e.target.value.toLowerCase();
    renderSidebar();
  });

  document.querySelectorAll('[data-close]').forEach(btn => {
    btn.addEventListener('click', () => closeModal(btn.dataset.close));
  });

  document.querySelectorAll('.modal-overlay').forEach(overlay => {
    overlay.addEventListener('click', e => {
      if (e.target === overlay) closeModal(overlay.id);
    });
  });

  document.getElementById('test-conn-btn').addEventListener('click', testNewConnection);
  document.getElementById('save-conn-btn').addEventListener('click', saveNewConnection);
  document.getElementById('edit-test-btn').addEventListener('click', testEditConnection);
  document.getElementById('edit-save-btn').addEventListener('click', saveEditConnection);
  document.getElementById('save-settings-btn').addEventListener('click', saveSettings);
  document.getElementById('ai-provider-select').addEventListener('change', e => selectAiProvider(e.target.value));

  document.getElementById('conn-type-select').addEventListener('change', e => {
    const uriField = document.getElementById('conn-uri-input');
    uriField.placeholder = URI_PLACEHOLDERS[e.target.value] || URI_PLACEHOLDERS.default || '';
    autoAssignColor(e.target.value);
    autoGenerateName();
  });

  document.getElementById('conn-uri-input').addEventListener('input', () => {
    autoGenerateName();
  });

  document.getElementById('conn-name-input').addEventListener('input', e => {
    // User typed manually — stop auto-filling
    e.target.dataset.autoFilled = 'false';
  });
}

// ---------------------------------------------------------------------------
// Keyboard shortcuts
// ---------------------------------------------------------------------------
function bindKeyboardShortcuts() {
  document.addEventListener('keydown', e => {
    const meta = e.metaKey || e.ctrlKey;

    // Escape — close modals / overlays
    if (e.key === 'Escape') {
      const modals = ['new-conn-modal', 'edit-conn-modal', 'settings-modal', 'confirm-dialog', 'shortcuts-overlay'];
      for (const id of modals) {
        const el = document.getElementById(id);
        if (el && !el.hasAttribute('hidden')) {
          closeModal(id);
          e.preventDefault();
          return;
        }
      }
    }

    // ? — show keyboard shortcuts (only when no modal open, not in input)
    if (e.key === '?' && !meta && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) {
      const overlay = document.getElementById('shortcuts-overlay');
      if (overlay) overlay.removeAttribute('hidden');
      e.preventDefault();
      return;
    }

    // ⌘K — focus search
    if (meta && e.key === 'k') {
      e.preventDefault();
      const search = document.getElementById('conn-search');
      if (search) search.focus();
      return;
    }

    // ⌘N — new connection
    if (meta && e.key === 'n') {
      e.preventDefault();
      openNewConnectionModal();
      return;
    }

    // ⌘R — refresh current collection
    if (meta && e.key === 'r') {
      e.preventDefault();
      if (state.active.collection && state.active.tab === 'table') {
        loadTableData();
      }
      return;
    }

    // ⌘, — settings
    if (meta && e.key === ',') {
      e.preventDefault();
      openSettingsModal();
      return;
    }
  });
}

// ---------------------------------------------------------------------------
// Sidebar rendering
// ---------------------------------------------------------------------------
function renderSidebar() {
  const tree = document.getElementById('connection-tree');
  const search = state.connSearch;

  const filtered = search
    ? state.connections.filter(c => c.name.toLowerCase().includes(search) || c.type.toLowerCase().includes(search))
    : state.connections;

  if (filtered.length === 0) {
    tree.innerHTML = `<div class="tree-empty">${
      state.connections.length === 0
        ? 'No connections yet.<br/>Click + to add one.'
        : 'No matches.'
    }</div>`;
    return;
  }

  // Group connections by their group field
  const grouped = new Map(); // group name -> [conn]
  for (const conn of filtered) {
    const g = conn.group || '';
    if (!grouped.has(g)) grouped.set(g, []);
    grouped.get(g).push(conn);
  }

  // Render: ungrouped first, then named groups alphabetically
  const ungrouped = grouped.get('') || [];
  const namedGroups = [...grouped.entries()]
    .filter(([g]) => g !== '')
    .sort(([a], [b]) => a.localeCompare(b));

  let html = ungrouped.map(conn => renderConnectionNode(conn)).join('');
  for (const [groupName, conns] of namedGroups) {
    html += `<div class="tree-group-header">${escapeHtml(groupName)}</div>`;
    html += conns.map(conn => renderConnectionNode(conn)).join('');
  }

  tree.innerHTML = html;
}

function renderConnectionNode(conn) {
  const isExpanded = state.expanded.conns.has(conn.id);
  const isActive   = state.active.connId === conn.id;
  const iconClass  = DB_ICON_MAP[conn.type] || 'tree-icon--default';
  const iconLabel  = DB_ICON_LABEL[conn.type] || conn.type.slice(0, 2).toUpperCase();
  const colorStyle = conn.color ? `border-left:3px solid ${escapeAttr(conn.color)};padding-left:9px;` : '';
  const colorDot   = conn.color
    ? `<span class="tree-color-dot" style="background:${escapeAttr(conn.color)}"></span>`
    : '';

  let childrenHtml = '';
  if (isExpanded) {
    const dbs = state.loaded.dbs.get(conn.id);
    if (dbs === undefined) {
      childrenHtml = `<div class="tree-loading"><span class="spinner spinner--sm"></span> Loading…</div>`;
    } else if (dbs.length === 0) {
      childrenHtml = `<div class="tree-loading">No databases found</div>`;
    } else {
      childrenHtml = dbs.map(db => renderDatabaseNode(conn.id, db)).join('');
    }
  }

  return `
    <div class="tree-item tree-item--conn${isActive && !state.active.db ? ' active' : ''}"
         data-conn-id="${escapeAttr(conn.id)}"
         style="${colorStyle}"
         onclick="handleConnClick(event, '${escapeAttr(conn.id)}')">
      <span class="tree-expand${isExpanded ? ' expanded' : ''}"
            onclick="event.stopPropagation(); toggleConn('${escapeAttr(conn.id)}')">
        <svg width="7" height="7" viewBox="0 0 8 8" fill="currentColor">
          <path d="M2 1 L6 4 L2 7 Z"/>
        </svg>
      </span>
      ${colorDot}
      <span class="tree-icon ${iconClass}">${escapeHtml(iconLabel)}</span>
      <span class="tree-label">${escapeHtml(conn.name)}</span>
      <span class="tree-badge">${escapeHtml(conn.type)}</span>
    </div>
    ${childrenHtml}
  `;
}

function renderDatabaseNode(connId, db) {
  const key = `${connId}/${db}`;
  const isExpanded = (state.expanded.dbs.get(connId) || new Set()).has(db);
  const isActive   = state.active.connId === connId && state.active.db === db;

  let childrenHtml = '';
  if (isExpanded) {
    const colls = state.loaded.colls.get(key);
    if (colls === undefined) {
      childrenHtml = `<div class="tree-loading"><span class="spinner spinner--sm"></span> Loading…</div>`;
    } else if (colls.length === 0) {
      childrenHtml = `<div class="tree-loading">No collections</div>`;
    } else {
      childrenHtml = colls.map(coll => renderCollectionNode(connId, db, coll)).join('');
    }
  }

  return `
    <div class="tree-item tree-item--db${isActive && !state.active.collection ? ' active' : ''}"
         onclick="handleDbClick(event, '${escapeAttr(connId)}', '${escapeAttr(db)}')">
      <span class="tree-expand${isExpanded ? ' expanded' : ''}"
            onclick="event.stopPropagation(); toggleDb('${escapeAttr(connId)}', '${escapeAttr(db)}')">
        <svg width="7" height="7" viewBox="0 0 8 8" fill="currentColor">
          <path d="M2 1 L6 4 L2 7 Z"/>
        </svg>
      </span>
      <span class="tree-icon tree-icon--db">&#128193;</span>
      <span class="tree-label">${escapeHtml(db)}</span>
    </div>
    ${childrenHtml}
  `;
}

function renderCollectionNode(connId, db, coll) {
  const isActive = state.active.connId === connId
    && state.active.db === db
    && state.active.collection === coll;

  return `
    <div class="tree-item tree-item--coll${isActive ? ' active' : ''}"
         onclick="selectCollection('${escapeAttr(connId)}', '${escapeAttr(db)}', '${escapeAttr(coll)}')">
      <span class="tree-icon tree-icon--coll">&#128196;</span>
      <span class="tree-label">${escapeHtml(coll)}</span>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Tree expand/collapse logic
// ---------------------------------------------------------------------------
async function toggleConn(connId) {
  if (state.expanded.conns.has(connId)) {
    state.expanded.conns.delete(connId);
    renderSidebar();
  } else {
    state.expanded.conns.add(connId);
    renderSidebar();
    await loadDbsForConn(connId);
    renderSidebar();
  }
}

async function toggleDb(connId, db) {
  if (!state.expanded.dbs.has(connId)) state.expanded.dbs.set(connId, new Set());
  const set = state.expanded.dbs.get(connId);
  if (set.has(db)) {
    set.delete(db);
    renderSidebar();
  } else {
    set.add(db);
    renderSidebar();
    await loadCollsForDb(connId, db);
    renderSidebar();
  }
}

function handleConnClick(event, connId) {
  state.active.connId = connId;
  state.active.db = null;
  state.active.collection = null;
  state.active.tab = 'connect';
  renderSidebar();
  renderContent();
}

function handleDbClick(event, connId, db) {
  state.active.connId = connId;
  state.active.db = db;
  state.active.collection = null;
  state.active.tab = 'connect';
  renderSidebar();
  renderContent();
}

async function selectCollection(connId, db, coll) {
  state.active.connId = connId;
  state.active.db = db;
  state.active.collection = coll;
  state.active.tab = 'table';
  state.table.offset = 0;
  state.table.filter = '';
  renderSidebar();
  renderContent();
  await loadTableData();
}

// ---------------------------------------------------------------------------
// Lazy-load helpers
// ---------------------------------------------------------------------------
async function loadDbsForConn(connId) {
  const res = await pyapi('list_databases', connId);
  if (res.success) {
    state.loaded.dbs.set(connId, res.data || []);
  } else {
    state.loaded.dbs.set(connId, []);
    toast(`Failed to load databases: ${res.error}`, 'error');
  }
}

async function loadCollsForDb(connId, db) {
  const key = `${connId}/${db}`;
  const res = await pyapi('list_collections', connId, db);
  if (res.success) {
    state.loaded.colls.set(key, res.data || []);
  } else {
    state.loaded.colls.set(key, []);
    toast(`Failed to load collections: ${res.error}`, 'error');
  }
}

// ---------------------------------------------------------------------------
// Main content rendering
// ---------------------------------------------------------------------------
function renderContent() {
  const area = document.getElementById('content-area');
  if (!state.active.connId) {
    renderWelcome(area);
    return;
  }
  if (!state.active.collection) {
    renderConnectionOverview(area);
    return;
  }
  renderCollectionView(area);
}

// Welcome screen
async function renderWelcome(area) {
  area.innerHTML = `
    <div class="welcome-screen">
      <div class="welcome-title">DB Manager</div>
      <div class="welcome-sub">Connect to a database to get started.</div>
      <div id="detected-section" style="width:100%;margin-bottom:24px">
        <div class="loading-row" style="justify-content:flex-start;padding:0 0 12px">
          <span class="spinner spinner--sm"></span>
          <span style="font-size:12px;color:var(--text-muted)">Scanning for local databases…</span>
        </div>
      </div>
      <button class="btn btn-secondary" onclick="openNewConnectionModal()">+ New Connection</button>
    </div>
  `;

  const res = await pyapi('scan_local');
  const section = document.getElementById('detected-section');
  if (!section) return;

  if (!res.success || !res.data || res.data.length === 0) {
    section.innerHTML = `<div style="font-size:12px;color:var(--text-muted);padding:0 0 12px">No local databases detected.</div>`;
    return;
  }

  section.innerHTML = `
    <div class="detected-label">DETECTED</div>
    <div class="detected-grid">${
      res.data.map(db => `
        <div class="detected-card" onclick="prefillNewConnection('${escapeAttr(db.type)}', '${escapeAttr(db.uri)}', '${escapeAttr(db.name)}')">
          <div class="detected-card-title">${escapeHtml(db.name)}</div>
          <div class="detected-card-uri">${escapeHtml(db.uri)}</div>
          ${db.source === 'compass' ? '<div class="detected-card-note">Password not stored — enter it in the modal</div>' : ''}
        </div>
      `).join('')
    }</div>
  `;
}

// Connection overview (no collection selected)
function renderConnectionOverview(area) {
  const conn = state.connections.find(c => c.id === state.active.connId);
  if (!conn) { area.innerHTML = ''; return; }

  const dbs = state.loaded.dbs.get(state.active.connId);
  let dbHtml = '';
  if (!dbs) {
    dbHtml = `<div class="loading-row"><span class="spinner"></span> Loading databases…</div>`;
    loadDbsForConn(state.active.connId).then(() => {
      if (state.active.connId === conn.id && !state.active.collection) renderContent();
    });
  } else if (dbs.length === 0) {
    dbHtml = `<div class="empty-state"><div class="empty-state-sub">No databases available.</div></div>`;
  } else {
    dbHtml = `<div class="db-grid">${dbs.map(db => `
      <div class="db-card" onclick="handleDbClick(event, '${escapeAttr(conn.id)}', '${escapeAttr(db)}')">
        <div class="db-card-icon">&#128193;</div>
        <div class="db-card-name">${escapeHtml(db)}</div>
      </div>
    `).join('')}</div>`;
  }

  area.innerHTML = `
    <div class="overview-section">
      <h2>${escapeHtml(conn.name)}</h2>
      <p>${escapeHtml(conn.type)} &nbsp;&middot;&nbsp;
         <a href="#" onclick="openEditConnectionModal('${escapeAttr(conn.id)}'); return false;">Edit</a> &nbsp;&middot;&nbsp;
         <a href="#" style="color:var(--error)" onclick="deleteConnection('${escapeAttr(conn.id)}'); return false;">Delete</a>
      </p>
      ${dbHtml}
    </div>
  `;
}

// Collection view with tabs
function renderCollectionView(area) {
  area.innerHTML = `
    ${renderTabBar()}
    <div class="tab-content" id="tab-content-inner"></div>
  `;
  renderActiveTab();
}

// ---------------------------------------------------------------------------
// Tab bar
// ---------------------------------------------------------------------------
function renderTabBar() {
  const tabs = ['connect', 'visualize', 'table', 'query', 'backup'];
  const labels = { connect: 'Connect', visualize: 'Visualize', table: 'Table', query: 'Query', backup: 'Backup' };
  return `<div class="tab-bar">${
    tabs.map(t => `
      <button class="tab-btn${state.active.tab === t ? ' active' : ''}"
              onclick="switchTab('${t}')">${labels[t]}</button>
    `).join('')
  }</div>`;
}

function switchTab(tab) {
  state.active.tab = tab;
  const area = document.getElementById('content-area');
  if (area) {
    area.innerHTML = `
      ${renderTabBar()}
      <div class="tab-content" id="tab-content-inner"></div>
    `;
  }
  renderActiveTab();
  if (tab === 'table') loadTableData();
  if (tab === 'visualize') loadVisualizeData();
  if (tab === 'query') loadQueryHistory();
  if (tab === 'backup') loadBackupList();
}

function renderActiveTab() {
  const inner = document.getElementById('tab-content-inner');
  if (!inner) return;
  switch (state.active.tab) {
    case 'connect':   inner.innerHTML = renderConnectTab(); break;
    case 'visualize': inner.innerHTML = renderVisualizeTabSkeleton(); loadVisualizeData(); break;
    case 'table':     inner.innerHTML = renderTableTab(); bindTableEvents(); break;
    case 'query':     inner.innerHTML = renderQueryTab(); bindQueryEvents(); loadQueryHistory(); break;
    case 'backup':    inner.innerHTML = renderBackupTab(); bindBackupEvents(); loadBackupList(); break;
  }
}

// ---------------------------------------------------------------------------
// Connect Tab
// ---------------------------------------------------------------------------
function renderConnectTab() {
  const conn = state.connections.find(c => c.id === state.active.connId);
  if (!conn) return '<div class="empty-state">Connection not found.</div>';

  const colorDot = conn.color
    ? `<span class="connect-color-dot" style="background:${escapeAttr(conn.color)}"></span>`
    : '';
  const groupBadge = conn.group
    ? `<span class="connect-group-badge">${escapeHtml(conn.group)}</span>`
    : '';

  return `
    <div class="connect-tab">
      <div class="connect-header">
        <h2>${colorDot}${escapeHtml(conn.name)}</h2>
        <div style="display:flex;align-items:center;gap:8px">
          ${groupBadge}
          <span class="status-badge status-badge--connected" id="conn-status-badge">
            <span class="status-dot"></span> Connected
          </span>
        </div>
      </div>
      <div class="connect-meta">
        <div class="connect-meta-row">
          <span class="meta-label">Type</span>
          <span class="meta-value">${escapeHtml(conn.type)}</span>
        </div>
        <div class="connect-meta-row">
          <span class="meta-label">Database</span>
          <span class="meta-value">${escapeHtml(state.active.db || '—')}</span>
        </div>
        <div class="connect-meta-row">
          <span class="meta-label">Collection</span>
          <span class="meta-value">${escapeHtml(state.active.collection || '—')}</span>
        </div>
        ${conn.group ? `
        <div class="connect-meta-row">
          <span class="meta-label">Group</span>
          <span class="meta-value">${escapeHtml(conn.group)}</span>
        </div>` : ''}
      </div>
      <div class="connect-actions">
        <button class="btn btn-ghost" onclick="testConnById('${escapeAttr(conn.id)}')">Test Connection</button>
        <button class="btn btn-secondary" onclick="openEditConnectionModal('${escapeAttr(conn.id)}')">Edit</button>
        <button class="btn btn-ghost" onclick="duplicateConnection('${escapeAttr(conn.id)}')">Duplicate</button>
        <button class="btn btn-danger" onclick="deleteConnection('${escapeAttr(conn.id)}')">Delete</button>
      </div>
      <div id="conn-test-result" class="test-result-area" hidden style="margin-top:12px"></div>
      <div class="connect-import-export" style="margin-top:20px;display:flex;gap:8px">
        <button class="btn btn-secondary btn--sm" onclick="exportConnections()">Export All Connections…</button>
        <button class="btn btn-secondary btn--sm" onclick="importConnections()">Import Connections…</button>
      </div>
    </div>
  `;
}

async function testConnById(connId) {
  const res = await pyapi('test_connection_id', connId);
  const el = document.getElementById('conn-test-result');
  if (!el) return;
  el.removeAttribute('hidden');
  if (res.success && res.data.connected) {
    el.className = 'test-result-area test-result-area--success';
    el.textContent = `Connected successfully in ${res.data.latency_ms}ms`;
  } else {
    el.className = 'test-result-area test-result-area--error';
    el.textContent = `Failed: ${(res.data && res.data.error) || res.error}`;
  }
}

// ---------------------------------------------------------------------------
// Visualize Tab — full schema browser (Phase 4)
// ---------------------------------------------------------------------------
function renderVisualizeTabSkeleton() {
  return `
    <div class="visualize-tab">
      <div class="stats-row" id="stats-row">
        <div class="loading-row"><span class="spinner"></span> Loading…</div>
      </div>
      <div id="schema-section"></div>
      <div id="indexes-section"></div>
      <div id="chart-section"></div>
    </div>
  `;
}

async function loadVisualizeData() {
  if (state.active.tab !== 'visualize') return;

  const statsRow = document.getElementById('stats-row');
  const schemaSec = document.getElementById('schema-section');
  const indexesSec = document.getElementById('indexes-section');
  const chartSec = document.getElementById('chart-section');
  if (!statsRow) return;

  // Try get_full_schema first (Phase 4), fall back to get_stats
  const fullRes = await pyapi('get_full_schema',
    state.active.connId, state.active.db, state.active.collection);

  if (fullRes.success && fullRes.data && fullRes.data.columns) {
    renderFullSchema(fullRes.data, statsRow, schemaSec, indexesSec, chartSec);
    return;
  }

  // Fallback
  const res = await pyapi('get_stats', state.active.connId, state.active.db, state.active.collection);
  if (!statsRow) return;

  if (!res.success) {
    statsRow.innerHTML = `<div class="empty-state"><div class="empty-state-sub">${escapeHtml(res.error)}</div></div>`;
    return;
  }

  const { count, schema } = res.data;
  const conn = state.connections.find(c => c.id === state.active.connId);
  const isMongo = conn && (conn.type === 'mongodb' || conn.type === 'mongo');

  // Stats cards
  statsRow.innerHTML = `
    <div class="stat-card">
      <div class="stat-card-label">${isMongo ? 'Documents' : 'Rows'}</div>
      <div class="stat-card-value">${count.toLocaleString()}</div>
    </div>
    <div class="stat-card">
      <div class="stat-card-label">Fields</div>
      <div class="stat-card-value">${schema.length}</div>
    </div>
  `;

  if (indexesSec) indexesSec.innerHTML = '';

  if (schema.length === 0) {
    schemaSec.innerHTML = '';
    chartSec.innerHTML = '';
    return;
  }

  schemaSec.innerHTML = `
    <div class="section-title" style="margin-bottom:10px">Schema</div>
    <div class="schema-table-wrapper" style="margin-bottom:20px">
      <table class="schema-table">
        <thead><tr><th>Field</th><th>Type</th></tr></thead>
        <tbody>${schema.map(f => `
          <tr>
            <td class="mono">${escapeHtml(f.field || f.Field || '')}</td>
            <td><span class="type-badge">${escapeHtml(f.type || f.Type || '')}</span></td>
          </tr>
        `).join('')}</tbody>
      </table>
    </div>
  `;

  // Type distribution chart
  const typeCounts = {};
  schema.forEach(f => {
    const t = (f.type || f.Type || 'unknown').split('(')[0].toLowerCase();
    typeCounts[t] = (typeCounts[t] || 0) + 1;
  });
  const max = Math.max(...Object.values(typeCounts));
  const bars = Object.entries(typeCounts)
    .sort((a, b) => b[1] - a[1])
    .map(([type, cnt]) => `
      <div class="bar-row">
        <span class="bar-label">${escapeHtml(type)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.round((cnt / max) * 100)}%"></div></div>
        <span class="bar-count">${cnt}</span>
      </div>
    `).join('');

  chartSec.innerHTML = `
    <div class="section-title" style="margin-bottom:10px">Field Type Distribution</div>
    <div class="chart-section"><div class="bar-chart">${bars}</div></div>
  `;
}

function renderFullSchema(data, statsRow, schemaSec, indexesSec, chartSec) {
  const { columns, indexes, row_count } = data;
  const conn = state.connections.find(c => c.id === state.active.connId);
  const isMongo = conn && (conn.type === 'mongodb' || conn.type === 'mongo');

  statsRow.innerHTML = `
    <div class="stat-card">
      <div class="stat-card-label">${isMongo ? 'Documents' : 'Rows'}</div>
      <div class="stat-card-value">${(row_count || 0).toLocaleString()}</div>
    </div>
    <div class="stat-card">
      <div class="stat-card-label">Fields</div>
      <div class="stat-card-value">${columns.length}</div>
    </div>
    <div class="stat-card">
      <div class="stat-card-label">Indexes</div>
      <div class="stat-card-value">${(indexes || []).length}</div>
    </div>
  `;

  if (columns.length === 0) {
    schemaSec.innerHTML = '';
    if (indexesSec) indexesSec.innerHTML = '';
    if (chartSec) chartSec.innerHTML = '';
    return;
  }

  const colRows = columns.map(col => {
    const pkBadge = col.primary_key ? `<span class="key-badge key-badge--pk">PK</span>` : '';
    const fkBadge = col.foreign_key ? `<span class="key-badge key-badge--fk">FK</span>` : '';
    const coverageBar = isMongo && col.coverage !== undefined
      ? `<div class="coverage-bar-track"><div class="coverage-bar-fill" style="width:${col.coverage}%"></div></div> <span style="font-size:10px;color:var(--text-muted)">${col.coverage}%</span>`
      : '';
    const nullable = col.nullable !== undefined ? (col.nullable ? 'YES' : 'NO') : '—';

    return `<tr>
      <td class="mono">${escapeHtml(col.name)}${pkBadge}${fkBadge}</td>
      <td><span class="type-badge">${escapeHtml(col.type || '')}</span></td>
      <td style="color:var(--text-muted)">${nullable}</td>
      <td>${escapeHtml(col.default !== null && col.default !== undefined ? String(col.default) : '—')}</td>
      ${isMongo ? `<td>${coverageBar}</td>` : ''}
    </tr>`;
  }).join('');

  const coverageHeader = isMongo ? '<th>Coverage</th>' : '';

  schemaSec.innerHTML = `
    <div class="section-title" style="margin-bottom:10px">Schema</div>
    <div class="schema-table-wrapper" style="margin-bottom:20px">
      <table class="schema-table">
        <thead><tr><th>Field</th><th>Type</th><th>Nullable</th><th>Default</th>${coverageHeader}</tr></thead>
        <tbody>${colRows}</tbody>
      </table>
    </div>
  `;

  // Indexes
  if (indexes && indexes.length > 0 && indexesSec) {
    const idxRows = indexes.map(idx => `
      <div class="index-item">
        <span class="index-name">${escapeHtml(idx.name || '')}</span>
        <span class="index-cols">${escapeHtml((idx.columns || []).join(', '))}</span>
        ${idx.unique ? '<span class="index-unique">UNIQUE</span>' : ''}
      </div>
    `).join('');
    indexesSec.innerHTML = `
      <div class="section-title" style="margin-bottom:10px">Indexes</div>
      <div class="index-list schema-table-wrapper" style="margin-bottom:20px">${idxRows}</div>
    `;
  } else if (indexesSec) {
    indexesSec.innerHTML = '';
  }

  if (chartSec) chartSec.innerHTML = '';
}

// ---------------------------------------------------------------------------
// Table Tab
// ---------------------------------------------------------------------------
function renderTableTab() {
  const conn = state.connections.find(c => c.id === state.active.connId);
  const isMongo = conn && (conn.type === 'mongodb' || conn.type === 'mongo');
  const filterPlaceholder = isMongo ? '{"field": "value"}  — MongoDB filter JSON' : 'field = value  — SQL WHERE clause';

  return `
    <div class="table-toolbar">
      <input type="text" class="filter-input" id="table-filter-input"
             placeholder="${escapeAttr(filterPlaceholder)}"
             value="${escapeAttr(state.table.filter)}" />
      <select class="page-size-select" id="page-size-select">
        ${[10, 25, 50, 100].map(n => `<option value="${n}"${n === state.table.limit ? ' selected' : ''}>${n} rows</option>`).join('')}
      </select>
      <button class="btn btn-primary" id="table-apply-btn">Apply</button>
    </div>
    <div class="table-wrapper" id="table-wrapper">
      <div class="loading-row"><span class="spinner"></span> Loading data…</div>
    </div>
    <div class="pagination" id="table-pagination"></div>
  `;
}

function bindTableEvents() {
  const applyBtn = document.getElementById('table-apply-btn');
  if (applyBtn) {
    applyBtn.addEventListener('click', () => {
      state.table.filter = document.getElementById('table-filter-input')?.value || '';
      state.table.limit = parseInt(document.getElementById('page-size-select')?.value || '50', 10);
      state.table.offset = 0;
      loadTableData();
    });
  }

  const filterInput = document.getElementById('table-filter-input');
  if (filterInput) {
    filterInput.addEventListener('keydown', e => {
      if (e.key === 'Enter') applyBtn && applyBtn.click();
    });
  }
}

async function loadTableData() {
  const wrapper = document.getElementById('table-wrapper');
  const pagination = document.getElementById('table-pagination');
  if (!wrapper) return;

  wrapper.innerHTML = `<div class="loading-row"><span class="spinner"></span> Loading…</div>`;
  if (pagination) pagination.innerHTML = '';

  const res = await pyapi(
    'get_documents',
    state.active.connId,
    state.active.db,
    state.active.collection,
    state.table.limit,
    state.table.offset,
    state.table.filter,
  );

  if (!wrapper) return;

  if (!res.success) {
    wrapper.innerHTML = `<div class="empty-state">
      <div class="empty-state-title">Error loading data</div>
      <div class="empty-state-sub">${escapeHtml(res.error)}</div>
    </div>`;
    return;
  }

  state.table.docs = res.data.documents || [];
  state.table.total = res.data.total || 0;

  if (state.table.docs.length === 0) {
    wrapper.innerHTML = `<div class="empty-state">
      <div class="empty-state-icon">&#128203;</div>
      <div class="empty-state-title">No documents</div>
      <div class="empty-state-sub">This collection is empty or the filter matched nothing.</div>
    </div>`;
    return;
  }

  const allKeys = [...new Set(state.table.docs.flatMap(d => Object.keys(d)))];
  const headerCells = allKeys.map(k => `<th>${escapeHtml(k)}</th>`).join('');
  const rows = state.table.docs.map(doc => {
    const cells = allKeys.map(k => `<td title="${escapeAttr(formatCellTitle(doc[k]))}">${formatCell(doc[k])}</td>`).join('');
    return `<tr>${cells}</tr>`;
  }).join('');

  wrapper.innerHTML = `
    <table class="data-table">
      <thead><tr>${headerCells}</tr></thead>
      <tbody>${rows}</tbody>
    </table>
  `;

  if (pagination) {
    const totalPages = Math.ceil(state.table.total / state.table.limit) || 1;
    const currentPage = Math.floor(state.table.offset / state.table.limit) + 1;
    pagination.innerHTML = `
      <button class="btn btn-ghost" id="page-prev-btn" ${currentPage <= 1 ? 'disabled' : ''}>Prev</button>
      <span>Page ${currentPage} of ${totalPages} &nbsp;(${state.table.total.toLocaleString()} total)</span>
      <button class="btn btn-ghost" id="page-next-btn" ${currentPage >= totalPages ? 'disabled' : ''}>Next</button>
    `;

    document.getElementById('page-prev-btn')?.addEventListener('click', () => {
      state.table.offset = Math.max(0, state.table.offset - state.table.limit);
      loadTableData();
    });
    document.getElementById('page-next-btn')?.addEventListener('click', () => {
      state.table.offset = state.table.offset + state.table.limit;
      loadTableData();
    });
  }
}

// ---------------------------------------------------------------------------
// Query Tab — Phase 2
// ---------------------------------------------------------------------------
function renderQueryTab() {
  const hasAI = state.aiConfig && (state.aiConfig.has_key || state.aiConfig.endpoint);

  const aiWarning = hasAI ? '' : `
    <div class="query-ai-notice">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>
      AI not configured.
      <a onclick="openSettingsModal(); return false;" href="#" style="text-decoration:underline;cursor:pointer">Configure in Settings</a>
      to enable natural language queries.
    </div>
  `;

  return `
    <div class="query-tab">
      <div class="nl-bar">
        <textarea class="nl-input" id="nl-input" rows="2"
               placeholder="Ask in plain English — e.g. find users created last week"
               ${hasAI ? '' : 'disabled'}></textarea>
        <button class="btn btn-primary" id="nl-generate-btn" ${hasAI ? '' : 'disabled'}>Generate</button>
      </div>
      ${aiWarning}
      <div id="query-generated-section" style="margin-bottom:16px">
        <div style="font-size:11px;font-weight:500;color:var(--text-muted);text-transform:uppercase;letter-spacing:0.06em;margin-bottom:6px">Generated Query</div>
        <textarea class="query-editor" id="query-editor" rows="4" spellcheck="false" placeholder="Query will appear here — you can edit it before running"></textarea>
        <div style="display:flex;align-items:center;gap:8px">
          <button class="btn btn-primary" id="run-raw-btn">Run Query</button>
          <span id="query-exec-time" style="font-size:11px;color:var(--text-muted)"></span>
        </div>
      </div>
      <div id="query-results" class="query-results"></div>
      <div class="query-history" id="query-history-section">
        <div class="query-history-header" onclick="toggleQueryHistory()">
          <div class="section-title" style="margin-bottom:0">Recent Queries</div>
          <span class="query-history-toggle" id="history-toggle">▸ Show</span>
        </div>
        <div id="query-history-list" hidden></div>
      </div>
    </div>
  `;
}

function bindQueryEvents() {
  document.getElementById('nl-generate-btn')?.addEventListener('click', runNLQuery);
  document.getElementById('run-raw-btn')?.addEventListener('click', runRawQuery);

  document.getElementById('nl-input')?.addEventListener('keydown', e => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
      e.preventDefault();
      runNLQuery();
    }
  });
}

async function runNLQuery() {
  const prompt = document.getElementById('nl-input')?.value?.trim();
  if (!prompt) return;

  const btn = document.getElementById('nl-generate-btn');
  if (btn) { btn.disabled = true; btn.textContent = 'Generating…'; }

  const res = await pyapi('nl_to_query',
    state.active.connId, state.active.db, state.active.collection, prompt);

  if (btn) { btn.disabled = false; btn.textContent = 'Generate'; }

  if (!res.success) {
    toast(`AI error: ${res.error}`, 'error');
    return;
  }

  const editor = document.getElementById('query-editor');
  if (editor) editor.value = res.data.query || '';

  if (res.data.explanation) {
    const execTime = document.getElementById('query-exec-time');
    if (execTime) execTime.textContent = res.data.explanation;
  }

  // Auto-run the generated query
  await runRawQuery();

  // Save to history
  const entry = {
    prompt,
    query: res.data.query,
    timestamp: new Date().toISOString(),
    db: state.active.db,
    collection: state.active.collection,
  };
  await pyapi('save_query_history', state.active.connId, entry);
  await loadQueryHistory();
}

async function runRawQuery() {
  const query = document.getElementById('query-editor')?.value?.trim();
  if (!query) return;

  const btn = document.getElementById('run-raw-btn');
  if (btn) { btn.disabled = true; btn.textContent = 'Running…'; }

  const t0 = Date.now();
  const res = await pyapi('execute_raw_query',
    state.active.connId, state.active.db, state.active.collection, query);
  const elapsed = Date.now() - t0;

  if (btn) { btn.disabled = false; btn.textContent = 'Run Query'; }

  const timeEl = document.getElementById('query-exec-time');
  if (timeEl) timeEl.textContent = `${elapsed}ms`;

  renderQueryResults(res);
}

function renderQueryResults(res) {
  const el = document.getElementById('query-results');
  if (!el) return;

  if (!res.success) {
    el.innerHTML = `<div class="test-result-area test-result-area--error" style="margin-top:8px">${escapeHtml(res.error)}</div>`;
    return;
  }

  const docs = (res.data && res.data.results) || (res.data && res.data.documents) || [];
  if (docs.length === 0) {
    el.innerHTML = `<div class="empty-state" style="margin-top:8px;padding:24px"><div class="empty-state-sub">No results.</div></div>`;
    return;
  }

  const keys = [...new Set(docs.flatMap(d => Object.keys(d)))];
  el.innerHTML = `
    <div style="font-size:11px;color:var(--text-muted);margin-bottom:6px">${docs.length} row${docs.length !== 1 ? 's' : ''}</div>
    <div class="table-wrapper">
      <table class="data-table">
        <thead><tr>${keys.map(k => `<th>${escapeHtml(k)}</th>`).join('')}</tr></thead>
        <tbody>${docs.map(doc => `<tr>${keys.map(k => `<td title="${escapeAttr(formatCellTitle(doc[k]))}">${formatCell(doc[k])}</td>`).join('')}</tr>`).join('')}</tbody>
      </table>
    </div>
  `;
}

async function loadQueryHistory() {
  const res = await pyapi('get_query_history', state.active.connId);
  if (res.success) {
    state.query.history = res.data || [];
    renderQueryHistoryList();
  }
}

function toggleQueryHistory() {
  state.query.historyVisible = !state.query.historyVisible;
  const list = document.getElementById('query-history-list');
  const toggle = document.getElementById('history-toggle');
  if (list) {
    if (state.query.historyVisible) {
      list.removeAttribute('hidden');
    } else {
      list.setAttribute('hidden', '');
    }
  }
  if (toggle) toggle.textContent = state.query.historyVisible ? '▾ Hide' : '▸ Show';
  if (state.query.historyVisible) renderQueryHistoryList();
}

function renderQueryHistoryList() {
  const list = document.getElementById('query-history-list');
  if (!list) return;

  const items = state.query.history.slice(0, 10);
  if (items.length === 0) {
    list.innerHTML = `<div style="padding:12px;font-size:12px;color:var(--text-muted)">No queries yet.</div>`;
    return;
  }

  list.innerHTML = `<div class="query-history-list">${items.map((item, i) => `
    <div class="history-item" data-history-idx="${i}">
      <span class="history-prompt">${escapeHtml(item.prompt || item.query || '')}</span>
      <span class="history-db">${escapeHtml(item.collection || '')}</span>
      <span class="history-time">${formatRelativeTime(item.timestamp)}</span>
    </div>
  `).join('')}</div>`;

  // Bind via event delegation — safe, no inline data
  list.querySelectorAll('.history-item[data-history-idx]').forEach(el => {
    el.addEventListener('click', () => {
      const idx = parseInt(el.dataset.historyIdx, 10);
      const q = (items[idx] || {}).query || '';
      const editor = document.getElementById('query-editor');
      if (editor) editor.value = q;
    });
  });
}

function formatRelativeTime(isoStr) {
  if (!isoStr) return '';
  try {
    const diff = Date.now() - new Date(isoStr).getTime();
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return 'just now';
    if (mins < 60) return `${mins}m ago`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours}h ago`;
    return `${Math.floor(hours / 24)}d ago`;
  } catch {
    return '';
  }
}

// ---------------------------------------------------------------------------
// Backup Tab — Phase 3
// ---------------------------------------------------------------------------
function renderBackupTab() {
  return `
    <div class="backup-tab">
      <div class="backup-columns">
        <div class="backup-section">
          <div class="backup-section-title">Export</div>
          <div class="form-group">
            <label class="form-label" for="export-format">Format</label>
            <select id="export-format" class="form-select" style="width:auto;min-width:120px">
              <option value="json">JSON</option>
              <option value="csv">CSV</option>
              <option value="excel">Excel</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label" for="export-filter">Filter (optional)</label>
            <input type="text" id="export-filter" class="form-input"
                   placeholder='{"status": "active"} or WHERE clause' />
          </div>
          <button class="btn btn-secondary" id="export-btn">Export Collection</button>
          <div id="export-result" style="margin-top:10px"></div>
        </div>

        <div class="backup-section">
          <div class="backup-section-title">Backup</div>
          <div class="backup-meta" id="last-backup-meta">Last backup: checking…</div>
          <button class="btn btn-secondary" id="backup-btn">Create Backup</button>
          <div id="backup-progress" style="margin-top:10px"></div>
          <div class="backup-list" id="backup-list-container">
            <div class="backup-list-title">Previous Backups</div>
            <div id="backup-list-items"><div style="font-size:12px;color:var(--text-muted);padding:6px 0">Loading…</div></div>
          </div>
        </div>
      </div>
    </div>
  `;
}

function bindBackupEvents() {
  document.getElementById('export-btn')?.addEventListener('click', doExport);
  document.getElementById('backup-btn')?.addEventListener('click', doBackup);
}

async function doExport() {
  const format = document.getElementById('export-format')?.value || 'json';
  const filter = document.getElementById('export-filter')?.value || '';
  const btn = document.getElementById('export-btn');
  const resultEl = document.getElementById('export-result');

  if (btn) { btn.disabled = true; btn.textContent = 'Exporting…'; }
  if (resultEl) resultEl.innerHTML = `<div class="loading-row" style="padding:8px 0;justify-content:flex-start"><span class="spinner spinner--sm"></span> Exporting…</div>`;

  // Get save path
  const ext = format === 'excel' ? 'xlsx' : format;
  const filename = `${state.active.collection || 'export'}_${new Date().toISOString().slice(0,10)}.${ext}`;
  const pathRes = await pyapi('choose_export_path', filename);
  const destPath = pathRes.success && pathRes.data ? pathRes.data : '';

  if (!destPath) {
    if (btn) { btn.disabled = false; btn.textContent = 'Export Collection'; }
    if (resultEl) resultEl.innerHTML = '';
    return;
  }

  const res = await pyapi('export_data',
    state.active.connId, state.active.db, state.active.collection,
    format, destPath, filter);

  if (btn) { btn.disabled = false; btn.textContent = 'Export Collection'; }

  if (res.success) {
    if (resultEl) resultEl.innerHTML = `<div class="test-result-area test-result-area--success">Exported ${(res.data.rows_exported || 0).toLocaleString()} rows to ${escapeHtml(res.data.path || destPath)}</div>`;
    toast(`Exported to ${res.data.path || destPath}`, 'success');
  } else {
    if (resultEl) resultEl.innerHTML = `<div class="test-result-area test-result-area--error">${escapeHtml(res.error)}</div>`;
    toast(`Export failed: ${res.error}`, 'error');
  }
}

async function doBackup() {
  const btn = document.getElementById('backup-btn');
  const progressEl = document.getElementById('backup-progress');

  if (btn) { btn.disabled = true; btn.textContent = 'Backing up…'; }
  if (progressEl) progressEl.innerHTML = `<div class="loading-row" style="padding:8px 0;justify-content:flex-start"><span class="spinner spinner--sm"></span> Running backup…</div>`;

  const res = await pyapi('backup_database',
    state.active.connId, state.active.db, '');

  if (btn) { btn.disabled = false; btn.textContent = 'Create Backup'; }

  if (res.success) {
    const sizeStr = res.data.size_bytes ? ` (${formatBytes(res.data.size_bytes)})` : '';
    if (progressEl) progressEl.innerHTML = `<div class="test-result-area test-result-area--success">Backup created${sizeStr}</div>`;
    toast('Backup created successfully.', 'success');
    await loadBackupList();
  } else {
    if (progressEl) progressEl.innerHTML = `<div class="test-result-area test-result-area--error">${escapeHtml(res.error)}</div>`;
    toast(`Backup failed: ${res.error}`, 'error');
  }
}

async function loadBackupList() {
  const res = await pyapi('list_backups', state.active.connId);
  const itemsEl = document.getElementById('backup-list-items');
  const metaEl = document.getElementById('last-backup-meta');

  if (!itemsEl) return;

  if (!res.success || !res.data || res.data.length === 0) {
    itemsEl.innerHTML = `<div style="font-size:12px;color:var(--text-muted);padding:6px 0">No backups yet.</div>`;
    if (metaEl) metaEl.textContent = 'Last backup: never';
    return;
  }

  const backups = res.data;
  if (metaEl && backups[0]) {
    const lastDate = backups[0].created_at
      ? new Date(backups[0].created_at).toLocaleDateString()
      : 'unknown';
    metaEl.textContent = `Last backup: ${lastDate}`;
  }

  itemsEl.innerHTML = backups.map(b => `
    <div class="backup-item">
      <span class="backup-item-name">${escapeHtml(b.filename || b.path || '')}</span>
      <span class="backup-item-size">${b.size_bytes ? formatBytes(b.size_bytes) : ''}</span>
      <button class="btn btn-ghost" style="padding:3px 8px;font-size:11px"
              onclick="doRestore('${escapeAttr(b.path || '')}')">Restore</button>
    </div>
  `).join('');
}

async function doRestore(backupPath) {
  showConfirm(
    `Restore from this backup? This will overwrite the current database data.`,
    async () => {
      const res = await pyapi('restore_backup', state.active.connId, backupPath);
      if (res.success) {
        toast('Restore completed successfully.', 'success');
      } else {
        toast(`Restore failed: ${res.error}`, 'error');
      }
    }
  );
}

function formatBytes(bytes) {
  if (!bytes || bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${sizes[i]}`;
}

// ---------------------------------------------------------------------------
// Auto-name / auto-color helpers for new connection modal
// ---------------------------------------------------------------------------
const DB_TYPE_COLORS = {
  mongodb: '#22c55e',    // green
  mongo: '#22c55e',
  postgresql: '#3b82f6', // blue
  postgres: '#3b82f6',
  mysql: '#f97316',      // orange
  mariadb: '#f97316',
  redis: '#ef4444',      // red
  mssql: '#a855f7',      // purple
  sqlserver: '#a855f7',
  sqlite: '',            // no color
};

function autoAssignColor(dbType) {
  // Only auto-assign if user hasn't manually picked a color
  const current = getSelectedSwatch('conn-color-swatches');
  if (current !== '' && current !== undefined) return; // user already picked
  const color = DB_TYPE_COLORS[dbType] || '';
  selectColorSwatch('conn-color-swatches', color);
}

function autoGenerateName() {
  const nameEl = document.getElementById('conn-name-input');
  if (!nameEl) return;
  // Only auto-fill if the field is empty or was previously auto-filled
  const uri = (document.getElementById('conn-uri-input').value || '').trim();
  const dbType = document.getElementById('conn-type-select').value;
  if (!uri) {
    if (nameEl.dataset.autoFilled === 'true') nameEl.value = '';
    return;
  }
  let host = '';
  try {
    // Parse host from a URI like mongodb://host:port/db or mongodb://user@host:port/db
    const match = uri.match(/^[a-z+]+:\/\/(?:[^@]+@)?([^/:?#]+)/i);
    if (match) host = match[1];
  } catch (_) {}
  const label = (ALL_DB_OPTIONS.find(d => d.id === dbType) || {}).name || dbType;
  const name = host ? `${label} @ ${host}` : label;
  // Only set if empty or previously auto-filled
  if (!nameEl.value || nameEl.dataset.autoFilled === 'true') {
    nameEl.value = name;
    nameEl.dataset.autoFilled = 'true';
  }
}

// ---------------------------------------------------------------------------
// New Connection Modal
// ---------------------------------------------------------------------------
function openNewConnectionModal() {
  const sel = document.getElementById('conn-type-select');
  const CATEGORY_LABELS = {
    nosql: 'NoSQL', relational_major: 'Relational', relational_cloud: 'Cloud',
    relational_other: 'Other SQL', analytical: 'Analytical',
    timeseries: 'Time Series', embedded: 'Embedded',
  };
  sel.innerHTML = Object.entries(DB_CATALOGUE).map(([cat, dbs]) =>
    `<optgroup label="${CATEGORY_LABELS[cat] || cat}">` +
    dbs.map(db => `<option value="${escapeAttr(db.id)}">${escapeHtml(db.icon || '')} ${escapeHtml(db.name)}</option>`).join('') +
    `</optgroup>`
  ).join('');

  document.getElementById('conn-uri-input').placeholder = URI_PLACEHOLDERS.mongodb || '';
  document.getElementById('conn-uri-input').value = '';
  const nameInput = document.getElementById('conn-name-input');
  nameInput.value = '';
  nameInput.dataset.autoFilled = 'true';
  document.getElementById('conn-group-input').value = '';
  selectColorSwatch('conn-color-swatches', '');
  resetSshSection('new');

  const result = document.getElementById('test-result-area');
  result.setAttribute('hidden', '');
  result.textContent = '';

  openModal('new-conn-modal');
}

async function testNewConnection() {
  const dbType = document.getElementById('conn-type-select').value;
  const uri    = document.getElementById('conn-uri-input').value.trim();
  const btn    = document.getElementById('test-conn-btn');
  const result = document.getElementById('test-result-area');

  if (!uri) { toast('Enter a URI first.', 'error'); return; }

  btn.disabled = true;
  btn.textContent = 'Testing…';
  result.removeAttribute('hidden');
  result.className = 'test-result-area';
  result.textContent = 'Connecting…';

  const res = await pyapi('test_connection_uri', dbType, uri);
  btn.disabled = false;
  btn.textContent = 'Test';

  if (res.success && res.data.connected) {
    result.className = 'test-result-area test-result-area--success';
    result.textContent = `Connected in ${res.data.latency_ms}ms`;
  } else {
    result.className = 'test-result-area test-result-area--error';
    result.textContent = `Failed: ${(res.data && res.data.error) || res.error || 'Unknown error'}`;
  }
}

async function saveNewConnection() {
  const dbType  = document.getElementById('conn-type-select').value;
  const uri     = document.getElementById('conn-uri-input').value.trim();
  const name    = document.getElementById('conn-name-input').value.trim() || `${dbType} connection`;
  const color   = getSelectedSwatch('conn-color-swatches');
  const group   = document.getElementById('conn-group-input').value.trim();
  const ssh     = getSshConfig('new');
  const btn     = document.getElementById('save-conn-btn');

  if (!uri) { toast('Enter a URI first.', 'error'); return; }

  btn.disabled = true;
  btn.textContent = 'Saving…';

  const res = await pyapi('add_connection', name, dbType, uri, color, group, ssh);
  btn.disabled = false;
  btn.textContent = 'Save & Connect';

  if (res.success) {
    closeModal('new-conn-modal');
    toast(`Connection "${name}" saved.`, 'success');
    await loadConnections();
    renderSidebar();
    updateConnectionsLabel();
    state.active.connId = res.data.id;
    state.active.db = null;
    state.active.collection = null;
    state.active.tab = 'connect';
    renderContent();
  } else {
    toast(`Failed: ${res.error}`, 'error');
  }
}

function prefillNewConnection(dbType, uri, name) {
  openNewConnectionModal();
  const sel = document.getElementById('conn-type-select');
  if (sel) sel.value = dbType;
  const uriEl = document.getElementById('conn-uri-input');
  if (uriEl) uriEl.value = uri;
  const nameEl = document.getElementById('conn-name-input');
  if (nameEl) nameEl.value = name;
}

// ---------------------------------------------------------------------------
// Edit Connection Modal
// ---------------------------------------------------------------------------
async function openEditConnectionModal(connId) {
  const res = await pyapi('get_connection_detail', connId);
  if (!res.success) { toast(`Cannot load connection: ${res.error}`, 'error'); return; }

  const { id, name, uri, color, group, ssh } = res.data;
  document.getElementById('edit-conn-id').value = id;
  document.getElementById('edit-conn-name').value = name;
  document.getElementById('edit-conn-uri').value = uri;
  document.getElementById('edit-conn-group').value = group || '';
  selectColorSwatch('edit-color-swatches', color || '');

  // Populate SSH fields
  if (ssh && ssh.enabled) {
    const section = document.getElementById('edit-ssh-section');
    const toggle = section && section.previousElementSibling;
    if (section) section.removeAttribute('hidden');
    if (toggle) toggle.classList.add('open');
    document.getElementById('edit-ssh-enabled').checked = !!ssh.enabled;
    document.getElementById('edit-ssh-host').value = ssh.host || '';
    document.getElementById('edit-ssh-port').value = ssh.port || 22;
    document.getElementById('edit-ssh-user').value = ssh.user || '';
    document.getElementById('edit-ssh-key').value = ssh.key_path || '';
    document.getElementById('edit-ssh-pass').value = ssh.password === '__stored__' ? '' : (ssh.password || '');
  } else {
    resetSshSection('edit');
  }

  const result = document.getElementById('edit-test-result-area');
  result.setAttribute('hidden', '');

  openModal('edit-conn-modal');
}

async function testEditConnection() {
  const connId = document.getElementById('edit-conn-id').value;
  const uri    = document.getElementById('edit-conn-uri').value.trim();
  const btn    = document.getElementById('edit-test-btn');
  const result = document.getElementById('edit-test-result-area');

  const conn = state.connections.find(c => c.id === connId);
  const dbType = conn ? conn.type : 'postgresql';

  btn.disabled = true;
  btn.textContent = 'Testing…';
  result.removeAttribute('hidden');
  result.className = 'test-result-area';
  result.textContent = 'Connecting…';

  const res = await pyapi('test_connection_uri', dbType, uri);
  btn.disabled = false;
  btn.textContent = 'Test';

  if (res.success && res.data.connected) {
    result.className = 'test-result-area test-result-area--success';
    result.textContent = `Connected in ${res.data.latency_ms}ms`;
  } else {
    result.className = 'test-result-area test-result-area--error';
    result.textContent = `Failed: ${(res.data && res.data.error) || res.error}`;
  }
}

async function saveEditConnection() {
  const connId = document.getElementById('edit-conn-id').value;
  const name   = document.getElementById('edit-conn-name').value.trim();
  const uri    = document.getElementById('edit-conn-uri').value.trim();
  const color  = getSelectedSwatch('edit-color-swatches');
  const group  = document.getElementById('edit-conn-group').value.trim();
  const ssh    = getSshConfig('edit');
  const btn    = document.getElementById('edit-save-btn');

  btn.disabled = true;
  btn.textContent = 'Saving…';

  const res = await pyapi('update_connection', connId, name, uri, color, group, ssh);
  btn.disabled = false;
  btn.textContent = 'Save';

  if (res.success) {
    closeModal('edit-conn-modal');
    toast('Connection updated.', 'success');
    const idx = state.connections.findIndex(c => c.id === connId);
    if (idx !== -1) state.connections[idx] = res.data;
    state.loaded.dbs.delete(connId);
    renderSidebar();
    renderContent();
  } else {
    toast(`Failed: ${res.error}`, 'error');
  }
}

// ---------------------------------------------------------------------------
// Delete Connection
// ---------------------------------------------------------------------------
function deleteConnection(connId) {
  const conn = state.connections.find(c => c.id === connId);
  showConfirm(
    `Delete connection "${conn ? conn.name : connId}"? This cannot be undone.`,
    async () => {
      const res = await pyapi('delete_connection', connId);
      if (res.success) {
        toast('Connection deleted.', 'success');
        state.connections = state.connections.filter(c => c.id !== connId);
        if (state.active.connId === connId) {
          state.active.connId = null;
          state.active.db = null;
          state.active.collection = null;
        }
        state.loaded.dbs.delete(connId);
        state.expanded.conns.delete(connId);
        updateConnectionsLabel();
        renderSidebar();
        renderContent();
      } else {
        toast(`Failed to delete: ${res.error}`, 'error');
      }
    }
  );
}

// ---------------------------------------------------------------------------
// Color swatch helpers
// ---------------------------------------------------------------------------
function selectColorSwatch(containerId, color) {
  const container = document.getElementById(containerId);
  if (!container) return;
  container.querySelectorAll('.color-swatch').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.color === color);
  });
}

function getSelectedSwatch(containerId) {
  const container = document.getElementById(containerId);
  if (!container) return '';
  const active = container.querySelector('.color-swatch.active');
  return active ? (active.dataset.color || '') : '';
}

// ---------------------------------------------------------------------------
// SSH section helpers
// ---------------------------------------------------------------------------
function toggleSshSection(sectionId, toggleBtn) {
  const section = document.getElementById(sectionId);
  if (!section) return;
  const hidden = section.hasAttribute('hidden');
  if (hidden) {
    section.removeAttribute('hidden');
    toggleBtn.classList.add('open');
  } else {
    section.setAttribute('hidden', '');
    toggleBtn.classList.remove('open');
  }
}

function resetSshSection(prefix) {
  const section = document.getElementById(`${prefix}-ssh-section`);
  if (section) section.setAttribute('hidden', '');
  const toggle = section && section.previousElementSibling;
  if (toggle) toggle.classList.remove('open');
  const enabled = document.getElementById(`${prefix}-ssh-enabled`);
  if (enabled) enabled.checked = false;
  ['host', 'port', 'user', 'key', 'pass'].forEach(f => {
    const el = document.getElementById(`${prefix}-ssh-${f}`);
    if (el) el.value = f === 'port' ? '22' : '';
  });
}

function getSshConfig(prefix) {
  const enabled = document.getElementById(`${prefix}-ssh-enabled`);
  if (!enabled || !enabled.checked) return null;
  return {
    enabled: true,
    host:     (document.getElementById(`${prefix}-ssh-host`) || {}).value || '',
    port:     parseInt((document.getElementById(`${prefix}-ssh-port`) || {}).value || '22', 10),
    user:     (document.getElementById(`${prefix}-ssh-user`) || {}).value || '',
    key_path: (document.getElementById(`${prefix}-ssh-key`) || {}).value || '',
    password: (document.getElementById(`${prefix}-ssh-pass`) || {}).value || '',
  };
}

// ---------------------------------------------------------------------------
// Duplicate connection
// ---------------------------------------------------------------------------
async function duplicateConnection(connId) {
  const res = await pyapi('get_connection_detail', connId);
  if (!res.success) { toast('Cannot load connection details.', 'error'); return; }
  const { name, type, uri, color, group, ssh } = res.data;
  openNewConnectionModal();
  document.getElementById('conn-name-input').value = `${name} (copy)`;
  document.getElementById('conn-uri-input').value = uri;
  document.getElementById('conn-group-input').value = group || '';
  const typeEl = document.getElementById('conn-type-select');
  if (typeEl) typeEl.value = type;
  selectColorSwatch('conn-color-swatches', color || '');
  if (ssh && ssh.enabled) {
    const section = document.getElementById('new-ssh-section');
    const toggle = section && section.previousElementSibling;
    if (section) section.removeAttribute('hidden');
    if (toggle) toggle.classList.add('open');
    document.getElementById('conn-ssh-enabled').checked = true;
    document.getElementById('conn-ssh-host').value = ssh.host || '';
    document.getElementById('conn-ssh-port').value = ssh.port || 22;
    document.getElementById('conn-ssh-user').value = ssh.user || '';
    document.getElementById('conn-ssh-key').value = ssh.key_path || '';
  }
}

// ---------------------------------------------------------------------------
// Export / Import connections
// ---------------------------------------------------------------------------
async function exportConnections() {
  const res = await pyapi('export_connections');
  if (!res.success) { toast(`Export failed: ${res.error}`, 'error'); return; }

  const pathRes = await pyapi('choose_export_path', 'connections.dbmanager');
  if (!pathRes.success || !pathRes.data) return;

  const writeRes = await pyapi('write_file', pathRes.data, res.data);
  if (writeRes.success) {
    toast('Connections exported.', 'success');
  } else {
    toast(`Failed to write file: ${writeRes.error}`, 'error');
  }
}

async function importConnections() {
  const pathRes = await pyapi('choose_import_path');
  if (!pathRes.success || !pathRes.data) return;

  const fileRes = await pyapi('read_file', pathRes.data);
  if (!fileRes.success) { toast(`Cannot read file: ${fileRes.error}`, 'error'); return; }

  const res = await pyapi('import_connections', fileRes.data);
  if (res.success) {
    const count = res.data ? res.data.length : 0;
    toast(`Imported ${count} connection${count !== 1 ? 's' : ''}.`, 'success');
    await loadConnections();
    renderSidebar();
    updateConnectionsLabel();
  } else {
    toast(`Import failed: ${res.error}`, 'error');
  }
}

// ---------------------------------------------------------------------------
// Settings Modal — AI provider picker
// ---------------------------------------------------------------------------

let _aiProviders = [];   // cached from scan

async function openSettingsModal() {
  document.getElementById('ai-key').value = '';
  document.getElementById('ai-provider-status').textContent = 'Scanning…';
  document.getElementById('ai-provider-status').className = 'ai-status ai-status--scanning';
  openModal('settings-modal');

  const res = await pyapi('scan_ai_providers');
  _aiProviders = res.success ? res.data : [];

  // Populate provider dropdown
  const sel = document.getElementById('ai-provider-select');
  sel.innerHTML = _aiProviders.map(p =>
    `<option value="${escapeAttr(p.id)}">${escapeHtml(p.name)}</option>`
  ).join('');

  // Select saved provider, or first detected local, or first in list
  const savedId = state.aiConfig.provider || '';
  const detectedId = (_aiProviders.find(p => p.detected) || {}).id || '';
  sel.value = savedId || detectedId || (_aiProviders[0] || {}).id || '';

  selectAiProvider(sel.value);
}

function selectAiProvider(providerId) {
  const provider = _aiProviders.find(p => p.id === providerId);
  if (!provider) return;

  // Status badge
  const statusEl = document.getElementById('ai-provider-status');
  if (provider.detected) {
    statusEl.textContent = '● Running';
    statusEl.className = 'ai-status ai-status--running';
  } else if (provider.id === 'custom' || provider.id === 'openai' || provider.id === 'anthropic' || provider.id === 'groq' || provider.id === 'openrouter') {
    statusEl.textContent = '';
    statusEl.className = 'ai-status';
  } else {
    statusEl.textContent = '○ Not detected';
    statusEl.className = 'ai-status ai-status--offline';
  }

  // Endpoint
  const endpointEl = document.getElementById('ai-endpoint');
  // Only overwrite if provider changed (don't clear user-edited endpoint)
  if (provider.endpoint) {
    endpointEl.value = (providerId === (state.aiConfig.provider || ''))
      ? (state.aiConfig.endpoint || provider.endpoint)
      : provider.endpoint;
  } else if (providerId === (state.aiConfig.provider || '')) {
    endpointEl.value = state.aiConfig.endpoint || '';
  } else {
    endpointEl.value = '';
  }

  // Models
  const modelSel = document.getElementById('ai-model-select');
  const modelCustom = document.getElementById('ai-model-custom');
  const models = provider.models || [];

  if (models.length > 0) {
    modelSel.style.display = '';
    modelCustom.style.display = 'none';
    modelSel.innerHTML = models.map(m => `<option value="${escapeAttr(m)}">${escapeHtml(m)}</option>`).join('');
    const saved = state.aiConfig.model || '';
    modelSel.value = (saved && models.includes(saved)) ? saved : models[0];
  } else {
    modelSel.style.display = 'none';
    modelCustom.style.display = '';
    modelCustom.value = (providerId === (state.aiConfig.provider || '')) ? (state.aiConfig.model || '') : '';
  }
}

async function saveSettings() {
  const endpoint = document.getElementById('ai-endpoint').value.trim();
  const key      = document.getElementById('ai-key').value.trim();
  const select   = document.getElementById('ai-model-select');
  const custom   = document.getElementById('ai-model-custom');
  const model    = (select.style.display !== 'none' ? select.value : custom.value).trim() || 'gpt-4o';
  const provSel  = document.getElementById('ai-provider-select');
  const provider = provSel ? provSel.value : '';
  const btn      = document.getElementById('save-settings-btn');

  btn.disabled = true;
  const res = await pyapi('save_ai_config', endpoint, key, model, provider);
  btn.disabled = false;

  if (res.success) {
    state.aiConfig = { endpoint, model, provider, has_key: state.aiConfig.has_key || !!key };
    closeModal('settings-modal');
    toast('Settings saved.', 'success');
  } else {
    toast(`Failed to save settings: ${res.error}`, 'error');
  }
}

// ---------------------------------------------------------------------------
// Modal helpers
// ---------------------------------------------------------------------------
function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.removeAttribute('hidden');
}

function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.setAttribute('hidden', '');
}

// ---------------------------------------------------------------------------
// Confirm dialog
// ---------------------------------------------------------------------------
let _confirmCallback = null;

function showConfirm(message, onConfirm) {
  _confirmCallback = onConfirm;
  document.getElementById('confirm-message').textContent = message;
  openModal('confirm-dialog');

  const okBtn = document.getElementById('confirm-ok-btn');
  const cancelBtn = document.getElementById('confirm-cancel-btn');

  const newOk = okBtn.cloneNode(true);
  const newCancel = cancelBtn.cloneNode(true);
  okBtn.replaceWith(newOk);
  cancelBtn.replaceWith(newCancel);

  newOk.addEventListener('click', () => {
    closeModal('confirm-dialog');
    if (_confirmCallback) _confirmCallback();
    _confirmCallback = null;
  });
  newCancel.addEventListener('click', () => {
    closeModal('confirm-dialog');
    _confirmCallback = null;
  });
}

// ---------------------------------------------------------------------------
// Toast notifications
// ---------------------------------------------------------------------------
function toast(message, type = 'info') {
  const container = document.getElementById('toast-container');
  if (!container) return;

  const el = document.createElement('div');
  el.className = `toast toast--${type}`;
  el.textContent = message;
  container.appendChild(el);

  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = 'opacity 0.3s';
    setTimeout(() => el.remove(), 300);
  }, 3500);
}

// ---------------------------------------------------------------------------
// Cell formatting
// ---------------------------------------------------------------------------
function formatCell(value) {
  if (value === null || value === undefined) {
    return '<span class="cell-null">null</span>';
  }
  if (typeof value === 'boolean') {
    return `<span class="cell-bool">${value}</span>`;
  }
  if (typeof value === 'number') {
    return `<span class="cell-number">${value}</span>`;
  }
  if (Array.isArray(value)) {
    return `<span class="cell-array">[Array ${value.length}]</span>`;
  }
  if (typeof value === 'object') {
    return `<span class="cell-object">[Object]</span>`;
  }
  const str = String(value);
  if (str.length > 80) {
    return escapeHtml(str.slice(0, 80)) + '<span class="cell-null">…</span>';
  }
  return escapeHtml(str);
}

function formatCellTitle(value) {
  if (value === null || value === undefined) return 'null';
  if (typeof value === 'object') {
    try { return JSON.stringify(value, null, 2); } catch { return '[Object]'; }
  }
  return String(value);
}

// ---------------------------------------------------------------------------
// HTML / attribute escaping
// ---------------------------------------------------------------------------
function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function escapeAttr(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------
if (typeof window !== 'undefined') {
  // Always listen for pywebviewready (PyWebView environment).
  // Also listen for DOMContentLoaded as fallback (dev in browser).
  // _dbmInitDone guard in init() prevents double-run.
  window.addEventListener('pywebviewready', init);
  window.addEventListener('DOMContentLoaded', () => {
    if (!window.pywebview) init(); // only in browser dev mode
  });
}
