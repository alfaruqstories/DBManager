#!/usr/bin/env python3
"""
api.py — Python API class exposed to JavaScript via PyWebView bridge.

All public methods return:
    {"success": bool, "data": ..., "error": str | None}
"""

import json
import os
import re
import time
from typing import Any, Dict, Optional

from storage.connections import ConnectionStorage
from db.pool import ConnectionPool
from db.connection import ConnectionFactory, DatabaseDetector
from utils.serializer import serialize_results, make_serializable
from utils.validation import (
    validate_identifier, validate_where_clause,
    validate_limit_offset, validate_connection_name, validate_uri
)
from version import APP_VERSION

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
        """Return full {id, name, type, uri, color, group, ssh} for edit modal."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            # Don't expose SSH password to frontend — replace with a sentinel
            safe = dict(record)
            if safe.get("ssh") and safe["ssh"].get("password"):
                ssh = dict(safe["ssh"])
                ssh["password"] = "__stored__"
                safe["ssh"] = ssh
            return _ok(safe)
        except Exception as e:
            return _err(str(e))

    def add_connection(
        self,
        name: str,
        db_type: str,
        uri: str,
        color: str = "",
        group: str = "",
        ssh_config: Optional[Dict] = None,
    ) -> Dict:
        """
        Test the connection first, then persist it.
        Returns {id, name, type, color, group} on success.
        """
        try:
            valid, err = validate_connection_name(name)
            if not valid:
                return _err(err)

            valid, err = validate_uri(uri)
            if not valid:
                return _err(err)

            # Build conn_data for test (include SSH if provided)
            conn_data_for_test = {
                "id": "__test__",
                "type": db_type,
                "uri": uri,
                "ssh": ssh_config if (ssh_config and ssh_config.get("enabled")) else None,
            }
            test_result = self._do_test_with_data(conn_data_for_test)
            if not test_result["connected"]:
                return _err(f"Connection test failed: {test_result.get('error', 'unknown error')}")

            record = self._storage.add(name, db_type, uri, color=color, group=group, ssh=ssh_config)
            return _ok(record)
        except Exception as e:
            return _err(str(e))

    def update_connection(
        self,
        conn_id: str,
        name: str,
        uri: str,
        color: str = "",
        group: str = "",
        ssh_config: Optional[Dict] = None,
    ) -> Dict:
        """Update connection fields. Returns {id, name, type, color, group}."""
        try:
            valid, err = validate_connection_name(name)
            if not valid:
                return _err(err)

            valid, err = validate_uri(uri)
            if not valid:
                return _err(err)

            # If SSH password is sentinel, preserve the existing password
            if ssh_config and ssh_config.get("password") == "__stored__":
                existing = self._storage.get(conn_id)
                if existing and existing.get("ssh"):
                    ssh_config = dict(ssh_config)
                    ssh_config["password"] = existing["ssh"].get("password", "")

            self._pool.close(conn_id)
            updated = self._storage.update(
                conn_id, name=name, uri=uri,
                color=color, group=group, ssh=ssh_config,
            )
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
        """Test an existing saved connection (with SSH if configured). Returns {connected, latency_ms, error}."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            result = self._do_test_with_data(record)
            return _ok(result)
        except Exception as e:
            return _ok({"connected": False, "latency_ms": 0, "error": str(e)})

    def _do_test(self, db_type: str, uri: str) -> Dict:
        """Internal: attempt connect, measure latency, disconnect. Returns plain dict."""
        return self._do_test_with_data({"id": "__test__", "type": db_type, "uri": uri})

    def _do_test_with_data(self, conn_data: Dict) -> Dict:
        """Internal: attempt connect via pool logic (handles SSH), measure latency, disconnect."""
        from db.pool import ConnectionPool as _TempPool
        temp_pool = _TempPool()
        start = time.time()
        try:
            conn = temp_pool.get(conn_data)
            latency_ms = int((time.time() - start) * 1000)
            temp_pool.close(conn_data["id"])
            return {"connected": True, "latency_ms": latency_ms, "error": None}
        except Exception as e:
            latency_ms = int((time.time() - start) * 1000)
            temp_pool.close_all()
            return {"connected": False, "latency_ms": latency_ms, "error": str(e)}

    # ------------------------------------------------------------------
    # Import / Export connections
    # ------------------------------------------------------------------

    def export_connections(self) -> Dict:
        """Return a JSON bundle string of all connections (URIs in plaintext)."""
        try:
            bundle_json = self._storage.export_bundle()
            return _ok(bundle_json)
        except Exception as e:
            return _err(str(e))

    def import_connections(self, bundle_json: str) -> Dict:
        """Import connections from a bundle JSON string. Returns list of added connections."""
        try:
            added = self._storage.import_bundle(bundle_json)
            return _ok(added)
        except Exception as e:
            return _err(str(e))

    def choose_import_path(self) -> Dict:
        """Open a file picker and return the selected file path."""
        try:
            import webview
            result = webview.windows[0].create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("DB Manager Bundle (*.dbmanager)", "JSON Files (*.json)", "All Files (*.*)")
            )
            if result and len(result) > 0:
                return _ok(result[0])
            return _ok(None)
        except Exception as e:
            return _err(str(e))

    def read_file(self, path: str) -> Dict:
        """Read a file and return its contents as a string."""
        try:
            with open(path, "r", encoding="utf-8") as f:
                return _ok(f.read())
        except Exception as e:
            return _err(str(e))

    def write_file(self, path: str, content: str) -> Dict:
        """Write a string to a file."""
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            return _ok(True)
        except Exception as e:
            return _err(str(e))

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
                "provider": cfg.get("provider", ""),
                "has_key": bool(cfg.get("api_key_encrypted") or cfg.get("api_key")),
            })
        except Exception as e:
            return _err(str(e))

    def save_ai_config(self, endpoint: str, api_key: str, model: str, provider: str = "") -> Dict:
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
            if provider:
                cfg["provider"] = provider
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

    def scan_ai_providers(self) -> Dict:
        """
        Scan localhost for running AI providers (Ollama, LM Studio).
        Returns [{id, name, endpoint, requires_key, detected}]
        """
        import socket

        def port_open(port: int) -> bool:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.5)
            try:
                return s.connect_ex(("127.0.0.1", port)) == 0
            except Exception:
                return False
            finally:
                s.close()

        providers = [
            {
                "id": "openai",
                "name": "OpenAI",
                "endpoint": "https://api.openai.com/v1",
                "requires_key": True,
                "detected": False,
                "models": ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-3.5-turbo"],
            },
            {
                "id": "anthropic",
                "name": "Anthropic Claude",
                "endpoint": "https://api.anthropic.com/v1",
                "requires_key": True,
                "detected": False,
                "models": ["claude-opus-4-5", "claude-sonnet-4-5", "claude-haiku-4-5-20251001"],
            },
            {
                "id": "groq",
                "name": "Groq",
                "endpoint": "https://api.groq.com/openai/v1",
                "requires_key": True,
                "detected": False,
                "models": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "mixtral-8x7b-32768"],
            },
            {
                "id": "openrouter",
                "name": "OpenRouter",
                "endpoint": "https://openrouter.ai/api/v1",
                "requires_key": True,
                "detected": False,
                "models": ["openai/gpt-4o", "anthropic/claude-3.5-sonnet", "meta-llama/llama-3.3-70b-instruct"],
            },
            {
                "id": "ollama",
                "name": "Ollama",
                "endpoint": "http://localhost:11434/v1",
                "requires_key": False,
                "detected": port_open(11434),
                "models": [],
            },
            {
                "id": "lmstudio",
                "name": "LM Studio",
                "endpoint": "http://localhost:1234/v1",
                "requires_key": False,
                "detected": port_open(1234),
                "models": [],
            },
            {
                "id": "custom",
                "name": "Custom / Self-hosted",
                "endpoint": "",
                "requires_key": False,
                "detected": False,
                "models": [],
            },
        ]

        # Fetch Ollama models if detected
        for p in providers:
            if p["detected"] and p["id"] in ("ollama", "lmstudio"):
                try:
                    import urllib.request
                    base = p["endpoint"].replace("/v1", "")
                    url = f"{base}/api/tags" if p["id"] == "ollama" else f"{base}/v1/models"
                    with urllib.request.urlopen(url, timeout=2) as resp:
                        data = json.loads(resp.read())
                    if p["id"] == "ollama":
                        p["models"] = [m["name"] for m in data.get("models", [])]
                    else:
                        p["models"] = [m["id"] for m in data.get("data", [])]
                except Exception:
                    pass

        return _ok(providers)

    def list_ai_models(self, provider_id: str, endpoint: str, api_key: str = "") -> Dict:
        """Fetch available models from a provider endpoint."""
        try:
            import urllib.request
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            req = urllib.request.Request(
                f"{endpoint.rstrip('/')}/models",
                headers=headers,
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read())
            models = [m["id"] for m in data.get("data", [])]
            return _ok(models)
        except Exception as e:
            return _err(str(e))

    # ------------------------------------------------------------------
    # Phase 2 — Query execution + AI
    # ------------------------------------------------------------------

    def execute_raw_query(
        self,
        conn_id: str,
        db: str,
        collection: str,
        query: str,
    ) -> Dict:
        """
        Execute a raw query string.

        MongoDB: query is a filter JSON object string e.g. '{"age": {"$gt": 25}}'
        SQL:     query is a complete SQL statement.

        Returns {results: [...], count: int, execution_time_ms: int}
        """
        import time as _time

        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            conn = self._pool.get(record)
            db_type = record["type"].lower()
            query = (query or "").strip()
            if not query:
                return _err("Query is empty")

            t0 = _time.time()

            if db_type in ("mongodb", "mongo", "cosmosdb"):
                try:
                    filter_dict = json.loads(query)
                except json.JSONDecodeError:
                    m = re.search(r"\.find\s*\(([^)]*)\)", query, re.DOTALL)
                    if m:
                        inner = m.group(1).strip()
                        filter_dict = json.loads(inner) if inner else {}
                    else:
                        filter_dict = {}

                mquery = {
                    "database": db,
                    "collection": collection,
                    "filter": filter_dict,
                    "limit": 200,
                    "skip": 0,
                }
                results = conn.execute_query(mquery, database=db)
            else:
                results = conn.execute_query(query, database=db)

            elapsed = int((_time.time() - t0) * 1000)
            serialized = serialize_results(results)
            return _ok({
                "results": serialized,
                "count": len(serialized),
                "execution_time_ms": elapsed,
            })
        except Exception as e:
            return _err(str(e))

    def nl_to_query(
        self,
        conn_id: str,
        db: str,
        collection: str,
        prompt: str,
    ) -> Dict:
        """Convert a natural language prompt to a runnable query. Returns {query, explanation}."""
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            db_type = record["type"]
            conn = self._pool.get(record)
            try:
                schema = conn.get_schema(db, collection)
            except Exception:
                schema = []
            from ai.query_builder import nl_to_query as _nl_to_query
            result = _nl_to_query(db_type, db, collection, schema, prompt)
            return _ok(result)
        except Exception as e:
            return _err(str(e))

    def get_query_history(self, conn_id: str) -> Dict:
        """Return saved query history for a connection (newest first, max 50)."""
        try:
            path = os.path.join(_CONFIG_DIR, f"history_{conn_id}.json")
            if not os.path.exists(path):
                return _ok([])
            with open(path, "r") as f:
                return _ok(json.load(f))
        except Exception as e:
            return _err(str(e))

    def save_query_history(self, conn_id: str, entry: Dict) -> Dict:
        """Prepend an entry to query history. Keeps last 50."""
        try:
            os.makedirs(_CONFIG_DIR, exist_ok=True)
            path = os.path.join(_CONFIG_DIR, f"history_{conn_id}.json")
            history = []
            if os.path.exists(path):
                try:
                    with open(path, "r") as f:
                        history = json.load(f)
                except Exception:
                    history = []
            history.insert(0, entry)
            history = history[:50]
            with open(path, "w") as f:
                json.dump(history, f, indent=2)
            return _ok(True)
        except Exception as e:
            return _err(str(e))

    # ------------------------------------------------------------------
    # Phase 3 — Export + Backup
    # ------------------------------------------------------------------

    def choose_export_path(self, filename: str) -> Dict:
        """Open a native Save dialog and return the chosen path (empty string = cancelled)."""
        try:
            import webview  # type: ignore
            windows = webview.windows
            if not windows:
                return _err("No active window")
            result = windows[0].create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename=filename,
            )
            if result is None:
                return _ok("")
            if isinstance(result, (list, tuple)):
                return _ok(result[0] if result else "")
            return _ok(str(result))
        except Exception as e:
            return _err(str(e))

    def export_data(
        self,
        conn_id: str,
        db: str,
        collection: str,
        fmt: str,
        dest_path: str,
        filter_str: str = "",
    ) -> Dict:
        """
        Export a collection/table to a file.
        fmt: 'json' | 'csv' | 'excel'
        Returns {rows_exported: int, path: str}
        """
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            conn = self._pool.get(record)
            db_type = record["type"].lower()

            if db_type in ("mongodb", "mongo", "cosmosdb"):
                filter_dict: dict = {}
                if filter_str and filter_str.strip():
                    try:
                        filter_dict = json.loads(filter_str)
                    except json.JSONDecodeError as e:
                        return _err(f"Invalid filter JSON: {e}")
                mquery = {
                    "database": db,
                    "collection": collection,
                    "filter": filter_dict,
                    "limit": 1_000_000,
                    "skip": 0,
                }
                docs = conn.execute_query(mquery, database=db)
            else:
                where = f" WHERE {filter_str}" if filter_str and filter_str.strip() else ""
                docs = conn.execute_query(
                    f'SELECT * FROM "{collection}"{where}', database=db
                )

            docs = serialize_results(docs)

            if fmt == "json":
                with open(dest_path, "w", encoding="utf-8") as f:
                    json.dump(docs, f, indent=2, ensure_ascii=False)

            elif fmt == "csv":
                try:
                    import pandas as pd  # type: ignore
                    pd.DataFrame(docs).to_csv(dest_path, index=False)
                except ImportError:
                    import csv
                    if docs:
                        with open(dest_path, "w", newline="", encoding="utf-8") as f:
                            writer = csv.DictWriter(f, fieldnames=docs[0].keys())
                            writer.writeheader()
                            writer.writerows(docs)

            elif fmt == "excel":
                try:
                    import pandas as pd  # type: ignore
                    pd.DataFrame(docs).to_excel(dest_path, index=False)
                except ImportError:
                    return _err(
                        "pandas and openpyxl are required for Excel export: "
                        "pip install pandas openpyxl"
                    )
            else:
                return _err(f"Unknown export format: {fmt!r}")

            return _ok({"rows_exported": len(docs), "path": dest_path})
        except Exception as e:
            return _err(str(e))

    def backup_database(self, conn_id: str, db: str, dest_path: str) -> Dict:
        """
        Create a backup using native CLI tools or file copy (SQLite).
        Auto-generates path under ~/.dbmanager/backups/.
        Returns {path: str, size_bytes: int}
        """
        import subprocess
        import shutil
        import time as _time
        from pathlib import Path

        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")

            db_type = record["type"].lower()
            uri = record["uri"]
            backup_root = Path(_CONFIG_DIR) / "backups" / conn_id
            backup_root.mkdir(parents=True, exist_ok=True)
            ts = _time.strftime("%Y-%m-%d_%H-%M-%S")
            db_slug = (db or "full").replace("/", "_")

            if db_type in ("mongodb", "mongo", "cosmosdb"):
                out = backup_root / f"{ts}_{db_slug}"
                cmd = ["mongodump", f"--uri={uri}", f"--out={out}"]
                if db:
                    cmd.append(f"--db={db}")
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                if r.returncode != 0:
                    return _err(f"mongodump failed: {r.stderr.strip()}")
                size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
                return _ok({"path": str(out), "size_bytes": size})

            elif db_type in ("postgresql", "postgres"):
                out = backup_root / f"{ts}_{db_slug}.dump"
                cmd = ["pg_dump", f"--dbname={uri}", f"--file={out}", "--format=custom"]
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                if r.returncode != 0:
                    return _err(f"pg_dump failed: {r.stderr.strip()}")
                size = out.stat().st_size if out.exists() else 0
                return _ok({"path": str(out), "size_bytes": size})

            elif db_type in ("mysql", "mariadb"):
                from sqlalchemy.engine import make_url  # type: ignore
                url = make_url(uri)
                out = backup_root / f"{ts}_{db_slug}.sql"
                cmd = [
                    "mysqldump",
                    f"--host={url.host or 'localhost'}",
                    f"--port={url.port or 3306}",
                    f"--user={url.username or 'root'}",
                ]
                if url.password:
                    cmd.append(f"--password={url.password}")
                cmd.append(url.database or db)
                with open(out, "w") as fh:
                    r = subprocess.run(
                        cmd, stdout=fh, stderr=subprocess.PIPE, text=True, timeout=120
                    )
                if r.returncode != 0:
                    return _err(f"mysqldump failed: {r.stderr.strip()}")
                size = out.stat().st_size if out.exists() else 0
                return _ok({"path": str(out), "size_bytes": size})

            elif db_type == "sqlite":
                raw_path = uri
                for prefix in ("sqlite:///", "sqlite://"):
                    if raw_path.startswith(prefix):
                        raw_path = raw_path[len(prefix):]
                        break
                out = backup_root / f"{ts}_{db_slug}.db"
                shutil.copy2(raw_path, out)
                size = out.stat().st_size if out.exists() else 0
                return _ok({"path": str(out), "size_bytes": size})

            else:
                return _err(f"Backup not supported for database type: {db_type}")

        except FileNotFoundError as e:
            tool = str(e).split("'")[1] if "'" in str(e) else "backup tool"
            return _err(f"'{tool}' not found — install it and ensure it is on your PATH.")
        except subprocess.TimeoutExpired:
            return _err("Backup timed out after 120 seconds.")
        except Exception as e:
            return _err(str(e))

    def restore_backup(self, conn_id: str, backup_path: str) -> Dict:
        """Restore a database from a backup created by backup_database(). Returns True."""
        import subprocess
        import shutil
        from pathlib import Path

        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")

            db_type = record["type"].lower()
            uri = record["uri"]

            if not Path(backup_path).exists():
                return _err(f"Backup path not found: {backup_path}")

            if db_type in ("mongodb", "mongo", "cosmosdb"):
                cmd = ["mongorestore", f"--uri={uri}", f"--dir={backup_path}", "--drop"]
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                if r.returncode != 0:
                    return _err(f"mongorestore failed: {r.stderr.strip()}")

            elif db_type in ("postgresql", "postgres"):
                if backup_path.endswith(".dump"):
                    cmd = ["pg_restore", f"--dbname={uri}", "--clean", "--if-exists", backup_path]
                else:
                    cmd = ["psql", f"--dbname={uri}", "-f", backup_path]
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                if r.returncode != 0:
                    return _err(f"Restore failed: {r.stderr.strip()}")

            elif db_type in ("mysql", "mariadb"):
                from sqlalchemy.engine import make_url  # type: ignore
                url = make_url(uri)
                cmd = [
                    "mysql",
                    f"--host={url.host or 'localhost'}",
                    f"--port={url.port or 3306}",
                    f"--user={url.username or 'root'}",
                ]
                if url.password:
                    cmd.append(f"--password={url.password}")
                cmd.append(url.database or "")
                with open(backup_path, "r") as fh:
                    r = subprocess.run(
                        cmd, stdin=fh, stderr=subprocess.PIPE, text=True, timeout=300
                    )
                if r.returncode != 0:
                    return _err(f"mysql restore failed: {r.stderr.strip()}")

            elif db_type == "sqlite":
                raw_path = uri
                for prefix in ("sqlite:///", "sqlite://"):
                    if raw_path.startswith(prefix):
                        raw_path = raw_path[len(prefix):]
                        break
                self._pool.close(conn_id)
                shutil.copy2(backup_path, raw_path)

            else:
                return _err(f"Restore not supported for database type: {db_type}")

            return _ok(True)

        except FileNotFoundError as e:
            tool = str(e).split("'")[1] if "'" in str(e) else "restore tool"
            return _err(f"'{tool}' not found — install it and ensure it is on your PATH.")
        except subprocess.TimeoutExpired:
            return _err("Restore timed out after 300 seconds.")
        except Exception as e:
            return _err(str(e))

    def list_backups(self, conn_id: str) -> Dict:
        """List backups newest-first. Returns [{filename, path, created_at, size_bytes}]."""
        import time as _time
        from pathlib import Path

        try:
            backup_dir = Path(_CONFIG_DIR) / "backups" / conn_id
            if not backup_dir.exists():
                return _ok([])
            items = []
            for p in sorted(
                backup_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True
            ):
                stat = p.stat()
                size = (
                    sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
                    if p.is_dir()
                    else stat.st_size
                )
                items.append({
                    "filename": p.name,
                    "path": str(p),
                    "created_at": _time.strftime(
                        "%Y-%m-%dT%H:%M:%SZ", _time.gmtime(stat.st_mtime)
                    ),
                    "size_bytes": size,
                })
            return _ok(items)
        except Exception as e:
            return _err(str(e))

    # ------------------------------------------------------------------
    # Phase 4 — Full schema browser
    # ------------------------------------------------------------------

    def get_full_schema(self, conn_id: str, db: str, collection: str) -> Dict:
        """
        Return detailed schema: {columns, indexes, row_count}.

        columns: [{name, type, nullable, default, primary_key, foreign_key, coverage?}]
        indexes: [{name, columns, unique}]
        row_count: int
        """
        try:
            record = self._storage.get(conn_id)
            if record is None:
                return _err(f"Connection '{conn_id}' not found")
            conn = self._pool.get(record)
            db_type = record["type"].lower()
            if db_type in ("mongodb", "mongo", "cosmosdb"):
                return self._full_schema_mongo(conn, db, collection)
            else:
                return self._full_schema_sql(conn, collection)
        except Exception as e:
            return _err(str(e))

    def _full_schema_mongo(self, conn, db: str, collection: str) -> Dict:
        if not conn.client:
            return _err("Not connected")
        coll = conn.client[db][collection]
        total = coll.count_documents({})
        docs = list(coll.find({}, limit=100))
        n = len(docs)

        field_type: dict = {}
        field_count: dict = {}
        for doc in docs:
            for k, v in doc.items():
                if k not in field_type:
                    field_type[k] = type(v).__name__
                    field_count[k] = 0
                field_count[k] += 1

        columns = []
        for field, t in field_type.items():
            coverage = round((field_count[field] / n) * 100) if n > 0 else 0
            columns.append({
                "name": field,
                "type": t,
                "nullable": field_count[field] < n,
                "default": None,
                "primary_key": field == "_id",
                "foreign_key": False,
                "coverage": coverage,
            })

        indexes = []
        try:
            for name, info in coll.index_information().items():
                indexes.append({
                    "name": name,
                    "columns": [f for f, _ in info.get("key", [])],
                    "unique": info.get("unique", False),
                })
        except Exception:
            pass

        return _ok({"columns": columns, "indexes": indexes, "row_count": total})

    def _full_schema_sql(self, conn, table: str) -> Dict:
        if not conn.client:
            return _err("Not connected")
        from sqlalchemy import inspect, text  # type: ignore

        inspector = inspect(conn.client)
        pk_info = inspector.get_pk_constraint(table) or {}
        pk_cols = set(pk_info.get("constrained_columns", []))
        fk_cols: set = set()
        for fk in inspector.get_foreign_keys(table):
            fk_cols.update(fk.get("constrained_columns", []))

        columns = []
        for c in inspector.get_columns(table):
            default = c.get("default")
            columns.append({
                "name": c["name"],
                "type": str(c["type"]),
                "nullable": c.get("nullable", True),
                "default": str(default) if default is not None else None,
                "primary_key": c["name"] in pk_cols,
                "foreign_key": c["name"] in fk_cols,
            })

        indexes = []
        for idx in inspector.get_indexes(table):
            indexes.append({
                "name": idx.get("name", ""),
                "columns": idx.get("column_names", []),
                "unique": idx.get("unique", False),
            })

        try:
            with conn.client.connect() as c:
                row_count = c.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar() or 0
        except Exception:
            row_count = 0

        return _ok({"columns": columns, "indexes": indexes, "row_count": row_count})

    # ------------------------------------------------------------------
    # Updates
    # ------------------------------------------------------------------

    def check_for_updates(self) -> Dict:
        """
        Check GitHub releases for a newer version.
        Returns {has_update, current, latest, url}.
        """
        try:
            from updater import check_for_updates as _check
            result = _check()
            return _ok(result)
        except Exception as e:
            return _err(str(e))

    def get_version(self) -> Dict:
        """Return the current app version string."""
        return _ok(APP_VERSION)

    def open_url(self, url: str) -> Dict:
        """Open a URL in the system default browser."""
        import webbrowser
        try:
            webbrowser.open(url)
            return _ok(None)
        except Exception as e:
            return _err(str(e))
