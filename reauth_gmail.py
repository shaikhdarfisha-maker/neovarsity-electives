"""
One-time Gmail authorization for the elective reminder SENDER.

Reminders are sent by whichever Google account authorizes this token, so run
this signed in as the account you want reminders to come FROM
(darfisha.shaikh@scaler.com). It requests only the gmail.send permission and
saves a SEPARATE token (data/gmail_token.json), leaving the Forms token
(data/oauth_token.json, used to read responses) untouched.

    python3 reauth_gmail.py

Nothing is emailed by this script — it only grants the send permission.
"""

from __future__ import annotations

import os
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

# Only the send permission — kept in its own token so the sending identity is
# independent of the Forms-reading identity.
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

CLIENT_SECRETS = os.getenv("GOOGLE_OAUTH_CLIENT", "data/oauth_client.json")
TOKEN_PATH = os.getenv("GMAIL_OAUTH_TOKEN", "data/gmail_token.json")
SENDER_HINT = os.getenv("GMAIL_SENDER", "darfisha.shaikh@scaler.com")


def main() -> None:
    client_path = Path(CLIENT_SECRETS)
    if not client_path.exists():
        raise SystemExit(f"OAuth client file not found: {client_path}")

    print("=" * 60)
    print("Gmail authorization for elective reminders")
    print("=" * 60)
    print("A browser window will open. Sign in as the SENDING account")
    print(f"({SENDER_HINT}) and click 'Allow'.")
    print("Permission requested: send email (gmail.send).")
    print(f"Saves to: {TOKEN_PATH}")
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
