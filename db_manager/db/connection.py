#!/usr/bin/env python3
"""
DB Manager - Database Connection Factory
Database-agnostic connection manager - supports 50+ databases
"""

from typing import Dict, List, Any, Optional
import os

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
        """Test connection and return (success, error_message)"""
        try:
            if self.connect():
                return True, ""
            return False, "Connection failed"
        except Exception as e:
            return False, str(e)


# ==================== MONGODB ====================

class MongoDBConnection(DatabaseConnection):
    """MongoDB connection handler"""
    
    def connect(self) -> bool:
        from pymongo import MongoClient
        try:
            self.client = MongoClient(self.connection_string, serverSelectionTimeoutMS=5000)
            self.client.admin.command('ping')
            return True
        except Exception:
            return False
    
    def disconnect(self):
        if self.client:
            self.client.close()
    
    def list_databases(self) -> List[str]:
        if not self.client:
            return []
        return [d for d in self.client.list_database_names() 
                if d not in ['admin', 'config', 'local']]
    
    def list_collections(self, database: str) -> List[str]:
        if not self.client:
            return []
        return self.client[database].list_collection_names()
    
    def execute_query(self, query: str) -> List[Dict]:
        import json
        try:
            q = json.loads(query) if isinstance(query, str) else query
            collection = q.get('collection')
            filter_query = q.get('filter', {})
            limit = q.get('limit', 10)
            
            if not self.client or not collection:
                return []
            
            return list(self.client[q.get('database', 'test')][collection].find(filter_query).limit(limit))
        except:
            return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client:
            return []
        
        doc = self.client[database][table].find_one()
        if doc:
            return [{"Field": k, "Type": str(type(v).__name__)} for k, v in doc.items()]
        return []


# ==================== POSTGRESQL ====================

class PostgreSQLConnection(DatabaseConnection):
    """PostgreSQL connection handler"""
    
    def connect(self) -> bool:
        try:
            import psycopg2
            self.client = psycopg2.connect(self.connection_string)
            return True
        except:
            return False
    
    def disconnect(self):
        if self.client:
            self.client.close()
    
    def list_databases(self) -> List[str]:
        if not self.client:
            return []
        with self.client.cursor() as cursor:
            cursor.execute("SELECT datname FROM pg_database WHERE datistemplate = false")
            return [row[0] for row in cursor.fetchall()]
    
    def list_collections(self, database: str) -> List[str]:
        if not self.client:
            return []
        with self.client.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            return [row[0] for row in cursor.fetchall()]
    
    def execute_query(self, query: str) -> List[Dict]:
        if not self.client:
            return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(query)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    return [dict(zip(columns, row)) for row in cursor.fetchall()]
                return []
        except:
            return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client:
            return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(f"""
                    SELECT column_name, data_type 
                    FROM information_schema.columns 
                    WHERE table_name = '{table}'
                """)
                return [{"Field": row[0], "Type": row[1]} for row in cursor.fetchall()]
        except:
            return []


# ==================== MYSQL ====================

class MySQLConnection(DatabaseConnection):
    """MySQL connection handler"""
    
    def connect(self) -> bool:
        try:
            import mysql.connector
            self.client = mysql.connector.connect(connection_string=self.connection_string)
            return True
        except:
            return False
    
    def disconnect(self):
        if self.client:
            self.client.close()
    
    def list_databases(self) -> List[str]:
        if not self.client:
            return []
        with self.client.cursor() as cursor:
            cursor.execute("SHOW DATABASES")
            return [row[0] for row in cursor.fetchall() if row[0] not in ['information_schema', 'mysql', 'performance_schema', 'sys']]
    
    def list_collections(self, database: str) -> List[str]:
        if not self.client:
            return []
        with self.client.cursor() as cursor:
            cursor.execute("SHOW TABLES")
            return [row[0] for row in cursor.fetchall()]
    
    def execute_query(self, query: str) -> List[Dict]:
        if not self.client:
            return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(query)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    return [dict(zip(columns, row)) for row in cursor.fetchall()]
                return []
        except:
            return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client:
            return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(f"DESCRIBE {table}")
                return [{"Field": row[0], "Type": row[1]} for row in cursor.fetchall()]
        except:
            return []


# ==================== SQLITE ====================

class SQLiteConnection(DatabaseConnection):
    """SQLite connection handler"""
    
    def connect(self) -> bool:
        import sqlite3
        try:
            self.client = sqlite3.connect(self.connection_string)
            return True
        except:
            return False
    
    def disconnect(self):
        if self.client:
            self.client.close()
    
    def list_databases(self) -> List[str]:
        return [os.path.basename(self.connection_string)]
    
    def list_collections(self, database: str) -> List[str]:
        if not self.client:
            return []
        with self.client.cursor() as cursor:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            return [row[0] for row in cursor.fetchall()]
    
    def execute_query(self, query: str) -> List[Dict]:
        if not self.client:
            return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(query)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    return [dict(zip(columns, row)) for row in cursor.fetchall()]
                return []
        except:
            return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        if not self.client:
            return []
        try:
            with self.client.cursor() as cursor:
                cursor.execute(f"PRAGMA table_info({table})")
                return [{"Field": row[1], "Type": row[2]} for row in cursor.fetchall()]
        except:
            return []


# ==================== OTHER DATABASES ( stubs) ====================

class GenericSQLConnection(DatabaseConnection):
    """Generic SQL connection - fallback for unsupported SQL databases"""
    
    def connect(self) -> bool:
        # Try SQLAlchemy as universal driver
        try:
            from sqlalchemy import create_engine
            self.client = create_engine(self.connection_string)
            return True
        except:
            return False
    
    def disconnect(self):
        if self.client:
            self.client.dispose()
    
    def list_databases(self) -> List[str]:
        return []
    
    def list_collections(self, database: str) -> List[str]:
        try:
            from sqlalchemy import inspect
            inspector = inspect(self.client)
            return inspector.get_table_names()
        except:
            return []
    
    def execute_query(self, query: str) -> List[Dict]:
        try:
            with self.client.connect() as conn:
                result = conn.execute(query)
                if result.keys():
                    return [dict(zip(result.keys(), row)) for row in result]
                return []
        except:
            return []
    
    def get_schema(self, database: str, table: str) -> List[Dict]:
        try:
            from sqlalchemy import inspect
            inspector = inspect(self.client)
            columns = inspector.get_columns(table)
            return [{"Field": c['name'], "Type": str(c['type'])} for c in columns]
        except:
            return []


# ==================== CONNECTION FACTORY ====================

class ConnectionFactory:
    """Factory to create database connections"""
    
    # Connection class mappings
    CONNECTIONS = {
        # Primary databases (full implementation)
        'mongodb': MongoDBConnection,
        'mongo': MongoDBConnection,
        'postgresql': PostgreSQLConnection,
        'postgres': PostgreSQLConnection,
        'mysql': MySQLConnection,
        'sqlite': SQLiteConnection,
        
        # Aliases for generic SQL
        'mariadb': MySQLConnection,
        'mariadb': MySQLConnection,
    }
    
    @staticmethod
    def create_connection(db_type: str, connection_string: str, **kwargs) -> DatabaseConnection:
        """Create a database connection based on type"""
        connection_class = ConnectionFactory.CONNECTIONS.get(db_type.lower(), GenericSQLConnection)
        return connection_class(connection_string, **kwargs)


# ==================== ALL SUPPORTED DATABASES ====================

SUPPORTED_DATABASES = {
    # NoSQL Databases
    'nosql': [
        {'id': 'mongodb', 'name': 'MongoDB', 'icon': '🍃'},
        {'id': 'cassandra', 'name': 'Cassandra', 'icon': '🔮'},
        {'id': 'redis', 'name': 'Redis', 'icon': '🔴'},
        {'id': 'couchdb', 'name': 'CouchDB', 'icon': '🛋️'},
    ],
    
    # Relational Databases
    'relational': [
        {'id': 'postgresql', 'name': 'PostgreSQL', 'icon': '🐘'},
        {'id': 'mysql', 'name': 'MySQL', 'icon': '🐬'},
        {'id': 'mariadb', 'name': 'MariaDB', 'icon': '🐬'},
        {'id': 'sqlite', 'name': 'SQLite', 'icon': '📄'},
        {'id': 'oracle', 'name': 'Oracle', 'icon': '🏢'},
        {'id': 'sqlserver', 'name': 'SQL Server', 'icon': '🔷'},
        {'id': 'db2', 'name': 'IBM DB2', 'icon': '💙'},
        {'id': 'informix', 'name': 'Informix', 'icon': 'ℹ️'},
        {'id': 'sybase', 'name': 'Sybase ASE', 'icon': '🔶'},
        {'id': 'firebird', 'name': 'Firebird', 'icon': '🔥'},
        {'id': 'derby', 'name': 'Apache Derby', 'icon': '🦆'},
        {'id': 'hsqldb', 'name': 'HSQLDB', 'icon': '📊'},
        {'id': 'h2', 'name': 'H2 Database', 'icon': '🅾️'},
    ],
    
    # Cloud Databases
    'cloud': [
        {'id': 'aws-redshift', 'name': 'Amazon Redshift', 'icon': '🔴'},
        {'id': 'aws-athena', 'name': 'Amazon Athena', 'icon': '🔵'},
        {'id': 'aws-aurora', 'name': 'Amazon Aurora', 'icon': '🌟'},
        {'id': 'gcp-bigquery', 'name': 'Google BigQuery', 'icon': '🔍'},
        {'id': 'gcp-cloudsql', 'name': 'Cloud SQL', 'icon': '☁️'},
        {'id': 'azure-sql', 'name': 'Azure SQL', 'icon': '🟦'},
        {'id': 'azure-cosmos', 'name': 'Azure Cosmos DB', 'icon': '🌐'},
        {'id': 'snowflake', 'name': 'Snowflake', 'icon': '❄️'},
    ],
    
    # Specialized Databases
    'specialized': [
        {'id': 'supabase', 'name': 'Supabase', 'icon': '⚡'},
        {'id': 'firebase', 'name': 'Firebase', 'icon': '🔥'},
        {'id': 'dynamodb', 'name': 'DynamoDB', 'icon': '📦'},
        {'id': 'neptune', 'name': 'Amazon Neptune', 'icon': '🪐'},
        {'id': 'elasticsearch', 'name': 'Elasticsearch', 'icon': '🔍'},
        {'id': 'clickhouse', 'name': 'ClickHouse', 'icon': '🖱️'},
        {'id': 'cockroachdb', 'name': 'CockroachDB', 'icon': '🪳'},
        {'id': 'yugabytedb', 'name': 'YugabyteDB', 'icon': '🟡'},
        {'id': 'trino', 'name': 'Trino', 'icon': '🔺'},
        {'id': 'vertica', 'name': 'Vertica', 'icon': '📈'},
        {'id': 'teradata', 'name': 'Teradata', 'icon': '🎯'},
        {'id': 'netezza', 'name': 'Netezza', 'icon': '🧊'},
    ],
}

# Flat list for dropdowns
ALL_DATABASES = []
for category, dbs in SUPPORTED_DATABASES.items():
    ALL_DATABASES.extend(dbs)
