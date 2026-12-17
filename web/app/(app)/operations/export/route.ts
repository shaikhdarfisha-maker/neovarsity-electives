import { getOperationsData } from "@/lib/data/operations";

// The "TO SHIFT" CSV: one row per responder awaiting a manual move. Served as a
// download so operators can work the list outside the app. Read-only.
export const dynamic = "force-dynamic";

const HEADERS = [
  "Email",
  "Program",
  "Chose bucket",
  "Move to batch",
  "Move before",
  "Reason not shifted",
];

function csvCell(value: string): string {
  // Quote if the value contains a comma, quote, or newline; double inner quotes.
  if (/[",\n\r]/.test(value)) return `"${value.replace(/"/g, '""')}"`;
  return value;
}

export async function GET() {
  const { toShift } = await getOperationsData();

  const lines = [HEADERS.join(",")];
  for (const r of toShift) {
    lines.push(
      [
        r.email,
        r.program,
        r.chosenBucket,
        r.resolvedBatch,
        r.moveBefore,
        r.reason,
      ]
        .map((v) => csvCell(v ?? ""))
        .join(","),
    );
  }
  // Leading BOM so Excel opens UTF-8 correctly.
  const body = "﻿" + lines.join("\r\n") + "\r\n";

  return new Response(body, {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition": 'attachment; filename="to-shift.csv"',
      "Cache-Control": "no-store",
    },
  });
}
