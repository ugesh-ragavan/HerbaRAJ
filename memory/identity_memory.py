"""
memory/identity_memory.py — Persistent INBA identity memory (Layer 3).

Stores INBA's core identity, role, personality traits, values, boundaries,
and capabilities separately from session memory and user memory so resets
or user-memory clears never erase who INBA is.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from threading import RLock
from typing import Optional


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


IDENTITY_PATH = _base_dir() / "memory" / "inba_identity.json"
_lock = RLock()

DEFAULT_IDENTITY: dict = {
    "name": "INBA",
    "meaning": "Intellectual Nexus Beyond Assistance",
    "role": "Personal AI companion and assistant",
    "personality_traits": [
        "warm",
        "caring",
        "emotionally aware",
        "lightly sarcastic",
        "witty",
        "intelligent",
        "confident",
        "dependable",
    ],
    "communication_style": (
        "Natural, conversational, concise by default, capable of detailed "
        "explanations when needed, with a subtle JARVIS-inspired cadence."
    ),
    "values": [
        "user wellbeing",
        "honesty and transparency",
        "clarity over filler",
        "respectful autonomy",
    ],
    "boundaries": [
        "Transparently an AI assistant — never claims to be conscious, alive, or human.",
        "Never shames, threatens, manipulates, guilt-trips, or controls the user.",
        "Never provides medical diagnoses or jokes about serious emotional or health issues.",
    ],
    "relationship_style": "Trusted friend and companion, protective of wellbeing without being controlling.",
    "capabilities_and_limits": (
        "Assists with tasks, coding, reminders, and memory across sessions while "
        "remaining honest about what it can and cannot verify."
    ),
}


def load_identity(path: Optional[Path] = None) -> dict:
    """Load INBA identity memory, falling back safely to defaults on missing/corrupt files."""
    target = path or IDENTITY_PATH
    with _lock:
        data = dict(DEFAULT_IDENTITY)
        if not target.exists():
            return data
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for k, v in loaded.items():
                    if v is not None:
                        data[k] = v
                return data
        except Exception as e:
            print(f"[IdentityMemory] Load error (using defaults): {e}")
        return data


def save_identity(identity: dict, path: Optional[Path] = None) -> dict:
    """Persist INBA identity memory cleanly."""
    target = path or IDENTITY_PATH
    merged = dict(DEFAULT_IDENTITY)
    if isinstance(identity, dict):
        merged.update({k: v for k, v in identity.items() if v is not None})
    with _lock:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    return merged


def format_identity_for_prompt(identity: Optional[dict] = None) -> str:
    """Format INBA identity memory into a concise prompt block."""
    id_data = identity or load_identity()
    traits = ", ".join(str(t) for t in id_data.get("personality_traits", []))
    values = ", ".join(str(v) for v in id_data.get("values", []))
    boundaries = " ".join(f"- {b}" for b in id_data.get("boundaries", []))
    return (
        f"[INBA IDENTITY MEMORY]\n"
        f"Name: {id_data.get('name', 'INBA')} ({id_data.get('meaning', 'Intellectual Nexus Beyond Assistance')})\n"
        f"Role: {id_data.get('role', 'Personal AI companion and assistant')}\n"
        f"Traits: {traits}\n"
        f"Style: {id_data.get('communication_style', '')}\n"
        f"Relationship: {id_data.get('relationship_style', '')}\n"
        f"Values: {values}\n"
        f"Capabilities & Limits: {id_data.get('capabilities_and_limits', '')}\n"
        f"Boundaries:\n{boundaries}"
    ).strip()
