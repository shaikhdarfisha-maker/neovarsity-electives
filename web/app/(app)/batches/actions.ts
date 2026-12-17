"use server";

import { revalidatePath } from "next/cache";
import { createClient } from "@/lib/supabase/server";
import {
  getBatches,
  insertBatch,
  updateBatch,
  replaceBatchModules,
  isConfigured,
} from "@/lib/data/batches";
import { parseModuleLines, type BatchRow } from "@/lib/batch/model";
import { validateRows, newIssues, type BatchInput, type Issue } from "@/lib/batch/validate";

export type ActionState = {
  status: "idle" | "error" | "success";
  errors: Issue[];
  warnings: Issue[];
  message?: string;
};

export const IDLE: ActionState = { status: "idle", errors: [], warnings: [] };

function toInput(b: BatchRow): BatchInput {
  return {
    program: b.program,
    track: b.track,
    intake: b.intake,
    bucket: b.bucket,
    batch_name: b.batch_name,
    status: b.status,
    notes: b.notes,
  };
}

async function currentUserEmail(): Promise<string> {
  try {
    const supabase = await createClient();
    const {
      data: { user },
    } = await supabase.auth.getUser();
    return user?.email ?? "web";
  } catch {
    return "web";
  }
}

export async function addBatchAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  if (!isConfigured()) {
    return { status: "error", errors: [], warnings: [], message: "Supabase is not configured — adding batches is disabled." };
  }

  const program = String(formData.get("program") ?? "").trim();
  const track = String(formData.get("track") ?? "").trim();
  const intake = String(formData.get("intake") ?? "").trim();
  const bucket = String(formData.get("bucket") ?? "").trim();
  const batch_name = String(formData.get("batch_name") ?? "").trim();
  const status = String(formData.get("status") ?? "active").trim() || "active";
  const notes = String(formData.get("notes") ?? "");
  const modulesText = String(formData.get("modules") ?? "");

  if (!batch_name || !track || !intake || !bucket) {
    return {
      status: "error",
      errors: [
        { severity: "ERROR", label: "", message: "Track, Intake, Bucket, and Batch name are all required." },
      ],
      warnings: [],
    };
  }

  const existing = (await getBatches()).map(toInput);
  const proposed: BatchInput = { program, track, intake, bucket, batch_name, status, notes };
  const delta = newIssues(validateRows(existing), validateRows([...existing, proposed]));
  const errors = delta.filter((i) => i.severity === "ERROR");
  const warnings = delta.filter((i) => i.severity === "WARNING");
  if (errors.length) {
    return { status: "error", errors, warnings, message: "Nothing was saved — fix the errors and submit again." };
  }

  try {
    await insertBatch({
      program,
      track,
      intake,
      bucket,
      batch_name,
      status,
      notes,
      created_by: await currentUserEmail(),
      modules: parseModuleLines(modulesText),
    });
  } catch (e) {
    return { status: "error", errors: [], warnings, message: `Save failed: ${(e as Error).message}` };
  }

  revalidatePath("/batches");
  revalidatePath("/overview");
  return { status: "success", errors: [], warnings, message: `Added batch “${batch_name}”.` };
}

export async function editBatchAction(
  _prev: ActionState,
  formData: FormData,
): Promise<ActionState> {
  if (!isConfigured()) {
    return { status: "error", errors: [], warnings: [], message: "Supabase is not configured — editing is disabled." };
  }

  const id = Number(formData.get("id"));
  const status = String(formData.get("status") ?? "active").trim() || "active";
  const notes = String(formData.get("notes") ?? "");
  const modulesText = String(formData.get("modules") ?? "");

  const all = await getBatches();
  const target = all.find((b) => b.id === id);
  if (!target) {
    return { status: "error", errors: [], warnings: [], message: "That batch no longer exists — reload the page." };
  }

  // Edit changes only status/notes/modules; identity fields stay as-is.
  const others = all.filter((b) => b.id !== id).map(toInput);
  const proposed: BatchInput = { ...toInput(target), status, notes };
  const delta = newIssues(validateRows(others), validateRows([...others, proposed]));
  const errors = delta.filter((i) => i.severity === "ERROR");
  const warnings = delta.filter((i) => i.severity === "WARNING");
  if (errors.length) {
    return { status: "error", errors, warnings, message: "Nothing was saved — fix the errors and submit again." };
  }

  try {
    await updateBatch(id, { status, notes });
    await replaceBatchModules(id, parseModuleLines(modulesText));
  } catch (e) {
    return { status: "error", errors: [], warnings, message: `Save failed: ${(e as Error).message}` };
  }

  revalidatePath("/batches");
  revalidatePath("/overview");
  return { status: "success", errors: [], warnings, message: "Saved." };
}
