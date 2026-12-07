"""HerbaRAJ voice/text action tool auto-discovered by the action loader."""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from herbaraj.data.models import BodyCompositionReading, Customer
from herbaraj.data.repositories import HerbaRepository
from herbaraj.knowledge.artifacts_indexer import index_artifacts_directory
from herbaraj.knowledge.loader import (
    compare_products_from_sources,
    format_product_explanation,
    search_grounded_product_knowledge,
    seed_products_if_empty,
)
from herbaraj.reports.body_composition_report import (
    build_report_html,
    export_report_image,
    generate_body_composition_pdf,
    safe_report_filename,
)
from herbaraj.reports.certificate import generate_certificate_pdf
from herbaraj.runtime_paths import get_data_dir
from herbaraj.services.communication import EmailProvider
from herbaraj.services.handoff_service import (
    detect_feeling_themes,
    extract_intake_details,
    get_handoff_state,
    normalize_goal_categories,
)
from herbaraj.services.progress_service import (
    calculate_program_duration,
    calculate_reference_weight_comparison,
    calculate_weight_change,
    calculate_wellness_metrics,
    compare_readings,
    find_customers_needing_support,
    format_customer_short_history,
    get_coach_dashboard_summary,
)

_REPORTS_DIR = get_data_dir() / "config" / "reports"

_READING_FIELDS = (
    "body_weight_kg", "bmi", "body_fat_percent", "muscle_rate_percent",
    "body_water_percent", "bone_mass_kg", "bmr_kcal", "metabolic_age",
    "visceral_fat", "subcutaneous_fat_percent", "protein_mass_kg",
    "muscle_mass_kg", "weight_without_fat_kg", "obesity_level",
    "skeletal_muscle_mass_kg", "obesity_grade",
)


def _extract_reading_from_image(image_path: str) -> Dict[str, Any]:
    """Use core.gemini (SMART tier) to extract visible body-composition fields from an image."""
    p = Path(image_path)
    if not p.exists():
        return {"status": "failed", "error": f"Image file not found: {image_path}"}

    try:
        from core import gemini
        mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        raw_bytes = p.read_bytes()
        prompt = (
            "Extract any visible body-composition values from this image into JSON with keys: "
            + ", ".join(_READING_FIELDS)
            + ". Use null for any value not clearly visible. Do NOT invent or estimate missing values."
        )
        contents = [
            prompt,
            {"inline_data": {"mime_type": mime, "data": raw_bytes}},
        ]
        data = gemini.as_json(contents, tier=gemini.SMART)
        if not isinstance(data, dict):
            return {"status": "unverified", "error": "Could not extract structured metrics from the image."}
        return {"status": "done", "source_type": "screenshot", "extracted": data}
    except Exception as exc:
        return {"status": "failed", "error": str(exc)}


def _is_main_thread() -> bool:
    return threading.current_thread() is threading.main_thread()


def herba_assistant(parameters: Dict[str, Any], player=None) -> str:
    """Unified, multi-step HerbaRAJ coaching tool for voice and text commands."""
    action = str(parameters.get("action", "")).strip().lower()
    repo = HerbaRepository()
    seed_products_if_empty(repo)
    handoff = get_handoff_state()

    try:
        # Strict privacy firewall while Customer Introduction Mode is active
        if handoff.is_customer_mode and action in (
            "list_customers",
            "coach_summary",
            "attention_briefing",
            "proactive_briefing",
            "find_customers_needing_support",
            "list_follow_ups",
        ):
            return "[blocked] Cross-customer records and coach briefings are hidden during Customer Introduction Mode to protect privacy."

        # ── Conversational Customer Handoff & Profile Tools ─────────────────
        if action == "start_customer_introduction":
            name = str(parameters.get("name", "")).strip()
            existing = None
            if name and bool(parameters.get("is_existing", False)):
                existing = repo.find_customer_by_name(name)
            res = handoff.start_introduction(customer_name=name, existing_customer=existing)
            return (
                f"[done] Mode switched to {res['mode_label']}. Say warmly: \"{res['greeting']}\" "
                + json.dumps(res["snapshot"], ensure_ascii=False)
            )

        if action == "request_customer_consent":
            granted = parameters.get("granted")
            if granted is None:
                return (
                    "[needs_coach_review] Ask the customer cleanly: "
                    "\"Is it okay if I record these wellness details so your coach can track your progress and support you?\""
                )
            src = str(parameters.get("consent_source", "customer conversation")).strip() or "customer conversation"
            note = str(parameters.get("consent_note", "")).strip()
            res = handoff.record_consent(bool(granted), source=src, note=note)
            tag = "[confirmed_saved]" if res["consent_status"] == "granted" else "[declined_temporary]"
            return f"{tag} {res['message']} " + json.dumps(res["snapshot"], ensure_ascii=False)

        if action == "collect_customer_answer":
            ans = str(parameters.get("answer_text") or parameters.get("notes") or "").strip()
            skip_opt = str(parameters.get("skip_optional", "")).strip() or None
            if ans:
                ext = extract_intake_details(ans)
                if ext.get("urgent_symptom"):
                    handoff.update_draft({"urgent_symptom": True})
                    return (
                        "[urgent_medical_notice] The customer mentioned an urgent physical symptom. "
                        "Pause wellness coaching guidance immediately and advise seeking qualified medical attention."
                    )
                if "consent_signal" in ext and handoff.consent_status == "pending":
                    handoff.record_consent(ext["consent_signal"] == "granted", source="customer conversation")
                snap = handoff.update_draft(
                    {k: v for k, v in ext.items() if k not in ("consent_signal", "urgent_symptom")},
                    skip_optional=skip_opt,
                )
            else:
                updates = {}
                for k in (
                    "name", "email", "phone", "goal", "secondary_goals", "program_start_date",
                    "starting_weight_kg", "current_weight_kg", "age", "gender", "height_cm",
                    "feeling", "customer_words", "next_follow_up_at",
                ):
                    if parameters.get(k) is not None and str(parameters.get(k)).strip() != "":
                        updates[k] = parameters[k]
                if parameters.get("body_weight_kg") is not None:
                    updates["current_weight_kg"] = float(parameters["body_weight_kg"])
                if updates.get("goal"):
                    updates["normalized_goals"] = normalize_goal_categories(str(updates["goal"]))
                if updates.get("feeling"):
                    updates["feeling_text"] = str(updates["feeling"])
                    updates["feeling_themes"] = detect_feeling_themes(str(updates["feeling"]))
                snap = handoff.update_draft(updates, skip_optional=skip_opt)
            if skip_opt and not ans:
                return f"[optional_skipped] Skipped optional item '{skip_opt}'. " + json.dumps(snap, ensure_ascii=False)
            return f"[collected_not_confirmed] Collected details (awaiting confirmation before saving). " + json.dumps(snap, ensure_ascii=False)

        if action == "search_existing_customer":
            query = str(parameters.get("name") or parameters.get("query") or "").strip()
            if not query:
                return "[missing] Provide customer name, phone, or email to search existing profiles."
            matches = repo.find_customers(query)
            if not matches:
                return (
                    f"[missing] I couldn't find an existing profile matching '{query}'. "
                    "Ask the coach: \"Would you like me to start a new customer profile?\""
                )
            if len(matches) == 1:
                c = matches[0]
                hist = format_customer_short_history(repo, c)
                return f"[done] Confident match found (id={c.id}). Coach-only summary: {hist['summary_text']}"
            # Multiple matches -> non-sensitive identifiers only!
            safe_ids = [
                f"#{m.id}: {m.name} (phone ending {m.phone[-4:] if len(m.phone) >= 4 else 'none'}, email domain {m.email.split('@')[-1] if '@' in m.email else 'none'})"
                for m in matches[:6]
            ]
            return (
                "[needs_coach_review] Multiple existing customers matched that name. "
                "Ask the coach to confirm using non-sensitive identifiers before reading profile details: "
                + "; ".join(safe_ids)
            )

        if action == "confirm_customer_match":
            cid = parameters.get("customer_id")
            c = repo.get_customer(int(cid)) if cid else repo.find_customer_by_name(str(parameters.get("name", "")).strip())
            if not c:
                return "[failed] Could not find the specified customer profile to confirm."
            res = handoff.start_introduction(customer_name=c.name, existing_customer=c)
            hist = format_customer_short_history(repo, c)
            return (
                f"[confirmed_saved] Confirmed existing customer {c.name} (id={c.id}) in {res['mode_label']}. "
                f"Coach summary: {hist['summary_text']} Customer greeting: \"{res['greeting']}\""
            )

        if action in ("create_customer_profile", "update_customer_profile"):
            confirmed = bool(parameters.get("confirmed", False))
            temporary_only = bool(parameters.get("temporary_only", False))
            overrides: Dict[str, Any] = {}
            for k in (
                "name", "email", "phone", "goal", "secondary_goals", "program_start_date",
                "starting_weight_kg", "current_weight_kg", "age", "gender", "height_cm",
                "next_follow_up_at", "notes",
            ):
                if parameters.get(k) is not None and str(parameters.get(k)).strip() != "":
                    overrides[k] = parameters[k]
            if parameters.get("consent_status") == "granted" and handoff.consent_status == "pending":
                handoff.record_consent(True, source=str(parameters.get("consent_source", "coach confirmation")))
            elif parameters.get("consent_status") == "declined":
                handoff.record_consent(False, source=str(parameters.get("consent_source", "customer conversation")))

            if action == "update_customer_profile" and not handoff.existing_customer_id and overrides.get("name"):
                existing = repo.find_customer_by_name(str(overrides["name"]))
                if existing:
                    handoff.existing_customer_id = existing.id

            res = handoff.save_to_repository(
                repo,
                overrides=overrides,
                confirmed=confirmed,
                temporary_only=temporary_only,
                temporary_note=str(parameters.get("notes", "")).strip(),
            )
            tag = f"[{res['status']}]"
            if res.get("saved") and player:
                player.write_log(f"[Herba] Saved profile for {res.get('customer_name')}")
            return f"{tag} {res['message']} " + json.dumps(res, ensure_ascii=False)

        if action in ("record_customer_feeling", "record_weight_update", "record_follow_up_note"):
            name = str(parameters.get("name", "")).strip()
            c = None
            if handoff.is_customer_mode and handoff.existing_customer_id:
                c = repo.get_customer(handoff.existing_customer_id)
            elif name and not handoff.is_customer_mode:
                c = repo.find_customer_by_name(name)

            feeling = str(parameters.get("feeling") or parameters.get("customer_words") or parameters.get("notes") or "").strip()
            wt = parameters.get("current_weight_kg") if parameters.get("current_weight_kg") is not None else parameters.get("body_weight_kg")
            confirmed = bool(parameters.get("confirmed", False))

            if feeling and detect_feeling_themes(feeling) and not confirmed:
                snap = handoff.update_draft({
                    "feeling_text": feeling,
                    "feeling": feeling,
                    "customer_words": feeling,
                    "feeling_themes": detect_feeling_themes(feeling),
                    **({"current_weight_kg": float(wt)} if wt is not None else {}),
                })
                return "[collected_not_confirmed] Feeling/update captured; confirm with customer or coach before saving. " + json.dumps(snap, ensure_ascii=False)

            if c is None:
                return "[needs_coach_review] Confirm and save the customer profile before attaching follow-up records."
            if c.consent_status != "granted":
                return "[declined_temporary] Customer has not granted persistent storage consent."
            if action == "record_weight_update" and wt is not None:
                c.current_weight_kg = float(wt)
                repo.update_customer(c)
                repo.add_reading(BodyCompositionReading(customer_id=c.id, source_type="manual", body_weight_kg=float(wt), source_notes=feeling or "Conversational weight update"))
            if feeling:
                c.latest_feeling = feeling
                c.customer_words = feeling
                repo.update_customer(c)
                note_type = "follow-up" if action == "record_follow_up_note" else "feeling"
                repo.add_note(c.id, feeling, note_type=note_type)
            return f"[confirmed_saved] Updated {c.name} cleanly."

        if action == "get_customer_short_history":
            name = str(parameters.get("name", "")).strip()
            if handoff.is_customer_mode:
                if handoff.existing_customer_id:
                    c = repo.get_customer(handoff.existing_customer_id)
                else:
                    return "[blocked] Other customer histories are hidden during Customer Introduction Mode."
            else:
                c = repo.find_customer_by_name(name) if name else None
            if not c:
                return f"[missing] Could not find customer {name or '(none specified)'}."
            include_ref = bool(parameters.get("coach_selected_reference", True))
            hist = format_customer_short_history(repo, c, coach_selected_reference=include_ref)
            return f"[done] {hist['summary_text']}"

        if action == "calculate_weight_change":
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name) if (name and not handoff.is_customer_mode) else (repo.get_customer(handoff.existing_customer_id) if handoff.existing_customer_id else None)
            cw = parameters.get("current_weight_kg") if parameters.get("current_weight_kg") is not None else (c.current_weight_kg if c else handoff.draft.get("current_weight_kg"))
            sw = parameters.get("starting_weight_kg") if parameters.get("starting_weight_kg") is not None else (c.starting_weight_kg if c else handoff.draft.get("starting_weight_kg"))
            goal = str(parameters.get("goal") or (c.goal if c else handoff.draft.get("goal", "")))
            return "[done] " + json.dumps(calculate_weight_change(cw, sw, goal), ensure_ascii=False)

        if action == "calculate_program_duration":
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name) if (name and not handoff.is_customer_mode) else (repo.get_customer(handoff.existing_customer_id) if handoff.existing_customer_id else None)
            start_dt = str(parameters.get("program_start_date") or (c.program_start_date if c else handoff.draft.get("program_start_date", "")))
            approx = bool(parameters.get("approximate", False))
            return "[done] " + json.dumps(calculate_program_duration(start_dt, approximate=approx), ensure_ascii=False)

        if action in ("calculate_reference_weight_estimate", "calculate_remaining_reference_difference"):
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name) if (name and not handoff.is_customer_mode) else (repo.get_customer(handoff.existing_customer_id) if handoff.existing_customer_id else None)
            cw = parameters.get("current_weight_kg") if parameters.get("current_weight_kg") is not None else (c.current_weight_kg if c else handoff.draft.get("current_weight_kg"))
            ht = parameters.get("height_cm") if parameters.get("height_cm") is not None else (c.height_cm if c else handoff.draft.get("height_cm"))
            gd = str(parameters.get("gender") or (c.gender if c else handoff.draft.get("gender", "")))
            goal = str(parameters.get("goal") or (c.goal if c else handoff.draft.get("goal", "")))
            coach_sel = bool(parameters.get("coach_selected_reference", True))
            return "[done] " + json.dumps(
                calculate_reference_weight_comparison(cw, ht, gd, goal=goal, coach_selected=coach_sel),
                ensure_ascii=False,
            )

        if action == "schedule_customer_follow_up":
            name = str(parameters.get("name", "")).strip()
            due = str(parameters.get("next_follow_up_at", "")).strip()
            if not due:
                return "[missing] Provide next_follow_up_at (YYYY-MM-DD)."
            if handoff.is_customer_mode and not handoff.existing_customer_id and not handoff.saved_customer_id:
                handoff.update_draft({"next_follow_up_at": due})
                return f"[collected_not_confirmed] Preferred follow-up date ({due}) recorded in draft for Coach review."
            cid = handoff.existing_customer_id or handoff.saved_customer_id
            c = repo.get_customer(cid) if cid else repo.find_customer_by_name(name)
            if not c:
                return "[failed] Could not find customer to schedule follow-up."
            c.next_follow_up_at = due
            repo.update_customer(c)
            repo.add_follow_up(c.id, due, str(parameters.get("notes", "")).strip() or "Scheduled follow-up")
            return f"[confirmed_saved] Scheduled follow-up for {c.name} on {due}."

        if action == "end_customer_introduction":
            res = handoff.end_introduction()
            return f"[done] {res['message']} " + json.dumps(res["previous_snapshot"], ensure_ascii=False)

        if action == "list_customers":
            query = str(parameters.get("name", "")).strip()
            customers = repo.find_customers(query)
            if not customers:
                return "[done] No matching customers found."
            lines = [
                f"{c.name} (status: {c.status}, consent: {c.consent_status}, "
                f"next follow-up: {c.next_follow_up_at[:10] if c.next_follow_up_at else 'not set'})"
                for c in customers[:25]
            ]
            return "[done] Customers: " + "; ".join(lines)

        if action == "add_customer":
            name = str(parameters.get("name", "")).strip()
            email = str(parameters.get("email", "")).strip()
            phone = str(parameters.get("phone", "")).strip()
            if not name:
                return "[failed] Customer name is required. Ask the coach for the customer's name."
            if not (email or phone):
                return f"[failed] At least an email or phone number is needed for {name}."
            consent = str(parameters.get("consent_status", "pending")).strip().lower()
            c = repo.add_customer(Customer(
                name=name,
                email=email,
                phone=phone,
                age=parameters.get("age"),
                gender=str(parameters.get("gender", "")).strip(),
                height_cm=parameters.get("height_cm"),
                goal=str(parameters.get("goal", "")).strip(),
                consent_status=consent if consent in ("granted", "pending", "declined") else "pending",
                notes=str(parameters.get("notes", "")).strip(),
                next_follow_up_at=str(parameters.get("next_follow_up_at", "")).strip(),
            ))
            msg = f"[done] Saved customer {c.name} (consent: {c.consent_status})."
            if player:
                player.write_log(f"[Herba] Saved customer {c.name}")
            return msg

        if action == "update_customer":
            if handoff.is_customer_mode:
                return "[blocked] Use update_customer_profile during Customer Introduction Mode."
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find customer {name}."
            for attr in ("email", "phone", "gender", "goal", "secondary_goals", "program_start_date", "status", "consent_status", "notes", "next_follow_up_at"):
                val = parameters.get(attr)
                if val is not None and str(val).strip():
                    setattr(c, attr, str(val).strip())
            if parameters.get("age") is not None:
                c.age = int(parameters["age"])
            if parameters.get("height_cm") is not None:
                c.height_cm = float(parameters["height_cm"])
            if parameters.get("starting_weight_kg") is not None:
                c.starting_weight_kg = float(parameters["starting_weight_kg"])
            if parameters.get("current_weight_kg") is not None:
                c.current_weight_kg = float(parameters["current_weight_kg"])
            repo.update_customer(c)
            return f"[done] Updated customer record for {c.name}."

        if action == "delete_customer":
            if handoff.is_customer_mode:
                return "[blocked] Deleting customers is disabled during Customer Introduction Mode."
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find customer {name}."
            if not bool(parameters.get("confirmed", False)):
                return f"[needs_coach_review] Ask coach for confirmation before deleting customer {c.name} and all records (pass confirmed=True once confirmed)."
            repo.delete_customer(c.id)
            return f"[done] Deleted customer {c.name} and associated records."

        if action == "get_customer":
            name = str(parameters.get("name", "")).strip()
            if handoff.is_customer_mode:
                if not handoff.existing_customer_id:
                    return "[blocked] Other customer profiles are hidden during Customer Introduction Mode."
                c = repo.get_customer(handoff.existing_customer_id)
            else:
                c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find a customer named {name}."
            readings = repo.get_readings(c.id, limit=2)
            notes = repo.get_notes(c.id, limit=5)
            latest = readings[0] if readings else None
            missing: List[str] = []
            if not c.email:
                missing.append("email")
            if not c.goal:
                missing.append("goal")
            if c.consent_status != "granted":
                missing.append("consent confirmation")
            if not c.next_follow_up_at:
                missing.append("next follow-up date")

            parts = [
                f"[done] Customer {c.name} | status={c.status} | consent={c.consent_status} | "
                f"goal={c.goal or 'not set'} | next_follow_up={c.next_follow_up_at[:10] if c.next_follow_up_at else 'not set'}."
            ]
            if latest:
                parts.append(
                    f"Latest reading ({latest.measured_at[:10]}, source={latest.source_type}): "
                    f"weight={latest.body_weight_kg if latest.body_weight_kg is not None else 'not recorded'} kg, "
                    f"BMI={latest.bmi if latest.bmi is not None else 'not recorded'}, "
                    f"body_fat={latest.body_fat_percent if latest.body_fat_percent is not None else 'not recorded'}%, "
                    f"muscle_rate={latest.muscle_rate_percent if latest.muscle_rate_percent is not None else 'not recorded'}%."
                )
            else:
                parts.append("No body-composition readings recorded yet.")
            if notes:
                parts.append("Recent notes: " + " | ".join(f"{n.created_at[:10]}: {n.note_text}" for n in notes[:3]))
            if missing:
                parts.append("Missing/incomplete: " + ", ".join(missing) + ".")
            return " ".join(parts)

        if action == "add_reading":
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find a customer named {name}."
            kwargs: Dict[str, Any] = {
                "customer_id": c.id,
                "source_type": str(parameters.get("source_type", "manual")).strip() or "manual",
                "source_notes": str(parameters.get("notes", "")).strip(),
            }
            for f in _READING_FIELDS:
                if parameters.get(f) is not None and parameters.get(f) != "":
                    kwargs[f] = parameters[f]
            r = repo.add_reading(BodyCompositionReading(**kwargs))
            return f"[done] Recorded body-composition reading for {c.name} on {r.measured_at[:10]} (source: {r.source_type})."

        if action == "extract_reading_from_image":
            image_path = str(parameters.get("image_path", "")).strip()
            if not image_path:
                return "[failed] Provide image_path to extract a body-composition reading."
            res = _extract_reading_from_image(image_path)
            if res["status"] != "done":
                return f"[{res['status']}] {res.get('error', 'Extraction failed.')}"
            return (
                "[done] Extracted fields from screenshot (NOT saved yet — show these to the coach and "
                "ask for confirmation before calling add_reading with source_type='screenshot'): "
                + json.dumps(res["extracted"], ensure_ascii=False)
            )

        if action == "compare_readings":
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find a customer named {name}."
            readings = repo.get_readings(c.id, limit=2)
            comp = compare_readings(
                readings[0] if len(readings) >= 1 else None,
                readings[1] if len(readings) >= 2 else None,
            )
            return f"[done] Progress for {c.name}: " + " ".join(comp["summary_lines"])

        if action == "prepare_customer_update":
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find a customer named {name}."
            readings = repo.get_readings(c.id, limit=2)
            notes = repo.get_notes(c.id, limit=3)
            latest = readings[0] if len(readings) >= 1 else None
            prev = readings[1] if len(readings) >= 2 else None
            comp = compare_readings(latest, prev)
            coach = repo.get_coach()

            missing = []
            if not c.email:
                missing.append("email")
            if not c.next_follow_up_at:
                missing.append("next follow-up date")
            if not latest:
                missing.append("body-composition reading")

            report_note = ""
            if latest:
                _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
                html_path = _REPORTS_DIR / f"preview_{c.id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
                html_content = build_report_html(
                    coach, c, latest, prev,
                    notes[0].note_text if notes else "",
                )
                html_path.write_text(html_content, encoding="utf-8")
                report_note = f"Report preview prepared at {html_path.name}."
                if _is_main_thread():
                    pdf_path = html_path.with_suffix(".pdf")
                    generate_body_composition_pdf(
                        pdf_path, coach, c, latest, prev,
                        notes[0].note_text if notes else "",
                    )
                    report_note = f"PDF report prepared at {pdf_path.name}."

            email_body = (
                f"Hi {c.name},\n\n"
                + (" ".join(comp["summary_lines"]) + "\n\n" if latest else "")
                + "Let me know how you're feeling and when you'd like to check in next.\n\n"
                + f"Warm regards,\n{coach.name}"
            )
            draft = EmailProvider().create_draft(c, f"Wellness Update — {c.name}", email_body)
            repo.save_draft(draft)

            return (
                f"[done] Prepared update for {c.name}. "
                f"Changes: {' '.join(comp['summary_lines'])} "
                f"{report_note} "
                f"Missing info: {', '.join(missing) if missing else 'none'}. "
                f"Email draft saved (awaiting coach confirmation before opening/sending). "
                f"Draft preview:\nSubject: {draft.subject}\n{draft.body}"
            )

        if action == "add_note":
            name = str(parameters.get("name", "")).strip()
            note = str(parameters.get("notes", "")).strip()
            c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find a customer named {name}."
            if not note:
                return "[failed] Please provide a note to save."
            repo.add_note(c.id, note)
            next_fu = str(parameters.get("next_follow_up_at", "")).strip()
            if next_fu:
                repo.add_follow_up(c.id, next_fu, note)
            return f"[done] Saved note for {c.name}" + (f" and scheduled follow-up for {next_fu}." if next_fu else ".")

        if action == "index_artifacts":
            res = index_artifacts_directory(db_path=repo.db_path, force=bool(parameters.get("force", False)))
            return (
                f"[done] Artifacts indexed from {res['artifacts_dir']}. "
                f"Indexed: {len(res['indexed'])}, Updated: {len(res['updated'])}, "
                f"Skipped: {len(res['skipped'])}, Failed: {len(res['failed'])}. "
                f"Details: {json.dumps(res, ensure_ascii=False)}"
            )

        if action in ("search_product_knowledge", "get_product_details", "show_source_reference"):
            query = str(parameters.get("product_name") or parameters.get("query") or "").strip()
            if not query:
                return "[failed] Provide product_name or query to search the Herbalife catalog."
            res = search_grounded_product_knowledge(query, repo=repo, limit=5)
            if not res["found"]:
                return (
                    f"[unverified] No verified information found for '{query}' in the indexed Artifacts "
                    "or product knowledge base. Please check the official product label."
                )
            lines = [f"[done] [From approved document] Grounded results for '{query}':"]
            for p in res["kb_products"][:2]:
                lines.append(format_product_explanation(p, style=str(parameters.get("style", "coach"))))
            for hit in res["artifact_hits"]:
                lines.append(f"Source ({hit['source']}): {hit['excerpt']}")
            lines.append("Citations: " + "; ".join(res["citations"] or ["Editable Coach KB"]))
            return "\n\n".join(lines)

        if action == "explain_product":
            query = str(parameters.get("product_name") or parameters.get("query") or "").strip()
            style = str(parameters.get("style", "customer")).strip().lower()
            res = search_grounded_product_knowledge(query, repo=repo, limit=4)
            if not res["found"]:
                return (
                    "[unverified] I don't have verified information about that product detail in the "
                    "Herbalife catalog or knowledge base. Please check the official product label."
                )
            parts = []
            if res["kb_products"]:
                parts.append(format_product_explanation(res["kb_products"][0], style=style))
            if res["artifact_hits"]:
                parts.append(
                    f"[From approved document — {res['artifact_hits'][0]['source']}]:\n"
                    + "\n---\n".join(f"({h['source']}) {h['excerpt'][:550]}" for h in res["artifact_hits"][:3])
                )
            return "[done] " + "\n\n".join(parts)

        if action == "compare_products_from_sources":
            prod_a = str(parameters.get("product_name", "")).strip()
            prod_b = str(parameters.get("product_b", "")).strip()
            if not (prod_a and prod_b):
                return "[failed] Provide both product_name and product_b to compare from sources."
            comp = compare_products_from_sources(prod_a, prod_b, repo=repo)
            if comp["status"] != "done":
                return f"[unverified] {comp['summary']}"
            return "[done] Grounded comparison sources:\n" + json.dumps({
                "citations": comp["citations"],
                "product_a_excerpts": [s["excerpt"][:450] for s in comp["product_a"]["sources"]],
                "product_b_excerpts": [s["excerpt"][:450] for s in comp["product_b"]["sources"]],
            }, ensure_ascii=False)

        if action == "prepare_product_for_customer":
            name = str(parameters.get("name", "")).strip()
            query = str(parameters.get("product_name") or parameters.get("query") or "").strip()
            c = repo.find_customer_by_name(name) if name else None
            if not c:
                return f"[failed] Could not find customer {name}."
            readings = repo.get_readings(c.id, limit=2)
            notes = repo.get_notes(c.id, limit=3)
            prod_res = search_grounded_product_knowledge(query or c.goal or "Formula 1", repo=repo, limit=3)
            return (
                f"[done] Prepared grounded product brief for {c.name} (goal: {c.goal or 'not set'}).\n"
                f"Latest weight: {readings[0].body_weight_kg if readings else 'not recorded'} kg.\n"
                f"Recent notes: {'; '.join(n.note_text for n in notes) or 'none'}.\n"
                f"Citations: {', '.join(prod_res['citations']) or 'KB only'}.\n"
                + "\n".join(f"({h['source']}) {h['excerpt'][:450]}" for h in prod_res["artifact_hits"])
            )

        if action in ("calculate_wellness_metrics", "calculate_macro_guidance"):
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name) if name else None
            readings = repo.get_readings(c.id, limit=2) if c else []
            latest = readings[0] if len(readings) >= 1 else None
            prev = readings[1] if len(readings) >= 2 else None
            calc = calculate_wellness_metrics(
                weight_kg=parameters.get("body_weight_kg") or (latest.body_weight_kg if latest else None),
                height_cm=parameters.get("height_cm") or (c.height_cm if c else None),
                age=parameters.get("age") or (c.age if c else None),
                gender=str(parameters.get("gender") or (c.gender if c else "")),
                prev_weight_kg=prev.body_weight_kg if prev else None,
                body_fat_percent=parameters.get("body_fat_percent") or (latest.body_fat_percent if latest else None),
                prev_body_fat_percent=prev.body_fat_percent if prev else None,
                muscle_rate_percent=parameters.get("muscle_rate_percent") or (latest.muscle_rate_percent if latest else None),
                prev_muscle_rate_percent=prev.muscle_rate_percent if prev else None,
                supplied_bmi=parameters.get("bmi") or (latest.bmi if latest else None),
                supplied_bmr_kcal=parameters.get("bmr_kcal") or (latest.bmr_kcal if latest else None),
                activity_level=str(parameters.get("activity_level", "")),
                goal_type=str(parameters.get("goal_type", "")),
                protein_factor=parameters.get("protein_factor"),
                fat_percent=float(parameters.get("fat_percent") or 0.30),
            )
            return f"[done] {json.dumps(calc, ensure_ascii=False)}"

        if action == "find_customers_needing_support":
            flagged = find_customers_needing_support(repo)
            if not flagged:
                return "[done] No customers currently flagged for extra support."
            lines = [
                f"{item['customer'].name}: {', '.join(item['reasons'])}"
                for item in flagged[:10]
            ]
            return "[done] Customers needing support (transparent reasons): " + " | ".join(lines)

        if action in ("schedule_follow_up", "list_follow_ups"):
            if action == "schedule_follow_up":
                name = str(parameters.get("name", "")).strip()
                due = str(parameters.get("next_follow_up_at", "")).strip()
                c = repo.find_customer_by_name(name)
                if not c or not due:
                    return "[failed] Provide customer name and next_follow_up_at (YYYY-MM-DD)."
                repo.add_follow_up(c.id, due, str(parameters.get("notes", "")).strip())
                return f"[done] Scheduled follow-up for {c.name} on {due}."
            fus = repo.get_follow_ups(status="pending")
            if not fus:
                return "[done] No pending follow-ups."
            out = []
            for fu in fus[:15]:
                cust = repo.get_customer(fu.customer_id)
                out.append(f"{fu.due_at[:10]} — {cust.name if cust else fu.customer_id}: {fu.summary}")
            return "[done] Pending follow-ups: " + "; ".join(out)

        if action in ("coach_summary", "attention_briefing", "proactive_briefing"):
            s = get_coach_dashboard_summary(repo)
            best = s["best_of_week"]
            best_txt = (
                f"Best progress of the week: {best['customer'].name} ({best['basis']})."
                if best else "No best-progress candidate yet."
            )
            due_names = ", ".join(c.name for c in s["follow_ups_due"][:5]) or "none"
            attn_names = ", ".join(c.name for c in s["needing_attention"][:5]) or "none"
            prog_names = ", ".join(c.name for c in s["progressing"][:5]) or "none"
            return (
                f"[done] Coaching Briefing — Active: {s['active_count']}, New this week: {s['new_count']}, "
                f"Updated this week: {s['updated_this_week_count']}. "
                f"Follow-ups due ({s['follow_ups_due_count']}): {due_names}. "
                f"Positive progress ({s['progressing_count']}): {prog_names}. "
                f"Needing attention ({s['needing_attention_count']} — missing follow-up or >14 days without update): {attn_names}. "
                f"{best_txt}"
            )

        if action in ("generate_report", "prepare_customer_report", "export_report_image"):
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find a customer named {name}."
            readings = repo.get_readings(c.id, limit=25)
            latest = readings[0] if len(readings) >= 1 else None
            prev = readings[1] if len(readings) >= 2 else None
            coach = repo.get_coach()
            wellness = calculate_wellness_metrics(
                weight_kg=latest.body_weight_kg if latest else None,
                height_cm=c.height_cm,
                age=c.age,
                gender=c.gender,
                prev_weight_kg=prev.body_weight_kg if prev else None,
                body_fat_percent=latest.body_fat_percent if latest else None,
                prev_body_fat_percent=prev.body_fat_percent if prev else None,
                muscle_rate_percent=latest.muscle_rate_percent if latest else None,
                prev_muscle_rate_percent=prev.muscle_rate_percent if prev else None,
                supplied_bmi=latest.bmi if latest else None,
                supplied_bmr_kcal=latest.bmr_kcal if latest else None,
                activity_level=str(parameters.get("activity_level", "")),
                goal_type=str(parameters.get("goal_type", "")),
                protein_factor=parameters.get("protein_factor"),
            )
            _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
            snap_date = latest.measured_at[:10] if latest else datetime.now().strftime("%Y-%m-%d")
            note = str(parameters.get("notes", ""))
            html = build_report_html(
                coach, c, latest, prev, note,
                readings_history=readings,
                wellness_estimates=wellness,
            )

            if action == "export_report_image":
                img_path = _REPORTS_DIR / safe_report_filename(c.name, "body_composition_image", snap_date, "png")
                if _is_main_thread():
                    export_report_image(html, img_path)
                    repo.save_report_record(c.id, "body_composition_image", snapshot_label=snap_date, image_path=str(img_path))
                    return f"[done] Exported report image for {c.name} at {img_path}."
                html_out = _REPORTS_DIR / safe_report_filename(c.name, "preview", snap_date, "html")
                html_out.write_text(html, encoding="utf-8")
                return f"[done] Prepared report template at {html_out}. Use Reports -> Export Image on the desktop workspace to render the PNG."

            pdf_out = _REPORTS_DIR / safe_report_filename(c.name, "body_composition", snap_date, "pdf")
            if _is_main_thread():
                generate_body_composition_pdf(
                    pdf_out, coach, c, latest, prev, note,
                    readings_history=readings,
                    wellness_estimates=wellness,
                )
                repo.save_report_record(c.id, "body_composition", snapshot_label=snap_date, pdf_path=str(pdf_out))
                return f"[done] Generated PDF report for {c.name} at {pdf_out}."
            html_out = pdf_out.with_suffix(".html")
            html_out.write_text(html, encoding="utf-8")
            return f"[done] Prepared report preview for {c.name} at {html_out} (open Reports tab to export PDF or PNG)."

        if action == "generate_certificate":
            s = get_coach_dashboard_summary(repo)
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name) if name else (s["best_of_week"]["customer"] if s["best_of_week"] else None)
            if not c:
                return "[failed] No customer specified or eligible for Best Progress certificate."
            basis = (
                s["best_of_week"]["basis"]
                if s["best_of_week"] and s["best_of_week"]["customer"].id == c.id
                else "Coach-selected recognition"
            )
            coach = repo.get_coach()
            _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
            out = _REPORTS_DIR / f"certificate_{c.id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
            if _is_main_thread():
                generate_certificate_pdf(out, coach, c, "This Week", basis)
                return f"[done] Generated Best Progress certificate for {c.name} ({basis}) at {out}."
            return f"[done] Certificate ready for {c.name} ({basis}). Generate PDF from the Coach Assistant tab."

        if action == "draft_email":
            name = str(parameters.get("name", "")).strip()
            c = repo.find_customer_by_name(name)
            if not c:
                return f"[failed] Could not find a customer named {name}."
            coach = repo.get_coach()
            subject = str(parameters.get("subject", f"Wellness Check-in — {c.name}")).strip()
            body = str(parameters.get("body", f"Hi {c.name},\n\nChecking in on your wellness goals!\n\nBest,\n{coach.name}")).strip()
            provider = EmailProvider()
            draft = provider.create_draft(c, subject, body)
            repo.save_draft(draft)
            return (
                f"[done] Email draft saved for {c.name} (awaiting coach confirmation before opening mail client).\n"
                f"To: {c.email or '(no email)'}\nSubject: {draft.subject}\n{draft.body}"
            )

        return (
            "[failed] Unknown Herba action. Supported: list_customers, add_customer, update_customer, "
            "get_customer, add_reading, extract_reading_from_image, compare_readings, "
            "prepare_customer_update, add_note, explain_product, coach_summary, "
            "attention_briefing, generate_report, generate_certificate, draft_email."
        )
    except Exception as exc:
        return f"[failed] Herba could not complete that request: {exc}"


TOOL = {
    "name": "herba_assistant",
    "description": (
        "HerbaRAJ coaching assistant tool. Use for listing/adding/updating customers, "
        "recording or extracting body-composition readings, comparing progress, preparing full "
        "customer updates, saving notes/follow-ups, explaining verified products, generating "
        "proactive coach briefings, creating PDF reports/certificates, and drafting emails."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "Action to perform: start_customer_introduction, request_customer_consent, "
                    "collect_customer_answer, search_existing_customer, confirm_customer_match, "
                    "create_customer_profile, update_customer_profile, record_customer_feeling, "
                    "record_weight_update, record_follow_up_note, get_customer_short_history, "
                    "calculate_weight_change, calculate_program_duration, "
                    "calculate_reference_weight_estimate, calculate_remaining_reference_difference, "
                    "schedule_customer_follow_up, end_customer_introduction, "
                    "list_customers, add_customer, update_customer, delete_customer, get_customer, "
                    "add_reading, extract_reading_from_image, compare_readings, prepare_customer_update, "
                    "add_note, schedule_follow_up, list_follow_ups, index_artifacts, "
                    "search_product_knowledge, get_product_details, show_source_reference, "
                    "explain_product, compare_products_from_sources, prepare_product_for_customer, "
                    "calculate_wellness_metrics, calculate_macro_guidance, find_customers_needing_support, "
                    "coach_summary, attention_briefing, generate_report, prepare_customer_report, "
                    "export_report_image, generate_certificate, draft_email"
                ),
            },
            "customer_id": {"type": "INTEGER", "description": "Existing customer ID when confirming a match"},
            "is_existing": {"type": "BOOLEAN", "description": "True if handing off an existing returning customer"},
            "granted": {"type": "BOOLEAN", "description": "Consent response (True/False)"},
            "confirmed": {"type": "BOOLEAN", "description": "True when customer or coach has confirmed collected profile details"},
            "temporary_only": {"type": "BOOLEAN", "description": "True if keeping a temporary note without permanent profile creation"},
            "answer_text": {"type": "STRING", "description": "Raw natural customer answer to extract details from"},
            "skip_optional": {"type": "STRING", "description": "Optional field the customer chose to skip"},
            "secondary_goals": {"type": "STRING", "description": "Additional wellness goals beyond primary goal"},
            "program_start_date": {"type": "STRING", "description": "Program start date (YYYY-MM-DD or approximate)"},
            "starting_weight_kg": {"type": "NUMBER", "description": "Initial weight when starting program (kg)"},
            "current_weight_kg": {"type": "NUMBER", "description": "Current/recent weight in kg"},
            "feeling": {"type": "STRING", "description": "Customer recent feeling summary"},
            "customer_words": {"type": "STRING", "description": "Customer's own words for note storage"},
            "consent_source": {"type": "STRING", "description": "customer conversation or coach confirmation"},
            "consent_note": {"type": "STRING", "description": "Optional consent note"},
            "approximate": {"type": "BOOLEAN", "description": "True if start date/duration is approximate"},
            "coach_selected_reference": {"type": "BOOLEAN", "description": "Whether coach enabled simple height-based reference weight estimate"},
            "name": {"type": "STRING", "description": "Customer name"},
            "email": {"type": "STRING", "description": "Customer email"},
            "phone": {"type": "STRING", "description": "Customer phone"},
            "age": {"type": "INTEGER", "description": "Customer age"},
            "gender": {"type": "STRING", "description": "Customer gender"},
            "height_cm": {"type": "NUMBER", "description": "Customer height in cm"},
            "goal": {"type": "STRING", "description": "Customer wellness goal"},
            "status": {"type": "STRING", "description": "active, follow-up-due, inactive, archived"},
            "consent_status": {"type": "STRING", "description": "granted, pending, or declined"},
            "notes": {"type": "STRING", "description": "Coach note or reading note"},
            "next_follow_up_at": {"type": "STRING", "description": "Next follow-up date (YYYY-MM-DD)"},
            "source_type": {"type": "STRING", "description": "manual, imported, device, or screenshot"},
            "image_path": {"type": "STRING", "description": "Local path to body-composition screenshot image"},
            "body_weight_kg": {"type": "NUMBER", "description": "Body weight in kg"},
            "bmi": {"type": "NUMBER", "description": "BMI"},
            "body_fat_percent": {"type": "NUMBER", "description": "Body fat %"},
            "muscle_rate_percent": {"type": "NUMBER", "description": "Muscle rate %"},
            "body_water_percent": {"type": "NUMBER", "description": "Body water %"},
            "bone_mass_kg": {"type": "NUMBER", "description": "Bone mass in kg"},
            "bmr_kcal": {"type": "NUMBER", "description": "Basal metabolic rate in kcal"},
            "metabolic_age": {"type": "INTEGER", "description": "Metabolic age in years"},
            "visceral_fat": {"type": "NUMBER", "description": "Visceral fat"},
            "subcutaneous_fat_percent": {"type": "NUMBER", "description": "Subcutaneous fat %"},
            "protein_mass_kg": {"type": "NUMBER", "description": "Protein mass in kg"},
            "muscle_mass_kg": {"type": "NUMBER", "description": "Muscle mass in kg"},
            "weight_without_fat_kg": {"type": "NUMBER", "description": "Weight without fat in kg"},
            "obesity_level": {"type": "STRING", "description": "Source obesity level e.g. OWT"},
            "skeletal_muscle_mass_kg": {"type": "NUMBER", "description": "Skeletal muscle mass in kg"},
            "obesity_grade": {"type": "STRING", "description": "Source obesity grade e.g. Overweight"},
            "product_name": {"type": "STRING", "description": "Product name or search query"},
            "product_b": {"type": "STRING", "description": "Second product name for compare_products_from_sources"},
            "activity_level": {"type": "STRING", "description": "sedentary, light, moderate, active, or very_active"},
            "goal_type": {"type": "STRING", "description": "weight_loss, maintenance, or muscle_gain"},
            "protein_factor": {"type": "NUMBER", "description": "Optional protein multiplier in g/kg body weight"},
            "fat_percent": {"type": "NUMBER", "description": "Optional fat calorie share e.g. 0.30"},
            "query": {"type": "STRING", "description": "Search query for catalog/artifacts"},
            "force": {"type": "BOOLEAN", "description": "Force re-index of all Artifacts documents"},
            "style": {"type": "STRING", "description": "coach or customer"},
            "subject": {"type": "STRING", "description": "Email subject"},
            "body": {"type": "STRING", "description": "Email body"},
        },
        "required": ["action"],
    },
    "handler": herba_assistant,
}
