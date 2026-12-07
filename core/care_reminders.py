"""
core/care_reminders.py — Wellbeing & Proactive Care Manager for INBA v5.2.

Supports configurable intervals, global cooldowns, quiet hours, user-activity
gating, snooze/dismiss/complete actions, and varied supportive messaging
without medical diagnoses, shaming, or controlling language.
"""
from __future__ import annotations

import datetime
import time
from dataclasses import dataclass
from threading import RLock
from typing import Optional


@dataclass
class CareAlert:
    kind: str       # "water" | "break" | "stretch" | "sleep" | "meal"
    title: str
    message: str


_MESSAGES: dict[str, tuple[str, ...]] = {
    "water": (
        "Hydration check. When was the last time you drank water?",
        "Friendly water check — consider taking a few sips to stay hydrated.",
        "Quick hydration nudge: a glass of water right now might help keep your focus steady.",
    ),
    "break": (
        "You've been focused for a while. A five-minute break might help your brain reboot.",
        "Consider stepping away from the screen for a couple of minutes to rest your eyes.",
        "You've been working hard. Please take a moment to breathe and reset.",
    ),
    "stretch": (
        "Stretch break. Your chair is doing too much of the work in this relationship.",
        "Consider standing up for a quick stretch and rolling your shoulders.",
        "Quick posture check — a short stretch might help after sitting for a while.",
    ),
    "sleep": (
        "It's getting late. Even brilliant systems need maintenance, and that includes you.",
        "It is quite late — consider wrapping up this piece so you can get some real rest.",
        "Late-night check-in: your future self will thank you for getting some sleep soon.",
    ),
    "meal": (
        "Gentle check-in: have you had a proper meal recently?",
        "Consider grabbing something nourishing to eat if you haven't had a meal yet.",
    ),
}


def _parse_hhmm(val: str, default_min: int) -> int:
    try:
        parts = str(val).strip().split(":")
        h, m = int(parts[0]), int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        pass
    return default_min


def _in_quiet_hours(dt: datetime.datetime, start_str: str, end_str: str) -> bool:
    if not start_str or not end_str or start_str == end_str:
        return False
    cur = dt.hour * 60 + dt.minute
    start_m = _parse_hhmm(start_str, 60)
    end_m = _parse_hhmm(end_str, 420)
    if start_m < end_m:
        return start_m <= cur < end_m
    return cur >= start_m or cur < end_m


class CareReminderEngine:
    """Modular wellbeing reminder manager with cooldowns, quiet hours, and snooze/dismiss."""

    WATER_INTERVAL_S = 3600.0
    STRETCH_INTERVAL_S = 3600.0
    BREAK_INTERVAL_S = 2700.0
    SLEEP_INTERVAL_S = 2700.0
    INACTIVE_THRESHOLD_S = 900.0  # 15 min without activity = inactive

    def __init__(
        self,
        start_mono: Optional[float] = None,
        config: Optional[dict] = None,
    ) -> None:
        self._lock = RLock()
        now_m = time.monotonic() if start_mono is None else float(start_mono)
        self._last_activity = now_m
        self._last_any_shown: Optional[float] = None
        self._last_shown: dict[str, float] = {
            "water": now_m,
            "break": now_m,
            "stretch": now_m,
        }
        self._snoozed_until: dict[str, float] = {}
        self._dismissed_day: dict[str, int] = {}
        self._msg_idx: dict[str, int] = {}
        self._last_lunch_day = -1
        self._last_dinner_day = -1
        self._cfg: dict = {}
        self.reload_config(config)

    def reload_config(self, config: Optional[dict] = None) -> None:
        if config is None:
            try:
                from memory.config_manager import get_wellbeing_config
                config = get_wellbeing_config()
            except Exception:
                config = {}
        with self._lock:
            self._cfg = {
                "enabled": bool(config.get("enabled", True)),
                "water_interval_s": max(60.0, float(config.get("water_interval_min", 60)) * 60.0),
                "break_interval_s": max(60.0, float(config.get("break_interval_min", 45)) * 60.0),
                "stretch_interval_s": max(60.0, float(config.get("stretch_interval_min", 60)) * 60.0),
                "cooldown_s": max(0.0, float(config.get("cooldown_min", 15)) * 60.0),
                "late_night_hour": int(config.get("late_night_hour", 23)),
                "late_night_minute": int(config.get("late_night_minute", 30)),
                "quiet_start": str(config.get("quiet_start", "01:00")),
                "quiet_end": str(config.get("quiet_end", "07:00")),
                "remind_when_inactive": bool(config.get("remind_when_inactive", False)),
            }

    def record_activity(self, now_mono: Optional[float] = None) -> None:
        with self._lock:
            self._last_activity = time.monotonic() if now_mono is None else float(now_mono)

    def is_user_active(self, now_mono: Optional[float] = None) -> bool:
        mono = time.monotonic() if now_mono is None else float(now_mono)
        with self._lock:
            return (mono - self._last_activity) <= self.INACTIVE_THRESHOLD_S

    def snooze(self, kind: str, minutes: float = 15.0, now_mono: Optional[float] = None) -> None:
        mono = time.monotonic() if now_mono is None else float(now_mono)
        with self._lock:
            self._snoozed_until[kind] = mono + max(1.0, float(minutes)) * 60.0

    def dismiss(self, kind: str, now_dt: Optional[datetime.datetime] = None) -> None:
        dt = now_dt or datetime.datetime.now()
        with self._lock:
            self._dismissed_day[kind] = dt.timetuple().tm_yday

    def complete(self, kind: str, now_mono: Optional[float] = None) -> None:
        mono = time.monotonic() if now_mono is None else float(now_mono)
        with self._lock:
            self._last_shown[kind] = mono
            self._snoozed_until.pop(kind, None)

    def _next_message(self, kind: str) -> str:
        pool = _MESSAGES.get(kind, ("Take a moment to look after yourself.",))
        idx = self._msg_idx.get(kind, 0) % len(pool)
        self._msg_idx[kind] = idx + 1
        return pool[idx]

    def _eligible(self, kind: str, interval_s: float, mono: float, day: int) -> bool:
        if self._dismissed_day.get(kind) == day:
            return False
        snoozed = self._snoozed_until.get(kind, 0.0)
        if mono < snoozed:
            return False
        last = self._last_shown.get(kind)
        if last is None:
            return True
        return (mono - last) >= interval_s

    def check(
        self,
        now_dt: Optional[datetime.datetime] = None,
        now_mono: Optional[float] = None,
    ) -> Optional[CareAlert]:
        dt = now_dt or datetime.datetime.now()
        mono = time.monotonic() if now_mono is None else float(now_mono)

        with self._lock:
            if not self._cfg.get("enabled", True):
                return None

            if not self._cfg.get("remind_when_inactive", False):
                if (mono - self._last_activity) > self.INACTIVE_THRESHOLD_S:
                    return None

            if _in_quiet_hours(dt, self._cfg["quiet_start"], self._cfg["quiet_end"]):
                return None

            cooldown_s = self._cfg["cooldown_s"]
            if self._last_any_shown is not None and (mono - self._last_any_shown) < cooldown_s:
                return None

            day = dt.timetuple().tm_yday
            late_h = self._cfg["late_night_hour"]
            late_m = self._cfg["late_night_minute"]
            is_late = (dt.hour > late_h or (dt.hour == late_h and dt.minute >= late_m) or dt.hour < 4)

            if is_late and self._eligible("sleep", self.SLEEP_INTERVAL_S, mono, day):
                self._last_shown["sleep"] = mono
                self._last_any_shown = mono
                return CareAlert("sleep", "REST CHECK", self._next_message("sleep"))

            if self._eligible("water", self._cfg["water_interval_s"], mono, day):
                self._last_shown["water"] = mono
                self._last_any_shown = mono
                return CareAlert("water", "HYDRATION CHECK", self._next_message("water"))

            if self._eligible("break", self._cfg["break_interval_s"], mono, day):
                self._last_shown["break"] = mono
                self._last_any_shown = mono
                return CareAlert("break", "SHORT BREAK", self._next_message("break"))

            if self._eligible("stretch", self._cfg["stretch_interval_s"], mono, day):
                self._last_shown["stretch"] = mono
                self._last_any_shown = mono
                return CareAlert("stretch", "STRETCH BREAK", self._next_message("stretch"))

            if dt.hour == 13 and dt.minute >= 15 and self._last_lunch_day != day and self._dismissed_day.get("meal") != day:
                self._last_lunch_day = day
                self._last_any_shown = mono
                return CareAlert("meal", "LUNCH CHECK", self._next_message("meal"))

            if dt.hour == 21 and self._last_dinner_day != day and self._dismissed_day.get("meal") != day:
                self._last_dinner_day = day
                self._last_any_shown = mono
                return CareAlert("meal", "DINNER CHECK", self._next_message("meal"))

            return None

    def next_summary(self, now_mono: Optional[float] = None) -> str:
        mono = time.monotonic() if now_mono is None else float(now_mono)
        with self._lock:
            w_min = max(0, int((self._cfg["water_interval_s"] - (mono - self._last_shown.get("water", mono))) / 60))
            b_min = max(0, int((self._cfg["break_interval_s"] - (mono - self._last_shown.get("break", mono))) / 60))
            return f"Care watch active: next water reminder in ~{w_min} min, break check in ~{b_min} min."
