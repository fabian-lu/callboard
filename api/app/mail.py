"""Plain-text mail via smtplib. Without SMTP_HOST the mail (incl. its link) is only logged, so local dev works."""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .config import settings

log = logging.getLogger("callboard.mail")

# Test hook: when set to a list, every outgoing mail is also appended as {"to", "subject", "body"}.
outbox: list[dict] | None = None


def send(to: str, subject: str, body: str) -> None:
    """Never raises: a failing mail server must not break registration or reveal anything to the caller."""
    if outbox is not None:
        outbox.append({"to": to, "subject": subject, "body": body})
    if not settings.smtp_host:
        log.warning("SMTP_HOST not set; mail not sent.\nTo: %s\nSubject: %s\n\n%s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=settings.public_host)
    msg.set_content(body)
    try:
        if settings.smtp_port == 465:
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
        with server:
            if settings.smtp_starttls and settings.smtp_port != 465:
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password or "")
            server.send_message(msg)
    except Exception:
        log.exception("sending mail to %s failed", to)


SIGNATURE = "\n\nCheers,\nCallboard"


def verification(to: str, name: str, link: str) -> None:
    send(to, "Confirm your Callboard account",
         f"Hi {name},\n\nwelcome to Callboard! Please confirm your email address to finish signing up:\n\n{link}\n\n"
         "The link is valid for 48 hours. If you didn't sign up, just ignore this email." + SIGNATURE)


def already_registered(to: str, name: str) -> None:
    base = settings.public_base
    send(to, "You already have a Callboard account",
         f"Hi {name},\n\nsomeone (probably you) tried to sign up for Callboard with this address, but you already "
         f"have an account. Just log in at {base}\n\nForgot your password? You can reset it from the login page."
         + SIGNATURE)


def password_reset(to: str, name: str, link: str) -> None:
    send(to, "Reset your Callboard password",
         f"Hi {name},\n\nsomeone (hopefully you) asked to reset your Callboard password. Choose a new one here:\n\n"
         f"{link}\n\nThe link is valid for 2 hours. If you didn't ask for this, ignore this email; "
         "your password stays the same." + SIGNATURE)
