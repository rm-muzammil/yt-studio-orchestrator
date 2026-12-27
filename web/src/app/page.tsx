import { desc, eq } from "drizzle-orm";
import { CommandButtons } from "@/components/command-buttons";
import { getDb, hasDatabaseUrl } from "@/db";
import {
  analyticsSnapshots,
  channels,
  editorialVerdicts,
  episodes,
  jobCommands,
  llmCalls,
  manifests,
  topicQueue,
} from "@/db/schema";

export const dynamic = "force-dynamic";

function stageBadge(stage: string): string {
  if (stage === "uploaded") return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
  if (stage === "voiced") return "bg-cyan-500/15 text-cyan-300 border-cyan-500/30";
  if (stage === "failed") return "bg-rose-500/15 text-rose-300 border-rose-500/30";
  return "bg-amber-500/15 text-amber-300 border-amber-500/30";
}

function verdictBadge(decision: string): string {
  if (decision === "PASS") return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
  if (decision === "SKIP") return "bg-rose-500/15 text-rose-300 border-rose-500/30";
  return "bg-amber-500/15 text-amber-300 border-amber-500/30";
}

function releaseBadge(mode: string): string {
  if (mode === "scheduled") return "bg-cyan-500/15 text-cyan-300 border-cyan-500/30";
  if (mode === "public") return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
  return "bg-slate-800 text-slate-300 border-slate-700";
}

function fmtDuration(probe: Record<string, unknown>): string {
  const fmt = probe.format as Record<string, unknown> | undefined;
  const raw = fmt?.duration;
  const n = typeof raw === "string" || typeof raw === "number" ? Number(raw) : NaN;
  return Number.isFinite(n) ? `${n.toFixed(1)}s` : "—";
}

export default async function DashboardPage() {
  if (!hasDatabaseUrl()) {
    return (
      <main className="mx-auto max-w-4xl px-6 py-16">
        <div className="rounded-xl border border-slate-700 bg-slate-900/70 p-8">
          <p className="text-xs font-semibold uppercase tracking-widest text-cyan-400">
            Phase B Control Plane
          </p>
          <h1 className="mt-2 text-2xl font-bold text-white">DATABASE_URL Not Configured</h1>
          <p className="mt-3 text-sm text-slate-300">
            Provision a Neon PostgreSQL database, add <code>DATABASE_URL</code>,{" "}
            <code>STUDIO_SYNC_SECRET</code>, and <code>STUDIO_ADMIN_TOKEN</code> to{" "}
            <code>web/.env.local</code>, push the schema with <code>pnpm db:push</code>, and run{" "}
            <code>scripts/sync_control_plane.py push</code> from WSL2.
          </p>
        </div>
      </main>
    );
  }

  const db = getDb();
  const [chRows, epRows, mfRows, topicRows, callRows, cmdRows, snapRows, verdictRows] =
    await Promise.all([
      db.select().from(channels),
      db.select().from(episodes).orderBy(desc(episodes.updatedAt)),
      db.select().from(manifests),
      db
        .select()
        .from(topicQueue)
        .where(eq(topicQueue.status, "queued"))
        .orderBy(desc(topicQueue.score))
        .limit(12),
      db.select().from(llmCalls).orderBy(desc(llmCalls.localId)).limit(50),
      db.select().from(jobCommands).orderBy(desc(jobCommands.id)).limit(15),
      db.select().from(analyticsSnapshots).orderBy(desc(analyticsSnapshots.localId)).limit(100),
      db.select().from(editorialVerdicts).orderBy(desc(editorialVerdicts.localId)).limit(50),
    ]);

  const manifestByEp = new Map(mfRows.map((m) => [m.episodeId, m]));
  const latestSnapByEp = new Map<string, (typeof snapRows)[number]>();
  for (const s of snapRows) {
    if (!latestSnapByEp.has(s.episodeId)) latestSnapByEp.set(s.episodeId, s);
  }
  const verdictByEp = new Map<string, (typeof verdictRows)[number]>();
  const verdictByTopic = new Map<string, (typeof verdictRows)[number]>();
  for (const v of verdictRows) {
    if (v.episodeId && !verdictByEp.has(v.episodeId)) verdictByEp.set(v.episodeId, v);
    if (v.topicSlug && !verdictByTopic.has(v.topicSlug)) verdictByTopic.set(v.topicSlug, v);
  }
  const scheduledCount = epRows.filter((e) => e.privacyMode === "scheduled" && e.publishAt).length;
  const cutoff24h = Date.now() - 24 * 60 * 60 * 1000;
  const errorCalls = callRows.filter((c) => c.status !== "ok");
  const recentErrors24h = errorCalls.filter((c) => {
    const ts = Date.parse(c.createdAt);
    return Number.isFinite(ts) && ts >= cutoff24h;
  }).length;

  return (
    <main className="mx-auto max-w-6xl space-y-8 px-6 py-10">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-slate-800 pb-5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-cyan-400">
            yt-studio-orchestrator · v2.0-dual-profile
          </p>
          <h1 className="mt-1 text-2xl font-bold text-white">Studio Control Plane</h1>
        </div>
        <div className="flex flex-wrap gap-3 text-xs text-slate-300">
          <span className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5">
            Channels: <strong className="text-white">{chRows.length}</strong>
          </span>
          <span className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5">
            Episodes: <strong className="text-white">{epRows.length}</strong>
          </span>
          <span className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5">
            Manifests: <strong className="text-white">{mfRows.length}</strong>
          </span>
          <span className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5">
            Scheduled: <strong className="text-cyan-300">{scheduledCount}</strong>
          </span>
          <span className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5">
            Verdicts: <strong className="text-white">{verdictRows.length}</strong>
          </span>
          <span className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5">
            LLM Errors (24h):{" "}
            <strong className={recentErrors24h ? "text-rose-300" : "text-emerald-300"}>
              {recentErrors24h}
            </strong>
            <span className="ml-1.5 text-slate-400">
              ({errorCalls.length} in last {callRows.length})
            </span>
          </span>
        </div>
      </header>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
          Episodes & Manifest Lineage
        </h2>
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/60">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
              <tr>
                <th className="px-4 py-3">Episode</th>
                <th className="px-4 py-3">Format</th>
                <th className="px-4 py-3">Stage</th>
                <th className="px-4 py-3">Release</th>
                <th className="px-4 py-3">Gate</th>
                <th className="px-4 py-3">Commit</th>
                <th className="px-4 py-3">Duration</th>
                <th className="px-4 py-3">YouTube</th>
                <th className="px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {epRows.map((ep) => {
                const mf = manifestByEp.get(ep.id);
                const gv = verdictByEp.get(ep.id);
                const snap = latestSnapByEp.get(ep.id);
                return (
                  <tr key={ep.id} className="hover:bg-slate-800/30">
                    <td className="px-4 py-3">
                      <div className="font-medium text-white">{ep.title || ep.episodeSlug}</div>
                      <div className="font-mono text-xs text-slate-400">{ep.episodeSlug}</div>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs uppercase text-slate-300">{ep.format}</td>
                    <td className="px-4 py-3">
                      <span className={`inline-block rounded-full border px-2.5 py-0.5 text-xs font-medium ${stageBadge(ep.stage)}`}>
                        {ep.stage}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className={`inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${releaseBadge(ep.privacyMode)}`}>
                          {ep.privacyMode}
                        </span>
                        {ep.containsSyntheticMedia && (
                          <span className="inline-block rounded border border-fuchsia-500/30 bg-fuchsia-500/15 px-1.5 py-0.5 font-mono text-[10px] text-fuchsia-300">
                            AI
                          </span>
                        )}
                      </div>
                      {ep.publishAt && (
                        <div className="mt-1 font-mono text-[10px] text-slate-400">
                          {ep.publishAt.replace("T", " ").slice(0, 16)}Z
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      {gv ? (
                        <span className={`inline-block rounded border px-2 py-0.5 font-mono text-xs ${verdictBadge(gv.decision)}`}>
                          {gv.decision} {gv.weightedScore}
                        </span>
                      ) : (
                        <span className="text-xs text-slate-500">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-300">
                      {mf?.gitCommit ? mf.gitCommit.slice(0, 7) : "—"}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-300">
                      {mf ? fmtDuration(mf.mediaProbeJson) : "—"}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-cyan-300">
                      <div>{ep.youtubeVideoId || "—"}</div>
                      {snap && (
                        <div className="mt-0.5 text-[10px] text-slate-400">
                          {snap.views}v / +{snap.subscribersGained}s
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <CommandButtons
                        channelSlug={ep.channelSlug}
                        episodeSlug={ep.episodeSlug}
                        episodeId={ep.id}
                      />
                    </td>
                  </tr>
                );
              })}
              {epRows.length === 0 && (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-slate-400">
                    No episodes synced yet. Run <code>scripts/sync_control_plane.py push</code>.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid gap-6 md:grid-cols-2">
        <section className="space-y-3">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
            Top Topic Queue · Queued
          </h2>
          <div className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-slate-900/60">
            {topicRows.map((t) => {
              const tv = verdictByTopic.get(t.slug);
              return (
                <div key={t.localId} className="flex items-start justify-between gap-3 px-4 py-3">
                  <div>
                    <div className="text-sm font-medium text-white">{t.slug}</div>
                    <div className="mt-0.5 text-xs text-slate-400">{t.topic}</div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {tv && (
                      <span className={`rounded-md border px-2 py-0.5 font-mono text-[10px] ${verdictBadge(tv.decision)}`}>
                        {tv.decision} {tv.weightedScore}
                      </span>
                    )}
                    <span className="rounded-md border border-amber-500/30 bg-amber-500/15 px-2 py-0.5 font-mono text-xs text-amber-300">
                      {t.score}
                    </span>
                  </div>
                </div>
              );
            })}
            {topicRows.length === 0 && (
              <p className="px-4 py-6 text-center text-xs text-slate-400">No queued topics.</p>
            )}
          </div>
        </section>

        <section className="space-y-3">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
            Recent Worker Commands
          </h2>
          <div className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-slate-900/60">
            {cmdRows.map((c) => (
              <div key={c.id} className="flex items-center justify-between gap-3 px-4 py-3">
                <div>
                  <div className="font-mono text-xs text-cyan-300">{c.command}</div>
                  <div className="text-xs text-slate-400">
                    {c.episodeSlug || c.channelSlug} {c.resultMsg ? `· ${c.resultMsg}` : ""}
                  </div>
                </div>
                <span className="rounded-md border border-slate-700 bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-200">
                  {c.status}
                </span>
              </div>
            ))}
            {cmdRows.length === 0 && (
              <p className="px-4 py-6 text-center text-xs text-slate-400">No commands queued.</p>
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
