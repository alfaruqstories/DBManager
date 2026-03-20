"""
tests/test_core.py — Integration tests for DB Manager core functionality.

Tests the full stack: API → connection pool → database drivers → serializer.
Uses SQLite (always available) as primary test target.
Also runs against MailSync real app DB to validate real-world usage.
"""

import json
import os
import sys
import tempfile
import sqlite3
import pytest

# Make sure project root is on sys.path
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from api import API
from utils.serializer import serialize_results, make_serializable
from utils.validation import (
    validate_identifier, validate_where_clause,
    validate_limit_offset, validate_connection_name, validate_uri,
)
from db.connection import ConnectionFactory, SQLConnection, DatabaseDetector
from storage.connections import ConnectionStorage, _encrypt, _decrypt


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def test_db_path(tmp_path_factory):
    """Create a SQLite test database with known schema and data."""
    path = str(tmp_path_factory.mktemp("db") / "test.db")
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT UNIQUE,
            age INTEGER,
            active INTEGER DEFAULT 1,
            created_at TEXT
        );
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            user_id INTEGER REFERENCES users(id),
            product TEXT,
            amount REAL,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        );
        CREATE INDEX idx_users_email ON users(email);
        CREATE INDEX idx_orders_user ON orders(user_id);

        INSERT INTO users VALUES (1, 'Alice',   'alice@test.com',   30, 1, '2024-01-01');
        INSERT INTO users VALUES (2, 'Bob',     'bob@test.com',     25, 1, '2024-01-15');
        INSERT INTO users VALUES (3, 'Charlie', 'charlie@test.com', 35, 0, '2024-02-01');
        INSERT INTO users VALUES (4, 'Diana',   'diana@test.com',   28, 1, '2024-02-10');
        INSERT INTO users VALUES (5, 'Eve',     'eve@test.com',     22, 1, '2024-03-01');

        INSERT INTO orders VALUES (1, 1, 'Widget',  29.99, 'paid',    '2024-01-20');
        INSERT INTO orders VALUES (2, 1, 'Gadget',  49.99, 'pending', '2024-02-01');
        INSERT INTO orders VALUES (3, 2, 'Widget',  29.99, 'paid',    '2024-02-05');
        INSERT INTO orders VALUES (4, 3, 'Thingum', 99.99, 'paid',    '2024-02-12');
        INSERT INTO orders VALUES (5, 4, 'Gadget',  49.99, 'shipped', '2024-03-01');
    """)
    conn.commit()
    conn.close()
    return path


@pytest.fixture(scope="module")
def api():
    return API()


@pytest.fixture(scope="module")
def sqlite_conn_id(api, test_db_path):
    """Add a SQLite test connection and return its id. Clean up after tests."""
    res = api.add_connection("Test SQLite", "sqlite", test_db_path)
    assert res["success"], f"Failed to add connection: {res['error']}"
    conn_id = res["data"]["id"]
    yield conn_id
    api.delete_connection(conn_id)


# ---------------------------------------------------------------------------
# Serializer
# ---------------------------------------------------------------------------

class TestSerializer:
    def test_primitives(self):
        docs = [{"id": 1, "name": "Alice", "score": 9.5, "active": True}]
        result = serialize_results(docs)
        assert result == docs

    def test_none_values(self):
        docs = [{"id": 1, "name": None}]
        assert serialize_results(docs) == docs

    def test_bytes(self):
        docs = [{"data": b"\x00\x01\x02"}]
        result = serialize_results(docs)
        assert isinstance(result[0]["data"], str)

    def test_nested_dict(self):
        docs = [{"meta": {"key": "value"}}]
        result = serialize_results(docs)
        assert result[0]["meta"] == {"key": "value"}

    def test_empty(self):
        assert serialize_results([]) == []

    def test_make_serializable_roundtrip(self):
        data = {"id": 1, "tags": ["a", "b"], "score": 3.14}
        serialized = make_serializable(data)
        json.dumps(serialized)  # must not raise


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

class TestValidation:
    # validate_identifier
    def test_identifier_valid(self):
        for name in ["users", "order_items", "schema.table", "_private", "My_Table123"]:
            ok, err = validate_identifier(name)
            assert ok, f"Expected '{name}' to be valid, got: {err}"

    def test_identifier_common_column_names(self):
        """Real-world names that old keyword blacklist wrongly blocked."""
        for name in ["deleted_at", "created_at", "updated_at", "executive_id",
                     "insertion_point", "union_type", "drop_count"]:
            ok, err = validate_identifier(name)
            assert ok, f"Legitimate identifier '{name}' was rejected: {err}"

    def test_identifier_empty(self):
        ok, _ = validate_identifier("")
        assert not ok

    def test_identifier_too_long(self):
        ok, _ = validate_identifier("a" * 200)
        assert not ok

    def test_identifier_special_chars(self):
        for bad in ["my-table", "my table", "table;drop", "col*"]:
            ok, _ = validate_identifier(bad)
            assert not ok, f"Expected '{bad}' to be invalid"

    # validate_where_clause
    def test_where_empty_is_ok(self):
        ok, _ = validate_where_clause("")
        assert ok

    def test_where_simple(self):
        ok, _ = validate_where_clause("age > 25 AND active = 1")
        assert ok

    def test_where_injection_union(self):
        ok, _ = validate_where_clause("1=1 UNION SELECT * FROM users")
        assert not ok

    def test_where_injection_comment(self):
        ok, _ = validate_where_clause("1=1 -- drop table")
        assert not ok

    # validate_limit_offset
    def test_limit_valid(self):
        ok, _ = validate_limit_offset(50, 0)
        assert ok

    def test_limit_zero(self):
        ok, _ = validate_limit_offset(0, 0)
        assert not ok

    def test_limit_too_large(self):
        ok, _ = validate_limit_offset(99999, 0)
        assert not ok

    def test_offset_negative(self):
        ok, _ = validate_limit_offset(50, -1)
        assert not ok

    # validate_connection_name / validate_uri
    def test_connection_name_valid(self):
        ok, _ = validate_connection_name("My Production DB")
        assert ok

    def test_connection_name_empty(self):
        ok, _ = validate_connection_name("")
        assert not ok

    def test_uri_valid(self):
        ok, _ = validate_uri("postgresql://user:pass@localhost:5432/db")
        assert ok

    def test_uri_empty(self):
        ok, _ = validate_uri("")
        assert not ok


# ---------------------------------------------------------------------------
# Encryption (storage layer)
# ---------------------------------------------------------------------------

class TestEncryption:
    def test_roundtrip(self):
        plain = "postgresql://user:s3cr3t@localhost:5432/mydb"
        enc = _encrypt(plain)
        assert enc != plain
        assert _decrypt(enc) == plain

    def test_different_encryptions(self):
        """Each encryption of the same string should differ (Fernet uses random IV)."""
        plain = "my-secret"
        assert _encrypt(plain) != _encrypt(plain)


# ---------------------------------------------------------------------------
# Connection storage CRUD
# ---------------------------------------------------------------------------

class TestConnectionStorage:
    def test_add_get_delete(self, tmp_path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path))
        import importlib
        import storage.connections as sc
        importlib.reload(sc)
        store = sc.ConnectionStorage()

        rec = store.add("Test DB", "sqlite", "/tmp/test.db")
        assert rec["name"] == "Test DB"
        assert rec["type"] == "sqlite"
        assert "id" in rec

        full = store.get(rec["id"])
        assert full["uri"] == "/tmp/test.db"
        assert "uri_encrypted" not in full

        store.delete(rec["id"])
        assert store.get(rec["id"]) is None

    def test_get_all_no_uri(self, tmp_path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path))
        import importlib
        import storage.connections as sc
        importlib.reload(sc)
        store = sc.ConnectionStorage()

        store.add("DB1", "sqlite", "/tmp/a.db")
        store.add("DB2", "postgresql", "postgresql://localhost/pg")

        all_conns = store.get_all()
        assert len(all_conns) == 2
        for c in all_conns:
            assert "uri" not in c
            assert "uri_encrypted" not in c

    def test_update(self, tmp_path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path))
        import importlib
        import storage.connections as sc
        importlib.reload(sc)
        store = sc.ConnectionStorage()

        rec = store.add("Old Name", "sqlite", "/tmp/old.db")
        updated = store.update(rec["id"], name="New Name", uri="/tmp/new.db")
        assert updated["name"] == "New Name"
        full = store.get(rec["id"])
        assert full["uri"] == "/tmp/new.db"


# ---------------------------------------------------------------------------
# Connection factory
# ---------------------------------------------------------------------------

class TestConnectionFactory:
    def test_sqlite_creates_sql_connection(self):
        conn = ConnectionFactory.create("sqlite", "/tmp/test.db")
        assert isinstance(conn, SQLConnection)

    def test_sqlite_uri_normalized(self):
        conn = ConnectionFactory.create("sqlite", "/tmp/test.db")
        assert conn.uri.startswith("sqlite:///")

    def test_sqlite_already_prefixed(self):
        conn = ConnectionFactory.create("sqlite", "sqlite:////tmp/test.db")
        assert conn.uri == "sqlite:////tmp/test.db"

    def test_postgres_creates_sql(self):
        conn = ConnectionFactory.create("postgresql", "postgresql://localhost/db")
        assert isinstance(conn, SQLConnection)

    def test_mongo_creates_mongo(self):
        from db.connection import MongoDBConnection
        conn = ConnectionFactory.create("mongodb", "mongodb://localhost:27017")
        assert isinstance(conn, MongoDBConnection)


# ---------------------------------------------------------------------------
# API — connection lifecycle
# ---------------------------------------------------------------------------

class TestAPIConnections:
    def test_add_and_test(self, api, test_db_path):
        res = api.test_connection_uri("sqlite", test_db_path)
        assert res["success"]
        assert res["data"]["connected"] is True
        assert res["data"]["latency_ms"] >= 0

    def test_add_bad_uri_fails_loudly(self, api):
        res = api.add_connection("Bad", "sqlite", "/nonexistent/path/db.sqlite")
        assert not res["success"]
        assert res["error"]

    def test_get_connections_returns_list(self, api, sqlite_conn_id):
        res = api.get_connections()
        assert res["success"]
        ids = [c["id"] for c in res["data"]]
        assert sqlite_conn_id in ids

    def test_get_connection_detail_has_uri(self, api, sqlite_conn_id):
        res = api.get_connection_detail(sqlite_conn_id)
        assert res["success"]
        assert "uri" in res["data"]

    def test_get_nonexistent_connection(self, api):
        res = api.get_connection_detail("does-not-exist")
        assert not res["success"]


# ---------------------------------------------------------------------------
# API — database/table browsing
# ---------------------------------------------------------------------------

class TestAPIBrowsing:
    def test_list_databases(self, api, sqlite_conn_id, test_db_path):
        res = api.list_databases(sqlite_conn_id)
        assert res["success"]
        # SQLite returns the filename
        assert any("test" in db for db in res["data"])

    def test_list_collections(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.list_collections(sqlite_conn_id, db_name)
        assert res["success"]
        tables = res["data"]
        assert "users" in tables
        assert "orders" in tables

    def test_get_documents_default(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_documents(sqlite_conn_id, db_name, "users")
        assert res["success"]
        data = res["data"]
        assert data["total"] == 5
        assert len(data["documents"]) == 5
        assert data["documents"][0]["name"] == "Alice"

    def test_get_documents_pagination(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_documents(sqlite_conn_id, db_name, "users", limit=2, offset=0)
        assert res["success"]
        assert len(res["data"]["documents"]) == 2

        res2 = api.get_documents(sqlite_conn_id, db_name, "users", limit=2, offset=2)
        assert res2["success"]
        assert len(res2["data"]["documents"]) == 2
        # Pages must not overlap
        ids1 = {r["id"] for r in res["data"]["documents"]}
        ids2 = {r["id"] for r in res2["data"]["documents"]}
        assert ids1.isdisjoint(ids2)

    def test_get_documents_filter(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_documents(sqlite_conn_id, db_name, "users",
                                filter_str="active = 0")
        assert res["success"]
        assert res["data"]["total"] == 1
        assert res["data"]["documents"][0]["name"] == "Charlie"

    def test_get_documents_injection_blocked(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_documents(sqlite_conn_id, db_name, "users",
                                filter_str="1=1 UNION SELECT * FROM users")
        assert not res["success"]

    def test_get_schema(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_schema(sqlite_conn_id, db_name, "users")
        assert res["success"]
        fields = {f["field"] for f in res["data"]}
        assert "id" in fields
        assert "name" in fields
        assert "email" in fields

    def test_get_stats(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_stats(sqlite_conn_id, db_name, "users")
        assert res["success"]
        assert res["data"]["count"] == 5
        assert len(res["data"]["schema"]) > 0


# ---------------------------------------------------------------------------
# API — full schema (Phase 4)
# ---------------------------------------------------------------------------

class TestAPIFullSchema:
    def test_columns_present(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_full_schema(sqlite_conn_id, db_name, "users")
        assert res["success"], res["error"]
        data = res["data"]
        names = [c["name"] for c in data["columns"]]
        assert "id" in names
        assert "name" in names
        assert "email" in names

    def test_primary_key_flagged(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_full_schema(sqlite_conn_id, db_name, "users")
        assert res["success"]
        pk_cols = [c["name"] for c in res["data"]["columns"] if c["primary_key"]]
        assert "id" in pk_cols

    def test_foreign_key_flagged(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_full_schema(sqlite_conn_id, db_name, "orders")
        assert res["success"]
        fk_cols = [c["name"] for c in res["data"]["columns"] if c["foreign_key"]]
        assert "user_id" in fk_cols

    def test_indexes_present(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_full_schema(sqlite_conn_id, db_name, "users")
        assert res["success"]
        idx_names = [i["name"] for i in res["data"]["indexes"]]
        assert any("email" in n for n in idx_names)

    def test_row_count(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.get_full_schema(sqlite_conn_id, db_name, "users")
        assert res["success"]
        assert res["data"]["row_count"] == 5


# ---------------------------------------------------------------------------
# API — raw query execution (Phase 2)
# ---------------------------------------------------------------------------

class TestAPIRawQuery:
    def test_select_all(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.execute_raw_query(sqlite_conn_id, db_name, "users",
                                    "SELECT * FROM users")
        assert res["success"], res["error"]
        assert res["data"]["count"] == 5
        assert res["data"]["execution_time_ms"] >= 0

    def test_select_with_where(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.execute_raw_query(sqlite_conn_id, db_name, "users",
                                    "SELECT name FROM users WHERE age > 28")
        assert res["success"]
        names = [r["name"] for r in res["data"]["results"]]
        assert "Alice" in names
        assert "Charlie" in names
        assert "Bob" not in names

    def test_empty_query_fails(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.execute_raw_query(sqlite_conn_id, db_name, "users", "")
        assert not res["success"]

    def test_invalid_sql_fails_loudly(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.execute_raw_query(sqlite_conn_id, db_name, "users",
                                    "SELECT * FROM nonexistent_table_xyz")
        assert not res["success"]
        assert res["error"]

    def test_aggregate_query(self, api, sqlite_conn_id, test_db_path):
        db_name = os.path.basename(test_db_path)
        res = api.execute_raw_query(sqlite_conn_id, db_name, "orders",
                                    "SELECT status, COUNT(*) as cnt FROM orders GROUP BY status")
        assert res["success"]
        assert res["data"]["count"] > 0


# ---------------------------------------------------------------------------
# API — query history (Phase 2)
# ---------------------------------------------------------------------------

class TestAPIQueryHistory:
    def test_empty_history(self, api, sqlite_conn_id):
        res = api.get_query_history("nonexistent-conn-xyz")
        assert res["success"]
        assert res["data"] == []

    def test_save_and_retrieve(self, api, sqlite_conn_id):
        entry = {
            "prompt": "find all active users",
            "query": "SELECT * FROM users WHERE active = 1",
            "timestamp": "2024-01-01T00:00:00Z",
            "db": "test.db",
            "collection": "users",
        }
        save_res = api.save_query_history(sqlite_conn_id, entry)
        assert save_res["success"]

        get_res = api.get_query_history(sqlite_conn_id)
        assert get_res["success"]
        assert len(get_res["data"]) >= 1
        assert get_res["data"][0]["prompt"] == "find all active users"

    def test_history_newest_first(self, api, sqlite_conn_id):
        for i in range(3):
            api.save_query_history(sqlite_conn_id, {
                "prompt": f"query {i}",
                "query": f"SELECT {i}",
                "timestamp": f"2024-01-0{i+1}T00:00:00Z",
            })
        res = api.get_query_history(sqlite_conn_id)
        assert res["success"]
        # Newest first — last inserted should be first
        assert "2" in res["data"][0].get("prompt", "")

    def test_history_capped_at_50(self, api):
        test_id = "cap-test-conn"
        for i in range(60):
            api.save_query_history(test_id, {"prompt": f"q{i}", "query": f"SELECT {i}"})
        res = api.get_query_history(test_id)
        assert res["success"]
        assert len(res["data"]) <= 50
        # Cleanup
        path = os.path.join(os.path.expanduser("~"), ".dbmanager", f"history_{test_id}.json")
        if os.path.exists(path):
            os.remove(path)


# ---------------------------------------------------------------------------
# API — export (Phase 3)
# ---------------------------------------------------------------------------

class TestAPIExport:
    def test_export_json(self, api, sqlite_conn_id, test_db_path, tmp_path):
        db_name = os.path.basename(test_db_path)
        out = str(tmp_path / "users.json")
        res = api.export_data(sqlite_conn_id, db_name, "users", "json", out)
        assert res["success"], res.get("error")
        assert res["data"]["rows_exported"] == 5
        with open(out) as f:
            data = json.load(f)
        assert len(data) == 5
        assert data[0]["name"] == "Alice"

    def test_export_csv(self, api, sqlite_conn_id, test_db_path, tmp_path):
        db_name = os.path.basename(test_db_path)
        out = str(tmp_path / "users.csv")
        res = api.export_data(sqlite_conn_id, db_name, "users", "csv", out)
        assert res["success"], res.get("error")
        assert os.path.exists(out)
        with open(out) as f:
            header = f.readline()
        assert "name" in header

    def test_export_json_with_filter(self, api, sqlite_conn_id, test_db_path, tmp_path):
        db_name = os.path.basename(test_db_path)
        out = str(tmp_path / "active.json")
        res = api.export_data(sqlite_conn_id, db_name, "users", "json", out,
                              filter_str="active = 1")
        assert res["success"]
        with open(out) as f:
            data = json.load(f)
        assert all(r["active"] == 1 for r in data)

    def test_export_unknown_format_fails(self, api, sqlite_conn_id, test_db_path, tmp_path):
        db_name = os.path.basename(test_db_path)
        out = str(tmp_path / "out.xyz")
        res = api.export_data(sqlite_conn_id, db_name, "users", "parquet", out)
        assert not res["success"]


# ---------------------------------------------------------------------------
# API — backup + restore (Phase 3, SQLite only — no external CLI needed)
# ---------------------------------------------------------------------------

class TestAPIBackupRestore:
    def test_sqlite_backup(self, api, sqlite_conn_id, test_db_path):
        res = api.backup_database(sqlite_conn_id, "test", "")
        assert res["success"], res.get("error")
        assert os.path.exists(res["data"]["path"])
        assert res["data"]["size_bytes"] > 0

    def test_sqlite_backup_then_list(self, api, sqlite_conn_id):
        api.backup_database(sqlite_conn_id, "test", "")
        res = api.list_backups(sqlite_conn_id)
        assert res["success"]
        assert len(res["data"]) >= 1
        b = res["data"][0]
        assert "path" in b
        assert "created_at" in b
        assert "size_bytes" in b

    def test_sqlite_backup_restore(self, api, sqlite_conn_id, test_db_path, tmp_path):
        # Backup the original
        bk_res = api.backup_database(sqlite_conn_id, "test", "")
        assert bk_res["success"]
        backup_path = bk_res["data"]["path"]

        # Corrupt the DB with a known change
        conn = sqlite3.connect(test_db_path)
        conn.execute("DELETE FROM users WHERE id = 5")
        conn.commit()
        conn.close()

        # Verify row is missing
        docs_res = api.get_documents(sqlite_conn_id, os.path.basename(test_db_path), "users")
        assert docs_res["data"]["total"] == 4

        # Restore
        api._pool.close(sqlite_conn_id)
        restore_res = api.restore_backup(sqlite_conn_id, backup_path)
        assert restore_res["success"], restore_res.get("error")

        # Pool reconnects on next call
        docs_after = api.get_documents(sqlite_conn_id, os.path.basename(test_db_path), "users")
        assert docs_after["success"]
        assert docs_after["data"]["total"] == 5

    def test_restore_nonexistent_fails(self, api, sqlite_conn_id):
        res = api.restore_backup(sqlite_conn_id, "/nonexistent/backup.db")
        assert not res["success"]
        assert res["error"]


# ---------------------------------------------------------------------------
# Real-world SQLite (MailSync DB — read-only smoke test)
# ---------------------------------------------------------------------------

MAILSYNC_DB = "/Users/apple/Desktop/Famasi/Code/MailSync/mailsync.db"

@pytest.mark.skipif(
    not os.path.exists(MAILSYNC_DB),
    reason="MailSync dev DB not present"
)
class TestRealWorldSQLite:
    @pytest.fixture(scope="class")
    def ms_conn_id(self, api):
        res = api.add_connection("MailSync", "sqlite", MAILSYNC_DB)
        assert res["success"], res["error"]
        cid = res["data"]["id"]
        yield cid
        api.delete_connection(cid)

    def test_list_tables(self, api, ms_conn_id):
        res = api.list_collections(ms_conn_id, "mailsync.db")
        assert res["success"]
        assert len(res["data"]) > 0

    def test_browse_first_table(self, api, ms_conn_id):
        tables_res = api.list_collections(ms_conn_id, "mailsync.db")
        table = tables_res["data"][0]
        docs_res = api.get_documents(ms_conn_id, "mailsync.db", table, limit=10)
        assert docs_res["success"], docs_res.get("error")

    def test_full_schema_first_table(self, api, ms_conn_id):
        tables_res = api.list_collections(ms_conn_id, "mailsync.db")
        table = tables_res["data"][0]
        res = api.get_full_schema(ms_conn_id, "mailsync.db", table)
        assert res["success"]
        assert len(res["data"]["columns"]) > 0
        assert "row_count" in res["data"]
