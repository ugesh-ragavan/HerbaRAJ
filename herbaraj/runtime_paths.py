"""Runtime path resolution for both source checkouts and frozen/installed executables."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    """Return read-only bundled assets root (_MEIPASS when frozen, else repo root)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _is_dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def get_data_dir() -> Path:
    """Return writable user-data root (repo root in dev; exe dir if writable else %LOCALAPPDATA%/HerbaRAJ)."""
    if not is_frozen():
        return Path(__file__).resolve().parent.parent

    exe_dir = Path(sys.executable).resolve().parent
    if _is_dir_writable(exe_dir / "config"):
        return exe_dir

    local_app = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HerbaRAJ"
    local_app.mkdir(parents=True, exist_ok=True)
    return local_app


def resolve_bundle_asset(*parts: str) -> Path:
    """Look up a bundled resource across executable dir and _MEIPASS."""
    candidates = [get_data_dir().joinpath(*parts)]
    if is_frozen():
        candidates.append(Path(sys.executable).resolve().parent.joinpath(*parts))
        candidates.append(get_bundle_dir().joinpath(*parts))
    else:
        candidates.append(get_bundle_dir().joinpath(*parts))
    for p in candidates:
        if p.exists():
            return p
    return candidates[-1]


def seed_user_data_if_needed() -> None:
    """Initialize writable config/, memory/, and seed catalog database on first frozen launch."""
    if not is_frozen():
        return
    data_dir = get_data_dir()
    cfg_dir = data_dir / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "reports").mkdir(parents=True, exist_ok=True)
    (data_dir / "memory").mkdir(parents=True, exist_ok=True)

    db_target = cfg_dir / "herbaraj.db"
    if not db_target.exists():
        seed_db = resolve_bundle_asset("config", "herbaraj_seed.db")
        if seed_db.exists():
            shutil.copy2(seed_db, db_target)

    api_keys = cfg_dir / "api_keys.json"
    if not api_keys.exists():
        api_keys.write_text("{}\n", encoding="utf-8")
