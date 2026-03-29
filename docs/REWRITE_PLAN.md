# DB Manager — Master Plan
> Goal: Full feature parity with DBeaver/TablePlus/Beekeeper, then build what they don't have.
> Last updated: 2026-03-28

---

## Tech Stack

| Layer | Choice | Why |
|-------|--------|-----|
| Desktop window | **PyWebView** | Native OS window, bundles with PyInstaller, no Electron/Node |
| Python backend | **Direct API bridge** (`window.pywebview.api`) | No HTTP server, direct JS↔Python |
| Frontend | **Vanilla HTML + CSS + JS** | No build step, full control |
| Syntax highlighting | **CodeMirror 6** (MIT) | Industry standard, schema autocomplete |
| DB drivers | `connection.py` (fixed) | MongoDB ✅ PostgreSQL ✅ MySQL ✅ SQLite ✅ |
| AI / NL query | **OpenAI-compatible HTTP** (openai SDK) | Works with OpenAI, Ollama, any compatible |
| Storage | **JSON files** (Fernet encrypted) | Simple, no extra DB |
| SSH tunneling | **paramiko** (LGPL) | Pure Python SSH, no system ssh required |
| ER diagrams | **Mermaid.js** (MIT) | Auto-generates from schema JSON |
| Packaging | **PyInstaller** | Single .app / .exe |

---

## What We Can Copy (Open Source)

| Source | License | What to use |
|--------|---------|-------------|
| **CodeMirror 6** | MIT ✅ | Syntax highlighting, autocomplete, keybindings |
| **Mermaid.js** | MIT ✅ | ER diagram rendering from schema |
| **DBeaver CE** | Apache 2.0 ✅ (attribution required) | Concepts/approach — Java code not directly usable |
| **Beekeeper Studio** | GPLv3 ❌ | Cannot use — viral license |
| **TablePro** | AGPL v3 ❌ | Cannot use — viral license |
| **Chart.js** | MIT ✅ | Already in use for Visualize charts |

---

## Architecture

```
DBManager/
├── main.py                 # PyWebView entry point
├── api.py                  # Python↔JS bridge (all backend calls)
├── db/
│   ├── connection.py       # MongoDB ✅ PostgreSQL ✅ MySQL ✅ SQLite ✅
│   └── pool.py             # Connection pool (keep-alive, thread-safe)
├── ai/
│   └── query_builder.py    # NL → query (OpenAI-compatible)
├── storage/
│   └── connections.py      # Encrypted JSON (Fernet)
├── utils/
│   └── serializer.py       # ObjectId / dates / binary → JSON-safe
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── app.js
└── docs/
    ├── REWRITE_PLAN.md     ← this file
    ├── PRODUCT_VISION.md
    ├── DB_MANAGER_PLAN.md
    └── SNAPSHOT_v0.md
```

---

## Current State (2026-03-28)

### Connect tab — 🟡 Mostly done

**Done:**
- Add/edit/delete connections (modal, type dropdown, URI, name)
- Test connection (shows latency)
- Encrypted credential storage (Fernet)
- Auto-detect: port scan + Compass file scan
- Connection tree: sidebar → DBs → collections
- Connection overview panel
- Toast notifications, keyboard shortcuts (⌘N, ⌘K)

**Missing:**
- [ ] SSL/TLS options in connection form
- [ ] SSH tunnel config (host, port, key, identity file)
- [ ] Connection color labels (dev / staging / prod environment tags)
- [ ] Master password / vault lock
- [ ] Connection groups / folders
- [ ] Import/export connections as .dbmanager bundle

---

### Table tab — 🟡 Partial

**Done:**
- Paginated grid (10/25/50/100 rows)
- Filter bar (MongoDB JSON filter / SQL WHERE)
- Column auto-detection from data
- Cell formatting (null, bool, array, object, truncate long strings)
- Hover tooltip for full cell value

**Missing:**
- [ ] Click column header to sort (every competitor has this)
- [ ] Inline cell editing (click cell → edit → save via UPDATE/replaceOne)
- [ ] Row detail panel (click row → slide-in showing full JSON / all fields)
- [ ] Column resizing by dragging
- [ ] Column hide/show toggle
- [ ] Copy row as JSON / SQL INSERT
- [ ] Bulk row select + delete
- [ ] Quick export button (don't make user go to Backup tab)
- [ ] Global search across all columns
- [ ] Add row / insert new document

---

### Visualize tab — 🟡 Partial

**Done:**
- Schema table: columns, types, nullable, PK/FK badges, defaults
- Index listing with uniqueness
- Stats cards (row count, field count)
- MongoDB: field coverage %, 100-doc sampling

**Missing (chart section is currently empty — `chartSec.innerHTML = ''`):**
- [ ] Fix: wire up chart rendering (was broken in Phase 4)
- [ ] Chart type picker (bar, pie, line, scatter)
- [ ] X/Y axis field selector (currently hardcoded)
- [ ] Date grouping (group by day / week / month)
- [ ] Aggregation controls (count, sum, avg, group by)
- [ ] Export chart as PNG/SVG
- [ ] ER diagram view (tables as boxes, FK lines, auto-generated from schema)
- [ ] Column-level value distribution (top N values, cardinality)

---

### Query tab — 🟡 Partial

**Done:**
- NL input → OpenAI-compatible API (nl_to_query)
- Generated query textarea (editable before running)
- Query execution → results table
- Query history (JSON per connection, but UI shows only 10 — bug)
- AI settings panel (endpoint, key, model)
- Cmd+Enter shortcut

**Missing:**
- [ ] Syntax highlighting (CodeMirror 6 — MIT)
- [ ] Autocomplete: table / collection / column names as you type
- [ ] Fix: history limit hardcoded to 10, should be 50
- [ ] Fix: NL input accepts text even when AI unconfigured (confusing UX)
- [ ] Fix: XSS vulnerability in renderQueryHistoryList() (~line 1146)
- [ ] EXPLAIN / query plan viewer
- [ ] Save query to favorites (pinned queries)
- [ ] Error highlighting with line number
- [ ] AI error fixing (auto-retry with error message in prompt)
- [ ] Multi-statement execution (run multiple queries, see all results)
- [ ] Query tabs (multiple open queries side-by-side)
- [ ] Result export directly from query results
- [ ] Aggregation pipeline builder (MongoDB — visual stage editor)

---

### Backup tab — 🟡 Partial

**Done:**
- Export: JSON, CSV, Excel (pandas + openpyxl)
- Filtered export (apply current filter before export)
- Backup via native CLI: mongodump, pg_dump, mysqldump, SQLite shutil.copy
- Restore from backup file
- Backup listing (file, size, timestamp)

**Missing:**
- [ ] Progress indicator (currently blocks UI thread — no streaming)
- [ ] Backup compression toggle (--gzip flag — supported by CLI, not exposed in UI)
- [ ] Backup rotation / auto-delete old backups
- [ ] Scheduled backups (cron-style UI)
- [ ] Import JSON/CSV into database (reverse of export — mongoimport, COPY FROM, LOAD DATA)
- [ ] Cloud backup destination (S3, GCS)
- [ ] Backup encryption
- [ ] Partial database backup (specific collections/tables, not full DB)

---

## Competitive Matrix

| Feature | Us | DBeaver | TablePlus | Beekeeper | DataGrip | Compass | TablePro |
|---------|:--:|:-------:|:---------:|:---------:|:--------:|:-------:|:--------:|
| Multi-DB support | ✅ | ✅ | ✅ | ✅ | ✅ | MongoDB only | ✅ |
| AI / NL to query | ✅ | PRO | ❌ | ✅ | ✅ | ✅ | ✅ |
| Inline cell editing | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Column sort | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Row detail panel | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Syntax highlighting | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| SQL autocomplete | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| SSH tunnel | ❌ | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ |
| ER diagram | ❌ | ✅(PRO) | ❌ | ❌ | ✅ | ❌ | ❌ |
| Chart visualization | ⚠️ broken | ✅ | ❌ | ❌ | ❌ | ✅ | ❌ |
| Schema compare | ❌ | PRO | ❌ | ❌ | ✅ | ❌ | ❌ |
| Data compare | ❌ | PRO | ❌ | ❌ | ✅ | ❌ | ❌ |
| Connection color labels | ❌ | ❌ | ✅ | ✅ | ✅ | ❌ | ❌ |
| Connection export/import | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ |
| Import JSON/CSV → DB | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |
| Scheduled backups | ❌ | PRO | ❌ | ❌ | ❌ | ❌ | ❌ |
| Mock data generator | ❌ | PRO | ❌ | ❌ | ❌ | ❌ | ❌ |
| Safe mode (prod guard) | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Native packaging (.app) | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Backup compression | ❌ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| EXPLAIN query | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |

---

## Implementation Sequence

### 🔴 Sprint 1 — Full Parity (tonight)
> Goal: No feature that every competitor has should still be missing.

| # | Feature | Tab | Where | Notes |
|---|---------|-----|-------|-------|
| 1 | **Fix XSS** in query history render | Query | app.js ~1146 | Quick fix, do first |
| 2 | **Fix history** limit (10 → 50) | Query | app.js | One-line change |
| 3 | **Fix chart** section (wire up Chart.js) | Visualize | app.js | chartSec was emptied |
| 4 | **Column sort** (click header) | Table | app.js | Add sort state, re-query |
| 5 | **Row detail panel** (slide-in) | Table | app.js | No API change needed |
| 6 | **Chart type + field picker** | Visualize | app.js | Dropdown + re-render |
| 7 | **Inline cell editing** | Table | app.js + api.py | `update_document` API method |
| 8 | **Connection color labels** | Connect | app.js + storage | Add `color` field to connection |
| 9 | **Import JSON/CSV → DB** | Backup | app.js + api.py | `import_data` API method |
| 10 | **Fix NL input** disabled state | Query | app.js | Disable textarea properly |

### 🟠 Sprint 2 — Strong Parity
> Goal: Match DBeaver Community + TablePlus feature depth.

| # | Feature | Tab | Notes |
|---|---------|-----|-------|
| 11 | **CodeMirror 6** syntax highlighting | Query | MIT, load from CDN or bundle |
| 12 | **Autocomplete** (schema-aware) | Query | CodeMirror + schema from get_full_schema |
| 13 | **SSH tunnel** in connection form | Connect | paramiko backend, UI section in modal |
| 14 | **EXPLAIN query** viewer | Query | EXPLAIN/explain() → formatted output |
| 15 | **Save query** to favorites | Query | Pinned queries in history JSON |
| 16 | **Backup progress** (non-blocking) | Backup | Thread + polling / streaming via pywebview |
| 17 | **Backup compression** toggle | Backup | Add --gzip checkbox, pass to CLI |
| 18 | **Column hide/show** | Table | Column visibility state + header toggle |
| 19 | **Bulk select + delete** rows | Table | Checkbox column + delete_documents API |
| 20 | **Quick export** from Table tab | Table | Export button on table toolbar |
| 21 | **Add row** / insert document | Table | New row form / modal |

### 🟡 Sprint 3 — Differentiators
> Goal: Features that only DBeaver PRO or DataGrip have — now free in us.

| # | Feature | Tab | Notes |
|---|---------|-----|-------|
| 22 | **ER diagram** (Mermaid.js, MIT) | Visualize | Auto-generate erDiagram from schema + FKs |
| 23 | **Schema compare** | New: Schema tab | Diff two connections/DBs side-by-side |
| 24 | **Data compare** | New: Schema tab | Row-level diff between two tables |
| 25 | **Mock data generator** | Table | faker-powered, field-type-aware |
| 26 | **Safe mode** | Connect | Require confirmation for writes on prod-tagged connections |
| 27 | **Connection export/import** | Connect | .dbmanager bundle (JSON + encrypted) |
| 28 | **Scheduled backups** | Backup | Cron-style UI, stored in ~/.dbmanager/schedules.json |
| 29 | **Backup rotation** | Backup | Keep last N, auto-delete older |
| 30 | **AI error fixing** | Query | On error, re-prompt AI with error message |
| 31 | **Aggregation pipeline builder** | Query | MongoDB: visual stage editor (match→group→project) |
| 32 | **Cloud backup** (S3) | Backup | boto3, bucket picker, credentials stored encrypted |

### 🟢 Sprint 4 — Beyond
> Features nobody else has (or does well).

| # | Feature | Notes |
|---|---------|-------|
| 33 | **Multi-tab query** | Multiple query editors open simultaneously |
| 34 | **Visual Query Builder** | Drag-drop table joins for SQL |
| 35 | **Column distribution charts** | Click any column → see value histogram |
| 36 | **AI chat mode** | Conversational: "now filter that to active users" |
| 37 | **Query cost estimator** | Before running: estimate rows scanned / index hit |
| 38 | **Connection metrics** | Queries/sec, avg latency, uptime per connection |
| 39 | **Audit log** | All writes, exports, backups logged to ~/.dbmanager/audit.log |
| 40 | **Plugin system** | Custom DB drivers, custom export formats |
| 41 | **PyInstaller .app** | Package as distributable macOS app |

---

## Known Bugs (fix before new features)

| Bug | Location | Fix |
|-----|----------|-----|
| XSS in query history render | app.js ~1146 | Escape JSON properly before innerHTML |
| History shows 10 not 50 | app.js | Change `.slice(0, 10)` → `.slice(0, 50)` |
| Chart section empty | app.js `loadVisualizeData` | chartSec.innerHTML was cleared, never repopulated |
| NL input accepts text when AI unconfigured | app.js | Actually disable textarea + show config prompt |
| Backup blocks UI thread | api.py | Move to background thread, poll for completion |

---

## Previously Completed

### Phase 1 — Core Shell ✅
- PyWebView window + native title bar
- api.py bridge
- Encrypted connection storage (Fernet)
- New Connection modal
- Auto-detection (port scan + Compass file scan)
- Left sidebar connection tree
- Fixed connection.py (MySQL, SQLite, ObjectId serializer)
- Connection pool (keep-alive, thread-safe)
- Connect tab: details, test, edit, delete
- Table tab: paginated grid, filter bar
- Visualize tab: schema browser + stats

### Phase 2 — Query + AI ✅
- Query tab: NL input → OpenAI-compatible API
- Schema-aware prompt injection
- Generated query display (editable)
- Query execution → results table
- Query history (JSON per connection)
- AI settings panel

### Phase 3 — Export + Backup ✅
- Export: JSON, CSV, Excel
- Filtered export
- Backup via native CLI (mongodump, pg_dump, mysqldump, SQLite)
- Restore
- Backup listing

### Phase 4 — Schema + Polish ✅ (partial)
- Full schema browser (columns, types, nullable, PK, FK, indexes)
- MongoDB schema via 100-doc sampling + coverage %
- Dark mode toggle
- Keyboard shortcuts (⌘K, ⌘R, ?)
- macOS tray icon
- Intentional logo
- Update pipeline

---

## Previously Fixed Bugs

### Bug 1 — Add Connection dropdown empty ✅
Root cause: premature `init()` call before pywebviewready. Fixed: removed early call.

### Bug 2 — MongoDB not auto-detected ✅
Root cause: user's MongoDB is on DigitalOcean Atlas, not localhost. Fixed: scan Compass connection files at `~/Library/Application Support/MongoDB Compass/Connections/*.json`.

### Bug 3 — validate_identifier blocked legitimate column names ✅
Root cause: substring keyword blacklist (`'CREATE' in value`) matched `deleted_at`, `executive_id`, etc. Fixed: removed blacklist, regex `^[a-zA-Z_][a-zA-Z0-9_\.]*$` is sufficient.
