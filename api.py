#!/usr/bin/env python3
"""
api.py — Python API class exposed to JavaScript via PyWebView bridge.

All public methods return:
    {"success": bool, "data": ..., "error": str | None}
"""

import json
import os
import time
import traceback
from typing import Any, Dict, Optional

from storage.connections import ConnectionStorage
from db.pool import ConnectionPool
from db.connection import ConnectionFactory, DatabaseDetector
from utils.serializer import serialize_results, make_serializable
from utils.validation import (
    validate_identifier, validate_where_clause, 
    validate_limit_offset, validate_connection_name, validate_uri
)

_CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".dbmanager")
_AI_CONFIG_FILE = os.path.join(_CONFIG_DIR, "ai_config.json")


def _ok(data: Any) -> Dict:
    return {"success": True, "data": data, "error": None}


def _err(msg: str) -> Dict:
    return {"success": False, "data": None, "error": msg}


class API:
    """
    All methods in this class are directly callable from JavaScript via:
        window.pywebview.api.<method_name>(args...)
    """

    def __init__(self):
        self._storage = ConnectionStorage()
        self._pool = ConnectionPool()

    # ------------------------------------------------------------------
    # Connection CRUD
    # ------------------------------------------------------------------

    def get_connections(self) -> Dict:
        """Return [{id, name, type}] — no URI (safe for sidebar)."""
        try:
            conns = self._storage.get_all()
            return _ok(conns)
        except Exception as e:
            return _err(str(e))

    def get_connection_detail(self, conn_id: str) -> Dict:
        """Return full {id, name, type, uri} for edit modal."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            return _ok(record)
        except Exception as e:
            return _err(str(e))

    def add_connection(self, name: str, db_type: str, uri: str) -> Dict:
        """
        Test the connection first, then persist it.
        Returns {id, name, type} on success.
        """
        try:
            valid, err = validate_connection_name(name)
            if not valid:
                return _err(err)
            
            valid, err = validate_uri(uri)
            if not valid:
                return _err(err)
            
            test_result = self._do_test(db_type, uri)
            if not test_result["connected"]:
                return _err(f"Connection test failed: {test_result.get('error', 'unknown error')}")
            record = self._storage.add(name, db_type, uri)
            return _ok(record)
        except Exception as e:
            return _err(str(e))

    def update_connection(self, conn_id: str, name: str, uri: str) -> Dict:
        """Update name and/or URI. Returns {id, name, type}."""
        try:
            valid, err = validate_connection_name(name)
            if not valid:
                return _err(err)
            
            valid, err = validate_uri(uri)
            if not valid:
                return _err(err)
            
            self._pool.close(conn_id)
            updated = self._storage.update(conn_id, name=name, uri=uri)
            if updated is None:
                return _err(f"Connection '{conn_id}' not found")
            return _ok(updated)
        except Exception as e:
            return _err(str(e))

    def delete_connection(self, conn_id: str) -> Dict:
        """Delete a connection by id."""
        try:
            self._pool.close(conn_id)
            self._storage.delete(conn_id)
            return _ok(True)
        except Exception as e:
            return _err(str(e))

    # ------------------------------------------------------------------
    # Connection testing
    # ------------------------------------------------------------------

    def test_connection_uri(self, db_type: str, uri: str) -> Dict:
        """Test a URI without saving. Returns {connected, latency_ms, error}."""
        try:
            result = self._do_test(db_type, uri)
            return _ok(result)
        except Exception as e:
            return _ok({"connected": False, "latency_ms": 0, "error": str(e)})

    def test_connection_id(self, conn_id: str) -> Dict:
        """Test an existing saved connection. Returns {connected, latency_ms, error}."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            result = self._do_test(record["type"], record["uri"])
            return _ok(result)
        except Exception as e:
            return _ok({"connected": False, "latency_ms": 0, "error": str(e)})

    def _do_test(self, db_type: str, uri: str) -> Dict:
        """Internal: attempt connect, measure latency, disconnect. Returns plain dict."""
        conn = ConnectionFactory.create(db_type, uri)
        start = time.time()
        try:
            conn.connect()
            latency_ms = int((time.time() - start) * 1000)
            conn.disconnect()
            return {"connected": True, "latency_ms": latency_ms, "error": None}
        except Exception as e:
            latency_ms = int((time.time() - start) * 1000)
            try:
                conn.disconnect()
            except Exception:
                pass
            return {"connected": False, "latency_ms": latency_ms, "error": str(e)}

    # ------------------------------------------------------------------
    # Schema exploration
    # ------------------------------------------------------------------

    def list_databases(self, conn_id: str) -> Dict:
        """Return [str] database names."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            conn = self._pool.get(record)
            dbs = conn.list_databases()
            return _ok(dbs)
        except Exception as e:
            return _err(str(e))

    def list_collections(self, conn_id: str, db: str) -> Dict:
        """Return [str] collection/table names for the given database."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            conn = self._pool.get(record)
            colls = conn.list_collections(db)
            return _ok(colls)
        except Exception as e:
            return _err(str(e))

    # ------------------------------------------------------------------
    # Data browsing
    # ------------------------------------------------------------------

    def get_documents(
        self,
        conn_id: str,
        db: str,
        collection: str,
        limit: int = 50,
        offset: int = 0,
        filter_str: str = "",
    ) -> Dict:
        """
        Fetch paginated documents/rows.

        MongoDB: filter_str is a JSON string dict used as the find() filter.
        SQL:     filter_str is a raw WHERE clause (empty = no filter).

        Returns {documents: [...], total: int, limit: int, offset: int}
        """
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            
            valid, err = validate_identifier(collection, "collection/table name")
            if not valid:
                return _err(err)
            
            valid, err = validate_limit_offset(int(limit), int(offset))
            if not valid:
                return _err(err)
            
            conn = self._pool.get(record)

            db_type = record["type"].lower()
            limit = int(limit)
            offset = int(offset)

            if db_type in ("mongodb", "mongo"):
                valid, err = validate_identifier(db, "database name")
                if not valid:
                    return _err(err)
                
                filter_dict = {}
                if filter_str and filter_str.strip():
                    try:
                        filter_dict = json.loads(filter_str)
                    except json.JSONDecodeError as je:
                        return _err(f"Invalid MongoDB filter JSON: {je}")

                query = {
                    "database": db,
                    "collection": collection,
                    "filter": filter_dict,
                    "limit": limit,
                    "skip": offset,
                }
                docs = conn.execute_query(query, database=db)
                total = conn.get_count(db, collection, filter_dict)
            else:
                valid, err = validate_identifier(db, "database name")
                if not valid:
                    return _err(err)
                
                valid, err = validate_where_clause(filter_str)
                if not valid:
                    return _err(err)
                
                where = f" WHERE {filter_str}" if filter_str and filter_str.strip() else ""
                sql = f"SELECT * FROM \"{collection}\"{where} LIMIT {limit} OFFSET {offset}"
                docs = conn.execute_query(sql, database=db)

                count_where = f" WHERE {filter_str}" if filter_str and filter_str.strip() else ""
                count_sql = f"SELECT COUNT(*) as cnt FROM \"{collection}\"{count_where}"
                count_rows = conn.execute_query(count_sql, database=db)
                total = count_rows[0].get("cnt", 0) if count_rows else 0

            serialized = serialize_results(docs)
            return _ok({
                "documents": serialized,
                "total": total,
                "limit": limit,
                "offset": offset,
            })
        except Exception as e:
            return _err(str(e))

    def get_schema(self, conn_id: str, db: str, collection: str) -> Dict:
        """Return [{field, type}] schema for a collection/table."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            conn = self._pool.get(record)
            schema = conn.get_schema(db, collection)
            return _ok(schema)
        except Exception as e:
            return _err(str(e))

    def get_stats(self, conn_id: str, db: str, collection: str) -> Dict:
        """Return {count, schema} for the Visualize tab."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            conn = self._pool.get(record)
            count = conn.get_count(db, collection)
            schema = conn.get_schema(db, collection)
            return _ok({"count": count, "schema": schema})
        except Exception as e:
            return _err(str(e))

    # ------------------------------------------------------------------
    # Local auto-detection
    # ------------------------------------------------------------------

    def get_db_types(self) -> Dict:
        """Return full SUPPORTED_DATABASES catalogue for UI dropdowns."""
        try:
            from db.connection import SUPPORTED_DATABASES
            return _ok(SUPPORTED_DATABASES)
        except Exception as e:
            return _err(str(e))

    def scan_local(self) -> Dict:
        """Scan localhost for running databases + local SQLite files."""
        try:
            found = DatabaseDetector.scan_local()
            return _ok(found)
        except Exception as e:
            return _err(str(e))

    # ------------------------------------------------------------------
    # AI configuration
    # ------------------------------------------------------------------

    def get_ai_config(self) -> Dict:
        """Return {endpoint, model, has_key}. Never returns the actual key."""
        try:
            if not os.path.exists(_AI_CONFIG_FILE):
                return _ok({"endpoint": "", "model": "gpt-4o", "has_key": False})
            with open(_AI_CONFIG_FILE, "r") as f:
                cfg = json.load(f)
            return _ok({
                "endpoint": cfg.get("endpoint", ""),
                "model": cfg.get("model", "gpt-4o"),
                "has_key": bool(cfg.get("api_key_encrypted") or cfg.get("api_key")),
            })
        except Exception as e:
            return _err(str(e))

    def save_ai_config(self, endpoint: str, api_key: str, model: str) -> Dict:
        """Save AI config to ~/.dbmanager/ai_config.json (key encrypted if possible)."""
        try:
            os.makedirs(_CONFIG_DIR, exist_ok=True)

            # Try to encrypt the key
            try:
                from cryptography.fernet import Fernet
                from storage.connections import _encrypt
                key_stored = _encrypt(api_key)
                key_field = "api_key_encrypted"
            except ImportError:
                key_stored = api_key
                key_field = "api_key"

            # Load existing to preserve key if new one is blank
            cfg: Dict = {}
            if os.path.exists(_AI_CONFIG_FILE):
                try:
                    with open(_AI_CONFIG_FILE, "r") as f:
                        cfg = json.load(f)
                except Exception:
                    cfg = {}

            cfg["endpoint"] = endpoint
            cfg["model"] = model
            if api_key:
                cfg.pop("api_key", None)
                cfg.pop("api_key_encrypted", None)
                cfg[key_field] = key_stored

            with open(_AI_CONFIG_FILE, "w") as f:
                json.dump(cfg, f, indent=2)
            try:
                os.chmod(_AI_CONFIG_FILE, 0o600)
            except Exception:
                pass

            return _ok(True)
        except Exception as e:
            return _err(str(e))
