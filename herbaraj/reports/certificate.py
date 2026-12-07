"""Best Progress of the Week certificate/card generator."""
from __future__ import annotations

import html
from pathlib import Path

from herbaraj.data.models import Coach, Customer
from herbaraj.reports.body_composition_report import render_html_to_pdf


def generate_certificate_pdf(
    output_path: Path,
    coach: Coach,
    customer: Customer,
    week_range: str,
    basis_summary: str = "",
    message: str = "Congratulations on your consistency and positive progress this week!",
) -> Path:
    """Generate a printable Best Progress of the Week certificate PDF."""
    basis_block = (
        f"<p style='color:#0f766e; font-size:13px;'><b>Selected Basis:</b> {html.escape(basis_summary)}</p>"
        if basis_summary.strip()
        else ""
    )

    html_content = f"""
    <html>
    <body style="font-family:Segoe UI, Arial, sans-serif; color:#0f172a; margin:30px;">
      <div style="border:4px solid #0284c7; border-radius:12px; padding:32px; text-align:center; background:#f8fafc;">
        <div style="color:#0369a1; font-size:14px; letter-spacing:2px; font-weight:bold;">
          HERBARAJ WELLNESS COACHING
        </div>
        <h1 style="color:#0f172a; font-size:28px; margin:16px 0 8px 0;">
          Best Progress of the Week
        </h1>
        <div style="color:#475569; font-size:13px; margin-bottom:24px;">
          {html.escape(week_range)}
        </div>

        <div style="font-size:14px; color:#475569;">Presented to</div>
        <h2 style="color:#0284c7; font-size:26px; margin:8px 0 18px 0;">
          {html.escape(customer.name)}
        </h2>

        <p style="font-size:15px; color:#1e293b; max-width:480px; margin:0 auto 18px auto;">
          {html.escape(message)}
        </p>

        {basis_block}

        <div style="margin-top:36px; border-top:1px solid #cbd5e1; padding-top:12px; font-size:13px; color:#475569;">
          Recognized by Coach <b>{html.escape(coach.name)}</b>
        </div>
      </div>
    </body>
    </html>
    """
    return render_html_to_pdf(html_content, output_path)
