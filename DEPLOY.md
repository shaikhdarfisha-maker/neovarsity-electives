# Deploying the dashboard to Streamlit Community Cloud

This puts the **dashboard** online at a private, access-restricted URL so
stakeholders can view it. Its "Send emails now" buttons DO send live email
(see step 4 — `gmail_token_json` is required for them to work here, not
optional). The daily sending job keeps running on your Mac (unchanged).

Because the repo is **private**, the deployed app is **private too**: only people
you invite by email can open it. That keeps learner data (PII) protected.

---

## One-time setup (~10 minutes)

### 1. Get the credential values to paste later
In Terminal, print each file and keep the output handy (you'll paste them in step 4):

    ! cat data/service_account.json
    ! cat data/oauth_token.json
    ! cat data/gmail_token.json

### 2. Sign in to Streamlit Community Cloud
- Go to **https://share.streamlit.io**
- Click **Continue with GitHub** and sign in as the account that owns
  `shaikhdarfisha-maker/neovarsity-electives`.
- When asked, **authorize Streamlit to access your private repositories**.

### 3. Create the app
- Click **Create app** → **Deploy a public app from GitHub** (works for private repos too).
- Repository: `shaikhdarfisha-maker/neovarsity-electives`
- Branch: `main`
- Main file path: `dashboard.py`
- Click **Advanced settings** and leave the defaults (Python 3.11 is fine).
- Don't click Deploy yet — go to Secrets first (next step). If it already
  started deploying, that's fine; it will fail once for missing secrets, then
  succeed after you save them.

### 4. Paste the secrets
- In **Advanced settings → Secrets** (or later: app → **⋮ → Settings → Secrets**),
  paste the block from `.streamlit/secrets.toml.example`, filling in the real
  values (ask Claude to print the filled-in block, or copy from your local
  `.env` + `data/*.json`):
  - the IDs: `ELECTIVE_GOOGLE_SHEET_ID`, `ELECTIVE_FORM_ID`, `FORM_TRACKING_GID`,
    `GMAIL_SENDER`, and `ALWAYS_EXCLUDE_EMAILS` (= your operator/test email),
  - `service_account_json` = the full output of `cat data/service_account.json`,
  - `oauth_token_json` = the full output of `cat data/oauth_token.json`,
  - `gmail_token_json` = the full output of `cat data/gmail_token.json`
    (needed for the "Send emails now" buttons to actually send on this
    deployment — without it they'll fail with an auth error).
  - `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` — only once you've set up
    Supabase for Batch Master (see `supabase/schema.sql`); leave blank until
    then, Batch Master just stays on Google Sheets.
- Click **Save**.

### 5. Deploy
- Click **Deploy** (or **Reboot** if it already failed once). First build takes
  a few minutes while it installs `requirements.txt`.
- You'll get a URL like `https://neovarsity-electives-xxxx.streamlit.app`.

### 6. Restrict who can view it (important — PII)
- App → **⋮ → Settings → Sharing**.
- Confirm the app is **private** (it is, because the repo is private).
- Add each stakeholder's **email** as a viewer. They sign in to view; nobody
  else can open the link.

---

## Good to know
- **Data freshness:** the dashboard reads live from the Google Sheet, cached for
  10 minutes. There's a **Refresh data** button to force a reload.
- **Nothing to schedule here:** this is the dashboard only. Invites/reminders/
  status updates still come from the every-3-hours job on your Mac.
- **If the form data ever stops loading:** the OAuth token (`oauth_token_json`)
  may have expired. Re-generate `data/oauth_token.json` locally, then update the
  secret in step 4 and reboot the app.
- **Never** make the app public or paste secrets anywhere but the Streamlit
  Secrets box — the data is learner PII.
