"""Sending email. Used for password-reset links.

Set MAIL_SERVER, MAIL_USERNAME and MAIL_PASSWORD in .env to send real emails (README.md,
"Sending email"). Until then, and in tests, each email is printed in the terminal and kept in
`outbox`, so you can still click the link while trying things out on your own computer.
"""
import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app

outbox = []  # emails that were printed instead of sent (newest last)


def send_email(to, subject, text):
    cfg = current_app.config
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.get("MAIL_FROM") or "Caicem PM <no-reply@localhost>"
    msg["To"] = to
    msg.set_content(text)

    if not cfg.get("MAIL_SERVER") or cfg.get("TESTING"):
        outbox.append(msg)
        print(f"\n--- Email (not sent: MAIL_SERVER isn't set up) ---\nTo: {to}\nSubject: {subject}\n\n{text}\n---\n",
              flush=True)
        return

    context = ssl.create_default_context()
    if cfg.get("MAIL_USE_SSL"):
        server = smtplib.SMTP_SSL(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], context=context, timeout=20)
    else:
        server = smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=20)
        server.starttls(context=context)
    with server:
        if cfg.get("MAIL_USERNAME"):
            server.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"] or "")
        server.send_message(msg)
