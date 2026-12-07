"""Resilient body-composition & wellness report builder + real PDF and PNG exports."""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from herbaraj.data.models import BodyCompositionReading, Coach, Customer
from herbaraj.reports.charts import build_dual_trend_svg, build_line_trend_svg, build_macro_bar_svg
from herbaraj.services.progress_service import (
    KEY_METRIC_SPECS,
    OPTIONAL_METRIC_SPECS,
    assess_reading_completeness,
    compare_readings,
)

DISCLAIMER_TEXT = (
    "This summary is for general wellness coaching and is not medical advice or a diagnosis. "
    "Body-composition measurements can vary based on device, timing, hydration, and other conditions."
)


def safe_report_filename(customer_name: str, report_kind: str, date_str: str, ext: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", customer_name.strip()).strip("_") or "Customer"
    return f"HerbaRAJ_{report_kind}_{slug}_{date_str[:10]}.{ext.lstrip('.')}"


def _reading_points(readings_desc: List[BodyCompositionReading], field: str):
    pts = []
    for r in reversed(readings_desc):
        v = getattr(r, field, None)
        if v is not None and v != "":
            pts.append((r.measured_at, float(v)))
    return pts


def build_report_html(
    coach: Coach,
    customer: Customer,
    latest: Optional[BodyCompositionReading],
    previous: Optional[BodyCompositionReading] = None,
    coach_note: str = "",
    readings_history: Optional[List[BodyCompositionReading]] = None,
    wellness_estimates: Optional[Dict[str, Any]] = None,
) -> str:
    """Build a resilient, two-column HTML report document with embedded SVG charts."""
    comp = compare_readings(latest, previous)
    deltas = comp["deltas"]
    completeness = assess_reading_completeness(latest)

    profile_parts = [f"<b>Customer:</b> {html.escape(customer.name)}"]
    if customer.age is not None:
        profile_parts.append(f"<b>Age:</b> {customer.age}")
    if customer.height_cm is not None:
        profile_parts.append(f"<b>Height:</b> {customer.height_cm} cm")
    if customer.gender:
        profile_parts.append(f"<b>Gender:</b> {html.escape(customer.gender)}")
    if customer.goal:
        profile_parts.append(f"<b>Goal:</b> {html.escape(customer.goal)}")

    if latest is None:
        body_block = (
            "<table width='100%' cellpadding='12' cellspacing='0' style='border:1px solid #C9D8C7;background-color:#F2F6EE;margin:10px 0;'>"
            "<tr><td><b>No body-composition reading recorded yet.</b><br>"
            "<span style='color:#4A6650;font-size:11px;'>This baseline customer profile report was generated from available customer details.</span>"
            "</td></tr></table>"
        )
        reading_meta = f"Coach: {html.escape(coach.name)} &nbsp;|&nbsp; Baseline Profile"
    else:
        reading_meta = (
            f"Coach: {html.escape(coach.name)} &nbsp;|&nbsp; "
            f"Reading Date: {html.escape(latest.measured_at[:16].replace('T', ' '))} &nbsp;|&nbsp; "
            f"Source: {html.escape(latest.source_type)} &nbsp;|&nbsp; "
            f"<b>{html.escape(completeness['completeness_label'])}</b>"
        )

        # Build prioritized key metric cards (only show recorded optional cards separately so missing fields don't bloat)
        key_cards = []
        for field, label, unit in KEY_METRIC_SPECS:
            val = getattr(latest, field, None)
            is_rec = val is not None and val != ""
            val_str = f"{val} {unit}".strip() if is_rec else "Not recorded"
            bg = "#F2F6EE" if is_rec else "#FAFAFA"
            brd = "#6B9071" if is_rec else "#DCE5DC"
            vcol = "#0F2A1D" if is_rec else "#7B9480"
            d_html = ""
            if field in deltas and deltas[field] != 0:
                d = deltas[field]
                d_html = f"<div style='color:#375534;font-size:10px;font-weight:bold;'>{'↑' if d > 0 else '↓'} {abs(d)} {unit} vs previous</div>"
            key_cards.append(
                f"<td width='50%' style='padding:4px;vertical-align:top;'>"
                f"<table width='100%' cellpadding='8' cellspacing='0' style='border:1px solid {brd};background-color:{bg};'>"
                f"<tr><td><div style='color:#4A6650;font-size:10px;font-weight:bold;'>{html.escape(label)}</div>"
                f"<div style='color:{vcol};font-size:15px;font-weight:bold;margin-top:2px;'>{html.escape(val_str)}</div>{d_html}"
                f"</td></tr></table></td>"
            )

        rows_html = []
        for i in range(0, len(key_cards), 2):
            rows_html.append(f"<tr>{key_cards[i]}{key_cards[i+1] if i+1 < len(key_cards) else '<td width=\"50%\"></td>'}</tr>")

        # Recorded optional metrics
        opt_cards = []
        missing_opt_names = []
        for field, label, unit in OPTIONAL_METRIC_SPECS:
            val = getattr(latest, field, None)
            if val is not None and val != "":
                opt_cards.append(f"<b>{html.escape(label)}:</b> {html.escape(str(val))} {html.escape(unit)}".strip())
            else:
                missing_opt_names.append(label)

        opt_block = ""
        if opt_cards:
            opt_block = (
                "<div style='margin-top:8px;padding:8px;background:#FFFFFF;border:1px solid #C9D8C7;font-size:11px;'>"
                "<b>Additional Recorded Metrics:</b> " + " &nbsp;·&nbsp; ".join(opt_cards) + "</div>"
            )
        missing_block = ""
        if completeness["missing_key"] or missing_opt_names:
            next_items = ", ".join(completeness["missing_key"][:4] or missing_opt_names[:4])
            missing_block = (
                f"<div style='margin-top:6px;font-size:10px;color:#4A6650;'>"
                f"<b>Not recorded in this reading:</b> {html.escape(', '.join(completeness['missing_key'] + missing_opt_names))}. "
                f"<b>Next reading could include:</b> {html.escape(next_items)}.</div>"
            )

        body_block = f"<table width='100%' cellpadding='0' cellspacing='0'>{''.join(rows_html)}</table>{opt_block}{missing_block}"

    # Charts (only when >= 2 readings support trends)
    charts_html = ""
    hist = readings_history or ([latest, previous] if latest and previous else [])
    if len(hist) >= 2:
        w_svg = build_line_trend_svg("Weight Trend", "kg", _reading_points(hist, "body_weight_kg"))
        b_svg = build_line_trend_svg("BMI Trend", "", _reading_points(hist, "bmi"), stroke="#6B9071")
        fm_svg = build_dual_trend_svg(
            "Body Fat & Muscle Rate",
            _reading_points(hist, "body_fat_percent"), "Body Fat %",
            _reading_points(hist, "muscle_rate_percent"), "Muscle Rate %",
        )
        chart_cells = []
        for svg in (w_svg, b_svg, fm_svg):
            if svg:
                chart_cells.append(f"<td width='50%' style='padding:4px;'><img src='{svg}' width='310'/></td>")
        if chart_cells:
            c_rows = []
            for i in range(0, len(chart_cells), 2):
                c_rows.append(f"<tr>{chart_cells[i]}{chart_cells[i+1] if i+1 < len(chart_cells) else '<td></td>'}</tr>")
            charts_html = f"<div style='margin-top:10px;'><b>Progress Trends</b><table width='100%'>{''.join(c_rows)}</table></div>"

    # Wellness estimates & macro guidance block
    est_html = ""
    if wellness_estimates and wellness_estimates.get("metrics"):
        m = wellness_estimates["metrics"]
        est_items = []
        if "estimated_bmr_kcal" in m:
            est_items.append(f"<b>Estimated BMR (Mifflin–St Jeor):</b> {m['estimated_bmr_kcal']} kcal/day")
        if "reference_weight_kg" in m:
            est_items.append(f"<b>Simple Height-Based Reference Estimate:</b> {m['reference_weight_kg']} kg (not a medical target)")
        if "estimated_daily_energy_kcal" in m:
            est_items.append(f"<b>Estimated Daily Energy Need ({m.get('activity_factor')}×):</b> {m['estimated_daily_energy_kcal']} kcal/day")
        macro_block = ""
        if "macros" in m:
            msvg = build_macro_bar_svg(m["macros"])
            macro_block = (
                f"<div style='margin-top:6px;'><img src='{msvg}' width='480'/></div>"
                f"<div style='font-size:10px;color:#4A6650;'>{html.escape(m['macros']['disclaimer'])}</div>"
            )
        formulas_txt = " | ".join(wellness_estimates.get("formulas", []))
        est_html = (
            "<div style='margin-top:10px;padding:10px;background:#F2F6EE;border:1px solid #C9D8C7;font-size:11px;'>"
            "<b>Calculated Wellness Estimates (from recorded data):</b><br>"
            + "<br>".join(est_items)
            + macro_block
            + (f"<div style='margin-top:4px;font-size:9px;color:#4A6650;'>Formulas: {html.escape(formulas_txt)}</div>" if formulas_txt else "")
            + "</div>"
        )

    summary_html = "".join(f"<li>{html.escape(line)}</li>" for line in comp["summary_lines"])
    note_block = f"<p><b>Coach Note:</b> {html.escape(coach_note)}</p>" if coach_note.strip() else ""
    next_fu = f"<p><b>Next Follow-up:</b> {html.escape(customer.next_follow_up_at[:10])}</p>" if customer.next_follow_up_at else ""

    return f"""
    <html>
    <body style="font-family:Segoe UI, Arial, sans-serif; color:#0F2A1D; margin:18px; background:#FFFFFF;">
      <table width="100%" cellpadding="0" cellspacing="0" style="border-bottom:2px solid #375534; padding-bottom:8px; margin-bottom:10px;">
        <tr><td>
          <h2 style="margin:0; color:#0F2A1D;">HerbaRAJ Wellness &amp; Body Composition Report</h2>
          <div style="color:#4A6650; font-size:11px; margin-top:4px;">{reading_meta}</div>
        </td></tr>
      </table>

      <table width="100%" cellpadding="8" cellspacing="0" style="background-color:#E3EED4; margin-bottom:10px;">
        <tr><td style="font-size:12px; color:#0F2A1D;">{' &nbsp;|&nbsp; '.join(profile_parts)}</td></tr>
      </table>

      {body_block}
      {charts_html}
      {est_html}

      <div style="margin-top:10px; font-size:12px; color:#0F2A1D;">
        <b>Summary:</b>
        <ul style="margin-top:4px;">{summary_html}</ul>
        {note_block}
        {next_fu}
      </div>

      <div style="margin-top:14px; padding-top:8px; border-top:1px solid #C9D8C7; color:#4A6650; font-size:10px;">
        {html.escape(DISCLAIMER_TEXT)}
      </div>
    </body>
    </html>
    """


_QT_APP = None


def _ensure_qt_app():
    global _QT_APP
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        _QT_APP = QApplication([])
        return _QT_APP
    return app


def render_html_to_pdf(html_content: str, output_path: Path) -> Path:
    """Render HTML report document to selectable-text PDF via QTextDocument + QPdfWriter."""
    from PyQt6.QtCore import QMarginsF
    from PyQt6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _ensure_qt_app()

    writer = QPdfWriter(str(output_path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(12, 12, 12, 12), QPageLayout.Unit.Millimeter)

    doc = QTextDocument()
    doc.setHtml(html_content)
    doc.print(writer)
    return output_path


def export_report_image(html_content: str, output_path: Path, width_px: int = 1100) -> Path:
    """Render the report document directly to a clean high-DPI PNG/JPEG (never a window screenshot)."""
    from PyQt6.QtCore import QSizeF
    from PyQt6.QtGui import QColor, QImage, QPainter, QTextDocument

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _ensure_qt_app()

    doc = QTextDocument()
    doc.setHtml(html_content)
    doc.setTextWidth(float(width_px))
    sz: QSizeF = doc.size()
    h_px = max(700, int(sz.height()) + 40)

    img = QImage(width_px, h_px, QImage.Format.Format_ARGB32)
    img.fill(QColor("#FFFFFF"))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    doc.drawContents(painter)
    painter.end()

    img.save(str(output_path))
    return output_path


def generate_body_composition_pdf(
    output_path: Path,
    coach: Coach,
    customer: Customer,
    latest: Optional[BodyCompositionReading],
    previous: Optional[BodyCompositionReading] = None,
    coach_note: str = "",
    readings_history: Optional[List[BodyCompositionReading]] = None,
    wellness_estimates: Optional[Dict[str, Any]] = None,
) -> Path:
    """Generate a real PDF body-composition/wellness report (works even with partial or 0 readings)."""
    html_content = build_report_html(
        coach, customer, latest, previous, coach_note,
        readings_history=readings_history,
        wellness_estimates=wellness_estimates,
    )
    return render_html_to_pdf(html_content, output_path)
