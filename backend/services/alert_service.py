"""
Centralized Alert & Notification Service.

Evaluates wildlife & BMS rules with per-(type, entity) cooldown to avoid spam,
persists Alert rows, and safely dispatches SMTP Email, Telegram Bot API, and
Twilio SMS notifications (never crashing the pipeline on transport errors).
"""

from __future__ import annotations

import datetime as dt
import os
import threading
import time
from typing import Any, Dict, Optional, Tuple

from database.database import session_scope
from database.models import Alert, AlertSeverity, AlertType
from notifications.email import EmailNotifier
from notifications.telegram import TelegramNotifier
from notifications.twilio_sms import TwilioSMSNotifier
from utils.logger import get_logger

logger = get_logger(__name__)


class AlertService:
    """Thread-safe alert generator with cooldown throttling and multi-channel notifications."""

    def __init__(self, cooldown_seconds: Optional[float] = None) -> None:
        self._lock = threading.Lock()
        self.cooldown_seconds = (
            cooldown_seconds
            if cooldown_seconds is not None
            else float(os.getenv("ALERT_COOLDOWN_SECONDS", "120.0"))
        )
        self._last_sent: Dict[Tuple[str, str], float] = {}
        self.email_notifier = EmailNotifier()
        self.telegram_notifier = TelegramNotifier()
        self.sms_notifier = TwilioSMSNotifier()

    def _is_in_cooldown(self, alert_type: str, entity_key: str) -> bool:
        now = time.monotonic()
        key = (alert_type.lower(), str(entity_key))
        with self._lock:
            last = self._last_sent.get(key)
            if last is not None and (now - last) < self.cooldown_seconds:
                return True
            self._last_sent[key] = now
            return False

    def clear_cooldowns(self) -> None:
        with self._lock:
            self._last_sent.clear()

    def _dispatch_notifications(self, severity: str, title: str, message: str, snapshot_path: Optional[str] = None) -> Dict[str, bool]:
        results = {"email": False, "telegram": False, "sms": False}

        # Email
        try:
            recipients_raw = os.getenv("ALERT_EMAIL_RECIPIENTS", "")
            recipients = [r.strip() for r in recipients_raw.split(",") if r.strip()]
            if self.email_notifier.user and self.email_notifier.password and recipients:
                results["email"] = bool(
                    self.email_notifier.send_alert(
                        recipients=recipients,
                        subject=f"[{severity.upper()}] {title}",
                        message=message,
                        snapshot_path=snapshot_path,
                    )
                )
        except Exception as exc:
            logger.error(f"Email notification dispatch error (ignored): {exc}")

        # Telegram
        try:
            if self.telegram_notifier.bot_token and self.telegram_notifier.chat_id:
                results["telegram"] = bool(
                    self.telegram_notifier.send_alert(
                        message=f"{title}: {message}",
                        severity=severity.upper(),
                        snapshot_path=snapshot_path,
                    )
                )
        except Exception as exc:
            logger.error(f"Telegram notification dispatch error (ignored): {exc}")

        # Twilio SMS (critical / high only by default)
        try:
            to_phone = os.getenv("ALERT_PHONE_NUMBER") or os.getenv("ALERT_SMS_TO", "")
            if (
                severity.lower() == "critical"
                and getattr(self.sms_notifier, "is_configured", False)
                and to_phone
            ):
                results["sms"] = bool(self.sms_notifier.send_sms(to_phone=to_phone, message=f"[{severity.upper()}] {title}: {message}"))
        except Exception as exc:
            logger.error(f"Twilio SMS notification dispatch error (ignored): {exc}")

        return results

    def raise_alert(
        self,
        *,
        alert_type: str,
        severity: str,
        message: str,
        entity_key: str = "global",
        animal_id: Optional[int] = None,
        camera_id: Optional[str] = None,
        zone_name: Optional[str] = None,
        gps_lat: Optional[float] = None,
        gps_lon: Optional[float] = None,
        snapshot_path: Optional[str] = None,
        bypass_cooldown: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Persist an alert and notify configured channels if not throttled by cooldown."""
        if not bypass_cooldown and self._is_in_cooldown(alert_type, entity_key):
            return None

        notify_res = self._dispatch_notifications(
            severity=severity,
            title=alert_type.replace("_", " ").title(),
            message=message,
            snapshot_path=snapshot_path,
        )

        try:
            norm_type = (alert_type or "anomaly_generic").strip()
            if norm_type.upper() in AlertType.__members__:
                norm_type = AlertType[norm_type.upper()].value
            else:
                try:
                    norm_type = AlertType(norm_type.lower()).value
                except ValueError:
                    norm_type = AlertType.GENERIC.value

            norm_sev = (severity or "warning").strip()
            if norm_sev.upper() in AlertSeverity.__members__:
                norm_sev = AlertSeverity[norm_sev.upper()].value
            else:
                try:
                    norm_sev = AlertSeverity(norm_sev.lower()).value
                except ValueError:
                    norm_sev = AlertSeverity.warning.value

            with session_scope() as db:
                alert = Alert(
                    animal_id=animal_id,
                    alert_type=norm_type,
                    severity=norm_sev,
                    message=message,
                    timestamp=dt.datetime.now(dt.timezone.utc),
                    camera_id=camera_id,
                    zone_name=zone_name,
                    gps_lat=gps_lat,
                    gps_lon=gps_lon,
                    snapshot_path=snapshot_path,
                    acknowledged=False,
                    notified_email=notify_res["email"],
                    notified_telegram=notify_res["telegram"],
                    notified_sms=notify_res["sms"],
                )
                db.add(alert)
                db.flush()
                return {
                    "id": alert.id,
                    "alert_type": alert.alert_type,
                    "severity": alert.severity,
                    "message": alert.message,
                    "camera_id": alert.camera_id,
                    "zone_name": alert.zone_name,
                    "timestamp": alert.timestamp.isoformat(),
                    "notified": notify_res,
                }
        except Exception as exc:
            logger.error(f"Failed saving alert to database: {exc}")
            return None

    def test_channel(self, channel: str, target: Optional[str] = None) -> Dict[str, Any]:
        """
        Test SMTP email, Telegram Bot API, or Twilio SMS configuration without faking delivery.
        Returns clear configuration status when credentials are absent.
        """
        ch = channel.lower().strip()
        test_msg = f"Wildlife Monitoring System test notification ({dt.datetime.now(dt.timezone.utc).isoformat()})"

        if ch == "email":
            recipient = target or os.getenv("ALERT_EMAIL_RECIPIENTS", "").split(",")[0].strip()
            if not (self.email_notifier.user and self.email_notifier.password and recipient):
                return {
                    "channel": "email",
                    "configured": False,
                    "sent": False,
                    "message": "SMTP credentials missing (set SMTP_USER, SMTP_PASSWORD, ALERT_EMAIL_RECIPIENTS).",
                }
            ok = self.email_notifier.send_alert([recipient], "Wildlife System Test Alert", test_msg)
            return {"channel": "email", "configured": True, "sent": bool(ok), "recipient": recipient}

        if ch == "telegram":
            if not (self.telegram_notifier.bot_token and self.telegram_notifier.chat_id):
                return {
                    "channel": "telegram",
                    "configured": False,
                    "sent": False,
                    "message": "Telegram Bot credentials missing (set TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID).",
                }
            ok = self.telegram_notifier.send_alert(test_msg, severity="INFO")
            return {"channel": "telegram", "configured": True, "sent": bool(ok)}

        if ch in ("sms", "twilio"):
            to_phone = target or os.getenv("ALERT_PHONE_NUMBER") or os.getenv("ALERT_SMS_TO", "")
            if not (getattr(self.sms_notifier, "is_configured", False) and to_phone):
                return {
                    "channel": "sms",
                    "configured": False,
                    "sent": False,
                    "message": "Twilio credentials missing (set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER, ALERT_PHONE_NUMBER).",
                }
            ok = self.sms_notifier.send_sms(to_phone=to_phone, message=test_msg)
            return {"channel": "sms", "configured": True, "sent": bool(ok), "to": to_phone}

        raise ValueError(f"Unsupported notification channel '{channel}'. Expected: email, telegram, sms.")


alert_service = AlertService()
