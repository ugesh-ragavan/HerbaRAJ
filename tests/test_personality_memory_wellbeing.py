"""Comprehensive unit tests for INBA v5.2 personality, 3-layer memory,
wellbeing reminders, midnight reset, and user memory commands.
"""
from __future__ import annotations

import datetime
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from core.care_reminders import CareReminderEngine
from core.fast_router import try_fast_route
from core.personality import build_personality_prompt
from memory import identity_memory, memory_manager
from memory.session_memory import (
    MANUAL_RESTART_MESSAGE,
    MIDNIGHT_RESET_MESSAGE,
    SessionManager,
)


class TestSessionAndMemoryLayers(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.sessions_dir = self.root / "sessions"
        self.user_mem_path = self.root / "long_term.json"
        self.id_mem_path = self.root / "inba_identity.json"
        self._mem_patch = mock.patch.object(memory_manager, "MEMORY_PATH", self.user_mem_path)
        self._id_patch = mock.patch.object(identity_memory, "IDENTITY_PATH", self.id_mem_path)
        self._mem_patch.start()
        self._id_patch.start()

    def tearDown(self) -> None:
        self._mem_patch.stop()
        self._id_patch.stop()
        self._tmp.cleanup()

    def test_01_create_new_session(self) -> None:
        dt = datetime.datetime(2026, 12, 7, 10, 0, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=dt)
        sess = mgr.current_session()
        self.assertTrue(sess["session_id"])
        self.assertEqual(sess["local_date"], "2026-12-07")
        self.assertEqual(sess["status"], "active")
        self.assertEqual(sess["messages"], [])

    def test_02_add_messages_to_session_memory(self) -> None:
        dt = datetime.datetime(2026, 12, 7, 10, 0, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=dt)
        mgr.add_message("user", "Hello INBA", now_dt=dt)
        mgr.add_message("assistant", "Hello, ready when you are.", now_dt=dt)
        msgs = mgr.current_session()["messages"]
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[0]["role"], "user")
        self.assertEqual(msgs[1]["role"], "assistant")

    def test_03_manual_restart_session(self) -> None:
        dt = datetime.datetime(2026, 12, 7, 10, 0, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=dt)
        old_id = mgr.session_id()
        mgr.add_message("user", "Temporary chat message", now_dt=dt)
        res = mgr.restart_session(reason="manual", now_dt=dt)
        self.assertTrue(res.reset)
        self.assertEqual(res.old_session_id, old_id)
        self.assertNotEqual(res.new_session_id, old_id)
        self.assertEqual(res.message, MANUAL_RESTART_MESSAGE)
        self.assertEqual(mgr.current_session()["messages"], [])
        self.assertEqual(len(mgr.list_archives()), 1)

    def test_04_automatic_midnight_reset(self) -> None:
        day1 = datetime.datetime(2026, 12, 7, 23, 59, 0).astimezone()
        day2 = datetime.datetime(2026, 12, 8, 0, 1, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=day1)
        old_id = mgr.session_id()
        mgr.add_message("user", "Late night chat", now_dt=day1)

        res = mgr.check_midnight_reset(now_dt=day2)
        self.assertTrue(res.reset)
        self.assertEqual(res.reason, "midnight")
        self.assertEqual(res.old_session_id, old_id)
        self.assertNotEqual(res.new_session_id, old_id)
        self.assertEqual(res.message, MIDNIGHT_RESET_MESSAGE)
        self.assertEqual(mgr.current_session()["local_date"], "2026-12-08")
        self.assertEqual(mgr.current_session()["messages"], [])

    def test_05_reopen_app_after_date_change(self) -> None:
        day1 = datetime.datetime(2026, 12, 7, 22, 0, 0).astimezone()
        mgr1 = SessionManager(self.sessions_dir, now_dt=day1)
        old_id = mgr1.session_id()
        mgr1.add_message("user", "Yesterday context", now_dt=day1)

        day2 = datetime.datetime(2026, 12, 8, 9, 0, 0).astimezone()
        mgr2 = SessionManager(self.sessions_dir, now_dt=day2)
        res = mgr2.check_midnight_reset(now_dt=day2)
        self.assertTrue(res.reset)
        self.assertEqual(res.old_session_id, old_id)
        self.assertEqual(mgr2.current_session()["local_date"], "2026-12-08")
        self.assertEqual(mgr2.current_session()["messages"], [])

    def test_06_preserve_user_memory_after_session_reset(self) -> None:
        memory_manager.remember("reply_style", "concise", category="preferences")
        dt = datetime.datetime(2026, 12, 7, 10, 0, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=dt)
        mgr.add_message("user", "Session only", now_dt=dt)
        mgr.restart_session(reason="manual", now_dt=dt)

        mem = memory_manager.load_memory()
        self.assertEqual(mem["preferences"]["reply_style"]["value"], "concise")

    def test_07_preserve_identity_memory_after_session_reset(self) -> None:
        identity_memory.save_identity({"name": "INBA", "role": "Companion"})
        dt = datetime.datetime(2026, 12, 7, 10, 0, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=dt)
        mgr.restart_session(reason="midnight", now_dt=dt + datetime.timedelta(days=1))
        memory_manager.clear_user_memory()

        ident = identity_memory.load_identity()
        self.assertEqual(ident["name"], "INBA")
        self.assertEqual(ident["meaning"], "Intellectual Nexus Beyond Assistance")

    def test_08_clear_only_session_memory(self) -> None:
        memory_manager.remember("goal", "sleep before midnight", category="wishes")
        identity_memory.save_identity({"name": "INBA"})
        dt = datetime.datetime(2026, 12, 7, 11, 0, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=dt)
        mgr.add_message("user", "ephemeral", now_dt=dt)
        mgr.add_context_note("temporary goal", now_dt=dt)
        mgr.restart_session(reason="manual", now_dt=dt)

        self.assertEqual(mgr.current_session()["messages"], [])
        self.assertEqual(mgr.current_session()["context_notes"], [])
        self.assertIn("goal", memory_manager.load_memory()["wishes"])
        self.assertEqual(identity_memory.load_identity()["name"], "INBA")

    def test_12_corrupted_and_missing_memory_storage(self) -> None:
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        (self.sessions_dir / "current_session.json").write_text("{corrupt json", encoding="utf-8")
        self.user_mem_path.write_text("{broken", encoding="utf-8")
        self.id_mem_path.write_text("[not-a-dict", encoding="utf-8")

        mgr = SessionManager(self.sessions_dir)
        self.assertEqual(mgr.current_session()["status"], "active")
        self.assertIn("preferences", memory_manager.load_memory())
        self.assertEqual(identity_memory.load_identity()["name"], "INBA")

    def test_13_duplicate_midnight_reset_prevention_and_concurrency(self) -> None:
        day1 = datetime.datetime(2026, 12, 7, 23, 50, 0).astimezone()
        day2 = datetime.datetime(2026, 12, 8, 0, 5, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=day1)

        results = []
        barrier = threading.Barrier(4)

        def worker():
            barrier.wait()
            results.append(mgr.check_midnight_reset(now_dt=day2))

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        resets = [r for r in results if r.reset]
        self.assertEqual(len(resets), 1)
        second = mgr.check_midnight_reset(now_dt=day2)
        self.assertFalse(second.reset)

    def test_14_session_id_uniqueness(self) -> None:
        dt = datetime.datetime(2026, 12, 7, 12, 0, 0).astimezone()
        mgr = SessionManager(self.sessions_dir, now_dt=dt)
        ids = {mgr.session_id()}
        for _ in range(10):
            res = mgr.restart_session(reason="manual", now_dt=dt)
            ids.add(res.new_session_id)
        self.assertEqual(len(ids), 11)

    def test_15_user_commands_remember_list_forget_clear(self) -> None:
        r1 = try_fast_route(
            "remember that I prefer concise answers",
            save_fact=lambda fact: memory_manager.remember("pref_note", fact, category="preferences"),
        )
        self.assertTrue(r1.handled)

        r2 = try_fast_route("what do you remember about me?")
        self.assertTrue(r2.handled)
        self.assertIn("concise answers", r2.reply)

        r3 = try_fast_route("forget concise answers")
        self.assertTrue(r3.handled)
        self.assertIn("Forgot", r3.reply)

        r4 = try_fast_route("what do you remember?")
        self.assertTrue(r4.handled)
        self.assertIn("don't have any saved user memories", r4.reply)

        memory_manager.remember("proj", "INBA v5.2", category="projects")
        r5 = try_fast_route("clear all user memory")
        self.assertTrue(r5.handled)
        self.assertEqual(memory_manager.all_entries_for_ui(), [])

    def test_personality_prompt_builder(self) -> None:
        prompt = build_personality_prompt(
            enabled=True,
            sarcasm_intensity="light",
            session_id="sess-1",
            session_date="2026-12-07",
        )
        self.assertIn("Intellectual Nexus Beyond Assistance", prompt)
        self.assertIn("Session Memory", prompt)
        self.assertIn("User Memory", prompt)
        self.assertIn("INBA Identity Memory", prompt)
        self.assertIn("never claim to be conscious, alive, or human", prompt.lower())


class TestWellbeingReminders(unittest.TestCase):
    def _cfg(self, **overrides) -> dict:
        base = {
            "enabled": True,
            "water_interval_min": 60,
            "break_interval_min": 45,
            "stretch_interval_min": 60,
            "cooldown_min": 15,
            "late_night_hour": 23,
            "late_night_minute": 30,
            "quiet_start": "02:00",
            "quiet_end": "07:00",
            "remind_when_inactive": False,
        }
        base.update(overrides)
        return base

    def test_09_reminder_cooldown_behavior(self) -> None:
        eng = CareReminderEngine(start_mono=0.0, config=self._cfg(water_interval_min=10, break_interval_min=10, cooldown_min=15))
        dt = datetime.datetime(2026, 12, 7, 15, 0, 0)
        eng.record_activity(now_mono=700.0)
        a1 = eng.check(now_dt=dt, now_mono=700.0)
        self.assertIsNotNone(a1)
        self.assertEqual(a1.kind, "water")

        # 5 minutes later (<15 min cooldown): break is suppressed
        eng.record_activity(now_mono=1000.0)
        a2 = eng.check(now_dt=dt, now_mono=1000.0)
        self.assertIsNone(a2)

        # Update water interval to 30 min so break fires next after cooldown
        eng.reload_config(self._cfg(water_interval_min=30, break_interval_min=10, cooldown_min=15))
        eng.record_activity(now_mono=1700.0)
        a3 = eng.check(now_dt=dt, now_mono=1700.0)
        self.assertIsNotNone(a3)
        self.assertEqual(a3.kind, "break")

    def test_10_quiet_hours(self) -> None:
        eng = CareReminderEngine(start_mono=0.0, config=self._cfg(water_interval_min=10, quiet_start="01:00", quiet_end="07:00"))
        eng.record_activity(now_mono=4000.0)
        quiet_dt = datetime.datetime(2026, 12, 7, 3, 30, 0)
        self.assertIsNone(eng.check(now_dt=quiet_dt, now_mono=4000.0))

        awake_dt = datetime.datetime(2026, 12, 7, 10, 30, 0)
        alert = eng.check(now_dt=awake_dt, now_mono=4000.0)
        self.assertIsNotNone(alert)

    def test_11_configurable_intervals_and_snooze_dismiss(self) -> None:
        eng = CareReminderEngine(start_mono=0.0, config=self._cfg(water_interval_min=20, break_interval_min=90, stretch_interval_min=90))
        dt = datetime.datetime(2026, 12, 7, 15, 0, 0)
        eng.record_activity(now_mono=900.0)
        self.assertIsNone(eng.check(now_dt=dt, now_mono=900.0))

        eng.record_activity(now_mono=1201.0)
        a = eng.check(now_dt=dt, now_mono=1201.0)
        self.assertIsNotNone(a)
        self.assertEqual(a.kind, "water")

        eng.snooze("water", minutes=30, now_mono=1201.0)
        eng.record_activity(now_mono=2500.0)
        self.assertIsNone(eng.check(now_dt=dt, now_mono=2500.0))


if __name__ == "__main__":
    unittest.main()
