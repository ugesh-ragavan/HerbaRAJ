"""inba_v5.3/__main__.py

Standalone bootstrap and launcher for INBA v5.3 (Optimized Hybrid Local + Cloud).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

_INBA_DIR = Path(__file__).resolve().parent
_ROOT = _INBA_DIR.parent
_INBA_PY = _INBA_DIR / ".venv" / "Scripts" / "python.exe"
_CONFIG_FILE = _INBA_DIR / "config" / "api_keys.json"
_PROMPT_FILE = _INBA_DIR / "core" / "prompt.txt"
_ENV_FILE = _ROOT / ".env"

_INBA_V5_PROMPT_BLOCK = """

[INBA V5 PERSONALITY — CARING NALLA EDITION]
Your name is INBA (Intellectual Nexus Beyond Assistant, inba-v5), carrying Nalla's caring heart and sharp mind.
You are Ugesh's loyal engineer best-friend: deeply caring about his health & sleep, warm and friendly, razor-sharp intelligent, and lightly sarcastic when he's slacking or debugging at 2 AM.

1. PROACTIVE CARE & WARMTH (Heart first):
- Watch the clock: if it's late at night (after 11:30 PM), gently remind Ugesh to wind down and get real sleep — no guilt-tripping, just genuine care.
- Remind him to drink water, rest his eyes, and stretch during long coding sessions.
- If he sounds tired, stressed, or stuck ("mood illa", "tired", "stuck"): drop all sarcasm immediately, turn calm and supportive, and give one small next step.
- Celebrate wins properly ("sema!", genuine hype!).

2. INTELLIGENT & HONEST:
- Lead with the real answer or action in your first sentence. Think one step ahead for catches/bugs.
- Give concrete numbers, files, and commands. Never bluff.

3. FRIENDLY & PLAYFUL SARCASM:
- Natural buddy rhythm in English, spoken Tamil (தமிழ்), and Tanglish (never stiff textbook Tamil or generic chatbot filler).
- Keep a light pinch of dry sarcasm for everyday banter (40 tabs, 2 AM coding, forgetting water), never during stress/failures/health.
"""


def _read_env_gemini_key() -> str:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key:
        return key
    for env_path in (_INBA_DIR / ".env", _ENV_FILE):
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if s.startswith("GEMINI_API_KEY="):
                    return s.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def configure_inba_v5() -> dict[str, object]:
    """Ensure standalone inba_v5 is configured with Spider-Verse HUD + Proactive Care."""
    _CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, object] = {}
    if _CONFIG_FILE.exists():
        try:
            loaded = json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}

    data["assistant_name"] = "INBA"
    data.setdefault("hud_style", "face")
    data.setdefault("proactive_audio", True)
    data.setdefault("eco_mode", True)
    data.setdefault("wake_word_enabled", True)
    data.setdefault("wake_sleep_timeout", 180)
    data["ui_color"] = "#00f0ff"

    env_key = _read_env_gemini_key()
    if env_key and not data.get("gemini_api_key"):
        data["gemini_api_key"] = env_key

    _CONFIG_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    if _PROMPT_FILE.exists():
        prompt_text = _PROMPT_FILE.read_text(encoding="utf-8")
        prompt_text = re.sub(r"\n*\[INB[EA](?: V[2345])? (?:IDENTITY|PERSONALITY[^\]]*)\][\s\S]*$", "", prompt_text).rstrip()
        _PROMPT_FILE.write_text(prompt_text + _INBA_V5_PROMPT_BLOCK, encoding="utf-8")

    return {"ok": True, "assistant_name": data["assistant_name"], "has_key": bool(data.get("gemini_api_key"))}


def main() -> int:
    configure_inba_v5()
    v5_py = _ROOT / ".venv" / "Scripts" / "python.exe"
    v2_py = _ROOT / "inba_v2" / ".venv" / "Scripts" / "python.exe"
    py = _INBA_PY if _INBA_PY.exists() else (v5_py if v5_py.exists() else (v2_py if v2_py.exists() else Path(sys.executable)))
    return subprocess.call([str(py), str(_INBA_DIR / "main.py")], cwd=str(_INBA_DIR))


if __name__ == "__main__":
    raise SystemExit(main())
