"""
core/avatar_stylized.py — Multi-style expressive 2D character avatars for INBA v4.

Supports 3 selectable styles with unified emotions & dance animations:
  1. "handsome_boy" — Smooth, handsome dark-skinned boy character (fluffy hair, silver chain, chill/expressive vibe)
  2. "minimal_boy"  — Minimalist clean-ink boy character (round glasses, headphones, hoodie)
  3. "cute_robot"   — Sleek rounded slate-blue floating mini robot with glowing cyan visor eyes & smile

Emotions: "neutral", "happy", "dance", "sarcastic", "caring", "excited", "thinking", "sleepy"
Pure QPainter (lightweight, zero NumPy 3D projection overhead per frame).
"""
from __future__ import annotations

import math
import random
import re

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)

AVATAR_STYLES = ("minimal_boy", "handsome_boy", "cute_robot", "holo_blob")
AVATAR_EMOTIONS = ("neutral", "happy", "dance", "sarcastic", "caring", "excited", "thinking", "sleepy")


def infer_emotion(text: str) -> str:
    """Lightweight keyword sentiment inference for INBA's emotion & dance triggers."""
    t = (text or "").lower()
    if not t:
        return "neutral"
    if re.search(r"\b(dance|celebrate|party|woohoo|sema+|awesome|nailed it|congrats|passed|yay)\b", t):
        return "dance"
    if re.search(r"\b(happy|glad|great|nice|cool|love|sweet|haha|lol)\b", t):
        return "happy"
    if re.search(r"\b(allergic to sleep|debugging|tabs|procrastinat|obvious|wander off|sure boss)\b", t):
        return "sarcastic"
    if re.search(r"\b(rest|sleep|tired|stressed|mood illa|stuck|sorry|take care|hydrate|water|breathe)\b", t):
        return "caring"
    if re.search(r"\b(wow|whoa|amazing|incredible|boom)\b", t):
        return "excited"
    return "neutral"


def _c(col: QColor, a: float) -> QColor:
    q = QColor(col)
    q.setAlpha(int(max(0.0, min(255.0, a))))
    return q


def _rate(dt: float, tau: float) -> float:
    return 1.0 - math.exp(-max(0.0, dt) / max(1e-4, tau))


class StylizedBuddyAvatar:
    """Expressive multi-style 2D avatar with unified emotions, dance, and HoloAvatar API."""

    SPAN = 2.45

    def __init__(self, style: str | None = None) -> None:
        self.muted = False
        self._t = 0.0
        self._amp = 0.0
        self._glow = 0.0
        self._speaking = False
        self._state = "LISTENING"

        self._emotion = "neutral"
        self._emotion_cd = 0.0

        self._mouth = 0.0
        self._wide = 0.0
        self._blink = 0.0
        self._blink_cd = 2.8

        self._gaze = [0.0, 0.0]
        self._gaze_target = [0.0, 0.0]
        self._gaze_hold = 0.0
        self._bob = 0.0
        self._dance_x = 0.0
        self._dance_y = 0.0

        if style and style in AVATAR_STYLES:
            self.style = style
        else:
            try:
                from memory.config_manager import get_avatar_style
                self.style = get_avatar_style()
            except Exception:
                self.style = "minimal_boy"

    def set_emotion(self, emotion: str, duration: float = 5.0) -> str:
        emo = (emotion or "neutral").strip().lower()
        if emo not in AVATAR_EMOTIONS:
            emo = "neutral"
        self._emotion = emo
        self._emotion_cd = max(0.5, float(duration)) if emo != "neutral" else 0.0
        return emo

    def set_style(self, style: str) -> str:
        s = (style or "").strip().lower()
        aliases = {
            "1": "handsome_boy", "handsome": "handsome_boy", "handsome_boy": "handsome_boy",
            "dark_boy": "handsome_boy", "pixel": "handsome_boy", "pixel_boy": "handsome_boy",
            "2": "minimal_boy", "minimal": "minimal_boy", "abstract": "minimal_boy",
            "minimal_boy": "minimal_boy",
            "3": "cute_robot", "robot": "cute_robot", "cute_robot": "cute_robot",
            "4": "holo_blob", "blob": "holo_blob", "holo": "holo_blob",
            "holo_blob": "holo_blob", "liquid": "holo_blob",
        }
        resolved = aliases.get(s, s if s in AVATAR_STYLES else "minimal_boy")
        self.style = resolved
        try:
            from memory.config_manager import save_avatar_style
            save_avatar_style(resolved)
        except Exception:
            pass
        return resolved

    def cycle_style(self) -> str:
        idx = AVATAR_STYLES.index(self.style) if self.style in AVATAR_STYLES else 0
        return self.set_style(AVATAR_STYLES[(idx + 1) % len(AVATAR_STYLES)])

    def glance(self, dx: float, dy: float, hold: float = 1.1) -> None:
        self._gaze_target = [max(-1.0, min(1.0, float(dx))), max(-1.0, min(1.0, float(dy)))]
        self._gaze_hold = max(0.1, float(hold))

    def _active_emotion(self) -> str:
        if self._state == "SLEEPING":
            return "sleepy"
        if self._state in ("THINKING", "PROCESSING"):
            return "thinking"
        return self._emotion

    def step(
        self,
        dt: float,
        amp: float,
        *,
        speaking: bool = False,
        muted: bool = False,
        state: str = "LISTENING",
        v_open: float | None = None,
        v_wide: float = 0.0,
        v_level: float | None = None,
        v_seq: int = 0,
        v_hop: float = 0.02,
    ) -> None:
        dt = max(0.0, min(0.12, float(dt)))
        self._t += dt
        self._speaking = bool(speaking)
        self.muted = bool(muted)
        self._state = (state or "LISTENING").upper()

        if self._emotion_cd > 0.0:
            self._emotion_cd -= dt
            if self._emotion_cd <= 0.0:
                self._emotion = "neutral"

        target_amp = max(0.0, min(1.0, float(v_level if v_level is not None else amp)))
        self._amp += (target_amp - self._amp) * _rate(dt, 0.045)
        self._glow += (target_amp - self._glow) * _rate(dt, 0.08)

        if self._speaking:
            target_open = max(0.0, min(1.0, float(v_open if v_open is not None else target_amp * 0.95)))
            tau = 0.018 if target_open > self._mouth else 0.014
            self._mouth += (target_open - self._mouth) * _rate(dt, tau)
            self._wide += (max(-0.5, min(1.0, float(v_wide))) - self._wide) * _rate(dt, 0.03)
        else:
            self._mouth += (0.0 - self._mouth) * _rate(dt, 0.055)
            self._wide += (0.0 - self._wide) * _rate(dt, 0.06)

        if self._state == "SLEEPING":
            self._blink += (1.0 - self._blink) * _rate(dt, 0.09)
        else:
            self._blink_cd -= dt
            if self._blink_cd <= 0.0:
                self._blink_cd = random.uniform(2.6, 5.2)
                self._blink = 1.0
            self._blink += (0.0 - self._blink) * _rate(dt, 0.055)

        emo = self._active_emotion()
        if self._gaze_hold > 0.0:
            self._gaze_hold -= dt
        elif emo == "thinking":
            self._gaze_target = [0.48, -0.42]
        elif emo == "sarcastic":
            self._gaze_target = [0.55, -0.08]
        elif self._speaking:
            self._gaze_target = [math.sin(self._t * 1.1) * 0.14, math.cos(self._t * 0.8) * 0.08]
        else:
            self._gaze_target = [0.0, 0.0]

        g_rate = _rate(dt, 0.07)
        self._gaze[0] += (self._gaze_target[0] - self._gaze[0]) * g_rate
        self._gaze[1] += (self._gaze_target[1] - self._gaze[1]) * g_rate

        # Dance & lively body motion
        if emo in ("dance", "happy", "excited"):
            spd = 6.5 if emo == "dance" else 4.5
            sx = 0.075 if emo == "dance" else 0.030
            sy = 0.065 if emo == "dance" else 0.035
            self._dance_x = math.sin(self._t * spd) * sx
            self._dance_y = -abs(math.sin(self._t * spd)) * sy
            self._bob = 0.0
        else:
            self._dance_x *= 0.85
            self._dance_y *= 0.85
            bob_amp = 0.032 if self._speaking else (0.014 if self._state != "SLEEPING" else 0.008)
            bob_spd = 4.2 if self._speaking else 1.5
            self._bob = math.sin(self._t * bob_spd) * bob_amp

    def paint(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        r: float,
        primary: QColor,
        accent: QColor,
        bg: QColor | None = None,
    ) -> None:
        if bg is None:
            bg = QColor(4, 10, 16)

        p.save()
        dcx = cx + self._dance_x * r
        dcy = cy + self._dance_y * r
        if self.style in ("handsome_boy", "pixel_boy"):
            self._paint_handsome_boy(p, dcx, dcy, r, primary, accent, bg)
        elif self.style == "cute_robot":
            self._paint_cute_robot(p, dcx, dcy, r, primary, accent, bg)
        elif self.style == "holo_blob":
            self._paint_holo_blob(p, dcx, dcy, r, primary, accent, bg)
        else:
            self._paint_minimal_boy(p, dcx, dcy, r, primary, accent, bg)
        p.restore()

    # ── Style 1: Handsome Dark-Skinned Boy ───────────────────────────────────

    def _paint_handsome_boy(
        self, p: QPainter, cx: float, cy: float, r: float,
        primary: QColor, accent: QColor, bg: QColor,
    ) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        amp = self._glow
        emo = self._active_emotion()
        sleeping = emo == "sleepy"
        thinking = emo == "thinking"
        hy = cy - r * 0.08 + self._bob * r

        aura_r = r * (1.52 + 0.16 * amp)
        grad = QRadialGradient(cx, hy + r * 0.14, aura_r)
        grad.setColorAt(0.0, _c(primary, 36 + 50 * amp))
        grad.setColorAt(0.6, _c(primary, 12 + 24 * amp))
        grad.setColorAt(1.0, _c(primary, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(QPointF(cx, hy + r * 0.14), aura_r, aura_r)

        ink = QColor(18, 16, 18)
        hair_col = QColor(24, 22, 24)
        skin = QColor(156, 92, 60)
        skin_sh = QColor(124, 68, 42)
        skin_hi = QColor(180, 114, 78)
        tee = QColor(18, 20, 24)
        stroke_w = max(2.2, r * 0.032)

        # Casual black tee + shoulders
        neck_y = hy + r * 0.52
        sh_y = hy + r * 0.84
        bot_y = hy + r * 1.24
        body = QPainterPath()
        body.moveTo(cx - r * 0.82, bot_y)
        body.quadTo(cx - r * 0.78, sh_y, cx - r * 0.28, neck_y + r * 0.08)
        body.lineTo(cx + r * 0.28, neck_y + r * 0.08)
        body.quadTo(cx + r * 0.78, sh_y, cx + r * 0.82, bot_y)
        body.closeSubpath()
        p.setBrush(QBrush(tee))
        p.setPen(QPen(_c(primary, 150 + 70 * amp), stroke_w * 0.85))
        p.drawPath(body)

        # Neck + chin shadow
        p.setBrush(QBrush(skin))
        p.setPen(QPen(ink, stroke_w * 0.85))
        p.drawRoundedRect(QRectF(cx - r * 0.15, hy + r * 0.36, r * 0.30, r * 0.30), r * 0.08, r * 0.08)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(skin_sh))
        p.drawEllipse(QPointF(cx, hy + r * 0.48), r * 0.15, r * 0.07)

        # Silver chain necklace (like reference image 2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(215, 225, 235), max(1.8, r * 0.024), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(cx - r * 0.22, neck_y + r * 0.02, r * 0.44, r * 0.42), 195 * 16, 150 * 16)

        # Ears
        for side in (-1.0, 1.0):
            ex = cx + side * r * 0.44
            ey = hy + r * 0.08
            p.setBrush(QBrush(skin if side < 0 else skin_hi))
            p.setPen(QPen(ink, stroke_w * 0.9))
            p.drawEllipse(QPointF(ex, ey), r * 0.09, r * 0.13)

        # Smooth rounded-jaw face
        head = QPainterPath()
        head.moveTo(cx - r * 0.43, hy - r * 0.06)
        head.quadTo(cx - r * 0.44, hy - r * 0.54, cx, hy - r * 0.54)
        head.quadTo(cx + r * 0.44, hy - r * 0.54, cx + r * 0.43, hy - r * 0.06)
        head.quadTo(cx + r * 0.40, hy + r * 0.46, cx, hy + r * 0.51)
        head.quadTo(cx - r * 0.40, hy + r * 0.46, cx - r * 0.43, hy - r * 0.06)
        head.closeSubpath()
        p.setBrush(QBrush(skin))
        p.setPen(QPen(ink, stroke_w))
        p.drawPath(head)

        # Fluffy wavy dark hair (like reference images 2 & 3)
        hair = QPainterPath()
        hair.moveTo(cx - r * 0.44, hy - r * 0.02)
        hair.quadTo(cx - r * 0.56, hy - r * 0.18, cx - r * 0.50, hy - r * 0.34)
        hair.quadTo(cx - r * 0.58, hy - r * 0.48, cx - r * 0.36, hy - r * 0.54)
        hair.quadTo(cx - r * 0.32, hy - r * 0.72, cx - r * 0.08, hy - r * 0.66)
        hair.quadTo(cx + r * 0.06, hy - r * 0.80, cx + r * 0.22, hy - r * 0.66)
        hair.quadTo(cx + r * 0.46, hy - r * 0.70, cx + r * 0.48, hy - r * 0.46)
        hair.quadTo(cx + r * 0.60, hy - r * 0.34, cx + r * 0.48, hy - r * 0.18)
        hair.quadTo(cx + r * 0.50, hy - r * 0.04, cx + r * 0.42, hy - r * 0.02)
        # Soft wavy bangs
        hair.quadTo(cx + r * 0.30, hy - r * 0.24, cx + r * 0.14, hy - r * 0.12)
        hair.quadTo(cx + r * 0.02, hy - r * 0.26, cx - r * 0.10, hy - r * 0.10)
        hair.quadTo(cx - r * 0.26, hy - r * 0.28, cx - r * 0.44, hy - r * 0.02)
        hair.closeSubpath()
        p.setBrush(QBrush(hair_col))
        p.setPen(QPen(ink, stroke_w * 0.85))
        p.drawPath(hair)

        # Expressive thick brows
        brow_l = -r * 0.03 if thinking else (r * 0.015 if emo == "sarcastic" else 0.0)
        brow_r = -r * 0.06 if (thinking or emo == "sarcastic") else (-r * 0.02 if self._speaking else 0.0)
        p.setPen(QPen(ink, stroke_w * 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - r * 0.28, hy - r * 0.09 + brow_l), QPointF(cx - r * 0.10, hy - r * 0.11 + brow_l))
        p.drawLine(QPointF(cx + r * 0.10, hy - r * 0.11 + brow_r), QPointF(cx + r * 0.28, hy - r * 0.08 + brow_r))

        # Eyes (chill half-lidded / bright expressive like Image 2 & 3)
        eye_y = hy + r * 0.05
        eye_vis = max(0.06, 1.0 - self._blink)
        for side in (-1.0, 1.0):
            ex = cx + side * r * 0.185
            if emo in ("happy", "dance"):
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(ink, stroke_w * 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(QRectF(ex - r * 0.09, eye_y - r * 0.04, r * 0.18, r * 0.12), 20 * 16, 140 * 16)
            elif sleeping or eye_vis < 0.24:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(ink, stroke_w * 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(QRectF(ex - r * 0.09, eye_y - r * 0.03, r * 0.18, r * 0.10), 195 * 16, 150 * 16)
            else:
                # Crisp almond eye whites + dark iris
                ew, eh = r * 0.105, r * 0.078 * eye_vis
                p.setBrush(QBrush(QColor(246, 240, 232)))
                p.setPen(QPen(ink, stroke_w * 0.8))
                p.drawRoundedRect(QRectF(ex - ew, eye_y - eh, ew * 2.0, eh * 2.0), eh * 0.8, eh * 0.8)
                gx = ex + self._gaze[0] * r * 0.035
                gy = eye_y + self._gaze[1] * r * 0.02
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(ink))
                p.drawEllipse(QPointF(gx, gy), r * 0.058, r * 0.065 * eye_vis)
                # Chill upper eyelid line
                p.setPen(QPen(ink, stroke_w * 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                lid_drop = eh * (0.45 if emo == "sarcastic" else 0.15)
                p.drawLine(QPointF(ex - ew, eye_y - eh + lid_drop), QPointF(ex + ew, eye_y - eh + lid_drop))

        # Nose & warm smile / lip-sync
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(ink, stroke_w * 0.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(cx - r * 0.02, hy + r * 0.14, r * 0.06, r * 0.08), -70 * 16, 150 * 16)

        my = hy + r * 0.32
        if self.muted:
            p.setPen(QPen(_c(accent, 230), stroke_w * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx - r * 0.05, my - r * 0.03), QPointF(cx + r * 0.05, my + r * 0.03))
            p.drawLine(QPointF(cx + r * 0.05, my - r * 0.03), QPointF(cx - r * 0.05, my + r * 0.03))
        elif self._mouth > 0.06:
            mw = r * (0.11 + 0.07 * max(0.0, self._wide))
            mh = r * (0.04 + 0.11 * self._mouth)
            p.setBrush(QBrush(QColor(54, 24, 24)))
            p.setPen(QPen(ink, stroke_w * 0.85))
            p.drawRoundedRect(QRectF(cx - mw, my - mh * 0.5, mw * 2.0, mh), mh * 0.45, mh * 0.45)
        elif emo == "sarcastic":
            smirk = QPainterPath()
            smirk.moveTo(cx - r * 0.09, my + r * 0.01)
            smirk.quadTo(cx + r * 0.02, my + r * 0.02, cx + r * 0.11, my - r * 0.04)
            p.setPen(QPen(ink, stroke_w * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(smirk)
        elif emo in ("happy", "dance", "excited"):
            p.setBrush(QBrush(QColor(246, 242, 236)))
            p.setPen(QPen(ink, stroke_w * 0.85))
            p.drawChord(QRectF(cx - r * 0.12, my - r * 0.05, r * 0.24, r * 0.13), 180 * 16, 180 * 16)
        else:
            p.setPen(QPen(ink, stroke_w * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(cx - r * 0.11, my - r * 0.06, r * 0.22, r * 0.11), 200 * 16, 140 * 16)

        self._paint_emotion_accents(p, cx, hy, r, primary, amp, emo)

    # ── Style 4: Cosmic Holographic Liquid Blob (Spider-Verse + Image) ───────
    def _paint_minimal_boy(
        self, p: QPainter, cx: float, cy: float, r: float,
        primary: QColor, accent: QColor, bg: QColor,
    ) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        amp = self._glow
        emo = self._active_emotion()
        sleeping = emo == "sleepy"
        thinking = emo == "thinking"
        hy = cy - r * 0.10 + self._bob * r

        aura_r = r * (1.55 + 0.16 * amp)
        grad = QRadialGradient(cx, hy + r * 0.15, aura_r)
        grad.setColorAt(0.0, _c(primary, 36 + 52 * amp))
        grad.setColorAt(0.55, _c(primary, 14 + 26 * amp))
        grad.setColorAt(1.0, _c(primary, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(QPointF(cx, hy + r * 0.15), aura_r, aura_r)

        if not sleeping:
            ring_r = r * (1.06 + 0.09 * amp)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(primary, 55 + 115 * amp), 1.6))
            p.drawEllipse(QPointF(cx, hy + r * 0.12), ring_r, ring_r)

        ink = QColor(14, 18, 24)
        hair_col = QColor(18, 22, 30)
        skin = QColor(238, 244, 248)
        skin_shadow = QColor(206, 220, 232)
        rim = _c(primary, 185 + 65 * amp)
        stroke_w = max(2.0, r * 0.032)

        neck_y = hy + r * 0.56
        sh_y = hy + r * 0.86
        bot_y = hy + r * 1.24
        hoodie = QPainterPath()
        hoodie.moveTo(cx - r * 0.78, bot_y)
        hoodie.quadTo(cx - r * 0.76, sh_y, cx - r * 0.34, neck_y + r * 0.06)
        hoodie.lineTo(cx + r * 0.34, neck_y + r * 0.06)
        hoodie.quadTo(cx + r * 0.76, sh_y, cx + r * 0.78, bot_y)
        hoodie.closeSubpath()
        p.setBrush(QBrush(QColor(22, 28, 38)))
        p.setPen(QPen(rim, stroke_w * 0.9))
        p.drawPath(hoodie)

        p.setBrush(QBrush(skin_shadow))
        p.setPen(QPen(ink, stroke_w * 0.85))
        p.drawRoundedRect(QRectF(cx - r * 0.15, hy + r * 0.38, r * 0.30, r * 0.30), r * 0.08, r * 0.08)

        hp_rect = QRectF(cx - r * 0.34, neck_y + r * 0.02, r * 0.68, r * 0.36)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(ink, stroke_w * 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(hp_rect, 195 * 16, 150 * 16)
        p.setPen(QPen(rim, stroke_w * 0.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(hp_rect, 195 * 16, 150 * 16)
        for side in (-1.0, 1.0):
            cup_cx = cx + side * r * 0.30
            cup_cy = neck_y + r * 0.24
            p.setBrush(QBrush(ink))
            p.setPen(QPen(rim, stroke_w * 0.75))
            p.drawRoundedRect(QRectF(cup_cx - r * 0.10, cup_cy - r * 0.14, r * 0.20, r * 0.28), r * 0.08, r * 0.08)
            led_col = accent if self._speaking else primary
            p.setPen(QPen(_c(led_col, 160 + 95 * amp), stroke_w * 0.65))
            p.drawLine(QPointF(cup_cx, cup_cy - r * 0.07), QPointF(cup_cx, cup_cy + r * 0.07))

        for side in (-1.0, 1.0):
            p.setBrush(QBrush(skin))
            p.setPen(QPen(ink, stroke_w * 0.9))
            p.drawEllipse(QPointF(cx + side * r * 0.45, hy + r * 0.07), r * 0.085, r * 0.125)

        head = QPainterPath()
        head.moveTo(cx - r * 0.44, hy - r * 0.06)
        head.quadTo(cx - r * 0.45, hy - r * 0.56, cx, hy - r * 0.56)
        head.quadTo(cx + r * 0.45, hy - r * 0.56, cx + r * 0.44, hy - r * 0.06)
        head.quadTo(cx + r * 0.42, hy + r * 0.46, cx, hy + r * 0.52)
        head.quadTo(cx - r * 0.42, hy + r * 0.46, cx - r * 0.44, hy - r * 0.06)
        head.closeSubpath()
        p.setBrush(QBrush(skin))
        p.setPen(QPen(ink, stroke_w))
        p.drawPath(head)

        hair = QPainterPath()
        hair.moveTo(cx - r * 0.46, hy - r * 0.04)
        hair.lineTo(cx - r * 0.54, hy - r * 0.24)
        hair.lineTo(cx - r * 0.45, hy - r * 0.34)
        hair.lineTo(cx - r * 0.52, hy - r * 0.50)
        hair.lineTo(cx - r * 0.30, hy - r * 0.54)
        hair.lineTo(cx - r * 0.22, hy - r * 0.72)
        hair.lineTo(cx - r * 0.02, hy - r * 0.62)
        hair.lineTo(cx + r * 0.14, hy - r * 0.74)
        hair.lineTo(cx + r * 0.28, hy - r * 0.58)
        hair.lineTo(cx + r * 0.50, hy - r * 0.54)
        hair.lineTo(cx + r * 0.44, hy - r * 0.35)
        hair.lineTo(cx + r * 0.54, hy - r * 0.24)
        hair.lineTo(cx + r * 0.45, hy - r * 0.04)
        hair.quadTo(cx + r * 0.32, hy - r * 0.24, cx + r * 0.18, hy - r * 0.14)
        hair.quadTo(cx + r * 0.08, hy - r * 0.28, cx, hy - r * 0.12)
        hair.quadTo(cx - r * 0.12, hy - r * 0.28, cx - r * 0.24, hy - r * 0.14)
        hair.quadTo(cx - r * 0.36, hy - r * 0.24, cx - r * 0.46, hy - r * 0.04)
        hair.closeSubpath()
        p.setBrush(QBrush(hair_col))
        p.setPen(QPen(rim, stroke_w * 0.7))
        p.drawPath(hair)

        p.setPen(QPen(QColor(230, 245, 255, 190), stroke_w * 0.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(cx - r * 0.26, hy - r * 0.50, r * 0.18, r * 0.10), 20 * 16, 120 * 16)
        p.drawArc(QRectF(cx + r * 0.08, hy - r * 0.50, r * 0.18, r * 0.10), 40 * 16, 120 * 16)

        brow_l = -r * 0.03 if thinking else (r * 0.015 if emo == "sarcastic" else 0.0)
        brow_r = -r * 0.06 if (thinking or emo == "sarcastic") else (-r * 0.02 if self._speaking else 0.0)
        p.setPen(QPen(ink, stroke_w * 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - r * 0.28, hy - r * 0.08 + brow_l), QPointF(cx - r * 0.10, hy - r * 0.09 + brow_l))
        p.drawLine(QPointF(cx + r * 0.10, hy - r * 0.09 + brow_r), QPointF(cx + r * 0.28, hy - r * 0.07 + brow_r))

        eye_y = hy + r * 0.05
        eye_vis = max(0.05, 1.0 - self._blink)
        for side in (-1.0, 1.0):
            ex = cx + side * r * 0.185
            if emo in ("happy", "dance"):
                # Joyful ^ ^ crescent eyes
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(ink, stroke_w * 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(QRectF(ex - r * 0.085, eye_y - r * 0.04, r * 0.17, r * 0.12), 20 * 16, 140 * 16)
            elif sleeping or eye_vis < 0.22:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(ink, stroke_w * 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(QRectF(ex - r * 0.09, eye_y - r * 0.04, r * 0.18, r * 0.10), 195 * 16, 150 * 16)
            else:
                gx = ex + self._gaze[0] * r * 0.035
                gy = eye_y + self._gaze[1] * r * 0.025
                er = r * (0.085 if emo == "excited" else 0.075)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(ink))
                p.drawEllipse(QPointF(gx, gy), er, er * 1.12 * eye_vis)
                p.setBrush(QBrush(QColor(255, 255, 255)))
                p.drawEllipse(QPointF(gx - er * 0.30, gy - er * 0.32 * eye_vis), er * 0.28, er * 0.28 * eye_vis)
                if emo == "sarcastic":
                    # Half-lid flat cut
                    p.setBrush(QBrush(skin))
                    p.drawRect(QRectF(ex - er * 1.2, eye_y - er * 1.3, er * 2.4, er * 0.85))

        p.setBrush(QBrush(QColor(180, 240, 255, 18)))
        p.setPen(QPen(ink, stroke_w * 0.88))
        lens_r = r * 0.145
        p.drawEllipse(QPointF(cx - r * 0.19, eye_y), lens_r, lens_r * 0.94)
        p.drawEllipse(QPointF(cx + r * 0.19, eye_y), lens_r, lens_r * 0.94)
        p.drawLine(QPointF(cx - r * 0.045, eye_y - r * 0.01), QPointF(cx + r * 0.045, eye_y - r * 0.01))
        p.drawLine(QPointF(cx - r * 0.335, eye_y - r * 0.02), QPointF(cx - r * 0.43, eye_y - r * 0.03))
        p.drawLine(QPointF(cx + r * 0.335, eye_y - r * 0.02), QPointF(cx + r * 0.43, eye_y - r * 0.03))

        p.setPen(QPen(ink, stroke_w * 0.78, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, hy + r * 0.17), QPointF(cx - r * 0.02, hy + r * 0.23))
        my = hy + r * 0.34
        if self.muted:
            p.setPen(QPen(_c(accent, 230), stroke_w * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx - r * 0.05, my - r * 0.03), QPointF(cx + r * 0.05, my + r * 0.03))
            p.drawLine(QPointF(cx + r * 0.05, my - r * 0.03), QPointF(cx - r * 0.05, my + r * 0.03))
        elif self._mouth > 0.06:
            mw = r * (0.11 + 0.07 * max(0.0, self._wide))
            mh = r * (0.04 + 0.11 * self._mouth)
            p.setBrush(QBrush(QColor(42, 22, 30)))
            p.setPen(QPen(ink, stroke_w * 0.85))
            p.drawRoundedRect(QRectF(cx - mw, my - mh * 0.5, mw * 2.0, mh), mh * 0.45, mh * 0.45)
        elif emo == "sarcastic":
            # Dry crooked smirk
            smirk = QPainterPath()
            smirk.moveTo(cx - r * 0.09, my + r * 0.01)
            smirk.quadTo(cx + r * 0.02, my + r * 0.02, cx + r * 0.11, my - r * 0.04)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(ink, stroke_w * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(smirk)
        elif emo in ("happy", "dance", "excited"):
            p.setBrush(QBrush(QColor(245, 250, 255)))
            p.setPen(QPen(ink, stroke_w * 0.85))
            p.drawChord(QRectF(cx - r * 0.12, my - r * 0.05, r * 0.24, r * 0.13), 180 * 16, 180 * 16)
        elif thinking:
            p.setPen(QPen(ink, stroke_w * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx - r * 0.07, my + r * 0.01), QPointF(cx + r * 0.07, my - r * 0.015))
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(ink, stroke_w * 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(cx - r * 0.10, my - r * 0.06, r * 0.20, r * 0.10), 200 * 16, 140 * 16)

        self._paint_emotion_accents(p, cx, hy, r, primary, amp, emo)

    # ── Style 4: Cosmic Holographic Liquid Blob (Spider-Verse + Image) ───────
    def _paint_cute_robot(
        self, p: QPainter, cx: float, cy: float, r: float,
        primary: QColor, accent: QColor, bg: QColor,
    ) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        amp = self._glow
        emo = self._active_emotion()
        sleeping = emo == "sleepy"
        thinking = emo == "thinking"
        dancing = emo in ("dance", "happy", "excited")
        hy = cy - r * 0.14 + self._bob * r * 1.4

        aura_r = r * (1.50 + 0.16 * amp)
        grad = QRadialGradient(cx, hy + r * 0.18, aura_r)
        grad.setColorAt(0.0, _c(primary, 40 + 54 * amp))
        grad.setColorAt(0.65, _c(primary, 12 + 22 * amp))
        grad.setColorAt(1.0, _c(primary, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(QPointF(cx, hy + r * 0.18), aura_r, aura_r)

        # Floating ground shadow
        p.setBrush(QBrush(_c(primary, 32 + 20 * amp)))
        p.drawEllipse(QPointF(cx, hy + r * 1.18), r * 0.42, r * 0.08)

        shell_hi = QColor(142, 178, 198)
        shell_lo = QColor(72, 102, 122)
        shell_rim = QColor(50, 74, 90)
        glow_cyan = QColor(145, 242, 255) if emo != "caring" else QColor(255, 165, 200)

        # Smooth rounded paddle arms (like Image 5)
        arm_spd = 8.5 if dancing else (4.5 if self._speaking else 1.6)
        arm_amp = r * (0.20 if dancing else (0.09 if self._speaking else 0.03))
        for side in (-1.0, 1.0):
            ax = cx + side * r * 0.42
            ay = hy + r * 0.68 + math.sin(self._t * arm_spd + (0.0 if side > 0 else math.pi)) * arm_amp
            p.save()
            p.translate(ax, ay)
            p.rotate(side * (-26.0 if (dancing or self._speaking) else 12.0))
            ag = QLinearGradient(-r * 0.10, -r * 0.18, r * 0.10, r * 0.18)
            ag.setColorAt(0.0, shell_hi)
            ag.setColorAt(1.0, shell_lo)
            p.setBrush(QBrush(ag))
            p.setPen(QPen(shell_rim, 1.3))
            p.drawEllipse(QPointF(0.0, 0.0), r * 0.11, r * 0.22)
            p.restore()

        # Smooth teardrop floating torso
        torso = QPainterPath()
        torso.moveTo(cx - r * 0.34, hy + r * 0.42)
        torso.quadTo(cx, hy + r * 0.36, cx + r * 0.34, hy + r * 0.42)
        torso.quadTo(cx + r * 0.36, hy + r * 0.98, cx, hy + r * 1.04)
        torso.quadTo(cx - r * 0.36, hy + r * 0.98, cx - r * 0.34, hy + r * 0.42)
        torso.closeSubpath()
        tg = QLinearGradient(cx - r * 0.34, hy + r * 0.40, cx + r * 0.34, hy + r * 1.02)
        tg.setColorAt(0.0, shell_hi)
        tg.setColorAt(1.0, shell_lo)
        p.setBrush(QBrush(tg))
        p.setPen(QPen(shell_rim, 1.5))
        p.drawPath(torso)

        # Center antenna (Image 5)
        ant_base_y = hy - r * 0.56
        ant_top_y = hy - r * 0.86
        p.setBrush(QBrush(shell_lo))
        p.setPen(QPen(shell_rim, 1.2))
        p.drawRoundedRect(QRectF(cx - r * 0.13, ant_base_y - r * 0.04, r * 0.26, r * 0.08), 4.0, 4.0)
        p.setPen(QPen(shell_hi, max(3.0, r * 0.05)))
        p.drawLine(QPointF(cx, ant_base_y - r * 0.04), QPointF(cx, ant_top_y))
        p.setBrush(QBrush(glow_cyan if (self._speaking or dancing) else shell_hi))
        p.setPen(QPen(shell_rim, 1.2))
        p.drawEllipse(QPointF(cx, ant_top_y), r * 0.085, r * 0.085)

        # Smooth dome head
        head_rect = QRectF(cx - r * 0.62, hy - r * 0.56, r * 1.24, r * 0.94)
        hg = QLinearGradient(head_rect.left(), head_rect.top(), head_rect.right(), head_rect.bottom())
        hg.setColorAt(0.0, shell_hi)
        hg.setColorAt(1.0, shell_lo)
        p.setBrush(QBrush(hg))
        p.setPen(QPen(shell_rim, 1.6))
        p.drawRoundedRect(head_rect, r * 0.44, r * 0.44)

        # Wide glossy dark visor
        visor = QRectF(cx - r * 0.46, hy - r * 0.34, r * 0.92, r * 0.58)
        vg = QLinearGradient(visor.left(), visor.top(), visor.right(), visor.bottom())
        vg.setColorAt(0.0, QColor(12, 18, 28))
        vg.setColorAt(1.0, QColor(5, 8, 14))
        p.setBrush(QBrush(vg))
        p.setPen(QPen(QColor(180, 225, 245, 95), 1.4))
        p.drawRoundedRect(visor, r * 0.22, r * 0.22)

        # Expressive glowing cyan visor eyes (crescent D / happy / glowing dots)
        eye_y = hy - r * 0.10
        eye_vis = max(0.10, 1.0 - self._blink)
        for side in (-1.0, 1.0):
            ex = cx + side * r * 0.19 + self._gaze[0] * r * 0.04
            ey = eye_y + self._gaze[1] * r * 0.03
            if sleeping or eye_vis < 0.24:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_c(glow_cyan, 210), max(2.6, r * 0.038), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(QRectF(ex - r * 0.10, ey - r * 0.04, r * 0.20, r * 0.12), 195 * 16, 150 * 16)
            elif emo == "sarcastic" and side > 0:
                p.setPen(QPen(_c(glow_cyan, 235), max(3.0, r * 0.045), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(ex - r * 0.10, ey), QPointF(ex + r * 0.10, ey))
            else:
                # Glowing friendly dome eyes (like Image 5!)
                ew, eh = r * 0.125, r * 0.115 * eye_vis
                bloom = QRadialGradient(ex, ey, ew * 1.7)
                bloom.setColorAt(0.0, _c(glow_cyan, 160 + 80 * amp))
                bloom.setColorAt(1.0, _c(glow_cyan, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(bloom))
                p.drawEllipse(QPointF(ex, ey), ew * 1.5, eh * 1.5)
                p.setBrush(QBrush(glow_cyan))
                p.drawChord(QRectF(ex - ew, ey - eh, ew * 2.0, eh * 2.0), 0, 180 * 16)

        # Glowing smile / speech mouth on visor
        my = hy + r * 0.06
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow_cyan))
        if self._speaking and self._mouth > 0.08:
            mw = r * (0.11 + 0.05 * max(0.0, self._wide))
            mh = r * (0.05 + 0.09 * self._mouth)
            p.drawRoundedRect(QRectF(cx - mw, my - mh * 0.3, mw * 2.0, mh), mh * 0.45, mh * 0.45)
        elif not sleeping:
            p.drawChord(QRectF(cx - r * 0.11, my - r * 0.04, r * 0.22, r * 0.14), 180 * 16, 180 * 16)

        self._paint_emotion_accents(p, cx, hy, r, primary, amp, emo)

    # ── Style 4: Cosmic Holographic Liquid Blob (Spider-Verse + Image) ───────

    def _paint_holo_blob(
        self, p: QPainter, cx: float, cy: float, r: float,
        primary: QColor, accent: QColor, bg: QColor,
    ) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        amp = self._glow
        emo = self._active_emotion()
        sleeping = emo == "sleepy"
        thinking = emo == "thinking"
        dancing = emo in ("dance", "happy", "excited")

        # Animate on "twos" (~12 Hz stepped Spider-Verse cadence)
        st = math.floor(self._t * 12.0) / 12.0
        hy = cy - r * 0.08 + self._bob * r * 1.2

        cyan = QColor(0, 240, 255)
        magenta = QColor(255, 30, 110)
        core_w = QColor(228, 252, 255)

        # Holographic emitter pedestal glow at bottom
        base_y = hy + r * 1.12
        for rw, alpha in ((0.56, 70), (0.34, 150)):
            p.setPen(QPen(_c(cyan, alpha + 50 * amp), 1.6))
            p.setBrush(QBrush(_c(cyan, alpha * 0.35)))
            p.drawEllipse(QPointF(cx, base_y), r * rw, r * rw * 0.22)

        # Build organic liquid-blob contour
        n_pts = 36
        pts: list[QPointF] = []
        wobble_amp = 0.085 + 0.055 * amp + (0.04 if dancing else 0.0)
        for i in range(n_pts):
            ang = (2.0 * math.pi * i) / n_pts
            rad = r * (
                0.78
                + wobble_amp * math.sin(3.0 * ang + st * 2.6)
                + (wobble_amp * 0.65) * math.cos(5.0 * ang - st * 1.9)
            )
            # Slightly narrower chin & wider cheeks like the reference image
            rx = rad * (1.02 + 0.06 * math.sin(ang))
            ry = rad * 1.04
            pts.append(QPointF(cx + math.cos(ang) * rx, hy + math.sin(ang) * ry))

        def _blob_path(dx: float = 0.0, dy: float = 0.0) -> QPainterPath:
            path = QPainterPath()
            shifted = [QPointF(pt.x() + dx, pt.y() + dy) for pt in pts]
            mid0 = QPointF((shifted[-1].x() + shifted[0].x()) * 0.5, (shifted[-1].y() + shifted[0].y()) * 0.5)
            path.moveTo(mid0)
            for idx in range(n_pts):
                nxt = shifted[(idx + 1) % n_pts]
                mid = QPointF((shifted[idx].x() + nxt.x()) * 0.5, (shifted[idx].y() + nxt.y()) * 0.5)
                path.quadTo(shifted[idx], mid)
            path.closeSubpath()
            return path

        blob = _blob_path()

        # Chromatic aberration (RGB split) offset rims — Spider-Verse touch
        split = 2.6 + 3.0 * amp
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_c(magenta, 155 + 80 * amp), 2.4))
        p.drawPath(_blob_path(-split, 0.8))
        p.setPen(QPen(_c(cyan, 165 + 80 * amp), 2.4))
        p.drawPath(_blob_path(split, -0.8))

        # Translucent obsidian-blue body + Ben-Day halftone dot texture inside blob
        bgrad = QRadialGradient(cx - r * 0.18, hy - r * 0.22, r * 1.05)
        bgrad.setColorAt(0.0, QColor(28, 44, 72, 215))
        bgrad.setColorAt(0.7, QColor(12, 18, 34, 235))
        bgrad.setColorAt(1.0, QColor(6, 8, 16, 245))
        p.setBrush(QBrush(bgrad))
        p.setPen(QPen(_c(core_w, 220), 2.2))
        p.drawPath(blob)

        # Clip Ben-Day halftone dots inside the blob
        p.save()
        p.setClipPath(blob)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_c(cyan, 36 + 24 * amp)))
        step = max(7.0, r * 0.085)
        y_cur = hy - r * 0.95
        row_i = 0
        while y_cur <= hy + r * 0.95:
            x_cur = cx - r * 0.95 + (step * 0.5 if (row_i % 2) else 0.0)
            while x_cur <= cx + r * 0.95:
                dist = math.hypot(x_cur - cx, y_cur - hy)
                if dist > r * 0.42:
                    dot_r = min(2.3, max(0.8, (dist / r) * 1.9))
                    p.drawEllipse(QPointF(x_cur, y_cur), dot_r, dot_r)
                x_cur += step
            y_cur += step * 0.86
            row_i += 1
        p.restore()

        # Orbiting liquid droplets
        p.setPen(QPen(_c(cyan, 190), 1.3))
        p.setBrush(QBrush(_c(magenta, 90)))
        for di, (ang0, dist_f, dr_f) in enumerate(((0.5, 0.96, 0.08), (2.4, 0.98, 0.065), (4.1, 0.94, 0.075), (5.5, 1.02, 0.055))):
            a = ang0 + st * (0.45 if di % 2 == 0 else -0.35)
            dx = cx + math.cos(a) * r * dist_f
            dy = hy + math.sin(a) * r * dist_f
            p.drawEllipse(QPointF(dx, dy), r * dr_f, r * dr_f * 1.35)

        # Glowing expressive brows (like reference image)
        b_l = -r * 0.04 if thinking else (r * 0.02 if emo == "sarcastic" else 0.0)
        b_r = -r * 0.07 if (thinking or emo == "sarcastic") else 0.0
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_c(core_w, 235), max(2.6, r * 0.036), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(cx - r * 0.34, hy - r * 0.25 + b_l, r * 0.24, r * 0.12), 20 * 16, 140 * 16)
        p.drawArc(QRectF(cx + r * 0.10, hy - r * 0.27 + b_r, r * 0.24, r * 0.12), 20 * 16, 140 * 16)

        # Glowing expressive eyes
        eye_y = hy - r * 0.04
        eye_vis = max(0.08, 1.0 - self._blink)
        for side in (-1.0, 1.0):
            ex = cx + side * r * 0.20 + self._gaze[0] * r * 0.04
            if emo in ("happy", "dance"):
                p.setPen(QPen(_c(core_w, 245), max(3.0, r * 0.042), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(QRectF(ex - r * 0.11, eye_y - r * 0.05, r * 0.22, r * 0.14), 20 * 16, 140 * 16)
            elif sleeping or eye_vis < 0.24:
                p.setPen(QPen(_c(cyan, 210), max(2.4, r * 0.034), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(QRectF(ex - r * 0.10, eye_y - r * 0.04, r * 0.20, r * 0.12), 195 * 16, 150 * 16)
            else:
                ew, eh = r * 0.12, r * 0.095 * eye_vis
                p.setBrush(QBrush(_c(core_w, 235)))
                p.setPen(QPen(_c(cyan, 240), 1.8))
                p.drawRoundedRect(QRectF(ex - ew, eye_y - eh, ew * 2.0, eh * 2.0), eh * 0.7, eh * 0.7)
                # Glowing pupil
                px_off = self._gaze[0] * r * 0.03
                p.setBrush(QBrush(QColor(18, 32, 60)))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(ex + px_off, eye_y), r * 0.055, r * 0.065 * eye_vis)

        # Glowing cheeky / expressive mouth
        my = hy + r * 0.24
        if self.muted:
            p.setPen(QPen(_c(magenta, 240), max(2.8, r * 0.036), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx - r * 0.06, my - r * 0.04), QPointF(cx + r * 0.06, my + r * 0.04))
            p.drawLine(QPointF(cx + r * 0.06, my - r * 0.04), QPointF(cx - r * 0.06, my + r * 0.04))
        elif self._mouth > 0.06:
            mw = r * (0.16 + 0.06 * max(0.0, self._wide))
            mh = r * (0.06 + 0.13 * self._mouth)
            p.setBrush(QBrush(_c(cyan, 110)))
            p.setPen(QPen(_c(core_w, 240), 2.2))
            p.drawRoundedRect(QRectF(cx - mw, my - mh * 0.45, mw * 2.0, mh), mh * 0.48, mh * 0.48)
        elif emo == "sarcastic":
            smirk = QPainterPath()
            smirk.moveTo(cx - r * 0.12, my + r * 0.02)
            smirk.quadTo(cx + r * 0.04, my + r * 0.03, cx + r * 0.15, my - r * 0.05)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(core_w, 240), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(smirk)
        else:
            p.setBrush(QBrush(_c(cyan, 90)))
            p.setPen(QPen(_c(core_w, 240), 2.2))
            p.drawChord(QRectF(cx - r * 0.18, my - r * 0.06, r * 0.36, r * 0.18), 180 * 16, 180 * 16)

        self._paint_emotion_accents(p, cx, hy, r, primary, amp, emo)

    # ── Shared Emotion Accents (♪ for dance/happy, ♥ for caring, zZz, ✦) ────

    def _paint_emotion_accents(
        self, p: QPainter, cx: float, hy: float, r: float,
        primary: QColor, amp: float, emo: str,
    ) -> None:
        if emo == "sleepy":
            p.setFont(QFont("Segoe UI", max(9, int(r * 0.13)), QFont.Weight.Bold))
            for idx, (ox, oy, ch) in enumerate(((0.48, -0.45, "z"), (0.60, -0.60, "Z"))):
                pulse = 0.5 + 0.5 * math.sin(self._t * 1.8 + idx)
                p.setPen(_c(primary, 90 + 130 * pulse))
                p.drawText(QPointF(cx + r * ox, hy + r * oy), ch)
        elif emo in ("dance", "happy"):
            p.setFont(QFont("Segoe UI", max(10, int(r * 0.14)), QFont.Weight.Bold))
            for idx, (ox, oy, ch) in enumerate(((-0.72, -0.35, "♪"), (0.70, -0.44, "♫"), (0.66, 0.22, "✦"))):
                dy = math.sin(self._t * 5.0 + idx * 1.7) * r * 0.05
                p.setPen(_c(primary, 195 + 55 * amp))
                p.drawText(QPointF(cx + r * ox, hy + r * oy + dy), ch)
        elif emo == "caring":
            p.setFont(QFont("Segoe UI", max(10, int(r * 0.14)), QFont.Weight.Bold))
            pulse = 0.6 + 0.4 * math.sin(self._t * 3.0)
            p.setPen(_c(QColor(255, 115, 155), 180 + 70 * pulse))
            p.drawText(QPointF(cx + r * 0.64, hy - r * 0.36), "♥")
        else:
            sparkles = ((-0.68, -0.18, 0.09), (0.68, -0.34, 0.10), (0.62, 0.30, 0.065))
            for idx, (sx, sy, sr) in enumerate(sparkles):
                tw = 0.55 + 0.45 * math.sin(self._t * (3.2 if emo == "thinking" else 1.8) + idx * 2.1)
                scx, scy = cx + r * sx, hy + r * sy
                ss = r * sr * (0.85 + 0.35 * amp)
                star = QPolygonF([
                    QPointF(scx, scy - ss), QPointF(scx + ss * 0.28, scy - ss * 0.28),
                    QPointF(scx + ss, scy), QPointF(scx + ss * 0.28, scy + ss * 0.28),
                    QPointF(scx, scy + ss), QPointF(scx - ss * 0.28, scy + ss * 0.28),
                    QPointF(scx - ss, scy), QPointF(scx - ss * 0.28, scy - ss * 0.28),
                ])
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_c(primary, 130 + 120 * tw)))
                p.drawPolygon(star)

HerbaSproutAvatar = StylizedBuddyAvatar

