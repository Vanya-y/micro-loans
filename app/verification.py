"""Single-host, process-shared attempt limits and one-time ownership challenges."""

import hmac
import secrets
import smtplib
import sqlite3
import ssl
import time
from contextlib import contextmanager
from email.message import EmailMessage

from fastapi import HTTPException
from .config import settings
from . import mfa


def mac(value):
    return hmac.digest(settings.jwt_secret.encode(), value.encode(), "sha256").hex()


@contextmanager
def store():
    mfa.LOCAL.mkdir(exist_ok=True)
    conn = sqlite3.connect(mfa.LOCAL / "attempts.sqlite", timeout=10)
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS limits (k TEXT PRIMARY KEY, n INTEGER, expires INTEGER)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS codes (k TEXT PRIMARY KEY, digest TEXT, expires INTEGER)"
            )
            yield conn
    finally:
        conn.close()


def throttle(key, limit, seconds=60):
    now = int(time.time())
    with store() as conn:
        conn.execute("DELETE FROM limits WHERE expires<=?", (now,))
        k = mac(key)
        conn.execute(
            "INSERT INTO limits VALUES(?,1,?) ON CONFLICT(k) DO UPDATE SET n=n+1",
            (k, now + seconds),
        )
        if conn.execute("SELECT n FROM limits WHERE k=?", (k,)).fetchone()[0] > limit:
            raise HTTPException(
                429,
                "Too many attempts. Please wait before retrying.",
                headers={"Retry-After": str(seconds)},
            )


def smtp_password():
    password = settings.smtp_password
    if settings.smtp_host.strip().lower() == "smtp.gmail.com":
        password = "".join(password.split())
        if not settings.smtp_user or len(password) != 16:
            raise HTTPException(
                503, "Gmail delivery is unavailable. Ask the administrator to check the Gmail app password."
            )
    return password


def send(email, purpose):
    code = f"{secrets.randbelow(100000000):08d}"
    if (settings.demo_mail and email.endswith(".test")) or (
        purpose in ("enroll","reset") and email.endswith("@local.demo")
    ):
        throttle("send:" + email, 3, 600)
        folder = mfa.LOCAL / "mail"
        folder.mkdir(exist_ok=True)
        (folder / (mfa.digest(email) + ".txt")).write_text(code)
    elif (
        settings.smtp_host
        and settings.smtp_from
        and not email.endswith((".test", "@local.demo"))
    ):
        password = smtp_password()
        throttle("send:" + email, 3, 600)
        msg = EmailMessage()
        msg["From"], msg["To"] = settings.smtp_from, email
        msg["Subject"] = "Credence verification"
        msg.set_content(
            f"Your {purpose} code is {code}. It expires in ten minutes. Keep it private."
        )
        try:
            with smtplib.SMTP(
                settings.smtp_host, settings.smtp_port, timeout=10
            ) as server:
                server.starttls(context=ssl.create_default_context())
                if settings.smtp_user:
                    server.login(settings.smtp_user, password)
                server.send_message(msg)
        except smtplib.SMTPAuthenticationError:
            raise HTTPException(503, "Mail sign-in failed. Ask the administrator to check SMTP credentials.") from None
        except OSError:
            raise HTTPException(503, "Verification delivery failed")
    else:
        raise HTTPException(
            503, "Configure SMTP or use a .test address with local demo mail"
        )
    key = mac(purpose + ":" + email)
    with store() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO codes VALUES(?,?,?)",
            (key, mac(key + code), int(time.time()) + 600),
        )


def consume(email, purpose, code):
    key = mac(purpose + ":" + email)
    throttle("verify:" + key, 8, 600)
    with store() as conn:
        ok = conn.execute(
            "DELETE FROM codes WHERE k=? AND digest=? AND expires>?",
            (key, mac(key + code), int(time.time())),
        ).rowcount
    if not ok:
        raise HTTPException(
            403, "Request a new verification code or check the code entered"
        )
