# Cutover Plan — Phase-1 dual-module-mapping eligibility engine

**Goal:** move the new Power BI–based eligibility engine from shadow (analysis-only)
to driving the live daily run, replacing the old roster-flag engine — safely and
reversibly.

**Status when written:** branch `phase1-dual-module-mapping`. New engine validated
in shadow only; it changes nothing in production yet. Comms are HELD (nothing sends
regardless), so cutover makes the *logic* production-ready; real-world effect is
still gated by the comms hold.

---

## 1. The two engines today

| | Old (live) | New (phase-1, shadow only) |
|---|---|---|
| Entry | `elective_engine.check_eligibility` + `get_bucket_options` (A/B/C config) | `elective_eligibility_v2.check_eligibility_v2` + `elective_buckets_v2.plan_with_history` |
| Core signal | roster `base_module_completed` flag | per-module Power BI export (MLOps / Cloud&AWS = DSML base; HLD + capstone/LLD4 = Academy) |
| Driven by | `elective_output.build_output()` → `elective_runner.build_plan()` | `scripts/eligibility_shadow_report.py` (compare only) |
| Buckets | A / B / C | numbered 1 / 2 / 3 |

Cutover = point `build_output()` (and thus the daily run) at the new engine.

---

## 2. Validation already done (confidence to proceed)

Shadow on fresh export `data (60)` (Dec 16): 4,916 learners, **148 differ**. All diffs
accounted for:
- **59** legitimate elective catches (Power BI sees electives the roster undercounted) — new engine more correct.
- **29** real new invites (completed the base module; old roster flag was stale) — verified genuine.
- **57** NEEDS_REVIEW = learners simply absent from that export (coverage, not logic).
- **4** base-module edge cases — handled manually (marked completed).
- 1,895 NN/CV/NLP suppressions confirmed **intentional** (transition rule, test-backed).

Engines agree on the other ~4,768. The disagreements are understood, not surprises.

---

## 3. Steps to cut over

1. **Add an engine flag** (mirrors the proven `is_configured()` / `ROSTER_SOURCE`
   pattern): e.g. `ELIGIBILITY_ENGINE=v1|v2`, default `v1`. `build_output()` branches
   on it. This is what makes cutover instant and reversible.
2. **Load the Power BI export inside `build_output()`** (the new engine needs it);
   reuse `powerbi_completion.find_latest_export` / `load_module_records`.
3. **Translate the new engine's result → production `form_status`** the daily job
   understands (see §4).
4. **Reconcile bucket labels** 1/2/3 ↔ A/B/C (see §5).
5. **Parallel-run window:** keep the shadow report running daily alongside, diff
   until stable (no new surprises for N days).
6. **Flip the flag** to `v2`. Keep `v1` available for rollback.

---

## 4. Status translation (new → production form_status)

The daily `build_plan()` only invites `FORM_REQUIRED`; everything else is skipped.

| New engine result | → production `form_status` | Effect |
|---|---|---|
| ELIGIBLE + `SEND_FORM` | `FORM_REQUIRED` | invite |
| ELIGIBLE + `ALREADY_COMPLETED` | terminal (`ALREADY_COMPLETED`) | no invite |
| COMPLETED_ELECTIVES | terminal | no invite |
| IN_ELECTIVE_BATCH | `EXCLUDED` | no invite |
| NOT_READY | not-ready (no invite) | no invite |
| NEEDS_REVIEW | `NEEDS_REVIEW` | **open decision — see §6** |
| (graduated / policy, unchanged) | `EXCLUDED` | no invite |

Graduated + policy exclusion stays exactly as today (runs before the engine).

---

## 5. Bucket-label reconciliation (must resolve before go-live)

The new engine uses **Bucket 1/2/3**; the **live form, response parser
(`elective_response`), and Batch Master all use A/B/C**. Two open points:

- **Labels — RESOLVED:** keep **A/B/C**; map new Bucket 1→A, 2→B in code. No change
  to the live form, response parser, or Batch Master.
- **DSML bucket count — RESOLVED (intentional).** DSML has **2 live buckets** on
  purpose. Bucket 3 (Scaling/DevOps) and "Forward Deployment Engineering (FDE) Lab"
  (Bucket 2) are **not live yet** and are deliberately excluded — do NOT add them.
  The curriculum doc lists 3, but only 1 and 2 are launched.

---

## 6. Policy decisions — RESOLVED (2026-12-16)

1. **Missing export → FAIL-CLOSED + alert.** No per-module export for a run ⇒ hold
   all invites that run and raise a loud alert. The engine depends on the export; no
   data = no decisions.
2. **NEEDS_REVIEW (not in export) → MANUAL-REVIEW LIST.** Hold them (no invite) and
   surface on a review list for a human. Do not fall back to the old roster flag.
3. **Bucket labels → KEEP A/B/C** (map Bucket 1→A, 2→B). No form/parser/Batch Master
   change. DSML bucket count = 2 live (intentional, §5).
4. **Freshness SLA → REFUSE IF OLDER THAN 3 DAYS.** Export >3 days old is treated the
   same as missing (fail-closed + alert). ≤3 days → use it.

---

## 7. Rollback

- Flip `ELIGIBILITY_ENGINE=v1` → instantly back to the old engine. No data migration,
  no redeploy logic. Same instant-rollback property as the Supabase gate.
- The manual Form Tracking overrides (e.g. the 4 base-module learners marked completed)
  persist regardless of engine, since they're terminal statuses on the sheet.

---

## 8. Go-live checklist

- [x] `ELIGIBILITY_ENGINE` flag added, default `v1`, `build_output()` branches on it
- [x] New engine reads the per-module export inside `build_output()` (3-day SLA)
- [x] Status translation (§4) implemented + unit-tested (`tests/test_build_output_v2.py`)
- [x] Fail-closed on missing/stale export (verified: FORM_REQUIRED=0, all held NEEDS_REVIEW)
- [x] Bucket labels + DSML bucket count resolved (§5) — A/B/C (1→A,2→B), 2 DSML buckets
- [x] Policy decisions signed off (§6) — fail-closed, manual-review, A/B/C, 3-day SLA
- [x] v1 unchanged (default); full suite green (123 passed)
- [~] Parallel-run — SKIPPED by operator decision (v1 logic deemed incorrect; v2 is trusted).
- [x] **v2 is now the DEFAULT engine** (`ELIGIBILITY_ENGINE` default = `v2`). v1 retired.
- [x] Rollback preserved — `ELIGIBILITY_ENGINE=v1` still restores the old engine.
- [ ] (Separate gate) comms HOLD lifted — otherwise nothing sends either way
- [ ] v2 needs a per-module export ≤3 days old each run, else fail-closed (hold all).

---

## Note
This plan makes the eligibility *logic* production-ready. It does **not** send any
email — the comms HOLD (held since 2026-09-18) is a separate switch and gates all
real-world effect.
