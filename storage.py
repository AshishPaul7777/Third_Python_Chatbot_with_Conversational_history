from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from models import ChatSession, MessageRecord


DATA_DIR = Path("data")
DB_PATH = DATA_DIR / "chatbot.sqlite3"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_storage() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as connection:
        _create_tables(connection)
        _migrate_messages_json_schema(connection)
        connection.commit()
    migrate_legacy_json_sessions()


def _create_tables(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            summary TEXT
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            message_index INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            response_json TEXT,
            FOREIGN KEY(session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
            UNIQUE(session_id, message_index)
        )
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_messages_session_order
        ON messages(session_id, message_index)
        """
    )


def _migrate_messages_json_schema(connection: sqlite3.Connection) -> None:
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(sessions)").fetchall()
    }
    if "messages_json" not in columns:
        return

    rows = connection.execute(
        """
        SELECT session_id, title, created_at, updated_at, summary, messages_json
        FROM sessions
        """
    ).fetchall()

    connection.execute("ALTER TABLE sessions RENAME TO sessions_legacy")
    _create_tables(connection)

    for session_id, title, created_at, updated_at, summary, messages_json in rows:
        connection.execute(
            """
            INSERT INTO sessions (session_id, title, created_at, updated_at, summary)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, title, created_at, updated_at, summary),
        )
        message_payloads = json.loads(messages_json)
        for index, payload in enumerate(message_payloads):
            message = MessageRecord.model_validate(payload)
            connection.execute(
                """
                INSERT INTO messages (
                    session_id, message_index, role, content, timestamp, response_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    index,
                    message.role,
                    message.content,
                    message.timestamp,
                    json.dumps(
                        message.response_json.model_dump(mode="json"),
                        ensure_ascii=True,
                    )
                    if message.response_json
                    else None,
                ),
            )

    connection.execute("DROP TABLE sessions_legacy")


def migrate_legacy_json_sessions() -> None:
    legacy_dir = DATA_DIR / "sessions"
    if not legacy_dir.exists():
        return

    with sqlite3.connect(DB_PATH) as connection:
        existing_count = connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    if existing_count > 0:
        return

    for path in legacy_dir.glob("*.json"):
        try:
            session = ChatSession.model_validate_json(path.read_text(encoding="utf-8"))
            _upsert_session(session)
        except Exception:
            continue


def save_session(session: ChatSession) -> None:
    ensure_storage()
    _upsert_session(session)


def _upsert_session(session: ChatSession) -> None:
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO sessions (session_id, title, created_at, updated_at, summary)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                title = excluded.title,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at,
                summary = excluded.summary
            """,
            (
                session.session_id,
                session.title,
                session.created_at,
                session.updated_at,
                session.summary,
            ),
        )
        connection.execute("DELETE FROM messages WHERE session_id = ?", (session.session_id,))
        for index, message in enumerate(session.messages):
            connection.execute(
                """
                INSERT INTO messages (
                    session_id, message_index, role, content, timestamp, response_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session.session_id,
                    index,
                    message.role,
                    message.content,
                    message.timestamp,
                    json.dumps(
                        message.response_json.model_dump(mode="json"),
                        ensure_ascii=True,
                    )
                    if message.response_json
                    else None,
                ),
            )
        connection.commit()


def load_session(session_id: str) -> ChatSession | None:
    ensure_storage()
    with sqlite3.connect(DB_PATH) as connection:
        row = connection.execute(
            """
            SELECT session_id, title, created_at, updated_at, summary
            FROM sessions
            WHERE session_id = ?
            """,
            (session_id,),
        ).fetchone()
        if row is None:
            return None
        return _row_to_session(connection, row)


def load_all_sessions() -> list[ChatSession]:
    ensure_storage()
    with sqlite3.connect(DB_PATH) as connection:
        rows = connection.execute(
            """
            SELECT session_id, title, created_at, updated_at, summary
            FROM sessions
            ORDER BY updated_at DESC
            """
        ).fetchall()
        sessions: list[ChatSession] = []
        for row in rows:
            try:
                sessions.append(_row_to_session(connection, row))
            except Exception:
                continue
    return sessions


def rename_session(session_id: str, new_title: str) -> None:
    ensure_storage()
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE session_id = ?",
            (new_title, utc_now_iso(), session_id),
        )
        connection.commit()


def delete_session(session_id: str) -> None:
    ensure_storage()
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        connection.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        connection.commit()


def _load_messages(connection: sqlite3.Connection, session_id: str) -> list[dict]:
    rows = connection.execute(
        """
        SELECT role, content, timestamp, response_json
        FROM messages
        WHERE session_id = ?
        ORDER BY message_index ASC
        """,
        (session_id,),
    ).fetchall()
    messages: list[dict] = []
    for role, content, timestamp, response_json in rows:
        messages.append(
            {
                "role": role,
                "content": content,
                "timestamp": timestamp,
                "response_json": json.loads(response_json) if response_json else None,
            }
        )
    return messages


def _row_to_session(
    connection: sqlite3.Connection,
    row: tuple[str, str, str, str, str | None],
) -> ChatSession:
    session_id, title, created_at, updated_at, summary = row
    payload = {
        "session_id": session_id,
        "title": title,
        "created_at": created_at,
        "updated_at": updated_at,
        "summary": summary,
        "messages": _load_messages(connection, session_id),
    }
    return ChatSession.model_validate(payload)
