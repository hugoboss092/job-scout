from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from collections.abc import Callable

from kwork_scout.hh_models import HHStats, HHStoredVacancy, HHVacancy


class HHVacancyRepository:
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
                CREATE TABLE IF NOT EXISTS hh_vacancies (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    employer TEXT NOT NULL,
                    area TEXT NOT NULL,
                    url TEXT NOT NULL,
                    salary_from INTEGER,
                    salary_to INTEGER,
                    currency TEXT,
                    salary_gross INTEGER,
                    schedule TEXT,
                    experience TEXT,
                    requirement TEXT NOT NULL DEFAULT '',
                    responsibility TEXT NOT NULL DEFAULT '',
                    published_at TEXT,
                    status TEXT NOT NULL DEFAULT 'new',
                    discovered_at TEXT NOT NULL,
                    decision_at TEXT,
                    notified INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS hh_vacancy_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS hh_vacancy_batch_items (
                    batch_id INTEGER NOT NULL,
                    vacancy_id TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    PRIMARY KEY (batch_id, vacancy_id)
                )
                """
            )

    def add(self, vacancy: HHVacancy) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO hh_vacancies (
                    id, title, employer, area, url, salary_from, salary_to,
                    currency, salary_gross, schedule, experience, requirement,
                    responsibility, published_at, discovered_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vacancy.id,
                    vacancy.title,
                    vacancy.employer,
                    vacancy.area,
                    vacancy.url,
                    vacancy.salary_from,
                    vacancy.salary_to,
                    vacancy.currency,
                    vacancy.salary_gross,
                    vacancy.schedule,
                    vacancy.experience,
                    vacancy.requirement,
                    vacancy.responsibility,
                    vacancy.published_at,
                    self._now().isoformat(timespec="seconds"),
                ),
            )
            return cursor.rowcount == 1

    def get(self, vacancy_id: str) -> HHStoredVacancy | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM hh_vacancies WHERE id = ?", (vacancy_id,)
            ).fetchone()
        return self._map_row(row) if row else None

    def list(self, status: str | None = None, limit: int = 20) -> list[HHStoredVacancy]:
        query = "SELECT * FROM hh_vacancies"
        params: list[object] = []
        if status:
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY discovered_at DESC, rowid DESC LIMIT ?"
        params.append(limit)
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._map_row(row) for row in rows]

    def set_status(self, vacancy_id: str, status: str) -> None:
        if status not in {"new", "applied", "rejected"}:
            raise ValueError("Неизвестный статус вакансии HH.ru")
        decision_at = None if status == "new" else self._now().isoformat(timespec="seconds")
        with self._connect() as connection:
            connection.execute(
                "UPDATE hh_vacancies SET status = ?, decision_at = ? WHERE id = ?",
                (status, decision_at, vacancy_id),
            )

    def mark_notified(self, vacancy_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE hh_vacancies SET notified = 1 WHERE id = ?", (vacancy_id,)
            )

    def create_batch(self, vacancy_ids: list[str]) -> int:
        if not vacancy_ids:
            raise ValueError("A vacancy batch cannot be empty")
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO hh_vacancy_batches (created_at) VALUES (?)",
                (self._now().isoformat(timespec="seconds"),),
            )
            batch_id = int(cursor.lastrowid)
            connection.executemany(
                """
                INSERT INTO hh_vacancy_batch_items (batch_id, vacancy_id, position)
                VALUES (?, ?, ?)
                """,
                [
                    (batch_id, vacancy_id, position)
                    for position, vacancy_id in enumerate(vacancy_ids)
                ],
            )
        return batch_id

    def list_batch(self, batch_id: int) -> list[HHStoredVacancy]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT vacancies.*
                FROM hh_vacancy_batch_items AS items
                JOIN hh_vacancies AS vacancies ON vacancies.id = items.vacancy_id
                WHERE items.batch_id = ?
                ORDER BY items.position ASC
                """,
                (batch_id,),
            ).fetchall()
        return [self._map_row(row) for row in rows]

    def latest_batch_id(self) -> int | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id FROM hh_vacancy_batches ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return int(row["id"]) if row else None

    def stats(self) -> HHStats:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS amount FROM hh_vacancies GROUP BY status"
            ).fetchall()
        counts = {row["status"]: int(row["amount"]) for row in rows}
        return HHStats(
            total=sum(counts.values()),
            new=counts.get("new", 0),
            applied=counts.get("applied", 0),
            rejected=counts.get("rejected", 0),
        )

    @staticmethod
    def _map_row(row: sqlite3.Row) -> HHStoredVacancy:
        values = dict(row)
        values["salary_gross"] = (
            bool(values["salary_gross"])
            if values["salary_gross"] is not None
            else None
        )
        values["notified"] = bool(values["notified"])
        return HHStoredVacancy(**values)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection
