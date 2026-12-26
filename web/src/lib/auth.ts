import { timingSafeEqual } from "node:crypto";
import { NextRequest } from "next/server";

function safeMatch(actual: string | null, expected: string | undefined): boolean {
  if (!actual || !expected) return false;
  const a = Buffer.from(actual, "utf8");
  const b = Buffer.from(expected, "utf8");
  if (a.length !== b.length) return false;
  return timingSafeEqual(a, b);
}

function bearerToken(req: NextRequest): string | null {
  const header = req.headers.get("authorization");
  if (!header) return null;
  const m = /^Bearer\s+(.+)$/i.exec(header.trim());
  return m ? m[1].trim() : null;
}

export function isWorkerAuthorized(req: NextRequest): boolean {
  return safeMatch(bearerToken(req), process.env.STUDIO_SYNC_SECRET?.trim());
}

export function isAdminAuthorized(req: NextRequest): boolean {
  return safeMatch(bearerToken(req), process.env.STUDIO_ADMIN_TOKEN?.trim());
}
