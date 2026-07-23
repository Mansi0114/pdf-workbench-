from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from threading import Lock
import tempfile
from uuid import uuid4


CREATE_VERSIONS_SQL = """
CREATE TABLE IF NOT EXISTS versions (
  id TEXT PRIMARY KEY,
  document_id TEXT NOT NULL,
  version_number INTEGER NOT NULL,
  file_path TEXT NOT NULL,
  operation TEXT NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL,
  file_size INTEGER,
  page_count INTEGER,
  score_json TEXT
)
"""


class VersionStore:
    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)
        self._lock = Lock()
        self._prepare_path()
        try:
            self._initialize()
        except sqlite3.OperationalError:
            fallback_root = Path(tempfile.gettempdir()) / "pdf-workbench"
            fallback_root.mkdir(parents=True, exist_ok=True)
            self.database_path = fallback_root / self.database_path.name
            self._initialize()

    def _prepare_path(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(CREATE_VERSIONS_SQL)
            connection.commit()

    def next_version_number(self, document_id: str) -> int:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COALESCE(MAX(version_number), 0) AS value FROM versions WHERE document_id = ?",
                (document_id,),
            ).fetchone()
        return int(row["value"]) + 1

    def create_version(
        self,
        document_id: str,
        version_number: int,
        file_path: str,
        operation: str,
        note: str | None,
        created_at: str,
        file_size: int,
        page_count: int,
        score: dict | None,
    ) -> dict:
        version_id = uuid4().hex
        score_json = json.dumps(score) if score is not None else None
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO versions (
                    id, document_id, version_number, file_path, operation,
                    note, created_at, file_size, page_count, score_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version_id,
                    document_id,
                    version_number,
                    file_path,
                    operation,
                    note,
                    created_at,
                    file_size,
                    page_count,
                    score_json,
                ),
            )
            connection.commit()
        return self.get_version(document_id, version_number)

    def ensure_initial_version(
        self,
        document_id: str,
        file_path: str,
        created_at: str,
        file_size: int,
        page_count: int,
        score: dict | None,
    ) -> dict:
        current = self.get_latest_version(document_id)
        if current:
            return current
        return self.create_version(
            document_id=document_id,
            version_number=1,
            file_path=file_path,
            operation="upload",
            note="Original upload",
            created_at=created_at,
            file_size=file_size,
            page_count=page_count,
            score=score,
        )

    def list_versions(self, document_id: str) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM versions WHERE document_id = ? ORDER BY version_number ASC",
                (document_id,),
            ).fetchall()
        versions = [self._row_to_dict(row) for row in rows]
        if versions:
            latest = versions[-1]["versionNumber"]
            for version in versions:
                version["isCurrent"] = version["versionNumber"] == latest
        return versions

    def get_latest_version(self, document_id: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM versions WHERE document_id = ? ORDER BY version_number DESC LIMIT 1",
                (document_id,),
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def get_version(self, document_id: str, version_number: int) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM versions WHERE document_id = ? AND version_number = ?",
                (document_id, version_number),
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def update_note(self, document_id: str, version_number: int, note: str) -> dict | None:
        with self._lock, self._connect() as connection:
            connection.execute(
                "UPDATE versions SET note = ? WHERE document_id = ? AND version_number = ?",
                (note, document_id, version_number),
            )
            connection.commit()
        return self.get_version(document_id, version_number)

    def update_score(self, document_id: str, version_number: int, score: dict | None) -> dict | None:
        with self._lock, self._connect() as connection:
            connection.execute(
                "UPDATE versions SET score_json = ? WHERE document_id = ? AND version_number = ?",
                (json.dumps(score) if score is not None else None, document_id, version_number),
            )
            connection.commit()
        return self.get_version(document_id, version_number)

    def get_version_paths(self, document_id: str) -> list[str]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT file_path FROM versions WHERE document_id = ? ORDER BY version_number ASC",
                (document_id,),
            ).fetchall()
        return [row["file_path"] for row in rows]

    def _row_to_dict(self, row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        score = None
        if row["score_json"]:
            try:
                score = json.loads(row["score_json"])
            except json.JSONDecodeError:
                score = None
        return {
            "id": row["id"],
            "documentId": row["document_id"],
            "versionNumber": row["version_number"],
            "filePath": row["file_path"],
            "operation": row["operation"],
            "note": row["note"] or "",
            "createdAt": row["created_at"],
            "fileSize": row["file_size"],
            "pageCount": row["page_count"],
            "score": score,
        }
