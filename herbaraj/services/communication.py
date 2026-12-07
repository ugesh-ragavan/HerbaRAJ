"""Extensible communication provider interface (Email only for Version 1)."""
from __future__ import annotations

import urllib.parse
import webbrowser
from abc import ABC, abstractmethod
from typing import List, Optional

from herbaraj.data.models import CommunicationDraft, Customer


class CommunicationProvider(ABC):
    """Abstract base for coach-approved customer communication."""

    @abstractmethod
    def create_draft(
        self,
        customer: Customer,
        subject: str,
        body: str,
        attachments: Optional[List[str]] = None,
    ) -> CommunicationDraft:
        ...

    @abstractmethod
    def preview(self, draft: CommunicationDraft) -> str:
        ...

    @abstractmethod
    def open_for_review(self, draft: CommunicationDraft) -> dict:
        ...


class EmailProvider(CommunicationProvider):
    """Version 1 email provider using the coach's default mail client + clipboard fallback."""

    def create_draft(
        self,
        customer: Customer,
        subject: str,
        body: str,
        attachments: Optional[List[str]] = None,
    ) -> CommunicationDraft:
        return CommunicationDraft(
            customer_id=customer.id or 0,
            channel="email",
            subject=subject.strip(),
            body=body.strip(),
            attachment_paths=list(attachments or []),
            status="draft",
        )

    def preview(self, draft: CommunicationDraft, recipient_email: str = "") -> str:
        lines = [
            f"To: {recipient_email or '(no email on file)'}",
            f"Subject: {draft.subject}",
        ]
        if draft.attachment_paths:
            lines.append(f"Attachments: {', '.join(draft.attachment_paths)}")
        lines.append("-" * 40)
        lines.append(draft.body)
        return "\n".join(lines)

    def open_for_review(
        self,
        draft: CommunicationDraft,
        recipient_email: str = "",
    ) -> dict:
        """Open default mail client with mailto: and copy body to clipboard as fallback."""
        copied_to_clipboard = False
        try:
            import pyperclip
            pyperclip.copy(draft.body)
            copied_to_clipboard = True
        except Exception:
            pass

        params = urllib.parse.urlencode(
            {"subject": draft.subject, "body": draft.body},
            quote_via=urllib.parse.quote,
        )
        mailto_url = f"mailto:{urllib.parse.quote(recipient_email)}?{params}"

        opened = False
        try:
            opened = webbrowser.open(mailto_url)
        except Exception:
            opened = False

        note = ""
        if draft.attachment_paths:
            note = (
                "Note: Default mailto links cannot attach files automatically. "
                "Please attach the generated PDF from: " + ", ".join(draft.attachment_paths)
            )

        return {
            "opened": opened,
            "copied_to_clipboard": copied_to_clipboard,
            "note": note,
        }
