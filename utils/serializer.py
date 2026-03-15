#!/usr/bin/env python3
"""
Serializer — converts pymongo / SQLAlchemy results into JSON-safe Python objects.
Does NOT import bson; detects ObjectId by type name to avoid hard dependency.
"""

from datetime import datetime, date
from decimal import Decimal
from typing import Any, List


def make_serializable(obj: Any) -> Any:
    """
    Recursively convert obj to a JSON-serializable form.

    Rules:
      ObjectId (any type whose name is 'ObjectId')  -> str
      datetime / date                               -> isoformat() str
      Decimal                                       -> float
      bytes                                         -> "(binary)"
      dict                                          -> recurse values
      list / tuple / set                            -> recurse elements -> list
      None, bool, int, float, str                   -> pass through
      anything else                                 -> str()
    """
    # Pass-through primitives
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj

    # ObjectId — detected by class name, no bson import required
    if type(obj).__name__ == "ObjectId":
        return str(obj)

    # Dates / times
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()

    # Decimal
    if isinstance(obj, Decimal):
        return float(obj)

    # Bytes / bytearray
    if isinstance(obj, (bytes, bytearray)):
        return "(binary)"

    # Mappings
    if isinstance(obj, dict):
        return {str(k): make_serializable(v) for k, v in obj.items()}

    # Sequences
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [make_serializable(item) for item in obj]

    # Fallback
    try:
        import json
        json.dumps(obj)  # test if already serializable
        return obj
    except (TypeError, ValueError):
        return str(obj)


def serialize_results(results: List[Any]) -> List[Any]:
    """Apply make_serializable to every element of a list."""
    return [make_serializable(r) for r in results]
