from __future__ import annotations

import html
from typing import Literal

OTPPurpose = Literal[
    "registration",
    "password_reset",
    "login_verification",
    "email_change",
]

_PURPOSE_COPY: dict[OTPPurpose, dict[str, str]] = {
    "registration": {
        "subject": "OFC360 — Verify your Organization Owner email",
        "heading": "Verify your email address",
        "intro": "Welcome to OFC360. Use the one-time verification code below to activate your Organization Owner account and workspace.",
    },
    "password_reset": {
        "subject": "OFC360 — Password reset verification code",
        "heading": "Reset your password",
        "intro": "We received a request to reset your OFC360 password. Enter the verification code below to continue.",
    },
    "login_verification": {
        "subject": "OFC360 — Login verification code",
        "heading": "Verify your sign-in",
        "intro": "Enter the one-time verification code below to complete your sign-in to OFC360.",
    },
    "email_change": {
        "subject": "OFC360 — Verify your new email address",
        "heading": "Confirm your new email",
        "intro": "Use the verification code below to confirm your updated email address on OFC360.",
    },
}


def render_otp_email(
    *,
    purpose: OTPPurpose,
    otp: str,
    expires_minutes: int,
    user_name: str = "there",
    app_url: str = "https://ofc360.com",
    support_email: str = "support@ofc360.com",
) -> tuple[str, str, str]:
    """Return (subject, plain_text_body, html_body) for an OFC360 OTP email."""
    copy = _PURPOSE_COPY[purpose]
    safe_name = html.escape(user_name.strip() or "there")
    safe_otp = html.escape(otp.strip())
    safe_app_url = html.escape(app_url.rstrip("/"))
    safe_support = html.escape(support_email)

    digit_cells = "".join(
        f'<td style="width:44px;height:52px;background-color:#f8fafc;border:1.5px solid #1e3a8a;'
        f'border-radius:8px;text-align:center;vertical-align:middle;font-family:Courier New,monospace;'
        f'font-size:24px;font-weight:700;color:#0f172a;">{html.escape(ch)}</td>'
        f'<td style="width:8px;"></td>'
        for ch in otp.strip()
    )

    plain_text = (
        f"Hello {user_name.strip() or 'there'},\n\n"
        f"{copy['intro']}\n\n"
        f"Your verification code: {otp.strip()}\n"
        f"This code expires in {expires_minutes} minutes.\n\n"
        "Security notice: Never share this code with anyone. OFC360 will never ask for your OTP.\n\n"
        f"Need help? Contact {support_email}\n"
        f"OFC360 · {app_url}\n"
    )

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <meta name="color-scheme" content="light dark" />
  <title>{html.escape(copy['subject'])}</title>
</head>
<body style="margin:0;padding:0;background-color:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f1f5f9;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:560px;background-color:#ffffff;border-radius:12px;border:1px solid #e2e8f0;overflow:hidden;">
          <!-- Header -->
          <tr>
            <td style="background-color:#0f172a;padding:24px 32px;text-align:center;">
              <span style="font-size:22px;font-weight:700;letter-spacing:0.5px;color:#ffffff;">OFC360</span>
              <span style="display:block;font-size:12px;color:#93c5fd;margin-top:4px;">Enterprise HR &amp; Payroll Platform</span>
            </td>
          </tr>
          <!-- Shield & Body -->
          <tr>
            <td style="padding:32px 32px 24px 32px;text-align:center;">
              <div style="display:inline-block;width:48px;height:48px;line-height:48px;border-radius:24px;background-color:#eff6ff;border:1px solid #bfdbfe;color:#1e3a8a;font-size:22px;font-weight:700;">&#128737;</div>
              <h1 style="margin:16px 0 8px 0;font-size:22px;font-weight:700;color:#0f172a;">{html.escape(copy['heading'])}</h1>
              <p style="margin:0 0 16px 0;font-size:15px;line-height:22px;color:#334155;">Hello {safe_name},</p>
              <p style="margin:0 0 24px 0;font-size:15px;line-height:22px;color:#475569;">{html.escape(copy['intro'])}</p>
              <!-- OTP Boxes -->
              <table role="presentation" cellspacing="0" cellpadding="0" border="0" align="center" style="margin:0 auto 20px auto;">
                <tr>{digit_cells}</tr>
              </table>
              <p style="margin:0 0 24px 0;font-size:13px;color:#64748b;">
                This code expires in <strong style="color:#0f172a;">{expires_minutes} minutes</strong>.
              </p>
              <!-- Security Warning -->
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#fef2f2;border:1px solid #fecaca;border-radius:8px;">
                <tr>
                  <td style="padding:12px 16px;font-size:13px;line-height:19px;color:#991b1b;text-align:left;">
                    <strong>Security warning:</strong> Never share this code with anyone. OFC360 support will never ask you for your verification code.
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <!-- Footer -->
          <tr>
            <td style="background-color:#f8fafc;padding:20px 32px;border-top:1px solid #e2e8f0;text-align:center;font-size:12px;line-height:18px;color:#64748b;">
              <a href="{safe_app_url}" style="color:#1e3a8a;text-decoration:none;">Website</a>
              &nbsp;&middot;&nbsp;
              <a href="{safe_app_url}/privacy" style="color:#1e3a8a;text-decoration:none;">Privacy Policy</a>
              &nbsp;&middot;&nbsp;
              <a href="mailto:{safe_support}" style="color:#1e3a8a;text-decoration:none;">Support</a>
              <div style="margin-top:8px;">&copy; 2026 OFC360. All rights reserved.</div>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    return copy["subject"], plain_text, html_body


InvitationEmailState = Literal["invited", "resent", "activated", "revoked", "expiring"]

_INVITE_COPY: dict[InvitationEmailState, dict[str, str]] = {
    "invited": {
        "subject": "OFC360 — You are invited to join {org}",
        "heading": "You're invited to join {org}",
        "intro": "You have been invited to join {org} on OFC360. Click below to activate your account.",
        "cta": "Accept Invitation",
    },
    "resent": {
        "subject": "OFC360 — Reminder: Your invitation to {org}",
        "heading": "Invitation reminder for {org}",
        "intro": "Here is your updated invitation link to activate your OFC360 account for {org}.",
        "cta": "Accept Invitation",
    },
    "activated": {
        "subject": "OFC360 — Your {org} account is active",
        "heading": "Account activated",
        "intro": "Your OFC360 account for {org} is now active. You can sign in to access your workspace.",
        "cta": "Sign In to OFC360",
    },
    "revoked": {
        "subject": "OFC360 — Invitation to {org} revoked",
        "heading": "Invitation revoked",
        "intro": "Your pending invitation to join {org} on OFC360 has been revoked by an administrator.",
        "cta": "",
    },
    "expiring": {
        "subject": "OFC360 — Your invitation to {org} expires soon",
        "heading": "Invitation expiring soon",
        "intro": "Your invitation to join {org} on OFC360 will expire soon. Activate your account before it expires.",
        "cta": "Activate Account",
    },
}


def render_invitation_email(
    *,
    state: InvitationEmailState,
    organization_name: str,
    first_name: str,
    last_name: str = "",
    role_name: str,
    login_email: str,
    invited_by_name: str = "Organization Administrator",
    department: str = "",
    designation: str = "",
    created_at_str: str = "",
    expires_at_str: str = "",
    activation_url: str = "",
    app_url: str = "https://ofc360.com",
    support_email: str = "support@ofc360.com",
) -> tuple[str, str, str]:
    """Return (subject, plain_text_body, html_body) for an OFC360 invitation email."""
    copy = _INVITE_COPY[state]
    subject = copy["subject"].format(org=organization_name)
    heading = copy["heading"].format(org=organization_name)
    intro = copy["intro"].format(org=organization_name)

    full_name = f"{first_name.strip()} {last_name.strip()}".strip() or login_email
    safe_name = html.escape(full_name)
    safe_org = html.escape(organization_name)
    safe_role = html.escape(role_name)
    safe_email = html.escape(login_email)
    safe_inviter = html.escape(invited_by_name)
    safe_url = html.escape(activation_url)
    safe_app = html.escape(app_url.rstrip("/"))
    safe_support = html.escape(support_email)

    optional_rows = ""
    if department.strip():
        optional_rows += f"<tr><td style='padding:4px 0;color:#64748b;font-size:13px;'>Department</td><td style='padding:4px 0;color:#0f172a;font-size:13px;font-weight:600;text-align:right;'>{html.escape(department)}</td></tr>"
    if designation.strip():
        optional_rows += f"<tr><td style='padding:4px 0;color:#64748b;font-size:13px;'>Designation</td><td style='padding:4px 0;color:#0f172a;font-size:13px;font-weight:600;text-align:right;'>{html.escape(designation)}</td></tr>"
    if created_at_str:
        optional_rows += f"<tr><td style='padding:4px 0;color:#64748b;font-size:13px;'>Invited On</td><td style='padding:4px 0;color:#0f172a;font-size:13px;text-align:right;'>{html.escape(created_at_str)}</td></tr>"
    if expires_at_str and state in {"invited", "resent", "expiring"}:
        optional_rows += f"<tr><td style='padding:4px 0;color:#64748b;font-size:13px;'>Expires On</td><td style='padding:4px 0;color:#0f172a;font-size:13px;text-align:right;'>{html.escape(expires_at_str)}</td></tr>"

    cta_block = ""
    if copy["cta"] and activation_url:
        cta_block = (
            f'<table role="presentation" cellspacing="0" cellpadding="0" border="0" align="center" style="margin:24px auto;">'
            f'<tr><td style="border-radius:8px;background-color:#1e3a8a;">'
            f'<a href="{safe_url}" style="display:inline-block;padding:12px 28px;font-size:15px;font-weight:600;color:#ffffff;text-decoration:none;">{html.escape(copy["cta"])}</a>'
            f'</td></tr></table>'
        )

    plain_text = (
        f"Hello {full_name},\n\n"
        f"{intro}\n\n"
        f"Organization: {organization_name}\n"
        f"Role: {role_name}\n"
        f"Login Email: {login_email}\n"
        f"Invited By: {invited_by_name}\n"
        + (f"Activation Link: {activation_url}\n" if activation_url else "")
        + (f"Expires: {expires_at_str}\n" if expires_at_str else "")
        + f"\nSupport: {support_email}\n"
    )

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8" /><meta name="viewport" content="width=device-width,initial-scale=1" /></head>
<body style="margin:0;padding:0;background-color:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f1f5f9;padding:32px 16px;">
    <tr><td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:560px;background-color:#ffffff;border-radius:12px;border:1px solid #e2e8f0;overflow:hidden;">
        <tr><td style="background-color:#0f172a;padding:24px 32px;text-align:center;">
          <span style="font-size:22px;font-weight:700;color:#ffffff;">{safe_org}</span>
          <span style="display:block;font-size:12px;color:#93c5fd;margin-top:4px;">Powered by OFC360</span>
        </td></tr>
        <tr><td style="padding:32px;">
          <h1 style="margin:0 0 12px 0;font-size:20px;font-weight:700;color:#0f172a;">{html.escape(heading)}</h1>
          <p style="margin:0 0 16px 0;font-size:15px;line-height:22px;color:#334155;">Hello {safe_name},</p>
          <p style="margin:0 0 20px 0;font-size:15px;line-height:22px;color:#475569;">{html.escape(intro)}</p>
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:16px;">
            <tr><td style="padding:4px 0;color:#64748b;font-size:13px;">Assigned Role</td><td style="padding:4px 0;color:#0f172a;font-size:13px;font-weight:600;text-align:right;">{safe_role}</td></tr>
            <tr><td style="padding:4px 0;color:#64748b;font-size:13px;">Login Email</td><td style="padding:4px 0;color:#0f172a;font-size:13px;font-weight:600;text-align:right;">{safe_email}</td></tr>
            <tr><td style="padding:4px 0;color:#64748b;font-size:13px;">Invited By</td><td style="padding:4px 0;color:#0f172a;font-size:13px;text-align:right;">{safe_inviter}</td></tr>
            {optional_rows}
          </table>
          {cta_block}
        </td></tr>
        <tr><td style="background-color:#f8fafc;padding:20px 32px;border-top:1px solid #e2e8f0;text-align:center;font-size:12px;color:#64748b;">
          <a href="{safe_app}/terms" style="color:#1e3a8a;text-decoration:none;">Terms</a> &middot;
          <a href="{safe_app}/privacy" style="color:#1e3a8a;text-decoration:none;">Privacy</a> &middot;
          <a href="mailto:{safe_support}" style="color:#1e3a8a;text-decoration:none;">Support</a>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""

    return subject, plain_text, html_body
