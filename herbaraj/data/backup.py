"""Backup, export, and restore utilities for HerbaRAJ local data."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from herbaraj.data.database import DEFAULT_DB_PATH, get_connection, init_db


def export_database_copy(dest_path: Path, db_path: Optional[Path] = None) -> Path:
    """Copy the SQLite database file to dest_path."""
    src = Path(db_path) if db_path else DEFAULT_DB_PATH
    init_db(src)
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest


def restore_database_copy(src_path: Path, db_path: Optional[Path] = None) -> Path:
    """Restore the SQLite database file from src_path after basic validation."""
    src = Path(src_path)
    if not src.exists():
        raise FileNotFoundError(f"Backup file not found: {src}")
    # Validate it is a readable SQLite DB with customers table
    with get_connection(src) as conn:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='customers'"
        ).fetchone()
        if not row:
            raise ValueError("Selected file is not a valid HerbaRAJ database backup.")
    dest = Path(db_path) if db_path else DEFAULT_DB_PATH
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest


def export_json_snapshot(dest_path: Path, db_path: Optional[Path] = None) -> Path:
    """Export all HerbaRAJ tables to a human-readable JSON file."""
    src = Path(db_path) if db_path else DEFAULT_DB_PATH
    init_db(src)
    tables = [
        "coach",
        "customers",
        "body_composition_readings",
        "customer_notes",
        "follow_ups",
        "products",
        "communication_drafts",
    ]
    payload: Dict[str, Any] = {
        "exported_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "tables": {},
    }
    with get_connection(src) as conn:
        for table in tables:
            rows = conn.execute(f"SELECT * FROM {table}").fetchall()
            payload["tables"][table] = [dict(r) for r in rows]

    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return dest
