"""Dataclasses for HerbaRAJ domain entities."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Coach:
    id: Optional[int] = None
    name: str = "Coach"
    email: str = ""
    phone: str = ""
    business_name: str = ""
    preferred_language: str = "en"
    preferred_units: str = "metric"
    created_at: str = ""
    updated_at: str = ""


@dataclass
class Customer:
    id: Optional[int] = None
    name: str = ""
    email: str = ""
    phone: str = ""
    age: Optional[int] = None
    date_of_birth: str = ""
    gender: str = ""
    height_cm: Optional[float] = None
    goal: str = ""
    secondary_goals: str = ""
    program_start_date: str = ""
    starting_weight_kg: Optional[float] = None
    current_weight_kg: Optional[float] = None
    latest_feeling: str = ""
    customer_words: str = ""
    intake_source: str = "coach"
    status: str = "active"  # new, active, follow-up-due, needs-support, paused, completed-goal, archived
    consent_status: str = "pending"  # granted, pending, declined
    consent_date: str = ""
    consent_source: str = ""  # customer conversation, coach confirmation
    consent_note: str = ""
    notes: str = ""
    created_at: str = ""
    updated_at: str = ""
    next_follow_up_at: str = ""


@dataclass
class BodyCompositionReading:
    id: Optional[int] = None
    customer_id: int = 0
    measured_at: str = ""
    source_type: str = "manual"  # manual, imported, device, screenshot
    body_weight_kg: Optional[float] = None
    bmi: Optional[float] = None
    body_fat_percent: Optional[float] = None
    muscle_rate_percent: Optional[float] = None
    body_water_percent: Optional[float] = None
    bone_mass_kg: Optional[float] = None
    bmr_kcal: Optional[float] = None
    metabolic_age: Optional[int] = None
    visceral_fat: Optional[float] = None
    subcutaneous_fat_percent: Optional[float] = None
    protein_mass_kg: Optional[float] = None
    muscle_mass_kg: Optional[float] = None
    weight_without_fat_kg: Optional[float] = None
    obesity_level: str = ""
    skeletal_muscle_mass_kg: Optional[float] = None
    obesity_grade: str = ""
    status_labels: Dict[str, str] = field(default_factory=dict)
    source_notes: str = ""
    created_at: str = ""


@dataclass
class CustomerNote:
    id: Optional[int] = None
    customer_id: int = 0
    note_text: str = ""
    note_type: str = "general"
    created_at: str = ""


@dataclass
class FollowUp:
    id: Optional[int] = None
    customer_id: int = 0
    due_at: str = ""
    completed_at: str = ""
    summary: str = ""
    status: str = "pending"


@dataclass
class Product:
    id: Optional[int] = None
    name: str = ""
    category: str = ""
    short_description: str = ""
    detailed_description: str = ""
    ingredients: str = ""
    preparation: str = ""
    usage_guidance: str = ""
    allergen_information: str = ""
    storage_information: str = ""
    faqs: List[Dict[str, str]] = field(default_factory=list)
    source_reference: str = ""
    last_reviewed_at: str = ""


@dataclass
class CommunicationDraft:
    id: Optional[int] = None
    customer_id: int = 0
    channel: str = "email"
    subject: str = ""
    body: str = ""
    attachment_paths: List[str] = field(default_factory=list)
    status: str = "draft"
    created_at: str = ""
    sent_or_opened_at: str = ""
