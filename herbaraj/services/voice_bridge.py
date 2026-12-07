"""Thread-safe bridge allowing main.py's JarvisLive voice session to drive HerbaWorkspaceWindow."""
from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace
from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal


class HerbaLiveBridge(QObject):
    """Implements the JarvisUI interface using Qt signals for HerbaWorkspaceWindow."""

    state_changed = pyqtSignal(str)
    log_received = pyqtSignal(str)
    audio_level_changed = pyqtSignal(float)
    content_received = pyqtSignal(str, str)
    confirm_requested = pyqtSignal(str, str)
    confirm_hidden = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._muted = False
        self._current_file: Optional[str] = None
        self._win = SimpleNamespace(_ready=True)
        self._assistant_name = "Herba"

        # Callbacks assigned by JarvisLive
        self.on_push_to_talk = None
        self.ptt_hold = None
        self.on_text_command = None
        self.on_remote_clicked = None
        self.on_interrupt = None
        self.on_voice_change = None
        self.on_audio_device_change = None
        self.on_restart_session = None
        self.get_plugins = None
        self.get_plugin_settings = None
        self.request_say = None
        self.tool_catalog = None
        self.run_tool = None
        self.wake_is_ready = None
        self.wake_get_state = None
        self.on_wake_toggle = None
        self.on_wake_manual = None
        self.on_wake_install = None

        self._jarvis = None
        self._thread: Optional[threading.Thread] = None
        self._running = False

    # ── Properties expected by JarvisLive ────────────────────────────────────
    @property
    def muted(self) -> bool:
        return self._muted

    @muted.setter
    def muted(self, v: bool) -> None:
        self._muted = bool(v)

    @property
    def current_file(self) -> Optional[str]:
        return self._current_file

    @current_file.setter
    def current_file(self, path: Optional[str]) -> None:
        self._current_file = path

    @property
    def assistant_name(self) -> str:
        return self._assistant_name

    # ── Thread-safe UI methods called by JarvisLive & actions ────────────────
    def set_state(self, state: str) -> None:
        self.state_changed.emit(str(state or "IDLE"))

    def write_log(self, text: str) -> None:
        cleaned = str(text or "").replace("INBA:", "Herba:").replace("INBA (care):", "Herba (care):")
        self.log_received.emit(cleaned)

    def clear_log(self) -> None:
        pass

    def set_audio_level(self, level: float) -> None:
        try:
            self.audio_level_changed.emit(float(level))
        except Exception:
            pass

    def push_visemes(self, frames, hop: float, at: float) -> None:
        pass

    def glance(self, dx: float, dy: float, hold: float = 1.1) -> None:
        pass

    def show_content(self, title: str, text: str) -> None:
        self.content_received.emit(str(title), str(text))

    def show_confirm(self, title: str, detail: str) -> None:
        self.confirm_requested.emit(str(title), str(detail))

    def hide_confirm(self) -> None:
        self.confirm_hidden.emit()

    def show_info_card(self, card_type: str, payload: dict) -> None:
        title = str((payload or {}).get("title", card_type))
        body = str((payload or {}).get("body", payload))
        self.content_received.emit(title, body)

    def set_night_mode(self, enabled: bool) -> None:
        pass

    def set_avatar_style(self, style: str) -> None:
        pass

    def set_avatar_emotion(self, emotion: str, duration: float = 5.0) -> None:
        pass

    def show_code_job(self, job: dict) -> None:
        pass

    def show_quiz(self, topic: str, questions, grade=None) -> None:
        pass

    def hide_quiz(self) -> None:
        pass

    def show_review(self, title: str, summary: str, findings, unclear=None) -> None:
        self.content_received.emit(str(title), str(summary))

    def prompt_reconfig(self) -> None:
        self.log_received.emit("SYS: Gemini API key needs attention in Settings.")

    def show_camera_frame(self, img_bytes: bytes) -> None:
        pass

    def show_video(self, source: str, title: str = "", muted: bool = True, audio_source: str = "") -> None:
        pass

    def show_image(self, path: str, title: str = "") -> None:
        pass

    def stop_video(self) -> None:
        pass

    def set_video_muted(self, muted: bool) -> None:
        pass

    def video_is_playing(self) -> bool:
        return False

    def seek_video(self, seconds: float, relative: bool = True) -> None:
        pass

    def pause_video(self, paused: bool = True) -> None:
        pass

    def video_state(self) -> dict:
        return {}

    def start_camera_stream(self) -> None:
        pass

    def stop_camera_stream(self) -> None:
        pass

    def notify_phone_connected(self) -> None:
        pass

    def wait_for_api_key(self) -> None:
        return

    def start_speaking(self) -> None:
        self.set_state("SPEAKING")

    def stop_speaking(self) -> None:
        if not self._muted:
            self.set_state("LISTENING")

    # ── Live Session Lifecycle ───────────────────────────────────────────────
    @property
    def is_running(self) -> bool:
        return self._running

    def start_live_voice(self) -> None:
        """Start the Gemini Live voice session on a background thread."""
        if self._running:
            return
        self._running = True
        self.set_state("THINKING")
        self.log_received.emit("SYS: Starting Herba Live voice session...")

        def _runner():
            try:
                import main as _main_mod
                jarvis = _main_mod.JarvisLive(self)
                self._jarvis = jarvis
                asyncio.run(jarvis.run())
            except Exception as exc:
                self.set_state("ERROR")
                self.log_received.emit(f"SYS: Voice session stopped ({exc}). Text mode remains active.")
            finally:
                self._running = False
                self.set_state("IDLE")

        self._thread = threading.Thread(target=_runner, daemon=True, name="herba-live-voice")
        self._thread.start()

    def stop_live_voice(self) -> None:
        """Stop the live voice session cleanly."""
        self._running = False
        if self._jarvis is not None:
            try:
                self._jarvis.finish()
            except Exception:
                pass
            self._jarvis = None
        self.set_state("IDLE")

    def interrupt(self) -> None:
        """Stop assistant mid-speech immediately (mirrors INBA interrupt)."""
        if self.on_interrupt:
            try:
                self.on_interrupt()
            except Exception:
                pass
        elif self._running:
            self.log_received.emit("SYS: Interrupted — listening...")
        self.set_state("LISTENING" if self._running and not self._muted else ("MUTED" if self._muted else "IDLE"))

    def set_muted(self, muted: bool) -> bool:
        """Mute or unmute microphone input during voice session."""
        self._muted = bool(muted)
        if self._muted:
            self.set_state("MUTED")
            self.log_received.emit("SYS: Microphone muted.")
        else:
            self.set_state("LISTENING" if self._running else "IDLE")
            self.log_received.emit("SYS: Microphone active.")
        return self._muted

    def toggle_mute(self) -> bool:
        return self.set_muted(not self._muted)

    def send_text_to_live(self, text: str) -> bool:
        """If Live session is active, send text into it; return True if handled."""
        if self._running and self.on_text_command:
            try:
                self.on_text_command(text)
                return True
            except Exception:
                return False
        return False
