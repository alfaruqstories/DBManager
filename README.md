# DB Manager

A premium desktop database manager built with PyWebView. Supports 50+ databases, SSH tunnels, AI-powered queries, and more.

## Features

**Connections**
- 50+ supported databases — MongoDB, PostgreSQL, MySQL, SQLite, Redis, Cassandra, Snowflake, BigQuery, DynamoDB, and more
- Color labels and group/folder organisation
- SSH tunnel support (key-based or password)
- Import/export connection bundles (`.dbmanager` files)
- Duplicate connections
- Auto-detects running local databases on the welcome screen

**Data Explorer**
- Browse databases and collections/tables
- Filter, paginate, and search records
- Export to JSON, CSV, Excel

**Query Tab**
- Raw query editor (MongoDB filter syntax or SQL)
- AI-powered natural language → query via any OpenAI-compatible endpoint
- Query history

**Backup & Restore**
- One-click backup with timestamps
- Point-in-time restore

**AI Configuration (Settings)**
- Preset providers: OpenAI, Anthropic, Groq, OpenRouter
- Auto-detects local providers: Ollama, LM Studio
- Fetches installed model list from detected local providers

## Project Structure

```
DBManager/
├── main.py              # Entry point — creates PyWebView window
├── api.py               # Python↔JS bridge (all window.pywebview.api.* methods)
├── tray.py              # macOS system tray icon
├── updater.py           # Auto-update check via GitHub releases
├── version.py           # APP_VERSION constant
├── frontend/
│   ├── index.html       # App shell + all modals
│   ├── app.js           # All UI logic (vanilla JS, no framework)
│   └── style.css        # Design system + component styles
├── db/
│   ├── connection.py    # DB drivers, ConnectionFactory, DatabaseDetector
│   └── pool.py          # Connection pool with SSH tunnel support
├── storage/
│   └── connections.py   # Encrypted connection storage (~/.dbmanager/)
├── ai/
│   └── query_builder.py # Natural language → query via OpenAI-compatible API
├── utils/
│   ├── serializer.py    # JSON serialisation for DB results
│   └── validation.py    # Input validation helpers
├── tests/               # 71-test suite
├── docs/                # Planning docs and product vision
└── scripts/             # Build scripts, app icon assets
```

## Quick Start

```bash
pip install -r requirements.txt
python3 main.py
```

## Requirements

- Python 3.10+
- macOS (primary target; Linux/Windows untested)

Key dependencies: `pywebview`, `pymongo`, `sqlalchemy`, `cryptography`, `paramiko`, `sshtunnel`

## Credential Storage

All credentials are stored **locally** at `~/.dbmanager/` and never leave your machine:

- Connection URIs and SSH passwords are encrypted at rest with Fernet (AES-128-CBC)
- The encryption key is stored at `~/.dbmanager/secret.key` (mode 0600)
- AI API keys are encrypted with the same key
- Exported `.dbmanager` bundles contain plaintext URIs — treat them as secrets

## Development

```bash
python3 main.py --debug   # opens WebKit inspector
python3 -m pytest tests/  # run test suite (71 tests)
```

## Changelog

### [Unreleased]

#### Added
- Color labels on connections (8 presets: red=prod, orange=staging, yellow=testing, green=dev, blue=local, purple, pink, none)
- Connection groups/folders with alphabetical headers in sidebar
- SSH tunnel support via `sshtunnel` + `paramiko` (collapsible section in new/edit modals)
- Import/export connections as `.dbmanager` JSON bundle
- Duplicate connection button
- Auto-assign connection name from URI (e.g. "PostgreSQL @ myhost.com")
- Auto-assign color label based on DB type
- Auto-detect local databases on welcome screen (parallel port scan, ~0.3s)
- Detects Mongo Compass saved connections on macOS
- Settings redesigned: provider dropdown + endpoint URL side-by-side
- Auto-scans for Ollama (port 11434) and LM Studio (port 1234) on Settings open
- Fetches installed model list from detected local providers
- Preset model lists for OpenAI, Anthropic, Groq, OpenRouter
- `scan_ai_providers` and `list_ai_models` API methods
- macOS tray icon with menu (quit, version)
- Auto-update check via GitHub releases

#### Fixed
- SSH collapsible section not toggling (`display:flex` was overriding `hidden` attribute)
- XSS in query history (replaced inline `onclick` with event delegation)
- `init()` race condition on `pywebviewready` — dropdown was sometimes empty
- `scan_local` sub-scans no longer crash entire scan on error
- Auto-detect showed blank section when no DBs found (now shows "No local databases detected.")

### [1.0.0] — Initial release
- MongoDB, PostgreSQL, MySQL, SQLite, Redis support
- AI query builder (OpenAI-compatible endpoint)
- Backup and restore
- Schema visualisation
- 71-test suite
