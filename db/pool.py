#!/usr/bin/env python3
"""
Connection Pool — keeps database connections alive between API calls.
Keyed by conn_id. Auto-reconnects if a connection was dropped.
Supports SSH tunnels via sshtunnel + paramiko.
"""

import threading
from typing import Dict, Optional, Any
from .connection import DatabaseConnection, ConnectionFactory


# Default ports per DB type — used when URI omits the port
_DEFAULT_PORTS = {
    "mongodb": 27017, "mongo": 27017,
    "postgresql": 5432, "postgres": 5432,
    "mysql": 3306, "mariadb": 3306,
    "redis": 6379,
    "mssql": 1433, "sqlserver": 1433,
}


def _parse_uri_host_port(db_type: str, uri: str):
    """Extract (host, port) from a DB URI. Returns (None, None) if unable."""
    try:
        from urllib.parse import urlparse
        parsed = urlparse(uri)
        host = parsed.hostname
        port = parsed.port or _DEFAULT_PORTS.get(db_type.lower(), 5432)
        return host, port
    except Exception:
        return None, None


def _rewrite_uri_host_port(uri: str, new_host: str, new_port: int) -> str:
    """Replace the host:port in a URI with new_host:new_port."""
    try:
        from urllib.parse import urlparse, urlunparse
        parsed = urlparse(uri)
        # Rebuild netloc: [user:pass@]new_host:new_port
        userinfo = ""
        if parsed.username:
            userinfo = parsed.username
            if parsed.password:
                userinfo += f":{parsed.password}"
            userinfo += "@"
        new_netloc = f"{userinfo}{new_host}:{new_port}"
        rewritten = urlunparse((
            parsed.scheme, new_netloc, parsed.path,
            parsed.params, parsed.query, parsed.fragment
        ))
        return rewritten
    except Exception:
        return uri


def _start_ssh_tunnel(ssh_cfg: Dict, remote_host: str, remote_port: int):
    """
    Start an SSH tunnel to remote_host:remote_port via the SSH bastion.
    Returns (tunnel_object, local_port) or raises on failure.
    """
    try:
        from sshtunnel import SSHTunnelForwarder
    except ImportError:
        raise RuntimeError(
            "SSH tunneling requires the 'sshtunnel' and 'paramiko' packages.\n"
            "Install with: pip install sshtunnel paramiko"
        )

    ssh_host = ssh_cfg.get("host", "")
    ssh_port = int(ssh_cfg.get("port", 22))
    ssh_user = ssh_cfg.get("user", "")
    key_path = ssh_cfg.get("key_path", "").strip()
    password = ssh_cfg.get("password", "").strip()

    if not ssh_host:
        raise ValueError("SSH host is required")

    kwargs = {
        "ssh_username": ssh_user or None,
        "remote_bind_address": (remote_host, remote_port),
        "ssh_port": ssh_port,
    }

    if key_path:
        # Expand ~ in key path
        kwargs["ssh_pkey"] = os.path.expanduser(key_path)
    elif password:
        kwargs["ssh_password"] = password
    # else: rely on SSH agent / default key at ~/.ssh/id_rsa

    tunnel = SSHTunnelForwarder(ssh_host, **kwargs)
    tunnel.start()
    return tunnel, tunnel.local_bind_port


import os


class ConnectionPool:
    """
    Manages a pool of live DatabaseConnection objects.
    Thread-safe: uses a lock for all mutations.
    Supports SSH tunnels — tunnels are tracked alongside connections.
    """

    def __init__(self):
        self._pool: Dict[str, DatabaseConnection] = {}
        self._tunnels: Dict[str, Any] = {}  # conn_id -> SSHTunnelForwarder
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get(self, conn_data: dict) -> DatabaseConnection:
        """
        Return a live connection for the given conn_data dict.
        conn_data must contain: {id, type, uri}
        Optional: {ssh: {enabled, host, port, user, key_path, password}}

        If the connection doesn't exist or has dropped, it connects/reconnects.
        Raises on connection failure.
        """
        conn_id: str = conn_data["id"]
        db_type: str = conn_data["type"]
        uri: str = conn_data["uri"]
        ssh_cfg: Optional[Dict] = conn_data.get("ssh") or None

        with self._lock:
            existing = self._pool.get(conn_id)

        if existing is not None and self._is_alive(existing):
            return existing

        # Determine effective URI (may be rewritten for SSH tunnel)
        effective_uri = uri

        if ssh_cfg and ssh_cfg.get("enabled"):
            remote_host, remote_port = _parse_uri_host_port(db_type, uri)
            if remote_host:
                # Stop any existing tunnel for this conn_id
                self._stop_tunnel(conn_id)
                tunnel, local_port = _start_ssh_tunnel(ssh_cfg, remote_host, remote_port)
                with self._lock:
                    self._tunnels[conn_id] = tunnel
                effective_uri = _rewrite_uri_host_port(uri, "127.0.0.1", local_port)

        # Need to create / reconnect
        conn = ConnectionFactory.create(db_type, effective_uri)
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
        """Close and remove a specific connection (and its SSH tunnel if any)."""
        with self._lock:
            conn = self._pool.pop(conn_id, None)
        if conn is not None:
            try:
                conn.disconnect()
            except Exception:
                pass
        self._stop_tunnel(conn_id)

    def close_all(self):
        """Close all connections and SSH tunnels in the pool."""
        with self._lock:
            items = list(self._pool.items())
            self._pool.clear()
            tunnel_ids = list(self._tunnels.keys())
        for conn_id, conn in items:
            try:
                conn.disconnect()
            except Exception:
                pass
        for conn_id in tunnel_ids:
            self._stop_tunnel(conn_id)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _stop_tunnel(self, conn_id: str):
        """Stop and remove the SSH tunnel for a connection, if any."""
        with self._lock:
            tunnel = self._tunnels.pop(conn_id, None)
        if tunnel is not None:
            try:
                tunnel.stop()
            except Exception:
                pass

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
