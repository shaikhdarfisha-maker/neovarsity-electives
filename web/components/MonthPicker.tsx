"use client";

import { useRouter } from "next/navigation";
import { monthLabel } from "@/lib/monthly/format";

export default function MonthPicker({
  months,
  selected,
}: {
  months: string[];
  selected: string;
}) {
  const router = useRouter();
  return (
    <label className="block">
      <span className="label">Month</span>
      <select
        value={selected}
        onChange={(e) => router.push(`/monthly?month=${e.target.value}`)}
        className="input w-full sm:w-64"
      >
        {months.map((m) => (
          <option key={m} value={m}>
            {monthLabel(m)}
          </option>
        ))}
      </select>
    </label>
  );
}
