"""Branded HTML emails (navy header with a green glow, white card, dark footer).

Built for real inboxes: tables + inline styles only, no SVG, no CSS overlap tricks. Images (header,
icons) are PNGs served by the frontend at {APP_URL}/email/. With images off the header falls back to
navy with "ROVER" text. Every email also has a plain-text version (see app/services/email.py).
The code is never put in the subject or the inbox preview line.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape

from app.core.config import get_settings

FONT = "Arial,Helvetica,sans-serif"
MONO = "'Courier New',Courier,monospace"


@dataclass
class Email:
    subject: str
    text: str
    html: str


def _assets() -> str:
    return f"{get_settings().app_url.rstrip('/')}/email"


def _site() -> str:
    return get_settings().app_url.rstrip("/")


def _code_block(code: str, valid_for: str) -> str:
    a = _assets()
    return f"""
          <tr><td style="padding:0 32px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#F1F5F9;border-radius:10px;"><tr>
              <td align="center" style="padding:18px 0;font:700 36px/1 {MONO};letter-spacing:9px;color:#0F172A;">{escape(code)}</td>
            </tr></table>
          </td></tr>
          <tr><td align="center" style="padding:14px 32px 0;">
            <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
              <td style="vertical-align:middle;"><img src="{a}/clock.png" width="16" height="16" alt="" style="display:block;border:0;"></td>
              <td style="vertical-align:middle;padding-left:7px;font:400 14px/1 {FONT};color:#334155;">Valid for {escape(valid_for)}</td>
            </tr></table>
          </td></tr>"""


def _button(label: str, url: str, valid_for: str | None, top: int = 0) -> str:
    validity = (f'<tr><td align="center" style="padding:12px 32px 0;font:400 13px/1.5 {FONT};color:#64748B;">'
                f"Link valid for {escape(valid_for)}</td></tr>") if valid_for else ""
    return f"""
          <tr><td align="center" style="padding:{top}px 32px 0;">
            <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
              <td align="center" bgcolor="#0CA678" style="border-radius:10px;background:#0CA678;background-image:linear-gradient(145deg,#20C997,#0CA678);">
                <a href="{escape(url)}" target="_blank" style="display:inline-block;padding:14px 28px;font:700 15px/1 {FONT};color:#FFFFFF;text-decoration:none;border-radius:10px;">{escape(label)}</a>
              </td>
            </tr></table>
          </td></tr>{validity}"""


def _layout(*, preheader: str, title: str, intro: str, middle: str, instruction: str, safety: str,
            icon: str = "mail.png") -> str:
    a, site = _assets(), _site()
    year = datetime.now(timezone.utc).year
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>{escape(title)}</title>
</head>
<body style="margin:0;padding:0;background:#EEF1F0;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all;">{escape(preheader)}&#8199;&#65279;&#847;&#8199;&#65279;&#847;&#8199;&#65279;&#847;&#8199;&#65279;&#847;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#EEF1F0;">
  <tr><td align="center" style="padding:32px 12px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px;background:#0B1220;border-radius:18px;overflow:hidden;">
      <tr><td bgcolor="#0B1220" style="background:#0B1220;padding:0;line-height:0;font-size:0;">
        <img src="{a}/header.png" width="560" alt="ROVER · Your Developer Platform"
          style="display:block;width:100%;max-width:560px;height:auto;border:0;color:#FFFFFF;font:700 16px/48px {FONT};">
      </td></tr>
      <tr><td style="padding:0 20px;background:#0B1220;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#FFFFFF;border-radius:14px;">
          <tr><td align="center" style="padding-top:28px;">
            <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
              <td align="center" valign="middle" width="64" height="64"
                style="width:64px;height:64px;border-radius:50%;background:#12B886;background-image:linear-gradient(145deg,#20C997,#0CA678);border:4px solid #E6FCF5;">
                <img src="{a}/{icon}" width="28" height="28" alt="" style="display:block;border:0;margin:0 auto;">
              </td>
            </tr></table>
          </td></tr>
          <tr><td align="center" style="padding:20px 32px 0;">
            <h1 style="margin:0 0 10px;font:700 28px/1.25 {FONT};color:#0F172A;">{escape(title)}</h1>
            <p style="margin:0 0 22px;font:400 16px/1.55 {FONT};color:#334155;">{intro}</p>
          </td></tr>{middle}
          <tr><td style="padding:22px 32px 0;"><div style="border-top:1px solid #E2E8F0;line-height:0;font-size:0;">&nbsp;</div></td></tr>
          <tr><td align="center" style="padding:16px 32px 18px;">
            <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
              <td style="vertical-align:middle;"><img src="{a}/shield.png" width="18" height="18" alt="" style="display:block;border:0;"></td>
              <td style="vertical-align:middle;padding-left:8px;font:400 14px/1.4 {FONT};color:#1E293B;">{escape(instruction)}</td>
            </tr></table>
          </td></tr>
          <tr><td align="center" style="background:#F8FAFC;border-top:1px solid #EEF2F6;border-radius:0 0 14px 14px;padding:16px 32px;font:400 12.5px/1.6 {FONT};color:#64748B;">{safety}</td></tr>
        </table>
      </td></tr>
      <tr><td align="center" style="padding:22px 24px 24px;font:400 12.5px/1.6 {FONT};color:#A7B3C4;">
        &copy; {year} Rover. All rights reserved.<br>
        <a href="{escape(site)}" style="color:#5EEAD4;text-decoration:none;">{escape(site.split('://')[-1])}</a>
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>"""


def _text(*lines: str) -> str:
    return "\n".join(lines).strip() + "\n\n-- \nRover · Your Developer Platform\n" + _site() + "\n"


# ---- the emails ----------------------------------------------------------------------------------
def signin_code(email: str, code: str, minutes: int) -> Email:
    """Second step of "Continue with Google"."""
    html = _layout(
        preheader=f"Use this code to finish signing in to Rover. It's valid for {minutes} minutes.",
        title="Your sign-in code",
        intro=f"Use the code below to finish signing in to your Rover account <strong style=\"color:#0F172A;\">{escape(email)}</strong>.",
        middle=_code_block(code, f"{minutes} minutes"),
        instruction="Enter this code in the Rover sign-in window to continue.",
        safety="If you didn't try to sign in, someone may have access to your Google account.<br>"
               "Never share this code with anyone. Rover will never ask for it.",
    )
    text = _text(f"Your Rover sign-in code: {code}", "",
                 f"Enter it in the Rover sign-in window to finish signing in. It's valid for {minutes} minutes.", "",
                 "If you didn't try to sign in, someone may have access to your Google account. "
                 "Never share this code with anyone.")
    return Email("Your Rover sign-in code", text, html)


def verify_email(email: str, code: str, minutes: int, link: str, link_hours: int) -> Email:
    """After registration: a code for the popup and a one-click link for any device."""
    middle = _code_block(code, f"{minutes} minutes") + f"""
          <tr><td align="center" style="padding:20px 32px 0;font:400 13px/1.5 {FONT};color:#64748B;">On another device? Verify with one click instead:</td></tr>""" \
        + _button("Verify email", link, f"{link_hours} hours", top=12)
    html = _layout(
        preheader=f"Confirm your email to start deploying on Rover. The code is valid for {minutes} minutes.",
        title="Verify your email",
        intro=f"Use the verification code below to confirm <strong style=\"color:#0F172A;\">{escape(email)}</strong> and start deploying on Rover.",
        middle=middle,
        instruction="Enter this code in the Rover window that asked for it.",
        safety="If you didn't create a Rover account, you can safely ignore this email.<br>"
               "Never share your verification code with anyone.",
    )
    text = _text(f"Your Rover verification code: {code}", "",
                 f"Enter it in the Rover window that asked for it. It's valid for {minutes} minutes.", "",
                 f"Or verify with this link (valid for {link_hours} hours):", link, "",
                 "If you didn't create a Rover account, you can ignore this email.")
    return Email("Verify your Rover email", text, html)


def reset_password(email: str, link: str, hours: int) -> Email:
    html = _layout(
        preheader="Choose a new password for your Rover account. The link expires in 1 hour.",
        title="Reset your password",
        intro=f"We received a request to reset the password for <strong style=\"color:#0F172A;\">{escape(email)}</strong>. Choose a new one with the button below.",
        middle=_button("Choose a new password", link, f"{hours} hour{'s' if hours != 1 else ''}"),
        instruction="Resetting your password signs you out on all devices.",
        safety="If you didn't ask to reset your password, you can safely ignore this email.<br>"
               "Your current password keeps working.",
        icon="lock.png",
    )
    text = _text("Reset your Rover password", "", "Use this link to choose a new password:", link, "",
                 f"It expires in {hours} hour{'s' if hours != 1 else ''}. "
                 "If you didn't request this, ignore this email; your password keeps working.")
    return Email("Reset your Rover password", text, html)
