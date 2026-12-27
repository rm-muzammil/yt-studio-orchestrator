import { z } from "zod";

const jsonRecord = z.record(z.string(), z.unknown());

export const syncPayloadSchema = z.object({
  channels: z
    .array(
      z.object({
        slug: z.string().min(1),
        name: z.string().min(1),
        niche: z.string().default(""),
        made_for_kids: z.boolean().default(false),
        renderer: z.string().default(""),
        config_path: z.string().default(""),
        updated_at: z.string().min(1),
      }),
    )
    .default([]),
  episodes: z
    .array(
      z.object({
        id: z.string().min(1),
        channel_slug: z.string().min(1),
        episode_slug: z.string().min(1),
        title: z.string().default(""),
        topic: z.string().default(""),
        stage: z.string().min(1),
        job_dir: z.string().default(""),
        artifacts_json: jsonRecord.default({}),
        error_msg: z.string().default(""),
        youtube_video_id: z.string().default(""),
        format: z.enum(["long", "short"]).default("long"),
        parent_episode_id: z.string().default(""),
        publish_at: z.string().default(""),
        privacy_mode: z.string().default("draft"),
        contains_synthetic_media: z.boolean().default(false),
        created_at: z.string().min(1),
        updated_at: z.string().min(1),
      }),
    )
    .default([]),
  analytics_snapshots: z
    .array(
      z.object({
        local_id: z.number().int().positive(),
        episode_id: z.string().min(1),
        window_tag: z.string().min(1),
        views: z.number().int().default(0),
        avg_view_dur_s: z.number().default(0),
        avg_view_pct: z.number().default(0),
        ctr_pct: z.number().nullable().optional(),
        subscribers_gained: z.number().int().default(0),
        estimated_minutes_watched: z.number().default(0),
        likes: z.number().int().default(0),
        comments_count: z.number().int().default(0),
        retention_json: z.array(z.unknown()).default([]),
        raw_json: jsonRecord.default({}),
        collected_at: z.string().min(1),
      }),
    )
    .default([]),
  llm_calls: z
    .array(
      z.object({
        local_id: z.number().int().positive(),
        channel_slug: z.string().default(""),
        episode_slug: z.string().default(""),
        role: z.string().min(1),
        provider: z.string().min(1),
        model: z.string().min(1),
        status: z.string().min(1),
        latency_ms: z.number().int().default(0),
        prompt_tokens: z.number().int().default(0),
        completion_tokens: z.number().int().default(0),
        error_msg: z.string().default(""),
        created_at: z.string().min(1),
      }),
    )
    .default([]),
  topic_queue: z
    .array(
      z.object({
        local_id: z.number().int().positive(),
        channel_slug: z.string().min(1),
        slug: z.string().min(1),
        topic: z.string().min(1),
        hook_angle: z.string().default(""),
        score: z.number().int().default(0),
        source: z.string().default("llm"),
        notes: z.string().default(""),
        status: z.string().default("queued"),
        created_at: z.string().min(1),
      }),
    )
    .default([]),
  manifests: z
    .array(
      z.object({
        id: z.string().min(1),
        episode_id: z.string().min(1),
        format: z.enum(["long", "short"]),
        style_version: z.string().default(""),
        git_commit: z.string().default(""),
        hashes_json: jsonRecord.default({}),
        artifacts_json: jsonRecord.default({}),
        media_probe_json: jsonRecord.default({}),
        generated_at: z.string().min(1),
      }),
    )
    .default([]),
  editorial_verdicts: z
    .array(
      z.object({
        local_id: z.number().int().positive(),
        channel_slug: z.string().min(1),
        topic_slug: z.string().default(""),
        episode_id: z.string().default(""),
        gate: z.string().min(1),
        decision: z.string().min(1),
        weighted_score: z.number().int().default(0),
        contains_synthetic_media: z.boolean().default(false),
        policy_risk: z.string().default("low"),
        reasons_json: z.array(z.unknown()).default([]),
        citations_json: z.array(z.unknown()).default([]),
        created_at: z.string().min(1),
      }),
    )
    .default([]),
});

export const createCommandSchema = z.object({
  channel_slug: z.string().min(1),
  episode_slug: z.string().default(""),
  episode_id: z.string().default(""),
  command: z.enum([
    "plan_scenes",
    "produce_smoke",
    "produce_master",
    "approve_upload",
    "prune_cache",
  ]),
  payload_json: jsonRecord.default({}),
});

export const updateCommandSchema = z.object({
  status: z.enum(["claimed", "running", "done", "failed"]),
  worker_id: z.string().default(""),
  result_msg: z.string().default(""),
});
