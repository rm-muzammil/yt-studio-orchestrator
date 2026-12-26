import { eq } from "drizzle-orm";
import { NextRequest, NextResponse } from "next/server";
import { getDb, hasDatabaseUrl } from "@/db";
import { jobCommands } from "@/db/schema";
import { isWorkerAuthorized } from "@/lib/auth";
import { updateCommandSchema } from "@/lib/validation";

export const dynamic = "force-dynamic";

export async function PATCH(
  req: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  if (!isWorkerAuthorized(req)) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }
  if (!hasDatabaseUrl()) {
    return NextResponse.json({ error: "DATABASE_URL not configured" }, { status: 503 });
  }
  const { id } = await context.params;
  const numId = Number.parseInt(id, 10);
  if (!Number.isInteger(numId) || numId <= 0) {
    return NextResponse.json({ error: "invalid command id" }, { status: 400 });
  }
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "invalid JSON body" }, { status: 400 });
  }
  const parsed = updateCommandSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json(
      { error: "validation failed", issues: parsed.error.issues },
      { status: 400 },
    );
  }
  const db = getDb();
  const [updated] = await db
    .update(jobCommands)
    .set({
      status: parsed.data.status,
      workerId: parsed.data.worker_id,
      resultMsg: parsed.data.result_msg,
      updatedAt: new Date().toISOString(),
    })
    .where(eq(jobCommands.id, numId))
    .returning();

  if (!updated) {
    return NextResponse.json({ error: "command not found" }, { status: 404 });
  }
  return NextResponse.json({ ok: true, command: updated });
}
