import { NextResponse } from "next/server";
import { hasDatabaseUrl } from "@/db";

export const dynamic = "force-dynamic";

export async function GET() {
  return NextResponse.json({
    ok: true,
    service: "yt-studio-web",
    db_configured: hasDatabaseUrl(),
    sync_secret_configured: Boolean(process.env.STUDIO_SYNC_SECRET?.trim()),
    timestamp: new Date().toISOString(),
  });
}
