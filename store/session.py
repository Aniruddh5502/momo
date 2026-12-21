"""Session + SessionStore: JSON-backed persistence for conversation history.

Layout:
    <sessions_dir>/<id>.json       — full session (readable, lossless)
    <sessions_dir>/<id>.meta.json  — sidecar for fast listing

The full file is the bare `messages_to_dict` form the agent already works with,
so resume is a direct round-trip. No schema migrations: LangChain owns the
message schema.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from utils.config import DEFAULT_SESSIONS_DIR

from langchain_core.messages import BaseMessage, messages_from_dict, messages_to_dict

SESSION_VERSION = 1


# ---------------------------------------------------------------------- data

@dataclass
class Session:
    """The persisted session — messages loaded and ready for the agent."""
    id: str
    agent_type: str
    project_root: str
    messages: list[BaseMessage] = field(default_factory=list)
    title: str | None = None
    created_at: float = 0.0
    updated_at: float = 0.0
    # running totals over every turn of this session (filled by subagent sessions)
    usage: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "version": SESSION_VERSION,
            "id": self.id,
            "agent_type": self.agent_type,
            "project_root": self.project_root,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "usage": self.usage,
            "messages": messages_to_dict(self.messages),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Session":
        return cls(
            id=data["id"],
            agent_type=data["agent_type"],
            project_root=data["project_root"],
            messages=messages_from_dict(data.get("messages", [])),
            title=data.get("title"),
            created_at=data.get("created_at", 0.0),
            updated_at=data.get("updated_at", 0.0),
            usage=data.get("usage") or {},
        )


@dataclass
class SessionSummary:
    """Lightweight view — no messages loaded."""
    id: str
    agent_type: str
    project_root: str
    title: str | None
    created_at: float
    updated_at: float
    message_count: int


# ---------------------------------------------------------------------- store

class SessionStore:
    def __init__(self, sessions_dir: Path | None = None) -> None:
        self.sessions_dir = Path(sessions_dir or DEFAULT_SESSIONS_DIR)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ write
    def create(
        self, agent_type: str, project_root: Path, title: str | None = None
    ) -> Session:
        now = time.time()
        session = Session(
            id=uuid.uuid4().hex[:12],
            agent_type=agent_type,
            project_root=str(project_root),
            messages=[],
            title=title,
            created_at=now,
            updated_at=now,
        )
        self.save(session)
        return session

    def save(self, session: Session) -> None:
        session.updated_at = time.time()
        path = self._path(session.id)

        # atomic write — Ctrl+C during save can never leave a partial file
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(session.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(path)

        meta_path = path.with_suffix(".meta.json")
        tmp_meta = meta_path.with_suffix(".tmp")
        tmp_meta.write_text(
            json.dumps(
                {
                    "id": session.id,
                    "agent_type": session.agent_type,
                    "project_root": session.project_root,
                    "title": session.title,
                    "created_at": session.created_at,
                    "updated_at": session.updated_at,
                    "message_count": len(session.messages),
                    "usage": session.usage,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        tmp_meta.replace(meta_path)

    def delete(self, session_id: str) -> None:
        for suffix in (".json", ".meta.json"):
            path = self._path(session_id).with_suffix(suffix)
            if path.is_file():
                path.unlink()

    # ------------------------------------------------------------------ read
    def load(self, session_id: str) -> Session:
        path = self._resolve(session_id)
        return Session.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def list(
        self, project_root: Path | None = None, limit: int = 50
    ) -> list[SessionSummary]:
        wanted = str(project_root) if project_root is not None else None
        rows: list[SessionSummary] = []
        for path in self.sessions_dir.glob("*.meta.json"):
            try:
                meta = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if wanted is not None and meta.get("project_root") != wanted:
                continue
            rows.append(SessionSummary(
                id=meta["id"],
                agent_type=meta["agent_type"],
                project_root=meta["project_root"],
                title=meta.get("title"),
                created_at=meta.get("created_at", 0.0),
                updated_at=meta.get("updated_at", 0.0),
                message_count=meta.get("message_count", 0),
            ))
        rows.sort(key=lambda s: s.updated_at, reverse=True)
        return rows[:limit]

    def latest(self, project_root: Path | None = None) -> Session | None:
        listed = self.list(project_root, limit=1)
        return self.load(listed[0].id) if listed else None

    def exists(self, session_id: str) -> bool:
        try:
            self._resolve(session_id)
            return True
        except (FileNotFoundError, ValueError):
            return False

    # ------------------------------------------------------------------ internals
    def _path(self, session_id: str) -> Path:
        return self.sessions_dir / f"{session_id}.json"

    def _resolve(self, session_id: str) -> Path:
        """Exact id, or unique prefix (so /resume abc works for abc123def456)."""
        exact = self._path(session_id)
        if exact.is_file():
            return exact
        matches = [
            p for p in self.sessions_dir.glob(f"{session_id}*.json")
            if not p.name.endswith(".meta.json")
        ]
        if not matches:
            raise FileNotFoundError(f"No session '{session_id}'")
        if len(matches) > 1:
            raise ValueError(f"Ambiguous session prefix '{session_id}': {len(matches)} matches")
        return matches[0]
