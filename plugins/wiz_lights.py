"""
WiZ Smart Lights plugin for INBA v3 (adapted from Jarvis-home-itsMustafamr/lights.py).

Controls WiZ smart bulbs over local LAN via UDP JSON-RPC (`setPilot` on port 38899).
Zero cloud dependency. Works with a specific bulb IP (via plugin settings or WIZ_IP
env var) or LAN broadcast (`255.255.255.255`) when no IP is configured.
"""
from __future__ import annotations

import json
import os
import re
import socket
from typing import Any

WIZ_PORT = 38899
DEFAULT_WIZ_IP = "255.255.255.255"

COLORS: dict[str, tuple[int, int, int]] = {
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "blue": (0, 80, 255),
    "purple": (160, 32, 240),
    "violet": (160, 32, 240),
    "pink": (255, 105, 180),
    "orange": (255, 100, 0),
    "yellow": (255, 220, 0),
    "cyan": (0, 255, 255),
    "teal": (0, 200, 180),
    "white": (255, 255, 255),
}

PLUGIN_SETTINGS = {
    "wiz_ip": {
        "label": "WiZ Bulb IP (or 255.255.255.255 for LAN broadcast)",
        "type": "string",
        "default": "",
    }
}

PLUGIN = {
    "name": "wiz_lights",
    "description": (
        "Control local WiZ smart lights/bulbs on the Wi-Fi network: turn on or off, "
        "change brightness (dim/bright/percentage), set warm/cool white, or set a color "
        "(red, blue, green, purple, pink, orange, yellow, cyan, white)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "One of: on, off, color, warm, cool, dim, bright, brightness, status",
            },
            "color": {
                "type": "STRING",
                "description": "Color name when action is color (e.g. blue, red, warm, cool).",
            },
            "brightness": {
                "type": "INTEGER",
                "description": "Optional brightness percentage 10..100.",
            },
            "ip": {
                "type": "STRING",
                "description": "Optional target bulb IPv4 address override.",
            },
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "Control local WiZ smart lights (on/off, brightness, color, warm/cool).",
}


def _resolve_wiz_ip(explicit_ip: str = "") -> str:
    if explicit_ip and explicit_ip.strip():
        return explicit_ip.strip()
    try:
        from memory.config_manager import get_plugin_config
        cfg = get_plugin_config("wiz_lights") or {}
        cfg_ip = str(cfg.get("wiz_ip") or "").strip()
        if cfg_ip:
            return cfg_ip
    except Exception:
        pass
    env_ip = os.getenv("WIZ_IP", "").strip()
    return env_ip or DEFAULT_WIZ_IP


def send_pilot(params: dict[str, Any], ip: str = "") -> tuple[bool, str]:
    """Send a WiZ `setPilot` UDP packet and wait briefly for an ack."""
    target_ip = _resolve_wiz_ip(ip)
    payload = json.dumps({"id": 1, "method": "setPilot", "params": params}).encode("utf-8")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(0.8)
        if target_ip == "255.255.255.255" or target_ip.endswith(".255"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(payload, (target_ip, WIZ_PORT))
        try:
            data, addr = sock.recvfrom(1024)
            resp = json.loads(data.decode("utf-8", errors="replace"))
            ok = bool(resp.get("result", {}).get("success", True))
            return ok, f"Ack from {addr[0]}"
        except socket.timeout:
            # Broadcast or sleeping bulbs may not ack; report clearly
            return True, f"Sent to {target_ip}:{WIZ_PORT} (no UDP reply)"
    except Exception as e:
        return False, str(e)
    finally:
        sock.close()


def control_lights_from_text(text: str, ip: str = "") -> tuple[bool, str]:
    """Parse a natural-language light command (English/Tanglish) and execute it."""
    q = text.lower().strip()
    params: dict[str, Any] = {}
    desc = ""

    if re.search(r"\b(off|shut|aana|niruthu|moodu)\b", q):
        params = {"state": False}
        desc = "Lights turned off."
    elif re.search(r"\bwarm\b", q):
        params = {"state": True, "temp": 2700, "dimming": 80}
        desc = "Lights set to warm white."
    elif re.search(r"\b(cool|daylight)\b", q):
        params = {"state": True, "temp": 5500, "dimming": 90}
        desc = "Lights set to cool daylight."
    elif re.search(r"\bdim\b", q):
        params = {"state": True, "dimming": 25}
        desc = "Lights dimmed to 25%."
    elif re.search(r"\bbright(er|en)?\b", q):
        params = {"state": True, "dimming": 100}
        desc = "Lights set to 100% brightness."
    else:
        pct_match = re.search(r"\b(\d{1,3})\s*%", q)
        color_match = next((c for c in COLORS if re.search(rf"\b{c}\b", q)), None)
        if color_match:
            r, g, b = COLORS[color_match]
            params = {"state": True, "r": r, "g": g, "b": b, "dimming": 90}
            desc = f"Lights set to {color_match}."
        elif pct_match:
            pct = max(10, min(100, int(pct_match.group(1))))
            params = {"state": True, "dimming": pct}
            desc = f"Lights set to {pct}% brightness."
        elif re.search(r"\b(on|poadu|podu|eriyavai)\b", q):
            params = {"state": True}
            desc = "Lights turned on."
        else:
            return False, "Didn't recognize a light action."

    ok, detail = send_pilot(params, ip=ip)
    if not ok:
        return False, f"Couldn't reach WiZ light: {detail}"
    return True, f"{desc} ({detail})"


def run(parameters: dict, player=None, session_memory=None) -> str:
    action = str(parameters.get("action") or "").strip().lower()
    color = str(parameters.get("color") or "").strip().lower()
    brightness = parameters.get("brightness")
    ip = str(parameters.get("ip") or "").strip()

    params: dict[str, Any] = {}
    summary = ""

    if action == "off":
        params = {"state": False}
        summary = "Turned the WiZ lights off."
    elif action == "on":
        params = {"state": True}
        if isinstance(brightness, (int, float)):
            params["dimming"] = max(10, min(100, int(brightness)))
        summary = "Turned the WiZ lights on."
    elif action == "warm":
        params = {"state": True, "temp": 2700, "dimming": int(brightness or 80)}
        summary = "Set lights to warm white."
    elif action == "cool":
        params = {"state": True, "temp": 5500, "dimming": int(brightness or 90)}
        summary = "Set lights to cool white."
    elif action == "dim":
        params = {"state": True, "dimming": int(brightness or 25)}
        summary = f"Dimmed lights to {params['dimming']}%."
    elif action in ("bright", "brightness"):
        pct = max(10, min(100, int(brightness if brightness is not None else 100)))
        params = {"state": True, "dimming": pct}
        summary = f"Set light brightness to {pct}%."
    elif action == "color":
        if color in COLORS:
            r, g, b = COLORS[color]
            params = {"state": True, "r": r, "g": g, "b": b, "dimming": int(brightness or 90)}
            summary = f"Set lights to {color}."
        elif color == "warm":
            params = {"state": True, "temp": 2700, "dimming": int(brightness or 80)}
            summary = "Set lights to warm white."
        elif color == "cool":
            params = {"state": True, "temp": 5500, "dimming": int(brightness or 90)}
            summary = "Set lights to cool white."
        else:
            return f"Unknown color '{color}'. Supported: {', '.join(COLORS)}."
    else:
        ok, msg = control_lights_from_text(f"{action} {color}".strip(), ip=ip)
        summary = msg

    if params:
        ok, detail = send_pilot(params, ip=ip)
        if not ok:
            summary = f"Failed to control WiZ lights: {detail}"
        else:
            summary = f"{summary} ({detail})"

    if player:
        try:
            player.write_log(f"INBA: {summary}")
        except Exception:
            pass
    return summary
