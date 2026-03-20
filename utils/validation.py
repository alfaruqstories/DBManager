#!/usr/bin/env python3
"""
Input validation utilities for DB Manager.
Prevents SQL/NoSQL injection by validating identifiers and queries.
"""

import re
from typing import Optional


VALID_IDENTIFIER_PATTERN = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_\.]*$')
MAX_IDENTIFIER_LENGTH = 128


def validate_identifier(value: str, name: str = "identifier") -> tuple[bool, Optional[str]]:
    """
    Validate a table/collection/database name.
    Returns (is_valid, error_message).
    """
    if not value:
        return False, f"{name} cannot be empty"
    
    if len(value) > MAX_IDENTIFIER_LENGTH:
        return False, f"{name} too long (max {MAX_IDENTIFIER_LENGTH})"
    
    if not VALID_IDENTIFIER_PATTERN.match(value):
        return False, f"Invalid {name}: contains forbidden characters. Use only letters, numbers, underscores, and dots"
    
    dangerous = ['DROP', 'DELETE', 'INSERT', 'UPDATE', 'ALTER', 'CREATE', 'TRUNCATE', '--', '/*', '*/', ';', 'UNION', 'EXEC', 'EXECUTE']
    upper = value.upper()
    for d in dangerous:
        if d in upper:
            return False, f"Invalid {name}: contains forbidden keyword '{d}'"
    
    return True, None


def validate_where_clause(where: str) -> tuple[bool, Optional[str]]:
    """
    Validate a raw WHERE clause for SQL injection.
    This is a basic check - the real protection is using parameterized queries.
    """
    if not where:
        return True, None
    
    if len(where) > 4096:
        return False, "WHERE clause too long"
    
    dangerous_patterns = [
        r';\s*\w+',           # semicolon followed by statement
        r'--',                  # SQL comment
        r'/\*',                # block comment start
        r'\bUNION\b',          # UNION injection
        r'\bEXEC\b',           # EXEC/EXECUTE
        r'\bINTO\s+OUTFILE\b', # file write
        r'\bLOAD_FILE\b',       # file read
        r'\bSLEEP\s*\(',       # time-based injection
        r'\bBENCHMARK\s*\(',   # time-based injection
    ]
    
    for pattern in dangerous_patterns:
        if re.search(pattern, where, re.IGNORECASE):
            return False, f"Forbidden pattern in WHERE clause: {pattern}"
    
    return True, None


def validate_limit_offset(limit: int, offset: int) -> tuple[bool, Optional[str]]:
    """Validate pagination parameters."""
    if limit < 1 or limit > 10000:
        return False, "Limit must be between 1 and 10000"
    if offset < 0:
        return False, "Offset cannot be negative"
    return True, None


def validate_connection_name(name: str) -> tuple[bool, Optional[str]]:
    """Validate a connection name."""
    if not name or not name.strip():
        return False, "Connection name cannot be empty"
    if len(name) > 256:
        return False, "Connection name too long"
    return True, None


def validate_uri(uri: str) -> tuple[bool, Optional[str]]:
    """Basic URI validation."""
    if not uri or not uri.strip():
        return False, "URI cannot be empty"
    if len(uri) > 4096:
        return False, "URI too long"
    return True, None
