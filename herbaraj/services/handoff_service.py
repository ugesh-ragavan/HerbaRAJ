"""Conversational customer handoff state machine, extraction, goal normalization & privacy firewall."""
from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from herbaraj.data.models import BodyCompositionReading, Customer
from herbaraj.data.repositories import HerbaRepository

GOAL_CATEGORIES: List[Tuple[str, Tuple[str, ...]]] = [
    ("Weight loss", ("lose weight", "weight loss", "fat loss", "slim", "drop weight", "shed")),
    ("Weight gain", ("gain weight", "weight gain", "put on weight", "bulk")),
    ("Healthy body or general wellness", ("healthy", "general wellness", "wellness", "fit", "healthier")),
    ("Better energy", ("energy", "energetic", "less tired", "fatigue", "stamina")),
    ("Improved eating routine", ("eating", "diet", "nutrition", "meals", "breakfast", "snack", "food")),
    ("Improved hydration", ("water", "hydration", "hydrate", "drink more")),
    ("More movement or fitness", ("exercise", "workout", "movement", "walk", "gym", "fitness", "active")),
    ("Body-composition improvement", ("body comp", "body fat", "inches", "tone", "lean")),
    ("Muscle support", ("muscle", "strength", "stronger", "protein")),
    ("Consistency and habit building", ("consistent", "consistency", "habit", "routine", "discipline")),
]

FEELING_THEMES: List[Tuple[str, Tuple[str, ...]]] = [
    ("Feeling energetic", ("energetic", "great", "amazing", "refreshed", "fresh", "high energy")),
    ("Feeling tired", ("tired", "exhausted", "sleepy", "drained", "low energy", "sluggish")),
    ("Feeling motivated", ("motivated", "excited", "ready", "pumped", "determined")),
    ("Feeling comfortable", ("comfortable", "good", "fine", "okay", "settled", "easier")),
    ("Feeling stressed", ("stressed", "anxious", "overwhelmed", "busy", "pressure")),
    ("Feeling encouraged", ("encouraged", "happy", "proud", "hopeful", "confident")),
    ("Finding the routine difficult", ("difficult", "hard", "struggling", "tough", "skipping")),
    ("Feeling no major change yet", ("no change", "same", "nothing different", "slow", "plateau")),
]

URGENT_SYMPTOM_PATTERNS = (
    "chest pain",
    "shortness of breath",
    "trouble breathing",
    "can't breathe",
    "cannot breathe",
    "breathing difficulty",
    "fainting",
    "fainted",
    "passed out",
    "severe allergic reaction",
    "anaphylaxis",
    "swelling throat",
    "dizzy and faint",
    "severe pain",
)

VALID_STATUS_VALUES = (
    "new",
    "active",
    "follow-up-due",
    "needs-support",
    "paused",
    "completed-goal",
    "archived",
)

_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12,
}


def detect_urgent_symptoms(text: str) -> bool:
    low = (text or "").lower()
    return any(pat in low for pat in URGENT_SYMPTOM_PATTERNS)


def normalize_goal_categories(text: str) -> List[str]:
    low = (text or "").lower().strip()
    if not low:
        return []
    matched: List[str] = []
    for cat, kws in GOAL_CATEGORIES:
        if any(k in low for k in kws):
            matched.append(cat)
    # Never guess weight loss just because someone says "healthier"
    if not matched and len(low) >= 3:
        matched.append("Other wellness goal")
    return matched


def detect_feeling_themes(text: str) -> List[str]:
    low = (text or "").lower()
    themes = [label for label, kws in FEELING_THEMES if any(k in low for k in kws)]
    if not themes and low.strip():
        themes.append("Other customer-described feeling")
    return themes


def _parse_relative_start_date(text: str, now: Optional[datetime] = None) -> Tuple[str, str]:
    """Parse phrases like 'six weeks ago', '2 months ago', '10 days ago' -> (ISO_date, readable)."""
    low = (text or "").lower()
    now_dt = now or datetime.now(timezone.utc)
    m = re.search(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s+(day|days|week|weeks|month|months)\s+ago\b", low)
    if m:
        raw_n, unit = m.group(1), m.group(2)
        n = int(raw_n) if raw_n.isdigit() else _NUMBER_WORDS.get(raw_n, 1)
        if unit.startswith("day"):
            dt = now_dt - timedelta(days=n)
            return dt.date().isoformat(), f"approximately {n} day{'s' if n != 1 else ''}"
        if unit.startswith("week"):
            dt = now_dt - timedelta(weeks=n)
            return dt.date().isoformat(), f"approximately {n} week{'s' if n != 1 else ''}"
        if unit.startswith("month"):
            dt = now_dt - timedelta(days=n * 30)
            return dt.date().isoformat(), f"approximately {n} month{'s' if n != 1 else ''}"
    iso_m = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", low)
    if iso_m:
        return iso_m.group(1), iso_m.group(1)
    if "today" in low or "just starting" in low:
        return now_dt.date().isoformat(), "today"
    return "", ""


def extract_intake_details(text: str) -> Dict[str, Any]:
    """Conservatively extract structured facts from one conversational turn."""
    raw = (text or "").strip()
    low = raw.lower()
    found: Dict[str, Any] = {}

    if detect_urgent_symptoms(raw):
        found["urgent_symptom"] = True

    # Consent signals
    if re.search(r"\b(yes|yeah|yep|sure|okay|ok|of course|go ahead|fine by me|record it|please do)\b", low):
        found["consent_signal"] = "granted"
    elif re.search(r"\b(no|nope|don't save|do not save|don't record|do not record|rather not|decline|not okay)\b", low):
        found["consent_signal"] = "declined"

    # Name phrasing ("I'm Priya", "My name is Arun", "This is Ravi")
    nm = re.search(r"(?:my name is|i am|i'm|this is|call me)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)", raw)
    if nm:
        cand = nm.group(1).strip()
        if cand.lower() not in ("feeling", "trying", "starting", "currently", "here", "ready", "fine", "good"):
            found["name"] = cand

    # Email & phone
    em = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", raw)
    if em:
        found["email"] = em.group(0)
    ph = re.search(r"\b(?:\+?\d[\d\s-]{8,14}\d)\b", raw)
    if ph:
        digits = re.sub(r"\D", "", ph.group(0))
        if 8 <= len(digits) <= 14:
            found["phone"] = ph.group(0).strip()

    # Weights: explicit starting vs current, or single weight
    sw_m = re.search(r"(?:started|starting|was|began)[^.\n]{0,25}?(\d{2,3}(?:\.\d+)?)\s*(?:kg|kilo|kilos|kilograms)?", low)
    cw_m = re.search(r"(?:now|currently|around|today|latest|weight is|weigh)[^.\n]{0,20}?(\d{2,3}(?:\.\d+)?)\s*(?:kg|kilo|kilos|kilograms)", low)
    if not cw_m:
        cw_m = re.search(r"now\s+(?:around\s+|at\s+|about\s+)?(\d{2,3}(?:\.\d+)?)\b", low)
    if sw_m:
        w = float(sw_m.group(1))
        if 25 <= w <= 300:
            found["starting_weight_kg"] = w
    if cw_m:
        w = float(cw_m.group(1))
        if 25 <= w <= 300:
            found["current_weight_kg"] = w
    if "starting_weight_kg" not in found and "current_weight_kg" not in found:
        gen_w = re.search(r"\b(\d{2,3}(?:\.\d+)?)\s*(?:kg|kilo|kilos|kilograms)\b", low)
        if gen_w:
            w = float(gen_w.group(1))
            if 25 <= w <= 300:
                found["current_weight_kg"] = w

    # Start date / program duration
    s_date, s_dur = _parse_relative_start_date(raw)
    if s_date:
        found["program_start_date"] = s_date
        found["duration_text"] = s_dur

    # Optional demographics
    age_m = re.search(r"\b(\d{2})\s*(?:years old|yrs old|yo)\b", low)
    if age_m:
        a = int(age_m.group(1))
        if 10 <= a <= 105:
            found["age"] = a
    ht_m = re.search(r"\b(1\d{2}|2[0-2]\d)(?:\.\d+)?\s*cm\b", low)
    if ht_m:
        found["height_cm"] = float(ht_m.group(1))
    if re.search(r"\b(female|woman|girl|she/her)\b", low):
        found["gender"] = "Female"
    elif re.search(r"\b(male|man|boy|he/him)\b", low):
        found["gender"] = "Male"

    # Goal categories
    goals = normalize_goal_categories(raw)
    if any(w in low for w in ("want to", "goal", "hoping to", "lose", "gain", "energy", "healthier", "fitness", "habits", "eating", "water", "muscle")):
        found["normalized_goals"] = goals
        found["goal_text"] = raw if len(raw) <= 140 else ", ".join(goals)

    # Feeling themes
    themes = detect_feeling_themes(raw)
    if themes and any(w in low for w in ("feel", "feeling", "energy", "tired", "motivated", "stressed", "comfortable", "hard", "difficult", "mornings", "better")):
        found["feeling_themes"] = themes
        found["feeling_text"] = raw

    return found


class HandoffSessionState:
    """Thread-safe state tracking active Customer Introduction / Existing Follow-up sessions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.mode: str = "coach"  # coach | customer_intro | existing_followup
            self.existing_customer_id: Optional[int] = None
            self.consent_status: str = "pending"  # pending | granted | declined
            self.consent_date: str = ""
            self.consent_source: str = ""  # customer conversation | coach confirmation
            self.consent_note: str = ""
            self.confirmed: bool = False
            self.saved_customer_id: Optional[int] = None
            self.save_state: str = "idle"  # idle | collected_not_confirmed | needs_coach_review | confirmed_saved | declined_temporary
            self.temporary_note: str = ""
            self.urgent_symptom_flagged: bool = False
            self.skipped_optional: List[str] = []
            self.pending_consent_prompted: bool = False
            self.draft: Dict[str, Any] = {}

    @property
    def is_customer_mode(self) -> bool:
        with self._lock:
            return self.mode in ("customer_intro", "existing_followup")

    @property
    def mode_label(self) -> str:
        with self._lock:
            if self.mode == "customer_intro":
                return "Customer Introduction Mode"
            if self.mode == "existing_followup":
                return "Customer Introduction Mode (Follow-up)"
            return "Coach Mode"

    def start_introduction(
        self,
        customer_name: str = "",
        existing_customer: Optional[Customer] = None,
    ) -> Dict[str, Any]:
        self.reset()
        with self._lock:
            if existing_customer and existing_customer.id:
                self.mode = "existing_followup"
                self.existing_customer_id = existing_customer.id
                self.consent_status = existing_customer.consent_status or "granted"
                self.consent_date = existing_customer.consent_date or ""
                self.consent_source = existing_customer.consent_source or "existing record"
                self.save_state = "collected_not_confirmed"
                self.draft = {
                    "name": existing_customer.name,
                    "email": existing_customer.email,
                    "phone": existing_customer.phone,
                    "goal": existing_customer.goal,
                    "starting_weight_kg": existing_customer.starting_weight_kg,
                    "current_weight_kg": existing_customer.current_weight_kg,
                    "program_start_date": existing_customer.program_start_date,
                    "age": existing_customer.age,
                    "gender": existing_customer.gender,
                    "height_cm": existing_customer.height_cm,
                    "next_follow_up_at": existing_customer.next_follow_up_at,
                }
                greeting = (
                    f"Hello {existing_customer.name}, welcome back! How have you been feeling since your last update?"
                )
            else:
                self.mode = "customer_intro"
                self.save_state = "collected_not_confirmed"
                self.pending_consent_prompted = True
                if customer_name.strip():
                    self.draft["name"] = customer_name.strip()
                name_part = f" {customer_name.strip()}" if customer_name.strip() else ""
                greeting = (
                    f"Hello{name_part}, it's nice to meet you. I'm Herba, your wellness coaching assistant. "
                    "I'll ask a few simple questions so your coach can support you better. "
                    "Is it okay if I record these wellness details so your coach can track your progress and support you?"
                )
            return {
                "mode": self.mode,
                "mode_label": "Customer Introduction Mode",
                "greeting": greeting,
                "snapshot": self._snapshot_unlocked(),
            }

    def record_consent(
        self,
        granted: bool,
        source: str = "customer conversation",
        note: str = "",
    ) -> Dict[str, Any]:
        with self._lock:
            now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            self.consent_date = now
            self.consent_source = source
            self.consent_note = note.strip()
            if granted:
                self.consent_status = "granted"
                self.save_state = "collected_not_confirmed"
                msg = (
                    "Thank you! To start softly, could you share your main wellness goal, "
                    "and your starting or current weight and when you began if you know them?"
                    if self.draft.get("name")
                    else "Thank you! First, what name would you like your coach to use for you?"
                )
            else:
                self.consent_status = "declined"
                self.save_state = "declined_temporary"
                msg = (
                    "That's completely okay—I won't create a permanent profile or save personal details. "
                    "Your coach can still share general wellness guidance with you right now, or keep only a temporary session note if you both prefer."
                )
            return {"consent_status": self.consent_status, "message": msg, "snapshot": self._snapshot_unlocked()}

    def update_draft(self, updates: Dict[str, Any], skip_optional: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            for k, v in updates.items():
                if v is not None and v != "" and v != []:
                    self.draft[k] = v
            if skip_optional and skip_optional not in self.skipped_optional:
                self.skipped_optional.append(skip_optional)
            if self.draft.get("urgent_symptom"):
                self.urgent_symptom_flagged = True
            self.confirmed = False
            if self.consent_status != "declined":
                self.save_state = "needs_coach_review" if self.has_minimum_unlocked() else "collected_not_confirmed"
            return self._snapshot_unlocked()

    def has_minimum_unlocked(self) -> bool:
        d = self.draft
        if self.mode == "existing_followup":
            return bool(d.get("feeling") or d.get("feeling_text") or d.get("current_weight_kg") is not None)
        return bool(d.get("name") and (d.get("goal") or d.get("goal_text") or d.get("normalized_goals")))

    def missing_minimum_fields(self) -> List[str]:
        with self._lock:
            d = self.draft
            if self.mode == "existing_followup":
                need = []
                if not (d.get("feeling") or d.get("feeling_text")):
                    need.append("recent feeling")
                if d.get("current_weight_kg") is None:
                    need.append("recent weight (optional)")
                return need
            need = []
            if self.consent_status == "pending":
                need.append("consent")
            if not d.get("name"):
                need.append("name")
            if not (d.get("goal") or d.get("goal_text") or d.get("normalized_goals")):
                need.append("main wellness goal")
            if not (d.get("feeling") or d.get("feeling_text")):
                need.append("how you feel recently")
            if d.get("starting_weight_kg") is None and d.get("current_weight_kg") is None:
                need.append("starting/current weight (if known)")
            if not (d.get("program_start_date") or d.get("duration_text")):
                need.append("start date or duration")
            if not (d.get("email") or d.get("phone")):
                need.append("contact method (optional)")
            return need

    def next_conversational_reply(self, user_text: str) -> Dict[str, Any]:
        """Adaptively advance customer handoff turn-by-turn without repeating answered items."""
        raw = (user_text or "").strip()
        if detect_urgent_symptoms(raw):
            with self._lock:
                self.urgent_symptom_flagged = True
            return {
                "reply": (
                    "Thank you for letting us know. Because you mentioned a potential urgent physical symptom, "
                    "I am pausing wellness coaching questions right now—please seek qualified medical attention promptly."
                ),
                "urgent": True,
                "snapshot": self.snapshot(),
            }

        ext = extract_intake_details(raw)
        with self._lock:
            # Handle explicit consent turn when pending
            if self.consent_status == "pending" and "consent_signal" in ext:
                pass_through_grant = ext["consent_signal"] == "granted"
                res = self._apply_consent_unlocked(pass_through_grant)
                # Also save any extra facts mentioned in same breath
                extra = {k: v for k, v in ext.items() if k != "consent_signal"}
                if extra and pass_through_grant:
                    self._merge_extracted_unlocked(extra)
                return {
                    "reply": res if not extra else f"{res} " + self._next_prompt_or_confirm_unlocked(just_extracted=extra),
                    "urgent": False,
                    "snapshot": self._snapshot_unlocked(),
                }

            # Handle confirmation response ("yes/correct" when needs_coach_review)
            if self.save_state == "needs_coach_review" and re.match(r"^(yes|yep|yeah|correct|that's right|looks good|save it)\b", raw.lower()):
                self.confirmed = True
                return {
                    "reply": (
                        "Thank you! Those details are confirmed as ready for Coach review. "
                        "Your coach can now click Review & Save Profile or ask me to save the record."
                    ),
                    "ready_for_coach_save": True,
                    "urgent": False,
                    "snapshot": self._snapshot_unlocked(),
                }

            # Handle customer declining optional detail
            if re.search(r"\b(skip|rather not|prefer not|don't know|not sure|later|no thanks)\b", raw.lower()):
                self.skipped_optional.append("skipped turn")
                return {
                    "reply": "That's okay—we can add that later if you would like. " + self._next_prompt_or_confirm_unlocked(),
                    "urgent": False,
                    "snapshot": self._snapshot_unlocked(),
                }

            self._merge_extracted_unlocked(ext)

            # Fallback single-turn capture when answering a specific prompt
            if not ext and raw:
                if not self.draft.get("name") and len(raw.split()) <= 3 and not any(ch.isdigit() for ch in raw):
                    self.draft["name"] = raw.title()
                elif not (self.draft.get("goal") or self.draft.get("goal_text")):
                    if "healthier" in raw.lower() or "better" in raw.lower() and len(raw.split()) <= 6:
                        return {
                            "reply": "What would feel most helpful for you right now—weight change, better energy, improved eating habits, more movement, or something else?",
                            "urgent": False,
                            "snapshot": self._snapshot_unlocked(),
                        }
                    self.draft["goal_text"] = raw
                    self.draft["normalized_goals"] = normalize_goal_categories(raw)
                elif not (self.draft.get("feeling") or self.draft.get("feeling_text")):
                    self.draft["feeling_text"] = raw
                    self.draft["feeling_themes"] = detect_feeling_themes(raw)

            reply = self._next_prompt_or_confirm_unlocked(just_extracted=ext)
            return {"reply": reply, "urgent": False, "snapshot": self._snapshot_unlocked()}

    def _apply_consent_unlocked(self, granted: bool) -> str:
        now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        self.consent_date = now
        self.consent_source = "customer conversation"
        if granted:
            self.consent_status = "granted"
            self.save_state = "collected_not_confirmed"
            return "Thank you."
        self.consent_status = "declined"
        self.save_state = "declined_temporary"
        return (
            "That's completely okay—I won't create a permanent profile. "
            "Your coach can still share general guidance without saving personal details."
        )

    def _merge_extracted_unlocked(self, ext: Dict[str, Any]) -> None:
        for k, v in ext.items():
            if k in ("consent_signal", "urgent_symptom"):
                continue
            if v is not None and v != "" and v != []:
                if k == "goal_text" and self.draft.get("goal_text"):
                    self.draft["secondary_goals"] = v
                else:
                    self.draft[k] = v
        if ext.get("goal_text"):
            self.draft["goal"] = ", ".join(ext.get("normalized_goals") or []) or ext["goal_text"]
        if ext.get("feeling_text"):
            self.draft["feeling"] = ext["feeling_text"]
            self.draft["customer_words"] = ext["feeling_text"]

    def _next_prompt_or_confirm_unlocked(self, just_extracted: Optional[Dict[str, Any]] = None) -> str:
        if self.consent_status == "declined":
            return "No personal details are being stored. How else can your coach help with general wellness today?"
        if self.consent_status == "pending":
            return "Before we begin, is it okay if I record these wellness details so your coach can track your progress and support you?"

        d = self.draft
        if self.mode == "existing_followup":
            if not (d.get("feeling") or d.get("feeling_text")):
                return f"Thanks {d.get('name', '')}! How have you been feeling since your last update?".replace(" !", "!")
            if d.get("current_weight_kg") is None:
                return "Thank you for sharing how you feel. What is your recent weight, if you would like to record it? (We can also skip that.)"
            self.save_state = "needs_coach_review"
            return (
                f"I heard that your recent weight is {d.get('current_weight_kg')} kg and you shared: \"{d.get('feeling_text') or d.get('feeling')}\". "
                "I'll prepare that for today's update. Is that correct?"
            )

        if not d.get("name"):
            return "First, what is your name?"
        if not (d.get("goal") or d.get("goal_text") or d.get("normalized_goals")):
            return f"Nice to meet you, {d['name']}. What is your main wellness goal right now?"
        if "healthier" in (d.get("goal_text") or "").lower() and (d.get("normalized_goals") == ["Healthy body or general wellness"]):
            if not d.get("secondary_goals"):
                return "What would feel most helpful for you right now—weight change, better energy, improved eating habits, more movement, or something else?"
        if not (d.get("feeling") or d.get("feeling_text")):
            return "How have you been feeling recently?"

        self.save_state = "needs_coach_review"
        summary_bits = [f"Name: {d.get('name')}"]
        if d.get("starting_weight_kg") is not None:
            summary_bits.append(f"starting at about {d['starting_weight_kg']:g} kg")
        if d.get("duration_text"):
            summary_bits.append(d["duration_text"])
        if d.get("current_weight_kg") is not None:
            summary_bits.append(f"currently around {d['current_weight_kg']:g} kg")
        if d.get("goal"):
            summary_bits.append(f"goal: {d['goal']}")
        if d.get("feeling_text"):
            summary_bits.append(f"feeling: {d['feeling_text']}")
        return (
            "I heard " + ", ".join(summary_bits) + ". Is that correct so I can prepare your profile for Coach review?"
        )

    def save_to_repository(
        self,
        repo: HerbaRepository,
        overrides: Optional[Dict[str, Any]] = None,
        confirmed: bool = False,
        temporary_only: bool = False,
        temporary_note: str = "",
    ) -> Dict[str, Any]:
        with self._lock:
            if overrides:
                for k, v in overrides.items():
                    self.draft[k] = v

            if self.consent_status == "declined" or temporary_only:
                self.temporary_note = temporary_note or self.draft.get("notes", "")
                self.save_state = "declined_temporary"
                return {
                    "status": "declined_temporary",
                    "saved": False,
                    "message": "Consent declined or temporary mode chosen—no persistent wellness profile was created.",
                }

            if self.consent_status != "granted":
                return {
                    "status": "needs_coach_review",
                    "saved": False,
                    "message": "Consent must be granted before saving a persistent profile.",
                }

            if not confirmed and not self.confirmed:
                self.save_state = "needs_coach_review"
                return {
                    "status": "collected_not_confirmed",
                    "saved": False,
                    "message": "Collected details are awaiting explicit confirmation before saving.",
                }

            d = self.draft
            name = str(d.get("name", "")).strip()
            if not name:
                return {"status": "failed", "saved": False, "message": "Customer name is required."}

            primary_goal = str(d.get("goal") or ", ".join(d.get("normalized_goals") or []) or d.get("goal_text") or "").strip()
            feeling = str(d.get("feeling") or d.get("feeling_text") or "").strip()
            words = str(d.get("customer_words") or feeling or d.get("goal_text") or "").strip()

            if self.existing_customer_id:
                existing = repo.get_customer(self.existing_customer_id)
                if not existing:
                    return {"status": "failed", "saved": False, "message": "Existing customer record was not found."}
                if d.get("email"):
                    existing.email = str(d["email"]).strip()
                if d.get("phone"):
                    existing.phone = str(d["phone"]).strip()
                if primary_goal:
                    existing.goal = primary_goal
                if d.get("secondary_goals"):
                    existing.secondary_goals = str(d["secondary_goals"])
                if d.get("current_weight_kg") is not None:
                    existing.current_weight_kg = float(d["current_weight_kg"])
                if feeling:
                    existing.latest_feeling = feeling
                if words:
                    existing.customer_words = words
                if d.get("next_follow_up_at"):
                    existing.next_follow_up_at = str(d["next_follow_up_at"]).strip()
                if d.get("notes"):
                    existing.notes = str(d["notes"]).strip()
                existing.consent_status = "granted"
                existing.consent_date = self.consent_date or existing.consent_date
                existing.consent_source = self.consent_source or existing.consent_source
                saved_cust = repo.update_customer(existing)
            else:
                # Duplicate guard
                dups = [c for c in repo.find_customers(name) if c.name.strip().lower() == name.lower()]
                if dups:
                    return {
                        "status": "needs_coach_review",
                        "saved": False,
                        "message": f"An existing profile named '{dups[0].name}' already exists; confirm updating that record instead of creating a duplicate.",
                        "duplicate_customer_id": dups[0].id,
                    }
                cust = Customer(
                    name=name,
                    email=str(d.get("email", "")).strip(),
                    phone=str(d.get("phone", "")).strip(),
                    age=int(d["age"]) if d.get("age") else None,
                    gender=str(d.get("gender", "")).strip(),
                    height_cm=float(d["height_cm"]) if d.get("height_cm") else None,
                    goal=primary_goal,
                    secondary_goals=str(d.get("secondary_goals", "")).strip(),
                    program_start_date=str(d.get("program_start_date", "")).strip(),
                    starting_weight_kg=float(d["starting_weight_kg"]) if d.get("starting_weight_kg") is not None else None,
                    current_weight_kg=float(d["current_weight_kg"]) if d.get("current_weight_kg") is not None else None,
                    latest_feeling=feeling,
                    customer_words=words,
                    intake_source="direct customer introduction",
                    status="new",
                    consent_status="granted",
                    consent_date=self.consent_date,
                    consent_source=self.consent_source or "customer conversation",
                    consent_note=self.consent_note,
                    notes=str(d.get("notes", "")).strip(),
                    next_follow_up_at=str(d.get("next_follow_up_at", "")).strip(),
                )
                saved_cust = repo.add_customer(cust)

            # Save reading & feeling/words note cleanly
            if d.get("current_weight_kg") is not None:
                repo.add_reading(
                    BodyCompositionReading(
                        customer_id=saved_cust.id,
                        source_type="manual",
                        body_weight_kg=float(d["current_weight_kg"]),
                        source_notes=f"Customer handoff intake ({words[:120]})" if words else "Customer handoff intake",
                    )
                )
            if words or feeling:
                repo.add_note(saved_cust.id, f"Customer words / feeling: {words or feeling}", note_type="feeling")
            if d.get("next_follow_up_at"):
                repo.add_follow_up(saved_cust.id, str(d["next_follow_up_at"]).strip(), "Customer handoff follow-up")

            self.confirmed = True
            self.saved_customer_id = saved_cust.id
            self.save_state = "confirmed_saved"
            return {
                "status": "confirmed_saved",
                "saved": True,
                "customer_id": saved_cust.id,
                "customer_name": saved_cust.name,
                "message": (
                    f"Thank you. I've saved {saved_cust.name}'s wellness profile for Coach review. "
                    "Your coach can now review the details and decide the next step with you."
                ),
            }

    def end_introduction(self) -> Dict[str, Any]:
        snap = self.snapshot()
        self.reset()
        return {
            "mode": "coach",
            "mode_label": "Coach Mode",
            "previous_snapshot": snap,
            "message": "Customer handoff ended. Control returned to Coach Mode.",
        }

    def _snapshot_unlocked(self) -> Dict[str, Any]:
        d = dict(self.draft)
        collected = [k for k, v in d.items() if v not in (None, "", []) and k not in ("normalized_goals", "feeling_themes")]
        need = []
        if self.mode != "coach":
            if self.consent_status == "pending":
                need.append("consent")
            if not d.get("name"):
                need.append("name")
            if not (d.get("goal") or d.get("goal_text") or d.get("normalized_goals")):
                need.append("goal")
            if not (d.get("feeling") or d.get("feeling_text")):
                need.append("feeling")
        return {
            "mode": self.mode,
            "mode_label": (
                "Customer Introduction Mode"
                if self.mode in ("customer_intro", "existing_followup")
                else "Coach Mode"
            ),
            "existing_customer_id": self.existing_customer_id,
            "customer_name": d.get("name", ""),
            "consent_status": self.consent_status,
            "consent_date": self.consent_date,
            "consent_source": self.consent_source,
            "save_state": self.save_state,
            "confirmed": self.confirmed,
            "saved_customer_id": self.saved_customer_id,
            "fields_collected": collected,
            "fields_needed": need,
            "skipped_optional": list(self.skipped_optional),
            "urgent_symptom_flagged": self.urgent_symptom_flagged,
            "draft": d,
        }

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return self._snapshot_unlocked()


_GLOBAL_HANDOFF = HandoffSessionState()


def get_handoff_state() -> HandoffSessionState:
    return _GLOBAL_HANDOFF
