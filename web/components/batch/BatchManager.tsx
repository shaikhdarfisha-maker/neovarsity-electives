"use client";

import { useActionState, useMemo, useState } from "react";
import {
  addBatchAction,
  editBatchAction,
  IDLE,
  type ActionState,
} from "@/app/(app)/batches/actions";
import { modulesToLines, type BatchRow } from "@/lib/batch/model";
import type { Issue } from "@/lib/batch/validate";

const PROGRAM_LABELS: Record<string, string> = {
  academy: "Academy",
  dsml: "DSML",
};

function Feedback({ state }: { state: ActionState }) {
  if (state.status === "idle") return null;
  return (
    <div className="mt-2 space-y-1">
      {state.message ? (
        <p
          className={
            state.status === "success"
              ? "text-body font-medium text-success"
              : "text-body font-medium text-warning"
          }
        >
          {state.message}
        </p>
      ) : null}
      {state.errors.map((i, n) => (
        <IssueLine key={`e${n}`} issue={i} tone="error" />
      ))}
      {state.warnings.map((i, n) => (
        <IssueLine key={`w${n}`} issue={i} tone="warning" />
      ))}
    </div>
  );
}

function IssueLine({ issue, tone }: { issue: Issue; tone: "error" | "warning" }) {
  return (
    <p
      className={`whitespace-pre-line rounded-md border px-2.5 py-1.5 text-[12px] ${
        tone === "error"
          ? "border-red-200 bg-red-50 text-red-800"
          : "border-warning/30 bg-warning/5 text-warning"
      }`}
    >
      <span className="font-semibold">{tone === "error" ? "Error" : "Warning"}:</span>{" "}
      {issue.message}
    </p>
  );
}

function EditBatchForm({ batch }: { batch: BatchRow }) {
  const [state, action, pending] = useActionState(editBatchAction, IDLE);
  return (
    <form action={action} className="mt-3 space-y-2 border-t border-border pt-3">
      <input type="hidden" name="id" value={batch.id} />
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <label className="block">
          <span className="label">Status</span>
          <select name="status" defaultValue={batch.status === "inactive" ? "inactive" : "active"} className="input">
            <option value="active">active</option>
            <option value="inactive">inactive</option>
          </select>
        </label>
        <label className="block">
          <span className="label">Notes</span>
          <input name="notes" defaultValue={batch.notes} className="input" />
        </label>
      </div>
      <label className="block">
        <span className="label">Modules (one per line: Module Name | Start Date | End Date)</span>
        <textarea name="modules" defaultValue={modulesToLines(batch.modules)} rows={4} className="input font-mono text-[12px]" />
      </label>
      <button type="submit" disabled={pending} className="btn btn-primary">
        {pending ? "Saving…" : "Save changes"}
      </button>
      <Feedback state={state} />
    </form>
  );
}

function BatchCard({ batch }: { batch: BatchRow }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="card">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 text-left"
      >
        <span className="text-muted">{open ? "▾" : "▸"}</span>
        <span className="flex-1">
          <span className="font-medium text-ink">{batch.batch_name || "(no name)"}</span>
          <span className="ml-2 text-[12px] text-muted">
            {PROGRAM_LABELS[batch.program] ?? batch.program} / {batch.track} / {batch.intake} / bucket {batch.bucket}
          </span>
        </span>
        <span
          className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
            batch.status === "inactive" ? "bg-canvas text-muted" : "bg-success/10 text-success"
          }`}
        >
          {batch.status}
        </span>
      </button>

      {open ? (
        <div className="mt-2">
          <p className="text-[12px] text-muted">Notes: {batch.notes || "—"}</p>
          {batch.modules.length ? (
            <ul className="mt-2 space-y-0.5 text-[12px] text-secondary">
              {batch.modules.map((m, i) => (
                <li key={i}>
                  <span className="text-ink">{m.module_name}</span>
                  {m.start_date || m.end_date ? (
                    <span className="text-muted">
                      {" "}
                      — {m.start_date}
                      {m.end_date ? ` to ${m.end_date}` : ""}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-[12px] text-muted">No modules recorded.</p>
          )}
          <EditBatchForm batch={batch} />
        </div>
      ) : null}
    </div>
  );
}

function AddBatchForm() {
  const [state, action, pending] = useActionState(addBatchAction, IDLE);
  return (
    <form action={action} className="card space-y-2">
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-4">
        <label className="block">
          <span className="label">Program</span>
          <select name="program" defaultValue="academy" className="input">
            <option value="academy">academy</option>
            <option value="dsml">dsml</option>
          </select>
        </label>
        <label className="block">
          <span className="label">Track</span>
          <input name="track" placeholder="e.g. Advanced - Backend" className="input" />
        </label>
        <label className="block">
          <span className="label">Intake</span>
          <input name="intake" placeholder="e.g. Dec26" className="input" />
        </label>
        <label className="block">
          <span className="label">Bucket</span>
          <input name="bucket" placeholder="A" className="input" />
        </label>
      </div>
      <label className="block">
        <span className="label">Batch name (typed, never auto-generated)</span>
        <input name="batch_name" placeholder="e.g. Nv academy Dec26 elective bucket A Backend" className="input" />
      </label>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <label className="block">
          <span className="label">Status</span>
          <select name="status" defaultValue="active" className="input">
            <option value="active">active</option>
            <option value="inactive">inactive</option>
          </select>
        </label>
        <label className="block">
          <span className="label">Notes (optional)</span>
          <input name="notes" className="input" />
        </label>
      </div>
      <label className="block">
        <span className="label">Modules (one per line: Module Name | Start Date | End Date — dates optional)</span>
        <textarea name="modules" rows={4} className="input font-mono text-[12px]" />
      </label>
      <button type="submit" disabled={pending} className="btn btn-primary">
        {pending ? "Validating & saving…" : "Validate & save →"}
      </button>
      <Feedback state={state} />
    </form>
  );
}

export default function BatchManager({
  batches,
  configured,
}: {
  batches: BatchRow[];
  configured: boolean;
}) {
  const programs = useMemo(
    () => [...new Set(batches.map((b) => b.program).filter(Boolean))].sort(),
    [batches],
  );
  const [selected, setSelected] = useState<Set<string>>(() => new Set(programs));
  const filtered = batches.filter((b) => selected.has(b.program));

  function toggle(p: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(p)) next.delete(p);
      else next.add(p);
      return next;
    });
  }

  return (
    <div className="space-y-5">
      {!configured ? (
        <div className="rounded-card border border-warning/40 bg-warning/5 p-4 text-body text-secondary">
          <span className="font-semibold text-warning">Adding/editing needs Supabase set up first.</span>{" "}
          This list is read-only until <code className="rounded bg-canvas px-1 py-0.5 text-[12px]">SUPABASE_URL</code> and the
          service-role key are configured (see <code className="rounded bg-canvas px-1 py-0.5 text-[12px]">supabase/schema.sql</code>).
          It becomes editable automatically once configured.
        </div>
      ) : null}

      {programs.length > 1 ? (
        <div className="flex flex-wrap gap-2">
          {programs.map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => toggle(p)}
              className={`btn ${selected.has(p) ? "btn-primary" : ""}`}
            >
              {PROGRAM_LABELS[p] ?? p}
            </button>
          ))}
        </div>
      ) : null}

      <section>
        <h2 className="section-heading mb-2">{filtered.length} batch(es)</h2>
        {filtered.length ? (
          <div className="space-y-2">
            {filtered.map((b) => (
              <BatchCard key={b.id} batch={b} />
            ))}
          </div>
        ) : (
          <div className="card text-body text-secondary">
            {configured ? "No batches yet — add one below." : "No batches to show."}
          </div>
        )}
      </section>

      {configured ? (
        <section>
          <h2 className="section-heading mb-2">Add a new batch</h2>
          <AddBatchForm />
        </section>
      ) : null}
    </div>
  );
}
