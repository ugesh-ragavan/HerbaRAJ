"""
Local regex fast-path router for INBA v3 (adapted from Jarvis-home-itsMustafamr/pipeline.py).

Handles high-confidence, zero-LLM-needed intents (time, date, WiZ smart lights,
quick timers, memory recall/save, and night-clock toggle) locally in <50ms without
spending Gemini tokens or waiting on a cloud roundtrip.
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class FastRouteResult:
    handled: bool
    reply: str = ""
    intent: str = ""
    card_type: str = ""
    card_payload: Optional[dict] = None


_RX_TIME = re.compile(
    r"^(?:what(?:'s| is)?\s+the\s+time|what\s+time\s+is\s+it|tell\s+me\s+the\s+time|time\s+please|time\s+enna|ippo\s+time\s+enna)\??$",
    re.IGNORECASE,
)
_RX_DATE = re.compile(
    r"^(?:what(?:'s| is)?\s+(?:today'?s\s+)?date|what\s+day\s+is\s+it|today'?s\s+date|date\s+enna|innaiku\s+date\s+enna)\??$",
    re.IGNORECASE,
)
_RX_LIGHTS = re.compile(
    r"\b(?:light|lights|bulb|bulbs|lamp|lamps|room\s+light)\b",
    re.IGNORECASE,
)
_RX_TIMER = re.compile(
    r"^(?:set\s+(?:a\s+)?)?timer\s+(?:for\s+)?(\d+)\s*(sec|secs|second|seconds|min|mins|minute|minutes|hr|hrs|hour|hours)\b"
    r"(?:\s+(?:for|called|named)\s+(.+))?$",
    re.IGNORECASE,
)
_RX_NIGHT_ON = re.compile(
    r"^(?:night\s*(?:clock|mode)\s*(?:on)?|enable\s+night\s*(?:clock|mode)|sleep\s+screen)\.?$",
    re.IGNORECASE,
)
_RX_NIGHT_OFF = re.compile(
    r"^(?:night\s*(?:clock|mode)\s*off|exit\s+night\s*(?:clock|mode)|wake\s+screen)\.?$",
    re.IGNORECASE,
)
_RX_REMEMBER = re.compile(
    r"^(?:remember\s+that|note\s+that|save\s+this)\s+(.+)$",
    re.IGNORECASE,
)
_RX_WHAT_REMEMBER = re.compile(
    r"^(?:what\s+do\s+you\s+remember(?:\s+about\s+me)?|show\s+(?:my\s+)?memor(?:y|ies)|list\s+(?:my\s+)?memor(?:y|ies)|what\s+do\s+you\s+know\s+about\s+me)\??$",
    re.IGNORECASE,
)
_RX_CLEAR_MEMORY = re.compile(
    r"^(?:clear\s+(?:all\s+)?(?:user\s+|my\s+)?memor(?:y|ies)|forget\s+everything(?:\s+about\s+me)?)\.?$",
    re.IGNORECASE,
)
_RX_FORGET = re.compile(
    r"^(?:forget(?:\s+that)?|remove\s+memory(?:\s+about)?)\s+(.+)$",
    re.IGNORECASE,
)
_RX_SET_LANG = re.compile(
    r"^(?:(?:talk|speak|reply|chat)\s+(?:in\s+)?(tamil|tanglish|english)(?:\s+only|\s+from\s+now(?:\s+on)?)?|"
    r"(tamil|tanglish|english)\s+(?:la|le)\s+pesu)\.?$",
    re.IGNORECASE,
)
_RX_OPEN_APP = re.compile(
    r"^(?:open|launch|start)\s+(chrome|google\s+chrome|notepad|calculator|calc|vscode|vs\s+code|explorer|file\s+explorer|terminal|cmd|powershell|spotify)\.?$",
    re.IGNORECASE,
)
_RX_SYS_STATUS = re.compile(
    r"^(?:system\s+status|cpu\s+(?:usage|status)|ram\s+(?:usage|status)|memory\s+usage|battery(?:\s+status)?|pc\s+status)\??$",
    re.IGNORECASE,
)
_RX_ECO_STATUS = re.compile(
    r"^(?:eco\s+status|token\s+savings|how\s+many\s+(?:calls|tokens)\s+saved)\??$",
    re.IGNORECASE,
)
_RX_AVATAR = re.compile(
    r"^(?:change|switch|set|use)\s+(?:your\s+|the\s+)?avatar(?:\s+to)?\s+"
    r"(handsome(?:\s+boy)?|dark(?:\s+boy)?|pixel(?:\s+boy|ated)?|minimal(?:\s+boy|abstract)?|abstract\s+boy|cute\s+robot|robot|holo(?:\s+blob)?|blob|liquid)\.?$",
    re.IGNORECASE,
)
_RX_DANCE = re.compile(
    r"^(?:dance|do\s+a\s+(?:happy\s+)?dance|celebrate|be\s+happy)\.?$",
    re.IGNORECASE,
)
_RX_CARE_STATUS = re.compile(
    r"^(?:care\s+status|water\s+reminder|hydration\s+status|break\s+status)\??$",
    re.IGNORECASE,
)

FAST_ROUTE_STATS = {"saved_calls": 0}


def _parse_seconds(amount: int, unit: str) -> int:
    u = unit.lower()
    if u.startswith("sec"):
        return amount
    if u.startswith("min"):
        return amount * 60
    if u.startswith("h"):
        return amount * 3600
    return amount * 60


def try_fast_route(
    text: str,
    *,
    schedule_timer: Optional[Callable[[int, str], None]] = None,
    toggle_night_mode: Optional[Callable[[bool], None]] = None,
    save_fact: Optional[Callable[[str], str]] = None,
    set_avatar: Optional[Callable[[str], None]] = None,
    set_emotion: Optional[Callable[[str, float], None]] = None,
) -> FastRouteResult:
    """Attempt to resolve `text` locally. Returns FastRouteResult(handled=False) if Gemini should handle it."""
    cleaned = (text or "").strip()
    if not cleaned:
        return FastRouteResult(handled=False)

    if _RX_TIME.match(cleaned):
        FAST_ROUTE_STATS["saved_calls"] += 1
        now_dt = datetime.datetime.now()
        now = now_dt.strftime("%I:%M %p").lstrip("0")
        if now_dt.hour >= 0 and now_dt.hour < 4:
            reply = f"It's {now}. Still debugging or just allergic to sleep?"
        elif "enna" in cleaned.lower():
            reply = f"Ippo time {now} boss."
        else:
            reply = f"It's {now} — right on schedule."
        return FastRouteResult(handled=True, reply=reply, intent="time")

    if _RX_DATE.match(cleaned):
        FAST_ROUTE_STATS["saved_calls"] += 1
        today = datetime.datetime.now().strftime("%A, %B %d, %Y")
        if "enna" in cleaned.lower():
            reply = f"Innaiku {today} boss."
        else:
            reply = f"Today's {today}."
        return FastRouteResult(handled=True, reply=reply, intent="date")

    if _RX_NIGHT_ON.match(cleaned) and toggle_night_mode is not None:
        FAST_ROUTE_STATS["saved_calls"] += 1
        toggle_night_mode(True)
        return FastRouteResult(handled=True, reply="Night clock on. Rest your eyes, I've got the watch.", intent="night_on")

    if _RX_NIGHT_OFF.match(cleaned) and toggle_night_mode is not None:
        FAST_ROUTE_STATS["saved_calls"] += 1
        toggle_night_mode(False)
        return FastRouteResult(handled=True, reply="Back to full HUD. Ready when you are.", intent="night_off")

    if _RX_LIGHTS.search(cleaned):
        try:
            from plugins.wiz_lights import control_lights_from_text
            ok, msg = control_lights_from_text(cleaned)
            if ok:
                FAST_ROUTE_STATS["saved_calls"] += 1
                return FastRouteResult(handled=True, reply=msg, intent="wiz_lights")
        except Exception:
            pass

    m_timer = _RX_TIMER.match(cleaned)
    if m_timer and schedule_timer is not None:
        FAST_ROUTE_STATS["saved_calls"] += 1
        amount = max(1, int(m_timer.group(1)))
        unit = m_timer.group(2)
        label = (m_timer.group(3) or "Timer").strip()
        secs = min(24 * 3600, _parse_seconds(amount, unit))
        schedule_timer(secs, label)
        return FastRouteResult(
            handled=True,
            reply=f"Got it — {amount} {unit} on the clock for {label}. Don't wander off.",
            intent="timer",
            card_type="timer",
            card_payload={"seconds": secs, "label": label},
        )

    m_rem = _RX_REMEMBER.match(cleaned)
    if m_rem and save_fact is not None:
        fact = m_rem.group(1).strip()
        if len(fact) >= 4:
            FAST_ROUTE_STATS["saved_calls"] += 1
            res = save_fact(fact)
            return FastRouteResult(handled=True, reply=res, intent="remember")

    if _RX_WHAT_REMEMBER.match(cleaned):
        FAST_ROUTE_STATS["saved_calls"] += 1
        try:
            from memory.memory_manager import list_user_memories
            return FastRouteResult(handled=True, reply=list_user_memories(), intent="list_memory")
        except Exception:
            pass

    if _RX_CLEAR_MEMORY.match(cleaned):
        FAST_ROUTE_STATS["saved_calls"] += 1
        try:
            from memory.memory_manager import clear_user_memory
            return FastRouteResult(handled=True, reply=clear_user_memory(), intent="clear_memory")
        except Exception:
            pass

    m_fgt = _RX_FORGET.match(cleaned)
    if m_fgt:
        query = m_fgt.group(1).strip()
        if len(query) >= 2:
            FAST_ROUTE_STATS["saved_calls"] += 1
            try:
                from memory.memory_manager import forget_by_query
                return FastRouteResult(handled=True, reply=forget_by_query(query), intent="forget_memory")
            except Exception:
                pass

    m_lang = _RX_SET_LANG.match(cleaned)
    if m_lang:
        FAST_ROUTE_STATS["saved_calls"] += 1
        lang = (m_lang.group(1) or m_lang.group(2) or "Tanglish").strip().title()
        try:
            from memory.md_profiles import update_inba_behavior
            update_inba_behavior(language=lang)
        except Exception:
            pass
        reply = (
            f"Seri boss, {lang} la pesalam! Updated inba_behavior.md."
            if lang in ("Tamil", "Tanglish")
            else f"Got it — switched my primary language to {lang} in inba_behavior.md."
        )
        return FastRouteResult(handled=True, reply=reply, intent="set_language")

    m_app = _RX_OPEN_APP.match(cleaned)
    if m_app:
        app_name = m_app.group(1).strip()
        try:
            from actions.open_app import open_app
            out = open_app(parameters={"app_name": app_name})
            FAST_ROUTE_STATS["saved_calls"] += 1
            return FastRouteResult(handled=True, reply=str(out), intent="open_app")
        except Exception:
            pass

    if _RX_SYS_STATUS.match(cleaned):
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=0.1)
            ram = psutil.virtual_memory().percent
            bat = psutil.sensors_battery()
            bat_str = f", battery {int(bat.percent)}%" if bat else ""
            FAST_ROUTE_STATS["saved_calls"] += 1
            return FastRouteResult(
                handled=True,
                reply=f"CPU at {cpu:.0f}%, RAM at {ram:.0f}%{bat_str}. Smooth sailing.",
                intent="system_status",
            )
        except Exception:
            pass

    if _RX_ECO_STATUS.match(cleaned):
        saved = FAST_ROUTE_STATS["saved_calls"]
        return FastRouteResult(
            handled=True,
            reply=f"Eco mode is active — {saved} local fast-path calls handled without spending cloud tokens.",
            intent="eco_status",
        )

    m_av = _RX_AVATAR.match(cleaned)
    if m_av:
        raw = m_av.group(1).lower()
        if "pixel" in raw or "handsome" in raw or "dark" in raw:
            style = "handsome_boy"
        elif "robot" in raw:
            style = "cute_robot"
        elif "blob" in raw or "holo" in raw or "liquid" in raw:
            style = "holo_blob"
        else:
            style = "minimal_boy"
        FAST_ROUTE_STATS["saved_calls"] += 1
        if set_avatar is not None:
            set_avatar(style)
        else:
            try:
                from memory.config_manager import save_avatar_style
                save_avatar_style(style)
            except Exception:
                pass
        return FastRouteResult(
            handled=True,
            reply=f"Avatar switched to {style.replace('_', ' ').title()}! Looking sharp.",
            intent="avatar_style",
        )

    if _RX_DANCE.match(cleaned):
        FAST_ROUTE_STATS["saved_calls"] += 1
        if set_emotion is not None:
            set_emotion("dance", 6.0)
        return FastRouteResult(
            handled=True,
            reply="Sema! Putting on the happy dance!",
            intent="dance",
        )

    if _RX_CARE_STATUS.match(cleaned):
        FAST_ROUTE_STATS["saved_calls"] += 1
        try:
            from core.care_reminders import CareReminderEngine
            msg = CareReminderEngine().next_summary()
        except Exception:
            msg = "Care watch is active: water every 1 hour, stretch every 45 min, sleep check after 11:30 PM."
        return FastRouteResult(handled=True, reply=msg, intent="care_status")

    return FastRouteResult(handled=False)
