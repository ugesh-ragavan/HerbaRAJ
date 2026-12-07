"""End-to-end unit tests for HerbaRAJ."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from actions.herba_actions import herba_assistant
from herbaraj.data.backup import (
    export_database_copy,
    export_json_snapshot,
    restore_database_copy,
)
from herbaraj.data.models import BodyCompositionReading, Customer
from herbaraj.data.repositories import HerbaRepository
from herbaraj.knowledge.loader import format_product_explanation, seed_products_if_empty
from herbaraj.reports.body_composition_report import generate_body_composition_pdf
from herbaraj.reports.certificate import generate_certificate_pdf
from herbaraj.services.communication import EmailProvider
from herbaraj.services.progress_service import compare_readings, get_coach_dashboard_summary


class TestHerbaRAJ(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.tmp.name) / "test_herba.db"
        self.repo = HerbaRepository(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_customer_and_reading_comparison(self):
        c = self.repo.add_customer(
            Customer(name="Priya", email="priya@example.com", goal="Healthy weight", consent_status="granted")
        )
        self.assertIsNotNone(c.id)

        r1 = self.repo.add_reading(
            BodyCompositionReading(
                customer_id=c.id,
                measured_at="2026-12-01T09:00:00+00:00",
                source_type="manual",
                body_weight_kg=72.0,
                bmi=26.4,
                body_fat_percent=31.0,
                muscle_rate_percent=38.0,
                obesity_level="OWT",
                obesity_grade="Overweight",
            )
        )
        r2 = self.repo.add_reading(
            BodyCompositionReading(
                customer_id=c.id,
                measured_at="2026-12-07T09:00:00+00:00",
                source_type="device",
                body_weight_kg=70.5,
                bmi=25.8,
                body_fat_percent=29.8,
                muscle_rate_percent=38.5,
            )
        )
        comp = compare_readings(r2, r1)
        self.assertEqual(comp["deltas"]["body_weight_kg"], -1.5)
        self.assertTrue(any("Weight is down by 1.5 kg" in s for s in comp["summary_lines"]))

    def test_product_knowledge_and_fallback(self):
        seeded = seed_products_if_empty(self.repo)
        self.assertGreaterEqual(seeded, 4)
        products = self.repo.list_products("Formula 1")
        self.assertEqual(len(products), 1)
        cust_exp = format_product_explanation(products[0], style="customer")
        coach_exp = format_product_explanation(products[0], style="coach")
        self.assertIn("How to prepare:", cust_exp)
        self.assertIn("Source:", coach_exp)
        self.assertIn("verified information", format_product_explanation(None))

    def test_dashboard_and_pdfs(self):
        c = self.repo.add_customer(Customer(name="Arun", phone="9999999999", consent_status="granted"))
        r1 = self.repo.add_reading(BodyCompositionReading(customer_id=c.id, measured_at="2026-12-01T10:00:00+00:00", body_weight_kg=80.0))
        r2 = self.repo.add_reading(BodyCompositionReading(customer_id=c.id, measured_at="2026-12-07T10:00:00+00:00", body_weight_kg=78.5))
        summary = get_coach_dashboard_summary(self.repo)
        self.assertEqual(summary["active_count"], 1)
        self.assertEqual(summary["progressing_count"], 1)
        self.assertIsNotNone(summary["best_of_week"])

        coach = self.repo.get_coach()
        pdf_report = Path(self.tmp.name) / "report.pdf"
        generate_body_composition_pdf(pdf_report, coach, c, r2, r1, "Great consistency!")
        self.assertTrue(pdf_report.exists() and pdf_report.stat().st_size > 0)

        pdf_cert = Path(self.tmp.name) / "cert.pdf"
        generate_certificate_pdf(pdf_cert, coach, c, "Dec 1 - Dec 7", "Weight -1.5 kg")
        self.assertTrue(pdf_cert.exists() and pdf_cert.stat().st_size > 0)

    def test_email_draft_and_backup_restore(self):
        c = self.repo.add_customer(Customer(name="Meera", email="meera@example.com"))
        provider = EmailProvider()
        draft = provider.create_draft(c, "Check-in", "Hello Meera!")
        preview = provider.preview(draft, c.email)
        self.assertIn("To: meera@example.com", preview)

        db_bak = Path(self.tmp.name) / "bak.db"
        json_bak = Path(self.tmp.name) / "bak.json"
        export_database_copy(db_bak, self.db_path)
        export_json_snapshot(json_bak, self.db_path)
        self.assertTrue(db_bak.exists() and json_bak.exists())

        self.repo.delete_customer(c.id)
        self.assertEqual(len(self.repo.find_customers()), 0)
        restore_database_copy(db_bak, self.db_path)
        self.assertEqual(len(self.repo.find_customers()), 1)

    def test_herba_action_tool(self):
        res = herba_assistant({"action": "explain_product", "product_name": "Formula 1", "style": "customer"})
        self.assertIn("Formula 1", res)

    def test_multi_step_prepare_update_and_briefing(self):
        c = self.repo.add_customer(Customer(name="Ravi", email="ravi@example.com", goal="Energy"))
        self.repo.add_reading(BodyCompositionReading(customer_id=c.id, measured_at="2026-12-01T09:00:00+00:00", body_weight_kg=82.0))
        self.repo.add_reading(BodyCompositionReading(customer_id=c.id, measured_at="2026-12-07T09:00:00+00:00", body_weight_kg=80.2))

        from actions import herba_actions
        orig_repo_cls = herba_actions.HerbaRepository
        try:
            herba_actions.HerbaRepository = lambda: HerbaRepository(self.db_path)
            upd = herba_assistant({"action": "prepare_customer_update", "name": "Ravi"})
            self.assertIn("Prepared update for Ravi", upd)
            self.assertIn("awaiting coach confirmation", upd)

            brief = herba_assistant({"action": "attention_briefing"})
            self.assertIn("Coaching Briefing", brief)
            self.assertIn("Ravi", brief)
        finally:
            herba_actions.HerbaRepository = orig_repo_cls

    def test_brain_ui_and_mascot_states(self):
        from PyQt6.QtWidgets import QApplication
        from herbaraj.services.herba_brain import HerbaBrain
        from herbaraj.ui.workspace import HerbaWorkspaceWindow

        app = QApplication.instance() or QApplication([])
        brain = HerbaBrain(self.db_path)
        briefing = brain.proactive_briefing_text()
        self.assertIn("Coach", briefing)

        win = HerbaWorkspaceWindow(self.db_path)
        self.assertEqual(win.stack.count(), 8)
        for st in ("idle", "listening", "muted", "thinking", "speaking", "working", "waiting_confirmation", "completed", "error"):
            win.mascot.set_state(st, "test")
            self.assertEqual(win.mascot.state, st)
        win._on_toggle_mute()
        self.assertTrue(win.voice_bridge.muted)
        self.assertEqual(win.mascot.state, "muted")
        win._on_toggle_mute()
        self.assertFalse(win.voice_bridge.muted)
        win._on_interrupt()
        win.attached_image_path = "sample.png"
        win._clear_attachment()
        self.assertIsNone(win.attached_image_path)
        win.close()

    def test_artifact_indexing_corrupted_pdf_and_grounded_comparison(self):
        from herbaraj.knowledge.artifacts_indexer import index_artifacts_directory, list_indexed_documents
        from herbaraj.knowledge.loader import compare_products_from_sources, search_grounded_product_knowledge
        from herbaraj.services.progress_service import calculate_wellness_metrics, find_customers_needing_support

        art_dir = Path(self.tmp.name) / "artifacts"
        art_dir.mkdir()
        (art_dir / "catalog_note.txt").write_text(
            "Herbalife Total Control\nContains green tea and caffeine to stimulate metabolism.",
            encoding="utf-8",
        )
        (art_dir / "corrupted.pdf").write_bytes(b"NOT A VALID PDF FILE")

        summary = index_artifacts_directory(art_dir, self.db_path)
        self.assertEqual(len(summary["indexed"]), 1)
        self.assertEqual(len(summary["failed"]), 1)

        docs = list_indexed_documents(self.db_path)
        self.assertEqual(len(docs), 2)

        res = search_grounded_product_knowledge("Total Control", repo=self.repo)
        self.assertTrue(res["found"])
        self.assertIn("catalog_note.txt, page 1", res["citations"])

        comp_missing = compare_products_from_sources("Total Control", "NonExistentProductXYZ", repo=self.repo)
        self.assertEqual(comp_missing["status"], "unverified")

        calc = calculate_wellness_metrics(
            weight_kg=70.0, height_cm=170.0, age=30, gender="Female",
            prev_weight_kg=72.0, body_fat_percent=28.0, prev_body_fat_percent=29.0,
        )
        self.assertEqual(calc["label"], "Calculated from recorded data")
        self.assertEqual(calc["metrics"]["bmi"], 24.2)
        self.assertEqual(calc["metrics"]["weight_change_kg"], -2.0)

        c = self.repo.add_customer(Customer(name="Deepa", phone="8888888888"))
        flagged = find_customers_needing_support(self.repo)
        self.assertTrue(any(f["customer"].name == "Deepa" and "Missing next follow-up date" in f["reasons"] for f in flagged))

    def test_wellness_formulas_macros_and_guardrails(self):
        from herbaraj.services.progress_service import calculate_wellness_metrics

        # Missing sex skips BMR cleanly instead of guessing Female/Male
        no_sex = calculate_wellness_metrics(weight_kg=65.0, height_cm=165.0, age=30, gender="")
        self.assertNotIn("estimated_bmr_kcal", no_sex["metrics"])
        self.assertTrue(any("sex" in w.lower() for w in no_sex["warnings"]))

        # Explicit sex computes Mifflin-St Jeor, reference weight, TDEE, goal calories, and macros
        calc = calculate_wellness_metrics(
            weight_kg=72.0,
            height_cm=165.0,
            age=30,
            gender="Female",
            activity_level="moderately_active",
            goal_type="gentle_fat_loss",
            protein_factor=1.5,
        )
        m = calc["metrics"]
        self.assertAlmostEqual(m["reference_weight_kg"], 60.0, places=1)
        self.assertIn("Simple height-based reference estimate", m["reference_weight_note"])
        # 10*72 + 6.25*165 - 5*30 - 161 = 1440.25 -> round() = 1440
        self.assertEqual(m["estimated_bmr_kcal"], 1440)
        self.assertEqual(m["estimated_daily_energy_kcal"], round(1440 * 1.55))
        self.assertEqual(m["target_calories_kcal"], round(m["estimated_daily_energy_kcal"] * 0.925))
        macros = m["macros"]
        self.assertGreater(macros["protein_g"], 0)
        self.assertGreater(macros["fat_g"], 0)
        self.assertGreater(macros["carbs_g"], 0)

        # Excessive protein g/kg vs moderate calorie target triggers negative-carb guard warning
        guard = calculate_wellness_metrics(
            weight_kg=110.0,
            height_cm=155.0,
            age=60,
            gender="Female",
            activity_level="sedentary",
            goal_type="gentle_fat_loss",
            protein_factor=2.6,
            fat_percent=0.40,
        )
        self.assertTrue(any("negative" in w.lower() for w in guard["warnings"]))

    def test_partial_report_image_export_and_report_records(self):
        from PyQt6.QtWidgets import QApplication
        from herbaraj.reports.body_composition_report import (
            build_report_html,
            export_report_image,
            safe_report_filename,
        )

        app = QApplication.instance() or QApplication([])
        c = self.repo.add_customer(Customer(name="Suganthi", email="suganthi@example.com", age=30, height_cm=160.0, gender="Female"))
        coach = self.repo.get_coach()

        # Zero readings report never crashes and includes completeness + wellness formulas
        html_zero = build_report_html(coach, c, None, None, "Profile kickoff note")
        self.assertIn("Suganthi", html_zero)
        self.assertIn("No body-composition reading recorded yet", html_zero)

        # Partial reading (no weight/BMI, only body fat & BMR) still builds full report + PNG + PDF
        r_partial = self.repo.add_reading(
            BodyCompositionReading(
                customer_id=c.id,
                measured_at="2026-12-07T09:38:00+00:00",
                body_fat_percent=17.3,
                body_water_percent=59.0,
                bmr_kcal=1455.0,
                visceral_fat=6.1,
                protein_mass_kg=18.6,
            )
        )
        r_prev = self.repo.add_reading(
            BodyCompositionReading(
                customer_id=c.id,
                measured_at="2026-12-01T09:38:00+00:00",
                body_fat_percent=18.0,
                bmr_kcal=1440.0,
            )
        )
        html_partial = build_report_html(coach, c, r_partial, r_prev, "Consistent week", readings_history=[r_partial, r_prev])
        self.assertIn("17.3 %", html_partial)
        self.assertIn("Not recorded in this reading:", html_partial)

        fname = safe_report_filename(c.name, "body_composition_image", "2026-12-07", "png")
        self.assertEqual(fname, "HerbaRAJ_body_composition_image_Suganthi_2026-12-07.png")
        img_out = Path(self.tmp.name) / fname
        export_report_image(html_partial, img_out)
        self.assertTrue(img_out.exists() and img_out.stat().st_size > 1000)

        rec_id = self.repo.save_report_record(c.id, "body_composition_image", snapshot_label="2026-12-07", image_path=str(img_out))
        self.assertGreater(rec_id, 0)
        recs = self.repo.list_report_records(c.id)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["image_path"], str(img_out))

    def test_catalog_parser_and_workspace_pages_render(self):
        from PyQt6.QtWidgets import QApplication
        from herbaraj.knowledge.catalog_parser import (
            format_catalog_card_detail,
            list_catalog_categories,
            list_catalog_products,
        )
        from herbaraj.ui.workspace import HerbaWorkspaceWindow

        app = QApplication.instance() or QApplication([])
        c = self.repo.add_customer(Customer(name="Suganthi", phone="9876543210", age=30, height_cm=160.0, gender="Female", goal="Fat loss"))
        self.repo.add_reading(
            BodyCompositionReading(
                customer_id=c.id,
                measured_at="2026-12-07T09:38:00+00:00",
                body_fat_percent=17.3,
                body_water_percent=59.0,
                bmr_kcal=1455.0,
            )
        )

        cards = list_catalog_products(self.repo)
        self.assertGreaterEqual(len(cards), 4)
        cats = list_catalog_categories(cards)
        self.assertIn("All", cats)
        self.assertIn("Usage", format_catalog_card_detail(cards[0], "coach"))

        win = HerbaWorkspaceWindow(self.db_path)
        for idx in range(win.stack.count()):
            win._select_page(idx)
            app.processEvents()
        self.assertGreaterEqual(win.customer_list.count(), 1)
        item = win.customer_list.item(0)
        self.assertGreaterEqual(item.sizeHint().height(), 72)
        self.assertIn("Suganthi", win.report_preview.toPlainText())
        self.assertGreaterEqual(win.product_list.count(), 4)
        win.close()

    def test_customer_handoff_privacy_extraction_and_existing_history(self):
        import json
        from PyQt6.QtWidgets import QApplication
        from actions import herba_actions
        from herbaraj.services.handoff_service import extract_intake_details, get_handoff_state
        from herbaraj.ui.workspace import HerbaWorkspaceWindow

        handoff = get_handoff_state()
        handoff.reset()
        orig_repo_cls = herba_actions.HerbaRepository
        try:
            herba_actions.HerbaRepository = lambda: HerbaRepository(self.db_path)

            # Seed an unrelated customer to test privacy isolation
            self.repo.add_customer(Customer(name="SecretCustomer", phone="9000011111", goal="Energy"))

            # 1. Start new customer introduction
            start_res = herba_assistant({"action": "start_customer_introduction", "name": "Priya"})
            self.assertIn("Customer Introduction Mode", start_res)
            self.assertTrue(handoff.is_customer_mode)

            # Privacy firewall blocks other customer list & briefings during handoff
            blocked = herba_assistant({"action": "list_customers"})
            self.assertIn("[blocked]", blocked)
            self.assertNotIn("SecretCustomer", blocked)

            # 2. Consent decline blocks persistent profile creation
            herba_assistant({"action": "request_customer_consent", "granted": False})
            declined_save = herba_assistant({"action": "create_customer_profile", "name": "Priya", "confirmed": True})
            self.assertIn("[declined_temporary]", declined_save)
            self.assertIsNone(self.repo.find_customer_by_name("Priya"))

            # 3. Grant consent & multi-detail conversational intake
            herba_assistant({"action": "start_customer_introduction", "name": "Priya"})
            herba_assistant({"action": "request_customer_consent", "granted": True})
            ans = "I started six weeks ago at 82 kilos, I'm now around 78, feeling energetic, and I want to lose some weight while feeling more energetic."
            ext = extract_intake_details(ans)
            self.assertEqual(ext["starting_weight_kg"], 82.0)
            self.assertEqual(ext["current_weight_kg"], 78.0)
            self.assertIn("six", ext["duration_text"].replace("6", "six"))

            collect_res = herba_assistant({"action": "collect_customer_answer", "answer_text": ans})
            self.assertIn("[collected_not_confirmed]", collect_res)

            # Cannot save before explicit confirmation
            unconf = herba_assistant({"action": "create_customer_profile", "confirmed": False})
            self.assertIn("[collected_not_confirmed]", unconf)

            # Confirm & save profile
            saved_res = herba_assistant({"action": "create_customer_profile", "confirmed": True, "height_cm": 165.0, "gender": "Female"})
            self.assertIn("[confirmed_saved]", saved_res)
            priya = self.repo.find_customer_by_name("Priya")
            self.assertIsNotNone(priya)
            self.assertEqual(priya.starting_weight_kg, 82.0)
            self.assertEqual(priya.current_weight_kg, 78.0)
            self.assertEqual(priya.intake_source, "direct customer introduction")

            # Urgent medical symptom safety pause
            urg = handoff.next_conversational_reply("I have chest pain today")
            self.assertTrue(urg["urgent"])
            self.assertIn("medical attention", urg["reply"].lower())

            # Return to Coach Mode
            end_res = herba_assistant({"action": "end_customer_introduction"})
            self.assertFalse(handoff.is_customer_mode)
            self.assertIn("Coach Mode", end_res)

            # 4. Existing customer search + short history summary + reference difference
            hist_res = herba_assistant({"action": "search_existing_customer", "name": "Priya"})
            self.assertIn("82 kg", hist_res)
            self.assertIn("78 kg", hist_res)
            self.assertIn("4 kg", hist_res)
            self.assertIn("not a medical target", hist_res.lower())

            # Duplicate name ambiguous match uses non-sensitive identifiers
            self.repo.add_customer(Customer(name="Priya S", phone="9111122222"))
            ambig = herba_assistant({"action": "search_existing_customer", "name": "Priya"})
            self.assertIn("[needs_coach_review]", ambig)
            self.assertNotIn("82 kg", ambig)

            # Reference difference tool check when sex missing vs present
            missing_ref = json.loads(herba_assistant({"action": "calculate_remaining_reference_difference", "current_weight_kg": 75.0, "height_cm": 165.0, "gender": ""}).replace("[done] ", ""))
            self.assertFalse(missing_ref["available"])
            present_ref = json.loads(herba_assistant({"action": "calculate_remaining_reference_difference", "current_weight_kg": 78.0, "height_cm": 165.0, "gender": "Female"}).replace("[done] ", ""))
            self.assertTrue(present_ref["available"])
            self.assertEqual(present_ref["remaining_difference_kg"], 18.0)

            # 5. UI integration: Customer Introduction Mode hides coach_context_container and shows handoff_panel
            app = QApplication.instance() or QApplication([])
            win = HerbaWorkspaceWindow(self.db_path)
            win.show()
            win._on_start_customer_intro()
            app.processEvents()
            self.assertTrue(win.handoff_panel.isVisible())
            self.assertFalse(win.coach_context_container.isVisible())
            win._on_end_customer_handoff()
            app.processEvents()
            self.assertFalse(win.handoff_panel.isVisible())
            self.assertTrue(win.coach_context_container.isVisible())

            # Edit customer dialog & delete action check
            from herbaraj.ui.workspace import AddCustomerDialog
            dlg = AddCustomerDialog(win, customer=priya)
            dlg.goal_edit.setText("Sustained Energy")
            dlg.status_combo.setCurrentText("active")
            updated = self.repo.update_customer(dlg.to_customer())
            self.assertEqual(updated.goal, "Sustained Energy")
            self.assertEqual(updated.status, "active")

            unconf_del = herba_assistant({"action": "delete_customer", "name": "Priya S"})
            self.assertIn("[needs_coach_review]", unconf_del)
            conf_del = herba_assistant({"action": "delete_customer", "name": "Priya S", "confirmed": True})
            self.assertIn("[done] Deleted customer Priya S", conf_del)
            win.close()
        finally:
            handoff.reset()
            herba_actions.HerbaRepository = orig_repo_cls

    def test_api_usage_details_and_settings_panel(self):
        from PyQt6.QtWidgets import QApplication
        from core import gemini as _gem
        from herbaraj.ui.workspace import HerbaWorkspaceWindow

        orig_usage_file = _gem._USAGE_FILE
        orig_key_file = _gem._KEY_FILE
        orig_usage_cache = _gem._usage_cache
        try:
            _gem._USAGE_FILE = Path(self.tmp.name) / "api_usage.json"
            _gem._KEY_FILE = Path(self.tmp.name) / "api_keys.json"
            _gem._KEY_FILE.write_text('{"gemini_api_key": "AIzaSyTestFakeKey123456789"}', encoding="utf-8")
            _gem.reset_api_usage_stats()
            _gem.record_api_usage("gemini-2.5-flash", ok=True, status="OK", prompt_tokens=120, output_tokens=45, total_tokens=165)
            info = _gem.get_api_usage_summary()
            self.assertTrue(info["configured"])
            self.assertEqual(info["masked_key"], "AIza••••6789")
            self.assertEqual(info["usage"]["total_requests"], 1)
            self.assertEqual(info["usage"]["total_tokens"], 165)

            app = QApplication.instance() or QApplication([])
            win = HerbaWorkspaceWindow(self.db_path)
            win._select_page(7)
            app.processEvents()
            txt = win.api_usage_details_lbl.text()
            self.assertIn("165 total", txt)
            self.assertIn("gemini-2.5-flash", txt)
            self.assertGreaterEqual(win.llm_provider_combo.count(), 2)
            self.assertGreaterEqual(win.engine_mode_combo.count(), 2)
            win.close()

            # Uninstaller auto-detection and cleanup test
            import importlib.util
            inst_spec = importlib.util.spec_from_file_location(
                "herbaraj_installer_app",
                Path(__file__).resolve().parents[1] / "packaging" / "installer_app.py",
            )
            inst_mod = importlib.util.module_from_spec(inst_spec)
            inst_spec.loader.exec_module(inst_mod)
            is_uninstaller_invocation = inst_mod.is_uninstaller_invocation
            perform_uninstall = inst_mod.perform_uninstall
            self.assertTrue(is_uninstaller_invocation([], Path("UninstallHerbaRAJ.exe"), frozen=True))
            self.assertFalse(is_uninstaller_invocation([], Path("HerbaRAJ_Setup.exe"), frozen=True))
            self.assertTrue(is_uninstaller_invocation(["--uninstall"], Path("HerbaRAJ_Setup.exe"), frozen=True))

            inst_dir = Path(self.tmp.name) / "fake_install"
            (inst_dir / "_internal").mkdir(parents=True)
            (inst_dir / "config").mkdir(parents=True)
            (inst_dir / "HerbaRAJ.exe").write_bytes(b"exe")
            (inst_dir / "config" / "herbaraj.db").write_bytes(b"db")
            perform_uninstall(inst_dir, remove_user_data=False)
            self.assertFalse((inst_dir / "HerbaRAJ.exe").exists())
            self.assertFalse((inst_dir / "_internal").exists())
            self.assertTrue((inst_dir / "config" / "herbaraj.db").exists())
            perform_uninstall(inst_dir, remove_user_data=True)
            self.assertFalse((inst_dir / "config").exists())
        finally:
            _gem._USAGE_FILE = orig_usage_file
            _gem._KEY_FILE = orig_key_file
            _gem._usage_cache = orig_usage_cache
            _gem.api_key(refresh=True)


if __name__ == "__main__":
    unittest.main()
