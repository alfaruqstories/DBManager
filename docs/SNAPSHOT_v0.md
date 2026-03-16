# DB Manager — v0 Snapshot (Streamlit prototype)
> Frozen reference: 2026-03-15. Do not edit. This captures state before the PyWebView rewrite.

---

## What Was Built

A Streamlit-based prototype with two files of substance:

| File | Purpose |
|------|---------|
| `db_manager/app.py` | All UI — sidebar, tabs, connection form, data views |
| `db_manager/db/connection.py` | DB abstractions — connection classes, factory, auto-detector |
| `db_manager/db/__init__.py` | Exports |
| `db_manager/ai/__init__.py` | Empty stub |
| `db_manager/cli/__init__.py` | Empty stub |
| `db_manager/utils/__init__.py` | Empty stub |

---

## UI Structure (Streamlit)

```
app.py
├── Welcome screen (no connections)
│   ├── Auto-scan spinner → detected DB list
│   └── Add Connection form (inline)
├── Sidebar
│   ├── Connection buttons (top-level)
│   ├── → Database buttons (indented, expand on active conn)
│   └── → → Collection buttons (indented, expand on active db)
└── Main area (when connection selected)
    ├── Header: name + status badge
    ├── Tab buttons: Connect | Visualize | Table | Backup
    └── Tab content
        ├── Connect: details + test button + add connection form
        ├── Visualize: st.dataframe + JSON expander
        ├── Table: slider/offset + per-row expanders
        └── Backup: placeholder stubs
```

---

## connection.py — What Works vs What's Broken

### MongoDBConnection ✅ (mostly)
- `connect()` — works (pymongo, 3s timeout)
- `disconnect()` — works
- `list_databases()` — works (filters admin/config/local)
- `list_collections()` — works
- `execute_query()` — works (JSON dict: `{collection, database, filter, limit}`)
- `get_schema()` — works (infers types from first doc)
- **Bug:** `execute_query` returns raw pymongo dicts — `ObjectId` not JSON-serializable, crashes `st.json()`

### PostgreSQLConnection ✅ (mostly correct)
- `connect()` — works if psycopg2 installed
- `list_databases()` — works
- `list_collections()` — works (public schema tables)
- `execute_query()` — works (returns list of dicts)
- `get_schema()` — **SQL injection** (f-string table name in `information_schema` query)

### MySQLConnection ❌ Broken
- `connect()` — **broken**: `mysql.connector.connect` does not accept `connection_string=` parameter. MySQL never connects.
- `list_collections()` — ignores `database` param, runs `SHOW TABLES` on connected DB
- `execute_query()` — works if connected

### SQLiteConnection ❌ Broken
- `connect()` — works
- `list_collections()` — **broken**: uses `with self.client.cursor() as cursor:` — sqlite3 cursor is not a context manager. All queries fail silently.
- `execute_query()` — same broken cursor pattern
- `get_schema()` — same

### GenericSQLConnection ⚠️ Untested
- Uses SQLAlchemy `create_engine` — correct approach
- `execute_query()` passes raw string to `conn.execute()` — deprecated in SQLAlchemy 2.x (needs `text()` wrapper)

### DatabaseDetector ✅ Works
- Port scanning for MongoDB/PostgreSQL/MySQL/Redis/Cassandra
- MongoDB auto-connect and DB list
- Scans localhost, 127.0.0.1, 0.0.0.0

### ConnectionFactory ✅ Works
- Routes type string → class
- Falls back to GenericSQLConnection for unknown types
- Normalizes to lowercase

---

## app.py — Known Bugs

| Line | Bug | Impact |
|------|-----|--------|
| 98–104 | Reads connections JSON unconditionally on every rerender, overwrites session state | In-memory state clobbered |
| 255 | `get_databases_list()` called every render for active connection | New connection opened each render |
| 270 | `get_collections_list()` called every render for active database | New connection opened each render |
| 301 | `get_connection_status()` called every render | Extra connection per render |
| 171 | Button key `detect_{db.get('type')}` — collides if 2 DBs of same type found | Streamlit DuplicateWidgetID crash |
| 402 | Direct `.find()` returns ObjectId — `st.dataframe()` and `st.json()` crash | Visualize tab unusable with MongoDB |
| 404, 448 | `f"SELECT * FROM {selected_coll}"` — SQL injection | Security |
| — | No connection edit or delete | Missing feature |
| — | Export/Backup tabs are stubs (`st.info("coming soon")`) | Non-functional |
| — | No AI / query input at all | Missing feature |
| — | Credentials stored as plaintext JSON | Security |

---

## What Streamlit Made Hard (Architectural Limits)

1. **Rerun on every interaction** — every button click reruns entire Python script. Sidebar click = reconnect attempt even with caching.
2. **No background operations** — export/backup blocks UI. Threading in Streamlit is unsupported and fragile.
3. **No true multi-session state** — can't have multiple independent query tabs with separate state.
4. **Not distributable as desktop app** — requires Python + pip + `streamlit run`. PyInstaller bundles for Streamlit are unreliable.
5. **UI constraints** — no native window, no title bar, no drag-to-resize sidebar, looks like a web dashboard not a DB tool.

---

## Features Planned but Never Started

From PRODUCT_VISION.md and DB_MANAGER_PLAN.md:

| Feature | Priority | Status |
|---------|----------|--------|
| Query editor (any kind) | P0 | Not started |
| AI / NL to query input | P0 | Not started |
| Export (JSON, CSV, SQL, Excel) | P0 | Stub only |
| Backup/Restore via native CLI | P0 | Stub only |
| Connection edit/delete | P0 | Not started |
| Encrypted credential storage | P0 | Not started |
| Schema viewer (columns, types, indexes) | P0 | Not started |
| Query history | P0 | Not started |
| Pagination + filtering in data browser | P0 | Partial (limit slider only) |

---

## Dependencies (requirements.txt state)

```
streamlit
pymongo
psycopg2-binary
mysql-connector-python
sqlalchemy
```

No AI dependencies, no pywebview, no packaging deps.

---

## File Structure

```
DBManager/
├── db_manager/
│   ├── app.py              # All UI (480 lines, Streamlit)
│   ├── db/
│   │   ├── __init__.py
│   │   └── connection.py   # DB abstractions (467 lines)
│   ├── ai/__init__.py      # Empty
│   ├── cli/__init__.py     # Empty
│   └── utils/__init__.py   # Empty
├── docs/
│   ├── PRODUCT_VISION.md
│   ├── DB_MANAGER_PLAN.md
│   └── SNAPSHOT_v0.md      # ← this file
└── requirements.txt
```

---

## What's Worth Keeping

- `connection.py` — the abstraction pattern (base class + factory) is correct. Fix MySQL, SQLite, ObjectId serialization, SQL injection, and keep.
- `DatabaseDetector.scan_local()` — port scanning logic is good.
- `ALL_DATABASES` / `SUPPORTED_DATABASES` list — complete, keep as data source.
- The vision: Connect → Visualize → Table → Backup tabs + NL query input bar.
