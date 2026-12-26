import { asc, eq } from "drizzle-orm";
import { NextRequest, NextResponse } from "next/server";
import { getDb, hasDatabaseUrl } from "@/db";
import { jobCommands } from "@/db/schema";
import { isAdminAuthorized, isWorkerAuthorized } from "@/lib/auth";
import { createCommandSchema } from "@/lib/validation";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest) {
  if (!isWorkerAuthorized(req) && !isAdminAuthorized(req)) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }
  if (!hasDatabaseUrl()) {
    return NextResponse.json({ error: "DATABASE_URL not configured" }, { status: 503 });
  }
  const status = req.nextUrl.searchParams.get("status") ?? "pending";
  const db = getDb();
  const rows = await db
    .select()
    .from(jobCommands)
    .where(eq(jobCommands.status, status))
    .orderBy(asc(jobCommands.id))
    .limit(50);

  return NextResponse.json({ ok: true, commands: rows });
}

export async function POST(req: NextRequest) {
  if (!isAdminAuthorized(req)) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }
  if (!hasDatabaseUrl()) {
    return NextResponse.json({ error: "DATABASE_URL not configured" }, { status: 503 });
  }
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "invalid JSON body" }, { status: 400 });
  }
  const parsed = createCommandSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json(
      { error: "validation failed", issues: parsed.error.issues },
      { status: 400 },
    );
  }
  const nowIso = new Date().toISOString();
  const d = parsed.data;
  const db = getDb();
  const [inserted] = await db
    .insert(jobCommands)
    .values({
      channelSlug: d.channel_slug,
      episodeSlug: d.episode_slug,
      episodeId: d.episode_id,
      command: d.command,
      payloadJson: d.payload_json,
      status: "pending",
      createdAt: nowIso,
      updatedAt: nowIso,
    })
    .returning();

  return NextResponse.json({ ok: true, command: inserted }, { status: 201 });
}
