from __future__ import annotations

import smtplib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from dataclasses import dataclass
from email.message import EmailMessage
from iam.config import get_iam_settings


@dataclass(frozen=True)
class SentEmail:
    to: str
    subject: str
    body: str


class InMemoryEmailTransport:
    def __init__(self) -> None:
        self.outbox: list[SentEmail] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.outbox.append(SentEmail(to=to, subject=subject, body=body))

    def clear(self) -> None:
        self.outbox.clear()


_memory_transport = InMemoryEmailTransport()


def get_memory_email_transport() -> InMemoryEmailTransport:
    return _memory_transport


def send_email(to: str, subject: str, body: str, html_body: str | None = None) -> None:
    s = get_iam_settings()
    if s.email_provider == "memory":
        _memory_transport.send(to=to, subject=subject, body=body)
        return
    if s.email_provider in {"smtp", "local"}:
        msg = EmailMessage()
        msg["From"] = s.email_from
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")
        if s.email_provider == "local":
            if s.environment != "development":
                raise RuntimeError("Local email delivery is development-only")
            # Keep dev mail out of the project, web roots, logs, and HTTP responses.
            folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "OFC360" / "outbox"
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            with NamedTemporaryFile(dir=folder, suffix=".eml", delete=False) as file:
                file.write(msg.as_bytes())
            return
        if not s.smtp_host or not s.email_from:
            raise RuntimeError("SMTP provider configured without P2_SMTP_HOST / P2_EMAIL_FROM")
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as server:
            server.starttls()
            if s.smtp_user and s.smtp_password:
                server.login(s.smtp_user, s.smtp_password)
            server.send_message(msg)
        return
    raise RuntimeError(f"Unsupported email provider: {s.email_provider}")
