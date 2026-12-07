"""Repository classes for HerbaRAJ SQLite persistence."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from herbaraj.data.database import get_connection, init_db
from herbaraj.data.models import (
    BodyCompositionReading,
    Coach,
    CommunicationDraft,
    Customer,
    CustomerNote,
    FollowUp,
    Product,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class HerbaRepository:
    """Unified repository for HerbaRAJ entities."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = init_db(db_path)

    def _conn(self):
        return get_connection(self.db_path)

    # ── Coach ────────────────────────────────────────────────────────────────
    def get_coach(self) -> Coach:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM coach ORDER BY id ASC LIMIT 1").fetchone()
            if row:
                return Coach(**dict(row))
            now = _now_iso()
            cur = conn.execute(
                "INSERT INTO coach (name, created_at, updated_at) VALUES (?, ?, ?)",
                ("Coach", now, now),
            )
            conn.commit()
            return Coach(id=cur.lastrowid, name="Coach", created_at=now, updated_at=now)

    def save_coach(self, coach: Coach) -> Coach:
        now = _now_iso()
        with self._conn() as conn:
            if coach.id:
                conn.execute(
                    """UPDATE coach SET name=?, email=?, phone=?, business_name=?,
                       preferred_language=?, preferred_units=?, updated_at=? WHERE id=?""",
                    (
                        coach.name, coach.email, coach.phone, coach.business_name,
                        coach.preferred_language, coach.preferred_units, now, coach.id,
                    ),
                )
            else:
                cur = conn.execute(
                    """INSERT INTO coach (name, email, phone, business_name,
                       preferred_language, preferred_units, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        coach.name, coach.email, coach.phone, coach.business_name,
                        coach.preferred_language, coach.preferred_units, now, now,
                    ),
                )
                coach.id = cur.lastrowid
            conn.commit()
        coach.updated_at = now
        return coach

    # ── Customers ────────────────────────────────────────────────────────────
    def add_customer(self, customer: Customer) -> Customer:
        if not customer.name.strip():
            raise ValueError("Customer name is required.")
        is_direct_intro = (customer.intake_source or "").strip().lower() == "direct customer introduction"
        if not is_direct_intro and not (customer.email.strip() or customer.phone.strip()):
            raise ValueError("At least one contact method (email or phone) is required.")
        now = _now_iso()
        consent_date = customer.consent_date or (now if customer.consent_status == "granted" else "")
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO customers (name, email, phone, age, date_of_birth, gender,
                   height_cm, goal, secondary_goals, program_start_date,
                   starting_weight_kg, current_weight_kg, latest_feeling, customer_words,
                   intake_source, status, consent_status, consent_date, consent_source,
                   consent_note, notes, created_at, updated_at, next_follow_up_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    customer.name.strip(), customer.email.strip(), customer.phone.strip(),
                    customer.age, customer.date_of_birth, customer.gender,
                    customer.height_cm, customer.goal, customer.secondary_goals,
                    customer.program_start_date, customer.starting_weight_kg,
                    customer.current_weight_kg, customer.latest_feeling, customer.customer_words,
                    customer.intake_source or "coach",
                    customer.status or "active",
                    customer.consent_status or "pending", consent_date,
                    customer.consent_source or "", customer.consent_note or "",
                    customer.notes, now, now, customer.next_follow_up_at,
                ),
            )
            conn.commit()
            customer.id = cur.lastrowid
        customer.created_at = now
        customer.updated_at = now
        customer.consent_date = consent_date
        return customer

    def update_customer(self, customer: Customer) -> Customer:
        if not customer.id:
            raise ValueError("Customer id is required for update.")
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """UPDATE customers SET name=?, email=?, phone=?, age=?, date_of_birth=?,
                   gender=?, height_cm=?, goal=?, secondary_goals=?, program_start_date=?,
                   starting_weight_kg=?, current_weight_kg=?, latest_feeling=?, customer_words=?,
                   intake_source=?, status=?, consent_status=?, consent_date=?, consent_source=?,
                   consent_note=?, notes=?, updated_at=?, next_follow_up_at=?
                   WHERE id=?""",
                (
                    customer.name.strip(), customer.email.strip(), customer.phone.strip(),
                    customer.age, customer.date_of_birth, customer.gender,
                    customer.height_cm, customer.goal, customer.secondary_goals,
                    customer.program_start_date, customer.starting_weight_kg,
                    customer.current_weight_kg, customer.latest_feeling, customer.customer_words,
                    customer.intake_source or "coach",
                    customer.status, customer.consent_status, customer.consent_date,
                    customer.consent_source, customer.consent_note,
                    customer.notes, now, customer.next_follow_up_at, customer.id,
                ),
            )
            conn.commit()
        customer.updated_at = now
        return customer

    def delete_customer(self, customer_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM customers WHERE id=?", (customer_id,))
            conn.commit()
            return cur.rowcount > 0

    def get_customer(self, customer_id: int) -> Optional[Customer]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM customers WHERE id=?", (customer_id,)).fetchone()
            return Customer(**dict(row)) if row else None

    def find_customers(self, query: str = "", status: Optional[str] = None) -> List[Customer]:
        sql = "SELECT * FROM customers WHERE 1=1"
        params: List[Any] = []
        if query.strip():
            q = f"%{query.strip()}%"
            sql += " AND (name LIKE ? OR email LIKE ? OR phone LIKE ?)"
            params.extend([q, q, q])
        if status:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY updated_at DESC, name ASC"
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [Customer(**dict(r)) for r in rows]

    def find_customer_by_name(self, name: str) -> Optional[Customer]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM customers WHERE LOWER(name)=LOWER(?) LIMIT 1",
                (name.strip(),),
            ).fetchone()
            if row:
                return Customer(**dict(row))
            row = conn.execute(
                "SELECT * FROM customers WHERE LOWER(name) LIKE LOWER(?) ORDER BY updated_at DESC LIMIT 1",
                (f"%{name.strip()}%",),
            ).fetchone()
            return Customer(**dict(row)) if row else None

    # ── Body Composition Readings ────────────────────────────────────────────
    def add_reading(self, reading: BodyCompositionReading) -> BodyCompositionReading:
        now = _now_iso()
        measured_at = reading.measured_at or now
        labels_json = json.dumps(reading.status_labels or {}, ensure_ascii=False)
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO body_composition_readings (
                    customer_id, measured_at, source_type, body_weight_kg, bmi,
                    body_fat_percent, muscle_rate_percent, body_water_percent,
                    bone_mass_kg, bmr_kcal, metabolic_age, visceral_fat,
                    subcutaneous_fat_percent, protein_mass_kg, muscle_mass_kg,
                    weight_without_fat_kg, obesity_level, skeletal_muscle_mass_kg,
                    obesity_grade, status_labels_json, source_notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    reading.customer_id, measured_at, reading.source_type or "manual",
                    reading.body_weight_kg, reading.bmi, reading.body_fat_percent,
                    reading.muscle_rate_percent, reading.body_water_percent,
                    reading.bone_mass_kg, reading.bmr_kcal, reading.metabolic_age,
                    reading.visceral_fat, reading.subcutaneous_fat_percent,
                    reading.protein_mass_kg, reading.muscle_mass_kg,
                    reading.weight_without_fat_kg, reading.obesity_level,
                    reading.skeletal_muscle_mass_kg, reading.obesity_grade,
                    labels_json, reading.source_notes, now,
                ),
            )
            if reading.body_weight_kg is not None:
                conn.execute(
                    "UPDATE customers SET updated_at=?, current_weight_kg=?, "
                    "starting_weight_kg=COALESCE(starting_weight_kg, ?) WHERE id=?",
                    (now, reading.body_weight_kg, reading.body_weight_kg, reading.customer_id),
                )
            else:
                conn.execute(
                    "UPDATE customers SET updated_at=? WHERE id=?",
                    (now, reading.customer_id),
                )
            conn.commit()
            reading.id = cur.lastrowid
        reading.measured_at = measured_at
        reading.created_at = now
        return reading

    @staticmethod
    def _row_to_reading(row) -> BodyCompositionReading:
        d = dict(row)
        raw_labels = d.pop("status_labels_json", "{}") or "{}"
        try:
            d["status_labels"] = json.loads(raw_labels)
        except Exception:
            d["status_labels"] = {}
        return BodyCompositionReading(**d)

    def get_readings(self, customer_id: int, limit: int = 50) -> List[BodyCompositionReading]:
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT * FROM body_composition_readings
                   WHERE customer_id=? ORDER BY measured_at DESC, id DESC LIMIT ?""",
                (customer_id, limit),
            ).fetchall()
            return [self._row_to_reading(r) for r in rows]

    # ── Notes & Follow-ups ───────────────────────────────────────────────────
    def add_note(self, customer_id: int, note_text: str, note_type: str = "general") -> CustomerNote:
        now = _now_iso()
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO customer_notes (customer_id, note_text, note_type, created_at) VALUES (?, ?, ?, ?)",
                (customer_id, note_text.strip(), note_type, now),
            )
            conn.execute("UPDATE customers SET updated_at=? WHERE id=?", (now, customer_id))
            conn.commit()
            return CustomerNote(id=cur.lastrowid, customer_id=customer_id, note_text=note_text.strip(), note_type=note_type, created_at=now)

    def get_notes(self, customer_id: int, limit: int = 50) -> List[CustomerNote]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM customer_notes WHERE customer_id=? ORDER BY created_at DESC, id DESC LIMIT ?",
                (customer_id, limit),
            ).fetchall()
            return [CustomerNote(**dict(r)) for r in rows]

    def add_follow_up(self, customer_id: int, due_at: str, summary: str = "") -> FollowUp:
        now = _now_iso()
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO follow_ups (customer_id, due_at, summary, status) VALUES (?, ?, ?, 'pending')",
                (customer_id, due_at, summary),
            )
            conn.execute(
                "UPDATE customers SET next_follow_up_at=?, updated_at=? WHERE id=?",
                (due_at, now, customer_id),
            )
            conn.commit()
            return FollowUp(id=cur.lastrowid, customer_id=customer_id, due_at=due_at, summary=summary, status="pending")

    def complete_follow_up(self, follow_up_id: int, summary: str = "") -> bool:
        now = _now_iso()
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE follow_ups SET status='completed', completed_at=?, summary=COALESCE(NULLIF(?, ''), summary) WHERE id=?",
                (now, summary, follow_up_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def get_follow_ups(self, customer_id: Optional[int] = None, status: Optional[str] = None) -> List[FollowUp]:
        sql = "SELECT * FROM follow_ups WHERE 1=1"
        params: List[Any] = []
        if customer_id is not None:
            sql += " AND customer_id=?"
            params.append(customer_id)
        if status:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY due_at ASC"
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [FollowUp(**dict(r)) for r in rows]

    # ── Products ─────────────────────────────────────────────────────────────
    def upsert_product(self, product: Product) -> Product:
        faqs_json = json.dumps(product.faqs or [], ensure_ascii=False)
        with self._conn() as conn:
            existing = conn.execute("SELECT id FROM products WHERE LOWER(name)=LOWER(?)", (product.name.strip(),)).fetchone()
            if existing:
                product.id = existing["id"]
                conn.execute(
                    """UPDATE products SET category=?, short_description=?, detailed_description=?,
                       ingredients=?, preparation=?, usage_guidance=?, allergen_information=?,
                       storage_information=?, faqs_json=?, source_reference=?, last_reviewed_at=?
                       WHERE id=?""",
                    (
                        product.category, product.short_description, product.detailed_description,
                        product.ingredients, product.preparation, product.usage_guidance,
                        product.allergen_information, product.storage_information, faqs_json,
                        product.source_reference, product.last_reviewed_at, product.id,
                    ),
                )
            else:
                cur = conn.execute(
                    """INSERT INTO products (name, category, short_description, detailed_description,
                       ingredients, preparation, usage_guidance, allergen_information,
                       storage_information, faqs_json, source_reference, last_reviewed_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        product.name.strip(), product.category, product.short_description,
                        product.detailed_description, product.ingredients, product.preparation,
                        product.usage_guidance, product.allergen_information, product.storage_information,
                        faqs_json, product.source_reference, product.last_reviewed_at,
                    ),
                )
                product.id = cur.lastrowid
            conn.commit()
        return product

    @staticmethod
    def _row_to_product(row) -> Product:
        d = dict(row)
        raw_faqs = d.pop("faqs_json", "[]") or "[]"
        try:
            d["faqs"] = json.loads(raw_faqs)
        except Exception:
            d["faqs"] = []
        return Product(**d)

    def list_products(self, query: str = "") -> List[Product]:
        sql = "SELECT * FROM products"
        params: List[Any] = []
        if query.strip():
            q = f"%{query.strip()}%"
            sql += " WHERE name LIKE ? OR category LIKE ? OR short_description LIKE ?"
            params.extend([q, q, q])
        sql += " ORDER BY name ASC"
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_product(r) for r in rows]

    # ── Communication Drafts ─────────────────────────────────────────────────
    def save_draft(self, draft: CommunicationDraft) -> CommunicationDraft:
        now = _now_iso()
        att_json = json.dumps(draft.attachment_paths or [], ensure_ascii=False)
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO communication_drafts
                   (customer_id, channel, subject, body, attachment_paths, status, created_at, sent_or_opened_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    draft.customer_id, draft.channel, draft.subject, draft.body,
                    att_json, draft.status, now, draft.sent_or_opened_at,
                ),
            )
            conn.commit()
            draft.id = cur.lastrowid
        draft.created_at = now
        return draft

    def mark_draft_opened(self, draft_id: int) -> None:
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                "UPDATE communication_drafts SET status='opened', sent_or_opened_at=? WHERE id=?",
                (now, draft_id),
            )
            conn.commit()

    # ── Report Records ───────────────────────────────────────────────────────
    def save_report_record(
        self,
        customer_id: int,
        report_type: str,
        snapshot_label: str = "",
        pdf_path: str = "",
        image_path: str = "",
        email_status: str = "not_sent",
    ) -> int:
        now = _now_iso()
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO report_records
                   (customer_id, report_type, snapshot_label, pdf_path, image_path, email_status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (customer_id, report_type, snapshot_label, pdf_path, image_path, email_status, now),
            )
            conn.commit()
            return int(cur.lastrowid)

    def list_report_records(self, customer_id: Optional[int] = None, limit: int = 30) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM report_records"
        params: List[Any] = []
        if customer_id is not None:
            sql += " WHERE customer_id=?"
            params.append(customer_id)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
