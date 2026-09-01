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

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from modules.elective_output import get_response_email_dates
from modules.elective_runner import (
    HANDED_OFF,
    INVITE,
    ON_DEFAULT,
    SHIFT_BLOCKED,
    SHIFT_READY,
    _load_live,
    build_plan,
)
from modules.elective_schedule import CLOSE, REMIND, SKIP, WAIT

INTAKE = os.getenv("ELECTIVE_INTAKE", "Sep26")
DAILY_CAP = int(os.getenv("GMAIL_DAILY_CAP", "1500"))
PROGRAM_LABEL = {"academy": "Academy", "dsml": "DSML"}

st.set_page_config(
    page_title="Neovarsity Electives",
    page_icon="https://www.scaler.com/favicon.ico",
    layout="wide",
)

_SCALER_LOGO = (
    "https://www.scaler.com/storyblok-assets/f/290352327034910"
    "/190x40/762eb27df8/scaler-logo.svg"
)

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
</style>
""")


# --------------------------------------------------------------------------- #
# Data: one row per learner (cached; Refresh clears it)
# --------------------------------------------------------------------------- #

@st.cache_data(ttl=600, show_spinner="Loading live data from the sheet…")
def load(intake: str, today_iso: str) -> pd.DataFrame:
    today = date.fromisoformat(today_iso)
    tracking, learner_index, responded, batch_rows = _load_live(intake, today)
    plan = build_plan(
        tracking_rows=tracking, learner_index=learner_index,
        responded_emails=responded, batch_rows=batch_rows, intake=intake, today=today,
    )
    responded_norm = {e.strip().lower() for e in responded}
    track_by_email = {str(r.get("email") or "").strip().lower(): r for r in tracking}
    action_by_email = {str(p.email or "").strip().lower(): p for p in plan}
    resp_date = dict(get_response_email_dates())

    records = []
    for email_l, lr in learner_index.items():
        t = track_by_email.get(email_l, {})
        p = action_by_email.get(email_l)
        sent = str(t.get("form_sent_date") or "").strip()
        records.append({
            "email": lr.get("email"),
            "program": PROGRAM_LABEL.get(lr.get("program"), lr.get("program") or "—"),
            "persona": lr.get("track") or "—",
            "eligible": lr.get("form_status") == "FORM_REQUIRED",
            "not_ready": lr.get("eligibility_status") == "NOT_READY",
            "invited": bool(sent),
            "invited_date": sent or None,
            "enrolled_date": (str(t.get("enrolled_date") or "").strip() or None),
            "status": (str(t.get("status") or "").strip().lower() or None),
            "responded": email_l in responded_norm,
            "responded_date": resp_date.get(email_l),
            "selected_bucket": lr.get("selected_bucket"),
            "resolved_batch": getattr(p, "batch_name", None) if p else None,
            "action": p.action if p else None,
            "reason": getattr(p, "reason", None) if p else None,
        })
    return pd.DataFrame(records)


def _daily(series_dates: pd.Series, start, end) -> pd.Series:
    s = pd.to_datetime(series_dates.dropna(), errors="coerce").dropna()
    counts = s.dt.floor("D").value_counts().sort_index()
    if counts.empty:
        return pd.Series(0, index=pd.date_range(end, end))
    rng = pd.date_range(min(start, counts.index.min()), end)
    return counts.reindex(rng, fill_value=0)


# --------------------------------------------------------------------------- #
# Header + filters
# --------------------------------------------------------------------------- #

st.html(
    f'<div class="scaler-nav"><img src="{_SCALER_LOGO}" alt="Scaler">'
    f'<span class="scaler-nav-title">Neovarsity Electives</span></div>'
)
head = st.columns([3, 1])
head[0].caption(f"Intake **{INTAKE}** · live from the Elective sheet")
if head[1].button("🔄 Refresh data", width="stretch"):
    load.clear()

df = load(INTAKE, date.today().isoformat())

with st.sidebar:
    st.header("Filters")
    progs = sorted(df["program"].dropna().unique())
    personas = sorted(df["persona"].dropna().unique())
    sel_prog = st.multiselect("Program", progs, default=progs)
    sel_persona = st.multiselect("Persona", personas, default=personas)

f = df[df["program"].isin(sel_prog) & df["persona"].isin(sel_persona)].copy()

# Shared figures
elig_n = int(f["eligible"].sum())
inv_n = int(f["invited"].sum())
resp_n = int((f["eligible"] & f["responded"]).sum())
ready_n = int(f["action"].isin([SHIFT_READY, HANDED_OFF]).sum())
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

    st.subheader("New this week (last 7 days)")
    cutoff = pd.Timestamp(date.today()) - pd.Timedelta(days=7)

    def _recent(col):
        return int((pd.to_datetime(f[col], errors="coerce") >= cutoff).sum())

    w = st.columns(3)
    w[0].metric("Newly eligible", f"{_recent('enrolled_date'):,}",
                help="Learners auto-enrolled by the daily job in the last 7 days")
    w[1].metric("Newly invited", f"{_recent('invited_date'):,}")
    w[2].metric("Newly responded", f"{_recent('responded_date'):,}")

    st.subheader("Funnel")
    funnel = pd.DataFrame({
        "Stage": ["Eligible", "Invited", "Responded", "Ready to shift"],
        "Count": [elig_n, inv_n, resp_n, ready_n],
    })
    base = alt.Chart(funnel).encode(
        y=alt.Y("Stage:N", sort=["Eligible", "Invited", "Responded", "Ready to shift"], title=None),
        x=alt.X("Count:Q", title=None),
    )
    st.altair_chart(
        (base.mark_bar() + base.mark_text(align="left", dx=3).encode(text="Count:Q"))
        .properties(width="container", height=200),
    )

    st.subheader("Invitation rollout")
    pct = inv_n / elig_n if elig_n else 0
    st.progress(min(pct, 1.0), text=f"Invited {inv_n:,} of {elig_n:,} eligible ({pct*100:.0f}%)")

    st.subheader("Trends over time")
    today_ts = pd.Timestamp(date.today())
    starts = pd.to_datetime(pd.concat([f["invited_date"], f["responded_date"]]).dropna(),
                            errors="coerce").dropna()
    start_ts = starts.min() if not starts.empty else today_ts
    inv_daily = _daily(f["invited_date"], start_ts, today_ts)
    resp_daily = _daily(f.loc[f["responded"], "responded_date"], start_ts, today_ts).reindex(inv_daily.index, fill_value=0)
    ts = pd.DataFrame({"Invited": inv_daily, "Responses": resp_daily})
    ts.index.name = "Date"
    ts["Invited (cumulative)"] = ts["Invited"].cumsum()
    ts["Responses (cumulative)"] = ts["Responses"].cumsum()
    ts["Response rate %"] = (100 * ts["Responses (cumulative)"] /
                             ts["Invited (cumulative)"].where(ts["Invited (cumulative)"] > 0)).round(1).fillna(0)
    a, b = st.columns(2)
    a.caption("Invitations sent per day"); a.bar_chart(ts["Invited"])
    b.caption("Responses per day"); b.bar_chart(ts["Responses"])
    c1, c2 = st.columns(2)
    c1.caption("Cumulative invited vs responses"); c1.line_chart(ts[["Invited (cumulative)", "Responses (cumulative)"]])
    c2.caption("Response-rate trend"); c2.line_chart(ts["Response rate %"])

    st.subheader("By program & persona")
    f["_resp_elig"] = f["eligible"] & f["responded"]
    grp = f.groupby(["program", "persona"]).agg(
        Eligible=("eligible", "sum"), Invited=("invited", "sum"), Responded=("_resp_elig", "sum"),
    ).reset_index()
    grp["Response %"] = (100 * grp["Responded"] / grp["Invited"].where(grp["Invited"] > 0)).round().fillna(0).astype(int)
    grp = grp[grp["Eligible"] > 0].rename(columns={"program": "Program", "persona": "Persona"})
    if not grp.empty:
        st.dataframe(grp, width="stretch", hide_index=True)

    st.subheader("Bucket demand (responders)")
    bsel = f[f["eligible"] & f["responded"] & f["selected_bucket"].notna()].copy()
    if not bsel.empty:
        bsel["Group"] = bsel["program"] + " " + bsel["persona"]
        st.bar_chart(bsel.groupby(["Group", "selected_bucket"]).size().unstack(fill_value=0))
    else:
        st.info("No bucket choices recorded yet.")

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

    st.subheader("Ready to shift — enter these in Admin V2")
    ready = f[f["action"].isin([SHIFT_READY, HANDED_OFF])][["email", "program", "persona", "resolved_batch"]]
    ready = ready.rename(columns={"email": "Email", "program": "Program", "persona": "Persona", "resolved_batch": "Batch"})
    st.dataframe(ready, width="stretch", hide_index=True)
    if not ready.empty:
        st.download_button("⬇ Download ready-to-shift (CSV)", ready.to_csv(index=False),
                           "ready_to_shift.csv", "text/csv")

    st.subheader("Needs attention — manual review")
    blocked = f[f["action"] == SHIFT_BLOCKED][["email", "selected_bucket", "reason"]]
    blocked = blocked.rename(columns={"email": "Email", "selected_bucket": "Bucket", "reason": "Reason"})
    st.dataframe(blocked, width="stretch", hide_index=True)
