"""
Plugin to update INBA's own behavior/language profile (inba_behavior.md)
and append owner details to owner_memory.md.
"""
from __future__ import annotations

PLUGIN = {
    "name": "update_inba_behavior",
    "description": (
        "Update INBA's own behavior file (memory/inba_behavior.md) when the user asks "
        "INBA to change his speaking language (e.g. Tamil, Tanglish, English), adjust his "
        "tone/personality, or add a permanent rule about how INBA himself should act."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "language": {
                "type": "STRING",
                "description": "New primary language/style (e.g. 'Tamil', 'Tanglish', 'English').",
            },
            "tone": {
                "type": "STRING",
                "description": "Updated personality/tone traits if requested.",
            },
            "rule": {
                "type": "STRING",
                "description": "A new self-note or behavior rule to add to inba_behavior.md.",
            },
        },
        "required": [],
    },
    "tier": "core",
    "brief": "Update INBA's language, tone, or behavior rules in inba_behavior.md.",
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    from memory.md_profiles import update_inba_behavior

    lang = str(parameters.get("language") or "").strip()
    tone = str(parameters.get("tone") or "").strip()
    rule = str(parameters.get("rule") or "").strip()
    summary = update_inba_behavior(language=lang, tone=tone, rule=rule)
    msg = f"Updated inba_behavior.md ({summary})."
    if player:
        try:
            player.write_log(f"INBA: {msg}")
        except Exception:
            pass
    return msg
