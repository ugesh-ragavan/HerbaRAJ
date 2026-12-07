"""Progress comparison, transparent wellness formulas, macro guidance, and Coach dashboard."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from herbaraj.data.models import BodyCompositionReading, Customer
from herbaraj.data.repositories import HerbaRepository

KEY_METRIC_SPECS: List[Tuple[str, str, str]] = [
    ("body_weight_kg", "Body Weight", "kg"),
    ("bmi", "BMI", ""),
    ("bmr_kcal", "BMR", "kcal"),
    ("body_fat_percent", "Body Fat", "%"),
    ("visceral_fat", "VFat (Visceral Fat)", "%"),
    ("subcutaneous_fat_percent", "S Fat (Subcutaneous Fat)", "%"),
]

OPTIONAL_METRIC_SPECS: List[Tuple[str, str, str]] = [
    ("muscle_rate_percent", "Muscle Rate", "%"),
    ("body_water_percent", "Body Water", "%"),
    ("bone_mass_kg", "Bone Mass", "kg"),
    ("metabolic_age", "Metabolic Age", "years"),
    ("protein_mass_kg", "Protein Mass", "kg"),
    ("muscle_mass_kg", "Muscle Mass", "kg"),
    ("weight_without_fat_kg", "Weight Without Fat", "kg"),
    ("skeletal_muscle_mass_kg", "Skeletal Muscle Mass", "kg"),
    ("obesity_level", "Obesity Level", ""),
    ("obesity_grade", "Obesity Grade", ""),
]

METRIC_SPECS: List[Tuple[str, str, str]] = KEY_METRIC_SPECS + OPTIONAL_METRIC_SPECS

ACTIVITY_FACTORS: Dict[str, Tuple[str, float]] = {
    "sedentary": ("Sedentary (little/no exercise)", 1.20),
    "lightly_active": ("Lightly active (1–3 days/wk)", 1.375),
    "moderately_active": ("Moderately active (3–5 days/wk)", 1.55),
    "very_active": ("Very active (6–7 days/wk)", 1.725),
    "highly_active": ("Highly active (physical job/2x training)", 1.90),
}

GOAL_MULTIPLIERS: Dict[str, Tuple[str, float]] = {
    "maintenance": ("Maintenance estimate", 1.00),
    "gentle_fat_loss": ("Gentle fat-loss estimate (0.925×)", 0.925),
    "gentle_gain": ("Gentle gain estimate (1.075×)", 1.075),
}


def _parse_iso(dt_str: str) -> Optional[datetime]:
    if not dt_str:
        return None
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def compare_readings(
    latest: Optional[BodyCompositionReading],
    previous: Optional[BodyCompositionReading],
) -> Dict[str, Any]:
    """Compare latest and previous readings without inventing data or diagnoses."""
    if not latest:
        return {"deltas": {}, "summary_lines": ["No body-composition readings recorded yet."]}

    if not previous:
        return {
            "deltas": {},
            "summary_lines": ["This is the first recorded reading. Add another reading later to see changes."],
        }

    deltas: Dict[str, float] = {}
    summary_lines: List[str] = []

    numeric_fields = [
        ("body_weight_kg", "Weight", "kg"),
        ("bmi", "BMI", ""),
        ("body_fat_percent", "Body fat", "%"),
        ("visceral_fat", "VFat", ""),
        ("subcutaneous_fat_percent", "S Fat", "%"),
        ("bmr_kcal", "BMR", "kcal"),
        ("muscle_rate_percent", "Muscle rate", "%"),
        ("body_water_percent", "Body water", "%"),
        ("muscle_mass_kg", "Muscle mass", "kg"),
    ]

    for field, label, unit in numeric_fields:
        v_new = getattr(latest, field, None)
        v_old = getattr(previous, field, None)
        if v_new is not None and v_old is not None:
            diff = round(float(v_new) - float(v_old), 2)
            deltas[field] = diff
            if abs(diff) > 0.0:
                direction = "up" if diff > 0 else "down"
                unit_str = f" {unit}" if unit else ""
                summary_lines.append(f"{label} is {direction} by {abs(diff)}{unit_str} since the last reading.")

    if not summary_lines:
        summary_lines.append("Recorded metrics are unchanged compared to the previous reading.")

    return {"deltas": deltas, "summary_lines": summary_lines}


def assess_reading_completeness(reading: Optional[BodyCompositionReading]) -> Dict[str, Any]:
    """Return recorded vs missing key/optional counts for partial-data resilience."""
    if not reading:
        return {
            "key_recorded": 0,
            "key_total": len(KEY_METRIC_SPECS),
            "completeness_label": f"0 of {len(KEY_METRIC_SPECS)} key metrics recorded",
            "missing_key": [label for _, label, _ in KEY_METRIC_SPECS],
            "missing_optional": [label for _, label, _ in OPTIONAL_METRIC_SPECS],
        }
    missing_key = []
    for f, lbl, _ in KEY_METRIC_SPECS:
        v = getattr(reading, f, None)
        if v is None or v == "":
            missing_key.append(lbl)
    missing_opt = []
    for f, lbl, _ in OPTIONAL_METRIC_SPECS:
        v = getattr(reading, f, None)
        if v is None or v == "":
            missing_opt.append(lbl)
    rec = len(KEY_METRIC_SPECS) - len(missing_key)
    return {
        "key_recorded": rec,
        "key_total": len(KEY_METRIC_SPECS),
        "completeness_label": f"{rec} of {len(KEY_METRIC_SPECS)} key metrics recorded",
        "missing_key": missing_key,
        "missing_optional": missing_opt,
    }


def calculate_wellness_metrics(
    weight_kg: Optional[float] = None,
    height_cm: Optional[float] = None,
    age: Optional[int] = None,
    gender: str = "",
    prev_weight_kg: Optional[float] = None,
    body_fat_percent: Optional[float] = None,
    prev_body_fat_percent: Optional[float] = None,
    muscle_rate_percent: Optional[float] = None,
    prev_muscle_rate_percent: Optional[float] = None,
    supplied_bmi: Optional[float] = None,
    supplied_bmr_kcal: Optional[float] = None,
    activity_level: str = "",
    goal_type: str = "",
    protein_factor: Optional[float] = None,
    fat_percent: float = 0.30,
) -> Dict[str, Any]:
    """Transparent wellness & macro formulas. Never silently invents missing sex/activity."""
    out: Dict[str, Any] = {
        "label": "Calculated from recorded data",
        "metrics": {},
        "formulas": [],
        "warnings": [],
        "notes": [],
    }
    g = (gender or "").strip().lower()
    is_male = g.startswith("m")
    is_female = g.startswith("f")

    # 1. BMI
    if weight_kg is not None and height_cm is not None and height_cm > 0:
        h_m = height_cm / 100.0
        calc_bmi = round(float(weight_kg) / (h_m * h_m), 1)
        out["metrics"]["calculated_bmi"] = calc_bmi
        out["formulas"].append(f"BMI = {weight_kg} / ({h_m:.2f} × {h_m:.2f}) = {calc_bmi}")
        if supplied_bmi is not None:
            out["metrics"]["bmi"] = round(float(supplied_bmi), 1)
            out["notes"].append(f"Device/recorded BMI ({supplied_bmi}) preserved; calculated BMI is {calc_bmi}.")
        else:
            out["metrics"]["bmi"] = calc_bmi

    # 2. BMR — Mifflin-St Jeor (never silently assumes sex)
    bmr_for_energy: Optional[float] = float(supplied_bmr_kcal) if supplied_bmr_kcal is not None else None
    if supplied_bmr_kcal is not None:
        out["metrics"]["bmr_source"] = "recorded/device"
        out["metrics"]["bmr_kcal"] = round(float(supplied_bmr_kcal))
    if weight_kg is not None and height_cm is not None and age is not None:
        if is_male or is_female:
            const = 5.0 if is_male else -161.0
            est_bmr = round((10.0 * float(weight_kg)) + (6.25 * float(height_cm)) - (5.0 * int(age)) + const)
            out["metrics"]["estimated_bmr_kcal"] = est_bmr
            sign_str = "+ 5" if is_male else "− 161"
            out["formulas"].append(
                f"Mifflin–St Jeor BMR = (10 × {weight_kg}) + (6.25 × {height_cm}) − (5 × {age}) {sign_str} = {est_bmr} kcal/day"
            )
            if bmr_for_energy is None:
                bmr_for_energy = float(est_bmr)
                out["metrics"]["bmr_source"] = "calculated estimate"
        else:
            out["warnings"].append("BMR formula requires sex (Male/Female) to be recorded or selected.")
    elif bmr_for_energy is None:
        out["warnings"].append("Estimated BMR requires weight, height, age, and sex (or a device BMR).")

    # 3. Simple height-based reference weight (not a medical target)
    if height_cm is not None and height_cm > 0:
        if is_male or is_female:
            offset = 100.0 if is_male else 105.0
            ref_wt = round(float(height_cm) - offset, 1)
            out["metrics"]["reference_weight_kg"] = ref_wt
            out["metrics"]["reference_weight_note"] = "Simple height-based reference estimate — not a medical target."
            out["formulas"].append(f"Simple reference weight = {height_cm} − {int(offset)} = {ref_wt} kg")
        else:
            out["warnings"].append("Height-based reference weight estimate requires sex (Male/Female).")

    # 4. Deltas
    if weight_kg is not None and prev_weight_kg is not None and prev_weight_kg > 0:
        w_diff = round(float(weight_kg) - float(prev_weight_kg), 2)
        out["metrics"]["weight_change_kg"] = w_diff
        out["metrics"]["weight_change_percent"] = round((w_diff / float(prev_weight_kg)) * 100.0, 2)
    if body_fat_percent is not None and prev_body_fat_percent is not None:
        out["metrics"]["body_fat_change_pct_pts"] = round(float(body_fat_percent) - float(prev_body_fat_percent), 2)
    if muscle_rate_percent is not None and prev_muscle_rate_percent is not None:
        out["metrics"]["muscle_rate_change_pct_pts"] = round(float(muscle_rate_percent) - float(prev_muscle_rate_percent), 2)

    # 5. Daily Energy Need & Calorie Target + Macro Guidance
    act_key = (activity_level or "").strip().lower()
    if bmr_for_energy is not None:
        if act_key in ACTIVITY_FACTORS:
            act_label, factor = ACTIVITY_FACTORS[act_key]
            tdee = round(bmr_for_energy * factor)
            out["metrics"]["activity_factor"] = factor
            out["metrics"]["activity_label"] = act_label
            out["metrics"]["estimated_daily_energy_kcal"] = tdee
            out["formulas"].append(f"Daily energy need = {round(bmr_for_energy)} × {factor} ({act_key}) = {tdee} kcal")

            g_key = (goal_type or "").strip().lower()
            if g_key in GOAL_MULTIPLIERS:
                g_label, g_mult = GOAL_MULTIPLIERS[g_key]
                target_kcal = round(tdee * g_mult)
                out["metrics"]["goal_label"] = g_label
                out["metrics"]["target_calories_kcal"] = target_kcal
                out["formulas"].append(f"Goal target = {tdee} × {g_mult} ({g_label}) = {target_kcal} kcal")

                # Macro calculator when weight is known
                if weight_kg is not None and weight_kg > 0:
                    pf = float(protein_factor) if protein_factor is not None else 1.4
                    fp = max(0.20, min(0.40, float(fat_percent)))
                    prot_g = round(float(weight_kg) * pf)
                    prot_kcal = prot_g * 4
                    fat_kcal = round(target_kcal * fp)
                    fat_g = round(fat_kcal / 9.0)
                    carb_kcal = target_kcal - prot_kcal - (fat_g * 9)
                    carb_g = round(carb_kcal / 4.0)
                    if carb_g < 0:
                        out["warnings"].append(
                            "Carbohydrate estimate became negative with these settings; adjust calorie target, protein factor, or fat percentage."
                        )
                    else:
                        out["metrics"]["macros"] = {
                            "target_calories_kcal": target_kcal,
                            "protein_g": prot_g,
                            "protein_kcal": prot_kcal,
                            "protein_pct": round((prot_kcal / target_kcal) * 100),
                            "protein_factor": pf,
                            "fat_g": fat_g,
                            "fat_kcal": fat_g * 9,
                            "fat_pct": round(((fat_g * 9) / target_kcal) * 100),
                            "carbs_g": carb_g,
                            "carbs_kcal": carb_g * 4,
                            "carbs_pct": round(((carb_g * 4) / target_kcal) * 100),
                            "disclaimer": "General estimate — review with a qualified professional when special health needs apply.",
                        }
                        out["formulas"].append(
                            f"Macros: Protein {weight_kg}×{pf}={prot_g}g ({prot_kcal} kcal), Fat {int(fp*100)}%={fat_g}g, Carbs=remaining={carb_g}g"
                        )
            else:
                out["notes"].append("Select a coaching goal (maintenance, gentle fat loss, or gentle gain) to estimate target calories and macros.")
        else:
            out["notes"].append("BMR available. Select an activity level to estimate daily energy need and macros.")

    return out


ACTIVE_LIKE_STATUSES = ("new", "active", "follow-up-due", "needs-support")
def get_coach_dashboard_summary(repo: HerbaRepository) -> Dict[str, Any]:
    """Compute simple, transparent counts and action lists for Coach Assistant Mode."""
    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)
    two_weeks_ago = now - timedelta(days=14)
    today_str = now.date().isoformat()

    customers = repo.find_customers()
    active_customers: List[Customer] = [c for c in customers if c.status in ACTIVE_LIKE_STATUSES]
    new_customers: List[Customer] = []
    updated_this_week: List[Customer] = []
    follow_ups_due: List[Customer] = []
    progressing: List[Customer] = []
    needing_attention: List[Customer] = []
    best_candidates: List[Dict[str, Any]] = []

    for c in active_customers:
        created_dt = _parse_iso(c.created_at)
        updated_dt = _parse_iso(c.updated_at)

        if created_dt and created_dt >= week_ago:
            new_customers.append(c)
        if updated_dt and updated_dt >= week_ago:
            updated_this_week.append(c)

        if c.next_follow_up_at:
            due_date = c.next_follow_up_at[:10]
            if due_date <= today_str:
                follow_ups_due.append(c)
        else:
            needing_attention.append(c)

        if updated_dt and updated_dt < two_weeks_ago and c not in needing_attention:
            needing_attention.append(c)

        readings = repo.get_readings(c.id, limit=2)
        if len(readings) >= 2:
            comp = compare_readings(readings[0], readings[1])
            deltas = comp["deltas"]
            w_diff = deltas.get("body_weight_kg")
            f_diff = deltas.get("body_fat_percent")
            m_diff = deltas.get("muscle_rate_percent")
            is_progressing = (
                (w_diff is not None and w_diff < 0)
                or (f_diff is not None and f_diff < 0)
                or (m_diff is not None and m_diff > 0)
            )
            if is_progressing:
                progressing.append(c)
                basis_parts = []
                score = 0.0
                if w_diff is not None and w_diff < 0:
                    basis_parts.append(f"Weight {w_diff:+.1f} kg")
                    score += abs(w_diff)
                if f_diff is not None and f_diff < 0:
                    basis_parts.append(f"Body fat {f_diff:+.1f}%")
                    score += abs(f_diff)
                if m_diff is not None and m_diff > 0:
                    basis_parts.append(f"Muscle rate {m_diff:+.1f}%")
                    score += abs(m_diff)
                best_candidates.append({
                    "customer": c,
                    "basis": ", ".join(basis_parts),
                    "score": score,
                })

    best_candidates.sort(key=lambda x: x["score"], reverse=True)
    best_of_week = best_candidates[0] if best_candidates else None

    return {
        "active_count": len(active_customers),
        "new_count": len(new_customers),
        "follow_ups_due_count": len(follow_ups_due),
        "updated_this_week_count": len(updated_this_week),
        "progressing_count": len(progressing),
        "needing_attention_count": len(needing_attention),
        "active_customers": active_customers,
        "new_customers": new_customers,
        "follow_ups_due": follow_ups_due,
        "updated_this_week": updated_this_week,
        "progressing": progressing,
        "needing_attention": needing_attention,
        "best_of_week": best_of_week,
    }


def find_customers_needing_support(repo: HerbaRepository) -> List[Dict[str, Any]]:
    """Return customers needing coach support with transparent, explainable reasons."""
    now = datetime.now(timezone.utc)
    today_str = now.date().isoformat()
    two_weeks_ago = now - timedelta(days=14)
    flagged: List[Dict[str, Any]] = []

    for c in repo.find_customers():
        if c.status not in ACTIVE_LIKE_STATUSES:
            continue
        reasons: List[str] = []
        if not c.next_follow_up_at:
            reasons.append("Missing next follow-up date")
        elif c.next_follow_up_at[:10] <= today_str:
            reasons.append(f"Follow-up due ({c.next_follow_up_at[:10]})")

        updated_dt = _parse_iso(c.updated_at)
        if updated_dt and updated_dt < two_weeks_ago:
            reasons.append("No update in the last 14 days")

        readings = repo.get_readings(c.id, limit=2)
        if not readings:
            reasons.append("Incomplete record (no readings yet)")
        elif len(readings) >= 2:
            comp = compare_readings(readings[0], readings[1])
            w_diff = comp["deltas"].get("body_weight_kg")
            if w_diff is not None and abs(w_diff) >= 2.5:
                reasons.append(f"Significant weight change ({w_diff:+.1f} kg) to review")

        if reasons:
            flagged.append({"customer": c, "reasons": reasons})

    return flagged


def calculate_weight_change(
    current_weight_kg: Optional[float],
    starting_weight_kg: Optional[float],
    goal: str = "",
) -> Dict[str, Any]:
    """Compute signed weight change (current - starting) with goal-aware coaching phrasing."""
    if current_weight_kg is None or starting_weight_kg is None:
        return {
            "available": False,
            "weight_change_kg": None,
            "summary": "Starting and current weight are needed to calculate overall weight change.",
        }
    diff = round(float(current_weight_kg) - float(starting_weight_kg), 2)
    abs_d = round(abs(diff), 2)
    if abs(diff) < 0.05:
        summary = "Weight is steady since the starting record."
    elif diff < 0:
        summary = f"Weight is down by {abs_d:g} kg since the starting record."
    else:
        summary = f"Weight is up by {abs_d:g} kg since the starting record."

    return {
        "available": True,
        "starting_weight_kg": round(float(starting_weight_kg), 2),
        "current_weight_kg": round(float(current_weight_kg), 2),
        "weight_change_kg": diff,
        "goal_context": goal.strip(),
        "summary": summary,
    }


def calculate_program_duration(
    program_start_date: str,
    reference_date: Optional[datetime] = None,
    approximate: bool = False,
) -> Dict[str, Any]:
    """Compute human-friendly duration since program_start_date (days, weeks, or months)."""
    raw = (program_start_date or "").strip()
    if not raw:
        return {
            "available": False,
            "days": None,
            "label": "Program start date not recorded.",
        }
    start_dt = _parse_iso(raw[:10])
    if not start_dt:
        return {
            "available": False,
            "days": None,
            "label": f"Program started around {raw} (approximate)." if approximate else raw,
        }
    now = reference_date or datetime.now(timezone.utc)
    days = max(0, (now.date() - start_dt.date()).days)
    if days < 14:
        base = f"{days} day{'s' if days != 1 else ''}"
    elif days < 60:
        weeks = max(1, round(days / 7))
        base = f"{weeks} week{'s' if weeks != 1 else ''}"
    else:
        months = max(2, round(days / 30.4))
        base = f"{months} months"
    label = f"approximately {base}" if approximate else base
    return {
        "available": True,
        "days": days,
        "approximate": approximate,
        "label": label,
    }


def calculate_reference_weight_comparison(
    current_weight_kg: Optional[float],
    height_cm: Optional[float],
    gender: str = "",
    goal: str = "",
    coach_selected: bool = True,
) -> Dict[str, Any]:
    """Simple height-based coaching estimate (M: height-100, F: height-105) + non-medical framing."""
    disclaimer = "This is a simple coaching reference estimate, not a medical target or required weight."
    if not coach_selected:
        return {
            "available": False,
            "reference_estimate_kg": None,
            "remaining_difference_kg": None,
            "summary": "Reference-weight comparison was not enabled by the coach.",
            "disclaimer": disclaimer,
        }
    g = (gender or "").strip().lower()
    is_m = g.startswith("m")
    is_f = g.startswith("f")
    if height_cm is None or height_cm <= 0 or not (is_m or is_f):
        return {
            "available": False,
            "reference_estimate_kg": None,
            "remaining_difference_kg": None,
            "summary": "A reference-weight comparison is not available because the required height or sex information has not been recorded.",
            "disclaimer": disclaimer,
        }
    # For weight gain goals, do not force reference target unless explicitly requested
    goal_low = (goal or "").lower()
    if "gain" in goal_low and "weight loss" not in goal_low:
        return {
            "available": False,
            "reference_estimate_kg": round(float(height_cm) - (100.0 if is_m else 105.0), 1),
            "remaining_difference_kg": None,
            "summary": "Reference weight estimate is omitted because this customer's goal is weight gain (available on coach request).",
            "disclaimer": disclaimer,
        }

    ref_kg = round(float(height_cm) - (100.0 if is_m else 105.0), 1)
    if current_weight_kg is None:
        return {
            "available": True,
            "reference_estimate_kg": ref_kg,
            "remaining_difference_kg": None,
            "summary": f"Selected height-based reference estimate is {ref_kg} kg. Current weight is not recorded yet.",
            "disclaimer": disclaimer,
        }

    rem = round(float(current_weight_kg) - ref_kg, 1)
    if abs(rem) < 0.2:
        cmp_txt = "The current weight is right around the selected height-based reference estimate."
    elif rem > 0:
        cmp_txt = f"The current weight is approximately {rem:g} kg above the selected height-based reference estimate."
    else:
        cmp_txt = f"The current weight is approximately {abs(rem):g} kg below the selected height-based reference estimate."
    return {
        "available": True,
        "reference_estimate_kg": ref_kg,
        "remaining_difference_kg": rem,
        "summary": f"{cmp_txt} {disclaimer}",
        "disclaimer": disclaimer,
    }


def format_customer_short_history(
    repo: HerbaRepository,
    customer: Customer,
    coach_selected_reference: bool = True,
) -> Dict[str, Any]:
    """Build a concise, friendly coach-only history briefing for an existing customer."""
    readings = repo.get_readings(customer.id, limit=25)
    notes = repo.get_notes(customer.id, limit=5)

    weight_readings = [r for r in readings if r.body_weight_kg is not None]
    latest_reading = readings[0] if readings else None
    latest_weight = (
        customer.current_weight_kg
        if customer.current_weight_kg is not None
        else (weight_readings[0].body_weight_kg if weight_readings else None)
    )
    starting_weight = (
        customer.starting_weight_kg
        if customer.starting_weight_kg is not None
        else (weight_readings[-1].body_weight_kg if len(weight_readings) >= 1 else None)
    )

    wt_change = calculate_weight_change(latest_weight, starting_weight, customer.goal)
    approx = bool(customer.program_start_date and not re.match(r"^\d{4}-\d{2}-\d{2}", customer.program_start_date)) if hasattr(customer, "program_start_date") else False
    dur = calculate_program_duration(customer.program_start_date or (customer.created_at[:10] if customer.created_at else ""), approximate=approx)
    ref_cmp = calculate_reference_weight_comparison(
        latest_weight, customer.height_cm, customer.gender, customer.goal, coach_selected=coach_selected_reference
    )

    parts: List[str] = []
    if dur["available"]:
        parts.append(f"{customer.name} has been following the program for {dur['label']}.")
    else:
        parts.append(f"{customer.name}'s profile is on file.")

    if starting_weight is not None and latest_weight is not None and starting_weight != latest_weight:
        parts.append(
            f"Started at {starting_weight:g} kg and latest recorded weight is {latest_weight:g} kg ({wt_change['summary']})"
        )
    elif latest_weight is not None:
        parts.append(f"Latest recorded weight is {latest_weight:g} kg.")
    elif starting_weight is not None:
        parts.append(f"Starting weight recorded as {starting_weight:g} kg.")

    parts.append(f"Current goal: {customer.goal or 'Not recorded yet'}. Status: {customer.status.replace('-', ' ')}.")
    if latest_reading:
        parts.append(f"Latest body-composition reading date: {latest_reading.measured_at[:10]}.")
    if customer.next_follow_up_at:
        parts.append(f"Next follow-up: {customer.next_follow_up_at[:10]}.")
    feeling = customer.latest_feeling or (notes[0].note_text if notes else "")
    if feeling:
        parts.append(f"Recent check-in feeling/note: \"{feeling}\".")
    if ref_cmp["summary"]:
        parts.append(ref_cmp["summary"])

    parts.append("Nice consistency so far, Coach. Would you like the full body-composition history, the latest report, or a follow-up draft?")

    return {
        "customer_id": customer.id,
        "customer_name": customer.name,
        "duration": dur,
        "starting_weight_kg": starting_weight,
        "current_weight_kg": latest_weight,
        "weight_change": wt_change,
        "reference_comparison": ref_cmp,
        "latest_reading_date": latest_reading.measured_at[:10] if latest_reading else "",
        "recent_feeling": feeling,
        "next_follow_up_at": customer.next_follow_up_at,
        "status": customer.status,
        "summary_text": " ".join(parts),
    }
