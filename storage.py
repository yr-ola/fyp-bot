"""Saves every request in a small database file (studio.db) next to the bot."""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

# Where saved data lives. On Railway this is the attached storage volume, which survives
# restarts and redeploys. On your laptop it's just this project folder.
DATA_DIR = Path(os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or os.environ.get("DATA_DIR")
                or Path(__file__).parent)
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "studio.db"


@contextmanager
def _db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with _db() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                telegram_name TEXT,
                full_name TEXT,
                department TEXT,
                answers TEXT NOT NULL,
                files TEXT NOT NULL,
                claimed_by TEXT,
                claimed_by_id INTEGER
            )"""
        )


def format_ref(ref: int) -> str:
    return f"#{ref:04d}"


def last_profile(user_id: int) -> dict | None:
    """Name and department from the student's most recent request, if any."""
    with _db() as conn:
        row = conn.execute(
            "SELECT full_name, department FROM requests WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
    if row and row["full_name"]:
        return {"name": row["full_name"], "department": row["department"] or ""}
    return None


def save_request(user_id: int, username: str | None, telegram_name: str,
                 answers: dict, files: list) -> int:
    with _db() as conn:
        cur = conn.execute(
            """INSERT INTO requests
               (created_at, user_id, username, telegram_name, full_name, department, answers, files)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                user_id,
                username,
                telegram_name,
                answers.get("name"),
                answers.get("department"),
                json.dumps(answers),
                json.dumps(files),
            ),
        )
        return cur.lastrowid


def get_request(ref: int) -> dict | None:
    with _db() as conn:
        row = conn.execute("SELECT * FROM requests WHERE id = ?", (ref,)).fetchone()
        if not row:
            return None
        number = conn.execute(
            "SELECT COUNT(*) FROM requests WHERE user_id = ? AND id <= ?",
            (row["user_id"], ref),
        ).fetchone()[0]
    data = dict(row)
    data["answers"] = json.loads(data["answers"])
    data["files"] = json.loads(data["files"])
    data["customer_request_number"] = number
    return data


def forget_user(user_id: int) -> int:
    """Testing only: delete everything saved about one person. Returns how many requests were removed."""
    with _db() as conn:
        return conn.execute("DELETE FROM requests WHERE user_id = ?", (user_id,)).rowcount


def claim(ref: int, by_id: int, by_name: str) -> tuple[bool, str | None]:
    """Mark a request as taken. Returns (claimed_now, who_has_it)."""
    with _db() as conn:
        cur = conn.execute(
            "UPDATE requests SET claimed_by = ?, claimed_by_id = ? WHERE id = ? AND claimed_by IS NULL",
            (by_name, by_id, ref),
        )
        if cur.rowcount == 1:
            return True, by_name
        row = conn.execute("SELECT claimed_by FROM requests WHERE id = ?", (ref,)).fetchone()
    return False, row["claimed_by"] if row else None
