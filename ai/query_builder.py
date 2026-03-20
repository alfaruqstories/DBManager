#!/usr/bin/env python3
"""
ai/query_builder.py — Natural language to database query via OpenAI-compatible API.
Works with OpenAI, Ollama, or any API that speaks the OpenAI chat completions protocol.
"""

import json
import os
import re
from typing import Dict, List

_CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".dbmanager")
_AI_CONFIG_FILE = os.path.join(_CONFIG_DIR, "ai_config.json")


def _load_ai_config() -> Dict:
    if not os.path.exists(_AI_CONFIG_FILE):
        return {}
    try:
        with open(_AI_CONFIG_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def _get_api_key(cfg: Dict) -> str:
    if "api_key_encrypted" in cfg:
        try:
            from storage.connections import _decrypt
            return _decrypt(cfg["api_key_encrypted"])
        except Exception:
            pass
    return cfg.get("api_key", "")


def _strip_markdown_fences(text: str) -> str:
    """Strip ```json ... ``` fences if present."""
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return text


def nl_to_query(db_type: str, db: str, collection: str, schema: List[Dict], prompt: str) -> Dict:
    """
    Convert a natural language prompt to a database query.

    Returns:
        {"query": str, "explanation": str}

    Raises:
        ValueError — AI not configured or response not parseable
        Any openai exception — propagated to caller
    """
    cfg = _load_ai_config()
    endpoint = cfg.get("endpoint", "").strip()
    model = (cfg.get("model", "") or "gpt-4o").strip()
    api_key = _get_api_key(cfg)

    if not api_key and not endpoint:
        raise ValueError(
            "AI not configured. Open Settings (⌘,) and set an endpoint URL and/or API key."
        )

    try:
        from openai import OpenAI
    except ImportError:
        raise ImportError("openai package not installed. Run: pip install openai")

    client_kwargs: Dict = {"api_key": api_key or "ollama"}
    if endpoint:
        client_kwargs["base_url"] = endpoint

    client = OpenAI(**client_kwargs)

    is_mongo = db_type.lower() in ("mongodb", "mongo", "cosmosdb")
    schema_str = json.dumps(schema, indent=2) if schema else "[]"

    if is_mongo:
        system = f"""You are a MongoDB query expert. Convert natural language requests into MongoDB filter JSON objects.

Database: {db}
Collection: {collection}
Sample schema (field → type): {schema_str}

Return ONLY a JSON object with exactly two keys:
{{
  "query": "<a valid MongoDB filter JSON object, e.g. {{\"status\": \"active\"}} or {{\"age\": {{\"$gt\": 25}}}}",
  "explanation": "<one sentence describing what the query returns>"
}}

Rules:
- The "query" value must be a valid JSON object usable as a MongoDB find() filter.
- Do not wrap it in db.collection.find(). Just the filter object.
- No markdown, no extra text, just the JSON object."""
    else:
        system = f"""You are a SQL expert. Convert natural language requests into SQL SELECT queries.

Database: {db}
Table: {collection}
Schema: {schema_str}

Return ONLY a JSON object with exactly two keys:
{{
  "query": "<a complete SQL SELECT statement>",
  "explanation": "<one sentence describing what the query returns>"
}}

Rules:
- The "query" must be a complete, runnable SQL SELECT statement.
- Use double-quoted identifiers if column/table names have spaces or reserved words.
- No markdown, no extra text, just the JSON object."""

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        temperature=0,
        max_tokens=512,
    )

    raw = response.choices[0].message.content or ""
    cleaned = _strip_markdown_fences(raw)

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"AI returned unparseable response: {e}\n\nRaw response:\n{raw}")

    query = parsed.get("query", "").strip()
    explanation = parsed.get("explanation", "").strip()

    if not query:
        raise ValueError(f"AI returned an empty query. Raw response:\n{raw}")

    return {"query": query, "explanation": explanation}
