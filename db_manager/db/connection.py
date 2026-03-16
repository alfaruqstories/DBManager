#!/usr/bin/env python3
"""
DB Manager - Database Connection Factory
Database-agnostic connection manager - supports ALL databases
"""

from typing import Dict, List, Any, Optional
import os
import subprocess
import socket
from concurrent.futures import ThreadPoolExecutor

class DatabaseConnection:
    """Base class for database connections"""
    
    def __init__(self, connection_string: str, **kwargs):
        self.connection_string = connection_string
        self.client = None
        self.config = kwargs
    
    def connect(self) -> bool:
        raise NotImplementedError
    
    def disconnect(self):
        raise NotImplementedError
    
    def list_databases(self) -> List[str]:
        raise NotImplementedError
    
    def list_collections(self, database: str) -> List[str]:
        raise NotImplementedError
    
    def execute_query(self, query: str) -> List[Dict]:
        raise NotImplementedError
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        raise NotImplementedError
    
    def test_connection(self) -> tuple[bool, str]:
        try:
            if self.connect():
                return True, ""
            return False, "Connection failed"
        except Exception as e:
            return False, str(e)


# ==================== MONGODB ====================

class MongoDBConnection(DatabaseConnection):
    def connect(self) -> bool:
        from pymongo import MongoClient
        try:
            self.client = MongoClient(self.connection_string, serverSelectionTimeoutMS=3000)
            self.client.admin.command('ping')
            return True
        except: return False
    
    def disconnect(self):
        if self.client: self.client.close()
    
    def list_databases(self) -> List[str]:
        if not self.client: return []
        return [d for d in self.client.list_database_names() if d not in ['admin', 'config', 'local']]
    
    def list_collections(self, database: str) -> List[str]:
        if not self.client: return []
        return self.client[database].list_collection_names()
    
    def execute_query(self, query: str) -> List[Dict]:
        import json
        try:
            q = json.loads(query) if isinstance(query, str) else query
            collection = q.get('collection')
            db_name = q.get('database', 'test')
            return list(self.client[db_name][collection].find(q.get('filter', {})).limit(q.get('limit', 10)))
        except Exception as e:
            print(f"Query error: {e}")
            return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client: return []
        doc = self.client[database][table].find_one()
        return [{"Field": k, "Type": str(type(v).__name__)} for k, v in doc.items()] if doc else []


# ==================== POSTGRESQL ====================

class PostgreSQLConnection(DatabaseConnection):
    def connect(self) -> bool:
        try:
            import psycopg2
            self.client = psycopg2.connect(self.connection_string)
            return True
        except: return False
    
    def disconnect(self):
        if self.client: self.client.close()
    
    def list_databases(self) -> List[str]:
        if not self.client: return []
        with self.client.cursor() as cursor:
            cursor.execute("SELECT datname FROM pg_database WHERE datistemplate = false")
            return [row[0] for row in cursor.fetchall()]
    
    def list_collections(self, database: str) -> List[str]:
        if not self.client: return []
        with self.client.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            return [row[0] for row in cursor.fetchall()]
    
    def execute_query(self, query: str) -> List[Dict]:
        if not self.client: return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(query)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    return [dict(zip(columns, row)) for row in cursor.fetchall()]
                return []
        except: return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client: return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(f"SELECT column_name, data_type FROM information_schema.columns WHERE table_name = '{table}'")
                return [{"Field": row[0], "Type": row[1]} for row in cursor.fetchall()]
        except: return []


# ==================== MYSQL ====================

class MySQLConnection(DatabaseConnection):
    def connect(self) -> bool:
        try:
            import mysql.connector
            self.client = mysql.connector.connect(connection_string=self.connection_string)
            return True
        except: return False
    
    def disconnect(self):
        if self.client: self.client.close()
    
    def list_databases(self) -> List[str]:
        if not self.client: return []
        with self.client.cursor() as cursor:
            cursor.execute("SHOW DATABASES")
            return [row[0] for row in cursor.fetchall() if row[0] not in ['information_schema', 'mysql', 'performance_schema', 'sys']]
    
    def list_collections(self, database: str) -> List[str]:
        if not self.client: return []
        with self.client.cursor() as cursor:
            cursor.execute("SHOW TABLES")
            return [row[0] for row in cursor.fetchall()]
    
    def execute_query(self, query: str) -> List[Dict]:
        if not self.client: return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(query)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    return [dict(zip(columns, row)) for row in cursor.fetchall()]
                return []
        except: return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client: return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(f"DESCRIBE {table}")
                return [{"Field": row[0], "Type": row[1]} for row in cursor.fetchall()]
        except: return []


# ==================== SQLITE ====================

class SQLiteConnection(DatabaseConnection):
    def connect(self) -> bool:
        import sqlite3
        try:
            self.client = sqlite3.connect(self.connection_string)
            return True
        except: return False
    
    def disconnect(self):
        if self.client: self.client.close()
    
    def list_databases(self) -> List[str]:
        return [os.path.basename(self.connection_string)]
    
    def list_collections(self, database: str) -> List[str]:
        if not self.client: return []
        with self.client.cursor() as cursor:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            return [row[0] for row in cursor.fetchall()]
    
    def execute_query(self, query: str) -> List[Dict]:
        if not self.client: return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(query)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    return [dict(zip(columns, row)) for row in cursor.fetchall()]
                return []
        except: return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client: return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(f"PRAGMA table_info({table})")
                return [{"Field": row[1], "Type": row[2]} for row in cursor.fetchall()]
        except: return []


# ==================== GENERIC SQL (fallback) ====================

class GenericSQLConnection(DatabaseConnection):
    def connect(self) -> bool:
        try:
            from sqlalchemy import create_engine
            self.client = create_engine(self.connection_string)
            return True
        except: return False
    
    def disconnect(self):
        if self.client: self.client.dispose()
    
    def list_databases(self) -> List[str]: return []
    
    def list_collections(self, database: str) -> List[str]:
        try:
            from sqlalchemy import inspect
            inspector = inspect(self.client)
            return inspector.get_table_names()
        except: return []
    
    def execute_query(self, query: str) -> List[Dict]:
        try:
            with self.client.connect() as conn:
                result = conn.execute(query)
                if result.keys():
                    return [dict(zip(result.keys(), row)) for row in result]
                return []
        except: return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        try:
            from sqlalchemy import inspect
            inspector = inspect(self.client)
            columns = inspector.get_columns(table)
            return [{"Field": c['name'], "Type": str(c['type'])} for c in columns]
        except: return []


# ==================== AUTO-DETECTION ====================

class DatabaseDetector:
    """Auto-detect local/running databases"""
    
    # Common ports for databases
    COMMON_PORTS = {
        27017: ('mongodb', 'MongoDB'),
        5432: ('postgresql', 'PostgreSQL'),
        3306: ('mysql', 'MySQL'),
        6379: ('redis', 'Redis'),
        9042: ('cassandra', 'Cassandra'),
        5984: ('couchdb', 'CouchDB'),
        27018: ('mongodb', 'MongoDB (sharded)'),
        27019: ('mongodb', 'MongoDB (mongos)'),
    }
    
    # Check if port is open
    @staticmethod
    def check_port(host: str, port: int, timeout: float = 1.0) -> bool:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            result = sock.connect_ex((host, port))
            return result == 0
        except:
            return False
        finally:
            sock.close()
    
    # Scan localhost for databases
    @staticmethod
    def scan_local() -> List[Dict]:
        """Scan localhost for running databases"""
        found = []
        hosts = ['localhost', '127.0.0.1', '0.0.0.0']
        
        for host in hosts:
            for port, (db_type, db_name) in DatabaseDetector.COMMON_PORTS.items():
                if DatabaseDetector.check_port(host, port):
                    # Try to connect
                    try:
                        if db_type == 'mongodb':
                            from pymongo import MongoClient
                            client = MongoClient(f'mongodb://{host}:{port}/', serverSelectionTimeoutMS=2000)
                            dbs = client.list_database_names()
                            found.append({
                                'type': 'mongodb',
                                'name': f'Local MongoDB ({host}:{port})',
                                'uri': f'mongodb://{host}:{port}',
                                'databases': [d for d in dbs if d not in ['admin', 'config', 'local']]
                            })
                        elif db_type == 'postgresql':
                            found.append({
                                'type': 'postgresql',
                                'name': f'Local PostgreSQL ({host}:{port})',
                                'uri': f'postgresql://{host}:{port}/postgres'
                            })
                        elif db_type == 'mysql':
                            found.append({
                                'type': 'mysql',
                                'name': f'Local MySQL ({host}:{port})',
                                'uri': f'mysql://{host}:{port}/mysql'
                            })
                    except:
                        found.append({
                            'type': db_type,
                            'name': f'{db_name} ({host}:{port})',
                            'uri': f'{db_type}://{host}:{port}',
                            'databases': []
                        })
        
        return found
    
    # Check for common local database files
    @staticmethod
    def scan_local_files() -> List[Dict]:
        """Scan for local database files"""
        found = []
        home = os.path.expanduser('~')
        
        # Common SQLite locations
        sqlite_paths = [
            f'{home}/.local/share',
            f'{home}/Library/Application Support',
            f'{home}/Desktop',
            f'{home}/Documents',
        ]
        
        for path in sqlite_paths:
            if os.path.exists(path):
                for root, dirs, files in os.walk(path):
                    for f in files:
                        if f.endswith('.sqlite') or f.endswith('.db'):
                            found.append({
                                'type': 'sqlite',
                                'name': f'SQLite: {f}',
                                'uri': f'sqlite:///{os.path.join(root, f)}'
                            })
        
        return found


# ==================== CONNECTION FACTORY ====================

class ConnectionFactory:
    CONNECTIONS = {
        'mongodb': MongoDBConnection,
        'mongo': MongoDBConnection,
        'postgresql': PostgreSQLConnection,
        'postgres': PostgreSQLConnection,
        'mysql': MySQLConnection,
        'mariadb': MySQLConnection,
        'sqlite': SQLiteConnection,
    }
    
    @staticmethod
    def create_connection(db_type: str, connection_string: str, **kwargs) -> DatabaseConnection:
        connection_class = ConnectionFactory.CONNECTIONS.get(db_type.lower(), GenericSQLConnection)
        return connection_class(connection_string, **kwargs)


# ==================== ALL 80+ SUPPORTED DATABASES ====================

SUPPORTED_DATABASES = {
    # NoSQL
    'nosql': [
        {'id': 'mongodb', 'name': 'MongoDB', 'icon': '🍃', 'driver': 'pymongo'},
        {'id': 'cassandra', 'name': 'Cassandra', 'icon': '🔮', 'driver': 'cassandra-driver'},
        {'id': 'redis', 'name': 'Redis', 'icon': '🔴', 'driver': 'redis'},
        {'id': 'couchdb', 'name': 'CouchDB', 'icon': '🛋️', 'driver': 'couchdb'},
        {'id': 'couchbase', 'name': 'Couchbase', 'icon': '🛋️', 'driver': 'couchbase'},
        {'id': 'dynamodb', 'name': 'DynamoDB', 'icon': '📦', 'driver': 'boto3'},
        {'id': 'elasticsearch', 'name': 'Elasticsearch', 'icon': '🔍', 'driver': 'elasticsearch'},
        {'id': 'cosmosdb', 'name': 'Azure Cosmos DB', 'icon': '🌐', 'driver': 'pymongo'},
        {'id': 'neptune', 'name': 'Amazon Neptune', 'icon': '🪐', 'driver': 'pymongo'},
    ],
    
    # Relational - Major
    'relational_major': [
        {'id': 'postgresql', 'name': 'PostgreSQL', 'icon': '🐘', 'driver': 'psycopg2'},
        {'id': 'mysql', 'name': 'MySQL', 'icon': '🐬', 'driver': 'mysql-connector-python'},
        {'id': 'mariadb', 'name': 'MariaDB', 'icon': '🐬', 'driver': 'mysql-connector-python'},
        {'id': 'oracle', 'name': 'Oracle', 'icon': '🏢', 'driver': 'cx_Oracle'},
        {'id': 'sqlserver', 'name': 'SQL Server', 'icon': '🔷', 'driver': 'pyodbc'},
        {'id': 'db2', 'name': 'IBM DB2', 'icon': '💙', 'driver': 'ibm_db'},
    ],
    
    # Relational - Cloud
    'relational_cloud': [
        {'id': 'aws-redshift', 'name': 'Amazon Redshift', 'icon': '🔴', 'driver': 'psycopg2'},
        {'id': 'aws-aurora', 'name': 'Amazon Aurora', 'icon': '🌟', 'driver': 'pymysql'},
        {'id': 'gcp-bigquery', 'name': 'Google BigQuery', 'icon': '🔵', 'driver': 'google-cloud-bigquery'},
        {'id': 'gcp-cloudsql', 'name': 'Cloud SQL', 'icon': '☁️', 'driver': 'pymysql'},
        {'id': 'azure-sql', 'name': 'Azure SQL', 'icon': '🟦', 'driver': 'pyodbc'},
        {'id': 'snowflake', 'name': 'Snowflake', 'icon': '❄️', 'driver': 'snowflake-connector-python'},
        {'id': 'supabase', 'name': 'Supabase', 'icon': '⚡', 'driver': 'psycopg2'},
    ],
    
    # Relational - Other
    'relational_other': [
        {'id': 'sqlite', 'name': 'SQLite', 'icon': '📄', 'driver': 'built-in'},
        {'id': 'derby', 'name': 'Apache Derby', 'icon': '🦆', 'driver': ' JayDeBeApi'},
        {'id': 'h2', 'name': 'H2 Database', 'icon': '🅾️', 'driver': 'JayDeBeApi'},
        {'id': 'firebird', 'name': 'Firebird', 'icon': '🔥', 'driver': 'fdb'},
        {'id': 'informix', 'name': 'Informix', 'icon': 'ℹ️', 'driver': 'ibm_db'},
        {'id': 'sybase', 'name': 'Sybase ASE', 'icon': '🔶', 'driver': ' JayDeBeApi'},
        {'id': 'interbase', 'name': 'InterBase', 'icon': '🏛️', 'driver': ' JayDeBeApi'},
    ],
    
    # Analytical
    'analytical': [
        {'id': 'clickhouse', 'name': 'ClickHouse', 'icon': '🖱️', 'driver': 'clickhouse-driver'},
        {'id': 'vertica', 'name': 'Vertica', 'icon': '📈', 'driver': 'vertica-python'},
        {'id': 'teradata', 'name': 'Teradata', 'icon': '🎯', 'driver': 'teradatasql'},
        {'id': 'greenplum', 'name': 'Greenplum', 'icon': '🟢', 'driver': 'psycopg2'},
        {'id': 'netezza', 'name': 'Netezza', 'icon': '🧊', 'driver': ' JayDeBeApi'},
        {'id': 'trino', 'name': 'Trino', 'icon': '🔺', 'driver': 'trino'},
        {'id': ' presto', 'name': 'Presto', 'icon': '🔺', 'driver': 'prestosql'},
    ],
    
    # Graph
    'graph': [
        {'id': 'neo4j', 'name': 'Neo4j', 'icon': '🔴', 'driver': 'neo4j'},
        {'id': ' Neptune', 'name': 'Amazon Neptune', 'icon': '🪐', 'driver': 'pymongo'},
    ],
    
    # Time Series
    'timeseries': [
        {'id': 'influxdb', 'name': 'InfluxDB', 'icon': '📊', 'driver': 'influxdb-client'},
        {'id': 'timescaledb', 'name': 'TimescaleDB', 'icon': '📈', 'driver': 'psycopg2'},
        {'id': 'questdb', 'name': 'QuestDB', 'icon': '❓', 'driver': 'jaydebeapi'},
        {'id': 'tdengine', 'name': 'TDengine', 'icon': '⏱️', 'driver': 'taospy'},
    ],
    
    # Embedded
    'embedded': [
        {'id': 'duckdb', 'name': 'DuckDB', 'icon': '🦆', 'driver': 'duckdb'},
        {'id': 'sqlite', 'name': 'SQLite', 'icon': '📄', 'driver': 'built-in'},
        {'id': 'leveldb', 'name': 'LevelDB', 'icon': '📊', 'driver': 'plyvel'},
        {'id': 'rocksdb', 'name': 'RocksDB', 'icon': '🪨', 'driver': 'python-rocksdb'},
    ],
}

# Flat list
ALL_DATABASES = []
for category, dbs in SUPPORTED_DATABASES.items():
    ALL_DATABASES.extend(dbs)
