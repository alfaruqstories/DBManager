# DB Manager

Universal database management tool - simple, powerful, AI-powered.

## Features

- Connect to multiple databases (MongoDB, PostgreSQL, MySQL, SQLite)
- Browse and filter data
- Export to JSON, CSV, Excel
- Backup and restore
- AI-powered query builder (natural language to SQL)
- Supports OpenAI, Ollama, Azure OpenAI, and any OpenAI-compatible endpoint
- Schema visualization

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run the app
streamlit run db_manager/app.py
```

## Documentation

See `docs/DB_MANAGER_PLAN.md` for full feature list and roadmap.

## Project Structure

```
DBManager/
├── db_manager/       # Main application
│   ├── app.py       # Main UI
│   ├── db/         # Database connections
│   ├── cli/        # CLI wrappers
│   ├── ai/         # AI query builder
│   └── utils/      # Helpers
├── tests/          # Tests
├── docs/           # Documentation
└── requirements.txt
```

## License

MIT
