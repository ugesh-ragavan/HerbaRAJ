"""HerbaRAJ Mascot Widget — Aqua / Cerulean / Indigo Gradient Assistant Aura."""
from __future__ import annotations

import math
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import QWidget

from core.avatar_stylized import StylizedBuddyAvatar
from herbaraj.ui.theme import (
    AQUA_TEAL,
    ATTN_CORAL,
    CERULEAN_BLUE,
    DARK_SHELL,
    DEEP_PLUM,
    INDIGO_VIOLET,
    SLATE_COBALT,
)

_STATE_META = {
    "idle": ("READY", CERULEAN_BLUE, AQUA_TEAL, "LISTENING"),
    "listening": ("LISTENING", AQUA_TEAL, CERULEAN_BLUE, "LISTENING"),
    "muted": ("MUTED", ATTN_CORAL, INDIGO_VIOLET, "LISTENING"),
    "thinking": ("THINKING", CERULEAN_BLUE, INDIGO_VIOLET, "THINKING"),
    "working": ("WORKING", AQUA_TEAL, SLATE_COBALT, "PROCESSING"),
    "speaking": ("SPEAKING", AQUA_TEAL, CERULEAN_BLUE, "SPEAKING"),
    "waiting_confirmation": ("CONFIRM", ATTN_CORAL, AQUA_TEAL, "THINKING"),
    "completed": ("COMPLETE", AQUA_TEAL, CERULEAN_BLUE, "LISTENING"),
    "error": ("ATTENTION", ATTN_CORAL, DEEP_PLUM, "LISTENING"),
}


class HerbaMascotWidget(QWidget):
    """Centers the INBA 5.3 default avatar inside a layered aqua-blue-violet gradient aura."""

    def __init__(self, parent=None, size: int = 290):
        super().__init__(parent)
        self.setMinimumSize(size, size + 36)
        self._avatar = StylizedBuddyAvatar(style="minimal_boy")
        self._state = "idle"
        self._status_detail = ""
        self._audio_level = 0.0
        self._t = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str, detail: str = "") -> None:
        norm = str(state or "idle").strip().lower()
        if norm not in _STATE_META:
            norm = "idle"
        self._state = norm
        self._status_detail = detail
        self.update()

    def set_speaking(self, speaking: bool) -> None:
        self.set_state("speaking" if speaking else "idle")

    def set_audio_level(self, level: float) -> None:
        self._audio_level = max(0.0, min(1.0, float(level)))
        self.update()

    def _tick(self) -> None:
        self._t += 0.033
        _, _, _, av_state = _STATE_META.get(self._state, _STATE_META["idle"])
        speaking = self._state == "speaking"
        self._avatar.step(
            0.033,
            0.0 if self._state == "muted" else (self._audio_level if speaking or self._state == "listening" else 0.10),
            speaking=speaking,
            muted=(self._state == "muted"),
            state=av_state,
        )
        self.update()

    def _draw_gradient_rings(self, p: QPainter, cx: float, cy: float, r: float, pri: QColor, acc: QColor) -> None:
        p.save()
        ring_grad = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
        ring_grad.setColorAt(0.0, QColor(AQUA_TEAL))
        ring_grad.setColorAt(0.5, QColor(CERULEAN_BLUE))
        ring_grad.setColorAt(1.0, QColor(SLATE_COBALT))

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(174, 195, 176, 70), 1.5))
        p.drawEllipse(QPointF(cx, cy), r * 1.15, r * 1.15)

        outer_r = r * 1.24
        p.setPen(QPen(QColor(107, 144, 113, 95), 1.4, Qt.PenStyle.DashLine))
        p.drawEllipse(QPointF(cx, cy), outer_r, outer_r)

        start_deg = int((self._t * (38 if self._state in ("thinking", "working") else 16)) % 360)
        p.setPen(QPen(ring_grad, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2), start_deg * 16, 82 * 16)
        p.drawArc(QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2), (start_deg + 180) * 16, 48 * 16)

        if self._state != "idle":
            ang = math.radians(-start_deg)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(AQUA_TEAL))
            p.drawEllipse(QPointF(cx + math.cos(ang) * outer_r, cy + math.sin(ang) * outer_r), 4.2, 4.2)

        # Minimal floating botanical leaf & droplet accents
        lx, ly = cx + r * 1.14, cy - r * 0.56 + math.cos(self._t * 1.2) * 2.5
        leaf = QPainterPath()
        leaf.moveTo(lx - 5, ly + 5)
        leaf.quadTo(lx - 6, ly - 5, lx + 6, ly - 5)
        leaf.quadTo(lx + 5, ly + 6, lx - 5, ly + 5)
        p.setPen(QPen(QColor(227, 238, 212, 150), 1.2))
        p.setBrush(QColor(227, 238, 212, 36))
        p.drawPath(leaf)

        dx, dy = cx - r * 1.14, cy - r * 0.54 + math.sin(self._t * 1.3) * 2.5
        drop = QPainterPath()
        drop.moveTo(dx, dy - 6)
        drop.quadTo(dx + 5, dy + 2, dx, dy + 5)
        drop.quadTo(dx - 5, dy + 2, dx, dy - 6)
        p.setPen(QPen(QColor(174, 195, 176, 155), 1.2))
        p.setBrush(QColor(174, 195, 176, 38))
        p.drawPath(drop)
        p.restore()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        label, pri_hex, acc_hex, _ = _STATE_META.get(self._state, _STATE_META["idle"])
        pri_col = QColor(pri_hex)
        acc_col = QColor(acc_hex)

        r = min(w, h - 36) * 0.36
        cx = w / 2.0
        cy = (h - 36) / 2.0

        halo = QRadialGradient(QPointF(cx, cy), r * 1.45)
        halo.setColorAt(0.0, QColor(227, 238, 212, 46 if self._state in ("listening", "speaking") else 26))
        halo.setColorAt(0.5, QColor(107, 144, 113, 52))
        halo.setColorAt(1.0, QColor(15, 42, 29, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), r * 1.45, r * 1.45)

        self._draw_gradient_rings(p, cx, cy, r, pri_col, acc_col)

        self._avatar.paint(
            p, cx, cy, r,
            primary=pri_col,
            accent=acc_col,
            bg=QColor(INDIGO_VIOLET),
        )

        badge_text = label if not self._status_detail else f"{label} · {self._status_detail[:28]}"
        font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.3)
        p.setFont(font)
        tw = p.fontMetrics().horizontalAdvance(badge_text)
        pw = tw + 28
        pill = QRectF(cx - pw / 2.0, h - 30, pw, 24)
        p.setBrush(QColor(DARK_SHELL))
        p.setPen(QPen(QColor(pri_col.red(), pri_col.green(), pri_col.blue(), 195), 1.3))
        p.drawRoundedRect(pill, 12, 12)
        p.setPen(pri_col)
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, badge_text)
