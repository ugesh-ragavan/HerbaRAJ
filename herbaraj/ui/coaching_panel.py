"""Embeddable HerbaRAJ Coaching Workspace panel for MainWindow."""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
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
    QMessageBox,
    QPushButton,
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
from herbaraj.data.models import Customer
from herbaraj.data.repositories import HerbaRepository
from herbaraj.knowledge.loader import format_product_explanation, seed_products_if_empty
from herbaraj.reports.body_composition_report import generate_body_composition_pdf
from herbaraj.reports.certificate import generate_certificate_pdf
from herbaraj.services.communication import EmailProvider
from herbaraj.services.progress_service import (
    METRIC_SPECS,
    compare_readings,
    get_coach_dashboard_summary,
)
from herbaraj.ui.workspace import (
    AddCustomerDialog,
    AddEditProductDialog,
    AddReadingDialog,
    EmailPreviewDialog,
)


class HerbaCoachingPanel(QWidget):
    """Compact dark/HUD-friendly or light-themed coaching panel embedded inside MainWindow."""

    _extract_done_sig = pyqtSignal(dict)

    def __init__(self, db_path: Optional[Path] = None, on_ask_assistant=None, parent=None):
        super().__init__(parent)
        self._extract_done_sig.connect(self._on_extract_finished)
        self.repo = HerbaRepository(db_path)
        seed_products_if_empty(self.repo)
        self.on_ask_assistant = on_ask_assistant
        self.selected_customer: Optional[Customer] = None
        self.reports_dir = Path(__file__).resolve().parents[2] / "config" / "reports"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

        self.setStyleSheet("""
            QWidget { background-color: #f3f7fa; color: #0f172a; font-family: "Segoe UI", Arial, sans-serif; font-size: 12px; }
            QFrame.Card { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; }
            QPushButton { background-color: #e2e8f0; color: #0f172a; border: none; border-radius: 6px; padding: 6px 10px; font-weight: 600; }
            QPushButton:hover { background-color: #bae6fd; color: #0369a1; }
            QPushButton:checked { background-color: #0284c7; color: #ffffff; }
            QPushButton.Primary { background-color: #0284c7; color: #ffffff; }
            QPushButton.Primary:hover { background-color: #0369a1; }
            QLineEdit, QTextEdit, QComboBox, QListWidget { background-color: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; padding: 5px; color: #0f172a; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Top tab strip
        nav = QHBoxLayout()
        nav.setSpacing(4)
        self._tab_btns = []
        for idx, label in enumerate((
            "Assistant", "Coach Overview", "Customers",
            "Body Comp", "Products", "Reports", "Follow-ups", "Backup"
        )):
            b = QPushButton(label)
            b.setCheckable(True)
            b.clicked.connect(lambda _, i=idx: self.select_tab(i))
            nav.addWidget(b)
            self._tab_btns.append(b)
        nav.addStretch()
        self._tab_btns[0].setChecked(True)
        root.addLayout(nav)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_assistant_tab())
        self.stack.addWidget(self._build_coach_tab())
        self.stack.addWidget(self._build_customers_tab())
        self.stack.addWidget(self._build_body_tab())
        self.stack.addWidget(self._build_products_tab())
        self.stack.addWidget(self._build_reports_tab())
        self.stack.addWidget(self._build_followups_tab())
        self.stack.addWidget(self._build_backup_tab())
        root.addWidget(self.stack, stretch=1)

        self.refresh_all()

    def select_tab(self, index: int) -> None:
        for i, b in enumerate(self._tab_btns):
            b.setChecked(i == index)
        self.stack.setCurrentIndex(index)
        self.refresh_all()

    def _build_assistant_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        self.cust_header = QLabel("<b>Select a customer from Customers tab or add a new customer.</b>")
        add_btn = QPushButton("+ Add Customer")
        add_btn.setProperty("class", "Primary")
        add_btn.clicked.connect(self._on_add_customer)
        top.addWidget(self.cust_header, stretch=1)
        top.addWidget(add_btn)
        lay.addLayout(top)

        row = QHBoxLayout()
        for label, cb in [
            ("Add Reading", self._on_add_reading),
            ("Add Note", self._on_add_note),
            ("PDF Report", self._on_generate_report),
            ("Draft Email", self._on_draft_email),
        ]:
            b = QPushButton(label)
            b.clicked.connect(cb)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)

        self.assistant_box = QTextEdit()
        self.assistant_box.setReadOnly(True)
        lay.addWidget(self.assistant_box, stretch=1)
        return w

    def _build_coach_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        grid = QGridLayout()
        self.dash_cards = {}
        for key, label, r, c in [
            ("active_count", "Active", 0, 0),
            ("new_count", "New (7d)", 0, 1),
            ("follow_ups_due_count", "Follow-ups Due", 0, 2),
            ("updated_this_week_count", "Updated (7d)", 1, 0),
            ("progressing_count", "Progressing", 1, 1),
            ("needing_attention_count", "Attention", 1, 2),
        ]:
            card = QFrame()
            card.setProperty("class", "Card")
            cl = QVBoxLayout(card)
            cl.addWidget(QLabel(label))
            val = QLabel("0")
            val.setStyleSheet("font-size: 20px; font-weight: bold; color: #0284c7;")
            cl.addWidget(val)
            grid.addWidget(card, r, c)
            self.dash_cards[key] = val
        lay.addLayout(grid)

        self.best_lbl = QLabel("Best Progress of the Week: Not enough readings yet.")
        self.best_lbl.setStyleSheet("background:#e6f4f1; color:#0f766e; padding:8px; border-radius:6px; font-weight:600;")
        lay.addWidget(self.best_lbl)

        row = QHBoxLayout()
        cert_btn = QPushButton("Create Best-Progress Certificate")
        cert_btn.setProperty("class", "Primary")
        cert_btn.clicked.connect(self._on_create_certificate)
        row.addWidget(cert_btn)
        if self.on_ask_assistant:
            brief_btn = QPushButton("Ask Herba for Briefing")
            brief_btn.clicked.connect(lambda: self.on_ask_assistant("Give me today's coaching briefing"))
            row.addWidget(brief_btn)
        row.addStretch()
        lay.addLayout(row)
        lay.addStretch()
        return w

    def _build_customers_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        self.cust_search = QLineEdit()
        self.cust_search.setPlaceholderText("Search customers...")
        self.cust_search.textChanged.connect(self.refresh_customers)
        add_btn = QPushButton("+ Add Customer")
        add_btn.setProperty("class", "Primary")
        add_btn.clicked.connect(self._on_add_customer)
        del_btn = QPushButton("Delete Selected")
        del_btn.clicked.connect(self._on_delete_customer)
        top.addWidget(self.cust_search)
        top.addWidget(add_btn)
        top.addWidget(del_btn)
        lay.addLayout(top)
        self.cust_list = QListWidget()
        self.cust_list.itemClicked.connect(self._on_cust_clicked)
        lay.addWidget(self.cust_list)
        return w

    def _build_body_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Body Composition Snapshot & Comparison</b>"))
        top.addStretch()
        ext_btn = QPushButton("Extract from Screenshot")
        ext_btn.clicked.connect(self._on_extract_screenshot)
        b = QPushButton("+ Add Reading")
        b.setProperty("class", "Primary")
        b.clicked.connect(self._on_add_reading)
        top.addWidget(ext_btn)
        top.addWidget(b)
        lay.addLayout(top)
        self.body_box = QTextEdit()
        self.body_box.setReadOnly(True)
        lay.addWidget(self.body_box)
        return w

    def _build_products_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        self.prod_search = QLineEdit()
        self.prod_search.setPlaceholderText("Search products...")
        self.prod_search.textChanged.connect(self.refresh_products)
        self.prod_style = QComboBox()
        self.prod_style.addItems(["customer", "coach"])
        self.prod_style.currentTextChanged.connect(self._on_prod_clicked)
        add_p = QPushButton("+ Add")
        add_p.setProperty("class", "Primary")
        add_p.clicked.connect(self._on_add_product)
        edit_p = QPushButton("Edit")
        edit_p.clicked.connect(self._on_edit_product)
        top.addWidget(self.prod_search)
        top.addWidget(self.prod_style)
        top.addWidget(add_p)
        top.addWidget(edit_p)
        lay.addLayout(top)
        self.prod_list = QListWidget()
        self.prod_list.itemClicked.connect(self._on_prod_clicked)
        lay.addWidget(self.prod_list, stretch=1)
        self.prod_detail = QTextEdit()
        self.prod_detail.setReadOnly(True)
        lay.addWidget(self.prod_detail, stretch=1)
        return w

    def _build_reports_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("<b>Generated PDF Reports & Certificates</b>"))
        self.rep_list = QListWidget()
        lay.addWidget(self.rep_list)
        return w

    def _build_followups_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Follow-ups</b>"))
        top.addStretch()
        sched_btn = QPushButton("+ Schedule Follow-up")
        sched_btn.setProperty("class", "Primary")
        sched_btn.clicked.connect(self._on_schedule_followup)
        comp_btn = QPushButton("Mark Completed")
        comp_btn.clicked.connect(self._on_complete_followup)
        top.addWidget(sched_btn)
        top.addWidget(comp_btn)
        lay.addLayout(top)
        self.fu_list = QListWidget()
        lay.addWidget(self.fu_list)
        return w

    def _build_backup_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        coach = self.repo.get_coach()
        form = QFormLayout()
        self.coach_name = QLineEdit(coach.name)
        self.coach_email = QLineEdit(coach.email)
        form.addRow("Coach Name:", self.coach_name)
        form.addRow("Coach Email:", self.coach_email)
        lay.addLayout(form)
        save_btn = QPushButton("Save Coach Profile")
        save_btn.setProperty("class", "Primary")
        save_btn.clicked.connect(self._on_save_coach)
        lay.addWidget(save_btn)

        row = QHBoxLayout()
        b1 = QPushButton("Export SQLite")
        b1.clicked.connect(self._on_export_db)
        b2 = QPushButton("Export JSON")
        b2.clicked.connect(self._on_export_json)
        b3 = QPushButton("Restore SQLite")
        b3.clicked.connect(self._on_restore_db)
        row.addWidget(b1)
        row.addWidget(b2)
        row.addWidget(b3)
        lay.addLayout(row)
        lay.addStretch()
        return w

    def refresh_all(self):
        self.refresh_customers()
        self.refresh_coach()
        self.refresh_products()
        self.refresh_reports()
        self.refresh_followups()

    def refresh_customers(self):
        q = self.cust_search.text() if hasattr(self, "cust_search") else ""
        self.cust_list.clear()
        for c in self.repo.find_customers(q):
            item = QListWidgetItem(f"{c.name} — {c.status} (Consent: {c.consent_status})")
            item.setData(Qt.ItemDataRole.UserRole, c.id)
            self.cust_list.addItem(item)

    def refresh_coach(self):
        s = get_coach_dashboard_summary(self.repo)
        for k, lbl in self.dash_cards.items():
            lbl.setText(str(s.get(k, 0)))
        best = s["best_of_week"]
        self.best_lbl.setText(
            f"Best Progress of the Week: {best['customer'].name} ({best['basis']})"
            if best else "Best Progress of the Week: Not enough readings yet."
        )

    def refresh_products(self):
        q = self.prod_search.text() if hasattr(self, "prod_search") else ""
        self.prod_list.clear()
        for p in self.repo.list_products(q):
            item = QListWidgetItem(f"{p.name} ({p.category})")
            item.setData(Qt.ItemDataRole.UserRole, p)
            self.prod_list.addItem(item)

    def refresh_reports(self):
        self.rep_list.clear()
        for f in sorted(self.reports_dir.glob("*.*"), reverse=True):
            if f.suffix.lower() in (".pdf", ".html"):
                self.rep_list.addItem(str(f))

    def refresh_followups(self):
        self.fu_list.clear()
        for fu in self.repo.get_follow_ups():
            c = self.repo.get_customer(fu.customer_id)
            cname = c.name if c else f"Customer #{fu.customer_id}"
            item = QListWidgetItem(f"{fu.due_at[:10]} | {cname} | {fu.status} — {fu.summary}")
            item.setData(Qt.ItemDataRole.UserRole, fu.id)
            self.fu_list.addItem(item)

    def _on_cust_clicked(self, item: QListWidgetItem):
        self.selected_customer = self.repo.get_customer(item.data(Qt.ItemDataRole.UserRole))
        self._update_cust_view()
        self.select_tab(0)

    def _update_cust_view(self):
        c = self.selected_customer
        if not c:
            return
        self.cust_header.setText(
            f"<b>{c.name}</b> | Goal: {c.goal or 'Not set'} | Consent: {c.consent_status}"
        )
        readings = self.repo.get_readings(c.id, limit=2)
        latest = readings[0] if len(readings) >= 1 else None
        prev = readings[1] if len(readings) >= 2 else None
        comp = compare_readings(latest, prev)
        lines = [f"Summary: {' '.join(comp['summary_lines'])}", ""]
        if latest:
            lines.append(f"Latest Reading ({latest.measured_at[:10]}, source: {latest.source_type}):")
            for field, label, unit in METRIC_SPECS:
                val = getattr(latest, field, None)
                lines.append(f"  - {label}: {val if val is not None and val != '' else 'Not recorded'} {unit}".rstrip())
        txt = "\n".join(lines)
        self.assistant_box.setPlainText(txt)
        self.body_box.setPlainText(txt)

    def _on_add_customer(self):
        dlg = AddCustomerDialog(self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            self.selected_customer = self.repo.add_customer(dlg.to_customer())
            self.refresh_all()
            self._update_cust_view()

    def _on_add_reading(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        dlg = AddReadingDialog(self.selected_customer, self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            self.repo.add_reading(dlg.to_reading())
            self.refresh_all()
            self._update_cust_view()

    def _on_add_note(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        note, ok = QInputDialog.getText(self, "Add Note", "Coach note:")
        if ok and note.strip():
            self.repo.add_note(self.selected_customer.id, note.strip())
            self._update_cust_view()

    def _on_generate_report(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        readings = self.repo.get_readings(self.selected_customer.id, limit=2)
        if not readings:
            QMessageBox.information(self, "No Readings", "Add a body-composition reading first.")
            return
        coach = self.repo.get_coach()
        out = self.reports_dir / f"report_{self.selected_customer.id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        generate_body_composition_pdf(
            out, coach, self.selected_customer, readings[0], readings[1] if len(readings) > 1 else None
        )
        self.refresh_reports()
        QMessageBox.information(self, "Report Generated", f"Saved PDF to:\n{out}")

    def _on_draft_email(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        c = self.selected_customer
        coach = self.repo.get_coach()
        latest_pdfs = sorted(self.reports_dir.glob(f"report_{c.id}_*.pdf"), reverse=True)
        attachments = [str(latest_pdfs[0])] if latest_pdfs else []
        dlg = EmailPreviewDialog(
            c, f"Wellness Check-in — {c.name}",
            f"Hi {c.name},\n\nChecking in on your wellness goals.\n\nBest,\n{coach.name}",
            attachments=attachments,
            parent=self,
        )
        if dlg.exec() == dlg.DialogCode.Accepted:
            provider = EmailProvider()
            draft = provider.create_draft(c, dlg.subject_edit.text(), dlg.body_edit.toPlainText(), attachments)
            saved = self.repo.save_draft(draft)
            res = provider.open_for_review(saved, c.email)
            self.repo.mark_draft_opened(saved.id)
            extra = f"\n{res['note']}" if res.get("note") else ""
            QMessageBox.information(self, "Email Ready", f"Mail client opened: {res['opened']}{extra}")

    def _on_delete_customer(self):
        item = self.cust_list.currentItem()
        if not item:
            QMessageBox.information(self, "Select Customer", "Please select a customer to delete.")
            return
        cid = item.data(Qt.ItemDataRole.UserRole)
        c = self.repo.get_customer(cid)
        if not c:
            return
        ans = QMessageBox.question(
            self, "Confirm Delete", f"Delete customer '{c.name}' and all their local records?"
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.repo.delete_customer(cid)
            if self.selected_customer and self.selected_customer.id == cid:
                self.selected_customer = None
                self.assistant_box.clear()
                self.body_box.clear()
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
        if dlg.exec() == dlg.DialogCode.Accepted:
            self.repo.add_reading(dlg.to_reading())
            self.refresh_all()
            self._update_cust_view()

    def _on_add_product(self):
        dlg = AddEditProductDialog(parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            self.repo.upsert_product(dlg.to_product())
            self.refresh_products()

    def _on_edit_product(self):
        item = self.prod_list.currentItem()
        if not item:
            QMessageBox.information(self, "Select Product", "Please select a product to edit.")
            return
        dlg = AddEditProductDialog(product=item.data(Qt.ItemDataRole.UserRole), parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            self.repo.upsert_product(dlg.to_product())
            self.refresh_products()

    def _on_schedule_followup(self):
        if not self.selected_customer:
            QMessageBox.information(self, "Select Customer", "Please select a customer first.")
            return
        due, ok = QInputDialog.getText(self, "Schedule Follow-up", "Due date (YYYY-MM-DD):")
        if not ok or not due.strip():
            return
        summary, _ = QInputDialog.getText(self, "Follow-up Topic", "Optional summary:")
        self.repo.add_follow_up(self.selected_customer.id, due.strip(), summary.strip())
        self.refresh_all()
        self._update_cust_view()

    def _on_complete_followup(self):
        item = self.fu_list.currentItem()
        if not item:
            QMessageBox.information(self, "Select Follow-up", "Please select a follow-up to complete.")
            return
        fid = item.data(Qt.ItemDataRole.UserRole)
        self.repo.complete_follow_up(fid)
        self.refresh_all()

    def _on_create_certificate(self):
        s = get_coach_dashboard_summary(self.repo)
        best = s["best_of_week"]
        if not best:
            QMessageBox.information(self, "No Candidate", "Need at least two readings to identify progress.")
            return
        coach = self.repo.get_coach()
        c = best["customer"]
        out = self.reports_dir / f"certificate_{c.id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        generate_certificate_pdf(out, coach, c, "This Week", best["basis"])
        self.refresh_reports()
        QMessageBox.information(self, "Certificate Created", f"Saved certificate to:\n{out}")

    def _on_prod_clicked(self, *_):
        item = self.prod_list.currentItem()
        if not item:
            return
        p = item.data(Qt.ItemDataRole.UserRole)
        self.prod_detail.setPlainText(format_product_explanation(p, style=self.prod_style.currentText()))

    def _on_save_coach(self):
        coach = self.repo.get_coach()
        coach.name = self.coach_name.text().strip() or "Coach"
        coach.email = self.coach_email.text().strip()
        self.repo.save_coach(coach)
        QMessageBox.information(self, "Saved", "Coach profile updated.")

    def _on_export_db(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export SQLite", "herbaraj_backup.db", "SQLite (*.db)")
        if path:
            export_database_copy(Path(path))
            QMessageBox.information(self, "Exported", f"Backed up to {path}")

    def _on_export_json(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export JSON", "herbaraj_export.json", "JSON (*.json)")
        if path:
            export_json_snapshot(Path(path))
            QMessageBox.information(self, "Exported", f"Exported to {path}")

    def _on_restore_db(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore SQLite", "", "SQLite (*.db)")
        if path and QMessageBox.question(self, "Confirm Restore", "Replace current database?") == QMessageBox.StandardButton.Yes:
            restore_database_copy(Path(path))
            self.refresh_all()
            QMessageBox.information(self, "Restored", "Database restored.")
