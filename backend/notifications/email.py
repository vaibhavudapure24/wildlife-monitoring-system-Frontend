"""
Email alert notification service via SMTP with TLS encryption.
"""

from typing import List, Optional
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.image import MIMEImage

from utils.logger import get_logger

logger = get_logger(__name__)


class EmailNotifier:
    """
    Dispatches formatted security and health alerts to ranger email lists.
    """
    def __init__(
        self,
        smtp_host: Optional[str] = None,
        smtp_port: Optional[int] = None,
        smtp_user: Optional[str] = None,
        smtp_password: Optional[str] = None,
    ):
        self.host = smtp_host or os.getenv("SMTP_HOST", "smtp.gmail.com")
        self.port = int(smtp_port or os.getenv("SMTP_PORT", 587))
        self.user = smtp_user or os.getenv("SMTP_USER", "")
        self.password = smtp_password or os.getenv("SMTP_PASSWORD", "")
        self.is_configured = bool(self.user and self.password)

    def _resolve_credentials(self) -> tuple[str, int, str, str]:
        host = os.getenv("SMTP_HOST", self.host or "smtp.gmail.com")
        port = int(os.getenv("SMTP_PORT", self.port or 587))
        user = (os.getenv("SMTP_USER") or self.user or "").strip()
        # Strip whitespace inside Gmail 16-char app passwords (`xxxx xxxx xxxx xxxx`)
        password = (os.getenv("SMTP_PASSWORD") or self.password or "").replace(" ", "").strip()
        return host, port, user, password

    def send_html_alert(
        self,
        *,
        recipients: List[str],
        subject: str,
        html_body: str,
        text_body: str = "",
        snapshot_path: Optional[str] = None,
    ) -> tuple[bool, Optional[str]]:
        """Send an HTML + plain-text emergency email with optional screenshot attachment."""
        host, port, user, password = self._resolve_credentials()
        clean_recipients = [r.strip() for r in recipients if r and r.strip()]
        if not clean_recipients:
            return False, "No email recipients configured"
        if not (user and password):
            return False, "SMTP_USER / SMTP_PASSWORD not configured in backend environment"

        try:
            msg = MIMEMultipart("related")
            msg["From"] = user
            msg["To"] = ", ".join(clean_recipients)
            msg["Subject"] = subject

            alt = MIMEMultipart("alternative")
            if text_body:
                alt.attach(MIMEText(text_body, "plain", "utf-8"))
            alt.attach(MIMEText(html_body, "html", "utf-8"))
            msg.attach(alt)

            if snapshot_path and os.path.exists(snapshot_path):
                with open(snapshot_path, "rb") as f:
                    img_data = f.read()
                img = MIMEImage(img_data)
                img.add_header("Content-Disposition", "attachment", filename=os.path.basename(snapshot_path))
                msg.attach(img)

            with smtplib.SMTP(host, port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.login(user, password)
                server.send_message(msg)

            logger.info(f"Sent threat email '{subject}' to {clean_recipients}")
            return True, None
        except Exception as exc:
            logger.error(f"Failed to send email alert: {exc}")
            return False, str(exc)

    def send_alert(
        self,
        recipients: List[str],
        subject: str,
        message: str,
        snapshot_path: Optional[str] = None,
    ) -> bool:
        _, _, user, password = self._resolve_credentials()
        if not (user and password):
            logger.info(f"[Mock Email] To: {recipients} | Subject: {subject} | Body: {message}")
            return True

        html_body = f"""
        <html>
        <body>
            <h2 style="color: #e74c3c;">Wildlife System Alert Notification</h2>
            <p><strong>Details:</strong> {message}</p>
            <hr>
            <p style="font-size: 0.8em; color: #7f8c8d;">Autonomous AI Wildlife Monitoring System</p>
        </body>
        </html>
        """
        ok, _ = self.send_html_alert(
            recipients=recipients,
            subject=f"[WILDLIFE ALERT] {subject}",
            html_body=html_body,
            text_body=message,
            snapshot_path=snapshot_path,
        )
        return ok
