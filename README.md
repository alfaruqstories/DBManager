# DB Manager

DB Manager is an early-stage desktop database manager for one-machine workflows. It is actively developed and focused on connecting to databases, browsing data, running queries, and handling backups from a local desktop app.

This project is a desktop app, not a team collaboration product.

## What It Can Do

- Connect to 50+ database types, including PostgreSQL, MySQL, MongoDB, SQLite, Redis, Snowflake, BigQuery, and DynamoDB.
- Organize connections with labels, groups, SSH tunnels, and local auto-detection.
- Browse schemas, tables or collections, and paginated records.
- Run raw queries and use AI-assisted query generation.
- Export data and manage backup / restore flows.

## Run It

```bash
pip install -r requirements.txt
python3 main.py
```

- Python 3.10+ is required.
- macOS is the primary target today. Other platforms are not actively supported yet.
- The old Streamlit prototype is retired and unsupported. `python3 main.py` is the only supported entry point.

## Local Storage and Sensitive Files

Runtime data is stored locally under `~/.dbmanager/`.

- Connection metadata and AI configuration stay on the local machine.
- Exported `.dbmanager` bundles may contain secrets and should not be committed or shared casually.
- Backups and exports should be treated as sensitive files.

## Privacy and Security Notes

- Local auto-detection may inspect DB-related metadata on the machine to find running databases or existing local client configuration.
- AI-generated queries should be reviewed before execution while AI query hardening is still in progress.

## Support and Issue Policy

- Bugs and feature requests are welcome through GitHub Issues.
- Code contributions are not part of the project workflow.

## What’s Next

- Security hardening for AI query execution and backup credential handling.
- Visualize tab improvements.
- Table sorting, editing, and detail tools.
- Query editor polish.

## License

MIT — see [LICENSE](LICENSE).
