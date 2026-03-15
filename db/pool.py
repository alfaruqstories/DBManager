#!/usr/bin/env python3
"""
Connection Pool — keeps database connections alive between API calls.
Keyed by conn_id. Auto-reconnects if a connection was dropped.
"""

import threading
from typing import Dict, Optional
from .connection import DatabaseConnection, ConnectionFactory


class ConnectionPool:
    """
    Manages a pool of live DatabaseConnection objects.
    Thread-safe: uses a lock for all mutations.
    """

    def __init__(self):
        self._pool: Dict[str, DatabaseConnection] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get(self, conn_data: dict) -> DatabaseConnection:
        """
        Return a live connection for the given conn_data dict.
        conn_data must contain: {id, type, uri}

        If the connection doesn't exist or has dropped, it connects/reconnects.
        Raises on connection failure.
        """
        conn_id: str = conn_data["id"]
        db_type: str = conn_data["type"]
        uri: str = conn_data["uri"]

        with self._lock:
            existing = self._pool.get(conn_id)

        if existing is not None and self._is_alive(existing):
            return existing

        # Need to create / reconnect
        conn = ConnectionFactory.create(db_type, uri)
        conn.connect()  # raises on failure

        with self._lock:
            # Close any stale connection we replaced
            old = self._pool.get(conn_id)
            if old is not None:
                try:
                    old.disconnect()
                except Exception:
                    pass
            self._pool[conn_id] = conn

        return conn

    def close(self, conn_id: str):
        """Close and remove a specific connection."""
        with self._lock:
            conn = self._pool.pop(conn_id, None)
        if conn is not None:
            try:
                conn.disconnect()
            except Exception:
                pass

    def close_all(self):
        """Close all connections in the pool."""
        with self._lock:
            items = list(self._pool.items())
            self._pool.clear()
        for conn_id, conn in items:
            try:
                conn.disconnect()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _is_alive(conn: DatabaseConnection) -> bool:
        """
        Quick liveness check without reconnecting.
        Returns False if the connection object reports not connected.
        """
        try:
            if not conn.is_connected:
                return False
            return True
        except Exception:
            return False
