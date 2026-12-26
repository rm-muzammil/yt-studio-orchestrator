"use server";

import { revalidatePath } from "next/cache";
import { z } from "zod";
import { getDb, hasDatabaseUrl } from "@/db";
import { jobCommands } from "@/db/schema";

const EnqueueSchema = z.object({
  channelSlug: z.string().min(1),
  episodeSlug: z.string().min(1),
  episodeId: z.string().min(1),
  command: z.enum(["plan_scenes", "produce_smoke", "produce_master"]),
});

export type EnqueueResult = { ok: true; id: number } | { ok: false; error: string };

export async function enqueueEpisodeCommand(input: z.infer<typeof EnqueueSchema>): Promise<EnqueueResult> {
  if (!hasDatabaseUrl()) {
    return { ok: false, error: "DATABASE_URL is not configured." };
  }

  const parsed = EnqueueSchema.safeParse(input);
  if (!parsed.success) {
    return { ok: false, error: "Invalid command payload." };
  }

  const { channelSlug, episodeSlug, episodeId, command } = parsed.data;
  const now = new Date().toISOString();
  const db = getDb();

  const [row] = await db
    .insert(jobCommands)
    .values({
      channelSlug,
      episodeSlug,
      episodeId,
      command,
      payloadJson: {},
      status: "pending",
      workerId: "",
      resultMsg: "",
      createdAt: now,
      updatedAt: now,
    })
    .returning({ id: jobCommands.id });

  revalidatePath("/");
  return { ok: true, id: row.id };
}
