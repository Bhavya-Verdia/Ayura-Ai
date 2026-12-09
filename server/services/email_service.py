from core.logger import logger
"""
Ayura AI - Email Service
Handles sending verification and password reset emails via SMTP.
"""

import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import asyncio
from config import settings

# Ports that speak TLS from the first byte, as opposed to negotiating it with
# STARTTLS. 2465 is the alternate for 465, and it matters here: DigitalOcean
# blocks outbound 25/465/587 on the droplet, so production has to use Resend's
# alternates. Deciding the mode on `port == 465` alone quietly picked STARTTLS
# for 2465, which an implicit-TLS port will never answer.
IMPLICIT_TLS_PORTS = {465, 2465}

# Without this, a blocked port is not an error — it is a thread parked forever.
# That is how the real failure hid: registration logged "Verification email
# scheduled" and then nothing at all, no success and no exception, because the
# background task was still sitting in connect() on a port the host drops.
SMTP_TIMEOUT_SECONDS = 20

# Domains that cannot receive mail by definition (RFC 2606 / RFC 6761). Test
# accounts and the synthetic signup monitor use them; sending there only earns
# the sender a hard bounce, and enough bounces push real users' verification
# emails into spam.
_RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
_RESERVED_TLDS = (".example", ".test", ".invalid", ".localhost")


def is_undeliverable_test_address(email: str) -> bool:
    domain = (email or "").rsplit("@", 1)[-1].strip().lower()
    return (domain in _RESERVED_DOMAINS or domain == "localhost"
            or any(domain.endswith(d) for d in (*(f".{r}" for r in _RESERVED_DOMAINS), *_RESERVED_TLDS)))


def _send_email_sync(to_email: str, subject: str, html_body: str):
    """Synchronous function to send email via SMTP."""
    if is_undeliverable_test_address(to_email):
        logger.info(f"Email not sent: {to_email} is a reserved test address")
        return
    if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        logger.warning(" Email not sent because SMTP credentials are not configured.")
        logger.info(f"       To: {to_email} | Subject: {subject}")
        logger.info(f"       Body: {html_body}")
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.FROM_EMAIL
    msg["To"] = to_email

    part = MIMEText(html_body, "html")
    msg.attach(part)

    try:
        port = settings.SMTP_PORT
        if port in IMPLICIT_TLS_PORTS:
            with smtplib.SMTP_SSL(settings.SMTP_SERVER, port, timeout=SMTP_TIMEOUT_SECONDS) as server:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.sendmail(settings.FROM_EMAIL, to_email, msg.as_string())
        else:
            with smtplib.SMTP(settings.SMTP_SERVER, port, timeout=SMTP_TIMEOUT_SECONDS) as server:
                server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.sendmail(settings.FROM_EMAIL, to_email, msg.as_string())
        logger.info(f"[OK] Email sent to {to_email} via {settings.SMTP_SERVER}:{port}")
    except Exception as e:
        logger.error(f" Failed to send email to {to_email} via "
                     f"{settings.SMTP_SERVER}:{settings.SMTP_PORT}: {type(e).__name__}: {e}")

async def send_email(to_email: str, subject: str, html_body: str):
    """Asynchronous wrapper for sending email."""
    await asyncio.to_thread(_send_email_sync, to_email, subject, html_body)

async def send_verification_email(to_email: str, token: str):
    """Send an email verification link."""
    verify_url = f"{settings.FRONTEND_URL}/verify-email?token={token}"
    subject = "Verify your Ayura AI Account"

    html = f"""
    <html>
      <body style="font-family: Arial, sans-serif; background-color: #0b1426; color: #e2e8f0; padding: 20px;">
        <div style="max-width: 600px; margin: 0 auto; background-color: #0f1c32; padding: 30px; border-radius: 12px; border: 1px solid #1e293b;">
          <h2 style="color: #6ee7b7; text-align: center;">Welcome to Ayura AI!</h2>
          <p>Please click the button below to verify your email address and activate your account.</p>
          <div style="text-align: center; margin: 30px 0;">
            <a href="{verify_url}" style="background-color: #10b981; color: #ffffff; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block;">Verify Email</a>
          </div>
          <p style="font-size: 12px; color: #94a3b8; text-align: center;">If you didn't create an account, you can safely ignore this email.</p>
        </div>
      </body>
    </html>
    """
    await send_email(to_email, subject, html)

async def send_notification_email(to_email: str, title: str, body: str) -> bool:
    """Send a notification email to a user."""
    subject = f"Ayura AI: {title}"
    manage_url = f"{settings.FRONTEND_URL}/settings"
    html = (
        f"<html><body style='font-family:Arial,sans-serif;background:#0b1426;color:#e2e8f0;padding:20px'>"
        f"<div style='max-width:600px;margin:0 auto;background:#0f1c32;padding:30px;border-radius:12px;border:1px solid #1e293b'>"
        f"<h2 style='color:#6ee7b7'>{title}</h2>"
        f"<p>{body}</p>"
        f"<hr style='border-color:#1e293b;margin:20px 0'>"
        f"<p style='color:#94a3b8;font-size:12px'>You are receiving this because you have notifications enabled in Ayura AI. "
        f"<a href='{manage_url}' style='color:#6ee7b7'>Manage preferences</a></p>"
        f"</div></body></html>"
    )
    await send_email(to_email, subject, html)
    return True


async def send_password_reset_email(to_email: str, token: str):
    """Send a password reset link."""
    reset_url = f"{settings.FRONTEND_URL}/reset-password?token={token}"
    subject = "Reset Your Ayura AI Password"

    html = f"""
    <html>
      <body style="font-family: Arial, sans-serif; background-color: #0b1426; color: #e2e8f0; padding: 20px;">
        <div style="max-width: 600px; margin: 0 auto; background-color: #0f1c32; padding: 30px; border-radius: 12px; border: 1px solid #1e293b;">
          <h2 style="color: #f43f5e; text-align: center;">Password Reset Request</h2>
          <p>We received a request to reset your password. Click the button below to set a new one. This link will expire in 1 hour.</p>
          <div style="text-align: center; margin: 30px 0;">
            <a href="{reset_url}" style="background-color: #f43f5e; color: #ffffff; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block;">Reset Password</a>
          </div>
          <p style="font-size: 12px; color: #94a3b8; text-align: center;">If you didn't request a password reset, you can safely ignore this email.</p>
        </div>
      </body>
    </html>
    """
    await send_email(to_email, subject, html)


async def send_login_code_email(to_email: str, code: str):
    """A six-digit sign-in code. The code is the whole message, so a mail client's
    preview shows it without opening anything."""
    subject = f"{code} is your Ayura AI sign-in code"
    html = f"""
    <html>
      <body style="font-family: Arial, sans-serif; background-color: #0b1426; color: #e2e8f0; padding: 20px;">
        <div style="max-width: 600px; margin: 0 auto; background-color: #0f1c32; padding: 30px; border-radius: 12px; border: 1px solid #1e293b;">
          <h2 style="color: #6ee7b7; text-align: center;">Your sign-in code</h2>
          <p style="text-align: center; font-size: 32px; letter-spacing: 8px; font-weight: bold; color: #ffffff; margin: 24px 0;">{code}</p>
          <p style="text-align: center;">Enter it on the Ayura AI sign-in page. It expires in 10 minutes and works once.</p>
          <p style="font-size: 12px; color: #94a3b8; text-align: center;">If you did not ask to sign in, ignore this email: nobody can use the code without your inbox.</p>
        </div>
      </body>
    </html>
    """
    await send_email(to_email, subject, html)
