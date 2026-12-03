# Date Roadster — Organizational Analytics Portal

Sleek, fast-loading internal analytics dashboarding web app built with **React + TypeScript + Tailwind CSS + Apache ECharts** on the frontend and **FastAPI + DuckDB + Pandas** on the backend.

## Features
- **Overview Dashboard**: KPIs and interactive visualizations across Desks (e.g., *Child & Teen Desk*), State Apexes, and monthly registration/completion trends.
- **Teacher Performance**: Query by teacher codes (`TCH-101`, `TCH-102`, ...), employment type (`volunteer` / `full_time`), Desk, and date range.
- **Course Explorer**: Filter programs across State Apex, District, Desk, Course Type, Status, and date range.
- **Participant Journey**: Look up any participant by name or email to inspect their chronological course history, attendance, and ratings.
- **Ad-Hoc AI & Graph Studio**: Ask natural-language questions routed either to the built-in NLP-to-SQL engine or any external LLM/SLM API endpoint, inspect generated SQL, export CSVs, and build Bar, Line, Area, Donut, or Scatter charts (with PNG export).

## Running Locally

### 1. Backend (FastAPI + DuckDB)
```bash
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend (Vite + React)
```bash
cd frontend
PATH="../.tools/node/bin:$PATH" npm run dev
```

Open `http://localhost:5173` in your browser.

### Tests
```bash
cd backend
.venv/bin/pytest -v
```

### Encrypted Remote PostgreSQL Credentials
```bash
cd backend
cp .env.example .env
# Edit .env with PGHOST, PGPORT, PGDATABASE, PGUSER, PGSSLMODE=require
# Then encrypt the password (master key is stored in macOS Keychain):
.venv/bin/python scripts/manage_secrets.py encrypt-db
.venv/bin/python scripts/manage_secrets.py verify
```
