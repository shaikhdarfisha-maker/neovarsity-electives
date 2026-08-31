"""
One-time Gmail re-authorization for the elective reminder sender.

Run this ONCE (and again only if the token is revoked) to grant permission to
SEND email, in addition to the Forms permissions already used. It opens a
browser, you sign in as the sending account (onlineprogram@scaler.com) and click
"Allow", and it saves the refreshed token to data/oauth_token.json.

    python3 reauth_gmail.py

Nothing is emailed by this script — it only grants the permission. The existing
Forms/Drive permissions are preserved so response-reading keeps working.
"""

from __future__ import annotations

import os
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

# Existing scopes + gmail.send. We re-request ALL of them so the new token keeps
# Forms/Drive access (dropping them would break response reading / form editing).
SCOPES = [
    "https://www.googleapis.com/auth/forms.body",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/forms.responses.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]

CLIENT_SECRETS = os.getenv("GOOGLE_OAUTH_CLIENT", "data/oauth_client.json")
TOKEN_PATH = os.getenv("GOOGLE_OAUTH_TOKEN", "data/oauth_token.json")


def main() -> None:
    client_path = Path(CLIENT_SECRETS)
    if not client_path.exists():
        raise SystemExit(f"OAuth client file not found: {client_path}")

    print("=" * 60)
    print("Gmail re-authorization for elective reminders")
    print("=" * 60)
    print("A browser window will open. Sign in as the SENDING account")
    print("(e.g. onlineprogram@scaler.com) and click 'Allow'.")
    print("Permissions requested: read form responses, send email.")
    print("-" * 60)

    flow = InstalledAppFlow.from_client_secrets_file(str(client_path), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")

    token_path = Path(TOKEN_PATH)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json())

    granted = set(getattr(creds, "scopes", []) or [])
    has_send = any("gmail.send" in s for s in granted)

    print("-" * 60)
    print(f"Saved token to {token_path}")
    print(f"gmail.send granted: {has_send}")
    if not has_send:
        print("WARNING: send permission was NOT granted — reminders still can't send.")
    else:
        print("Done. Reminders can now be sent (still dry-run by default in the runner).")


if __name__ == "__main__":
    main()
