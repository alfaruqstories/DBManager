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
  connections: [],          // [{id, name, type}]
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
  loading: new Set(),       // spinner tokens
  connSearch: '',
  aiConfig: { endpoint: '', model: 'gpt-4o', has_key: false },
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
// Keyed by category: { nosql: [...], relational_major: [...], ... }
// Each entry: { id, name, icon, placeholder }
let DB_CATALOGUE = {};        // category -> entries
let ALL_DB_OPTIONS = [];      // flat list for dropdowns
let URI_PLACEHOLDERS = {};    // id -> placeholder string

function loadDbCatalogue(catalogue) {
  DB_CATALOGUE = catalogue;
  ALL_DB_OPTIONS = Object.values(catalogue).flat();
  URI_PLACEHOLDERS = {};
  ALL_DB_OPTIONS.forEach(db => {
    URI_PLACEHOLDERS[db.id] = db.placeholder || '';
  });
}

// ---------------------------------------------------------------------------
// Mock API (used when not running inside PyWebView)
// ---------------------------------------------------------------------------
const mockAPI = {
  get_connections:        async () => ({ success: true, data: [] }),
  get_connection_detail:  async () => ({ success: true, data: {} }),
  add_connection:         async () => ({ success: false, data: null, error: 'Not in PyWebView' }),
  update_connection:      async () => ({ success: false, data: null, error: 'Not in PyWebView' }),
  delete_connection:      async () => ({ success: true, data: true }),
  test_connection_uri:    async () => ({ success: true, data: { connected: false, latency_ms: 0, error: 'Mock mode' } }),
  test_connection_id:     async () => ({ success: true, data: { connected: false, latency_ms: 0, error: 'Mock mode' } }),
  list_databases:         async () => ({ success: true, data: [] }),
  list_collections:       async () => ({ success: true, data: [] }),
  get_documents:          async () => ({ success: true, data: { documents: [], total: 0, limit: 50, offset: 0 } }),
  get_schema:             async () => ({ success: true, data: [] }),
  get_stats:              async () => ({ success: true, data: { count: 0, schema: [] } }),
  get_db_types:           async () => ({ success: true, data: {
    nosql: [
      { id: 'mongodb', name: 'MongoDB', icon: '🍃', placeholder: 'mongodb://localhost:27017' },
      { id: 'redis',   name: 'Redis',   icon: '🔴', placeholder: 'redis://localhost:6379' },
    ],
    relational_major: [
      { id: 'postgresql', name: 'PostgreSQL', icon: '🐘', placeholder: 'postgresql://user:pass@localhost:5432/db' },
      { id: 'mysql',      name: 'MySQL',      icon: '🐬', placeholder: 'mysql+mysqlconnector://user:pass@localhost:3306/db' },
      { id: 'sqlite',     name: 'SQLite',     icon: '📄', placeholder: '/path/to/database.db' },
    ],
  }}),
  scan_local:             async () => ({ success: true, data: [] }),
  get_ai_config:          async () => ({ success: true, data: { endpoint: '', model: 'gpt-4o', has_key: false } }),
  save_ai_config:         async () => ({ success: true, data: true }),
};

// ---------------------------------------------------------------------------
// Python API wrapper
// ---------------------------------------------------------------------------
async function pyapi(method, ...args) {
  const api = (typeof window !== 'undefined' && window.pywebview && window.pywebview.api)
    ? window.pywebview.api
    : mockAPI;
  try {
    const fn = api[method];
    if (!fn) throw new Error(`API method '${method}' not found`);
    const result = await fn(...args);
    return result;
  } catch (err) {
    console.error(`pyapi(${method}) error:`, err);
    return { success: false, data: null, error: String(err) };
  }
}

// ---------------------------------------------------------------------------
// Initialisation
// ---------------------------------------------------------------------------
async function init() {
  // Wire up static event listeners
  bindStaticEvents();

  // Load DB type catalogue from Python (51 databases)
  const typesRes = await pyapi('get_db_types');
  if (typesRes.success) loadDbCatalogue(typesRes.data);

  // Load connections
  await loadConnections();

  // Render initial state
  renderSidebar();
  renderContent();

  // Load AI config in background for settings modal
  pyapi('get_ai_config').then(res => {
    if (res.success) state.aiConfig = res.data;
  });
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
  if (el) el.textContent = `CONNECTIONS (${state.connections.length})`;
}

// ---------------------------------------------------------------------------
// Static event bindings (things that never re-render)
// ---------------------------------------------------------------------------
function bindStaticEvents() {
  // New connection button
  document.getElementById('new-conn-btn').addEventListener('click', openNewConnectionModal);

  // Settings button
  document.getElementById('settings-btn').addEventListener('click', openSettingsModal);

  // Connection search
  document.getElementById('conn-search').addEventListener('input', e => {
    state.connSearch = e.target.value.toLowerCase();
    renderSidebar();
  });

  // Close buttons via data-close attribute
  document.querySelectorAll('[data-close]').forEach(btn => {
    btn.addEventListener('click', () => closeModal(btn.dataset.close));
  });

  // Close modals when clicking overlay
  document.querySelectorAll('.modal-overlay').forEach(overlay => {
    overlay.addEventListener('click', e => {
      if (e.target === overlay) closeModal(overlay.id);
    });
  });

  // New connection modal actions
  document.getElementById('test-conn-btn').addEventListener('click', testNewConnection);
  document.getElementById('save-conn-btn').addEventListener('click', saveNewConnection);

  // Edit connection modal actions
  document.getElementById('edit-test-btn').addEventListener('click', testEditConnection);
  document.getElementById('edit-save-btn').addEventListener('click', saveEditConnection);

  // Settings save
  document.getElementById('save-settings-btn').addEventListener('click', saveSettings);

  // Scan button
  document.getElementById('scan-btn').addEventListener('click', runScan);

  // DB type select → update URI placeholder
  document.getElementById('conn-type-select').addEventListener('change', e => {
    const uriField = document.getElementById('conn-uri-input');
    uriField.placeholder = URI_PLACEHOLDERS[e.target.value] || URI_PLACEHOLDERS.default;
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

  tree.innerHTML = filtered.map(conn => renderConnectionNode(conn)).join('');
}

function renderConnectionNode(conn) {
  const isExpanded = state.expanded.conns.has(conn.id);
  const isActive   = state.active.connId === conn.id;
  const iconClass  = DB_ICON_MAP[conn.type] || 'tree-icon--default';
  const iconLabel  = DB_ICON_LABEL[conn.type] || conn.type.slice(0, 2).toUpperCase();

  let childrenHtml = '';
  if (isExpanded) {
    const dbs = state.loaded.dbs.get(conn.id);
    if (dbs === undefined) {
      childrenHtml = `<div class="tree-loading"><span class="spinner spinner--sm"></span> Loading…</div>`;
    } else if (dbs.length === 0) {
      childrenHtml = `<div class="tree-loading text-secondary">No databases found</div>`;
    } else {
      childrenHtml = dbs.map(db => renderDatabaseNode(conn.id, db)).join('');
    }
  }

  return `
    <div class="tree-item tree-item--conn${isActive && !state.active.db ? ' active' : ''}"
         data-conn-id="${escapeAttr(conn.id)}"
         onclick="handleConnClick(event, '${escapeAttr(conn.id)}')">
      <span class="tree-expand${isExpanded ? ' expanded' : ''}"
            onclick="event.stopPropagation(); toggleConn('${escapeAttr(conn.id)}')">
        <svg width="8" height="8" viewBox="0 0 8 8" fill="currentColor">
          <path d="M2 1 L6 4 L2 7 Z"/>
        </svg>
      </span>
      <span class="tree-icon ${iconClass}">${iconLabel}</span>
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
      childrenHtml = `<div class="tree-loading text-secondary">No collections/tables</div>`;
    } else {
      childrenHtml = colls.map(coll => renderCollectionNode(connId, db, coll)).join('');
    }
  }

  return `
    <div class="tree-item tree-item--db${isActive && !state.active.collection ? ' active' : ''}"
         onclick="handleDbClick(event, '${escapeAttr(connId)}', '${escapeAttr(db)}')">
      <span class="tree-expand${isExpanded ? ' expanded' : ''}"
            onclick="event.stopPropagation(); toggleDb('${escapeAttr(connId)}', '${escapeAttr(db)}')">
        <svg width="8" height="8" viewBox="0 0 8 8" fill="currentColor">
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
    renderSidebar(); // show spinner
    await loadDbsForConn(connId);
    renderSidebar(); // show results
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
    renderSidebar(); // show spinner
    await loadCollsForDb(connId, db);
    renderSidebar(); // show results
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
      <div class="welcome-title">Welcome to DB Manager</div>
      <div class="welcome-sub">Connect to a database to get started, or add a new connection.</div>
      <div class="detected-section">
        <h3>Detected Databases</h3>
        <div id="detected-list"><div class="loading-row"><span class="spinner"></span> Scanning local databases…</div></div>
      </div>
      <button class="btn btn-primary" onclick="openNewConnectionModal()">+ New Connection</button>
    </div>
  `;

  // Scan in background
  const res = await pyapi('scan_local');
  const listEl = document.getElementById('detected-list');
  if (!listEl) return; // user navigated away

  if (!res.success || !res.data || res.data.length === 0) {
    listEl.innerHTML = `<div class="empty-state">
      <div class="empty-state-sub">No local databases detected automatically.</div>
    </div>`;
    return;
  }

  listEl.innerHTML = `<div class="detected-grid">${
    res.data.map(db => `
      <div class="detected-card" onclick="prefillNewConnection('${escapeAttr(db.type)}', '${escapeAttr(db.uri)}', '${escapeAttr(db.name)}')">
        <div class="detected-card-title">${escapeHtml(db.name)}</div>
        <div class="detected-card-uri">${escapeHtml(db.uri)}</div>
      </div>
    `).join('')
  }</div>`;
}

// Scan for local databases (always accessible via sidebar button)
async function runScan() {
  const btn = document.getElementById('scan-btn');
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner" style="width:10px;height:10px;border-width:2px"></span> Scanning…`;

  const res = await pyapi('scan_local');
  btn.disabled = false;
  btn.innerHTML = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35M11 8v6M8 11h6"/></svg> Scan for local databases`;

  if (!res.success || !res.data || res.data.length === 0) {
    toast('No local databases detected. Try adding one manually.', 'info');
    return;
  }

  // Show results as quick-connect cards in the main area
  const area = document.getElementById('content-area');
  const already = new Set(state.connections.map(c => c.uri || ''));
  const fresh = res.data.filter(d => !already.has(d.uri));

  if (fresh.length === 0) {
    toast(`All ${res.data.length} detected database(s) already added.`, 'info');
    return;
  }

  area.innerHTML = `
    <div class="welcome-screen">
      <div class="welcome-title">Detected Databases</div>
      <div class="welcome-sub">${fresh.length} local database(s) found. Click one to add it.</div>
      <div class="detected-grid">
        ${fresh.map(db => `
          <div class="detected-card" onclick="prefillNewConnection('${escapeAttr(db.type)}','${escapeAttr(db.uri)}','${escapeAttr(db.name)}')">
            <div class="detected-card-title">${escapeHtml(db.name)}</div>
            <div class="detected-card-uri">${escapeHtml(db.uri)}</div>
          </div>
        `).join('')}
      </div>
    </div>`;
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
      // Re-render only if still on same view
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
      <p>Type: ${escapeHtml(conn.type)} &nbsp;|&nbsp;
         <a href="#" onclick="openEditConnectionModal('${escapeAttr(conn.id)}'); return false;">Edit</a> &nbsp;|&nbsp;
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
  const tabBar = document.querySelector('.tab-bar');
  if (tabBar) tabBar.outerHTML = renderTabBar();
  renderActiveTab();
  if (tab === 'table') loadTableData();
  if (tab === 'visualize') loadVisualizeData();
}

function renderActiveTab() {
  const inner = document.getElementById('tab-content-inner');
  if (!inner) return;
  switch (state.active.tab) {
    case 'connect':   inner.innerHTML = renderConnectTab(); break;
    case 'visualize': inner.innerHTML = renderVisualizeTabSkeleton(); loadVisualizeData(); break;
    case 'table':     inner.innerHTML = renderTableTab(); bindTableEvents(); break;
    case 'query':     inner.innerHTML = renderQueryTab(); bindQueryEvents(); break;
    case 'backup':    inner.innerHTML = renderBackupTab(); bindBackupEvents(); break;
  }
}

// ---------------------------------------------------------------------------
// Connect Tab
// ---------------------------------------------------------------------------
function renderConnectTab() {
  const conn = state.connections.find(c => c.id === state.active.connId);
  if (!conn) return '<div class="empty-state">Connection not found.</div>';

  return `
    <div class="connect-tab">
      <div class="connect-header">
        <h2>${escapeHtml(conn.name)}</h2>
        <span class="status-badge status-badge--connected" id="conn-status-badge">
          <span class="status-dot"></span> Connected
        </span>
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
      </div>
      <div class="connect-actions">
        <button class="btn btn-ghost" onclick="testConnById('${escapeAttr(conn.id)}')">Test Connection</button>
        <button class="btn btn-secondary" onclick="openEditConnectionModal('${escapeAttr(conn.id)}')">Edit</button>
        <button class="btn btn-danger" onclick="deleteConnection('${escapeAttr(conn.id)}')">Delete</button>
      </div>
      <div id="conn-test-result" class="test-result-area" hidden style="margin-top:12px"></div>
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
// Visualize Tab
// ---------------------------------------------------------------------------
function renderVisualizeTabSkeleton() {
  return `
    <div class="visualize-tab">
      <div class="stats-row" id="stats-row">
        <div class="loading-row"><span class="spinner"></span> Loading stats…</div>
      </div>
      <div id="schema-section"></div>
      <div id="chart-section"></div>
    </div>
  `;
}

async function loadVisualizeData() {
  if (state.active.tab !== 'visualize') return;

  const res = await pyapi('get_stats', state.active.connId, state.active.db, state.active.collection);
  const statsRow = document.getElementById('stats-row');
  const schemaSec = document.getElementById('schema-section');
  const chartSec = document.getElementById('chart-section');
  if (!statsRow) return;

  if (!res.success) {
    statsRow.innerHTML = `<div class="empty-state"><div class="empty-state-sub">${escapeHtml(res.error)}</div></div>`;
    return;
  }

  const { count, schema } = res.data;

  // Stats cards
  statsRow.innerHTML = `
    <div class="stat-card">
      <div class="stat-card-label">Total Rows</div>
      <div class="stat-card-value">${count.toLocaleString()}</div>
    </div>
    <div class="stat-card">
      <div class="stat-card-label">Fields / Columns</div>
      <div class="stat-card-value">${schema.length}</div>
    </div>
  `;

  // Schema table
  if (schema.length === 0) {
    schemaSec.innerHTML = '';
  } else {
    schemaSec.innerHTML = `
      <div class="section-title" style="margin-bottom:10px">Schema</div>
      <table class="schema-table" style="margin-bottom:20px">
        <thead><tr><th>Field</th><th>Type</th></tr></thead>
        <tbody>${schema.map(f => `
          <tr>
            <td class="mono">${escapeHtml(f.field || f.Field || '')}</td>
            <td><span class="type-pill">${escapeHtml(f.type || f.Type || '')}</span></td>
          </tr>
        `).join('')}</tbody>
      </table>
    `;
  }

  // Bar chart — field type distribution
  if (schema.length > 0) {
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
          <div class="bar-track">
            <div class="bar-fill" style="width:${Math.round((cnt / max) * 100)}%"></div>
          </div>
          <span class="bar-count">${cnt}</span>
        </div>
      `).join('');

    chartSec.innerHTML = `
      <div class="section-title" style="margin-bottom:10px">Field Type Distribution</div>
      <div class="chart-section">
        <div class="bar-chart">${bars}</div>
      </div>
    `;
  }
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

  if (!wrapper) return; // navigated away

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

  // Build table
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

  // Pagination
  if (pagination) {
    const totalPages = Math.ceil(state.table.total / state.table.limit) || 1;
    const currentPage = Math.floor(state.table.offset / state.table.limit) + 1;
    pagination.innerHTML = `
      <button class="btn btn-secondary" id="page-prev-btn" ${currentPage <= 1 ? 'disabled' : ''}>Prev</button>
      <span>Page ${currentPage} of ${totalPages} &nbsp;(${state.table.total.toLocaleString()} total)</span>
      <button class="btn btn-secondary" id="page-next-btn" ${currentPage >= totalPages ? 'disabled' : ''}>Next</button>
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
// Query Tab
// ---------------------------------------------------------------------------
function renderQueryTab() {
  const hasAI = state.aiConfig && state.aiConfig.has_key;
  const noAIMsg = hasAI ? '' : `
    <div class="empty-state" style="padding:16px 0 24px">
      <div class="empty-state-sub">Configure AI in Settings to enable natural language queries.</div>
      <button class="btn btn-secondary" style="margin-top:10px" onclick="openSettingsModal()">Open Settings</button>
    </div>
  `;

  return `
    <div class="query-tab">
      <div class="nl-bar">
        <input type="text" class="nl-input" id="nl-input"
               placeholder="Ask in plain English…  e.g. 'Show the top 10 users by age'"
               ${hasAI ? '' : 'disabled'} />
        <button class="btn btn-primary" id="nl-run-btn" ${hasAI ? '' : 'disabled'}>Run &#9654;</button>
      </div>
      ${noAIMsg}
      <div id="query-generated-section" ${hasAI ? '' : 'hidden'}>
        <div class="section-title" style="margin-bottom:6px">Generated Query (editable)</div>
        <textarea class="query-editor" id="query-editor" rows="4" spellcheck="false"></textarea>
        <button class="btn btn-primary" id="run-raw-btn">Run Query</button>
      </div>
      <div id="query-results" class="query-results"></div>
    </div>
  `;
}

function bindQueryEvents() {
  document.getElementById('nl-run-btn')?.addEventListener('click', runNLQuery);
  document.getElementById('run-raw-btn')?.addEventListener('click', runRawQuery);
}

async function runNLQuery() {
  toast('AI query generation coming in Phase 2.', 'info');
}

async function runRawQuery() {
  const sql = document.getElementById('query-editor')?.value?.trim();
  if (!sql) return;
  const res = await pyapi('get_documents', state.active.connId, state.active.db, state.active.collection, 100, 0, '');
  renderQueryResults(res);
}

function renderQueryResults(res) {
  const el = document.getElementById('query-results');
  if (!el) return;
  if (!res.success) {
    el.innerHTML = `<div class="test-result-area test-result-area--error" style="margin-top:12px">${escapeHtml(res.error)}</div>`;
    return;
  }
  const docs = res.data.documents || [];
  if (docs.length === 0) {
    el.innerHTML = `<div class="empty-state" style="margin-top:12px"><div class="empty-state-sub">No results.</div></div>`;
    return;
  }
  const keys = [...new Set(docs.flatMap(d => Object.keys(d)))];
  el.innerHTML = `
    <div class="table-wrapper" style="margin-top:14px">
      <table class="data-table">
        <thead><tr>${keys.map(k => `<th>${escapeHtml(k)}</th>`).join('')}</tr></thead>
        <tbody>${docs.map(doc => `<tr>${keys.map(k => `<td>${formatCell(doc[k])}</td>`).join('')}</tr>`).join('')}</tbody>
      </table>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Backup Tab
// ---------------------------------------------------------------------------
function renderBackupTab() {
  return `
    <div class="backup-tab">
      <div class="backup-section">
        <h3>Export Data</h3>
        <div class="form-group">
          <label class="form-label" for="export-format">Format</label>
          <select id="export-format" class="form-select" style="width:auto;min-width:140px">
            <option value="json">JSON</option>
            <option value="csv">CSV</option>
          </select>
        </div>
        <button class="btn btn-primary" id="export-btn">Export</button>
      </div>
      <div class="backup-section">
        <h3>Database Backup</h3>
        <p style="font-size:12.5px;color:var(--text-secondary);margin-bottom:12px">
          Full backup via native CLI tools (mongodump, pg_dump, etc.)
        </p>
        <button class="btn btn-secondary" id="backup-btn">Create Backup</button>
      </div>
    </div>
  `;
}

function bindBackupEvents() {
  document.getElementById('export-btn')?.addEventListener('click', () => {
    toast('Export coming in next release.', 'info');
  });
  document.getElementById('backup-btn')?.addEventListener('click', () => {
    toast('Backup coming in next release.', 'info');
  });
}

// ---------------------------------------------------------------------------
// New Connection Modal
// ---------------------------------------------------------------------------
function openNewConnectionModal() {
  // Populate DB type dropdown grouped by category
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

  // Set default URI placeholder
  document.getElementById('conn-uri-input').placeholder = URI_PLACEHOLDERS.mongodb;
  document.getElementById('conn-uri-input').value = '';
  document.getElementById('conn-name-input').value = '';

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
  const dbType = document.getElementById('conn-type-select').value;
  const uri    = document.getElementById('conn-uri-input').value.trim();
  const name   = document.getElementById('conn-name-input').value.trim() || `${dbType} connection`;
  const btn    = document.getElementById('save-conn-btn');

  if (!uri) { toast('Enter a URI first.', 'error'); return; }

  btn.disabled = true;
  btn.textContent = 'Saving…';

  const res = await pyapi('add_connection', name, dbType, uri);
  btn.disabled = false;
  btn.textContent = 'Save & Connect';

  if (res.success) {
    closeModal('new-conn-modal');
    toast(`Connection "${name}" saved.`, 'success');
    await loadConnections();
    renderSidebar();
    updateConnectionsLabel();
    // Auto-select new connection
    state.active.connId = res.data.id;
    state.active.db = null;
    state.active.collection = null;
    state.active.tab = 'connect';
    renderContent();
  } else {
    toast(`Failed: ${res.error}`, 'error');
  }
}

// Prefill from detected card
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

  const { id, name, uri } = res.data;
  document.getElementById('edit-conn-id').value = id;
  document.getElementById('edit-conn-name').value = name;
  document.getElementById('edit-conn-uri').value = uri;

  const result = document.getElementById('edit-test-result-area');
  result.setAttribute('hidden', '');

  openModal('edit-conn-modal');
}

async function testEditConnection() {
  const connId = document.getElementById('edit-conn-id').value;
  const uri    = document.getElementById('edit-conn-uri').value.trim();
  const btn    = document.getElementById('edit-test-btn');
  const result = document.getElementById('edit-test-result-area');

  // We need type — get it from current conn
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
  const btn    = document.getElementById('edit-save-btn');

  btn.disabled = true;
  btn.textContent = 'Saving…';

  const res = await pyapi('update_connection', connId, name, uri);
  btn.disabled = false;
  btn.textContent = 'Save';

  if (res.success) {
    closeModal('edit-conn-modal');
    toast('Connection updated.', 'success');
    // Update local state
    const idx = state.connections.findIndex(c => c.id === connId);
    if (idx !== -1) state.connections[idx] = res.data;
    // Clear caches for this conn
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
// Settings Modal
// ---------------------------------------------------------------------------
function openSettingsModal() {
  document.getElementById('ai-endpoint').value = state.aiConfig.endpoint || '';
  document.getElementById('ai-model').value = state.aiConfig.model || 'gpt-4o';
  document.getElementById('ai-key').value = '';
  openModal('settings-modal');
}

async function saveSettings() {
  const endpoint = document.getElementById('ai-endpoint').value.trim();
  const key      = document.getElementById('ai-key').value.trim();
  const model    = document.getElementById('ai-model').value.trim() || 'gpt-4o';
  const btn      = document.getElementById('save-settings-btn');

  btn.disabled = true;
  const res = await pyapi('save_ai_config', endpoint, key, model);
  btn.disabled = false;

  if (res.success) {
    state.aiConfig = { endpoint, model, has_key: state.aiConfig.has_key || !!key };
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

  // Remove old listeners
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

  const icons = {
    success: '&#10003;',
    error: '&#10007;',
    info: '&#9432;',
  };

  const el = document.createElement('div');
  el.className = `toast toast--${type}`;
  el.innerHTML = `<span class="toast-icon--${type}">${icons[type] || ''}</span>${escapeHtml(message)}`;
  container.appendChild(el);

  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = 'opacity 0.3s';
    setTimeout(() => el.remove(), 300);
  }, 3000);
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
    try { return JSON.stringify(value); } catch { return '[Object]'; }
  }
  return String(value);
}

// ---------------------------------------------------------------------------
// HTML/attribute escaping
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
  if (window.pywebview !== undefined) {
    // PyWebView is already available
    window.addEventListener('pywebviewready', init);
    // Fallback: if event already fired
    if (window.pywebview.api) init();
  } else {
    // Browser mode (dev / testing)
    window.addEventListener('DOMContentLoaded', init);
  }
}
