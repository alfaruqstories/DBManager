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
                parts = [f"{k} = :{k}" for k in filter_dict.keys()]
                where_clause = " WHERE " + " AND ".join(parts)
            sql = f'SELECT COUNT(*) FROM "{table}"{where_clause}'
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

    # These all speak the MongoDB wire protocol
    MONGO_TYPES = {"mongodb", "mongo", "cosmosdb"}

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
        27017: ("mongodb",    "MongoDB"),
        27018: ("mongodb",    "MongoDB"),
        27019: ("mongodb",    "MongoDB"),
        5432:  ("postgresql", "PostgreSQL"),
        5433:  ("postgresql", "PostgreSQL"),
        3306:  ("mysql",      "MySQL"),
        3307:  ("mysql",      "MySQL"),
        6379:  ("redis",      "Redis"),
        6380:  ("redis",      "Redis"),
        5984:  ("couchdb",    "CouchDB"),
        9042:  ("cassandra",  "Cassandra"),
        9200:  ("elasticsearch", "Elasticsearch"),
        8086:  ("influxdb",   "InfluxDB"),
        7474:  ("neo4j",      "Neo4j"),
        26257: ("cockroachdb","CockroachDB"),
    }

    @staticmethod
    def _port_open(host: str, port: int, timeout: float = 0.3) -> bool:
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
        import threading

        host = "127.0.0.1"
        open_ports: List[int] = []
        lock = threading.Lock()

        def check(port):
            if DatabaseDetector._port_open(host, port):
                with lock:
                    open_ports.append(port)

        threads = [threading.Thread(target=check, args=(p,), daemon=True)
                   for p in DatabaseDetector.COMMON_PORTS]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=1.0)

        found = []
        for port in open_ports:
            db_type, db_label = DatabaseDetector.COMMON_PORTS[port]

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

        try:
            found.extend(DatabaseDetector.scan_local_files())
        except Exception:
            pass

        try:
            found.extend(DatabaseDetector.scan_compass_connections())
        except Exception:
            pass

        return found

    @staticmethod
    def scan_compass_connections() -> List[Dict]:
        """Read MongoDB Compass saved connections on macOS and expose their URIs."""
        found = []
        compass_dir = os.path.expanduser(
            "~/Library/Application Support/MongoDB Compass/Connections"
        )
        if not os.path.isdir(compass_dir):
            return found

        import json as _json
        for fname in os.listdir(compass_dir):
            if not fname.endswith(".json"):
                continue
            full = os.path.join(compass_dir, fname)
            try:
                with open(full, "r") as f:
                    data = _json.load(f)
                uri = (
                    data.get("connectionInfo", {})
                        .get("connectionOptions", {})
                        .get("connectionString", "")
                )
                if not uri:
                    continue
                # Strip the password from the display name if present
                conn_name = data.get("name", os.path.splitext(fname)[0])
                if not conn_name or conn_name == os.path.splitext(fname)[0]:
                    conn_name = f"Compass: {uri.split('@')[-1].split('/')[0]}"
                found.append({
                    "type": "mongodb",
                    "name": f"Compass: {conn_name}",
                    "uri": uri,
                    "source": "compass",
                })
            except Exception:
                continue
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
    # ── NoSQL ──────────────────────────────────────────────────────────────
    "nosql": [
        {"id": "mongodb",       "name": "MongoDB",          "icon": "🍃", "driver": "pymongo",              "placeholder": "mongodb://localhost:27017"},
        {"id": "cosmosdb",      "name": "Azure Cosmos DB",  "icon": "🌐", "driver": "pymongo",              "placeholder": "mongodb://account.mongo.cosmos.azure.com:10255"},
        {"id": "redis",         "name": "Redis",            "icon": "🔴", "driver": "redis",                "placeholder": "redis://localhost:6379"},
        {"id": "cassandra",     "name": "Cassandra",        "icon": "🔮", "driver": "cassandra-driver",     "placeholder": "cassandra://localhost:9042"},
        {"id": "elasticsearch", "name": "Elasticsearch",   "icon": "🔍", "driver": "elasticsearch",        "placeholder": "http://localhost:9200"},
        {"id": "couchdb",       "name": "CouchDB",          "icon": "🛋️", "driver": "couchdb",              "placeholder": "http://admin:pass@localhost:5984"},
        {"id": "couchbase",     "name": "Couchbase",        "icon": "🪣", "driver": "couchbase",            "placeholder": "couchbase://localhost"},
        {"id": "dynamodb",      "name": "DynamoDB",         "icon": "📦", "driver": "boto3",                "placeholder": "dynamodb://us-east-1"},
        {"id": "hbase",         "name": "HBase",            "icon": "🗃️", "driver": "happybase",            "placeholder": "hbase://localhost:9090"},
        {"id": "neo4j",         "name": "Neo4j",            "icon": "🔴", "driver": "neo4j",                "placeholder": "bolt://localhost:7687"},
    ],
    # ── Relational — Major ─────────────────────────────────────────────────
    "relational_major": [
        {"id": "postgresql",    "name": "PostgreSQL",       "icon": "🐘", "driver": "psycopg2",             "placeholder": "postgresql://user:pass@localhost:5432/db"},
        {"id": "mysql",         "name": "MySQL",            "icon": "🐬", "driver": "mysql-connector",      "placeholder": "mysql+mysqlconnector://user:pass@localhost:3306/db"},
        {"id": "mariadb",       "name": "MariaDB",          "icon": "🐬", "driver": "mysql-connector",      "placeholder": "mysql+mysqlconnector://user:pass@localhost:3306/db"},
        {"id": "sqlite",        "name": "SQLite",           "icon": "📄", "driver": "built-in",             "placeholder": "/path/to/database.db"},
        {"id": "oracle",        "name": "Oracle",           "icon": "🏢", "driver": "cx_Oracle",            "placeholder": "oracle+cx_oracle://user:pass@localhost:1521/orcl"},
        {"id": "sqlserver",     "name": "SQL Server",       "icon": "🔷", "driver": "pyodbc",               "placeholder": "mssql+pyodbc://user:pass@localhost/db?driver=ODBC+Driver+17"},
        {"id": "db2",           "name": "IBM DB2",          "icon": "💙", "driver": "ibm_db",               "placeholder": "db2+ibm_db://user:pass@localhost:50000/db"},
    ],
    # ── Relational — Cloud ─────────────────────────────────────────────────
    "relational_cloud": [
        {"id": "snowflake",     "name": "Snowflake",        "icon": "❄️", "driver": "snowflake-connector",  "placeholder": "snowflake://user:pass@account/db"},
        {"id": "bigquery",      "name": "Google BigQuery",  "icon": "🔵", "driver": "bigquery",             "placeholder": "bigquery://project/dataset"},
        {"id": "redshift",      "name": "Amazon Redshift",  "icon": "🔴", "driver": "psycopg2",             "placeholder": "redshift+psycopg2://user:pass@host:5439/db"},
        {"id": "aurora",        "name": "Amazon Aurora",    "icon": "🌟", "driver": "pymysql",              "placeholder": "mysql+pymysql://user:pass@cluster.us-east-1.rds.amazonaws.com/db"},
        {"id": "azure-sql",     "name": "Azure SQL",        "icon": "🟦", "driver": "pyodbc",               "placeholder": "mssql+pyodbc://user:pass@server.database.windows.net/db"},
        {"id": "cloudsql",      "name": "Google Cloud SQL", "icon": "☁️", "driver": "pymysql",              "placeholder": "mysql+pymysql://user:pass@/db?unix_socket=/cloudsql/project:region:instance"},
        {"id": "supabase",      "name": "Supabase",         "icon": "⚡", "driver": "psycopg2",             "placeholder": "postgresql://postgres:pass@db.project.supabase.co:5432/postgres"},
        {"id": "neon",          "name": "Neon",             "icon": "🌿", "driver": "psycopg2",             "placeholder": "postgresql://user:pass@ep-xxx.us-east-1.aws.neon.tech/neondb"},
        {"id": "planetscale",   "name": "PlanetScale",      "icon": "🪐", "driver": "pymysql",              "placeholder": "mysql+pymysql://user:pass@host.aws.connect.psdb.cloud/db?ssl_ca=..."},
        {"id": "tidb",          "name": "TiDB",             "icon": "🏺", "driver": "pymysql",              "placeholder": "mysql+pymysql://user:pass@gateway.tidbcloud.com:4000/db"},
    ],
    # ── Relational — Other ─────────────────────────────────────────────────
    "relational_other": [
        {"id": "cockroachdb",   "name": "CockroachDB",      "icon": "🪳", "driver": "psycopg2",             "placeholder": "cockroachdb://user:pass@localhost:26257/db"},
        {"id": "yugabytedb",    "name": "YugabyteDB",       "icon": "🌍", "driver": "psycopg2",             "placeholder": "postgresql://yugabyte:pass@localhost:5433/yugabyte"},
        {"id": "firebird",      "name": "Firebird",         "icon": "🔥", "driver": "fdb",                  "placeholder": "firebird+fdb://user:pass@localhost/db"},
        {"id": "informix",      "name": "Informix",         "icon": "ℹ️", "driver": "ibm_db",               "placeholder": "informix+ibm_db://user:pass@localhost:9088/db"},
        {"id": "sybase",        "name": "Sybase ASE",       "icon": "🔶", "driver": "pyodbc",               "placeholder": "sybase+pyodbc://user:pass@server/db"},
        {"id": "h2",            "name": "H2 Database",      "icon": "🅗",  "driver": "jaydebeapi",           "placeholder": "h2://localhost/~/test"},
        {"id": "derby",         "name": "Apache Derby",     "icon": "🦆", "driver": "jaydebeapi",           "placeholder": "derby://localhost:1527/db"},
        {"id": "singlestore",   "name": "SingleStore",      "icon": "🟡", "driver": "pymysql",              "placeholder": "mysql+pymysql://user:pass@svc-xxx.svc.singlestore.com:3306/db"},
    ],
    # ── Analytical ─────────────────────────────────────────────────────────
    "analytical": [
        {"id": "clickhouse",    "name": "ClickHouse",       "icon": "🖱️", "driver": "clickhouse-driver",    "placeholder": "clickhouse+native://user:pass@localhost:9000/db"},
        {"id": "duckdb",        "name": "DuckDB",           "icon": "🦆", "driver": "duckdb",               "placeholder": "/path/to/file.duckdb"},
        {"id": "vertica",       "name": "Vertica",          "icon": "📈", "driver": "vertica-python",       "placeholder": "vertica+vertica_python://user:pass@localhost:5433/db"},
        {"id": "teradata",      "name": "Teradata",         "icon": "🎯", "driver": "teradatasql",          "placeholder": "teradatasql://user:pass@localhost/db"},
        {"id": "greenplum",     "name": "Greenplum",        "icon": "🟢", "driver": "psycopg2",             "placeholder": "postgresql://user:pass@localhost:5432/db"},
        {"id": "trino",         "name": "Trino",            "icon": "🔺", "driver": "trino",                "placeholder": "trino://user@localhost:8080/catalog"},
        {"id": "presto",        "name": "Presto",           "icon": "🔺", "driver": "pyhive",               "placeholder": "presto://user@localhost:8080/catalog"},
        {"id": "hive",          "name": "Apache Hive",      "icon": "🐝", "driver": "pyhive",               "placeholder": "hive://user@localhost:10000/default"},
        {"id": "netezza",       "name": "Netezza",          "icon": "🧊", "driver": "pyodbc",               "placeholder": "netezza+pyodbc://user:pass@localhost/db"},
        {"id": "databricks",    "name": "Databricks",       "icon": "🧱", "driver": "databricks-sql",       "placeholder": "databricks://token:dapi...@workspace.azuredatabricks.net/sql/1.0/warehouses/..."},
    ],
    # ── Time Series ────────────────────────────────────────────────────────
    "timeseries": [
        {"id": "influxdb",      "name": "InfluxDB",         "icon": "📊", "driver": "influxdb-client",      "placeholder": "http://localhost:8086"},
        {"id": "timescaledb",   "name": "TimescaleDB",      "icon": "⏱️", "driver": "psycopg2",             "placeholder": "postgresql://user:pass@localhost:5432/db"},
        {"id": "questdb",       "name": "QuestDB",          "icon": "❓", "driver": "psycopg2",             "placeholder": "postgresql://admin:quest@localhost:8812/qdb"},
        {"id": "tdengine",      "name": "TDengine",         "icon": "📉", "driver": "taospy",               "placeholder": "taos://root:taosdata@localhost:6030/db"},
    ],
    # ── Embedded ───────────────────────────────────────────────────────────
    "embedded": [
        {"id": "leveldb",       "name": "LevelDB",          "icon": "📊", "driver": "plyvel",               "placeholder": "/path/to/leveldb/"},
        {"id": "rocksdb",       "name": "RocksDB",          "icon": "🪨", "driver": "python-rocksdb",       "placeholder": "/path/to/rocksdb/"},
    ],
}

# Flat list for dropdowns
ALL_DATABASES: List[Dict] = []
for _cat, _dbs in SUPPORTED_DATABASES.items():
    ALL_DATABASES.extend(_dbs)
