# DB Manager — Rewrite Plan
> Replaces Streamlit prototype. Target: desktop app matching Compass-like simplicity.
> Reference UI: MongoDB Compass (clean sidebar + modal connections + tab content area)

---

## Tech Stack Decision

| Layer | Choice | Why |
|-------|--------|-----|
| Desktop window | **PyWebView** | Native OS window (traffic lights on macOS), bundles easily with PyInstaller, no Electron/Node dependency |
| Python backend | **Direct API bridge** (`window.pywebview.api`) | Expose Python class methods directly to JS — no HTTP server needed |
| Frontend | **Vanilla HTML + CSS + JS** | No build step, no npm, fast iteration, full control over appearance |
| DB drivers | Keep `connection.py` (fixed) | Correct abstraction, just needs MySQL/SQLite bugs fixed |
| AI / NL query | **OpenAI-compatible HTTP** (openai SDK) | Works with OpenAI, Ollama, any compatible endpoint |
| Storage | **JSON files** (encrypted with `cryptography` Fernet) | Simple, no extra DB needed, cross-platform |
| Packaging | **PyInstaller** | Single .app / .exe for distribution |

### Why not Electron?
Requires Node.js, npm, two separate runtimes. PyWebView is Python-only, simpler to package and distribute.

### Why not Tauri?
Requires Rust. Adds complexity with no benefit here.

### Why not Flask/FastAPI server?
Adds latency, port conflicts, process management. PyWebView's JS bridge is synchronous and direct — better for a desktop tool.

---

## UI Design (Compass-inspired)

```
┌─────────────────────────────────────────────────────────────────┐
│  ● ● ●   DB Manager                                  [settings] │  ← native title bar
├──────────────┬──────────────────────────────────────────────────┤
│ DB Manager   │  [Welcome] [+]                                   │  ← tab bar
│              ├──────────────────────────────────────────────────┤
│ CONNECTIONS  │                                                   │
│ [search   🔍]│                                                   │
│ [+ filter ]  │       (welcome / connection content)             │
│              │                                                   │
│ > MyMongo    │                                                   │
│   > mydb     │                                                   │
│     > users  │                                                   │
│     > orders │                                                   │
│ > Postgres   │                                                   │
│              │                                                   │
│ [+ New Conn] │                                                   │
└──────────────┴──────────────────────────────────────────────────┘
```

**When a collection is selected, main area shows tabs:**
```
[Connect] [Visualize] [Table] [Query] [Backup]
─────────────────────────────────────────────
  (tab content)
```

**Query tab — NL input bar:**
```
┌─────────────────────────────────────────────────────┐
│ Ask in plain English...                    [Run ▶]  │
└─────────────────────────────────────────────────────┘
Generated query (editable):
┌─────────────────────────────────────────────────────┐
│ db.users.find({ age: { $gt: 25 } })                 │
└─────────────────────────────────────────────────────┘
Results table below
```

**New Connection modal (like Compass):**
```
┌──────────────────────────────────────────┐
│ New Connection                        ×  │
│ ─────────────────────────────────────    │
│ Database Type  [MongoDB          ▼]      │
│ URI / Connection String                  │
│ ┌──────────────────────────────────┐    │
│ │ mongodb://localhost:27017/       │    │
│ └──────────────────────────────────┘    │
│ Name          [                  ]       │
│                                          │
│ ▶ Advanced Options                       │
│                                          │
│ [Cancel]          [Test]  [Save & Connect]│
└──────────────────────────────────────────┘
```

---

## Architecture

```
db_manager/
├── main.py                 # PyWebView entry point, window creation
├── api.py                  # Python API class exposed to JS (all backend calls)
├── db/
│   ├── connection.py       # Fixed: MongoDB ✅, PostgreSQL ✅, MySQL fix, SQLite fix
│   ├── pool.py             # NEW: connection pool — keeps connections alive
│   └── __init__.py
├── ai/
│   └── query_builder.py   # NEW: NL → query via OpenAI-compatible API
├── storage/
│   └── connections.py     # NEW: encrypted JSON storage (Fernet)
├── frontend/
│   ├── index.html          # Single HTML shell
│   ├── style.css           # All styles (Compass-inspired light theme)
│   └── app.js              # All JS (vanilla, no framework)
└── utils/
    └── serializer.py       # NEW: ObjectId, dates, binary → JSON-safe
```

### API bridge pattern

```python
# api.py
class API:
    def get_connections(self): ...
    def add_connection(self, name, type, uri): ...
    def delete_connection(self, id): ...
    def list_databases(self, conn_id): ...
    def list_collections(self, conn_id, db): ...
    def get_documents(self, conn_id, db, collection, limit, offset, filter): ...
    def execute_query(self, conn_id, raw_query): ...
    def nl_to_query(self, conn_id, db, collection, prompt): ...
    def export_data(self, conn_id, db, collection, format, path): ...
    def backup_database(self, conn_id, db, dest_path): ...
    def get_schema(self, conn_id, db, collection): ...
    def scan_local(self): ...
```

```javascript
// frontend/app.js — call Python directly
const dbs = await window.pywebview.api.list_databases(connId)
```

### Connection pool (pool.py)

```python
# Keeps connections alive between calls
# Keyed by connection id
# Auto-reconnects on dropped connection
# One connection per server (not per operation)
```

---

## Phase Plan

### Phase 1 — Core Shell (foundation)
**Goal: Working desktop window with connection management and data browsing**

- [ ] PyWebView window with native title bar
- [ ] `api.py` bridge wired up
- [ ] Encrypted connection storage
- [ ] New Connection modal (DB type selector + URI + name)
- [ ] Auto-detection on first launch (scan_local)
- [ ] Left sidebar: connection tree (expand → databases → collections)
- [ ] Fixed `connection.py` (MySQL param, SQLite cursor, ObjectId serializer)
- [ ] Connection pool (keep connections alive)
- [ ] Connect tab: details, test button, edit, delete
- [ ] Table tab: paginated data grid, filter bar, sort
- [ ] Visualize tab: column chart + row count + basic stats

### Phase 2 — Query + AI
**Goal: NL input bar → query → results**

- [ ] Query tab with NL input bar
- [ ] OpenAI-compatible API client (openai SDK)
- [ ] Ollama support (same client, local endpoint)
- [ ] Schema-aware prompt: inject table/collection names + columns into context
- [ ] Generated query displayed (editable before running)
- [ ] Query execution → results table
- [ ] Query history (last 50, saved to disk)
- [ ] AI settings panel (endpoint URL, API key, model name)

### Phase 3 — Export + Backup
**Goal: Data out of the DB, into files**

- [ ] Export: JSON, CSV, Excel (pandas + openpyxl)
- [ ] Filtered export (apply current filter before export)
- [ ] Backup via native CLI: mongodump, pg_dump, mysqldump, sqlite3 .backup
- [ ] Progress indicator during backup (non-blocking subprocess)
- [ ] Restore from backup file
- [ ] Backup rotation (keep last N, configurable)

### Phase 4 — Schema + Polish
**Goal: Match DBeaver schema features, ship-ready**

- [ ] Schema browser: columns, types, indexes, constraints, foreign keys
- [ ] ER diagram (embed ChartDB iframe or render with JS canvas)
- [ ] SSH tunnel support (ssh -L subprocess wrapper)
- [ ] Connection color labels (like Compass)
- [ ] Keyboard shortcuts (⌘K connection search, ⌘R refresh, etc.)
- [ ] Dark mode toggle
- [ ] PyInstaller build → .app (macOS), .exe (Windows)

---

## What Changes vs v0

| v0 (Streamlit) | Rewrite (PyWebView) |
|----------------|---------------------|
| Reruns entire script on every click | Persistent process, event-driven |
| Creates new DB connection every render | Connection pool, stays open |
| Can't do background ops | subprocess for backup/export, non-blocking |
| Not distributable | PyInstaller → .app / .exe |
| Looks like a web dashboard | Looks like a desktop app |
| MySQL broken | Fixed |
| SQLite broken | Fixed |
| ObjectId crashes JSON | Serializer utility |
| Credentials in plaintext | Fernet-encrypted JSON |
| No query/AI | NL input bar → OpenAI-compatible |

---

## What to Reuse from v0

| Component | Keep? | Notes |
|-----------|-------|-------|
| `connection.py` base class + factory pattern | ✅ Yes | Fix MySQL, SQLite, add serializer |
| `DatabaseDetector.scan_local()` | ✅ Yes | Port scanning logic is good |
| `ALL_DATABASES` / `SUPPORTED_DATABASES` list | ✅ Yes | Complete DB list, use as data source |
| Tab names: Connect, Visualize, Table, Backup | ✅ Yes | Vision-aligned |
| `app.py` (Streamlit UI) | ❌ No | Replace entirely |
| `requirements.txt` | ❌ Rewrite | Add pywebview, openai, cryptography; remove streamlit |

---

## Key Dependencies (new)

```
pywebview          # Desktop window
pymongo            # MongoDB
psycopg2-binary    # PostgreSQL
mysql-connector-python  # MySQL (fix connection param)
sqlalchemy         # Generic SQL fallback
openai             # AI (works with OpenAI + Ollama + any compatible API)
cryptography       # Fernet encryption for stored credentials
pandas             # Export (CSV, Excel)
openpyxl           # Excel export
pyinstaller        # Packaging (dev dependency)
```

---

## File Naming / Structure for Rewrite

```
DBManager/
├── main.py                      # Entry: creates PyWebView window
├── api.py                       # All Python↔JS bridge methods
├── db/
│   ├── __init__.py
│   ├── connection.py            # Fixed connection classes
│   └── pool.py                  # Connection pool
├── ai/
│   ├── __init__.py
│   └── query_builder.py         # NL→query (OpenAI-compatible)
├── storage/
│   ├── __init__.py
│   └── connections.py           # Encrypted connection persistence
├── utils/
│   ├── __init__.py
│   └── serializer.py            # ObjectId/date/binary → JSON-safe
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── docs/
│   ├── PRODUCT_VISION.md        # Unchanged
│   ├── DB_MANAGER_PLAN.md       # Unchanged
│   ├── SNAPSHOT_v0.md           # Frozen reference
│   └── REWRITE_PLAN.md          # ← this file
└── requirements.txt             # Updated
```
