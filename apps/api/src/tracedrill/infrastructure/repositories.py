from __future__ import annotations

import json
import threading

from tracedrill.domain.models import IncidentReport, RunRecord
from tracedrill.infrastructure.db import connect, database_path, initialize_database


class DuplicateIdempotencyKeyError(RuntimeError):
    def __init__(self, existing_run_id: str) -> None:
        super().__init__(f"idempotency key already belongs to {existing_run_id}")
        self.existing_run_id = existing_run_id


class RunRepository:
    def __init__(self) -> None:
        initialize_database()
        self._lock = threading.RLock()

    def create(self, run: RunRecord) -> RunRecord:
        with self._lock, connect() as connection:
            existing = connection.execute(
                "SELECT run_id FROM runs WHERE idempotency_key = ?", (run.idempotency_key,)
            ).fetchone()
            if existing:
                raise DuplicateIdempotencyKeyError(existing["run_id"])
            connection.execute(
                "INSERT INTO runs(run_id, idempotency_key, status, created_at, data_json) VALUES (?, ?, ?, ?, ?)",
                (
                    run.run_id,
                    run.idempotency_key,
                    str(run.status),
                    run.created_at.isoformat(),
                    run.model_dump_json(),
                ),
            )
        return run

    def save(self, run: RunRecord) -> RunRecord:
        with self._lock, connect() as connection:
            cursor = connection.execute(
                "UPDATE runs SET status = ?, data_json = ? WHERE run_id = ?",
                (str(run.status), run.model_dump_json(), run.run_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(run.run_id)
        return run

    def get(self, run_id: str) -> RunRecord | None:
        with connect() as connection:
            row = connection.execute("SELECT data_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return RunRecord.model_validate_json(row["data_json"]) if row else None

    def list(self, limit: int = 50) -> list[RunRecord]:
        with connect() as connection:
            rows = connection.execute(
                "SELECT data_json FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [RunRecord.model_validate_json(row["data_json"]) for row in rows]

    def save_report(self, report: IncidentReport) -> IncidentReport:
        with self._lock, connect() as connection:
            connection.execute(
                """
                INSERT INTO incident_reports(run_id, created_at, data_json)
                VALUES (?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET created_at=excluded.created_at, data_json=excluded.data_json
                """,
                (report.run_id, report.created_at.isoformat(), report.model_dump_json()),
            )
        return report

    def get_report(self, run_id: str) -> IncidentReport | None:
        with connect() as connection:
            row = connection.execute(
                "SELECT data_json FROM incident_reports WHERE run_id = ?", (run_id,)
            ).fetchone()
        return IncidentReport.model_validate_json(row["data_json"]) if row else None

    def reset(self) -> None:
        path = database_path()
        with self._lock:
            for suffix in ("", "-wal", "-shm"):
                candidate = path.with_name(path.name + suffix)
                if candidate.exists():
                    candidate.unlink()
            initialize_database()
