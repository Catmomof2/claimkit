"""Email transport for APPROVED follow-up drafts only.

Providers, via environment only (no credentials in code), in order:
1. Resend — RESEND_API_KEY + CLAIMKIT_EMAIL_FROM
2. SMTP   — SMTP_HOST (+ SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD,
            SMTP_USE_TLS) + CLAIMKIT_EMAIL_FROM

This module only transports a message it is handed. The human-approval
gate lives in automation/followups.py: nothing calls send_email()
without an approval record, and demo mode never calls it at all.
"""
import os
import re
import smtplib
import uuid
from email.message import EmailMessage

import httpx

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PLACEHOLDER_DOMAINS = {"example.com", "example.org", "example.net"}


class EmailNotConfigured(Exception):
    """Real-data mode but no provider/from configured (fail closed)."""


class InvalidRecipient(Exception):
    pass


class EmailSendError(Exception):
    """Provider failure; message is sanitized, never contains secrets."""


def validate_recipient(to: str | None) -> str:
    to = (to or "").strip()
    if not EMAIL_RE.match(to):
        raise InvalidRecipient(f"Invalid recipient email: {to or '(missing)'}")
    domain = to.rsplit("@", 1)[1].lower()
    if domain in PLACEHOLDER_DOMAINS or any(
            domain.endswith("." + d) for d in PLACEHOLDER_DOMAINS):
        raise InvalidRecipient(
            f"Recipient {to} is a placeholder address; set a real "
            "counterparty contact before sending.")
    return to


def _from_address() -> str | None:
    return os.environ.get("CLAIMKIT_EMAIL_FROM") or None


def provider_name() -> str | None:
    if os.environ.get("RESEND_API_KEY") and _from_address():
        return "resend"
    if os.environ.get("SMTP_HOST") and _from_address():
        return "smtp"
    return None


def configured() -> bool:
    return provider_name() is not None


def send_email(to: str, subject: str, body: str) -> tuple[str, str]:
    """Send one message; returns (provider, provider_message_id)."""
    provider = provider_name()
    if provider is None:
        raise EmailNotConfigured(
            "Email sending is not configured. Set RESEND_API_KEY + "
            "CLAIMKIT_EMAIL_FROM, or SMTP_HOST (+ SMTP_USERNAME/"
            "SMTP_PASSWORD) + CLAIMKIT_EMAIL_FROM.")
    to = validate_recipient(to)
    if provider == "resend":
        return "resend", _send_resend(to, subject, body)
    return "smtp", _send_smtp(to, subject, body)


def _send_resend(to: str, subject: str, body: str) -> str:
    try:
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"},
            json={"from": _from_address(), "to": [to],
                  "subject": subject, "text": body},
            timeout=30.0)
        resp.raise_for_status()
        message_id = resp.json().get("id")
    except httpx.HTTPStatusError as exc:
        raise EmailSendError(
            f"Resend rejected the send (HTTP {exc.response.status_code}). "
            "Check the from-address/domain and API key.") from None
    except httpx.HTTPError:
        raise EmailSendError("Could not reach Resend; try again.") from None
    if not message_id:
        raise EmailSendError("Resend returned no message id.")
    return str(message_id)


def _send_smtp(to: str, subject: str, body: str) -> str:
    msg = EmailMessage()
    msg["From"] = _from_address()
    msg["To"] = to
    msg["Subject"] = subject
    message_id = f"<{uuid.uuid4().hex}@claimkit>"
    msg["Message-ID"] = message_id
    msg.set_content(body)
    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT") or 587)
    use_tls = (os.environ.get("SMTP_USE_TLS") or "true").lower() not in ("0", "false", "no")
    try:
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            if use_tls:
                smtp.starttls()
            username = os.environ.get("SMTP_USERNAME")
            if username:
                smtp.login(username, os.environ.get("SMTP_PASSWORD") or "")
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError):
        raise EmailSendError(
            "SMTP send failed. Check SMTP_HOST/PORT/credentials and "
            "the from-address.") from None
    return message_id
