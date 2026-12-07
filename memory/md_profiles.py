"""
memory/md_profiles.py — Markdown profile manager for owner_memory.md and inba_behavior.md.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path

_MEM_DIR = Path(__file__).resolve().parent
OWNER_MEMORY_PATH = _MEM_DIR / "owner_memory.md"
INBA_BEHAVIOR_PATH = _MEM_DIR / "inba_behavior.md"

_DEFAULT_OWNER_MD = """# Owner Memory (`owner_memory.md`)

Persistent profile and personal details about the owner.

## Profile
- **Name:** Ugesh

## Owner Details & Memories
"""

_DEFAULT_BEHAVIOR_MD = """# INBA Behavior & Identity (`inba_behavior.md`)

Live behavior settings and self-notes for INBA v3.

## Language Settings
- **Primary Language:** Tanglish (Tamil + English code-switching, mirroring user's language)
- **Tamil Style:** Colloquial spoken Tamil

## Personality & Tone
- **Core Traits:** Caring, Friendly, Sarcastic, Intelligent

## Behavior Rules & Self-Notes
"""


def ensure_md_profiles() -> None:
    _MEM_DIR.mkdir(parents=True, exist_ok=True)
    if not OWNER_MEMORY_PATH.exists():
        OWNER_MEMORY_PATH.write_text(_DEFAULT_OWNER_MD, encoding="utf-8")
    if not INBA_BEHAVIOR_PATH.exists():
        INBA_BEHAVIOR_PATH.write_text(_DEFAULT_BEHAVIOR_MD, encoding="utf-8")


def append_owner_memory(detail: str, category: str = "notes") -> bool:
    """Append a timestamped owner detail to owner_memory.md if not already present."""
    ensure_md_profiles()
    clean = " ".join((detail or "").strip().split())
    if not clean:
        return False
    text = OWNER_MEMORY_PATH.read_text(encoding="utf-8")
    if clean.lower() in text.lower():
        return False
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    cat = (category or "notes").strip()
    entry = f"- [{stamp}] ({cat}) {clean}\n"
    if not text.endswith("\n"):
        text += "\n"
    OWNER_MEMORY_PATH.write_text(text + entry, encoding="utf-8")
    return True


def update_inba_behavior(language: str = "", tone: str = "", rule: str = "") -> str:
    """Update language, tone, or append a self-note/rule in inba_behavior.md."""
    ensure_md_profiles()
    text = INBA_BEHAVIOR_PATH.read_text(encoding="utf-8")
    changes: list[str] = []

    if language and language.strip():
        lang = language.strip()
        if re.search(r"^- \*\*Primary Language:\*\*.*$", text, flags=re.MULTILINE):
            text = re.sub(
                r"^- \*\*Primary Language:\*\*.*$",
                f"- **Primary Language:** {lang}",
                text,
                count=1,
                flags=re.MULTILINE,
            )
        else:
            text += f"\n- **Primary Language:** {lang}\n"
        changes.append(f"language -> {lang}")

    if tone and tone.strip():
        t = tone.strip()
        if re.search(r"^- \*\*Core Traits:\*\*.*$", text, flags=re.MULTILINE):
            text = re.sub(
                r"^- \*\*Core Traits:\*\*.*$",
                f"- **Core Traits:** {t}",
                text,
                count=1,
                flags=re.MULTILINE,
            )
        else:
            text += f"\n- **Core Traits:** {t}\n"
        changes.append(f"tone -> {t}")

    if rule and rule.strip():
        r = " ".join(rule.strip().split())
        if r.lower() not in text.lower():
            if not text.endswith("\n"):
                text += "\n"
            text += f"- {r}\n"
            changes.append(f"added rule: {r}")

    INBA_BEHAVIOR_PATH.write_text(text, encoding="utf-8")
    return ", ".join(changes) if changes else "No changes needed in inba_behavior.md."


def format_md_profiles_for_prompt(max_chars: int = 1600) -> str:
    """Return compact Markdown profile sections for system prompt injection."""
    ensure_md_profiles()
    owner_txt = OWNER_MEMORY_PATH.read_text(encoding="utf-8").strip()
    behav_txt = INBA_BEHAVIOR_PATH.read_text(encoding="utf-8").strip()
    half = max_chars // 2
    if len(owner_txt) > half:
        owner_txt = owner_txt[-half:]
    if len(behav_txt) > half:
        behav_txt = behav_txt[:half]
    return (
        f"[OWNER MEMORY (memory/owner_memory.md)]\n{owner_txt}\n\n"
        f"[INBA BEHAVIOR (memory/inba_behavior.md)]\n{behav_txt}\n\n"
    )
