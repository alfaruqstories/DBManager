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

### Phase 1 — Core Shell ✅ DONE
**Goal: Working desktop window with connection management and data browsing**

- [x] PyWebView window with native title bar
- [x] `api.py` bridge wired up
- [x] Encrypted connection storage (Fernet, `~/.dbmanager/connections.json`)
- [x] New Connection modal (DB type selector + URI + name)
- [x] Auto-detection on first launch (`scan_local` — ports 27017, 5432, 3306, 6379, etc.)
- [x] Left sidebar: connection tree (expand → databases → collections)
- [x] Fixed `connection.py` (MySQL param, SQLite cursor, ObjectId serializer)
- [x] Connection pool (keep connections alive, thread-safe)
- [x] Connect tab: details, test button, edit, delete
- [x] Table tab: paginated data grid, filter bar
- [x] Visualize tab: column chart + row count + basic stats

### Phase 2 — Query + AI ✅ DONE
**Goal: NL input bar → query → results**

- [x] Query tab with NL input bar
- [x] OpenAI-compatible API client (openai SDK) — works with OpenAI, Ollama, any compatible
- [x] Schema-aware prompt: injects table/collection schema into context
- [x] Generated query displayed (editable before running)
- [x] Query execution → results table (MongoDB filter JSON + SQL SELECT)
- [x] Query history (last 50, per-connection JSON at `~/.dbmanager/history_<id>.json`)
- [x] AI settings panel (endpoint URL, API key, model name)

### Phase 3 — Export + Backup ✅ DONE
**Goal: Data out of the DB, into files**

- [x] Export: JSON, CSV, Excel (pandas + openpyxl)
- [x] Filtered export (apply current filter before export)
- [x] Backup via native CLI: mongodump, pg_dump, mysqldump; SQLite via shutil.copy
- [x] Restore from backup file (mongorestore, psql, mysql, SQLite copy)
- [x] Backup listing (`list_backups` — shows file, size, timestamp per connection)
- [ ] Progress indicator during backup (currently blocking — no streaming status)
- [ ] Backup rotation (manual only — no auto-delete of old backups yet)

### Phase 4 — Schema + Polish 🔶 PARTIAL
**Goal: Match DBeaver schema features, ship-ready**

- [x] Full schema browser: columns, types, nullable, PK, FK, indexes, row_count
- [x] MongoDB schema via 100-doc sampling + coverage % + `index_information`
- [x] Dark mode toggle
- [x] Keyboard shortcuts (⌘K connection search, ⌘R refresh, etc.)
- [ ] ER diagram — not started
- [ ] SSH tunnel support — not started
- [ ] Connection color labels — not started
- [ ] PyInstaller build → .app — not started (runs from source only)

---

## Known Bugs (as of 2026-03-21)

### Bug 1 — Add Connection dropdown empty ✅ FIXED
**Root cause:** Boot sequence called `init()` via `if (window.pywebview.api) init()` before
PyWebView had finished binding API methods. `pyapi('get_db_types')` threw
`"API method 'get_db_types' not implemented"`, init() failed silently, and
`DB_CATALOGUE` stayed `{}` — leaving the dropdown blank.

**Fix:** Removed the premature `if (window.pywebview.api) init()` call.
Now only `window.addEventListener('pywebviewready', init)` is used, which fires
after all methods are bound.

**Before (broken):**
```javascript
window.addEventListener('pywebviewready', init);
if (window.pywebview.api) init();  // ← fires too early, methods not yet bound
```
**After (fixed):**
```javascript
window.addEventListener('pywebviewready', init);  // only this
```

### Bug 2 — MongoDB not auto-detected ✅ INVESTIGATED / REDESIGNED
**Root cause:** MongoDB Compass is a GUI-only client — it does NOT run `mongod`.
Port 27017 is closed on localhost. The user connects to a remote DigitalOcean
Atlas cluster (`mongodb+srv://username@cluster.mongodb.net`).

**Old approach (v0 Streamlit):** Port scan + read `mongod` config files.
Worked when MongoDB was running locally (mongod process + open port).

**New approach:** Read MongoDB Compass saved connections from
`~/Library/Application Support/MongoDB Compass/Connections/*.json`.
Each file contains `connectionInfo.connectionOptions.connectionString` — the
full URI (without password, which is in the separately encrypted `connectionSecrets`).

`scan_local()` now calls `scan_compass_connections()` which reads these files
and surfaces the connection strings. The user will need to enter their password
when adding — we cannot decrypt `connectionSecrets` (Compass-proprietary encryption).

**Compass connection found:**
```
mongodb+srv://username@cluster.mongodb.net/database
  ?replicaSet=db-mongodb-nyc1-21288&tls=true&authSource=admin
```

### Bug 3 — `validate_identifier` blocked legitimate column names ✅ FIXED
**Root cause:** Substring keyword blacklist (`'CREATE' in value.upper()`) matched
`deleted_at`, `updated_at`, `executive_id`, `union_type`, `create_time`, `insert_id`, etc.

**Fix:** Removed the keyword blacklist entirely. The regex
`^[a-zA-Z_][a-zA-Z0-9_\.]*$` is sufficient — parameterized queries handle
injection at the driver level.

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
