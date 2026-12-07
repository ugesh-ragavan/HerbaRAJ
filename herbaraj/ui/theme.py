"""HerbaRAJ Botanical Gradient Theme — exact palette from user's uploaded swatch.

Palette bands (deepest to lightest):
  - Deep Forest:       #0F2A1D  (main shell, navigation rail, deep text on light surfaces)
  - Rich Moss:         #375534  (elevated dark panels, Coach panel, command bar, gradient base)
  - Sage Pine:         #6B9071  (brand surfaces, active nav gradient, hero gradient center)
  - Soft Mist Sage:    #AEC3B0  (muted light text, soft borders, glowing rings, subtle gradients)
  - Botanical Cream:   #E3EED4  (bright accents, focus rings, gradient CTA highlights, light bg)
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

# Exact Uploaded Palette mapped cleanly to semantic UI tokens
AQUA_TEAL = "#E3EED4"       # Bright botanical cream highlight / focus / active accent
CERULEAN_BLUE = "#AEC3B0"   # Soft mist sage highlight / gradient top
SLATE_COBALT = "#6B9071"    # Sage pine mid-tone brand surface
INDIGO_VIOLET = "#375534"   # Rich moss elevated dark surface
DEEP_PLUM = "#0F2A1D"       # Deepest forest green shell & nav rail
DARK_SHELL = "#0F2A1D"
DARK_SURFACE = "#223D2B"

# Supporting Light Neutrals for Inner Pages
LIGHT_BG = "#F2F6EE"        # Whisper-light tint of #E3EED4
WHITE_CARD = "#FFFFFF"
SOFT_BORDER = "#C9D8C7"
DEEP_TEXT = "#0F2A1D"
MUTED_TEXT = "#4A6650"
TEXT_LIGHT = "#F5F9EF"
TEXT_LIGHT_MUTED = "#AEC3B0"
ATTN_CORAL = "#D97757"

HERBA_STYLESHEET = f"""
QMainWindow, QWidget#Root {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {DARK_SHELL}, stop:0.55 #1E3828, stop:1 {INDIGO_VIOLET});
    color: {TEXT_LIGHT};
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}}
QFrame.NavRail {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {DARK_SHELL}, stop:0.65 #1E3828, stop:1 {INDIGO_VIOLET});
    border: 1px solid rgba(174, 195, 176, 0.18);
    border-radius: 18px;
}}
QFrame.HeroShell {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {DARK_SHELL}, stop:0.52 {INDIGO_VIOLET}, stop:1 {SLATE_COBALT});
    border: 1px solid rgba(174, 195, 176, 0.28);
    border-radius: 20px;
}}
QFrame.CoachPanel {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {INDIGO_VIOLET}, stop:1 #1A3323);
    border: 1px solid rgba(227, 238, 212, 0.18);
    border-radius: 18px;
}}
QFrame.CommandBar {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {DARK_SHELL}, stop:0.55 #1D3827, stop:1 {INDIGO_VIOLET});
    border: 1px solid rgba(174, 195, 176, 0.25);
    border-radius: 18px;
}}
QWidget.InnerPage {{
    background-color: {LIGHT_BG};
    border-radius: 18px;
    color: {DEEP_TEXT};
}}
QWidget.InnerPage QLabel {{
    color: {DEEP_TEXT};
}}
QFrame.GradientHeroCard QLabel {{
    color: {TEXT_LIGHT};
}}
QFrame.LightCard {{
    background-color: {WHITE_CARD};
    border: 1px solid {SOFT_BORDER};
    border-radius: 14px;
    color: {DEEP_TEXT};
}}
QFrame.GradientHeroCard {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {DARK_SHELL}, stop:0.5 {INDIGO_VIOLET}, stop:1 {SLATE_COBALT});
    border: 1px solid rgba(174, 195, 176, 0.40);
    border-radius: 16px;
    color: {TEXT_LIGHT};
}}
QPushButton.NavItem {{
    background-color: transparent;
    color: {TEXT_LIGHT_MUTED};
    border: none;
    border-left: 3px solid transparent;
    border-radius: 11px;
    padding: 10px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton.NavItem:hover {{
    background-color: rgba(174, 195, 176, 0.12);
    color: {AQUA_TEAL};
}}
QPushButton.NavItem:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {INDIGO_VIOLET}, stop:1 {SLATE_COBALT});
    color: {AQUA_TEAL};
    border-left: 4px solid {AQUA_TEAL};
    font-weight: 700;
}}
QPushButton.GradientBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {CERULEAN_BLUE}, stop:1 {AQUA_TEAL});
    color: {DARK_SHELL};
    border: none;
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 700;
}}
QPushButton.GradientBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {AQUA_TEAL}, stop:1 #F2F7E8);
}}
QPushButton.PrimaryCobaltBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {INDIGO_VIOLET}, stop:1 {SLATE_COBALT});
    color: {TEXT_LIGHT};
    border: 1px solid rgba(227, 238, 212, 0.22);
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 700;
}}
QPushButton.PrimaryCobaltBtn:hover {{
    border-color: {AQUA_TEAL};
}}
QPushButton.OutlineBtn {{
    background-color: {WHITE_CARD};
    color: {INDIGO_VIOLET};
    border: 1px solid {SLATE_COBALT};
    border-radius: 10px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton.OutlineBtn:hover {{
    background-color: {AQUA_TEAL};
    border-color: {INDIGO_VIOLET};
}}
QPushButton.DarkOutlineBtn {{
    background-color: rgba(174, 195, 176, 0.08);
    color: {TEXT_LIGHT};
    border: 1px solid rgba(174, 195, 176, 0.25);
    border-radius: 10px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton.DarkOutlineBtn:hover {{
    border-color: {AQUA_TEAL};
    color: {AQUA_TEAL};
}}
QPushButton.ChipBtn {{
    background-color: rgba(174, 195, 176, 0.10);
    color: {TEXT_LIGHT_MUTED};
    border: 1px solid rgba(174, 195, 176, 0.20);
    border-radius: 14px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton.ChipBtn:hover {{
    border-color: {AQUA_TEAL};
    color: {AQUA_TEAL};
}}
QPushButton.ChipBtn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {SLATE_COBALT}, stop:1 {AQUA_TEAL});
    color: {DARK_SHELL};
    border: none;
    font-weight: 700;
}}
QLineEdit, QTextEdit, QComboBox {{
    background-color: {DARK_SHELL};
    border: 1px solid rgba(174, 195, 176, 0.30);
    border-radius: 10px;
    padding: 8px 12px;
    color: {TEXT_LIGHT};
}}
QLineEdit:focus, QTextEdit:focus {{
    border: 1.5px solid {AQUA_TEAL};
}}
QLineEdit.LightInput, QTextEdit.LightInput, QComboBox.LightInput {{
    background-color: {WHITE_CARD};
    border: 1px solid {SOFT_BORDER};
    color: {DEEP_TEXT};
}}
QLineEdit.LightInput:focus, QTextEdit.LightInput:focus {{
    border: 1.5px solid {SLATE_COBALT};
}}
QListWidget {{
    background-color: transparent;
    border: none;
    outline: none;
}}
QListWidget::item {{
    padding: 5px;
    border-radius: 10px;
}}
QListWidget::item:selected {{
    background-color: {AQUA_TEAL};
    border: 1px solid {SLATE_COBALT};
}}
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{
    border: none;
    background: transparent;
}}
QComboBox.LightInput QAbstractItemView {{
    background-color: {WHITE_CARD};
    color: {DEEP_TEXT};
    selection-background-color: {AQUA_TEAL};
    selection-color: {DEEP_TEXT};
    border: 1px solid {SOFT_BORDER};
}}
"""


class HerbaBrandMark(QWidget):
    """Botanical-tech emblem shaded with #E3EED4 -> #AEC3B0 -> #6B9071."""

    def __init__(self, size: int = 34, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = min(self.width(), self.height())
        cx, cy = s / 2.0, s / 2.0

        grad = QLinearGradient(0, 0, s, s)
        grad.setColorAt(0.0, QColor(AQUA_TEAL))
        grad.setColorAt(0.55, QColor(CERULEAN_BLUE))
        grad.setColorAt(1.0, QColor(SLATE_COBALT))

        p.setPen(QPen(grad, 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(3, 3, s - 6, s - 6), 35 * 16, 260 * 16)

        leaf = QPainterPath()
        leaf.moveTo(cx - s * 0.14, cy + s * 0.16)
        leaf.quadTo(cx - s * 0.22, cy - s * 0.18, cx + s * 0.21, cy - s * 0.21)
        leaf.quadTo(cx + s * 0.16, cy + s * 0.18, cx - s * 0.14, cy + s * 0.16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawPath(leaf)

        p.setPen(QPen(QColor(DARK_SHELL), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - s * 0.10, cy + s * 0.12), QPointF(cx + s * 0.11, cy - s * 0.09))
