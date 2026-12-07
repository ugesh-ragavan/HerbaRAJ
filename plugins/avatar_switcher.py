"""
Plugin to switch INBA v4's avatar style between:
  1. pixel_boy   (Pixelated Handsome Boy)
  2. minimal_boy (Minimal Abstract Boy Character)
  3. cute_robot  (Cute Little Robot)
"""
from __future__ import annotations

PLUGIN = {
    "name": "set_avatar_style",
    "description": (
        "Switch INBA's visual avatar character or trigger an expressive emotion/dance. "
        "Styles: 'handsome_boy', 'minimal_boy', 'cute_robot', 'holo_blob'. "
        "Emotions: 'happy', 'dance', 'sarcastic', 'caring', 'excited', 'neutral'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "style": {
                "type": "STRING",
                "description": "Optional avatar style: handsome_boy, minimal_boy, cute_robot, holo_blob",
            },
            "emotion": {
                "type": "STRING",
                "description": "Optional emotion/animation: happy, dance, sarcastic, caring, excited, neutral",
            },
        },
        "required": [],
    },
    "tier": "extra",
    "brief": "Switch INBA's avatar style or trigger dance/emotion.",
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    style = str(parameters.get("style") or "").strip().lower()
    emotion = str(parameters.get("emotion") or "").strip().lower()
    msgs: list[str] = []

    if style:
        if player is not None and hasattr(player, "set_avatar_style"):
            player.set_avatar_style(style)
        else:
            from memory.config_manager import save_avatar_style
            save_avatar_style(style)
        msgs.append(f"Switched avatar to {style.replace('_', ' ').title()}")

    if emotion and player is not None and hasattr(player, "set_avatar_emotion"):
        player.set_avatar_emotion(emotion, 6.0)
        msgs.append(f"triggered '{emotion}' expression")

    return ". ".join(msgs) + "." if msgs else "No avatar change requested."
