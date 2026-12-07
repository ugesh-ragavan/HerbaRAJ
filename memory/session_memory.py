"""
memory/session_memory.py — Layer 1: Ephemeral Session Memory & Midnight Reset.

Stores the active conversation session (messages, timestamps, session_id,
local_date, timezone, status, temporary context notes) separately from
User Memory (long_term.json) and INBA Identity Memory (inba_identity.json).
"""
from __future__ import annotations

import datetime
import json
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Optional


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


DEFAULT_SESSIONS_DIR = _base_dir() / "memory" / "sessions"

MANUAL_RESTART_MESSAGE = (
    "Fresh session started. I've kept the important things I remember about you, "
    "but this conversation starts clean."
)
MIDNIGHT_RESET_MESSAGE = (
    "New day, fresh session. I still remember the important things about you, "
    "but yesterday's chat has been archived."
)


@dataclass(frozen=True)
class ResetResult:
    reset: bool
    reason: str
    old_session_id: str
    new_session_id: str
    message: str


def _local_now(now_dt: Optional[datetime.datetime] = None) -> datetime.datetime:
    if now_dt is not None:
        if now_dt.tzinfo is None:
            return now_dt.astimezone()
        return now_dt
    return datetime.datetime.now().astimezone()


def _tz_label(dt: datetime.datetime) -> str:
    name = dt.tzname() or "LOCAL"
    offset = dt.strftime("%z")
    return f"{name} ({offset})" if offset else name


def _new_session_id(dt: datetime.datetime) -> str:
    return f"{dt.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"


class SessionManager:
    """Thread-safe manager for current session memory, archiving, and midnight resets."""

    def __init__(
        self,
        sessions_dir: Optional[Path] = None,
        *,
        max_messages: int = 120,
        max_stored_sessions: int = 30,
        archive_old: bool = True,
        auto_midnight_reset: bool = True,
        now_dt: Optional[datetime.datetime] = None,
    ) -> None:
        self._dir = Path(sessions_dir) if sessions_dir else DEFAULT_SESSIONS_DIR
        self._current_file = self._dir / "current_session.json"
        self._lock = RLock()
        self._max_messages = max(10, int(max_messages))
        self._max_stored_sessions = max(1, int(max_stored_sessions))
        self._archive_old = bool(archive_old)
        self._auto_midnight_reset = bool(auto_midnight_reset)
        self._session: dict = {}
        self._load_or_init(now_dt=now_dt)

    def _new_session_dict(self, dt: datetime.datetime) -> dict:
        iso = dt.isoformat(timespec="seconds")
        return {
            "session_id": _new_session_id(dt),
            "created_at": iso,
            "last_activity_at": iso,
            "local_date": dt.date().isoformat(),
            "timezone": _tz_label(dt),
            "status": "active",
            "context_notes": [],
            "summary": "",
            "messages": [],
        }

    def _save_locked(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._current_file.write_text(
            json.dumps(self._session, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _load_or_init(self, now_dt: Optional[datetime.datetime] = None) -> None:
        dt = _local_now(now_dt)
        with self._lock:
            self._dir.mkdir(parents=True, exist_ok=True)
            if self._current_file.exists():
                try:
                    loaded = json.loads(self._current_file.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict) and loaded.get("session_id"):
                        loaded.setdefault("messages", [])
                        loaded.setdefault("context_notes", [])
                        loaded.setdefault("summary", "")
                        loaded.setdefault("status", "active")
                        loaded.setdefault("local_date", dt.date().isoformat())
                        loaded.setdefault("timezone", _tz_label(dt))
                        self._session = loaded
                        print(f"[Session] Loaded session {self._session['session_id']} ({self._session['local_date']})")
                        return
                except Exception as e:
                    print(f"[Session] Corrupted session file, starting fresh: {e}")

            self._session = self._new_session_dict(dt)
            self._save_locked()
            print(f"[Session] Started new session {self._session['session_id']} ({self._session['local_date']})")

    def _archive_locked(self, dt: datetime.datetime, status: str) -> None:
        old = dict(self._session)
        old["status"] = status
        old["closed_at"] = dt.isoformat(timespec="seconds")
        if self._archive_old and status == "archived":
            archive_path = self._dir / f"archive_{old['session_id']}.json"
            archive_path.write_text(
                json.dumps(old, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            self._prune_archives_locked()
        print(f"[Session] Ended session {old['session_id']} (status={status})")

    def _prune_archives_locked(self) -> None:
        archives = sorted(
            self._dir.glob("archive_*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for stale in archives[self._max_stored_sessions:]:
            try:
                stale.unlink()
            except OSError:
                pass

    def configure(
        self,
        *,
        max_messages: Optional[int] = None,
        max_stored_sessions: Optional[int] = None,
        archive_old: Optional[bool] = None,
        auto_midnight_reset: Optional[bool] = None,
    ) -> None:
        with self._lock:
            if max_messages is not None:
                self._max_messages = max(10, int(max_messages))
            if max_stored_sessions is not None:
                self._max_stored_sessions = max(1, int(max_stored_sessions))
            if archive_old is not None:
                self._archive_old = bool(archive_old)
            if auto_midnight_reset is not None:
                self._auto_midnight_reset = bool(auto_midnight_reset)

    def current_session(self) -> dict:
        with self._lock:
            return dict(self._session)

    def session_id(self) -> str:
        with self._lock:
            return str(self._session.get("session_id", ""))

    def add_message(
        self,
        role: str,
        content: str,
        *,
        now_dt: Optional[datetime.datetime] = None,
    ) -> dict:
        dt = _local_now(now_dt)
        clean_role = (role or "user").strip().lower()
        clean_text = (content or "").strip()
        if not clean_text:
            return self.current_session()
        with self._lock:
            msgs = list(self._session.get("messages") or [])
            msgs.append({
                "role": clean_role,
                "content": clean_text,
                "timestamp": dt.isoformat(timespec="seconds"),
            })
            if len(msgs) > self._max_messages:
                msgs = msgs[-self._max_messages:]
            self._session["messages"] = msgs
            self._session["last_activity_at"] = dt.isoformat(timespec="seconds")
            self._save_locked()
            return dict(self._session)

    def add_context_note(self, note: str, *, now_dt: Optional[datetime.datetime] = None) -> None:
        clean = " ".join((note or "").strip().split())
        if not clean:
            return
        dt = _local_now(now_dt)
        with self._lock:
            notes = list(self._session.get("context_notes") or [])
            if clean not in notes:
                notes.append(clean)
            self._session["context_notes"] = notes[-20:]
            self._session["last_activity_at"] = dt.isoformat(timespec="seconds")
            self._save_locked()

    def set_summary(self, summary: str) -> None:
        with self._lock:
            self._session["summary"] = (summary or "").strip()
            self._save_locked()

    def restart_session(
        self,
        *,
        reason: str = "manual",
        now_dt: Optional[datetime.datetime] = None,
    ) -> ResetResult:
        dt = _local_now(now_dt)
        with self._lock:
            old_id = str(self._session.get("session_id", ""))
            status = "archived" if self._archive_old else "closed"
            if old_id:
                self._archive_locked(dt, status=status)
            self._session = self._new_session_dict(dt)
            self._save_locked()
            new_id = str(self._session["session_id"])
            print(f"[Session] Restarted ({reason}): {old_id} -> {new_id}")
            msg = MIDNIGHT_RESET_MESSAGE if reason == "midnight" else MANUAL_RESTART_MESSAGE
            return ResetResult(
                reset=True,
                reason=reason,
                old_session_id=old_id,
                new_session_id=new_id,
                message=msg,
            )

    def check_midnight_reset(
        self,
        now_dt: Optional[datetime.datetime] = None,
    ) -> ResetResult:
        """Reset session if local calendar date changed since the session started."""
        dt = _local_now(now_dt)
        today_str = dt.date().isoformat()
        with self._lock:
            cur_id = str(self._session.get("session_id", ""))
            stored_date = str(self._session.get("local_date", ""))
            if not self._auto_midnight_reset:
                return ResetResult(False, "disabled", cur_id, cur_id, "")
            if stored_date == today_str:
                return ResetResult(False, "same_day", cur_id, cur_id, "")
            return self.restart_session(reason="midnight", now_dt=dt)

    def list_archives(self) -> list[dict]:
        with self._lock:
            out: list[dict] = []
            for p in sorted(self._dir.glob("archive_*.json"),
                            key=lambda f: f.stat().st_mtime, reverse=True):
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        out.append({
                            "session_id": data.get("session_id", ""),
                            "local_date": data.get("local_date", ""),
                            "status": data.get("status", "archived"),
                            "message_count": len(data.get("messages") or []),
                        })
                except Exception:
                    continue
            return out
