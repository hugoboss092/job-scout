import sqlite3
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from collections.abc import Callable

from kwork_scout.models import ProjectCandidate, StoredProject


@dataclass(frozen=True)
class DailyStats:
    received: int
    suitable: int
    auto_skipped: int
    responded: int
    rejected: int
    pending: int
    hot: int
    average_score: float | None


class ProjectRepository:
    def __init__(
        self,
        database_path: str | Path,
        now_provider: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.database_path = Path(database_path)
        self._now = now_provider

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    source_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    budget TEXT,
                    deadline TEXT,
                    category TEXT,
                    customer_info TEXT,
                    published_at TEXT,
                    url TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'new',
                    analysis_json TEXT,
                    decision TEXT NOT NULL DEFAULT 'pending',
                    discovered_at TEXT,
                    decision_at TEXT
                )
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(projects)")
            }
            if "decision" not in columns:
                connection.execute(
                    "ALTER TABLE projects ADD COLUMN decision TEXT NOT NULL DEFAULT 'pending'"
                )
            if "discovered_at" not in columns:
                connection.execute(
                    "ALTER TABLE projects ADD COLUMN discovered_at TEXT"
                )
            if "decision_at" not in columns:
                connection.execute("ALTER TABLE projects ADD COLUMN decision_at TEXT")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS kwork_project_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS kwork_project_batch_items (
                    batch_id INTEGER NOT NULL,
                    project_source_id TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    PRIMARY KEY (batch_id, project_source_id)
                )
                """
            )

    def add_project(self, project: ProjectCandidate) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO projects (
                    source_id, title, description, budget, deadline, category,
                    customer_info, published_at, url, discovered_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project.source_id,
                    project.title,
                    project.description,
                    project.budget,
                    project.deadline,
                    project.category,
                    project.customer_info,
                    project.published_at,
                    project.url,
                    self._now().isoformat(timespec="seconds"),
                ),
            )
            return cursor.rowcount == 1

    def get_project(self, source_id: str) -> StoredProject | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE source_id = ?", (source_id,)
            ).fetchone()
        return StoredProject(**dict(row)) if row else None

    def get_recent_projects(self, limit: int = 5) -> list[StoredProject]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM projects
                WHERE status = 'notified'
                ORDER BY discovered_at DESC, rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [StoredProject(**dict(row)) for row in rows]

    def set_status(
        self, source_id: str, status: str, analysis_json: str | None = None
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE projects
                SET status = ?, analysis_json = COALESCE(?, analysis_json)
                WHERE source_id = ?
                """,
                (status, analysis_json, source_id),
            )

    def set_decision(self, source_id: str, decision: str) -> None:
        if decision not in {"pending", "responded", "rejected"}:
            raise ValueError("Неизвестное решение по проекту")
        decision_at = (
            None
            if decision == "pending"
            else self._now().isoformat(timespec="seconds")
        )
        with self._connect() as connection:
            connection.execute(
                "UPDATE projects SET decision = ?, decision_at = ? WHERE source_id = ?",
                (decision, decision_at, source_id),
            )

    def get_daily_stats(self, day: date | None = None) -> DailyStats:
        target = day or self._now().date()
        start = datetime.combine(target, datetime.min.time())
        end = start + timedelta(days=1)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT status, decision, analysis_json
                FROM projects
                WHERE discovered_at >= ? AND discovered_at < ?
                """,
                (start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")),
            ).fetchall()

        suitable = sum(row["status"] == "notified" for row in rows)
        scores: list[int] = []
        hot = 0
        for row in rows:
            if row["status"] != "notified" or not row["analysis_json"]:
                continue
            analysis = json.loads(row["analysis_json"])
            if isinstance(analysis.get("score"), int):
                scores.append(analysis["score"])
            hot += analysis.get("priority") == "hot"
        return DailyStats(
            received=len(rows),
            suitable=suitable,
            auto_skipped=sum(row["status"] == "skipped" for row in rows),
            responded=sum(row["decision"] == "responded" for row in rows),
            rejected=sum(row["decision"] == "rejected" for row in rows),
            pending=sum(
                row["status"] == "notified" and row["decision"] == "pending"
                for row in rows
            ),
            hot=hot,
            average_score=round(sum(scores) / len(scores), 1) if scores else None,
        )

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO metadata (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def get_meta(self, key: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT value FROM metadata WHERE key = ?", (key,)
            ).fetchone()
        return row["value"] if row else None

    def create_batch(self, project_source_ids: list[str]) -> int:
        if not project_source_ids:
            raise ValueError("A project batch cannot be empty")
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO kwork_project_batches (created_at) VALUES (?)",
                (self._now().isoformat(timespec="seconds"),),
            )
            batch_id = int(cursor.lastrowid)
            connection.executemany(
                """
                INSERT INTO kwork_project_batch_items (
                    batch_id, project_source_id, position
                ) VALUES (?, ?, ?)
                """,
                [
                    (batch_id, source_id, position)
                    for position, source_id in enumerate(project_source_ids)
                ],
            )
        return batch_id

    def list_batch(self, batch_id: int) -> list[StoredProject]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT projects.*
                FROM kwork_project_batch_items AS items
                JOIN projects ON projects.source_id = items.project_source_id
                WHERE items.batch_id = ?
                ORDER BY items.position ASC
                """,
                (batch_id,),
            ).fetchall()
        return [StoredProject(**dict(row)) for row in rows]

    def latest_batch_id(self) -> int | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id FROM kwork_project_batches ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return int(row["id"]) if row else None

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection
