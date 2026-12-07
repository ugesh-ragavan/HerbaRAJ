"""
HUD Info Cards & Night Clock plugin for INBA v3.

Lets INBA display structured visual cards (weather forecast curve, step-by-step guide,
countdown timer pill) or toggle low-brightness Night Clock mode in the PyQt6 HUD.
"""
from __future__ import annotations

PLUGIN = {
    "name": "show_hud_card",
    "description": (
        "Display a visual card on the HUD (weather forecast card, step-by-step guide card, "
        "countdown timer pill) or toggle low-brightness Night Clock ambient mode."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "card_type": {
                "type": "STRING",
                "description": "One of: weather, guide, timer, night_on, night_off",
            },
            "title": {
                "type": "STRING",
                "description": "Title or city name for the card.",
            },
            "body": {
                "type": "STRING",
                "description": "Short summary or current weather condition.",
            },
            "steps": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "List of steps for a guide card.",
            },
            "seconds": {
                "type": "INTEGER",
                "description": "Countdown duration in seconds for a timer card.",
            },
        },
        "required": ["card_type"],
    },
    "tier": "extra",
    "brief": "Show visual weather/guide/timer cards or Night Clock on the HUD.",
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    ctype = str(parameters.get("card_type") or "").strip().lower()
    if player is None:
        return "HUD is not available."

    if ctype == "night_on" and hasattr(player, "set_night_mode"):
        player.set_night_mode(True)
        return "Night clock mode enabled."
    if ctype == "night_off" and hasattr(player, "set_night_mode"):
        player.set_night_mode(False)
        return "Returned to main HUD."

    if hasattr(player, "show_info_card"):
        payload = {
            "title": parameters.get("title") or ctype.title(),
            "city": parameters.get("title") or "Forecast",
            "condition": parameters.get("body") or "",
            "body": parameters.get("body") or "",
            "steps": parameters.get("steps") or [],
            "seconds": parameters.get("seconds") or 60,
            "label": parameters.get("title") or "Timer",
        }
        player.show_info_card(ctype, payload)
        return f"Displayed {ctype} card on HUD."
    return "HUD cards are not wired in this UI."
