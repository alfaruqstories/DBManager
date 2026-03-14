#!/usr/bin/env python3
"""
DB Manager - Database Connection Factory
Database-agnostic connection manager
"""

from typing import Dict, List, Any, Optional
import os

class DatabaseConnection:
    """Base class for database connections"""
    
    def __init__(self, connection_string: str):
        self.connection_string = connection_string
        self.client = None
    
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
        # MongoDB query execution
        # query format: {"collection": "users", "filter": {}, "limit": 10}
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
        # For MongoDB, schema is dynamic - return sample document
        if not self.client:
            return []
        
        doc = self.client[database][table].find_one()
        if doc:
            return [{"field": k, "type": str(type(v).__name__)} for k, v in doc.items()]
        return []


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
        # In PostgreSQL, these are tables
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
                return [{"field": row[0], "type": row[1]} for row in cursor.fetchall()]
        except:
            return []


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
        # In MySQL, these are tables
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
                return [{"field": row[0], "type": row[1]} for row in cursor.fetchall()]
        except:
            return []


class SQLiteConnection(DatabaseConnection):
    """SQLite connection handler"""
    
    def connect(self) -> bool:
        import sqlite3
        try:
            # For file-based SQLite
            self.client = sqlite3.connect(self.connection_string)
            return True
        except:
            return False
    
    def disconnect(self):
        if self.client:
            self.client.close()
    
    def list_databases(self) -> List[str]:
        # SQLite is file-based, returns the file itself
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
                return [{"field": row[1], "type": row[2]} for row in cursor.fetchall()]
        except:
            return []


class ConnectionFactory:
    """Factory to create database connections"""
    
    @staticmethod
    def create_connection(db_type: str, connection_string: str) -> DatabaseConnection:
        """Create a database connection based on type"""
        
        connections = {
            'mongodb': MongoDBConnection,
            'postgresql': PostgreSQLConnection,
            'postgres': PostgreSQLConnection,
            'mysql': MySQLConnection,
            'sqlite': SQLiteConnection,
        }
        
        connection_class = connections.get(db_type.lower(), MongoDBConnection)
        return connection_class(connection_string)


# Supported databases
SUPPORTED_DATABASES = [
    {'id': 'mongodb', 'name': 'MongoDB', 'icon': '🍃'},
    {'id': 'postgresql', 'name': 'PostgreSQL', 'icon': '🐘'},
    {'id': 'mysql', 'name': 'MySQL', 'icon': '🐬'},
    {'id': 'sqlite', 'name': 'SQLite', 'icon': '📄'},
]
