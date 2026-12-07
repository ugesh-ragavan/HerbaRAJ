"""HerbaRAJ Modern Coaching Workspace — Blue Primary (#102A43 / #245B8F) & Warm Yellow Accent (#D9A928)."""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from herbaraj.data.backup import (
    export_database_copy,
    export_json_snapshot,
    restore_database_copy,
)
from herbaraj.data.models import BodyCompositionReading, Customer, Product
from herbaraj.data.repositories import HerbaRepository
from herbaraj.knowledge.artifacts_indexer import index_artifacts_directory, list_indexed_documents
from herbaraj.knowledge.catalog_parser import (
    format_catalog_card_detail,
    list_catalog_categories,
    list_catalog_products,
)
from herbaraj.knowledge.loader import (
    format_product_explanation,
    search_grounded_product_knowledge,
    seed_products_if_empty,
)
from herbaraj.reports.body_composition_report import (
    build_report_html,
    export_report_image,
    generate_body_composition_pdf,
    safe_report_filename,
)
from herbaraj.reports.certificate import generate_certificate_pdf
from herbaraj.reports.charts import MiniLineChartWidget
from herbaraj.runtime_paths import get_data_dir, resolve_bundle_asset
from herbaraj.services.communication import EmailProvider
from herbaraj.services.handoff_service import get_handoff_state
from herbaraj.services.herba_brain import HerbaBrain
from herbaraj.services.progress_service import (
    ACTIVITY_FACTORS,
    GOAL_MULTIPLIERS,
    METRIC_SPECS,
    calculate_wellness_metrics,
    compare_readings,
    get_coach_dashboard_summary,
)
from herbaraj.services.voice_bridge import HerbaLiveBridge
from herbaraj.ui.mascot import HerbaMascotWidget
from herbaraj.ui.theme import (
    AQUA_TEAL,
    ATTN_CORAL,
    CERULEAN_BLUE,
    DARK_SHELL,
    DEEP_PLUM,
    DEEP_TEXT,
    HERBA_STYLESHEET,
    INDIGO_VIOLET,
    MUTED_TEXT,
    SLATE_COBALT,
    SOFT_BORDER,
    TEXT_LIGHT,
    TEXT_LIGHT_MUTED,
    WHITE_CARD,
    HerbaBrandMark,
)


class AddCustomerDialog(QDialog):
    """Guided form dialog to add a new customer or edit existing customer details."""

    def __init__(self, parent=None, customer: Optional[Customer] = None):
        super().__init__(parent)
        self.customer = customer
        self.setWindowTitle(f"Edit Customer — {customer.name}" if customer else "Add Customer")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)

        c = customer
        form = QFormLayout()
        self.name_edit = QLineEdit(c.name if c else "")
        self.email_edit = QLineEdit(c.email if c else "")
        self.phone_edit = QLineEdit(c.phone if c else "")
        self.age_edit = QLineEdit(str(c.age) if (c and c.age is not None) else "")
        self.gender_edit = QComboBox()
        self.gender_edit.addItems(["", "Female", "Male", "Other"])
        if c and c.gender:
            idx = self.gender_edit.findText(c.gender)
            if idx >= 0:
                self.gender_edit.setCurrentIndex(idx)
        self.height_edit = QLineEdit(str(c.height_cm) if (c and c.height_cm is not None) else "")
        self.goal_edit = QLineEdit(c.goal if c else "")
        self.sec_goal_edit = QLineEdit(c.secondary_goals if c else "")
        self.start_wt_edit = QLineEdit(str(c.starting_weight_kg) if (c and c.starting_weight_kg is not None) else "")
        self.curr_wt_edit = QLineEdit(str(c.current_weight_kg) if (c and c.current_weight_kg is not None) else "")
        self.start_date_edit = QLineEdit(c.program_start_date if c else "")
        self.status_combo = QComboBox()
        self.status_combo.addItems(["active", "new", "follow-up-due", "needs-support", "paused", "completed-goal", "archived"])
        if c and c.status:
            s_idx = self.status_combo.findText(c.status)
            if s_idx >= 0:
                self.status_combo.setCurrentIndex(s_idx)
        self.followup_edit = QLineEdit(c.next_follow_up_at[:10] if (c and c.next_follow_up_at) else "")
        self.note_edit = QLineEdit(c.notes if c else "")
        self.consent_cb = QCheckBox("Customer gave consent to store their wellness information")
        self.consent_cb.setChecked(bool(c and c.consent_status == "granted"))

        form.addRow("Name *:", self.name_edit)
        form.addRow("Email:", self.email_edit)
        form.addRow("Phone:", self.phone_edit)
        form.addRow("Age:", self.age_edit)
        form.addRow("Gender:", self.gender_edit)
        form.addRow("Height (cm):", self.height_edit)
        form.addRow("Primary Goal:", self.goal_edit)
        if c is not None:
            form.addRow("Secondary Goals:", self.sec_goal_edit)
            form.addRow("Starting Weight (kg):", self.start_wt_edit)
            form.addRow("Current Weight (kg):", self.curr_wt_edit)
            form.addRow("Program Start Date:", self.start_date_edit)
            form.addRow("Status:", self.status_combo)
            form.addRow("Next Follow-up (YYYY-MM-DD):", self.followup_edit)
        form.addRow("Coach Note:", self.note_edit)
        layout.addLayout(form)
        layout.addWidget(self.consent_cb)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_accept(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Missing Name", "Please enter the customer's name.")
            return
        is_direct = bool(self.customer and self.customer.intake_source == "direct customer introduction")
        if not is_direct and not (self.email_edit.text().strip() or self.phone_edit.text().strip()):
            QMessageBox.warning(
                self, "Missing Contact", "Please enter at least an email or phone number."
            )
            return
        self.accept()

    def to_customer(self) -> Customer:
        def _num(raw: str):
            try:
                return float(raw.strip()) if raw.strip() else None
            except ValueError:
                return None

        age = int(self.age_edit.text()) if self.age_edit.text().strip().isdigit() else None
        height = _num(self.height_edit.text())
        if self.customer:
            c = self.customer
            c.name = self.name_edit.text().strip()
            c.email = self.email_edit.text().strip()
            c.phone = self.phone_edit.text().strip()
            c.age = age
            c.gender = self.gender_edit.currentText()
            c.height_cm = height
            c.goal = self.goal_edit.text().strip()
            c.secondary_goals = self.sec_goal_edit.text().strip()
            c.starting_weight_kg = _num(self.start_wt_edit.text())
            c.current_weight_kg = _num(self.curr_wt_edit.text())
            c.program_start_date = self.start_date_edit.text().strip()
            c.status = self.status_combo.currentText()
            c.next_follow_up_at = self.followup_edit.text().strip()
            c.notes = self.note_edit.text().strip()
            c.consent_status = "granted" if self.consent_cb.isChecked() else ("declined" if c.consent_status == "declined" else "pending")
            return c
        return Customer(
            name=self.name_edit.text().strip(),
            email=self.email_edit.text().strip(),
            phone=self.phone_edit.text().strip(),
            age=age,
            gender=self.gender_edit.currentText(),
            height_cm=height,
            goal=self.goal_edit.text().strip(),
            notes=self.note_edit.text().strip(),
            consent_status="granted" if self.consent_cb.isChecked() else "pending",
        )


class AddReadingDialog(QDialog):
    """Record a body-composition reading using the 16 reference fields."""

    def __init__(self, customer: Customer, parent=None, initial_data=None, source_type: str = "manual"):
        super().__init__(parent)
        self.customer = customer
        self.setWindowTitle(f"Add Body Composition Reading — {customer.name}")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        form = QFormLayout(inner)

        self.source_combo = QComboBox()
        self.source_combo.addItems(["manual", "device", "imported", "screenshot"])
        idx = self.source_combo.findText(source_type)
        if idx >= 0:
            self.source_combo.setCurrentIndex(idx)
        form.addRow("Source:", self.source_combo)

        data = dict(initial_data or {})
        self.inputs = {}
        for field, label, unit in METRIC_SPECS:
            edit = QLineEdit()
            edit.setPlaceholderText(f"Optional ({unit})" if unit else "Optional")
            val = data.get(field)
            if val is not None and str(val).strip() != "":
                edit.setText(str(val))
            self.inputs[field] = edit
            form.addRow(f"{label}:", edit)

        self.notes_edit = QLineEdit()
        form.addRow("Source notes:", self.notes_edit)
        scroll.setWidget(inner)
        layout.addWidget(scroll)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def to_reading(self) -> BodyCompositionReading:
        kwargs = {
            "customer_id": self.customer.id,
            "source_type": self.source_combo.currentText(),
            "source_notes": self.notes_edit.text().strip(),
        }
        for field, _, _ in METRIC_SPECS:
            raw = self.inputs[field].text().strip()
            if not raw:
                continue
            if field in ("obesity_level", "obesity_grade"):
                kwargs[field] = raw
            elif field == "metabolic_age":
                try:
                    kwargs[field] = int(float(raw))
                except ValueError:
                    pass
            else:
                try:
                    kwargs[field] = float(raw)
                except ValueError:
                    pass
        return BodyCompositionReading(**kwargs)


class EmailPreviewDialog(QDialog):
    """Preview and explicitly confirm before opening the coach's email client."""

    def __init__(self, customer: Customer, subject: str, body: str, attachments=None, parent=None):
        super().__init__(parent)
        self.customer = customer
        self.attachments = list(attachments or [])
        self.setWindowTitle(f"Email Preview — {customer.name}")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel(f"<b>To:</b> {customer.email or '(no email on file)'}"))
        self.subject_edit = QLineEdit(subject)
        layout.addWidget(QLabel("<b>Subject:</b>"))
        layout.addWidget(self.subject_edit)

        layout.addWidget(QLabel("<b>Message:</b>"))
        self.body_edit = QTextEdit()
        self.body_edit.setPlainText(body)
        layout.addWidget(self.body_edit)

        if self.attachments:
            layout.addWidget(QLabel(f"<b>Attachments:</b> {', '.join(self.attachments)}"))

        self.confirm_cb = QCheckBox(
            "I have reviewed this message and confirm opening it in my email client."
        )
        layout.addWidget(self.confirm_cb)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Open Email Client")
        buttons.accepted.connect(self._on_confirm)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_confirm(self):
        if not self.confirm_cb.isChecked():
            QMessageBox.information(
                self, "Confirmation Required", "Please check the confirmation box first."
            )
            return
        self.accept()


class AddEditProductDialog(QDialog):
    """Add or edit a verified Herbalife product record in the knowledge base."""

    def __init__(self, product=None, parent=None):
        super().__init__(parent)
        self.product = product or Product()
        self.setWindowTitle("Edit Product" if product else "Add Product")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit(self.product.name)
        self.cat_edit = QLineEdit(self.product.category)
        self.short_edit = QLineEdit(self.product.short_description)
        self.detail_edit = QTextEdit(self.product.detailed_description)
        self.detail_edit.setMaximumHeight(70)
        self.ing_edit = QLineEdit(self.product.ingredients)
        self.prep_edit = QLineEdit(self.product.preparation)
        self.usage_edit = QLineEdit(self.product.usage_guidance)
        self.allergen_edit = QLineEdit(self.product.allergen_information)
        self.storage_edit = QLineEdit(self.product.storage_information)
        self.source_edit = QLineEdit(self.product.source_reference)

        form.addRow("Product Name *:", self.name_edit)
        form.addRow("Category:", self.cat_edit)
        form.addRow("Short Description:", self.short_edit)
        form.addRow("Detailed Description:", self.detail_edit)
        form.addRow("Ingredients:", self.ing_edit)
        form.addRow("Preparation:", self.prep_edit)
        form.addRow("Usage Guidance:", self.usage_edit)
        form.addRow("Allergens:", self.allergen_edit)
        form.addRow("Storage:", self.storage_edit)
        form.addRow("Source / Reference:", self.source_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_save(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Missing Name", "Product name is required.")
            return
        self.accept()

    def to_product(self) -> Product:
        from datetime import date
        return Product(
            id=self.product.id,
            name=self.name_edit.text().strip(),
            category=self.cat_edit.text().strip(),
            short_description=self.short_edit.text().strip(),
            detailed_description=self.detail_edit.toPlainText().strip(),
            ingredients=self.ing_edit.text().strip(),
            preparation=self.prep_edit.text().strip(),
            usage_guidance=self.usage_edit.text().strip(),
            allergen_information=self.allergen_edit.text().strip(),
            storage_information=self.storage_edit.text().strip(),
            faqs=self.product.faqs,
            source_reference=self.source_edit.text().strip() or "Coach-verified entry",
            last_reviewed_at=date.today().isoformat(),
        )


class HandoffReviewDialog(QDialog):
    """Compact Coach Review before saving a conversationally collected customer profile."""

    def __init__(self, snapshot: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Coach Review — Customer Profile Draft")
        self.setMinimumWidth(500)
        self.temporary_only = False

        d = dict((snapshot or {}).get("draft", {}))
        lay = QVBoxLayout(self)

        hdr = QLabel(
            f"<b>Review & Confirm Customer Profile</b><br>"
            f"<span style='color:#4A6650; font-size:12px;'>Edit or clear any field before saving. Save state: {(snapshot or {}).get('save_state', 'needs_coach_review')}</span>"
        )
        lay.addWidget(hdr)

        form = QFormLayout()
        self.name_edit = QLineEdit(str(d.get("name", "")))
        self.email_edit = QLineEdit(str(d.get("email", "")))
        self.phone_edit = QLineEdit(str(d.get("phone", "")))
        self.goal_edit = QLineEdit(str(d.get("goal") or d.get("goal_text") or ""))
        self.sec_goal_edit = QLineEdit(str(d.get("secondary_goals", "")))
        self.start_wt_edit = QLineEdit("" if d.get("starting_weight_kg") is None else str(d.get("starting_weight_kg")))
        self.curr_wt_edit = QLineEdit("" if d.get("current_weight_kg") is None else str(d.get("current_weight_kg")))
        self.start_date_edit = QLineEdit(str(d.get("program_start_date") or d.get("duration_text") or ""))
        self.feeling_edit = QLineEdit(str(d.get("feeling") or d.get("feeling_text") or ""))
        self.opt_info_edit = QLineEdit(
            ", ".join(
                p for p in [
                    f"Age: {d['age']}" if d.get("age") else "",
                    f"Gender: {d['gender']}" if d.get("gender") else "",
                    f"Height: {d['height_cm']} cm" if d.get("height_cm") else "",
                ] if p
            )
        )
        self.followup_edit = QLineEdit(str(d.get("next_follow_up_at", "")))
        self.note_edit = QLineEdit(str(d.get("notes", "")))

        for label, w in [
            ("Name:", self.name_edit),
            ("Goal:", self.goal_edit),
            ("Secondary Goals:", self.sec_goal_edit),
            ("Starting Weight (kg):", self.start_wt_edit),
            ("Current Weight (kg):", self.curr_wt_edit),
            ("Start Date / Duration:", self.start_date_edit),
            ("Current Feeling:", self.feeling_edit),
            ("Email:", self.email_edit),
            ("Phone:", self.phone_edit),
            ("Optional (Age/Sex/Ht):", self.opt_info_edit),
            ("Preferred Follow-up:", self.followup_edit),
            ("Coach Note:", self.note_edit),
        ]:
            clear_btn = QPushButton("Clear")
            clear_btn.setFixedWidth(54)
            clear_btn.clicked.connect(lambda _c, ed=w: ed.clear())
            row = QHBoxLayout()
            row.addWidget(w, stretch=1)
            row.addWidget(clear_btn)
            form.addRow(label, row)

        lay.addLayout(form)

        self.consent_cb = QCheckBox("Customer / Coach consent granted to store persistent profile")
        self.consent_cb.setChecked((snapshot or {}).get("consent_status") == "granted")
        lay.addWidget(self.consent_cb)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("Confirm & Save Profile")
        save_btn.clicked.connect(self._on_confirm_save)
        temp_btn = QPushButton("Keep Temporary Note Only")
        temp_btn.clicked.connect(self._on_temp_only)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(temp_btn)
        btn_row.addWidget(cancel_btn)
        lay.addLayout(btn_row)

    def _on_confirm_save(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Missing Name", "Customer name is required.")
            return
        if not self.consent_cb.isChecked():
            QMessageBox.information(self, "Consent Required", "Grant consent to save permanently, or click 'Keep Temporary Note Only'.")
            return
        self.temporary_only = False
        self.accept()

    def _on_temp_only(self):
        self.temporary_only = True
        self.accept()

    def to_overrides(self) -> dict:
        def _num(raw: str):
            try:
                return float(raw.strip()) if raw.strip() else None
            except ValueError:
                return None

        return {
            "name": self.name_edit.text().strip(),
            "email": self.email_edit.text().strip(),
            "phone": self.phone_edit.text().strip(),
            "goal": self.goal_edit.text().strip(),
            "secondary_goals": self.sec_goal_edit.text().strip(),
            "starting_weight_kg": _num(self.start_wt_edit.text()),
            "current_weight_kg": _num(self.curr_wt_edit.text()),
            "program_start_date": self.start_date_edit.text().strip(),
            "feeling": self.feeling_edit.text().strip(),
            "feeling_text": self.feeling_edit.text().strip(),
            "customer_words": self.feeling_edit.text().strip(),
            "next_follow_up_at": self.followup_edit.text().strip(),
            "notes": self.note_edit.text().strip(),
        }


class ApiSetupDialog(QDialog):
    """First-run dialog prompting the user to enter and verify their own Gemini API key."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("HerbaRAJ — Gemini API Setup")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        lay.addWidget(
            QLabel(
                "<b>Connect Your Gemini API Key</b><br>"
                "<span style='color:#4A6650; font-size:12px;'>"
                "Enter your personal Google Gemini API key (<code>AIza...</code>) to enable full "
                "Herba AI coaching, screenshot extraction, and Live Voice. "
                "You can also update or test your key anytime under <b>Settings</b>."
                "</span>"
            )
        )

        row = QHBoxLayout()
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("Paste your Gemini API key here...")
        show_btn = QPushButton("Show")
        show_btn.setCheckable(True)
        show_btn.toggled.connect(
            lambda chk: (
                self.key_edit.setEchoMode(QLineEdit.EchoMode.Normal if chk else QLineEdit.EchoMode.Password),
                show_btn.setText("Hide" if chk else "Show"),
            )
        )
        row.addWidget(self.key_edit, stretch=1)
        row.addWidget(show_btn)
        lay.addLayout(row)

        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        lay.addWidget(self.status_lbl)

        btns = QHBoxLayout()
        test_save_btn = QPushButton("Test && Save Key")
        test_save_btn.clicked.connect(self._on_test_and_save)
        save_only_btn = QPushButton("Save Key")
        save_only_btn.clicked.connect(self._on_save_only)
        offline_btn = QPushButton("Use Offline Mode")
        offline_btn.clicked.connect(self._on_offline)
        btns.addWidget(test_save_btn)
        btns.addWidget(save_only_btn)
        btns.addWidget(offline_btn)
        lay.addLayout(btns)

    def _on_test_and_save(self):
        k = self.key_edit.text().strip()
        if not k or len(k) <= 15:
            self.status_lbl.setText("<span style='color:#B83B3B;'>Please enter a valid Gemini API key first.</span>")
            return
        self.status_lbl.setText("Testing connection with Gemini...")
        QApplication.processEvents()
        from core import gemini as _gem
        res = _gem.test_api_connection(k)
        if not res.get("ok"):
            self.status_lbl.setText(f"<span style='color:#B83B3B;'>{res.get('message', 'Connection failed.')}</span>")
            return
        from memory.config_manager import save_api_keys
        save_api_keys(k)
        self.accept()

    def _on_save_only(self):
        k = self.key_edit.text().strip()
        if not k or len(k) <= 15:
            self.status_lbl.setText("<span style='color:#B83B3B;'>Please enter a valid Gemini API key first.</span>")
            return
        from memory.config_manager import save_api_keys
        save_api_keys(k)
        self.accept()

    def _on_offline(self):
        from memory.config_manager import save_local_only
        save_local_only(True)
        self.accept()


class HerbaWorkspaceWindow(QMainWindow):
    """Modern Blue Primary + Warm Yellow Accent Wellness AI Workspace."""

    _brain_status_sig = pyqtSignal(str, str)
    _brain_reply_sig = pyqtSignal(dict)
    _extract_done_sig = pyqtSignal(dict)
    _api_test_done_sig = pyqtSignal(dict)
    _provider_models_sig = pyqtSignal(list)

    def __init__(self, db_path: Optional[Path] = None):
        super().__init__()
        self._startup_prompt_allowed = (db_path is None)
        self.repo = HerbaRepository(db_path)
        seed_products_if_empty(self.repo)
        self.brain = HerbaBrain(db_path)
        self.voice_bridge = HerbaLiveBridge(self)

        self.current_mode = "Assistant Mode"
        self.selected_customer: Optional[Customer] = None
        self.attached_image_path: Optional[str] = None
        self._rail_collapsed = False
        self.reports_dir = get_data_dir() / "config" / "reports"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

        self.setWindowTitle("HerbaRAJ — Wellness Coaching AI")
        ico = resolve_bundle_asset("config", "jarvis.ico")
        if ico.exists():
            from PyQt6.QtGui import QIcon
            self.setWindowIcon(QIcon(str(ico)))
        self.resize(1340, 850)
        self.setStyleSheet(HERBA_STYLESHEET)

        self._brain_status_sig.connect(self._apply_mascot_state)
        self._brain_reply_sig.connect(self._on_brain_reply)
        self._extract_done_sig.connect(self._on_extract_finished)
        self._api_test_done_sig.connect(self._on_api_test_finished)
        self._provider_models_sig.connect(self._on_provider_models_fetched)
        self.voice_bridge.state_changed.connect(lambda st: self._apply_mascot_state(st, "Voice"))
        self.voice_bridge.log_received.connect(self._on_voice_log)
        self.voice_bridge.audio_level_changed.connect(self._on_audio_level)
        self.voice_bridge.confirm_requested.connect(self._show_inline_confirm)
        self.voice_bridge.confirm_hidden.connect(self._hide_inline_confirm)

        root = QWidget(objectName="Root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(14)

        self.nav_rail = self._build_nav_rail()
        outer.addWidget(self.nav_rail)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_home_page())          # 0: Home (Dark Navy JARVIS)
        self.stack.addWidget(self._build_customers_page())     # 1: Customers (Mist Blue / Off-White)
        self.stack.addWidget(self._build_body_comp_page())     # 2: Body Composition
        self.stack.addWidget(self._build_reports_page())       # 3: Reports
        self.stack.addWidget(self._build_followups_page())     # 4: Follow-ups
        self.stack.addWidget(self._build_products_page())      # 5: Products
        self.stack.addWidget(self._build_insights_page())      # 6: Coach Insights
        self.stack.addWidget(self._build_settings_page())      # 7: Settings
        outer.addWidget(self.stack, stretch=1)

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self.refresh_status_header)
        self._clock_timer.start(30_000)

        self.refresh_all()
        self.transcript.append(
            f"<span style='color:{AQUA_TEAL};'><b>Herba:</b></span> {self.brain.proactive_briefing_text()}"
        )

        # Keyboard shortcuts matching INBA (F4 = Mute, Esc = Interrupt)
        sc_mute = QShortcut(QKeySequence("F4"), self)
        sc_mute.activated.connect(self._on_toggle_mute)
        sc_int = QShortcut(QKeySequence("Escape"), self)
        sc_int.activated.connect(self._on_interrupt)

        if self._startup_prompt_allowed:
            QTimer.singleShot(300, self._check_initial_api_setup)

    # ── Left Navigation Rail (Deep Navy #102A43) ─────────────────────────────
    def _build_nav_rail(self) -> QFrame:
        rail = QFrame()
        rail.setProperty("class", "NavRail")
        rail.setFixedWidth(222)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(12, 16, 12, 14)
        lay.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.addWidget(HerbaBrandMark(34))
        self.brand_lbl = QLabel(
            f"<b style='font-size:16px; color:{TEXT_LIGHT}; letter-spacing:0.8px;'>HerbaRAJ</b>"
            f"<br><span style='font-size:11px; color:{AQUA_TEAL};'>Wellness AI</span>"
        )
        brand_row.addWidget(self.brand_lbl, stretch=1)
        self.collapse_btn = QPushButton("«")
        self.collapse_btn.setFixedSize(28, 28)
        self.collapse_btn.setProperty("class", "ChipBtn")
        self.collapse_btn.clicked.connect(self._toggle_rail)
        brand_row.addWidget(self.collapse_btn)
        lay.addLayout(brand_row)
        lay.addSpacing(12)

        self.nav_buttons = []
        self._nav_items = [
            ("◉  Home", "◉", 0),
            ("◎  Customers", "◎", 1),
            ("◈  Body Composition", "◈", 2),
            ("▤  Reports", "▤", 3),
            ("◷  Follow-ups", "◷", 4),
            ("✦  Products", "✦", 5),
            ("◆  Coach Insights", "◆", 6),
            ("⚙  Settings", "⚙", 7),
        ]
        for full_lbl, _short, idx in self._nav_items:
            btn = QPushButton(full_lbl)
            btn.setCheckable(True)
            btn.setProperty("class", "NavItem")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, i=idx: self._select_page(i))
            lay.addWidget(btn)
            self.nav_buttons.append(btn)
        self.nav_buttons[0].setChecked(True)

        lay.addStretch()

        self.rail_coach_card = QFrame()
        self.rail_coach_card.setProperty("class", "CoachPanel")
        rc_lay = QVBoxLayout(self.rail_coach_card)
        rc_lay.setContentsMargins(12, 10, 12, 10)
        self.rail_coach_lbl = QLabel(f"<b>Coach</b><br><span style='color:{TEXT_LIGHT_MUTED};font-size:11px;'>Assistant Mode</span>")
        rc_lay.addWidget(self.rail_coach_lbl)
        lay.addWidget(self.rail_coach_card)
        return rail

    def _toggle_rail(self):
        self._rail_collapsed = not self._rail_collapsed
        if self._rail_collapsed:
            self.nav_rail.setFixedWidth(74)
            self.brand_lbl.setVisible(False)
            self.rail_coach_card.setVisible(False)
            self.collapse_btn.setText("»")
            for btn, (_, short, _) in zip(self.nav_buttons, self._nav_items):
                btn.setText(short)
        else:
            self.nav_rail.setFixedWidth(222)
            self.brand_lbl.setVisible(True)
            self.rail_coach_card.setVisible(True)
            self.collapse_btn.setText("«")
            for btn, (full_lbl, _, _) in zip(self.nav_buttons, self._nav_items):
                btn.setText(full_lbl)

    # ── Page 0: JARVIS-Focused Blue & Gold Home ──────────────────────────────
    def _build_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        upper = QHBoxLayout()
        upper.setSpacing(14)

        # Center Hero: Greeting + Large Mascot + Layered Blue/Gold Halo
        hero_card = QFrame()
        hero_card.setProperty("class", "HeroShell")
        hero_lay = QVBoxLayout(hero_card)
        hero_lay.setContentsMargins(24, 20, 24, 16)

        self.hero_greeting = QLabel(
            f"<div style='font-size:25px; font-weight:700; color:{TEXT_LIGHT};'>Ready when you are, Coach.</div>"
            f"<div style='font-size:13px; color:{AQUA_TEAL}; margin-top:2px;'>Ready to move your customers forward?</div>"
        )
        hero_lay.addWidget(self.hero_greeting)

        hero_lay.addStretch(1)
        self.mascot = HerbaMascotWidget(size=290)
        m_wrap = QHBoxLayout()
        m_wrap.addStretch()
        m_wrap.addWidget(self.mascot)
        m_wrap.addStretch()
        hero_lay.addLayout(m_wrap)

        self.confirm_frame = QFrame()
        self.confirm_frame.setStyleSheet(
            f"background:{DARK_SHELL}; border:1.5px solid {AQUA_TEAL}; border-radius:10px; padding:8px;"
        )
        cf_lay = QHBoxLayout(self.confirm_frame)
        self.confirm_label = QLabel("Confirmation required")
        cf_yes = QPushButton("Confirm")
        cf_yes.setProperty("class", "GradientBtn")
        cf_yes.clicked.connect(self._on_confirm_accepted)
        cf_no = QPushButton("Cancel")
        cf_no.setProperty("class", "ChipBtn")
        cf_no.clicked.connect(self._hide_inline_confirm)
        cf_lay.addWidget(self.confirm_label, stretch=1)
        cf_lay.addWidget(cf_yes)
        cf_lay.addWidget(cf_no)
        self.confirm_frame.setVisible(False)
        hero_lay.addWidget(self.confirm_frame)
        hero_lay.addStretch(1)

        upper.addWidget(hero_card, stretch=1)

        # Right-Side Compact Midnight-Blue Coach Panel
        right_card = QFrame()
        right_card.setProperty("class", "CoachPanel")
        right_card.setFixedWidth(288)
        r_lay = QVBoxLayout(right_card)
        r_lay.setContentsMargins(16, 16, 16, 16)
        r_lay.setSpacing(10)

        self.hdr_coach = QLabel(f"<b style='font-size:16px; color:{TEXT_LIGHT};'>Coach</b>")
        self.hdr_time = QLabel("")
        self.hdr_time.setStyleSheet(f"color:{TEXT_LIGHT_MUTED}; font-size:12px;")
        r_lay.addWidget(self.hdr_coach)
        r_lay.addWidget(self.hdr_time)

        mode_row = QHBoxLayout()
        self.mode_btn_assistant = QPushButton("Assistant")
        self.mode_btn_assistant.setCheckable(True)
        self.mode_btn_assistant.setChecked(True)
        self.mode_btn_assistant.setProperty("class", "ChipBtn")
        self.mode_btn_assistant.clicked.connect(lambda: self.switch_mode("Assistant Mode"))

        self.mode_btn_coach = QPushButton("Coach Mode")
        self.mode_btn_coach.setCheckable(True)
        self.mode_btn_coach.setProperty("class", "ChipBtn")
        self.mode_btn_coach.clicked.connect(lambda: self.switch_mode("Coach Assistant Mode"))
        mode_row.addWidget(self.mode_btn_assistant)
        mode_row.addWidget(self.mode_btn_coach)
        r_lay.addLayout(mode_row)

        self.hdr_readiness = QLabel("● Herba Ready")
        self.hdr_readiness.setStyleSheet(
            f"color:{AQUA_TEAL}; font-weight:700; padding:7px 10px; background:{DARK_SHELL}; "
            f"border-left:3px solid {AQUA_TEAL}; border-radius:8px;"
        )

        # Customer Introduction Mode live privacy & progress panel (hidden in normal Coach Mode)
        self.handoff_panel = QFrame()
        self.handoff_panel.setStyleSheet(
            f"background:{DARK_SHELL}; border:1.5px solid {INDIGO_VIOLET}; border-radius:10px; padding:8px;"
        )
        hp_lay = QVBoxLayout(self.handoff_panel)
        hp_lay.setContentsMargins(8, 8, 8, 8)
        hp_lay.setSpacing(6)
        self.handoff_badge_lbl = QLabel(f"<b style='color:{AQUA_TEAL};'>Customer Introduction Mode</b>")
        self.handoff_details_lbl = QLabel("")
        self.handoff_details_lbl.setWordWrap(True)
        self.handoff_details_lbl.setStyleSheet(f"color:{TEXT_LIGHT}; font-size:11px;")
        self.handoff_review_btn = QPushButton("Review & Save Profile")
        self.handoff_review_btn.setProperty("class", "GradientBtn")
        self.handoff_review_btn.clicked.connect(self._on_review_handoff_profile)
        self.handoff_end_btn = QPushButton("End Handoff → Coach Mode")
        self.handoff_end_btn.setProperty("class", "DarkOutlineBtn")
        self.handoff_end_btn.clicked.connect(self._on_end_customer_handoff)
        hp_lay.addWidget(self.handoff_badge_lbl)
        hp_lay.addWidget(self.handoff_details_lbl)
        hp_lay.addWidget(self.handoff_review_btn)
        hp_lay.addWidget(self.handoff_end_btn)
        self.handoff_panel.setVisible(False)

        # Coach-only customer context (automatically hidden during Customer Introduction Mode for privacy)
        self.coach_context_container = QWidget()
        cc_lay = QVBoxLayout(self.coach_context_container)
        cc_lay.setContentsMargins(0, 0, 0, 0)
        cc_lay.setSpacing(8)
        self.hdr_active_customer = QLabel("Active Customer: None")
        self.hdr_followups = QLabel("Follow-ups due today: 0")
        self.hdr_attention = QLabel("Needing attention: 0")
        for lbl in (self.hdr_active_customer, self.hdr_followups, self.hdr_attention):
            lbl.setWordWrap(True)
            lbl.setStyleSheet(f"background:{DARK_SHELL}; color:{TEXT_LIGHT}; padding:8px 10px; border-radius:8px;")
        cc_lay.addWidget(self.hdr_active_customer)
        cc_lay.addWidget(self.hdr_followups)
        cc_lay.addWidget(self.hdr_attention)

        r_lay.addWidget(self.hdr_readiness)
        r_lay.addWidget(self.handoff_panel)
        r_lay.addWidget(self.coach_context_container)

        handoff_btns = QHBoxLayout()
        intro_btn = QPushButton("Introduce Customer")
        intro_btn.setProperty("class", "ChipBtn")
        intro_btn.clicked.connect(self._on_start_customer_intro)
        fu_btn = QPushButton("Existing Follow-up")
        fu_btn.setProperty("class", "ChipBtn")
        fu_btn.clicked.connect(self._on_start_existing_followup)
        handoff_btns.addWidget(intro_btn)
        handoff_btns.addWidget(fu_btn)
        r_lay.addLayout(handoff_btns)

        r_lay.addStretch()
        self.quick_add_btn = QPushButton("+ Add Customer")
        self.quick_add_btn.setProperty("class", "GradientBtn")
        self.quick_add_btn.clicked.connect(self._on_add_customer)
        r_lay.addWidget(self.quick_add_btn)

        settings_btn = QPushButton("API Key, Usage & Settings")
        settings_btn.setProperty("class", "DarkOutlineBtn")
        settings_btn.clicked.connect(lambda: self._select_page(7))
        r_lay.addWidget(settings_btn)

        upper.addWidget(right_card)
        layout.addLayout(upper, stretch=3)

        # Bottom Advanced Command Bar (with subtle gold connecting accent line)
        cmd_card = QFrame()
        cmd_card.setProperty("class", "CommandBar")
        cmd_lay = QVBoxLayout(cmd_card)
        cmd_lay.setContentsMargins(16, 10, 16, 12)
        cmd_lay.setSpacing(9)

        accent_line = QFrame()
        accent_line.setFixedHeight(2)
        accent_line.setStyleSheet(
            f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            f"stop:0 {INDIGO_VIOLET}, stop:0.45 {CERULEAN_BLUE}, stop:1 {AQUA_TEAL}); border:none;"
        )
        cmd_lay.addWidget(accent_line)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setMinimumHeight(105)
        self.transcript.setMaximumHeight(160)
        self.transcript.setStyleSheet(f"background:{DARK_SHELL}; border:1px solid rgba(174, 195, 176, 0.30); border-radius:10px; color:{TEXT_LIGHT};")
        cmd_lay.addWidget(self.transcript)

        chips_row = QHBoxLayout()
        for chip_txt, prompt_txt in [
            ("Add customer", "I met a new customer. Help me add them."),
            ("Review today", "Who needs my attention today?"),
            ("Prepare report", "Prepare the latest customer update and report."),
            ("Explain product", "Explain Formula 1 in simple customer-friendly words."),
            ("Find support needs", "Give me today's coaching summary and support needs."),
            ("Show best progress", "Show me the best progress of the week."),
        ]:
            chip = QPushButton(chip_txt)
            chip.setProperty("class", "ChipBtn")
            chip.clicked.connect(lambda _, t=prompt_txt: self._send_message(t))
            chips_row.addWidget(chip)
        chips_row.addStretch()
        self.tool_status_lbl = QLabel("")
        self.tool_status_lbl.setStyleSheet(f"color:{AQUA_TEAL}; font-size:12px; font-weight:600;")
        chips_row.addWidget(self.tool_status_lbl)
        cmd_lay.addLayout(chips_row)

        # Attachment preview pill (hidden until an image is attached)
        self.attach_bar = QFrame()
        self.attach_bar.setStyleSheet(
            f"background:{DARK_SHELL}; border:1px solid {AQUA_TEAL}; border-radius:8px; padding:3px 8px;"
        )
        ab_lay = QHBoxLayout(self.attach_bar)
        ab_lay.setContentsMargins(6, 2, 6, 2)
        self.attach_lbl = QLabel("")
        self.attach_lbl.setStyleSheet(f"color:{AQUA_TEAL}; font-size:12px; font-weight:600;")
        clear_att = QPushButton("✕")
        clear_att.setFixedSize(22, 22)
        clear_att.setProperty("class", "ChipBtn")
        clear_att.setToolTip("Remove attached image")
        clear_att.clicked.connect(self._clear_attachment)
        ab_lay.addWidget(self.attach_lbl, stretch=1)
        ab_lay.addWidget(clear_att)
        self.attach_bar.setVisible(False)
        cmd_lay.addWidget(self.attach_bar)

        input_row = QHBoxLayout()
        self.attach_btn = QPushButton("📎 Attach Image")
        self.attach_btn.setProperty("class", "DarkOutlineBtn")
        self.attach_btn.setToolTip("Attach an image or body-composition screenshot")
        self.attach_btn.clicked.connect(self._on_attach_screenshot)

        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText("Ask Herba by text or voice — e.g. 'Prepare Ravi's update for today'...")
        self.chat_input.setMinimumHeight(40)
        self.chat_input.returnPressed.connect(lambda: self._send_message())

        self.send_btn = QPushButton("Send")
        self.send_btn.setProperty("class", "GradientBtn")
        self.send_btn.setMinimumHeight(40)
        self.send_btn.clicked.connect(lambda: self._send_message())

        self.mic_btn = QPushButton("🎙 Start Voice")
        self.mic_btn.setProperty("class", "PrimaryCobaltBtn")
        self.mic_btn.setMinimumHeight(40)
        self.mic_btn.clicked.connect(self._toggle_voice_session)

        self.mute_btn = QPushButton("🔇 Mute")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setProperty("class", "DarkOutlineBtn")
        self.mute_btn.setMinimumHeight(40)
        self.mute_btn.setToolTip("Mute / Unmute microphone [F4]")
        self.mute_btn.clicked.connect(self._on_toggle_mute)

        self.interrupt_btn = QPushButton("✋ Interrupt")
        self.interrupt_btn.setProperty("class", "DarkOutlineBtn")
        self.interrupt_btn.setMinimumHeight(40)
        self.interrupt_btn.setToolTip("Stop Herba mid-speech or cancel current turn [Esc]")
        self.interrupt_btn.clicked.connect(self._on_interrupt)

        input_row.addWidget(self.attach_btn)
        input_row.addWidget(self.chat_input, stretch=1)
        input_row.addWidget(self.send_btn)
        input_row.addWidget(self.mic_btn)
        input_row.addWidget(self.mute_btn)
        input_row.addWidget(self.interrupt_btn)
        cmd_lay.addLayout(input_row)

        layout.addWidget(cmd_card, stretch=2)
        return page

    # ── Inner Page Helper ────────────────────────────────────────────────────
    @staticmethod
    def _make_inner_page(title: str) -> tuple[QWidget, QVBoxLayout, QHBoxLayout]:
        page = QWidget()
        page.setProperty("class", "InnerPage")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(14)

        hdr = QHBoxLayout()
        hdr.addWidget(QLabel(f"<span style='font-size:26px; font-weight:700; color:{DEEP_TEXT};'>{title}</span>"))
        hdr.addStretch()
        lay.addLayout(hdr)
        return page, lay, hdr

    def _build_customers_page(self) -> QWidget:
        page, lay, hdr = self._make_inner_page("Customers")

        ask_btn = QPushButton("Ask Herba")
        ask_btn.setProperty("class", "GradientBtn")
        ask_btn.clicked.connect(self._ask_herba_about_customer)
        edit_btn = QPushButton("Edit Selected")
        edit_btn.setProperty("class", "OutlineBtn")
        edit_btn.clicked.connect(self._on_edit_customer)
        add_btn = QPushButton("+ Add Customer")
        add_btn.setProperty("class", "PrimaryCobaltBtn")
        add_btn.clicked.connect(self._on_add_customer)
        del_btn = QPushButton("Delete Selected")
        del_btn.setProperty("class", "OutlineBtn")
        del_btn.clicked.connect(self._on_delete_customer)
        hdr.addWidget(ask_btn)
        hdr.addWidget(edit_btn)
        hdr.addWidget(add_btn)
        hdr.addWidget(del_btn)

        self.customer_search = QLineEdit()
        self.customer_search.setProperty("class", "LightInput")
        self.customer_search.setPlaceholderText("Search by name, email, phone, or goal...")
        self.customer_search.textChanged.connect(self.refresh_customer_list)
        lay.addWidget(self.customer_search)

        self.customer_list = QListWidget()
        self.customer_list.setSpacing(8)
        self.customer_list.itemClicked.connect(self._on_customer_selected)
        self.customer_list.itemDoubleClicked.connect(lambda item: (self._on_customer_selected(item), self._select_page(2)))
        lay.addWidget(self.customer_list, stretch=1)
        return page

    # ── Page 2: Body Composition (Clean 4-Column Cards + Light Viewport) ─────
    def _build_body_comp_page(self) -> QWidget:
        page, lay, top = self._make_inner_page("Body Composition")

        self.bc_customer_combo = QComboBox()
        self.bc_customer_combo.setProperty("class", "LightInput")
        self.bc_customer_combo.currentIndexChanged.connect(self._on_bc_customer_changed)

        ext_btn = QPushButton("Extract from Screenshot")
        ext_btn.setProperty("class", "OutlineBtn")
        ext_btn.clicked.connect(self._on_extract_screenshot)
        add_btn = QPushButton("+ Add Reading")
        add_btn.setProperty("class", "GradientBtn")
        add_btn.clicked.connect(self._on_add_reading)
        top.addWidget(self.bc_customer_combo)
        top.addWidget(ext_btn)
        top.addWidget(add_btn)

        # Strong Hero Card
        self.bc_hero = QFrame()
        self.bc_hero.setProperty("class", "GradientHeroCard")
        hero_lay = QVBoxLayout(self.bc_hero)
        hero_lay.setContentsMargins(22, 18, 22, 18)
        self.bc_hero_lbl = QLabel(
            f"<b style='font-size:16px; color:{TEXT_LIGHT};'>Select a customer to view body-composition progress.</b>"
        )
        self.bc_hero_lbl.setWordWrap(True)
        hero_lay.addWidget(self.bc_hero_lbl)
        lay.addWidget(self.bc_hero)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setStyleSheet("background-color: #F2F6EE;")
        self.bc_grid_container = QWidget()
        self.bc_grid_container.setStyleSheet("background-color: #F2F6EE;")
        self.bc_grid = QGridLayout(self.bc_grid_container)
        self.bc_grid.setSpacing(10)
        self.bc_grid.setContentsMargins(2, 4, 2, 4)
        scroll.setWidget(self.bc_grid_container)
        lay.addWidget(scroll, stretch=1)
        return page

    # ── Page 3: Reports Workspace ────────────────────────────────────────────
    def _build_reports_page(self) -> QWidget:
        page, lay, top = self._make_inner_page("Reports & Wellness Summary")

        self.report_customer_combo = QComboBox()
        self.report_customer_combo.setProperty("class", "LightInput")
        self.report_customer_combo.currentIndexChanged.connect(self._on_report_customer_changed)

        self.report_reading_combo = QComboBox()
        self.report_reading_combo.setProperty("class", "LightInput")
        self.report_reading_combo.setMinimumWidth(145)
        self.report_reading_combo.currentIndexChanged.connect(self._refresh_report_preview_only)

        self.report_type_combo = QComboBox()
        self.report_type_combo.setProperty("class", "LightInput")
        self.report_type_combo.addItems(["Body Composition Summary (PDF)", "Best Progress Certificate (PDF)"])

        gen_btn = QPushButton("Export PDF")
        gen_btn.setProperty("class", "PrimaryCobaltBtn")
        gen_btn.clicked.connect(self._on_generate_selected_report)

        img_btn = QPushButton("Export Image")
        img_btn.setProperty("class", "OutlineBtn")
        img_btn.clicked.connect(self._on_export_report_image)

        email_btn = QPushButton("Preview & Email")
        email_btn.setProperty("class", "GradientBtn")
        email_btn.clicked.connect(self._on_draft_email)

        top.addWidget(self.report_customer_combo)
        top.addWidget(self.report_reading_combo)
        top.addWidget(self.report_type_combo)
        top.addWidget(gen_btn)
        top.addWidget(img_btn)
        top.addWidget(email_btn)

        # Wellness formula & macro assumptions bar
        calc_bar = QFrame()
        calc_bar.setProperty("class", "LightCard")
        cb_lay = QHBoxLayout(calc_bar)
        cb_lay.setContentsMargins(12, 8, 12, 8)
        cb_lay.setSpacing(10)

        lbl_act = QLabel("Activity:")
        lbl_act.setStyleSheet(f"color:{DEEP_TEXT}; font-weight:600; font-size:12px;")
        self.report_activity_combo = QComboBox()
        self.report_activity_combo.setProperty("class", "LightInput")
        self.report_activity_combo.addItem("Not specified", "")
        for key, (desc, _factor) in ACTIVITY_FACTORS.items():
            self.report_activity_combo.addItem(desc.split("(")[0].strip(), key)
        self.report_activity_combo.setCurrentIndex(2)
        self.report_activity_combo.currentIndexChanged.connect(self._refresh_report_preview_only)

        lbl_goal = QLabel("Goal:")
        lbl_goal.setStyleSheet(f"color:{DEEP_TEXT}; font-weight:600; font-size:12px;")
        self.report_goal_combo = QComboBox()
        self.report_goal_combo.setProperty("class", "LightInput")
        for key, (desc, _mult) in GOAL_MULTIPLIERS.items():
            self.report_goal_combo.addItem(desc.split("(")[0].strip(), key)
        self.report_goal_combo.currentIndexChanged.connect(self._refresh_report_preview_only)

        lbl_prot = QLabel("Protein g/kg:")
        lbl_prot.setStyleSheet(f"color:{DEEP_TEXT}; font-weight:600; font-size:12px;")
        self.report_protein_spin = QDoubleSpinBox()
        self.report_protein_spin.setRange(0.8, 2.6)
        self.report_protein_spin.setSingleStep(0.1)
        self.report_protein_spin.setValue(1.6)
        self.report_protein_spin.setStyleSheet(f"background:{WHITE_CARD}; color:{DEEP_TEXT}; border:1px solid {SOFT_BORDER}; border-radius:6px; padding:4px 8px;")
        self.report_protein_spin.valueChanged.connect(self._refresh_report_preview_only)

        self.report_note_edit = QLineEdit()
        self.report_note_edit.setProperty("class", "LightInput")
        self.report_note_edit.setPlaceholderText("Optional coach note to include in report...")
        self.report_note_edit.textChanged.connect(self._refresh_report_preview_only)

        cb_lay.addWidget(lbl_act)
        cb_lay.addWidget(self.report_activity_combo)
        cb_lay.addWidget(lbl_goal)
        cb_lay.addWidget(self.report_goal_combo)
        cb_lay.addWidget(lbl_prot)
        cb_lay.addWidget(self.report_protein_spin)
        cb_lay.addWidget(self.report_note_edit, stretch=1)
        lay.addWidget(calc_bar)

        # Live PyQt6 trend strip
        chart_row = QHBoxLayout()
        chart_row.setSpacing(10)
        self.weight_chart_widget = MiniLineChartWidget("Weight Trend", "kg", stroke=SLATE_COBALT)
        self.fat_chart_widget = MiniLineChartWidget("Body Fat Trend", "%", stroke=INDIGO_VIOLET)
        chart_row.addWidget(self.weight_chart_widget, stretch=1)
        chart_row.addWidget(self.fat_chart_widget, stretch=1)
        lay.addLayout(chart_row)

        self.report_preview = QTextEdit()
        self.report_preview.setReadOnly(True)
        self.report_preview.setProperty("class", "LightInput")
        lay.addWidget(self.report_preview, stretch=3)

        saved_hdr = QLabel(f"<b style='color:{DEEP_TEXT}; font-size:13px;'>Saved Reports, Images & Certificates</b> <span style='color:{MUTED_TEXT}; font-size:12px;'>(click to preview, double-click to open)</span>")
        lay.addWidget(saved_hdr)
        self.reports_list = QListWidget()
        self.reports_list.setMaximumHeight(120)
        self.reports_list.setStyleSheet(f"background:{WHITE_CARD}; border:1px solid {SOFT_BORDER}; border-radius:10px; padding:4px; color:{DEEP_TEXT};")
        self.reports_list.itemClicked.connect(self._on_report_file_clicked)
        self.reports_list.itemDoubleClicked.connect(self._on_report_file_open)
        lay.addWidget(self.reports_list, stretch=1)
        return page

    # ── Page 4: Follow-ups ───────────────────────────────────────────────────
    def _build_followups_page(self) -> QWidget:
        page, lay, top = self._make_inner_page("Follow-ups")

        sched = QPushButton("+ Schedule Follow-up")
        sched.setProperty("class", "PrimaryCobaltBtn")
        sched.clicked.connect(self._on_schedule_followup)
        done = QPushButton("Mark Completed")
        done.setProperty("class", "GradientBtn")
        done.clicked.connect(self._on_complete_followup)
        top.addWidget(sched)
        top.addWidget(done)

        card = QFrame()
        card.setProperty("class", "LightCard")
        c_lay = QVBoxLayout(card)
        self.followups_list = QListWidget()
        self.followups_list.setStyleSheet(f"color:{DEEP_TEXT};")
        c_lay.addWidget(self.followups_list)
        lay.addWidget(card, stretch=1)
        return page

    # ── Page 5: Products ─────────────────────────────────────────────────────
    def _build_products_page(self) -> QWidget:
        page, lay, top = self._make_inner_page("Herbalife Product Intelligence")

        add_p = QPushButton("+ Add Product")
        add_p.setProperty("class", "PrimaryCobaltBtn")
        add_p.clicked.connect(self._on_add_product)
        edit_p = QPushButton("Edit Selected")
        edit_p.setProperty("class", "OutlineBtn")
        edit_p.clicked.connect(self._on_edit_product)
        cat_btn = QPushButton("Search Catalog PDFs")
        cat_btn.setProperty("class", "GradientBtn")
        cat_btn.clicked.connect(self._on_search_catalog_ui)
        top.addWidget(cat_btn)
        top.addWidget(add_p)
        top.addWidget(edit_p)

        search_row = QHBoxLayout()
        self.product_search = QLineEdit()
        self.product_search.setProperty("class", "LightInput")
        self.product_search.setPlaceholderText("Search Herbalife catalog & verified KB (e.g., Formula 1, Protein, Aloe, Tea)...")
        self.product_search.textChanged.connect(self.refresh_products)
        self.product_style = QComboBox()
        self.product_style.setProperty("class", "LightInput")
        self.product_style.addItems(["coach", "customer"])
        self.product_style.currentTextChanged.connect(self._on_product_selected)
        search_row.addWidget(self.product_search, stretch=1)
        lbl = QLabel("View Style:")
        lbl.setStyleSheet(f"color:{DEEP_TEXT}; font-weight:600;")
        search_row.addWidget(lbl)
        search_row.addWidget(self.product_style)
        lay.addLayout(search_row)

        # Category filter chips
        self.selected_product_category = "All"
        self.product_cat_scroll = QScrollArea()
        self.product_cat_scroll.setWidgetResizable(True)
        self.product_cat_scroll.setMaximumHeight(44)
        self.product_cat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.product_cat_scroll.viewport().setStyleSheet("background: transparent;")
        self.product_cat_container = QWidget()
        self.product_cat_container.setStyleSheet("background: transparent;")
        self.product_cat_row = QHBoxLayout(self.product_cat_container)
        self.product_cat_row.setContentsMargins(0, 2, 0, 2)
        self.product_cat_row.setSpacing(6)
        self.product_cat_scroll.setWidget(self.product_cat_container)
        lay.addWidget(self.product_cat_scroll)

        split = QHBoxLayout()
        split.setSpacing(12)

        left_card = QFrame()
        left_card.setProperty("class", "LightCard")
        l_lay = QVBoxLayout(left_card)
        l_lay.setContentsMargins(8, 8, 8, 8)
        self.product_list = QListWidget()
        self.product_list.setStyleSheet(f"color:{DEEP_TEXT}; border:none; background:transparent;")
        self.product_list.setSpacing(4)
        self.product_list.itemClicked.connect(self._on_product_selected)
        l_lay.addWidget(self.product_list)

        right_card = QFrame()
        right_card.setProperty("class", "LightCard")
        r_lay = QVBoxLayout(right_card)
        r_lay.setContentsMargins(12, 10, 12, 10)
        r_lay.setSpacing(8)

        action_bar = QHBoxLayout()
        btn_exp_coach = QPushButton("Explain to Coach")
        btn_exp_coach.setProperty("class", "OutlineBtn")
        btn_exp_coach.clicked.connect(lambda: self._explain_selected_product("coach"))
        btn_exp_cust = QPushButton("Explain to Customer")
        btn_exp_cust.setProperty("class", "OutlineBtn")
        btn_exp_cust.clicked.connect(lambda: self._explain_selected_product("customer"))
        btn_ask = QPushButton("Ask Herba")
        btn_ask.setProperty("class", "PrimaryCobaltBtn")
        btn_ask.clicked.connect(self._on_ask_herba_about_product)
        action_bar.addWidget(btn_exp_coach)
        action_bar.addWidget(btn_exp_cust)
        action_bar.addWidget(btn_ask)
        action_bar.addStretch()
        r_lay.addLayout(action_bar)

        self.product_detail = QTextEdit()
        self.product_detail.setReadOnly(True)
        self.product_detail.setStyleSheet(f"color:{DEEP_TEXT}; border:none; background:transparent; font-size:13px;")
        r_lay.addWidget(self.product_detail, stretch=1)

        split.addWidget(left_card, stretch=2)
        split.addWidget(right_card, stretch=3)
        lay.addLayout(split, stretch=1)
        return page

    # ── Page 6: Coach Insights ───────────────────────────────────────────────
    def _build_insights_page(self) -> QWidget:
        page, lay, hdr = self._make_inner_page("Coach Insights")

        brief_btn = QPushButton("Ask Herba for Briefing")
        brief_btn.setProperty("class", "OutlineBtn")
        brief_btn.clicked.connect(lambda: (self._select_page(0), self._send_message("Give me today's coaching summary and follow-up plan.")))
        cert_btn = QPushButton("Create Best-Progress Certificate")
        cert_btn.setProperty("class", "GradientBtn")
        cert_btn.clicked.connect(self._on_create_certificate)
        hdr.addWidget(brief_btn)
        hdr.addWidget(cert_btn)

        self.dash_grid = QGridLayout()
        self.dash_grid.setSpacing(12)
        self.dash_cards = {}
        card_defs = [
            ("active_count", "Active Customers", 0, 0, SLATE_COBALT, 1),
            ("new_count", "New This Week", 0, 1, INDIGO_VIOLET, 1),
            ("follow_ups_due_count", "Follow-ups Due", 0, 2, DEEP_TEXT, 4),
            ("progressing_count", "Progressing", 1, 0, SLATE_COBALT, 1),
            ("needing_attention_count", "Needs Support", 1, 1, ATTN_CORAL, 1),
            ("updated_this_week_count", "Updated This Week", 1, 2, INDIGO_VIOLET, 2),
        ]
        for key, label, r, c, color, target_page in card_defs:
            card = QFrame()
            card.setProperty("class", "LightCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 14, 16, 14)
            lbl = QLabel(label)
            lbl.setStyleSheet(f"color:{MUTED_TEXT}; font-size:13px; font-weight:600;")
            val = QLabel("0")
            val.setStyleSheet(f"font-size:32px; font-weight:800; color:{color};")
            act = QPushButton("Open →")
            act.setProperty("class", "OutlineBtn")
            act.clicked.connect(lambda _, p=target_page: self._select_page(p))
            cl.addWidget(lbl)
            cl.addWidget(val)
            cl.addWidget(act, alignment=Qt.AlignmentFlag.AlignLeft)
            self.dash_grid.addWidget(card, r, c)
            self.dash_cards[key] = val
        lay.addLayout(self.dash_grid)

        self.best_progress_card = QFrame()
        self.best_progress_card.setProperty("class", "GradientHeroCard")
        bp_lay = QVBoxLayout(self.best_progress_card)
        bp_lay.setContentsMargins(20, 18, 20, 18)
        self.best_progress_label = QLabel("★ Best Progress of the Week: Record at least two readings to highlight progress.")
        self.best_progress_label.setStyleSheet(f"font-size:16px; font-weight:700; color:{TEXT_LIGHT};")
        bp_lay.addWidget(self.best_progress_label)
        lay.addWidget(self.best_progress_card)
        lay.addStretch()
        return page

    # ── Page 7: Settings & Backup ────────────────────────────────────────────
    def _build_settings_page(self) -> QWidget:
        page, lay, _ = self._make_inner_page("Engine, API Usage & Settings")

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        s_lay = QVBoxLayout(inner)
        s_lay.setContentsMargins(0, 0, 4, 0)
        s_lay.setSpacing(12)

        # ── Card 0: Conversation Engine & Local/Custom Providers ─────────────
        eng_card = QFrame()
        eng_card.setProperty("class", "LightCard")
        eng_lay = QVBoxLayout(eng_card)
        eng_lay.setContentsMargins(18, 16, 18, 16)
        eng_lay.setSpacing(10)

        eng_hdr = QHBoxLayout()
        eng_hdr.addWidget(QLabel(f"<b style='color:{DEEP_TEXT}; font-size:15px;'>Conversation Engine &amp; Providers</b>"))
        eng_hdr.addStretch()
        self.engine_status_badge = QLabel("Gemini Live")
        self.engine_status_badge.setStyleSheet(
            f"background:#E3EED4; color:{SLATE_COBALT}; border:1px solid {SLATE_COBALT}; "
            "border-radius:10px; padding:4px 10px; font-weight:700; font-size:11px;"
        )
        eng_hdr.addWidget(self.engine_status_badge)
        eng_lay.addLayout(eng_hdr)

        eng_form = QFormLayout()
        self.engine_mode_combo = QComboBox()
        self.engine_mode_combo.setProperty("class", "LightInput")
        self.engine_mode_combo.addItem("Gemini Live (Cloud API)", "gemini")
        self.engine_mode_combo.addItem("My Own Setup (Local Ollama / Custom Pipeline)", "pipeline")

        self.llm_provider_combo = QComboBox()
        self.llm_provider_combo.setProperty("class", "LightInput")
        self.llm_provider_combo.addItem("(None / Use Gemini only)", "")
        self.stt_provider_combo = QComboBox()
        self.stt_provider_combo.setProperty("class", "LightInput")
        self.stt_provider_combo.addItem("(None / Text only)", "")
        self.tts_provider_combo = QComboBox()
        self.tts_provider_combo.setProperty("class", "LightInput")
        self.tts_provider_combo.addItem("(None / Silent)", "")

        self._populate_provider_dropdowns()

        self.llm_base_url_edit = QLineEdit()
        self.llm_base_url_edit.setProperty("class", "LightInput")
        self.llm_base_url_edit.setPlaceholderText("e.g. http://127.0.0.1:11434/v1 (auto-filled for presets)")

        model_row = QHBoxLayout()
        self.llm_model_edit = QLineEdit()
        self.llm_model_edit.setProperty("class", "LightInput")
        self.llm_model_edit.setPlaceholderText("e.g. qwen3:8b, llama3.2, gpt-4o-mini...")
        fetch_m_btn = QPushButton("Fetch Models")
        fetch_m_btn.setProperty("class", "OutlineBtn")
        fetch_m_btn.clicked.connect(self._on_fetch_provider_models)
        model_row.addWidget(self.llm_model_edit, stretch=1)
        model_row.addWidget(fetch_m_btn)

        self.llm_api_key_edit = QLineEdit()
        self.llm_api_key_edit.setProperty("class", "LightInput")
        self.llm_api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.llm_api_key_edit.setPlaceholderText("Optional for Ollama/LM Studio; required for hosted OpenAI/Groq/DeepSeek")

        self.sidecar_first_cb = QCheckBox("Prefer local/custom LLM first for chat & tool calls (keep reasoning local)")

        self.llm_provider_combo.currentIndexChanged.connect(self._on_llm_provider_changed)

        eng_form.addRow("Engine Mode:", self.engine_mode_combo)
        eng_form.addRow("Thinking (LLM):", self.llm_provider_combo)
        eng_form.addRow("LLM Base URL:", self.llm_base_url_edit)
        eng_form.addRow("LLM Model:", model_row)
        eng_form.addRow("Provider Key:", self.llm_api_key_edit)
        eng_form.addRow("Hearing (STT):", self.stt_provider_combo)
        eng_form.addRow("Speaking (TTS):", self.tts_provider_combo)
        eng_lay.addLayout(eng_form)
        eng_lay.addWidget(self.sidecar_first_cb)

        eng_btn_row = QHBoxLayout()
        apply_eng_btn = QPushButton("Apply Engine & Providers")
        apply_eng_btn.setProperty("class", "PrimaryCobaltBtn")
        apply_eng_btn.clicked.connect(self._on_apply_engine_providers)
        eng_btn_row.addWidget(apply_eng_btn)
        eng_btn_row.addStretch()
        eng_lay.addLayout(eng_btn_row)
        s_lay.addWidget(eng_card)

        self._load_engine_provider_fields()

        # ── Card 1: Gemini API Key & Usage Details ───────────────────────────
        api_card = QFrame()
        api_card.setProperty("class", "LightCard")
        api_lay = QVBoxLayout(api_card)
        api_lay.setContentsMargins(18, 16, 18, 16)
        api_lay.setSpacing(10)

        api_hdr_row = QHBoxLayout()
        api_hdr_row.addWidget(QLabel(f"<b style='color:{DEEP_TEXT}; font-size:15px;'>Gemini API Key &amp; Usage Details</b>"))
        api_hdr_row.addStretch()
        self.api_status_badge = QLabel("Checking...")
        self.api_status_badge.setStyleSheet(
            f"background:#F2F6EE; color:{SLATE_COBALT}; border:1px solid {SLATE_COBALT}; "
            "border-radius:10px; padding:4px 10px; font-weight:700; font-size:11px;"
        )
        api_hdr_row.addWidget(self.api_status_badge)
        api_lay.addLayout(api_hdr_row)

        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setProperty("class", "LightInput")
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("Paste your Google Gemini API key (AIza...) to connect Herba AI...")

        self.api_show_btn = QPushButton("Show")
        self.api_show_btn.setProperty("class", "OutlineBtn")
        self.api_show_btn.setCheckable(True)
        self.api_show_btn.toggled.connect(
            lambda checked: (
                self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password),
                self.api_show_btn.setText("Hide" if checked else "Show"),
            )
        )
        update_api_btn = QPushButton("Update API Key")
        update_api_btn.setProperty("class", "PrimaryCobaltBtn")
        update_api_btn.clicked.connect(self._on_update_api_key)

        test_api_btn = QPushButton("Test API")
        test_api_btn.setProperty("class", "GradientBtn")
        test_api_btn.clicked.connect(self._on_test_api_connection)

        clear_api_btn = QPushButton("Clear Key")
        clear_api_btn.setProperty("class", "OutlineBtn")
        clear_api_btn.clicked.connect(self._on_clear_api_key)

        key_row.addWidget(self.api_key_edit, stretch=1)
        key_row.addWidget(self.api_show_btn)
        key_row.addWidget(update_api_btn)
        key_row.addWidget(test_api_btn)
        key_row.addWidget(clear_api_btn)
        api_lay.addLayout(key_row)

        self.api_usage_details_lbl = QLabel("")
        self.api_usage_details_lbl.setWordWrap(True)
        self.api_usage_details_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.api_usage_details_lbl.setStyleSheet(
            f"background:#FAFBF8; border:1px solid {SOFT_BORDER}; border-radius:8px; "
            f"padding:10px 12px; color:{DEEP_TEXT}; font-size:12px;"
        )
        api_lay.addWidget(self.api_usage_details_lbl)

        usage_btns = QHBoxLayout()
        ref_stats = QPushButton("Refresh Usage Details")
        ref_stats.setProperty("class", "OutlineBtn")
        ref_stats.clicked.connect(self.refresh_api_usage_panel)
        rst_stats = QPushButton("Reset Usage Counters")
        rst_stats.setProperty("class", "OutlineBtn")
        rst_stats.clicked.connect(self._on_reset_api_usage)
        usage_btns.addWidget(ref_stats)
        usage_btns.addWidget(rst_stats)
        usage_btns.addStretch()
        api_lay.addLayout(usage_btns)
        s_lay.addWidget(api_card)

        card = QFrame()
        card.setProperty("class", "LightCard")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(18, 16, 18, 16)

        coach = self.repo.get_coach()
        form = QFormLayout()
        self.coach_name_edit = QLineEdit(coach.name)
        self.coach_email_edit = QLineEdit(coach.email)
        self.coach_biz_edit = QLineEdit(coach.business_name)
        for e in (self.coach_name_edit, self.coach_email_edit, self.coach_biz_edit):
            e.setProperty("class", "LightInput")
        form.addRow("Coach Name:", self.coach_name_edit)
        form.addRow("Coach Email:", self.coach_email_edit)
        form.addRow("Business Name:", self.coach_biz_edit)
        c_lay.addLayout(form)

        save_btn = QPushButton("Save Coach Profile")
        save_btn.setProperty("class", "PrimaryCobaltBtn")
        save_btn.clicked.connect(self._on_save_coach)
        c_lay.addWidget(save_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        s_lay.addWidget(card)

        bak_card = QFrame()
        bak_card.setProperty("class", "LightCard")
        b_lay = QHBoxLayout(bak_card)
        b_lay.setContentsMargins(18, 16, 18, 16)
        for label, cb in [
            ("Export SQLite Backup", self._on_export_db),
            ("Export JSON Snapshot", self._on_export_json),
            ("Restore SQLite Backup", self._on_restore_db),
        ]:
            btn = QPushButton(label)
            btn.setProperty("class", "OutlineBtn")
            btn.clicked.connect(cb)
            b_lay.addWidget(btn)
        s_lay.addWidget(bak_card)

        art_card = QFrame()
        art_card.setProperty("class", "LightCard")
        a_lay = QVBoxLayout(art_card)
        a_lay.setContentsMargins(18, 14, 18, 14)
        a_top = QHBoxLayout()
        a_top.addWidget(QLabel(f"<b style='color:{DEEP_TEXT}; font-size:14px;'>Artifacts Knowledge Base (Herbalife PDFs &amp; Docs)</b>"))
        a_top.addStretch()
        reidx_btn = QPushButton("Re-index Artifacts Folder")
        reidx_btn.setProperty("class", "GradientBtn")
        reidx_btn.clicked.connect(self._on_reindex_artifacts)
        a_top.addWidget(reidx_btn)
        a_lay.addLayout(a_top)
        self.artifacts_list = QListWidget()
        self.artifacts_list.setMaximumHeight(120)
        self.artifacts_list.setStyleSheet(f"color:{DEEP_TEXT};")
        a_lay.addWidget(self.artifacts_list)
        s_lay.addWidget(art_card)
        s_lay.addStretch()

        scroll.setWidget(inner)
        lay.addWidget(scroll, stretch=1)
        return page

    # ── Navigation, Mode & Brain ─────────────────────────────────────────────
    def switch_mode(self, mode: str):
        self.current_mode = mode
        self.mode_btn_assistant.setChecked(mode == "Assistant Mode")
        self.mode_btn_coach.setChecked(mode == "Coach Assistant Mode")
        self.refresh_status_header()

    def _select_page(self, index: int):
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)
        self.stack.setCurrentIndex(index)
        self.refresh_all()

    def _ask_herba_about_customer(self):
        c = self.selected_customer
        if not c:
            item = self.customer_list.currentItem()
            if item:
                c = self.repo.get_customer(item.data(Qt.ItemDataRole.UserRole))
                self.selected_customer = c
        if not c:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        self._select_page(0)
        self._send_message(f"Review {c.name}'s latest reading, notes, and suggest the next step.")

    def _on_attach_screenshot(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Attach Image or Body-Composition Screenshot",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path:
            self.attached_image_path = path
            self.voice_bridge.current_file = path
            self.attach_lbl.setText(f"📎 Attached image: {Path(path).name}")
            self.attach_bar.setVisible(True)
            self.tool_status_lbl.setText(f"Image ready: {Path(path).name}")

    def _clear_attachment(self):
        self.attached_image_path = None
        self.voice_bridge.current_file = None
        self.attach_bar.setVisible(False)
        self.tool_status_lbl.setText("")

    def _send_message(self, preset_text: Optional[str] = None):
        text = (preset_text if preset_text is not None else self.chat_input.text()).strip()
        if not text:
            return
        if preset_text is None:
            self.chat_input.clear()

        img_note = f" <i>[Image: {Path(self.attached_image_path).name}]</i>" if self.attached_image_path else ""
        self.transcript.append(f"\n<span style='color:{TEXT_LIGHT_MUTED};'><b>You:</b></span> {text}{img_note}")
        if self.voice_bridge.send_text_to_live(text):
            self._clear_attachment()
            return

        img_path = self.attached_image_path
        self._clear_attachment()
        active_name = self.selected_customer.name if self.selected_customer else ""

        def _worker():
            res = self.brain.ask(
                user_text=text,
                mode=self.current_mode,
                active_customer_name=active_name,
                image_path=img_path,
                on_status=lambda st, dt: self._brain_status_sig.emit(st, dt),
            )
            self._brain_reply_sig.emit(res)

        threading.Thread(target=_worker, daemon=True, name="herba-brain").start()

    def _apply_mascot_state(self, state: str, detail: str = ""):
        norm = state.lower()
        self.mascot.set_state(norm, detail)
        snap = get_handoff_state().snapshot()
        if snap.get("mode") in ("customer_intro", "existing_followup"):
            self.hdr_readiness.setText(f"● {snap['mode_label']} ({norm.replace('_', ' ').title()})")
        else:
            self.hdr_readiness.setText(f"● Herba: {norm.replace('_', ' ').title()}")
        self.tool_status_lbl.setText(detail)

    def _on_audio_level(self, level: float):
        self.mascot.set_audio_level(level)

    def _on_voice_log(self, text: str):
        self.transcript.append(text)
        self.refresh_all()

    def _on_brain_reply(self, res: dict):
        if res.get("interrupted"):
            return
        reply = res.get("reply", "")
        tools = res.get("tools_used", [])
        self.transcript.append(f"<span style='color:{AQUA_TEAL};'><b>Herba:</b></span> {reply}")
        if tools:
            self.tool_status_lbl.setText("Tools: " + ", ".join(tools))
        if res.get("needs_confirmation"):
            if get_handoff_state().is_customer_mode:
                self._show_inline_confirm(
                    "Review Customer Profile",
                    "Herba collected customer intake details. Click Confirm to review & save.",
                )
            else:
                self._show_inline_confirm(
                    "Review Pending Action",
                    "Herba prepared an email draft or extracted reading awaiting your approval.",
                )
        else:
            self.mascot.set_state("completed" if tools else "idle")
            QTimer.singleShot(1800, lambda: self._apply_mascot_state("idle", ""))
        self.refresh_all()

    def _toggle_voice_session(self):
        if self.voice_bridge.is_running:
            self.voice_bridge.stop_live_voice()
            self.mic_btn.setText("🎙 Start Voice")
        else:
            self.mic_btn.setText("⏹ Stop Voice")
            self.voice_bridge.start_live_voice()

    def _on_toggle_mute(self):
        muted = self.voice_bridge.toggle_mute()
        self.mute_btn.setChecked(muted)
        if muted:
            self.mute_btn.setText("🔇 Unmute")
            self.mute_btn.setStyleSheet(
                f"background:{ATTN_CORAL}; color:{TEXT_LIGHT}; border:none; border-radius:10px; padding:7px 14px; font-weight:700;"
            )
        else:
            self.mute_btn.setText("🔇 Mute")
            self.mute_btn.setStyleSheet("")

    def _on_interrupt(self):
        self.brain.interrupt()
        self.voice_bridge.interrupt()
        self.tool_status_lbl.setText("Interrupted")
        self.transcript.append(f"<span style='color:{TEXT_LIGHT_MUTED};'><i>[Interrupted]</i></span>")

    def _show_inline_confirm(self, title: str, detail: str):
        self.confirm_label.setText(f"<b>{title}:</b> {detail}")
        self.confirm_frame.setVisible(True)
        self.mascot.set_state("waiting_confirmation", title)

    def _hide_inline_confirm(self):
        self.confirm_frame.setVisible(False)
        self.mascot.set_state("idle")

    def _on_start_customer_intro(self):
        handoff = get_handoff_state()
        res = handoff.start_introduction()
        self.transcript.append(f"\n<span style='color:{INDIGO_VIOLET};'><b>[Mode → {res['mode_label']}]</b></span>")
        self.transcript.append(f"<span style='color:{AQUA_TEAL};'><b>Herba:</b></span> {res['greeting']}")
        self.refresh_status_header()

    def _on_start_existing_followup(self):
        customers = self.repo.find_customers()
        if not customers:
            QMessageBox.information(self, "No Existing Customers", "No customer profiles exist yet. Starting a new customer introduction.")
            self._on_start_customer_intro()
            return
        names = [f"{c.name} (#{c.id})" for c in customers]
        choice, ok = QInputDialog.getItem(self, "Existing Customer Follow-up", "Select returning customer:", names, 0, False)
        if not ok or not choice:
            return
        idx = names.index(choice)
        cust = customers[idx]
        handoff = get_handoff_state()
        res = handoff.start_introduction(customer_name=cust.name, existing_customer=cust)
        self.transcript.append(f"\n<span style='color:{INDIGO_VIOLET};'><b>[Mode → {res['mode_label']} — {cust.name}]</b></span>")
        self.transcript.append(f"<span style='color:{AQUA_TEAL};'><b>Herba:</b></span> {res['greeting']}")
        self.refresh_status_header()

    def _on_review_handoff_profile(self):
        handoff = get_handoff_state()
        snap = handoff.snapshot()
        dlg = HandoffReviewDialog(snap, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            if dlg.consent_cb.isChecked():
                handoff.record_consent(True, source="coach confirmation")
            res = handoff.save_to_repository(
                self.repo,
                overrides=dlg.to_overrides(),
                confirmed=not dlg.temporary_only,
                temporary_only=dlg.temporary_only,
                temporary_note=dlg.note_edit.text().strip(),
            )
            self.transcript.append(f"<span style='color:{AQUA_TEAL};'><b>Herba:</b></span> {res['message']}")
            if res.get("saved") and res.get("customer_id"):
                self.selected_customer = self.repo.get_customer(res["customer_id"])
            self.refresh_all()

    def _on_end_customer_handoff(self):
        handoff = get_handoff_state()
        res = handoff.end_introduction()
        self.transcript.append(f"<span style='color:{AQUA_TEAL};'><b>Herba:</b></span> {res['message']}")
        self.refresh_status_header()

    def _on_confirm_accepted(self):
        self._hide_inline_confirm()
        if get_handoff_state().is_customer_mode:
            self._on_review_handoff_profile()
            return
        if self.selected_customer:
            self._on_draft_email()

    # ── Refresh & Actions ────────────────────────────────────────────────────
    def refresh_all(self):
        self.refresh_status_header()
        self.refresh_customer_list()
        self.refresh_coach_dashboard()
        self.refresh_products()
        self.refresh_reports_list()
        self.refresh_followups_list()
        self.refresh_api_usage_panel()
        self._load_engine_provider_fields()
        self._update_customer_view()

    def refresh_status_header(self):
        coach = self.repo.get_coach()
        handoff_snap = get_handoff_state().snapshot()
        in_customer_mode = handoff_snap.get("mode") in ("customer_intro", "existing_followup")

        hour = datetime.now().hour
        part = "Good morning" if hour < 12 else ("Good afternoon" if hour < 17 else "Good evening")
        self.hdr_coach.setText(f"<b style='font-size:16px; color:{TEXT_LIGHT};'>{coach.name}</b>")
        self.hdr_time.setText(datetime.now().strftime("%a, %d %b • %I:%M %p"))

        if in_customer_mode:
            # Strict privacy mode: hide other customer records and counters while handoff is active
            self.coach_context_container.setVisible(False)
            self.quick_add_btn.setVisible(False)
            self.handoff_panel.setVisible(True)
            mode_title = handoff_snap["mode_label"]
            self.hero_greeting.setText(
                f"<div style='font-size:25px; font-weight:700; color:{TEXT_LIGHT};'>{mode_title}</div>"
                f"<div style='font-size:13px; color:{AQUA_TEAL}; margin-top:2px;'>Private conversational intake — only current customer details shown.</div>"
            )
            collected = ", ".join(handoff_snap.get("fields_collected", [])[:8]) or "none yet"
            needed = ", ".join(handoff_snap.get("fields_needed", [])) or "ready for review"
            self.handoff_badge_lbl.setText(f"<b style='color:{AQUA_TEAL};'>{mode_title}</b>")
            self.handoff_details_lbl.setText(
                f"<b>Customer:</b> {handoff_snap.get('customer_name') or 'Not recorded yet'}<br>"
                f"<b>Consent:</b> {handoff_snap.get('consent_status', 'pending')}<br>"
                f"<b>Collected:</b> {collected}<br>"
                f"<b>Still needed:</b> {needed}<br>"
                f"<b>Save state:</b> {handoff_snap.get('save_state', 'collected_not_confirmed')}"
            )
            self.hdr_readiness.setText(f"● {mode_title}")
            self.rail_coach_lbl.setText(f"<b>{coach.name}</b><br><span style='color:{AQUA_TEAL};font-size:11px;'>{mode_title}</span>")
            return

        self.handoff_panel.setVisible(False)
        self.coach_context_container.setVisible(True)
        self.quick_add_btn.setVisible(True)
        s = get_coach_dashboard_summary(self.repo)
        self.hero_greeting.setText(
            f"<div style='font-size:25px; font-weight:700; color:{TEXT_LIGHT};'>{part}, {coach.name}.</div>"
            f"<div style='font-size:13px; color:{AQUA_TEAL}; margin-top:2px;'>Ready to move your customers forward?</div>"
        )
        self.hdr_active_customer.setText(
            f"Active Customer: {self.selected_customer.name if self.selected_customer else 'None selected'}"
        )
        self.hdr_followups.setText(f"Follow-ups due today: {s['follow_ups_due_count']}")
        self.hdr_attention.setText(f"Needing attention: {s['needing_attention_count']}")
        self.rail_coach_lbl.setText(f"<b>{coach.name}</b><br><span style='color:{TEXT_LIGHT_MUTED};font-size:11px;'>{self.current_mode}</span>")

    def refresh_customer_list(self):
        q = self.customer_search.text() if hasattr(self, "customer_search") else ""
        customers = self.repo.find_customers(q)
        self.customer_list.clear()

        for combo_name in ("report_customer_combo", "bc_customer_combo"):
            if hasattr(self, combo_name):
                combo = getattr(self, combo_name)
                combo.blockSignals(True)
                combo.clear()
                for c in customers:
                    combo.addItem(c.name, c.id)
                    if self.selected_customer and c.id == self.selected_customer.id:
                        combo.setCurrentIndex(combo.count() - 1)
                if self.selected_customer is None and customers:
                    self.selected_customer = customers[0]
                    combo.setCurrentIndex(0)
                combo.blockSignals(False)

        for c in customers:
            initials = "".join(p[0].upper() for p in c.name.split()[:2]) or "?"
            fu = c.next_follow_up_at[:10] if c.next_follow_up_at else "No follow-up set"
            card = QFrame()
            card.setProperty("class", "LightCard")
            card.setMinimumHeight(74)
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 12, 14, 12)
            row.setSpacing(12)
            badge = QLabel(initials)
            badge.setFixedSize(40, 40)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(
                f"background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {SLATE_COBALT}, stop:1 {INDIGO_VIOLET}); "
                f"color:{TEXT_LIGHT}; border-radius:20px; font-weight:800;"
            )
            info = QLabel(
                f"<b style='font-size:14px; color:{DEEP_TEXT};'>{c.name}</b>"
                f"<br><span style='color:{MUTED_TEXT}; font-size:12px;'>Goal: {c.goal or 'Not set'} · Next: {fu}</span>"
            )
            info.setWordWrap(True)
            status_col = SLATE_COBALT if c.status == "active" else ATTN_CORAL
            pill = QLabel(c.status.replace("-", " ").title())
            pill.setStyleSheet(
                f"color:{status_col}; background:#F2F6EE; border:1px solid {status_col}; "
                f"border-radius:10px; padding:4px 10px; font-weight:700; font-size:11px;"
            )
            btn_open = QPushButton("View")
            btn_open.setProperty("class", "OutlineBtn")
            btn_open.clicked.connect(lambda _chk, cid=c.id: (setattr(self, "selected_customer", self.repo.get_customer(cid)), self.refresh_status_header(), self._update_customer_view(), self._select_page(2)))
            btn_edit = QPushButton("Edit")
            btn_edit.setProperty("class", "OutlineBtn")
            btn_edit.clicked.connect(lambda _chk, cid=c.id: self._edit_customer_by_id(cid))
            btn_del = QPushButton("Delete")
            btn_del.setStyleSheet(
                f"background:#FFF5F5; color:{ATTN_CORAL}; border:1px solid {ATTN_CORAL}; "
                f"border-radius:8px; padding:5px 10px; font-weight:700; font-size:12px;"
            )
            btn_del.clicked.connect(lambda _chk, cid=c.id: self._delete_customer_by_id(cid))

            row.addWidget(badge)
            row.addWidget(info, stretch=1)
            row.addWidget(pill)
            row.addWidget(btn_open)
            row.addWidget(btn_edit)
            row.addWidget(btn_del)

            item = QListWidgetItem(self.customer_list)
            item.setData(Qt.ItemDataRole.UserRole, c.id)
            item.setSizeHint(card.sizeHint().expandedTo(QSize(0, 76)))
            self.customer_list.addItem(item)
            self.customer_list.setItemWidget(item, card)
            if self.selected_customer and c.id == self.selected_customer.id:
                self.customer_list.setCurrentItem(item)

    def _on_bc_customer_changed(self, _idx: int):
        cid = self.bc_customer_combo.currentData()
        if cid:
            self.selected_customer = self.repo.get_customer(cid)
            self.refresh_status_header()
            self._update_customer_view()

    def _on_report_customer_changed(self, _idx: int):
        cid = self.report_customer_combo.currentData()
        if cid:
            self.selected_customer = self.repo.get_customer(cid)
            self.refresh_status_header()
            self._update_customer_view()

    def _on_report_file_clicked(self, item: QListWidgetItem):
        raw = item.data(Qt.ItemDataRole.UserRole) or item.text()
        fpath = Path(raw)
        if fpath.exists() and fpath.suffix.lower() == ".html":
            self.report_preview.setHtml(fpath.read_text(encoding="utf-8", errors="replace"))
        elif fpath.exists() and fpath.suffix.lower() in (".png", ".jpg", ".jpeg"):
            uri = fpath.resolve().as_uri()
            self.report_preview.setHtml(
                f"<div style='font-family:Segoe UI,sans-serif; color:#0F2A1D; padding:14px;'>"
                f"<b>Exported Report Image:</b> {fpath.name}<br><br>"
                f"<img src='{uri}' width='760' /></div>"
            )
        elif fpath.exists():
            self.report_preview.setHtml(
                f"<div style='font-family:Segoe UI,sans-serif; color:#0F2A1D; padding:18px;'>"
                f"<b>PDF Document:</b> {fpath.name}<br><br>"
                f"<span style='color:#4A6650;'>Double-click this item in the list to open the PDF in your system viewer, or click 'Preview & Email' to share it.</span></div>"
            )

    def _on_report_file_open(self, item: QListWidgetItem):
        import os
        raw = item.data(Qt.ItemDataRole.UserRole) or item.text()
        fpath = Path(raw)
        if fpath.exists():
            try:
                os.startfile(str(fpath))
            except Exception as exc:
                QMessageBox.warning(self, "Open File", f"Could not open {fpath.name}: {exc}")

    def refresh_coach_dashboard(self):
        s = get_coach_dashboard_summary(self.repo)
        for key, lbl in self.dash_cards.items():
            lbl.setText(str(s.get(key, 0)))
        best = s["best_of_week"]
        self.best_progress_label.setText(
            f"★ Best Progress of the Week: {best['customer'].name} ({best['basis']})"
            if best else "★ Best Progress of the Week: Record at least two readings to highlight progress."
        )

    def _rebuild_product_category_chips(self, all_cards: list):
        if not hasattr(self, "product_cat_row"):
            return
        while self.product_cat_row.count():
            child = self.product_cat_row.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        cats = list_catalog_categories(all_cards)
        for cat in cats:
            btn = QPushButton(cat)
            btn.setCheckable(True)
            is_sel = (cat == getattr(self, "selected_product_category", "All"))
            btn.setChecked(is_sel)
            if is_sel:
                btn.setStyleSheet(
                    f"background:{SLATE_COBALT}; color:{TEXT_LIGHT}; border:1px solid {SLATE_COBALT}; "
                    f"border-radius:12px; padding:4px 12px; font-weight:700; font-size:12px;"
                )
            else:
                btn.setStyleSheet(
                    f"background:{WHITE_CARD}; color:{DEEP_TEXT}; border:1px solid {SOFT_BORDER}; "
                    f"border-radius:12px; padding:4px 12px; font-weight:600; font-size:12px;"
                )
            btn.clicked.connect(lambda _chk, c_name=cat: self._on_product_category_clicked(c_name))
            self.product_cat_row.addWidget(btn)
        self.product_cat_row.addStretch()

    def _on_product_category_clicked(self, category: str):
        self.selected_product_category = category
        self.refresh_products()

    def refresh_products(self):
        q = self.product_search.text() if hasattr(self, "product_search") else ""
        cat = getattr(self, "selected_product_category", "All")
        all_cards = list_catalog_products(self.repo, category="All", query="")
        self._rebuild_product_category_chips(all_cards)

        cards = list_catalog_products(self.repo, category=cat, query=q)
        self.product_list.clear()
        for entry in cards:
            badge = "KB" if entry.get("is_editable_kb") else f"p.{entry.get('page_number') or '?'}"
            item = QListWidgetItem(f"{entry['name']}\n{entry['category']} · {badge}")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setSizeHint(QSize(0, 48))
            self.product_list.addItem(item)
        if self.product_list.count() > 0 and not self.product_list.currentItem():
            self.product_list.setCurrentRow(0)
            self._on_product_selected(self.product_list.item(0))
        if hasattr(self, "artifacts_list"):
            self.refresh_artifacts_list()

    def refresh_artifacts_list(self):
        self.artifacts_list.clear()
        docs = list_indexed_documents(self.repo.db_path)
        if not docs:
            self.artifacts_list.addItem("No documents indexed yet. Click 'Re-index Artifacts Folder'.")
            return
        for d in docs:
            note = f" — {d['status_note']}" if d.get("status_note") else ""
            self.artifacts_list.addItem(
                f"{d['filename']}  |  {d['page_count']} pages  |  {d['status'].upper()}{note}"
            )

    def refresh_reports_list(self):
        self.reports_list.clear()
        for f in sorted(self.reports_dir.glob("*.*"), reverse=True):
            if f.suffix.lower() in (".pdf", ".png", ".jpg", ".html"):
                kind = (
                    "Certificate"
                    if "certificate" in f.stem
                    else ("Report Image" if f.suffix.lower() in (".png", ".jpg") else ("Preview" if "preview" in f.stem else "Body Composition Report"))
                )
                ts = datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                item = QListWidgetItem(f"{kind}  ·  {ts}  ·  {f.suffix.upper().lstrip('.')}  ({f.name})")
                item.setData(Qt.ItemDataRole.UserRole, str(f))
                self.reports_list.addItem(item)

    def refresh_followups_list(self):
        self.followups_list.clear()
        for fu in self.repo.get_follow_ups():
            c = self.repo.get_customer(fu.customer_id)
            cname = c.name if c else f"Customer #{fu.customer_id}"
            item = QListWidgetItem(f"{fu.due_at[:10]}  |  {cname}  |  {fu.status.upper()}  —  {fu.summary}")
            item.setData(Qt.ItemDataRole.UserRole, fu.id)
            self.followups_list.addItem(item)

    def _on_customer_selected(self, item: QListWidgetItem):
        cid = item.data(Qt.ItemDataRole.UserRole)
        self.selected_customer = self.repo.get_customer(cid)
        self.refresh_status_header()
        self._update_customer_view()

    def _current_wellness_estimates(self, customer: Customer, latest: Optional[BodyCompositionReading], prev: Optional[BodyCompositionReading]):
        if not latest:
            return calculate_wellness_metrics(
                height_cm=customer.height_cm,
                age=customer.age,
                gender=customer.gender,
                activity_level=self.report_activity_combo.currentData() if hasattr(self, "report_activity_combo") else "",
                goal_type=self.report_goal_combo.currentData() if hasattr(self, "report_goal_combo") else "maintenance",
                protein_factor=self.report_protein_spin.value() if hasattr(self, "report_protein_spin") else 1.6,
            )
        return calculate_wellness_metrics(
            weight_kg=latest.body_weight_kg,
            height_cm=customer.height_cm,
            age=customer.age,
            gender=customer.gender,
            prev_weight_kg=prev.body_weight_kg if prev else None,
            body_fat_percent=latest.body_fat_percent,
            prev_body_fat_percent=prev.body_fat_percent if prev else None,
            muscle_rate_percent=latest.muscle_rate_percent,
            prev_muscle_rate_percent=prev.muscle_rate_percent if prev else None,
            supplied_bmi=latest.bmi,
            supplied_bmr_kcal=latest.bmr_kcal,
            activity_level=self.report_activity_combo.currentData() if hasattr(self, "report_activity_combo") else "",
            goal_type=self.report_goal_combo.currentData() if hasattr(self, "report_goal_combo") else "maintenance",
            protein_factor=self.report_protein_spin.value() if hasattr(self, "report_protein_spin") else 1.6,
        )

    def _populate_reading_selector(self, readings):
        if not hasattr(self, "report_reading_combo"):
            return
        self.report_reading_combo.blockSignals(True)
        self.report_reading_combo.clear()
        if not readings:
            self.report_reading_combo.addItem("No readings (profile summary)", None)
        else:
            for idx, r in enumerate(readings):
                tag = "Latest — " if idx == 0 else ""
                w = f"{r.body_weight_kg} kg" if r.body_weight_kg is not None else "partial"
                self.report_reading_combo.addItem(f"{tag}{r.measured_at[:10]} ({w})", r.id)
        self.report_reading_combo.blockSignals(False)

    def _selected_report_pair(self, readings):
        if not readings:
            return None, None
        if hasattr(self, "report_reading_combo"):
            rid = self.report_reading_combo.currentData()
            if rid is not None:
                for i, r in enumerate(readings):
                    if r.id == rid:
                        prev = readings[i + 1] if i + 1 < len(readings) else None
                        return r, prev
        return readings[0], (readings[1] if len(readings) > 1 else None)

    def _update_trend_charts(self, readings):
        if not hasattr(self, "weight_chart_widget") or not hasattr(self, "fat_chart_widget"):
            return
        chron = list(reversed(readings)) if readings else []
        w_pts = [(r.measured_at[5:10], float(r.body_weight_kg)) for r in chron if r.body_weight_kg is not None]
        f_pts = [(r.measured_at[5:10], float(r.body_fat_percent)) for r in chron if r.body_fat_percent is not None]
        self.weight_chart_widget.set_series(w_pts)
        self.fat_chart_widget.set_series(f_pts)

    def _refresh_report_preview_only(self, *_):
        c = self.selected_customer
        if not c:
            return
        readings = self.repo.get_readings(c.id, limit=25)
        latest, prev = self._selected_report_pair(readings)
        self._update_trend_charts(readings)
        coach = self.repo.get_coach()
        wellness = self._current_wellness_estimates(c, latest, prev)
        self.report_preview.setHtml(
            build_report_html(
                coach,
                c,
                latest,
                prev,
                self.report_note_edit.text(),
                readings_history=readings,
                wellness_estimates=wellness,
            )
        )

    def _update_customer_view(self):
        while self.bc_grid.count():
            child = self.bc_grid.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        c = self.selected_customer
        if not c:
            self._populate_reading_selector([])
            self._update_trend_charts([])
            self.bc_hero_lbl.setText(f"<b style='color:{TEXT_LIGHT};'>Select a customer from Customers to view body composition.</b>")
            empty = QFrame()
            empty.setProperty("class", "LightCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(20, 24, 20, 24)
            el.addWidget(QLabel(f"<b style='color:{DEEP_TEXT}; font-size:15px;'>No customer selected</b><br><span style='color:{MUTED_TEXT};'>Add or choose a customer from Customers to view or record body-composition metrics.</span>"))
            self.bc_grid.addWidget(empty, 0, 0)
            self.report_preview.setHtml(
                "<div style='font-family:Segoe UI,sans-serif; color:#4A6650; padding:18px;'>"
                "<b>No customer selected.</b> Select or add a customer to preview their wellness report.</div>"
            )
            return

        readings = self.repo.get_readings(c.id, limit=25)
        self._populate_reading_selector(readings)
        latest = readings[0] if len(readings) >= 1 else None
        prev = readings[1] if len(readings) >= 2 else None
        comp = compare_readings(latest, prev)

        if not latest:
            self.bc_hero_lbl.setText(
                f"<b style='font-size:18px; color:{TEXT_LIGHT};'>{c.name}</b><br>"
                f"<span style='color:{TEXT_LIGHT_MUTED};'>No body-composition readings yet. Click '+ Add Reading' or 'Extract from Screenshot'.</span>"
            )
            empty = QFrame()
            empty.setProperty("class", "LightCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(20, 24, 20, 24)
            el.addWidget(QLabel(f"<b style='color:{DEEP_TEXT}; font-size:15px;'>No readings recorded for {c.name} yet</b><br><span style='color:{MUTED_TEXT};'>Click '+ Add Reading' or 'Extract from Screenshot' above to add the first snapshot.</span>"))
            self.bc_grid.addWidget(empty, 0, 0)
            self._refresh_report_preview_only()
            return

        # Build hero highlights from recorded metrics first
        highlights = []
        for field, label, unit in METRIC_SPECS:
            val = getattr(latest, field, None)
            if val is not None and val != "":
                highlights.append(f"{label}: {val} {unit}".strip())
            if len(highlights) == 3:
                break
        hero_line = "   |   ".join(highlights) if highlights else "No metrics recorded yet"

        self.bc_hero_lbl.setText(
            f"<div style='font-size:13px; color:{TEXT_LIGHT_MUTED};'>{c.name} · {latest.measured_at[:10]} · Source: {latest.source_type}</div>"
            f"<div style='font-size:24px; font-weight:800; color:{TEXT_LIGHT}; margin:6px 0;'>{hero_line}</div>"
            f"<div style='color:{AQUA_TEAL}; font-weight:600;'>{' '.join(comp['summary_lines'])}</div>"
        )

        # Sort recorded metrics first, unrecorded after, in a crisp 4-column grid (scoped QFrame#MetricCard prevents border cascade)
        deltas = comp["deltas"]
        ordered = sorted(
            METRIC_SPECS,
            key=lambda spec: 0 if (getattr(latest, spec[0], None) is not None and getattr(latest, spec[0], None) != "") else 1,
        )
        for idx, (field, label, unit) in enumerate(ordered):
            val = getattr(latest, field, None)
            is_recorded = val is not None and val != ""
            val_str = f"{val} {unit}".strip() if is_recorded else "Not recorded"
            delta_str = ""
            if field in deltas and deltas[field] != 0:
                arrow = "↑" if deltas[field] > 0 else "↓"
                delta_str = f"  ({arrow} {abs(deltas[field])} {unit})"

            card = QFrame()
            card.setObjectName("MetricCard")
            if is_recorded:
                card.setStyleSheet(
                    f"QFrame#MetricCard {{ background:{WHITE_CARD}; border:1px solid {SLATE_COBALT}; "
                    f"border-left:4px solid {SLATE_COBALT}; border-radius:12px; }}"
                )
            else:
                card.setStyleSheet(
                    f"QFrame#MetricCard {{ background:#FAFBF8; border:1px solid {SOFT_BORDER}; border-radius:12px; }}"
                )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(4)
            lbl_w = QLabel(f"<span style='color:{MUTED_TEXT}; font-size:12px; font-weight:600;'>{label}</span>")
            lbl_w.setStyleSheet("border:none; background:transparent;")
            cl.addWidget(lbl_w)
            if is_recorded:
                val_w = QLabel(f"<b style='color:{DEEP_TEXT}; font-size:18px;'>{val_str}</b><span style='color:{SLATE_COBALT}; font-weight:700; font-size:12px;'>{delta_str}</span>")
            else:
                val_w = QLabel(f"<span style='color:#7B9480; font-size:13px;'>Not recorded</span>")
            val_w.setStyleSheet("border:none; background:transparent;")
            cl.addWidget(val_w)
            self.bc_grid.addWidget(card, idx // 4, idx % 4)

        self._refresh_report_preview_only()

    # ── CRUD Dialog Handlers ─────────────────────────────────────────────────
    def _on_add_customer(self):
        dlg = AddCustomerDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.selected_customer = self.repo.add_customer(dlg.to_customer())
            self.refresh_all()

    def _resolve_target_customer_id(self) -> Optional[int]:
        item = self.customer_list.currentItem()
        if item:
            return item.data(Qt.ItemDataRole.UserRole)
        if self.selected_customer:
            return self.selected_customer.id
        return None

    def _edit_customer_by_id(self, cid: int):
        c = self.repo.get_customer(cid)
        if not c:
            QMessageBox.information(self, "Not Found", "Customer record was not found.")
            return
        dlg = AddCustomerDialog(self, customer=c)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.selected_customer = self.repo.update_customer(dlg.to_customer())
            self.refresh_all()

    def _on_edit_customer(self):
        cid = self._resolve_target_customer_id()
        if not cid:
            QMessageBox.information(self, "Select Customer", "Please select a customer to edit.")
            return
        self._edit_customer_by_id(cid)

    def _delete_customer_by_id(self, cid: int):
        c = self.repo.get_customer(cid)
        if not c:
            return
        if QMessageBox.question(self, "Confirm Delete", f"Delete customer '{c.name}' and all records?") == QMessageBox.StandardButton.Yes:
            self.repo.delete_customer(cid)
            if self.selected_customer and self.selected_customer.id == cid:
                self.selected_customer = None
            self.refresh_all()

    def _on_delete_customer(self):
        cid = self._resolve_target_customer_id()
        if not cid:
            QMessageBox.information(self, "Select Customer", "Please select a customer to delete.")
            return
        self._delete_customer_by_id(cid)

    def _on_add_reading(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        dlg = AddReadingDialog(self.selected_customer, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.repo.add_reading(dlg.to_reading())
            self.refresh_all()

    def _on_extract_screenshot(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Body-Composition Screenshot", "", "Images (*.png *.jpg *.jpeg)"
        )
        if not path:
            return
        from actions.herba_actions import _extract_reading_from_image
        threading.Thread(
            target=lambda: self._extract_done_sig.emit(_extract_reading_from_image(path)),
            daemon=True,
        ).start()

    def _on_extract_finished(self, res: dict):
        if res.get("status") != "done":
            QMessageBox.warning(self, "Extraction", res.get("error", "Could not extract values."))
            return
        if not self.selected_customer:
            return
        dlg = AddReadingDialog(
            self.selected_customer, self,
            initial_data=res.get("extracted", {}),
            source_type="screenshot",
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.repo.add_reading(dlg.to_reading())
            self.refresh_all()

    def _on_generate_selected_report(self):
        if "Certificate" in self.report_type_combo.currentText():
            self._on_create_certificate()
        else:
            self._on_generate_report()

    def _on_generate_report(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        c = self.selected_customer
        readings = self.repo.get_readings(c.id, limit=25)
        latest, prev = self._selected_report_pair(readings)
        coach = self.repo.get_coach()
        wellness = self._current_wellness_estimates(c, latest, prev)
        snap_date = (latest.measured_at[:10] if latest else datetime.now().strftime("%Y-%m-%d"))
        out = self.reports_dir / safe_report_filename(c.name, "body_composition", snap_date, "pdf")
        generate_body_composition_pdf(
            out,
            coach,
            c,
            latest,
            prev,
            self.report_note_edit.text(),
            readings_history=readings,
            wellness_estimates=wellness,
        )
        self.repo.save_report_record(
            c.id,
            "body_composition",
            snapshot_label=snap_date,
            pdf_path=str(out),
        )
        self.refresh_reports_list()
        QMessageBox.information(self, "Report Exported", f"Saved PDF report to:\n{out}")

    def _on_export_report_image(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        c = self.selected_customer
        readings = self.repo.get_readings(c.id, limit=25)
        latest, prev = self._selected_report_pair(readings)
        coach = self.repo.get_coach()
        wellness = self._current_wellness_estimates(c, latest, prev)
        snap_date = (latest.measured_at[:10] if latest else datetime.now().strftime("%Y-%m-%d"))
        html = build_report_html(
            coach,
            c,
            latest,
            prev,
            self.report_note_edit.text(),
            readings_history=readings,
            wellness_estimates=wellness,
        )
        out = self.reports_dir / safe_report_filename(c.name, "body_composition_image", snap_date, "png")
        export_report_image(html, out)
        self.repo.save_report_record(
            c.id,
            "body_composition_image",
            snapshot_label=snap_date,
            image_path=str(out),
        )
        self.refresh_reports_list()
        QMessageBox.information(self, "Image Exported", f"Saved report image to:\n{out}")

    def _on_draft_email(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        c = self.selected_customer
        coach = self.repo.get_coach()
        slug = c.name.strip().replace(" ", "_") or "Customer"
        latest_pdfs = sorted(
            list(self.reports_dir.glob(f"*{slug}*.pdf")) + list(self.reports_dir.glob(f"report_{c.id}_*.pdf")),
            reverse=True,
        )
        attachments = [str(latest_pdfs[0])] if latest_pdfs else []
        dlg = EmailPreviewDialog(
            c, f"Wellness Check-in — {c.name}",
            f"Hi {c.name},\n\nHere is a quick check-in on your wellness goals.\n\nWarm regards,\n{coach.name}",
            attachments=attachments,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            provider = EmailProvider()
            draft = provider.create_draft(c, dlg.subject_edit.text(), dlg.body_edit.toPlainText(), attachments)
            saved = self.repo.save_draft(draft)
            res = provider.open_for_review(saved, c.email)
            self.repo.mark_draft_opened(saved.id)
            extra = f"\n{res['note']}" if res.get("note") else ""
            QMessageBox.information(self, "Email Ready", f"Mail client opened: {res['opened']}{extra}")

    def _on_create_certificate(self):
        s = get_coach_dashboard_summary(self.repo)
        best = s["best_of_week"]
        if not best:
            QMessageBox.information(self, "No Candidate", "Need at least two readings for a customer to identify progress.")
            return
        coach = self.repo.get_coach()
        c = best["customer"]
        out = self.reports_dir / safe_report_filename(c.name, "certificate", datetime.now().strftime("%Y-%m-%d"), "pdf")
        generate_certificate_pdf(out, coach, c, "This Week", best["basis"])
        self.repo.save_report_record(c.id, "certificate", snapshot_label="This Week", pdf_path=str(out))
        self.refresh_reports_list()
        QMessageBox.information(self, "Certificate Created", f"Saved certificate to:\n{out}")

    def _on_schedule_followup(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        due, ok = QInputDialog.getText(self, "Schedule Follow-up", "Due date (YYYY-MM-DD):")
        if ok and due.strip():
            summary, _ = QInputDialog.getText(self, "Follow-up Topic", "Optional summary:")
            self.repo.add_follow_up(self.selected_customer.id, due.strip(), summary.strip())
            self.refresh_all()

    def _on_complete_followup(self):
        item = self.followups_list.currentItem()
        if not item:
            QMessageBox.information(self, "Select Follow-up", "Please select a follow-up to mark completed.")
            return
        self.repo.complete_follow_up(item.data(Qt.ItemDataRole.UserRole))
        self.refresh_all()

    def _on_product_selected(self, *_):
        item = self.product_list.currentItem()
        if not item:
            return
        entry = item.data(Qt.ItemDataRole.UserRole)
        style = self.product_style.currentText()
        if isinstance(entry, dict):
            self.product_detail.setPlainText(format_catalog_card_detail(entry, audience=style))
        else:
            self.product_detail.setPlainText(format_product_explanation(entry, style=style))

    def _explain_selected_product(self, audience: str):
        idx = self.product_style.findText(audience)
        if idx >= 0:
            self.product_style.setCurrentIndex(idx)
        self._on_product_selected()

    def _on_ask_herba_about_product(self):
        item = self.product_list.currentItem()
        if not item:
            return
        entry = item.data(Qt.ItemDataRole.UserRole)
        name = entry["name"] if isinstance(entry, dict) else entry.name
        style = self.product_style.currentText()
        self._select_page(0)
        self._send_message(f"Explain {name} in {style} style using grounded product documentation.")

    def _on_search_catalog_ui(self):
        q = self.product_search.text().strip()
        if not q:
            q, ok = QInputDialog.getText(self, "Search Herbalife Catalog", "Enter product name or topic:")
            if not ok or not q.strip():
                return
            self.product_search.setText(q.strip())
        res = search_grounded_product_knowledge(q.strip(), repo=self.repo, limit=5)
        if not res["found"]:
            self.product_detail.setPlainText(
                f"No verified information found for '{q}' in the indexed Artifacts or knowledge base."
            )
            return
        blocks = [f"Grounded Catalog Search for '{q}':\nCitations: {', '.join(res['citations']) or 'Editable KB'}\n"]
        for p in res["kb_products"][:2]:
            blocks.append(format_product_explanation(p, style=self.product_style.currentText()))
        for hit in res["artifact_hits"]:
            blocks.append(f"[{hit['label']} — {hit['source']}]\n{hit['excerpt']}")
        self.product_detail.setPlainText("\n\n".join(blocks))

    def _on_reindex_artifacts(self):
        summary = index_artifacts_directory(db_path=self.repo.db_path, force=True)
        self.refresh_artifacts_list()
        QMessageBox.information(
            self,
            "Artifacts Indexed",
            f"Indexed: {len(summary['indexed'])}\nUpdated: {len(summary['updated'])}\n"
            f"Skipped: {len(summary['skipped'])}\nFailed: {len(summary['failed'])}",
        )

    def _on_add_product(self):
        dlg = AddEditProductDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.repo.upsert_product(dlg.to_product())
            self.refresh_products()

    def _on_edit_product(self):
        item = self.product_list.currentItem()
        if not item:
            QMessageBox.information(self, "Select Product", "Please select a product to edit.")
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, dict):
            product = data.get("kb_product") or Product(
                name=data.get("name", ""),
                category=data.get("category", ""),
                short_description=data.get("short_description", ""),
                detailed_description=data.get("detailed_description", ""),
                ingredients=data.get("ingredients", ""),
                preparation=data.get("preparation", ""),
                usage_guidance=data.get("usage_guidance", ""),
                allergen_information=data.get("allergen_information", ""),
                storage_information=data.get("storage_information", ""),
                source_reference=data.get("source_reference", ""),
            )
        else:
            product = data
        dlg = AddEditProductDialog(product=product, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.repo.upsert_product(dlg.to_product())
            self.refresh_products()

    def _populate_provider_dropdowns(self):
        try:
            from providers import registry
            for decl in registry.discover("llm"):
                catalog = decl.get("catalog") or ()
                if catalog:
                    for entry in catalog:
                        pid = f"{decl['id']}@{entry['id']}"
                        tag = "Local" if entry.get("local") else "Cloud"
                        self.llm_provider_combo.addItem(f"{entry['label']} ({tag})", pid)
                else:
                    self.llm_provider_combo.addItem(decl.get("label", decl["id"]), decl["id"])
            for decl in registry.discover("stt"):
                self.stt_provider_combo.addItem(decl.get("label", decl["id"]), decl["id"])
            for decl in registry.discover("tts"):
                self.tts_provider_combo.addItem(decl.get("label", decl["id"]), decl["id"])
        except Exception:
            pass

    def _load_engine_provider_fields(self):
        if not hasattr(self, "engine_mode_combo"):
            return
        from memory.config_manager import (
            get_pipeline,
            get_provider_config,
            get_provider_mode,
            get_sidecar_first,
            get_sidecar_provider,
        )
        mode = get_provider_mode()
        idx_m = self.engine_mode_combo.findData(mode)
        if idx_m >= 0:
            self.engine_mode_combo.setCurrentIndex(idx_m)

        pipe = get_pipeline()
        llm_id = pipe.get("llm") or get_sidecar_provider()
        for combo, val in (
            (self.llm_provider_combo, llm_id),
            (self.stt_provider_combo, pipe.get("stt", "")),
            (self.tts_provider_combo, pipe.get("tts", "")),
        ):
            combo.blockSignals(True)
            idx = combo.findData(val)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
            combo.blockSignals(False)

        self.sidecar_first_cb.setChecked(get_sidecar_first())
        if llm_id:
            cfg = get_provider_config(llm_id)
            self.llm_base_url_edit.setText(str(cfg.get("base_url", "")))
            self.llm_model_edit.setText(str(cfg.get("model", "")))
            self.llm_api_key_edit.setText(str(cfg.get("api_key", "")))

        if mode == "pipeline":
            self.engine_status_badge.setText(f"My Own Setup · {llm_id or 'Select LLM'}")
        else:
            self.engine_status_badge.setText("Gemini Live (Cloud)")

    def _on_llm_provider_changed(self, _idx: int):
        pid = self.llm_provider_combo.currentData() or ""
        if not pid:
            return
        try:
            from memory.config_manager import get_provider_config
            from providers import registry
            cfg = get_provider_config(pid)
            entry = registry.catalog_entry(pid)
            self.llm_base_url_edit.setText(str(cfg.get("base_url") or entry.get("base_url") or ""))
            self.llm_model_edit.setText(str(cfg.get("model") or entry.get("default_model") or ""))
            self.llm_api_key_edit.setText(str(cfg.get("api_key", "")))
        except Exception:
            pass

    def _on_fetch_provider_models(self):
        pid = self.llm_provider_combo.currentData() or ""
        if not pid:
            QMessageBox.information(self, "Select LLM", "Choose an LLM provider first (for example Ollama or LM Studio).")
            return
        cfg = {
            "base_url": self.llm_base_url_edit.text().strip(),
            "api_key": self.llm_api_key_edit.text().strip(),
        }

        def _worker():
            models = []
            try:
                from providers import registry
                decl = registry.get_declaration(pid)
                fn = decl.get("list_models") if decl else None
                if callable(fn):
                    models = list(fn(cfg) or [])
            except Exception:
                models = []
            self._provider_models_sig.emit(models)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_provider_models_fetched(self, models: list):
        if not models:
            QMessageBox.information(self, "Models", "No models returned. Ensure your local server (e.g. Ollama) or endpoint is reachable.")
            return
        labels = [str(m[0] if isinstance(m, (list, tuple)) else m) for m in models]
        choice, ok = QInputDialog.getItem(self, "Available Models", "Choose a model:", labels, 0, False)
        if ok and choice:
            self.llm_model_edit.setText(choice)

    def _on_apply_engine_providers(self):
        from memory.config_manager import save_providers
        mode = self.engine_mode_combo.currentData() or "gemini"
        llm_id = self.llm_provider_combo.currentData() or ""
        stt_id = self.stt_provider_combo.currentData() or ""
        tts_id = self.tts_provider_combo.currentData() or ""

        creds = {}
        if llm_id:
            creds[llm_id] = {
                "base_url": self.llm_base_url_edit.text().strip(),
                "model": self.llm_model_edit.text().strip(),
                "api_key": self.llm_api_key_edit.text().strip(),
            }
        save_providers(
            mode=mode,
            pipeline={"llm": llm_id, "stt": stt_id, "tts": tts_id},
            creds=creds or None,
            sidecar=llm_id,
            sidecar_first=self.sidecar_first_cb.isChecked(),
        )
        try:
            from providers import registry
            registry.reset()
        except Exception:
            pass
        self._load_engine_provider_fields()
        self.refresh_api_usage_panel()
        if self.voice_bridge.is_running and self.voice_bridge.on_restart_session:
            try:
                self.voice_bridge.on_restart_session()
            except Exception:
                pass
        QMessageBox.information(self, "Engine Updated", f"Saved Engine Mode: {mode}" + (f" (LLM: {llm_id})" if llm_id else ""))

    def _check_initial_api_setup(self):
        from memory.config_manager import get_pipeline, get_provider_mode, is_configured, is_local_only
        if is_configured() or is_local_only() or (get_provider_mode() == "pipeline" and get_pipeline().get("llm")):
            return
        dlg = ApiSetupDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_api_usage_panel()
            self._load_engine_provider_fields()
            self.refresh_status_header()

    def refresh_api_usage_panel(self):
        if not hasattr(self, "api_usage_details_lbl"):
            return
        from core import gemini as _gem
        info = _gem.get_api_usage_summary()
        u = info.get("usage", {})
        if info["configured"]:
            self.api_status_badge.setText(f"Configured · {info['masked_key']}")
            self.api_status_badge.setStyleSheet(
                f"background:#E3EED4; color:{SLATE_COBALT}; border:1px solid {SLATE_COBALT}; "
                "border-radius:10px; padding:4px 10px; font-weight:700; font-size:11px;"
            )
        else:
            self.api_status_badge.setText("Not Configured — Offline Mode")
            self.api_status_badge.setStyleSheet(
                f"background:#FFF5F5; color:{ATTN_CORAL}; border:1px solid {ATTN_CORAL}; "
                "border-radius:10px; padding:4px 10px; font-weight:700; font-size:11px;"
            )

        cds = ", ".join(f"{m} ({sec}s)" for m, sec in (info.get("cooldowns") or {}).items()) or "None"
        smart_models = ", ".join(info.get("smart_ladder") or []) or "None"
        fast_models = ", ".join(info.get("fast_ladder") or []) or "None"
        err_line = f"<br><span style='color:{ATTN_CORAL};'><b>Last Error:</b> {u.get('last_error')}</span>" if u.get("last_error") else ""
        self.api_usage_details_lbl.setText(
            f"<b>Provider Mode:</b> {info['provider_mode']} &nbsp;|&nbsp; "
            f"<b>Active Key:</b> {info['masked_key']}<br>"
            f"<b>Requests:</b> {u.get('total_requests', 0)} total · "
            f"{u.get('successful_requests', 0)} succeeded · "
            f"{u.get('quota_hits', 0)} quota hits · "
            f"{u.get('auth_errors', 0)} auth errors<br>"
            f"<b>Tokens Used:</b> {u.get('total_tokens', 0):,} total "
            f"(Prompt: {u.get('prompt_tokens', 0):,} · Output: {u.get('output_tokens', 0):,})<br>"
            f"<b>Last Model / Status:</b> {u.get('last_model') or 'None yet'} · {u.get('last_status', 'Not tested')}"
            + (f" ({u.get('last_call_at', '')[:19]})" if u.get("last_call_at") else "")
            + f"<br><b>Active SMART Ladder:</b> {smart_models}<br>"
            f"<b>Active FAST Ladder:</b> {fast_models}<br>"
            f"<b>Models in Cooldown:</b> {cds}<br>"
            f"<b>Config File:</b> {info['key_file']}{err_line}"
        )

    def _on_update_api_key(self):
        new_key = self.api_key_edit.text().strip()
        if not new_key or len(new_key) <= 15:
            QMessageBox.warning(self, "Invalid API Key", "Please paste a valid Gemini API key (longer than 15 characters).")
            return
        from memory.config_manager import save_api_keys
        save_api_keys(new_key)
        self.api_key_edit.clear()
        self.refresh_api_usage_panel()
        self.refresh_status_header()
        QMessageBox.information(self, "API Key Updated", "Gemini API key saved and activated. Testing connection now...")
        self._on_test_api_connection()

    def _on_test_api_connection(self):
        from core import gemini as _gem
        candidate = self.api_key_edit.text().strip()
        self.api_status_badge.setText("Testing connection...")
        threading.Thread(
            target=lambda: self._api_test_done_sig.emit(_gem.test_api_connection(candidate)),
            daemon=True,
        ).start()

    def _on_api_test_finished(self, res: dict):
        self.refresh_api_usage_panel()
        if res.get("ok"):
            QMessageBox.information(self, "API Connection Verified", res.get("message", "Connected!"))
        else:
            QMessageBox.warning(self, "API Test Result", res.get("message", "Could not connect to Gemini API."))

    def _on_clear_api_key(self):
        if QMessageBox.question(self, "Clear API Key", "Remove the saved Gemini API key and switch to local offline fallback?") == QMessageBox.StandardButton.Yes:
            from memory.config_manager import clear_gemini_key, save_local_only
            clear_gemini_key()
            save_local_only(True)
            self.api_key_edit.clear()
            self.refresh_api_usage_panel()
            self.refresh_status_header()

    def _on_reset_api_usage(self):
        from core import gemini as _gem
        _gem.reset_api_usage_stats()
        self.refresh_api_usage_panel()

    def _on_save_coach(self):
        coach = self.repo.get_coach()
        coach.name = self.coach_name_edit.text().strip() or "Coach"
        coach.email = self.coach_email_edit.text().strip()
        coach.business_name = self.coach_biz_edit.text().strip()
        self.repo.save_coach(coach)
        self.refresh_status_header()
        QMessageBox.information(self, "Saved", "Coach profile updated.")

    def _on_export_db(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export SQLite Backup", "herbaraj_backup.db", "SQLite (*.db)")
        if path:
            export_database_copy(Path(path))
            QMessageBox.information(self, "Exported", f"Database backed up to {path}")

    def _on_export_json(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export JSON", "herbaraj_export.json", "JSON (*.json)")
        if path:
            export_json_snapshot(Path(path))
            QMessageBox.information(self, "Exported", f"JSON exported to {path}")

    def _on_restore_db(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore SQLite Backup", "", "SQLite (*.db)")
        if path and QMessageBox.question(self, "Confirm Restore", "This will replace your current local database. Continue?") == QMessageBox.StandardButton.Yes:
            restore_database_copy(Path(path))
            self.refresh_all()
            QMessageBox.information(self, "Restored", "Database restored successfully.")


def launch_workspace() -> int:
    """Launch the HerbaRAJ Blue & Warm Gold Wellness-Tech Workspace."""
    app = QApplication.instance() or QApplication([])
    win = HerbaWorkspaceWindow()
    win.show()
    return app.exec()
