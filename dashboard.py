"""
Neovarsity Electives — live analytics dashboard.

Two views:
  • Overview   — stakeholder KPIs, funnel, trends, segment table, bucket demand.
  • Operations — the daily action queue and raw tables for the operator.

Reads the live Google Sheet (learners, Form Tracking, Batch Master). Filterable
by program and persona.

Run:
    ./dashboard.sh          # -> http://localhost:8502
"""

from __future__ import annotations

import math
import os
from datetime import date

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

# Bring Streamlit Cloud secrets into env + credential files before importing the
# modules below (they read os.getenv / open data/*.json at import time).
# No-op locally, where .env and data/*.json already exist.
import cloud_secrets  # noqa: E402,F401

from modules.elective_output import get_form_personas, get_response_email_dates
from modules.schedule import get_batches_with_modules
from modules.elective_runner import (
    HANDED_OFF,
    INVITE,
    ON_DEFAULT,
    SHIFT_BLOCKED,
    SHIFT_READY,
    _load_live,
    build_plan,
    send_now,
)
from modules.elective_schedule import CLOSE, REMIND, SKIP, WAIT
from modules.elective_mailer import comms_held

INTAKE = os.getenv("ELECTIVE_INTAKE", "Sep26")
DAILY_CAP = int(os.getenv("GMAIL_DAILY_CAP", "1500"))

# Direct link to the Form Tracking tab (the data behind the operations table).
_SHEET_ID = os.getenv("ELECTIVE_GOOGLE_SHEET_ID", "")
_FORM_TRACKING_GID = os.getenv("FORM_TRACKING_GID", "2044079859")
SHEET_URL = (
    f"https://docs.google.com/spreadsheets/d/{_SHEET_ID}/edit#gid={_FORM_TRACKING_GID}"
    if _SHEET_ID else ""
)
PROGRAM_LABEL = {"academy": "Academy", "dsml": "DSML"}

# Password gate — protects learner PII on the deployed (public-URL) app. Set
# DASHBOARD_PASSWORD in the Streamlit secret. If unset (e.g. local dev), the
# dashboard is open. Call _require_password() before any learner data loads.
_DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")


def _require_password() -> None:
    if not _DASHBOARD_PASSWORD:
        return  # no password configured (local dev) -> open
    if st.session_state.get("_authed"):
        return
    st.markdown("### 🔒 Neovarsity Electives")
    pw = st.text_input("Enter password to view", type="password")
    if pw and pw == _DASHBOARD_PASSWORD:
        st.session_state["_authed"] = True
        st.rerun()
    elif pw:
        st.error("Incorrect password.")
    st.stop()


def _last_run_note():
    """(heartbeat_dict, human 'when') from logs/last_run.txt, or None."""
    import json
    from datetime import datetime
    try:
        with open(os.path.join("logs", "last_run.txt")) as fh:
            hb = json.load(fh)
        ran = datetime.fromisoformat(hb["at"])
        mins = int((datetime.now() - ran).total_seconds() // 60)
        when = ("just now" if mins < 1 else f"{mins} min ago" if mins < 60
                else f"{mins // 60}h ago" if mins < 1440 else f"{mins // 1440}d ago")
        return hb, f"{when} ({ran.strftime('%b %d, %H:%M')})"
    except Exception:  # noqa: BLE001
        return None


st.set_page_config(
    page_title="Neovarsity Electives",
    page_icon="https://www.scaler.com/favicon.ico",
    layout="wide",
    initial_sidebar_state="expanded",
)

_NAV_LOGO_SVG = """
<svg width="150" height="32" viewBox="0 0 190 40" fill="none" xmlns="http://www.w3.org/2000/svg">
<g clip-path="url(#clip0_nav)">
<path d="M163.971 32.7039C163.939 32.5947 163.918 32.4828 163.907 32.3697C163.907 27.9482 163.907 23.5264 163.907 19.104C163.907 18.884 163.896 18.6625 163.907 18.4439C163.926 18.1682 164.052 17.911 164.259 17.728C165.162 16.8394 166.07 15.9565 166.968 15.0623C168.751 13.2815 170.531 11.497 172.308 9.70871C172.975 9.04113 173.646 8.3782 174.319 7.71991C174.419 7.637 174.525 7.56247 174.638 7.49707H189.015C189.057 7.61083 189.085 7.72908 189.1 7.84943C189.1 12.3303 189.1 16.8102 189.1 21.2892C189.106 21.3831 189.121 21.4763 189.143 21.5677V22.0092C188.994 22.1763 188.853 22.3518 188.696 22.5106C188.079 23.1327 187.46 23.752 186.838 24.3685C186.047 25.1498 185.246 25.9214 184.459 26.7055C182.59 28.568 180.724 30.4319 178.86 32.2973C178.721 32.4449 178.548 32.5758 178.392 32.7151L163.971 32.7039ZM178.482 31.1288L178.586 31.2026C178.883 30.8753 179.167 30.5341 179.477 30.2207C180.733 28.9626 181.992 27.7092 183.256 26.4604C183.325 26.396 183.38 26.3173 183.415 26.2297C183.451 26.1421 183.467 26.0478 183.462 25.9534C183.456 21.856 183.456 17.7591 183.462 13.6626C183.462 13.6181 183.462 13.5735 183.462 13.5234C183.47 13.3228 183.41 13.2309 183.174 13.2309C179.031 13.2393 174.888 13.2393 170.745 13.2309C170.65 13.2283 170.555 13.246 170.467 13.2827C170.379 13.3194 170.3 13.3744 170.235 13.444C168.756 14.9296 167.276 16.4096 165.795 17.884C165.747 17.9327 165.703 17.987 165.621 18.079H178.486L178.482 31.1288ZM174.164 25.342V22.7989C174.164 22.4382 174.15 22.4229 173.795 22.4229H168.731C168.664 22.4229 168.592 22.4312 168.532 22.4229C168.323 22.4229 168.254 22.5231 168.254 22.7251C168.259 24.4651 168.259 26.2041 168.254 27.9422C168.254 28.1623 168.344 28.2556 168.552 28.2514C168.809 28.2514 169.065 28.2319 169.323 28.2319C170.843 28.2319 172.362 28.2319 173.88 28.2319C174.159 28.2319 174.159 28.2319 174.159 27.945C174.159 27.0759 174.159 26.2064 174.159 25.3364" fill="#1B4DFF"/>
<path d="M7.56694 14.1933C7.56694 15.3576 8.32737 16.0135 12.8593 16.8255H12.8621C21.9008 18.448 23.7114 21.1666 23.7114 25.0286C23.7114 27.3893 22.5735 32.8836 12.039 32.8836C8.06414 32.8836 1.22728 31.8488 0.0615682 24.9228L0.00585938 24.5913H6.42212L6.48619 24.7863C7.23547 27.0411 9.11704 28.0466 12.5877 28.0466C16.6725 28.0466 17.1447 26.6651 17.1447 25.6261C17.1447 24.1846 16.2213 23.2961 11.1769 22.4396C2.26207 20.9145 1.03369 17.8478 1.03369 14.7615C1.03369 10.1613 5.20906 7.18787 11.6727 7.18787C21.3061 7.18787 22.6041 12.7964 22.7755 14.515L22.8061 14.8269H16.4079L16.348 14.6208C15.9832 13.3381 15.1197 12.029 11.4916 12.029C9.70059 12.029 7.56694 12.4036 7.56694 14.1933Z" fill="white"/>
<path fill-rule="evenodd" clip-rule="evenodd" d="M71.4761 32.7039H78.7308L69.2631 7.48729H60.819L51.3109 32.7039H58.4012L60.3274 27.0118H69.5904L71.4761 32.7039ZM64.9596 12.3409L68.2798 22.537H61.6393L64.9596 12.3409Z" fill="white"/>
<path d="M88.9366 27.6219H102.503V32.7039H81.8867V7.48729H88.9366V27.6219Z" fill="white"/>
<path d="M105.797 7.48729V32.7039H126.826V27.6219H112.846V22.4646H125.958V17.6876H112.846V12.5679H126.863V7.48729H105.797Z" fill="white"/>
<path fill-rule="evenodd" clip-rule="evenodd" d="M143.038 7.48729C146.263 7.48729 148.77 8.19386 150.559 9.60701C152.348 11.0202 153.243 12.8989 153.243 15.2433C153.243 17.8162 152.355 19.7776 150.578 21.1276C149.794 21.7235 148.869 22.1879 147.803 22.5207L154.851 32.7039H147.063L141.288 23.4966H137.058V32.7039H130.131V7.48729H143.038ZM142.063 18.8352C143.429 18.8352 144.454 18.5803 145.137 18.0706C145.82 17.5608 146.162 16.7456 146.162 15.625C146.162 14.5303 145.82 13.7281 145.137 13.2183C144.454 12.7086 143.429 12.4537 142.063 12.4537H137.063V18.8352H142.063Z" fill="white"/>
<path d="M31.8685 20.1485C31.8685 24.3643 34.7919 27.2584 38.6135 27.2584C41.424 27.2584 43.5883 25.3782 44.488 22.4535H50.5296C49.4906 29.7875 44.7178 32.7387 38.6135 32.7387C30.8853 32.7387 25.5734 27.5954 25.5734 20.1485C25.5734 12.6724 30.8853 7.55692 38.6135 7.55692C43.3265 7.55692 48.1007 9.35771 49.9293 14.6793L44.261 16.5999C43.2554 14.1515 41.2123 13.0373 38.6135 13.0373C34.7919 13.0373 31.8685 15.9327 31.8685 20.1485Z" fill="white"/>
</g>
<defs>
<clipPath id="clip0_nav"><rect width="189.143" height="40" fill="white"/></clipPath>
</defs>
</svg>"""

# Scaler-themed CSS (matches the NV Contest Agent app).
st.html("""
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
  html, body, [data-testid="stApp"], [data-testid="stAppViewContainer"],
  [data-testid="stMain"], input, select, textarea, button, label, p {
    font-family: 'Inter', sans-serif !important;
  }
  [data-testid="stIconMaterial"], [class*="material-symbols"], [class*="Material-Symbols"] {
    font-family: "Material Symbols Rounded" !important; font-weight: normal !important;
    letter-spacing: normal !important; text-transform: none !important;
    font-feature-settings: "liga" !important; font-style: normal !important; display: inline-block !important;
  }
  [data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {
    visibility: hidden !important; height: 0 !important;
  }
  [data-testid="stApp"], [data-testid="stAppViewContainer"],
  [data-testid="stMain"] > div:first-child { background-color: #F5F6FA !important; }

  .scaler-nav {
    background: #1A1A2E; padding: 12px 32px; display: flex; align-items: center;
    justify-content: space-between; margin: -1rem -1rem 1.5rem -1rem; border-bottom: 3px solid #FF6B2B;
  }
  .scaler-nav img { height: 30px; }
  .scaler-nav-title { color:#fff; font-size:16px; font-weight:600; letter-spacing:0.3px; }

  button[kind="primary"], [data-testid="stBaseButton-primary"] {
    background-color:#FF6B2B !important; border:none !important; border-radius:8px !important;
    color:#fff !important; font-weight:600 !important; font-size:14px !important;
  }
  button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover { background-color:#E85D20 !important; }
  button[kind="secondary"], [data-testid="stBaseButton-secondary"] {
    border-radius:8px !important; font-size:14px !important; font-weight:500 !important;
  }

  [data-baseweb="tab-list"] { background:transparent !important; border-bottom:2px solid #E2E8F0 !important; gap:0 !important; }
  [data-baseweb="tab"] {
    font-weight:500 !important; font-size:14px !important; color:#64748B !important;
    padding:10px 24px !important; border-radius:0 !important; background:transparent !important;
  }
  [data-baseweb="tab"][aria-selected="true"] {
    color:#FF6B2B !important; border-bottom:2px solid #FF6B2B !important; font-weight:600 !important;
  }

  [data-testid="stMetric"] {
    background:#fff; border:1px solid #E2E8F0; border-radius:12px;
    padding:16px 18px; box-shadow:0 1px 3px rgba(0,0,0,0.06);
  }
  [data-testid="stDataFrame"] { border-radius:8px !important; overflow:hidden !important; }
  [data-testid="stSelectbox"] [data-baseweb="select"] > div:first-child {
    border-radius:8px !important; border-color:#CBD5E1 !important; background:#fff !important;
  }
  h2, h3 { color:#1A1A2E !important; }
  hr { border-color:#E2E8F0; margin:16px 0; }
  /* Keep the sidebar open/close control clickable above the nav bar */
  [data-testid="stSidebarCollapsedControl"], [data-testid="stSidebarCollapseButton"] {
    z-index: 1001 !important; visibility: visible !important;
  }
  [data-testid="stSidebar"] { background:#FFFFFF !important; border-right:1px solid #E2E8F0 !important; }
</style>
""")


# --------------------------------------------------------------------------- #
# Data: one row per learner (cached; Refresh clears it)
# --------------------------------------------------------------------------- #

@st.cache_data(ttl=600, show_spinner="Loading live data from the sheet…")
def load(intake: str, today_iso: str) -> pd.DataFrame:
    today = date.fromisoformat(today_iso)
    tracking, learner_index, responded, batch_rows, shifted = _load_live(intake, today)
    plan = build_plan(
        tracking_rows=tracking, learner_index=learner_index,
        responded_emails=responded, batch_rows=batch_rows, intake=intake, today=today,
        shifted_emails=shifted,
    )
    responded_norm = {e.strip().lower() for e in responded}
    shifted_norm = {e.strip().lower() for e in shifted}
    track_by_email = {str(r.get("email") or "").strip().lower(): r for r in tracking}
    action_by_email = {str(p.email or "").strip().lower(): p for p in plan}
    resp_date = dict(get_response_email_dates())
    form_persona = get_form_personas()

    # batch name -> earliest module start date ("move before" this date)
    batch_start = {}
    for b in get_batches_with_modules():
        starts = []
        for _name, when in b.get("modules", []):
            first = str(when).split(" to ")[0].strip()
            d = pd.to_datetime(first, errors="coerce")
            if pd.notna(d):
                starts.append(d)
        if starts:
            batch_start[str(b.get("batch_name") or "").strip()] = min(starts)

    records = []
    for email_l, lr in learner_index.items():
        t = track_by_email.get(email_l, {})
        p = action_by_email.get(email_l)
        sent = str(t.get("form_sent_date") or "").strip()
        records.append({
            "email": lr.get("email"),
            "program": PROGRAM_LABEL.get(lr.get("program"), lr.get("program") or "—"),
            "persona": lr.get("track") or "—",
            "form_persona": form_persona.get(email_l),
            "eligible": lr.get("form_status") == "FORM_REQUIRED",
            "not_ready": lr.get("eligibility_status") == "NOT_READY",
            "invited": bool(sent),
            "invited_date": sent or None,
            "enrolled_date": (str(t.get("enrolled_date") or "").strip() or None),
            "status": (str(t.get("status") or "").strip().lower() or None),
            "last_reminder_date": (str(t.get("last_reminder_date") or "").strip() or None),
            "shifted_done": (
                email_l in shifted_norm
                or str(t.get("status") or "").strip().lower()
                in ("shifted", "done", "complete", "completed")
            ),
            "responded": email_l in responded_norm,
            "responded_date": resp_date.get(email_l),
            "selected_bucket": lr.get("selected_bucket"),
            "selected_bucket_raw": lr.get("selected_bucket_raw"),
            "elig_status": lr.get("eligibility_status"),
            "elig_reason": lr.get("eligibility_reason"),
            "form_status": lr.get("form_status"),
            "resolved_batch": (rb := (getattr(p, "batch_name", None) if p else None)),
            "move_before": (
                batch_start[str(rb).strip()].date().isoformat()
                if rb and str(rb).strip() in batch_start else None
            ),
            "action": p.action if p else None,
            "reason": getattr(p, "reason", None) if p else None,
        })
    return pd.DataFrame(records)


# --------------------------------------------------------------------------- #
# Header + filters
# --------------------------------------------------------------------------- #

st.html(
    '<div class="scaler-nav"><div style="display:flex;align-items:center;gap:14px;">'
    + _NAV_LOGO_SVG
    + '<span class="scaler-nav-title">Neovarsity Electives</span></div></div>'
)
head = st.columns([3, 1])
head[0].caption(f"Intake **{INTAKE}** · live from the Elective sheet")
if head[1].button("🔄 Refresh data", width="stretch"):
    load.clear()

_require_password()

try:
    df = load(INTAKE, date.today().isoformat())
except Exception as exc:  # noqa: BLE001
    msg = str(exc)
    if "429" in msg or "Quota" in msg or "RESOURCE_EXHAUSTED" in msg:
        st.warning("⏳ Google Sheets is rate-limiting right now (too many reads in a "
                   "minute). Wait ~30 seconds, then click **Refresh data**.")
    else:
        st.error(f"Could not load data: {exc}")
    st.stop()

# Activity indicator — when the automation last ran + what's gone out today.
_today_iso = date.today().isoformat()
_inv_today = int((df["invited_date"] == _today_iso).sum())
_rem_today = int((df["last_reminder_date"] == _today_iso).sum())
if comms_held():
    st.error("⛔ **Comms are ON HOLD** — no invites or reminders will be sent "
             "(scheduled job, manual runs, and the buttons below are all paused). "
             "Ask Claude to *resume comms* when you're ready.")
_hb = _last_run_note()
if _hb:
    hb, when = _hb
    st.caption(
        f"🕒 Automation last ran **{when}** · {hb.get('mode', '?')} — "
        f"that run sent {hb.get('invites', 0)} invites, {hb.get('reminders', 0)} reminders."
        f"  ·  **Today so far:** {_inv_today} invites, {_rem_today} reminders sent."
    )
else:
    st.caption(f"🕒 **Today so far:** {_inv_today} invites, {_rem_today} reminders sent.")

# Filters — inline at the top so they're always visible (no sidebar needed).
progs = sorted(df["program"].dropna().unique())
personas = sorted(df["persona"].dropna().unique())
fc = st.columns([1, 1, 2])
sel_prog = fc[0].multiselect("Filter by Program", progs, default=progs)
sel_persona = fc[1].multiselect("Filter by Persona", personas, default=personas)

f = df[df["program"].isin(sel_prog) & df["persona"].isin(sel_persona)].copy()

# Shared figures
elig_n = int(f["eligible"].sum())
inv_n = int(f["invited"].sum())
# Responder funnel — every responder lands in exactly one bucket so the tiles
# reconcile: Responded = Pending to shift + Shifted (done) + No move needed.
resp_pop = f[f["responded"]]
resp_n = int(len(resp_pop))
shifted_n = int(resp_pop["shifted_done"].sum())
# Pending to shift now INCLUDES those needing review (responded but bucket not
# auto-resolved yet) — they still have to be moved, just need a manual look.
ready_n = int(resp_pop["action"].isin([SHIFT_READY, HANDED_OFF, SHIFT_BLOCKED]).sum())
review_n = int((resp_pop["action"] == SHIFT_BLOCKED).sum())
nomove_n = max(0, resp_n - shifted_n - ready_n)
remaining_invite = max(0, elig_n - inv_n)

overview, operations = st.tabs(["📊 Overview", "🛠 Operations"])

# --------------------------------------------------------------------------- #
# OVERVIEW (stakeholders)
# --------------------------------------------------------------------------- #
with overview:
    st.subheader("Headline")
    k = st.columns(4)
    k[0].metric("Coverage (invited)", f"{(inv_n/elig_n*100 if elig_n else 0):.0f}%",
                help=f"{inv_n:,} of {elig_n:,} eligible learners invited")
    k[1].metric("Response rate", f"{(resp_n/inv_n*100 if inv_n else 0):.0f}%",
                help=f"{resp_n:,} of {inv_n:,} invited have responded")
    k[2].metric("Responded", f"{resp_n:,}")
    days_left = math.ceil(remaining_invite / DAILY_CAP) if remaining_invite else 0
    k[3].metric("Invites finish in", "done" if days_left == 0 else f"~{days_left} day(s)",
                help=f"{remaining_invite:,} left at {DAILY_CAP}/day")

    st.subheader("Shifts")
    s = st.columns(3)
    s[0].metric("Pending to shift", f"{ready_n:,}",
                help="Responders awaiting the manual Admin-V2 move — includes "
                     f"{review_n:,} needing review (bucket not auto-resolved yet)")
    s[1].metric("Shifted (done)", f"{shifted_n:,}",
                help="Learners marked status=shifted in Form Tracking")
    s[2].metric("No move needed", f"{nomove_n:,}",
                help="Responded but stay put — chose their default bucket / already settled")
    st.caption(
        f"Responded ({resp_n}) = Pending to shift ({ready_n}) "
        f"+ Shifted ({shifted_n}) + No move needed ({nomove_n})."
    )

    st.subheader("Reminders")
    rm = st.columns(3)
    remind_due = int((f["action"] == REMIND).sum())
    reminded_once = int(f["last_reminder_date"].notna().sum())
    awaiting = int((f["invited"] & ~f["responded"]
                    & (f["status"].fillna("") != "closed")).sum())
    rm[0].metric("Reminders due today", f"{remind_due:,}",
                 help="Non-responders due an alternate-day reminder in today's run")
    rm[1].metric("Reminded at least once", f"{reminded_once:,}",
                 help="Invited learners who have received one or more reminders")
    rm[2].metric("Awaiting response", f"{awaiting:,}",
                 help="Invited, not yet responded, still inside the 15-day window")

    st.subheader("New this week (last 7 days)")
    cutoff = pd.Timestamp(date.today()) - pd.Timedelta(days=7)

    def _recent(col):
        return int((pd.to_datetime(f[col], errors="coerce") >= cutoff).sum())

    w = st.columns(3)
    w[0].metric("Newly eligible", f"{_recent('enrolled_date'):,}",
                help="Learners auto-enrolled by the daily job in the last 7 days")
    w[1].metric("Newly invited", f"{_recent('invited_date'):,}")
    w[2].metric("Newly responded", f"{_recent('responded_date'):,}")

    st.subheader("Invitation rollout")
    pct = inv_n / elig_n if elig_n else 0
    st.progress(min(pct, 1.0), text=f"Invited {inv_n:,} of {elig_n:,} eligible ({pct*100:.0f}%)")

    st.subheader("By program & persona")
    grp = f.groupby(["program", "persona"]).agg(
        Eligible=("eligible", "sum"), Invited=("invited", "sum"), Responded=("responded", "sum"),
    ).reset_index()
    grp["Response %"] = (100 * grp["Responded"] / grp["Invited"].where(grp["Invited"] > 0)).round().fillna(0).astype(int)
    grp = grp[grp["Eligible"] > 0].rename(columns={"program": "Program", "persona": "Persona"})
    if not grp.empty:
        st.dataframe(grp, width="stretch", hide_index=True)

# --------------------------------------------------------------------------- #
# OPERATIONS (operator)
# --------------------------------------------------------------------------- #
with operations:
    st.subheader("What the automation is doing today")
    labels = [(INVITE, "Send invite"), (REMIND, "Send reminder"), (SHIFT_READY, "Hand off"),
              (HANDED_OFF, "Awaiting shift"), (ON_DEFAULT, "On default"),
              (CLOSE, "Close"), (SHIFT_BLOCKED, "Needs attention"), (WAIT, "Waiting"), (SKIP, "Skip")]
    cols = st.columns(len(labels))
    for i, (key, lab) in enumerate(labels):
        cols[i].metric(lab, f"{int((f['action'] == key).sum()):,}")

    # ----- Manual send controls -----------------------------------------
    st.subheader("Send emails now")
    if comms_held():
        st.warning("⛔ Comms are on hold — sending is disabled. Ask Claude to "
                   "*resume comms* to re-enable.")
    else:
        n_invite = int((df["action"] == INVITE).sum())
        n_remind = int((df["action"] == REMIND).sum())
        st.caption(
            "Trigger a live send now (this also runs automatically every 3 hours). "
            "Respects the 200/day cap — sending a large batch can take a few minutes."
        )
        b1, b2 = st.columns(2)
        if b1.button(f"📧 Send initial invites  ·  {n_invite:,} due", width="stretch"):
            st.session_state["confirm_send"] = "invite"
        if b2.button(f"🔔 Send reminders  ·  {n_remind:,} due", width="stretch"):
            st.session_state["confirm_send"] = "reminder"

        _pending = st.session_state.get("confirm_send")
        if _pending:
            _label = "initial invites" if _pending == "invite" else "reminders"
            st.warning(f"Send **{_label}** now? This emails learners live, up to the "
                       "200/day cap. It can't be undone.")
            cc1, cc2 = st.columns(2)
            if cc1.button("✅ Yes, send now", width="stretch"):
                with st.spinner(f"Sending {_label}… (this can take a few minutes)"):
                    try:
                        res = send_now(INTAKE, _pending, today=date.today())
                        st.success(
                            f"Sent **{res['sent']:,}** {_label} (of {res['due']:,} due). "
                            f"Today's remaining allowance beforehand was {res['cap_remaining_today']:,}."
                        )
                    except Exception as exc:  # noqa: BLE001
                        st.error(f"Send failed: {exc}")
                st.session_state["confirm_send"] = None
                load.clear()
            if cc2.button("Cancel", width="stretch"):
                st.session_state["confirm_send"] = None
                st.rerun()

    st.subheader("Responders to move — who → which batch → by when")
    st.caption("Each learner responded; move them to the batch shown, before the 'Move before' date (that batch's first class).")
    st.info(
        "✅ **Done a shift?** In the **Form Tracking** tab, set that learner's "
        "**status** column to **shifted**. They'll drop off this list on the next "
        "refresh, and the system will never re-email or re-shift them. Leave a row "
        "unmarked and it stays here as a to-do."
    )
    ready = f[f["action"].isin([SHIFT_READY, HANDED_OFF])][
        ["email", "program", "persona", "form_persona", "selected_bucket", "resolved_batch", "move_before"]
    ].copy()
    ready["move_before"] = ready["move_before"].fillna("date TBA")
    ready["form_persona"] = ready["form_persona"].fillna("—")
    ready = ready.rename(columns={
        "email": "Learner email", "program": "Program",
        "persona": "Persona (record)", "form_persona": "Persona (form)",
        "selected_bucket": "Chose bucket", "resolved_batch": "Move to batch",
        "move_before": "Move before",
    })
    st.caption("Move-before urgency:  🔴 due ≤7 days   🟠 ≤14 days   🟢 later   ⚪ to be announced")

    def _move_color(v):
        if not isinstance(v, str) or v == "date TBA":
            return "background-color:#F1F5F9;color:#64748B"
        try:
            days = (pd.to_datetime(v).date() - date.today()).days
        except Exception:
            return ""
        if days <= 7:
            return "background-color:#FEE2E2;color:#991B1B;font-weight:600"   # red
        if days <= 14:
            return "background-color:#FEF3C7;color:#92400E"                   # amber
        return "background-color:#DCFCE7;color:#166534"                       # green

    st.dataframe(ready.style.map(_move_color, subset=["Move before"]),
                 width="stretch", hide_index=True)
    if SHEET_URL:
        st.link_button("📄 View the data in Google Sheet", SHEET_URL)

    st.subheader("Needs attention — manual review")
    st.caption("These learners replied but couldn't be auto-placed. Each row says what they picked and why it needs a human.")
    blk = f[f["action"] == SHIFT_BLOCKED].copy()

    def _why(r):
        fs = r.get("form_status")
        if fs in ("NOT_ELIGIBLE", "EXCLUDED"):
            reason = r.get("elig_reason") or "their record now marks them not eligible"
            return f"Replied, but record now marks them not eligible — {reason}"
        return r.get("reason") or "Needs manual review."

    if blk.empty:
        st.caption("Nothing needs attention right now. 🎉")
    else:
        blk["Why it needs attention"] = blk.apply(_why, axis=1)
        blk["Chose"] = blk["selected_bucket"].fillna("—")
        show = blk[["email", "persona", "Chose", "Why it needs attention"]].rename(
            columns={"email": "Email", "persona": "Persona"})
        st.dataframe(
            show.style.set_properties(**{"background-color": "#FEF2F2", "color": "#991B1B"}),
            width="stretch", hide_index=True,
            column_config={"Why it needs attention": st.column_config.TextColumn(width="large")},
        )
