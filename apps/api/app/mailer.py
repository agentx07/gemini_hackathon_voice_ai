"""Sign-up mail. The screen names the address the shopkeeper typed. The message goes to one inbox."""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from .config import settings


class MailError(Exception):
    pass


def notify_address() -> str:
    return settings.signup_notify_email.strip()


def message_body(details: dict, code: str) -> str:
    return "\n".join(
        [
            "A shop asked to sign up.",
            "",
            f"Name: {details['display_name']}",
            f"Username: {details['username']}",
            f"Email on the form: {details['email']}",
            f"Shop: {details['shop_name']}",
            f"GSTIN: {details['gstin']}",
            f"Street: {details['street']}",
            f"State: {details['state']}",
            f"Area: {details['area']}",
            "Country: India",
            "",
            f"Code: {code}",
            "This code works for 60 seconds.",
            "The password is not in this mail.",
        ]
    )


def build_message(details: dict, code: str) -> EmailMessage:
    sender = settings.smtp_from.strip() or settings.smtp_user.strip()
    message = EmailMessage()
    message["Subject"] = "Shop sign-up code"
    message["From"] = sender
    message["To"] = notify_address()
    message.set_content(message_body(details, code))
    return message


def send_signup(details: dict, code: str) -> None:
    host = settings.smtp_host.strip()
    user = settings.smtp_user.strip()
    password = settings.smtp_password
    recipient = notify_address()
    if not host or not user or not password or not recipient:
        raise MailError("mail is not configured")
    try:
        context = ssl.create_default_context()
        if int(settings.smtp_port) == 465:
            smtp = smtplib.SMTP_SSL(host, 465, timeout=30, context=context)
        else:
            smtp = smtplib.SMTP(host, settings.smtp_port, timeout=30)
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
        with smtp:
            smtp.login(user, password)
            smtp.send_message(build_message(details, code))
    except (OSError, smtplib.SMTPException) as exc:
        raise MailError("mail was not accepted") from exc
