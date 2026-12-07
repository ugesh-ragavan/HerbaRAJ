"""Clean vector SVG & QPainter wellness charts for HerbaRAJ reports and workspace."""
from __future__ import annotations

import base64
import html
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget


def _svg_data_uri(svg_xml: str) -> str:
    b64 = base64.b64encode(svg_xml.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def build_line_trend_svg(
    title: str,
    unit: str,
    points: List[Tuple[str, float]],
    stroke: str = "#375534",
    width: int = 340,
    height: int = 135,
) -> Optional[str]:
    """Generate a clean 2D trend SVG data-URI when >= 2 points exist."""
    if len(points) < 2:
        return None

    pad_l, pad_r, pad_t, pad_b = 42, 18, 26, 26
    pw = width - pad_l - pad_r
    ph = height - pad_t - pad_b
    vals = [float(v) for _, v in points]
    vmin, vmax = min(vals), max(vals)
    span = max(0.5, vmax - vmin)

    coords = []
    n = len(points)
    for i, (dt, val) in enumerate(points):
        x = pad_l + (pw * i / max(1, n - 1))
        y = pad_t + ph - ((float(val) - vmin) / span) * ph
        coords.append((x, y, dt[:10], float(val)))

    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
    dots = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.8" fill="{stroke}" stroke="#FFFFFF" stroke-width="1.4"/>'
        f'<text x="{x:.1f}" y="{y - 7:.1f}" text-anchor="middle" font-size="9" font-family="Segoe UI,Arial" fill="#0F2A1D">{v}</text>'
        for x, y, _, v in coords
    )
    first_dt = html.escape(coords[0][2])
    last_dt = html.escape(coords[-1][2])
    delta = round(vals[-1] - vals[0], 2)
    dir_txt = f"{'↑' if delta > 0 else ('↓' if delta < 0 else '→')} {abs(delta)} {unit}".strip()

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" rx="8" fill="#FFFFFF" stroke="#C9D8C7"/>'
        f'<text x="12" y="16" font-size="11" font-weight="bold" font-family="Segoe UI,Arial" fill="#0F2A1D">{html.escape(title)} ({html.escape(unit or "val")})</text>'
        f'<text x="{width - 12}" y="16" text-anchor="end" font-size="10" font-weight="bold" font-family="Segoe UI,Arial" fill="#375534">{html.escape(dir_txt)}</text>'
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="#C9D8C7" stroke-width="1"/>'
        f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{pad_l + pw}" y2="{pad_t + ph}" stroke="#C9D8C7" stroke-width="1"/>'
        f'<polyline fill="none" stroke="{stroke}" stroke-width="2.4" points="{poly}"/>'
        f'{dots}'
        f'<text x="{pad_l}" y="{height - 7}" font-size="9" font-family="Segoe UI,Arial" fill="#4A6650">{first_dt}</text>'
        f'<text x="{pad_l + pw}" y="{height - 7}" text-anchor="end" font-size="9" font-family="Segoe UI,Arial" fill="#4A6650">{last_dt}</text>'
        f'</svg>'
    )
    return _svg_data_uri(svg)


def build_dual_trend_svg(
    title: str,
    points_a: List[Tuple[str, float]],
    label_a: str,
    points_b: List[Tuple[str, float]],
    label_b: str,
    width: int = 340,
    height: int = 135,
) -> Optional[str]:
    """Aligned two-line chart (e.g., Body Fat % and Muscle Rate %)."""
    if len(points_a) < 2 and len(points_b) < 2:
        return None
    all_vals = [float(v) for _, v in points_a] + [float(v) for _, v in points_b]
    vmin, vmax = min(all_vals), max(all_vals)
    span = max(0.5, vmax - vmin)
    pad_l, pad_r, pad_t, pad_b = 38, 18, 28, 26
    pw = width - pad_l - pad_r
    ph = height - pad_t - pad_b

    def _series(pts, color):
        if len(pts) < 2:
            return ""
        cs = [
            (pad_l + (pw * i / max(1, len(pts) - 1)), pad_t + ph - ((float(v) - vmin) / span) * ph, v)
            for i, (_, v) in enumerate(pts)
        ]
        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in cs)
        dots = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="{color}"/>' for x, y, _ in cs)
        return f'<polyline fill="none" stroke="{color}" stroke-width="2.2" points="{poly}"/>{dots}'

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" rx="8" fill="#FFFFFF" stroke="#C9D8C7"/>'
        f'<text x="12" y="16" font-size="11" font-weight="bold" font-family="Segoe UI,Arial" fill="#0F2A1D">{html.escape(title)}</text>'
        f'<text x="{width - 12}" y="16" text-anchor="end" font-size="9" font-family="Segoe UI,Arial" fill="#375534">■ {html.escape(label_a)}   ■ {html.escape(label_b)}</text>'
        f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{pad_l + pw}" y2="{pad_t + ph}" stroke="#C9D8C7" stroke-width="1"/>'
        f'{_series(points_a, "#375534")}'
        f'{_series(points_b, "#6B9071")}'
        f'<text x="8" y="{pad_t + 8}" font-size="9" font-family="Segoe UI,Arial" fill="#4A6650">{vmax:.1f}%</text>'
        f'<text x="8" y="{pad_t + ph}" font-size="9" font-family="Segoe UI,Arial" fill="#4A6650">{vmin:.1f}%</text>'
        f'</svg>'
    )
    return _svg_data_uri(svg)


def build_macro_bar_svg(macros: Dict[str, Any], width: int = 520, height: int = 72) -> str:
    """Horizontal stacked calorie split bar for Protein / Carbs / Fat."""
    p_pct = max(1, int(macros.get("protein_pct", 30)))
    c_pct = max(1, int(macros.get("carbs_pct", 40)))
    f_pct = max(1, 100 - p_pct - c_pct)
    bar_w = width - 24
    pw = bar_w * p_pct / 100.0
    cw = bar_w * c_pct / 100.0
    fw = max(2.0, bar_w - pw - cw)

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" rx="8" fill="#FFFFFF" stroke="#C9D8C7"/>'
        f'<text x="12" y="18" font-size="11" font-weight="bold" font-family="Segoe UI,Arial" fill="#0F2A1D">'
        f'Calorie Split ({macros.get("target_calories_kcal")} kcal/day)</text>'
        f'<rect x="12" y="26" width="{pw:.1f}" height="16" fill="#0F2A1D"/>'
        f'<rect x="{12 + pw:.1f}" y="26" width="{cw:.1f}" height="16" fill="#6B9071"/>'
        f'<rect x="{12 + pw + cw:.1f}" y="26" width="{fw:.1f}" height="16" fill="#AEC3B0"/>'
        f'<text x="12" y="58" font-size="10" font-family="Segoe UI,Arial" fill="#0F2A1D">'
        f'Protein: {macros.get("protein_g")}g ({p_pct}%)   |   Carbs: {macros.get("carbs_g")}g ({c_pct}%)   |   Fat: {macros.get("fat_g")}g ({f_pct}%)'
        f'</text></svg>'
    )
    return _svg_data_uri(svg)


class MiniLineChartWidget(QFrame):
    """Lightweight PyQt6 QPainter line chart for the on-screen Reports & Body Comp views."""

    def __init__(self, title: str, unit: str, points: Optional[List[Tuple[str, float]]] = None, stroke: str = "#375534", parent=None):
        super().__init__(parent)
        self.title = title
        self.unit = unit
        self.points: List[Tuple[str, float]] = list(points or [])
        self.stroke = QColor(stroke)
        self.setMinimumHeight(140)
        self.setStyleSheet("QFrame { background:#FFFFFF; border:1px solid #C9D8C7; border-radius:12px; }")

    def set_series(self, points: List[Tuple[str, float]]) -> None:
        self.points = list(points or [])
        self.update()

    def paintEvent(self, _event) -> None:
        super().paintEvent(_event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.setPen(QColor("#0F2A1D"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        p.drawText(QRectF(14, 10, w - 28, 20), Qt.AlignmentFlag.AlignLeft, f"{self.title} ({self.unit or 'val'})")

        if len(self.points) < 2:
            p.setPen(QColor("#4A6650"))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(QRectF(14, 38, w - 28, h - 48), Qt.AlignmentFlag.AlignCenter, "Add at least 2 readings to display trend.")
            return

        vals = [float(v) for _, v in self.points]
        vmin, vmax = min(vals), max(vals)
        span = max(0.5, vmax - vmin)
        pad_l, pad_r, pad_t, pad_b = 38, 18, 36, 26
        pw, ph = max(20, w - pad_l - pad_r), max(20, h - pad_t - pad_b)

        coords = [
            QPointF(pad_l + pw * i / max(1, len(self.points) - 1), pad_t + ph - ((float(v) - vmin) / span) * ph)
            for i, (_, v) in enumerate(self.points)
        ]
        p.setPen(QPen(QColor("#DCE5DC"), 1))
        p.drawLine(QPointF(pad_l, pad_t + ph), QPointF(pad_l + pw, pad_t + ph))

        path = QPainterPath(coords[0])
        for pt in coords[1:]:
            path.lineTo(pt)
        p.setPen(QPen(self.stroke, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)

        p.setFont(QFont("Segoe UI", 8))
        for pt, (_, val) in zip(coords, self.points):
            p.setPen(QPen(QColor("#FFFFFF"), 1.5))
            p.setBrush(self.stroke)
            p.drawEllipse(pt, 4.0, 4.0)
            p.setPen(QColor("#0F2A1D"))
            p.drawText(QRectF(pt.x() - 22, pt.y() - 18, 44, 14), Qt.AlignmentFlag.AlignCenter, str(val))

        p.setPen(QColor("#4A6650"))
        p.drawText(QRectF(pad_l, h - 20, 90, 16), Qt.AlignmentFlag.AlignLeft, self.points[0][0][:10])
        p.drawText(QRectF(w - 110, h - 20, 92, 16), Qt.AlignmentFlag.AlignRight, self.points[-1][0][:10])
