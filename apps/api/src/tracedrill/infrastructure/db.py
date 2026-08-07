from __future__ import annotations

import sqlite3
from pathlib import Path

from tracedrill.settings import get_settings


def database_path() -> Path:
    url = get_settings().database_url
    prefixes = ("sqlite:///", "sqlite:////")
    if url.startswith(prefixes[1]):
        path = Path("/" + url.removeprefix(prefixes[1]).lstrip("/"))
    elif url.startswith(prefixes[0]):
        path = Path(url.removeprefix(prefixes[0]))
    else:
        raise ValueError("TraceDrill MVP supports sqlite URLs only")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(database_path(), check_same_thread=False, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def initialize_database() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                idempotency_key TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                data_json TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_runs_created_at ON runs(created_at DESC);

            CREATE TABLE IF NOT EXISTS incident_reports (
                run_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                data_json TEXT NOT NULL,
                FOREIGN KEY(run_id) REFERENCES runs(run_id) ON DELETE CASCADE
            );
            """
        )
