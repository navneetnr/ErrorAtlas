"""Small SQLite persistence layer; schema can be migrated to PostgreSQL later."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_configured_db_path = Path(os.getenv("ERRORATLAS_DB_PATH", "data/erroratlas.sqlite3")).expanduser()
DEFAULT_DB_PATH = _configured_db_path if _configured_db_path.is_absolute() else PROJECT_ROOT / _configured_db_path

def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(db_path or DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    return db

def initialize_database(db_path: Path | str | None = None) -> None:
    with connect(db_path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS analyses (
            id TEXT PRIMARY KEY,
            repository_url TEXT NOT NULL,
            repository_name TEXT NOT NULL,
            analyzed_at TEXT NOT NULL,
            result_json TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_analyses_date ON analyses(analyzed_at DESC)")

def save_analysis(analysis_id: str, repository_url: str, repository_name: str,
                  analyzed_at: str, result_json: str, db_path: Path | str | None = None) -> None:
    initialize_database(db_path)
    with connect(db_path) as db:
        db.execute("INSERT INTO analyses VALUES (?, ?, ?, ?, ?)",
                   (analysis_id, repository_url, repository_name, analyzed_at, result_json))

def list_analyses(db_path: Path | str | None = None) -> list[dict]:
    initialize_database(db_path)
    with connect(db_path) as db:
        rows = db.execute("SELECT id, repository_url, repository_name, analyzed_at FROM analyses ORDER BY analyzed_at DESC").fetchall()
    return [dict(row) for row in rows]

def get_analysis(analysis_id: str, db_path: Path | str | None = None) -> dict | None:
    initialize_database(db_path)
    with connect(db_path) as db:
        row = db.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
    if row is None:
        return None
    import json
    result = json.loads(row["result_json"])
    result["analysis_id"] = row["id"]
    result["analyzed_at"] = row["analyzed_at"]
    return result
