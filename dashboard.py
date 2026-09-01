"""
Neovarsity Electives — live analytics dashboard.

Reads the live Google Sheet (learners, Form Tracking, Batch Master) and shows a
simple overview of the elective rollout: eligibility, invitations, responses,
bucket choices, trends over time, and the manual-shift action queue. Filterable
by program and persona.

Run:
    streamlit run dashboard.py
"""

from __future__ import annotations

import os
from datetime import date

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
PROGRAM_LABEL = {"academy": "Academy", "dsml": "DSML"}

st.set_page_config(page_title="Neovarsity Electives", page_icon="🎓", layout="wide")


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
    resp_date = dict(get_response_email_dates())  # email -> last response date

    records = []
    for email_l, lr in learner_index.items():
        t = track_by_email.get(email_l, {})
        p = action_by_email.get(email_l)
        sent = str(t.get("form_sent_date") or "").strip()
        records.append({
            "email": lr.get("email"),
            "program": PROGRAM_LABEL.get(lr.get("program"), lr.get("program") or "—"),
            "persona": lr.get("track") or "—",
            "form_status": lr.get("form_status"),
            "eligible": lr.get("form_status") == "FORM_REQUIRED",
            "excluded": lr.get("form_status") == "EXCLUDED",
            "not_ready": lr.get("eligibility_status") == "NOT_READY",
            "invited": bool(sent),
            "invited_date": sent or None,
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
    """Count non-null date strings per day, reindexed continuously to `end`."""
    s = pd.to_datetime(series_dates.dropna())
    counts = s.dt.floor("D").value_counts().sort_index()
    if counts.empty:
        idx = pd.date_range(end, end)
        return pd.Series(0, index=idx)
    rng = pd.date_range(min(start, counts.index.min()), end)
    return counts.reindex(rng, fill_value=0)


# --------------------------------------------------------------------------- #
# Layout
# --------------------------------------------------------------------------- #

st.title("🎓 Neovarsity Electives — Dashboard")
head = st.columns([3, 1])
head[0].caption(f"Intake **{INTAKE}** · live from the Elective sheet")
if head[1].button("🔄 Refresh data", width="stretch"):
    load.clear()

df = load(INTAKE, date.today().isoformat())

# --- Filters ---
with st.sidebar:
    st.header("Filters")
    progs = sorted(df["program"].dropna().unique())
    personas = sorted(df["persona"].dropna().unique())
    sel_prog = st.multiselect("Program", progs, default=progs)
    sel_persona = st.multiselect("Persona", personas, default=personas)

f = df[df["program"].isin(sel_prog) & df["persona"].isin(sel_persona)]

# --- Overview tiles ---
st.subheader("Overview")
c = st.columns(4)
c[0].metric("Eligible learners", f"{int(f['eligible'].sum()):,}")
c[1].metric("Invited so far", f"{int(f['invited'].sum()):,}")
c[2].metric("Responded", f"{int((f['eligible'] & f['responded']).sum()):,}")
pending = int(f["action"].isin([SHIFT_READY, HANDED_OFF]).sum())
c[3].metric("Ready to shift", f"{pending:,}")
c = st.columns(4)
c[0].metric("Not yet ready", f"{int(f['not_ready'].sum()):,}", help="Core modules not completed")
c[1].metric("Graduated / excluded", f"{int(f['excluded'].sum()):,}")
c[2].metric("On default (no change)", f"{int((f['status'] == 'no_change').sum()):,}")
c[3].metric("Closed (day-15, no response)", f"{int((f['status'] == 'closed').sum()):,}")

# --- Rollout progress ---
st.subheader("Invitation rollout")
elig_n, inv_n = int(f["eligible"].sum()), int(f["invited"].sum())
pct = inv_n / elig_n if elig_n else 0
st.progress(min(pct, 1.0), text=f"Invited {inv_n:,} of {elig_n:,} eligible ({pct*100:.0f}%)")
st.caption(f"{max(0, elig_n - inv_n):,} still to be invited · "
           f"{int((f['action'] == REMIND).sum()):,} reminder(s) due today")

# --- Today's actions ---
st.subheader("What the automation is doing today")
labels = [(INVITE, "Send invite"), (REMIND, "Send reminder"), (SHIFT_READY, "Hand off (shift)"),
          (HANDED_OFF, "Awaiting shift"), (SHIFT_BLOCKED, "Needs attention")]
cols = st.columns(len(labels))
for i, (key, lab) in enumerate(labels):
    cols[i].metric(lab, f"{int((f['action'] == key).sum()):,}")

# --- By program & persona ---
st.subheader("By program & persona")
f = f.assign(_resp_elig=(f["eligible"] & f["responded"]))
grp = f.groupby(["program", "persona"]).agg(
    Eligible=("eligible", "sum"), Invited=("invited", "sum"),
    Responded=("_resp_elig", "sum"),
).reset_index()
grp["Response %"] = (100 * grp["Responded"] / grp["Invited"].where(grp["Invited"] > 0)).round().fillna(0).astype(int)
grp = grp[grp["Eligible"] > 0].rename(columns={"program": "Program", "persona": "Persona"})
if not grp.empty:
    st.dataframe(grp, width="stretch", hide_index=True)

# --- Bucket choices ---
st.subheader("Bucket choices (responders)")
bsel = f[f["eligible"] & f["responded"] & f["selected_bucket"].notna()].copy()
if not bsel.empty:
    bsel["Group"] = bsel["program"] + " " + bsel["persona"]
    st.bar_chart(bsel.groupby(["Group", "selected_bucket"]).size().unstack(fill_value=0))
else:
    st.info("No bucket choices recorded yet.")

# --- Trends over time ---
st.subheader("Trends over time")
today_ts = pd.Timestamp(date.today())
start_candidates = pd.to_datetime(
    pd.concat([f["invited_date"], f["responded_date"]]).dropna(), errors="coerce"
).dropna()
start_ts = start_candidates.min() if not start_candidates.empty else today_ts
inv_daily = _daily(f["invited_date"], start_ts, today_ts)
resp_daily = _daily(f.loc[f["responded"], "responded_date"], start_ts, today_ts).reindex(inv_daily.index, fill_value=0)

ts = pd.DataFrame({"Invited": inv_daily, "Responses": resp_daily})
ts.index.name = "Date"
ts["Invited (cumulative)"] = ts["Invited"].cumsum()
ts["Responses (cumulative)"] = ts["Responses"].cumsum()
ts["Response rate %"] = (100 * ts["Responses (cumulative)"] /
                         ts["Invited (cumulative)"].where(ts["Invited (cumulative)"] > 0)).round(1).fillna(0)

t1, t2 = st.columns(2)
with t1:
    st.caption("Invitations sent per day")
    st.bar_chart(ts["Invited"])
with t2:
    st.caption("Responses per day")
    st.bar_chart(ts["Responses"])
t3, t4 = st.columns(2)
with t3:
    st.caption("Cumulative invited vs responses")
    st.line_chart(ts[["Invited (cumulative)", "Responses (cumulative)"]])
with t4:
    st.caption("Response rate trend (responses ÷ invited)")
    st.line_chart(ts["Response rate %"])

# --- Action queue ---
st.subheader("Action queue")
left, right = st.columns(2)
with left:
    ready = f[f["action"].isin([SHIFT_READY, HANDED_OFF])][["email", "program", "persona", "resolved_batch"]]
    ready = ready.rename(columns={"email": "Email", "program": "Program",
                                  "persona": "Persona", "resolved_batch": "Batch"})
    st.markdown(f"**Ready to shift ({len(ready)})** — enter these in Admin V2")
    st.dataframe(ready, width="stretch", hide_index=True)
with right:
    blocked = f[f["action"] == SHIFT_BLOCKED][["email", "selected_bucket", "reason"]]
    blocked = blocked.rename(columns={"email": "Email", "selected_bucket": "Bucket", "reason": "Reason"})
    st.markdown(f"**Needs attention ({len(blocked)})** — manual review")
    st.dataframe(blocked, width="stretch", hide_index=True)
