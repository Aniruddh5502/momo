# SQLite schema + SessionStore

# sessions/store.py
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from langchain_core.messages import BaseMessage, message_to_dict, messages_from_dict

DB_PATH = Path(__file__).parents[1] / "sessions.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id                   TEXT PRIMARY KEY,
    agent_type           TEXT NOT NULL,
    title                TEXT,
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL,
    turn_count           INTEGER NOT NULL DEFAULT 0,
    total_input_tokens   INTEGER NOT NULL DEFAULT 0,
    total_output_tokens  INTEGER NOT NULL DEFAULT 0,
    total_cache_read     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ordinal     INTEGER NOT NULL,
    role        TEXT NOT NULL,
    payload     TEXT NOT NULL,       -- message_to_dict(msg)["data"] as JSON
    created_at  TEXT NOT NULL,
    UNIQUE(session_id, ordinal)
);

CREATE INDEX IF NOT EXISTS idx_messages_session
    ON messages(session_id, ordinal);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SessionStore:
    def __init__(self, path: Path = DB_PATH):
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.conn
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ── sessions ────────────────────────────────────────────────
    def create_session(self, agent_type: str, title: str | None = None) -> str:
        sid = str(uuid.uuid4())
        with self._tx() as c:
            c.execute(
                "INSERT INTO sessions (id, agent_type, title, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (sid, agent_type, title, _now(), _now()),
            )
        return sid

    def list_sessions(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ?", (limit,)
        ).fetchall()

    def get_session(self, sid: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (sid,)
        ).fetchone()

    def delete_session(self, sid: str) -> None:
        with self._tx() as c:
            c.execute("DELETE FROM sessions WHERE id = ?", (sid,))

    # ── messages ────────────────────────────────────────────────
    def append_message(self, sid: str, msg: BaseMessage) -> None:
        payload = json.dumps(message_to_dict(msg)["data"])
        with self._tx() as c:
            row = c.execute(
                "SELECT COALESCE(MAX(ordinal), -1) + 1 AS nxt "
                "FROM messages WHERE session_id = ?", (sid,)
            ).fetchone()
            c.execute(
                "INSERT INTO messages "
                "(session_id, ordinal, role, payload, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (sid, row["nxt"], msg.type, payload, _now()),
            )
            c.execute(
                "UPDATE sessions SET updated_at = ?, turn_count = ? WHERE id = ?",
                (_now(), row["nxt"] + 1, sid),
            )

    def load_messages(self, sid: str) -> list[BaseMessage]:
        rows = self.conn.execute(
            "SELECT role, payload FROM messages "
            "WHERE session_id = ? ORDER BY ordinal", (sid,)
        ).fetchall()
        return messages_from_dict([{"type": r["role"], "data": json.loads(r["payload"])}
                                   for r in rows])

    # ── token totals ────────────────────────────────────────────
    def add_usage(
        self, sid: str, *, input_tokens: int, output_tokens: int, cache_read: int
    ) -> None:
        with self._tx() as c:
            c.execute(
                "UPDATE sessions SET "
                "  total_input_tokens  = total_input_tokens  + ?, "
                "  total_output_tokens = total_output_tokens + ?, "
                "  total_cache_read    = total_cache_read    + ?, "
                "  updated_at = ? "
                "WHERE id = ?",
                (input_tokens, output_tokens, cache_read, _now(), sid),
            )

    def close(self) -> None:
        self.conn.close()