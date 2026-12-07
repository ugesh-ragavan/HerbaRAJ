"""
gui/info_cards.py — Visual HUD Info Cards and Night Clock overlay for HerbaRAJ
(adapted from jarvis-home-richardyc/Cards.kt and NightClock).
"""
from __future__ import annotations

import datetime
import random
from typing import Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from gui.theme import C, _OS

FONT = "Bahnschrift Condensed" if _OS == "Windows" else "Sans Serif"
MONO_FONT = "Consolas" if _OS == "Windows" else "Monospace"


class _TempCurveWidget(QWidget):
    """Draws a smooth 7-day temperature curve with high/low labels."""

    def __init__(self, highs: list[float], lows: list[float], days: list[str], parent: Optional[QWidget] = None):
        super().__init__(parent)  # type: ignore[arg-type]
        self._highs = highs or [28, 30, 29, 31, 30, 29, 28]
        self._lows = lows or [22, 23, 22, 24, 23, 22, 21]
        self._days = days or ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        self.setMinimumHeight(88)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        n = min(len(self._highs), len(self._days))
        if n < 2:
            return
        pad_x, top_y, bot_y = 22, 22, h - 22
        all_t = self._highs[:n] + self._lows[:n]
        t_min, t_max = min(all_t), max(all_t)
        span = max(1.0, t_max - t_min)

        def _pt(i: int, temp: float):
            x = pad_x + (w - 2 * pad_x) * (i / (n - 1))
            y = bot_y - ((temp - t_min) / span) * (bot_y - top_y)
            return x, y

        hi_pts = [_pt(i, self._highs[i]) for i in range(n)]
        path = QPainterPath()
        path.moveTo(*hi_pts[0])
        for x, y in hi_pts[1:]:
            path.lineTo(x, y)
        p.setPen(QPen(QColor(C.PRI), 2.2))
        p.drawPath(path)

        p.setFont(QFont(FONT, 9))
        for i, (x, y) in enumerate(hi_pts):
            p.setBrush(QColor(C.PRI))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(int(x) - 3, int(y) - 3, 6, 6)
            p.setPen(QColor(C.TEXT))
            p.drawText(int(x) - 14, int(y) - 6, f"{int(round(self._highs[i]))}°")
            p.setPen(QColor(C.TEXT_DIM))
            p.drawText(int(x) - 14, h - 4, str(self._days[i])[:3])


class InfoCardOverlay(QFrame):
    """Floating glassmorphic card for timers, weather forecasts, and step-by-step guides."""

    _W = 360

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)  # type: ignore[arg-type]
        self.setObjectName("InfoCardOverlay")
        self.setStyleSheet(
            f"#InfoCardOverlay {{"
            f"  background: rgba(8, 10, 18, 240);"
            f"  border: 2px solid {C.PRI};"
            f"  border-radius: 4px;"
            f"}}"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(0)
        shadow.setOffset(5, 5)
        shadow.setColor(QColor(C.ACC))
        self.setGraphicsEffect(shadow)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(14, 12, 14, 12)
        self._layout.setSpacing(8)
        self._timer: Optional[QTimer] = None
        self._remaining = 0
        self._timer_lbl: Optional[QLabel] = None
        self.hide()

    def _clear(self):
        if self._timer is not None:
            self._timer.stop()
            self._timer.deleteLater()
            self._timer = None
        self._timer_lbl = None
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item is None:
                continue
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                sub = item.layout()
                if sub is not None:
                    while sub.count():
                        child = sub.takeAt(0)
                        sw = child.widget() if child is not None else None
                        if sw is not None:
                            sw.deleteLater()

    def _add_header(self, title: str):
        row = QHBoxLayout()
        lbl = QLabel(title)
        lbl.setStyleSheet(f"color: {C.ACC2}; font-family: '{FONT}', 'Segoe UI'; font-size: 15px; font-weight: 900; letter-spacing: 1px;")
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(24, 24)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(
            f"QPushButton {{ color: {C.TEXT_DIM}; background: transparent; border: none; font-size: 13px; }}"
            f"QPushButton:hover {{ color: {C.TEXT}; }}"
        )
        close_btn.clicked.connect(self.dismiss)
        row.addWidget(lbl)
        row.addStretch()
        row.addWidget(close_btn)
        self._layout.addLayout(row)

    def dismiss(self):
        self._clear()
        self.hide()

    def show_card(self, card_type: str, payload: dict):
        self._clear()
        ctype = (card_type or "").lower()
        if ctype == "timer":
            secs = max(1, int(payload.get("seconds") or 60))
            label = str(payload.get("label") or "Timer")
            self._add_header(f"⏱ {label.upper()}")
            self._remaining = secs
            lbl = QLabel(self._fmt_secs(secs))
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(
                f"color: {C.TEXT}; font-family: '{MONO_FONT}'; font-size: 32px; font-weight: bold; padding: 6px 0;"
            )
            self._timer_lbl = lbl
            self._layout.addWidget(lbl)
            timer = QTimer(self)
            timer.timeout.connect(self._tick_timer)
            timer.start(1000)
            self._timer = timer
        elif ctype == "weather":
            city = str(payload.get("city") or "Weather")
            temp = str(payload.get("temp") or "--")
            cond = str(payload.get("condition") or "")
            self._add_header(f"☁ {city.upper()} · {temp}")
            if cond:
                sub = QLabel(cond)
                sub.setStyleSheet(f"color: {C.TEXT_DIM}; font-family: '{FONT}'; font-size: 12px;")
                self._layout.addWidget(sub)
            curve = _TempCurveWidget(
                list(payload.get("highs") or []),
                list(payload.get("lows") or []),
                list(payload.get("days") or []),
                self,
            )
            self._layout.addWidget(curve)
        else:
            title = str(payload.get("title") or "INFO")
            steps = payload.get("steps") or []
            body = str(payload.get("body") or "")
            self._add_header(title.upper())
            if body:
                b = QLabel(body)
                b.setWordWrap(True)
                b.setStyleSheet(f"color: {C.TEXT}; font-family: '{FONT}'; font-size: 12px;")
                self._layout.addWidget(b)
            for idx, step in enumerate(steps[:6], 1):
                s = QLabel(f"{idx}. {step}")
                s.setWordWrap(True)
                s.setStyleSheet(f"color: {C.TEXT}; font-family: '{FONT}'; font-size: 12px; padding: 2px 0;")
                self._layout.addWidget(s)

        self.setFixedWidth(self._W)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()

    def _fmt_secs(self, secs: int) -> str:
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    def _tick_timer(self):
        self._remaining = max(0, self._remaining - 1)
        if self._timer_lbl is not None:
            self._timer_lbl.setText(self._fmt_secs(self._remaining))
            if self._remaining == 0:
                self._timer_lbl.setStyleSheet(
                    f"color: #ff6b6b; font-family: '{FONT}'; font-size: 32px; font-weight: bold; padding: 6px 0;"
                )
        if self._remaining == 0 and self._timer is not None:
            self._timer.stop()

    def reposition(self):
        p = self.parentWidget()
        if p is not None:
            self.move((p.width() - self.width()) // 2, 72)


class NightClockOverlay(QWidget):
    """Low-brightness warm-amber ambient clock overlay (click anywhere to exit)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)  # type: ignore[arg-type]
        self.setStyleSheet("background: #050403;")
        self._layout = QVBoxLayout(self)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._time_lbl = QLabel()
        self._time_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._time_lbl.setStyleSheet(
            f"color: #d98a3c; font-family: '{FONT}'; font-size: 72px; font-weight: bold;"
        )
        self._date_lbl = QLabel()
        self._date_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._date_lbl.setStyleSheet(
            f"color: #7d4f22; font-family: '{FONT}'; font-size: 16px;"
        )
        self._hint_lbl = QLabel("Click anywhere to return to Herba HUD")
        self._hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint_lbl.setStyleSheet(f"color: #4a3118; font-family: '{FONT}'; font-size: 11px; margin-top: 14px;")
        self._layout.addWidget(self._time_lbl)
        self._layout.addWidget(self._date_lbl)
        self._layout.addWidget(self._hint_lbl)

        self._tick = QTimer(self)
        self._tick.timeout.connect(self._update_clock)
        self._drift_counter = 0
        self.hide()

    def _update_clock(self):
        now = datetime.datetime.now()
        self._time_lbl.setText(now.strftime("%I:%M").lstrip("0"))
        self._date_lbl.setText(now.strftime("%A, %B %d"))
        self._drift_counter += 1
        if self._drift_counter % 60 == 0:
            dx = random.randint(-18, 18)
            dy = random.randint(-12, 12)
            self._layout.setContentsMargins(max(0, dx), max(0, dy), max(0, -dx), max(0, -dy))

    def set_enabled(self, enabled: bool):
        if enabled:
            self._update_clock()
            self._tick.start(1000)
            p = self.parentWidget()
            if p is not None:
                self.setGeometry(0, 0, p.width(), p.height())
            self.show()
            self.raise_()
        else:
            self._tick.stop()
            self.hide()

    def mousePressEvent(self, event):
        self.set_enabled(False)
        event.accept()
