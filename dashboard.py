"""
Neovarsity Electives — live analytics dashboard.

Reads the live Google Sheet (learners, Form Tracking, Batch Master) and shows a
simple overview of the elective rollout: eligibility, invitations, responses,
bucket choices, and the manual-shift action queue.

Run:
    streamlit run dashboard.py
"""

from __future__ import annotations

import os
from collections import Counter
from datetime import date

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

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
from modules.elective_output import get_response_dates

INTAKE = os.getenv("ELECTIVE_INTAKE", "Sep26")

st.set_page_config(page_title="Neovarsity Electives", page_icon="🎓", layout="wide")


# --------------------------------------------------------------------------- #
# Data (cached; refresh button clears it)
# --------------------------------------------------------------------------- #

@st.cache_data(ttl=600, show_spinner="Loading live data from the sheet…")
def load(intake: str, today_iso: str) -> dict:
    today = date.fromisoformat(today_iso)
    tracking, learner_index, responded, batch_rows = _load_live(intake, today)
    plan = build_plan(
        tracking_rows=tracking, learner_index=learner_index,
        responded_emails=responded, batch_rows=batch_rows,
        intake=intake, today=today,
    )
    learners = list(learner_index.values())
    responded_norm = {e.strip().lower() for e in responded}

    def fs(v):  # form_status count helper
        return sum(1 for r in learners if r.get("form_status") == v)

    eligible = [r for r in learners if r.get("form_status") == "FORM_REQUIRED"]

    # Rollout state from Form Tracking
    invited = sum(1 for r in tracking if str(r.get("form_sent_date") or "").strip())
    status_counts = Counter(
        (str(r.get("status") or "").strip().lower() or "open") for r in tracking
    )
    tracked_emails = {str(r.get("email") or "").strip().lower() for r in tracking}
    responded_count = len(tracked_emails & responded_norm)

    # Action plan (what the automation would do right now)
    action_counts = Counter(p.action for p in plan)

    # Per program+persona (eligible cohort)
    rows_pp = []
    groups: dict[tuple, list] = {}
    for r in eligible:
        groups.setdefault((r.get("program"), r.get("track")), []).append(r)
    for (prog, trk), rs in sorted(groups.items(), key=lambda kv: str(kv[0])):
        emails = {str(r.get("email") or "").strip().lower() for r in rs}
        inv = sum(
            1 for t in tracking
            if str(t.get("email") or "").strip().lower() in emails
            and str(t.get("form_sent_date") or "").strip()
        )
        resp = len(emails & responded_norm)
        rows_pp.append({
            "Program": prog, "Persona": trk, "Eligible": len(rs),
            "Invited": inv, "Responded": resp,
            "Response %": (round(100 * resp / inv) if inv else 0),
        })

    # Bucket choices among eligible responders
    bucket_rows = []
    for r in eligible:
        email = str(r.get("email") or "").strip().lower()
        sel = r.get("selected_bucket")
        if email in responded_norm and sel:
            bucket_rows.append({
                "Program": r.get("program"), "Persona": r.get("track"),
                "Bucket": sel,
            })

    # Action queue lists
    ready = [
        {"Email": p.email, "Batch": p.batch_name or "(resolving)",
         "Status": "ready" if p.action == SHIFT_READY else "awaiting manual shift"}
        for p in plan if p.action in (SHIFT_READY, HANDED_OFF)
    ]
    blocked = [
        {"Email": p.email, "Bucket": p.selected_bucket or "", "Reason": p.reason}
        for p in plan if p.action == SHIFT_BLOCKED
    ]

    # Responses per day (submission timestamps from the Form)
    responses_by_date = sorted(Counter(get_response_dates()).items())

    return {
        "total": len(learners),
        "eligible": len(eligible),
        "responses_by_date": responses_by_date,
        "not_ready": sum(1 for r in learners if r.get("eligibility_status") == "NOT_READY"),
        "excluded": fs("EXCLUDED"),
        "invited": invited,
        "responded": responded_count,
        "status_counts": dict(status_counts),
        "action_counts": dict(action_counts),
        "per_pp": rows_pp,
        "buckets": bucket_rows,
        "ready": ready,
        "blocked": blocked,
    }


# --------------------------------------------------------------------------- #
# Layout
# --------------------------------------------------------------------------- #

st.title("🎓 Neovarsity Electives — Dashboard")
top = st.columns([3, 1])
top[0].caption(f"Intake **{INTAKE}** · live from the Elective sheet")
if top[1].button("🔄 Refresh data", width="stretch"):
    load.clear()

d = load(INTAKE, date.today().isoformat())

# --- Overview tiles ---
st.subheader("Overview")
c = st.columns(4)
c[0].metric("Eligible learners", f"{d['eligible']:,}")
c[1].metric("Invited so far", f"{d['invited']:,}")
c[2].metric("Responded", f"{d['responded']:,}")
pending = d["action_counts"].get(SHIFT_READY, 0) + d["action_counts"].get(HANDED_OFF, 0)
c[3].metric("Ready to shift", f"{pending:,}")

c = st.columns(4)
c[0].metric("Not yet ready", f"{d['not_ready']:,}", help="Core modules not completed")
c[1].metric("Graduated / excluded", f"{d['excluded']:,}")
c[2].metric("On default (no change)", f"{d['status_counts'].get('no_change', 0):,}")
c[3].metric("Closed (day-15, no response)", f"{d['status_counts'].get('closed', 0):,}")

# --- Rollout progress ---
st.subheader("Invitation rollout")
pct = (d["invited"] / d["eligible"]) if d["eligible"] else 0
st.progress(min(pct, 1.0), text=f"Invited {d['invited']:,} of {d['eligible']:,} eligible ({pct*100:.0f}%)")
remaining = max(0, d["eligible"] - d["invited"])
st.caption(f"{remaining:,} still to be invited · {d['action_counts'].get(REMIND, 0):,} reminder(s) due today")

# --- Today's actions ---
st.subheader("What the automation is doing today")
labels = {
    INVITE: "Send invite", REMIND: "Send reminder", SHIFT_READY: "Hand off (shift)",
    HANDED_OFF: "Awaiting manual shift", ON_DEFAULT: "On default (no change)",
    SHIFT_BLOCKED: "Needs attention", CLOSE: "Close", WAIT: "Waiting", SKIP: "Skip (bad data)",
}
ac = d["action_counts"]
cols = st.columns(5)
for i, key in enumerate([INVITE, REMIND, SHIFT_READY, HANDED_OFF, SHIFT_BLOCKED]):
    cols[i].metric(labels[key], f"{ac.get(key, 0):,}")

# --- Per program & persona ---
st.subheader("By program & persona")
if d["per_pp"]:
    st.dataframe(pd.DataFrame(d["per_pp"]), width="stretch", hide_index=True)

# --- Bucket choices ---
st.subheader("Bucket choices (responders)")
if d["buckets"]:
    bdf = pd.DataFrame(d["buckets"])
    bdf["Group"] = bdf["Program"].str.title() + " " + bdf["Persona"]
    chart = bdf.groupby(["Group", "Bucket"]).size().unstack(fill_value=0)
    st.bar_chart(chart)
else:
    st.info("No bucket choices recorded yet.")

# --- Responses over time ---
st.subheader("Responses over time")
if d["responses_by_date"]:
    rdf = pd.DataFrame(d["responses_by_date"], columns=["Date", "Responses"])
    rdf["Date"] = pd.to_datetime(rdf["Date"])
    rdf = rdf.set_index("Date").sort_index()
    # Fill missing days (0) through today so the timeline is continuous.
    full = pd.date_range(rdf.index.min(), pd.Timestamp(date.today()))
    rdf = rdf.reindex(full, fill_value=0)
    rdf.index.name = "Date"
    rdf["Cumulative"] = rdf["Responses"].cumsum()
    lc, rc = st.columns(2)
    with lc:
        st.caption("Responses per day")
        st.bar_chart(rdf["Responses"])
    with rc:
        st.caption("Cumulative responses")
        st.line_chart(rdf["Cumulative"])
else:
    st.info("No responses yet.")

# --- Action queue ---
st.subheader("Action queue")
left, right = st.columns(2)
with left:
    st.markdown(f"**Ready to shift ({len(d['ready'])})** — enter these in Admin V2")
    st.dataframe(pd.DataFrame(d["ready"]) if d["ready"] else pd.DataFrame(columns=["Email", "Batch", "Status"]),
                 width="stretch", hide_index=True)
with right:
    st.markdown(f"**Needs attention ({len(d['blocked'])})** — manual review")
    st.dataframe(pd.DataFrame(d["blocked"]) if d["blocked"] else pd.DataFrame(columns=["Email", "Bucket", "Reason"]),
                 width="stretch", hide_index=True)
