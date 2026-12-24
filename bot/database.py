"""SQLite database layer for storing teacher rubrics (អត្រាកំណែ), files, and grading history."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class RubricRecord:
    id: int
    teacher_id: int
    title: str
    subject: str
    total_points: float
    summary: str
    text_content: str
    created_at: str


@dataclass
class RubricFileRecord:
    id: int
    rubric_id: int
    file_path: str
    original_name: str
    file_type: str  # 'image', 'pdf', 'text'
    mime_type: str
    created_at: str


@dataclass
class GradingHistoryRecord:
    id: int
    teacher_id: int
    rubric_id: int
    student_name: str
    earned_score: float
    max_score: float
    percentage: float
    grade_letter: str
    report_pdf_path: str
    created_at: str


class Database:
    """Thread-safe lightweight SQLite wrapper for the Telegram bot."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS rubrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    teacher_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    subject TEXT DEFAULT '',
                    total_points REAL DEFAULT 0,
                    summary TEXT DEFAULT '',
                    text_content TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rubric_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rubric_id INTEGER NOT NULL,
                    file_path TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (rubric_id) REFERENCES rubrics(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS grading_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    teacher_id INTEGER NOT NULL,
                    rubric_id INTEGER NOT NULL,
                    student_name TEXT NOT NULL,
                    earned_score REAL NOT NULL,
                    max_score REAL NOT NULL,
                    percentage REAL NOT NULL,
                    grade_letter TEXT NOT NULL,
                    report_pdf_path TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (rubric_id) REFERENCES rubrics(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_rubrics_teacher ON rubrics(teacher_id);
                CREATE INDEX IF NOT EXISTS idx_history_teacher ON grading_history(teacher_id);
                """
            )

    def create_rubric(
        self,
        teacher_id: int,
        title: str,
        subject: str = "",
        total_points: float = 0.0,
        summary: str = "",
        text_content: str = "",
    ) -> RubricRecord:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO rubrics (teacher_id, title, subject, total_points, summary, text_content, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (teacher_id, title.strip(), subject.strip(), total_points, summary.strip(), text_content, now),
            )
            rubric_id = int(cur.lastrowid)
        return RubricRecord(
            id=rubric_id,
            teacher_id=teacher_id,
            title=title.strip(),
            subject=subject.strip(),
            total_points=total_points,
            summary=summary.strip(),
            text_content=text_content,
            created_at=now,
        )

    def update_rubric_metadata(
        self,
        rubric_id: int,
        title: str | None = None,
        subject: str | None = None,
        total_points: float | None = None,
        summary: str | None = None,
    ) -> None:
        fields: list[str] = []
        values: list[object] = []
        if title is not None:
            fields.append("title = ?")
            values.append(title.strip())
        if subject is not None:
            fields.append("subject = ?")
            values.append(subject.strip())
        if total_points is not None:
            fields.append("total_points = ?")
            values.append(float(total_points))
        if summary is not None:
            fields.append("summary = ?")
            values.append(summary.strip())
        if not fields:
            return
        values.append(rubric_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE rubrics SET {', '.join(fields)} WHERE id = ?", values)

    def add_rubric_file(
        self,
        rubric_id: int,
        file_path: str,
        original_name: str,
        file_type: str,
        mime_type: str,
    ) -> RubricFileRecord:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO rubric_files (rubric_id, file_path, original_name, file_type, mime_type, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (rubric_id, file_path, original_name, file_type, mime_type, now),
            )
            fid = int(cur.lastrowid)
        return RubricFileRecord(
            id=fid,
            rubric_id=rubric_id,
            file_path=file_path,
            original_name=original_name,
            file_type=file_type,
            mime_type=mime_type,
            created_at=now,
        )

    def list_rubrics(self, teacher_id: int) -> list[RubricRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM rubrics WHERE teacher_id = ? ORDER BY id DESC",
                (teacher_id,),
            ).fetchall()
        return [RubricRecord(**dict(row)) for row in rows]

    def get_rubric(self, rubric_id: int, teacher_id: int | None = None) -> RubricRecord | None:
        with self._connect() as conn:
            if teacher_id is None:
                row = conn.execute("SELECT * FROM rubrics WHERE id = ?", (rubric_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM rubrics WHERE id = ? AND teacher_id = ?",
                    (rubric_id, teacher_id),
                ).fetchone()
        return RubricRecord(**dict(row)) if row else None

    def get_rubric_files(self, rubric_id: int) -> list[RubricFileRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM rubric_files WHERE rubric_id = ? ORDER BY id ASC",
                (rubric_id,),
            ).fetchall()
        return [RubricFileRecord(**dict(row)) for row in rows]

    def delete_rubric(self, rubric_id: int, teacher_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM rubrics WHERE id = ? AND teacher_id = ?",
                (rubric_id, teacher_id),
            )
            return cur.rowcount > 0

    def add_grading_history(
        self,
        teacher_id: int,
        rubric_id: int,
        student_name: str,
        earned_score: float,
        max_score: float,
        percentage: float,
        grade_letter: str,
        report_pdf_path: str,
    ) -> GradingHistoryRecord:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO grading_history
                (teacher_id, rubric_id, student_name, earned_score, max_score, percentage, grade_letter, report_pdf_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    teacher_id,
                    rubric_id,
                    student_name,
                    earned_score,
                    max_score,
                    percentage,
                    grade_letter,
                    report_pdf_path,
                    now,
                ),
            )
            hid = int(cur.lastrowid)
        return GradingHistoryRecord(
            id=hid,
            teacher_id=teacher_id,
            rubric_id=rubric_id,
            student_name=student_name,
            earned_score=earned_score,
            max_score=max_score,
            percentage=percentage,
            grade_letter=grade_letter,
            report_pdf_path=report_pdf_path,
            created_at=now,
        )

    def list_history(self, teacher_id: int, limit: int = 10) -> list[GradingHistoryRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM grading_history WHERE teacher_id = ? ORDER BY id DESC LIMIT ?",
                (teacher_id, limit),
            ).fetchall()
        return [GradingHistoryRecord(**dict(row)) for row in rows]
