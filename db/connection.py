#!/usr/bin/env python3
"""
DB Manager — Database Connection Layer (Phase 1 rewrite)
Supports MongoDB (pymongo) and all SQL databases (SQLAlchemy).
"""

from typing import Dict, List, Any, Optional
import os
import socket
import json


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

class DatabaseConnection:
    """Abstract base for all database connections."""

    def __init__(self, uri: str):
        self.uri = uri
        self.client = None  # holds the live connection / engine

    def connect(self):
        raise NotImplementedError

    def disconnect(self):
        raise NotImplementedError

    def list_databases(self) -> List[str]:
        raise NotImplementedError

    def list_collections(self, database: str) -> List[str]:
        raise NotImplementedError

    def execute_query(self, query, database: Optional[str] = None) -> List[Dict]:
        raise NotImplementedError

    def get_schema(self, database: str, table: str) -> List[Dict]:
        raise NotImplementedError

    def get_count(self, database: str, table: str, filter_dict: Optional[Dict] = None) -> int:
        raise NotImplementedError

    @property
    def is_connected(self) -> bool:
        return self.client is not None


# ---------------------------------------------------------------------------
# MongoDB
# ---------------------------------------------------------------------------

class MongoDBConnection(DatabaseConnection):
    """MongoDB connection via pymongo."""

    def connect(self):
        from pymongo import MongoClient
        self.client = MongoClient(self.uri, serverSelectionTimeoutMS=5000)
        # Raises ServerSelectionTimeoutError on failure — intentional
        self.client.admin.command("ping")

    def disconnect(self):
        if self.client:
            self.client.close()
            self.client = None

    def list_databases(self) -> List[str]:
        if not self.client:
            return []
        excluded = {"admin", "config", "local"}
        return [d for d in self.client.list_database_names() if d not in excluded]

    def list_collections(self, database: str) -> List[str]:
        if not self.client:
            return []
        return self.client[database].list_collection_names()

    def execute_query(self, query, database: Optional[str] = None) -> List[Dict]:
        """
        query must be a dict (or JSON string) with keys:
          collection, database, filter, limit, skip, sort
        """
        if not self.client:
            return []
        if isinstance(query, str):
            query = json.loads(query)

        db_name = query.get("database") or database or "test"
        collection = query.get("collection")
        if not collection:
            raise ValueError("execute_query requires 'collection' key")

        filt = query.get("filter", {})
        limit = int(query.get("limit", 50))
        skip = int(query.get("skip", 0))
        sort = query.get("sort")  # list of [field, direction] pairs

        cursor = self.client[db_name][collection].find(filt).skip(skip).limit(limit)
        if sort:
            cursor = cursor.sort(sort)
        return list(cursor)

    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client:
            return []
        doc = self.client[database][table].find_one()
        if not doc:
            return []
        return [{"field": k, "type": type(v).__name__} for k, v in doc.items()]

    def get_count(self, database: str, table: str, filter_dict: Optional[Dict] = None) -> int:
        if not self.client:
            return 0
        filt = filter_dict or {}
        return self.client[database][table].count_documents(filt)

    @property
    def is_connected(self) -> bool:
        return self.client is not None


# ---------------------------------------------------------------------------
# SQL (all relational databases via SQLAlchemy)
# ---------------------------------------------------------------------------

class SQLConnection(DatabaseConnection):
    """
    Universal SQL connection using SQLAlchemy.
    Handles PostgreSQL, MySQL, MariaDB, SQLite, and any other SA-compatible DB.
    """

    def connect(self):
        from sqlalchemy import create_engine, text
        self.client = create_engine(self.uri, pool_pre_ping=True)
        # Test connection — raises on failure
        with self.client.connect() as conn:
            conn.execute(text("SELECT 1"))

    def disconnect(self):
        if self.client:
            self.client.dispose()
            self.client = None

    def _dialect(self) -> str:
        """Return the SQLAlchemy dialect name (e.g. 'postgresql', 'mysql', 'sqlite')."""
        if self.client:
            return self.client.dialect.name
        # Guess from URI
        uri_lower = self.uri.lower()
        if "postgresql" in uri_lower or "postgres" in uri_lower:
            return "postgresql"
        if "mysql" in uri_lower or "mariadb" in uri_lower:
            return "mysql"
        if "sqlite" in uri_lower:
            return "sqlite"
        return "unknown"

    def list_databases(self) -> List[str]:
        if not self.client:
            return []
        dialect = self._dialect()
        from sqlalchemy import text
        try:
            with self.client.connect() as conn:
                if dialect == "postgresql":
                    rows = conn.execute(
                        text("SELECT datname FROM pg_database WHERE datistemplate = false ORDER BY datname")
                    )
                    return [r[0] for r in rows]
                elif dialect in ("mysql", "mariadb"):
                    rows = conn.execute(text("SHOW DATABASES"))
                    excluded = {"information_schema", "mysql", "performance_schema", "sys"}
                    return [r[0] for r in rows if r[0] not in excluded]
                elif dialect == "sqlite":
                    # SQLite is a single-file database; return the filename
                    uri = self.uri
                    # Strip sqlite:/// prefix
                    if uri.startswith("sqlite:///"):
                        path = uri[len("sqlite:///"):]
                    elif uri.startswith("sqlite://"):
                        path = uri[len("sqlite://"):]
                    else:
                        path = uri
                    return [os.path.basename(path) if path else ":memory:"]
                else:
                    return []
        except Exception as e:
            print(f"list_databases error: {e}")
            return []

    def list_collections(self, database: str) -> List[str]:
        if not self.client:
            return []
        try:
            from sqlalchemy import inspect
            inspector = inspect(self.client)
            return inspector.get_table_names()
        except Exception as e:
            print(f"list_collections error: {e}")
            return []

    def execute_query(self, query, database: Optional[str] = None) -> List[Dict]:
        """
        query: a raw SQL string.
        """
        if not self.client:
            return []
        from sqlalchemy import text
        try:
            with self.client.connect() as conn:
                result = conn.execute(text(str(query)))
                if result.returns_rows:
                    keys = list(result.keys())
                    return [dict(zip(keys, row)) for row in result.fetchall()]
                return []
        except Exception as e:
            raise RuntimeError(f"Query failed: {e}") from e

    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client:
            return []
        try:
            from sqlalchemy import inspect
            inspector = inspect(self.client)
            columns = inspector.get_columns(table)
            return [{"field": c["name"], "type": str(c["type"])} for c in columns]
        except Exception as e:
            print(f"get_schema error: {e}")
            return []

    def get_count(self, database: str, table: str, filter_dict: Optional[Dict] = None) -> int:
        if not self.client:
            return 0
        from sqlalchemy import text
        try:
            where_clause = ""
            if filter_dict:
                # Simple key=value AND chain (values are literals — for internal use only)
                parts = [f"{k} = :{k}" for k in filter_dict.keys()]
                where_clause = " WHERE " + " AND ".join(parts)
            sql = f"SELECT COUNT(*) FROM {table}{where_clause}"
            with self.client.connect() as conn:
                result = conn.execute(text(sql), filter_dict or {})
                return result.scalar() or 0
        except Exception as e:
            print(f"get_count error: {e}")
            return 0

    @property
    def is_connected(self) -> bool:
        return self.client is not None


# ---------------------------------------------------------------------------
# Connection Factory
# ---------------------------------------------------------------------------

class ConnectionFactory:
    """Create the right DatabaseConnection subclass for a given db_type."""

    MONGO_TYPES = {"mongodb", "mongo"}

    @staticmethod
    def create(db_type: str, uri: str) -> DatabaseConnection:
        db_type = db_type.lower().strip()

        if db_type in ConnectionFactory.MONGO_TYPES:
            return MongoDBConnection(uri)

        # For SQLite, ensure uri has the sqlite:/// scheme
        if db_type == "sqlite":
            if not uri.lower().startswith("sqlite"):
                uri = f"sqlite:///{uri}"
            return SQLConnection(uri)

        # All other SQL databases via SQLAlchemy
        return SQLConnection(uri)


# ---------------------------------------------------------------------------
# Local database auto-detector
# ---------------------------------------------------------------------------

class DatabaseDetector:
    """Scan localhost for running database servers and local DB files."""

    COMMON_PORTS = {
        27017: ("mongodb", "MongoDB"),
        5432: ("postgresql", "PostgreSQL"),
        3306: ("mysql", "MySQL"),
        6379: ("redis", "Redis"),
    }

    @staticmethod
    def _port_open(host: str, port: int, timeout: float = 1.0) -> bool:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            return sock.connect_ex((host, port)) == 0
        except Exception:
            return False
        finally:
            sock.close()

    @staticmethod
    def scan_local() -> List[Dict]:
        """Scan localhost for running databases, return [{type, name, uri}]."""
        found = []
        seen_ports = set()  # avoid duplicates across hosts

        hosts = ["127.0.0.1", "localhost"]

        for host in hosts:
            for port, (db_type, db_label) in DatabaseDetector.COMMON_PORTS.items():
                if port in seen_ports:
                    continue
                if not DatabaseDetector._port_open(host, port):
                    continue
                seen_ports.add(port)

                if db_type == "mongodb":
                    try:
                        from pymongo import MongoClient
                        client = MongoClient(
                            f"mongodb://{host}:{port}/",
                            serverSelectionTimeoutMS=2000,
                        )
                        dbs = [
                            d for d in client.list_database_names()
                            if d not in {"admin", "config", "local"}
                        ]
                        client.close()
                        found.append({
                            "type": "mongodb",
                            "name": f"Local MongoDB (:{port})",
                            "uri": f"mongodb://{host}:{port}",
                            "databases": dbs,
                        })
                    except Exception:
                        found.append({
                            "type": "mongodb",
                            "name": f"Local MongoDB (:{port})",
                            "uri": f"mongodb://{host}:{port}",
                        })
                elif db_type == "postgresql":
                    found.append({
                        "type": "postgresql",
                        "name": f"Local PostgreSQL (:{port})",
                        "uri": f"postgresql://localhost:{port}/postgres",
                    })
                elif db_type == "mysql":
                    found.append({
                        "type": "mysql",
                        "name": f"Local MySQL (:{port})",
                        "uri": f"mysql+mysqlconnector://root@{host}:{port}/",
                    })
                elif db_type == "redis":
                    found.append({
                        "type": "redis",
                        "name": f"Local Redis (:{port})",
                        "uri": f"redis://{host}:{port}",
                    })

        # Also include SQLite files
        found.extend(DatabaseDetector.scan_local_files())
        return found

    @staticmethod
    def scan_local_files() -> List[Dict]:
        """Find SQLite .db / .sqlite files in common locations."""
        found = []
        home = os.path.expanduser("~")
        search_paths = [
            os.path.join(home, "Desktop"),
            os.path.join(home, "Documents"),
            os.path.join(home, "Downloads"),
            os.path.join(home, ".local", "share"),
            os.path.join(home, "Library", "Application Support"),
        ]
        seen = set()
        for base in search_paths:
            if not os.path.isdir(base):
                continue
            for root, dirs, files in os.walk(base):
                # Don't recurse into hidden directories
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for fname in files:
                    if fname.endswith((".db", ".sqlite", ".sqlite3")):
                        full = os.path.join(root, fname)
                        if full in seen:
                            continue
                        seen.add(full)
                        found.append({
                            "type": "sqlite",
                            "name": f"SQLite: {fname}",
                            "uri": f"sqlite:///{full}",
                        })
        return found


# ---------------------------------------------------------------------------
# Database catalogue (for UI dropdown)
# ---------------------------------------------------------------------------

SUPPORTED_DATABASES = {
    "nosql": [
        {"id": "mongodb", "name": "MongoDB", "icon": "M"},
        {"id": "redis", "name": "Redis", "icon": "R"},
        {"id": "cassandra", "name": "Cassandra", "icon": "C"},
        {"id": "elasticsearch", "name": "Elasticsearch", "icon": "E"},
        {"id": "couchdb", "name": "CouchDB", "icon": "C"},
        {"id": "dynamodb", "name": "DynamoDB", "icon": "D"},
    ],
    "relational": [
        {"id": "postgresql", "name": "PostgreSQL", "icon": "P"},
        {"id": "mysql", "name": "MySQL", "icon": "M"},
        {"id": "mariadb", "name": "MariaDB", "icon": "M"},
        {"id": "sqlite", "name": "SQLite", "icon": "S"},
        {"id": "oracle", "name": "Oracle", "icon": "O"},
        {"id": "sqlserver", "name": "SQL Server", "icon": "S"},
        {"id": "db2", "name": "IBM DB2", "icon": "D"},
    ],
    "cloud": [
        {"id": "snowflake", "name": "Snowflake", "icon": "S"},
        {"id": "bigquery", "name": "BigQuery", "icon": "B"},
        {"id": "redshift", "name": "Redshift", "icon": "R"},
        {"id": "azure-sql", "name": "Azure SQL", "icon": "A"},
    ],
    "analytical": [
        {"id": "duckdb", "name": "DuckDB", "icon": "D"},
        {"id": "clickhouse", "name": "ClickHouse", "icon": "C"},
        {"id": "vertica", "name": "Vertica", "icon": "V"},
        {"id": "trino", "name": "Trino", "icon": "T"},
    ],
}

# Flat list for dropdowns
ALL_DATABASES: List[Dict] = []
for _cat, _dbs in SUPPORTED_DATABASES.items():
    ALL_DATABASES.extend(_dbs)
