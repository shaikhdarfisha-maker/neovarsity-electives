"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import type { ValueCount } from "@/lib/data/overview";

/**
 * Overview's Filter control — a pill that opens a checkbox panel per dimension
 * (Program / Track / Curriculum) and shows active selections as removable
 * chips. Inspired by the Filter/Sort pattern in s-onlineprogram/scaler-nps-
 * dashboard (web/filter_sort.js): a pill that grows a second "Clear" half the
 * moment anything is applied, a flyout for the enum lists, and chips outside
 * the menu so what's applied is always visible without opening it.
 *
 * State lives in the URL (?program=&track=&curriculum=), not component state,
 * so the filtered view is shareable and the server component re-fetches
 * filtered data on every change — same pattern as MonthPicker.
 */

const PROGRAM_LABELS: Record<string, string> = { academy: "Academy", dsml: "DSML" };
const TRACK_LABELS: Record<string, string> = { Beg: "Beginner" };
const CURRICULUM_LABELS: Record<string, string> = {
  "2.0": "2.0",
  "3.0": "3.0",
  UNDETERMINED: "Undetermined",
  "": "Unknown",
};
// "" (blank curriculum_version) isn't a valid query-param value, so it's
// encoded as this token in the URL and decoded back to "" server-side.
const BLANK_CURRICULUM_TOKEN = "none";

type Dimension = "program" | "track" | "curriculum";

function toToken(dim: Dimension, value: string): string {
  return dim === "curriculum" && value === "" ? BLANK_CURRICULUM_TOKEN : value;
}

function labelFor(dim: Dimension, value: string): string {
  if (dim === "program") return PROGRAM_LABELS[value] ?? value;
  if (dim === "track") return TRACK_LABELS[value] ?? value;
  return CURRICULUM_LABELS[value] ?? value;
}

const DIM_TITLES: Record<Dimension, string> = {
  program: "Program",
  track: "Track",
  curriculum: "Curriculum",
};

export default function FilterBar({
  options,
  selected,
}: {
  options: { programs: ValueCount[]; tracks: ValueCount[]; curricula: ValueCount[] };
  selected: { programs: string[]; tracks: string[]; curricula: string[] };
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);

  const total =
    selected.programs.length + selected.tracks.length + selected.curricula.length;

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  function navigate(next: { programs: string[]; tracks: string[]; curricula: string[] }) {
    const params = new URLSearchParams();
    if (next.programs.length) params.set("program", next.programs.map((v) => toToken("program", v)).join(","));
    if (next.tracks.length) params.set("track", next.tracks.map((v) => toToken("track", v)).join(","));
    if (next.curricula.length) params.set("curriculum", next.curricula.map((v) => toToken("curriculum", v)).join(","));
    const qs = params.toString();
    router.push(qs ? `/overview?${qs}` : "/overview");
  }

  function toggle(dim: Dimension, value: string) {
    const key = dim === "program" ? "programs" : dim === "track" ? "tracks" : "curricula";
    const current = selected[key];
    const next = current.includes(value)
      ? current.filter((v) => v !== value)
      : [...current, value];
    navigate({ ...selected, [key]: next });
  }

  function clearAll() {
    navigate({ programs: [], tracks: [], curricula: [] });
  }

  const groups: { dim: Dimension; options: ValueCount[] }[] = [
    { dim: "program", options: options.programs },
    { dim: "track", options: options.tracks },
    { dim: "curriculum", options: options.curricula },
  ];

  const chips: { dim: Dimension; value: string }[] = [
    ...selected.programs.map((value) => ({ dim: "program" as const, value })),
    ...selected.tracks.map((value) => ({ dim: "track" as const, value })),
    ...selected.curricula.map((value) => ({ dim: "curriculum" as const, value })),
  ];

  return (
    <div className="space-y-2">
      <div className="relative inline-flex">
        <div className="flex overflow-hidden rounded-md border border-border">
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            className={`flex items-center gap-1.5 px-3 py-2 text-[13px] font-medium ${
              total > 0 ? "bg-accent text-white" : "bg-surface text-ink hover:bg-canvas"
            }`}
          >
            <FilterIcon />
            Filter
            {total > 0 ? (
              <span className="ml-0.5 rounded-full bg-white/25 px-1.5 text-[11px]">{total}</span>
            ) : null}
          </button>
          {total > 0 ? (
            <button
              type="button"
              onClick={clearAll}
              className="border-l border-white/30 bg-accent px-3 py-2 text-[13px] font-medium text-white hover:bg-accent/90"
            >
              ✕ Clear
            </button>
          ) : null}
        </div>

        {open ? (
          <>
            {/* Backdrop: click-outside-to-close, and the standard dismissal
                contract (also closes on Escape, above). */}
            <div className="fixed inset-0 z-20" onClick={() => setOpen(false)} aria-hidden />
            <div
              ref={panelRef}
              className="absolute left-0 top-full z-30 mt-2 w-72 space-y-3 rounded-card border border-border bg-surface p-3 shadow-lg"
            >
              {groups.map(({ dim, options: opts }) => (
                <div key={dim}>
                  <div className="label mb-1">{DIM_TITLES[dim]}</div>
                  {opts.length ? (
                    <div className="space-y-1">
                      {opts.map((o) => {
                        const key = dim === "program" ? "programs" : dim === "track" ? "tracks" : "curricula";
                        const checked = selected[key].includes(o.value);
                        return (
                          <label
                            key={o.value || "(blank)"}
                            className="flex items-center justify-between gap-2 rounded px-1 py-0.5 text-[13px] hover:bg-canvas"
                          >
                            <span className="flex items-center gap-2">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => toggle(dim, o.value)}
                                className="h-3.5 w-3.5"
                              />
                              {labelFor(dim, o.value)}
                            </span>
                            <span className="text-[11px] text-muted">{o.count.toLocaleString()}</span>
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="text-[12px] text-muted">No data yet.</p>
                  )}
                </div>
              ))}
            </div>
          </>
        ) : null}
      </div>

      {chips.length ? (
        <div className="flex flex-wrap items-center gap-1.5">
          {chips.map(({ dim, value }) => (
            <button
              key={`${dim}:${value}`}
              type="button"
              onClick={() => toggle(dim, value)}
              className="flex items-center gap-1 rounded-full border border-border bg-canvas px-2.5 py-1 text-[12px] text-secondary hover:border-accent/40"
            >
              <span className="text-muted">{DIM_TITLES[dim]}:</span> {labelFor(dim, value)}
              <span aria-hidden>✕</span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function FilterIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="13"
      height="13"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <line x1="3" y1="6" x2="21" y2="6" />
      <line x1="7" y1="12" x2="17" y2="12" />
      <line x1="10" y1="18" x2="14" y2="18" />
    </svg>
  );
}
