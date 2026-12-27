import { NextRequest, NextResponse } from "next/server";
import { getDb, hasDatabaseUrl } from "@/db";
import {
  analyticsSnapshots,
  channels,
  editorialVerdicts,
  episodes,
  llmCalls,
  manifests,
  topicQueue,
} from "@/db/schema";
import { isWorkerAuthorized } from "@/lib/auth";
import { syncPayloadSchema } from "@/lib/validation";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest) {
  if (!isWorkerAuthorized(req)) {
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

  const parsed = syncPayloadSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json(
      { error: "validation failed", issues: parsed.error.issues },
      { status: 400 },
    );
  }

  const db = getDb();
  const data = parsed.data;
  const nowIso = new Date().toISOString();

  for (const ch of data.channels) {
    await db
      .insert(channels)
      .values({
        slug: ch.slug,
        name: ch.name,
        niche: ch.niche,
        madeForKids: ch.made_for_kids,
        renderer: ch.renderer,
        configPath: ch.config_path,
        updatedAt: ch.updated_at,
      })
      .onConflictDoUpdate({
        target: channels.slug,
        set: {
          name: ch.name,
          niche: ch.niche,
          madeForKids: ch.made_for_kids,
          renderer: ch.renderer,
          configPath: ch.config_path,
          updatedAt: ch.updated_at,
        },
      });
  }

  for (const ep of data.episodes) {
    await db
      .insert(episodes)
      .values({
        id: ep.id,
        channelSlug: ep.channel_slug,
        episodeSlug: ep.episode_slug,
        title: ep.title,
        topic: ep.topic,
        stage: ep.stage,
        jobDir: ep.job_dir,
        artifactsJson: ep.artifacts_json,
        errorMsg: ep.error_msg,
        youtubeVideoId: ep.youtube_video_id,
        format: ep.format,
        parentEpisodeId: ep.parent_episode_id,
        publishAt: ep.publish_at,
        privacyMode: ep.privacy_mode,
        containsSyntheticMedia: ep.contains_synthetic_media,
        createdAt: ep.created_at,
        updatedAt: ep.updated_at,
      })
      .onConflictDoUpdate({
        target: episodes.id,
        set: {
          title: ep.title,
          topic: ep.topic,
          stage: ep.stage,
          jobDir: ep.job_dir,
          artifactsJson: ep.artifacts_json,
          errorMsg: ep.error_msg,
          youtubeVideoId: ep.youtube_video_id,
          format: ep.format,
          parentEpisodeId: ep.parent_episode_id,
          publishAt: ep.publish_at,
          privacyMode: ep.privacy_mode,
          containsSyntheticMedia: ep.contains_synthetic_media,
          updatedAt: ep.updated_at,
        },
      });
  }

  for (const snap of data.analytics_snapshots) {
    await db
      .insert(analyticsSnapshots)
      .values({
        localId: snap.local_id,
        episodeId: snap.episode_id,
        windowTag: snap.window_tag,
        views: snap.views,
        avgViewDurS: snap.avg_view_dur_s,
        avgViewPct: snap.avg_view_pct,
        ctrPct: snap.ctr_pct ?? null,
        subscribersGained: snap.subscribers_gained,
        estimatedMinutesWatched: snap.estimated_minutes_watched,
        likes: snap.likes,
        commentsCount: snap.comments_count,
        retentionJson: snap.retention_json,
        rawJson: snap.raw_json,
        collectedAt: snap.collected_at,
      })
      .onConflictDoUpdate({
        target: analyticsSnapshots.localId,
        set: {
          views: snap.views,
          avgViewDurS: snap.avg_view_dur_s,
          avgViewPct: snap.avg_view_pct,
          ctrPct: snap.ctr_pct ?? null,
          subscribersGained: snap.subscribers_gained,
          estimatedMinutesWatched: snap.estimated_minutes_watched,
          likes: snap.likes,
          commentsCount: snap.comments_count,
          retentionJson: snap.retention_json,
          rawJson: snap.raw_json,
        },
      });
  }

  for (const call of data.llm_calls) {
    await db
      .insert(llmCalls)
      .values({
        localId: call.local_id,
        channelSlug: call.channel_slug,
        episodeSlug: call.episode_slug,
        role: call.role,
        provider: call.provider,
        model: call.model,
        status: call.status,
        latencyMs: call.latency_ms,
        promptTokens: call.prompt_tokens,
        completionTokens: call.completion_tokens,
        errorMsg: call.error_msg,
        createdAt: call.created_at,
      })
      .onConflictDoNothing({ target: llmCalls.localId });
  }

  for (const t of data.topic_queue) {
    await db
      .insert(topicQueue)
      .values({
        localId: t.local_id,
        channelSlug: t.channel_slug,
        slug: t.slug,
        topic: t.topic,
        hookAngle: t.hook_angle,
        score: t.score,
        source: t.source,
        notes: t.notes,
        status: t.status,
        createdAt: t.created_at,
      })
      .onConflictDoUpdate({
        target: topicQueue.localId,
        set: {
          topic: t.topic,
          hookAngle: t.hook_angle,
          score: t.score,
          notes: t.notes,
          status: t.status,
        },
      });
  }

  for (const m of data.manifests) {
    await db
      .insert(manifests)
      .values({
        id: m.id,
        episodeId: m.episode_id,
        format: m.format,
        styleVersion: m.style_version,
        gitCommit: m.git_commit,
        hashesJson: m.hashes_json,
        artifactsJson: m.artifacts_json,
        mediaProbeJson: m.media_probe_json,
        generatedAt: m.generated_at,
        syncedAt: nowIso,
      })
      .onConflictDoUpdate({
        target: manifests.id,
        set: {
          styleVersion: m.style_version,
          gitCommit: m.git_commit,
          hashesJson: m.hashes_json,
          artifactsJson: m.artifacts_json,
          mediaProbeJson: m.media_probe_json,
          generatedAt: m.generated_at,
          syncedAt: nowIso,
        },
      });
  }

  for (const v of data.editorial_verdicts) {
    await db
      .insert(editorialVerdicts)
      .values({
        localId: v.local_id,
        channelSlug: v.channel_slug,
        topicSlug: v.topic_slug,
        episodeId: v.episode_id,
        gate: v.gate,
        decision: v.decision,
        weightedScore: v.weighted_score,
        containsSyntheticMedia: v.contains_synthetic_media,
        policyRisk: v.policy_risk,
        reasonsJson: v.reasons_json,
        citationsJson: v.citations_json,
        createdAt: v.created_at,
      })
      .onConflictDoUpdate({
        target: editorialVerdicts.localId,
        set: {
          decision: v.decision,
          weightedScore: v.weighted_score,
          containsSyntheticMedia: v.contains_synthetic_media,
          policyRisk: v.policy_risk,
          reasonsJson: v.reasons_json,
          citationsJson: v.citations_json,
        },
      });
  }

  return NextResponse.json({
    ok: true,
    synced: {
      channels: data.channels.length,
      episodes: data.episodes.length,
      analytics_snapshots: data.analytics_snapshots.length,
      llm_calls: data.llm_calls.length,
      topic_queue: data.topic_queue.length,
      manifests: data.manifests.length,
      editorial_verdicts: data.editorial_verdicts.length,
    },
    synced_at: nowIso,
  });
}
