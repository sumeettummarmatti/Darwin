"""Sends a sign-in code to a real inbox. This is the only real email in the project, and it is off until it is set up.

The people here are invented, so they have no mailbox. Every code goes to one test inbox that the team owns
(SETU_SIGNIN_MAIL_TO); nothing on screen or in a request can change where it goes. The directory sends it, as a real
identity provider would, so the code never passes through our app. Uses Python's own SMTP client, not a vendor SDK.
"""

from __future__ import annotations

import os
import smtplib
import threading
from email.message import EmailMessage
from typing import Callable

NAMES = ("SETU_SIGNIN_SMTP_HOST", "SETU_SIGNIN_SMTP_USER", "SETU_SIGNIN_SMTP_PASSWORD", "SETU_SIGNIN_MAIL_TO")


def ready() -> bool:
    return all(os.environ.get(n) for n in NAMES)


def deliver(for_address: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = f"HR Autopilot <{os.environ['SETU_SIGNIN_SMTP_USER']}>"
    message["To"] = os.environ["SETU_SIGNIN_MAIL_TO"]
    message["Subject"] = f"{subject} ({for_address})"
    message.set_content(f"{body}\n\nThis was sent for {for_address}, an invented person in the HR Autopilot demo.")
    with smtplib.SMTP(os.environ["SETU_SIGNIN_SMTP_HOST"], int(os.environ.get("SETU_SIGNIN_SMTP_PORT", "587")), timeout=20) as smtp:
        smtp.starttls()
        smtp.login(os.environ["SETU_SIGNIN_SMTP_USER"], os.environ["SETU_SIGNIN_SMTP_PASSWORD"])
        smtp.send_message(message)


def deliver_later(for_address: str, subject: str, body: str, done: Callable[[str], None]) -> threading.Thread:
    """In the background: the sign-in page must answer just as fast for an email we do not know."""
    def work() -> None:
        try:
            deliver(for_address, subject, body)
            done("delivered")
        except Exception:      # the reason can hold the mail account, so only the outcome is kept
            done("not_delivered")
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread
