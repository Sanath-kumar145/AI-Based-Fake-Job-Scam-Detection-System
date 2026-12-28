"""Email service abstraction for sending password reset notifications."""

import smtplib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage

from flask import Flask, current_app


@dataclass(frozen=True)
class EmailDeliveryResult:
    """Outcome of an outbound email delivery attempt."""

    sent: bool
    status: str  # 'sent', 'not_configured', or 'failed'
    message: str


class EmailService(ABC):
    """Abstract email sender interface so delivery backends can be swapped."""

    @abstractmethod
    def send_password_reset_email(
        self, recipient_email: str, reset_link: str
    ) -> EmailDeliveryResult:
        """Send a password reset email containing a single-use reset link."""


class SMTPEmailService(EmailService):
    """SMTP-backed email service configured via Flask environment variables."""

    def __init__(self, app: Flask) -> None:
        self._server = (app.config.get("MAIL_SERVER") or "").strip()
        self._port = int(app.config.get("MAIL_PORT", 587))
        self._use_tls = bool(app.config.get("MAIL_USE_TLS", True))
        self._username = (app.config.get("MAIL_USERNAME") or "").strip()
        self._password = app.config.get("MAIL_PASSWORD") or ""
        self._sender = (app.config.get("MAIL_FROM") or self._username).strip()

    def is_configured(self) -> bool:
        """Return True when required SMTP credentials and sender are configured."""
        return bool(self._server and self._username and self._password and self._sender)

    def send_password_reset_email(
        self, recipient_email: str, reset_link: str
    ) -> EmailDeliveryResult:
        """Send a password reset link over SMTP when configured.

        Never logs credentials, recipient addresses, or reset links.
        """
        if not self.is_configured():
            return EmailDeliveryResult(
                sent=False,
                status="not_configured",
                message="Email delivery service is not configured.",
            )

        msg = EmailMessage()
        msg["Subject"] = "Reset Your Password"
        msg["From"] = self._sender
        msg["To"] = recipient_email
        msg.set_content(
            "You requested a password reset for your account.\n\n"
            f"Use the link below to set a new password:\n{reset_link}\n\n"
            "If you did not request this, you can safely ignore this email."
        )

        try:
            with smtplib.SMTP(self._server, self._port, timeout=10) as smtp:
                if self._use_tls:
                    smtp.starttls()
                smtp.login(self._username, self._password)
                smtp.send_message(msg)
            return EmailDeliveryResult(
                sent=True,
                status="sent",
                message="Password reset email sent.",
            )
        except (smtplib.SMTPException, OSError):
            return EmailDeliveryResult(
                sent=False,
                status="failed",
                message="Email delivery failed.",
            )


def get_email_service(app: Flask | None = None) -> EmailService:
    """Return the configured EmailService instance for the active Flask app."""
    target_app = app if app is not None else current_app
    service = target_app.extensions.get("email_service")
    if service is None:
        service = SMTPEmailService(target_app)
        target_app.extensions["email_service"] = service
    return service
