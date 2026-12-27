import {
  boolean,
  doublePrecision,
  integer,
  jsonb,
  pgTable,
  serial,
  text,
} from "drizzle-orm/pg-core";

export const channels = pgTable("channels", {
  slug: text("slug").primaryKey(),
  name: text("name").notNull(),
  niche: text("niche").notNull(),
  madeForKids: boolean("made_for_kids").notNull().default(false),
  renderer: text("renderer").notNull(),
  configPath: text("config_path").notNull(),
  updatedAt: text("updated_at").notNull(),
});

export const episodes = pgTable("episodes", {
  id: text("id").primaryKey(),
  channelSlug: text("channel_slug")
    .notNull()
    .references(() => channels.slug),
  episodeSlug: text("episode_slug").notNull(),
  title: text("title").notNull().default(""),
  topic: text("topic").notNull().default(""),
  stage: text("stage").notNull(),
  jobDir: text("job_dir").notNull().default(""),
  artifactsJson: jsonb("artifacts_json").$type<Record<string, unknown>>().notNull().default({}),
  errorMsg: text("error_msg").notNull().default(""),
  youtubeVideoId: text("youtube_video_id").notNull().default(""),
  format: text("format").notNull().default("long"),
  parentEpisodeId: text("parent_episode_id").notNull().default(""),
  publishAt: text("publish_at").notNull().default(""),
  privacyMode: text("privacy_mode").notNull().default("draft"),
  containsSyntheticMedia: boolean("contains_synthetic_media").notNull().default(false),
  createdAt: text("created_at").notNull(),
  updatedAt: text("updated_at").notNull(),
});

export const analyticsSnapshots = pgTable("analytics_snapshots", {
  id: serial("id").primaryKey(),
  localId: integer("local_id").notNull().unique(),
  episodeId: text("episode_id")
    .notNull()
    .references(() => episodes.id),
  windowTag: text("window_tag").notNull(),
  views: integer("views").notNull().default(0),
  avgViewDurS: doublePrecision("avg_view_dur_s").notNull().default(0),
  avgViewPct: doublePrecision("avg_view_pct").notNull().default(0),
  ctrPct: doublePrecision("ctr_pct"),
  subscribersGained: integer("subscribers_gained").notNull().default(0),
  estimatedMinutesWatched: doublePrecision("estimated_minutes_watched").notNull().default(0),
  likes: integer("likes").notNull().default(0),
  commentsCount: integer("comments_count").notNull().default(0),
  retentionJson: jsonb("retention_json").$type<unknown[]>().notNull().default([]),
  rawJson: jsonb("raw_json").$type<Record<string, unknown>>().notNull().default({}),
  collectedAt: text("collected_at").notNull(),
});

export const llmCalls = pgTable("llm_calls", {
  id: serial("id").primaryKey(),
  localId: integer("local_id").notNull().unique(),
  channelSlug: text("channel_slug").notNull().default(""),
  episodeSlug: text("episode_slug").notNull().default(""),
  role: text("role").notNull(),
  provider: text("provider").notNull(),
  model: text("model").notNull(),
  status: text("status").notNull(),
  latencyMs: integer("latency_ms").notNull().default(0),
  promptTokens: integer("prompt_tokens").notNull().default(0),
  completionTokens: integer("completion_tokens").notNull().default(0),
  errorMsg: text("error_msg").notNull().default(""),
  createdAt: text("created_at").notNull(),
});

export const topicQueue = pgTable("topic_queue", {
  id: serial("id").primaryKey(),
  localId: integer("local_id").notNull().unique(),
  channelSlug: text("channel_slug").notNull(),
  slug: text("slug").notNull(),
  topic: text("topic").notNull(),
  hookAngle: text("hook_angle").notNull().default(""),
  score: integer("score").notNull().default(0),
  source: text("source").notNull().default("llm"),
  notes: text("notes").notNull().default(""),
  status: text("status").notNull().default("queued"),
  createdAt: text("created_at").notNull(),
});

export const manifests = pgTable("manifests", {
  id: text("id").primaryKey(), // `${episode_id}:${format}`
  episodeId: text("episode_id")
    .notNull()
    .references(() => episodes.id),
  format: text("format").notNull(),
  styleVersion: text("style_version").notNull().default(""),
  gitCommit: text("git_commit").notNull().default(""),
  hashesJson: jsonb("hashes_json").$type<Record<string, unknown>>().notNull().default({}),
  artifactsJson: jsonb("artifacts_json").$type<Record<string, unknown>>().notNull().default({}),
  mediaProbeJson: jsonb("media_probe_json").$type<Record<string, unknown>>().notNull().default({}),
  generatedAt: text("generated_at").notNull(),
  syncedAt: text("synced_at").notNull(),
});

export const jobCommands = pgTable("job_commands", {
  id: serial("id").primaryKey(),
  channelSlug: text("channel_slug").notNull(),
  episodeSlug: text("episode_slug").notNull().default(""),
  episodeId: text("episode_id").notNull().default(""),
  command: text("command").notNull(), // plan_scenes | produce_smoke | produce_master | approve_upload | prune_cache
  payloadJson: jsonb("payload_json").$type<Record<string, unknown>>().notNull().default({}),
  status: text("status").notNull().default("pending"), // pending | claimed | running | done | failed
  workerId: text("worker_id").notNull().default(""),
  resultMsg: text("result_msg").notNull().default(""),
  createdAt: text("created_at").notNull(),
  updatedAt: text("updated_at").notNull(),
});

export const editorialVerdicts = pgTable("editorial_verdicts", {
  id: serial("id").primaryKey(),
  localId: integer("local_id").notNull().unique(),
  channelSlug: text("channel_slug").notNull(),
  topicSlug: text("topic_slug").notNull().default(""),
  episodeId: text("episode_id").notNull().default(""),
  gate: text("gate").notNull(),
  decision: text("decision").notNull(),
  weightedScore: integer("weighted_score").notNull().default(0),
  containsSyntheticMedia: boolean("contains_synthetic_media").notNull().default(false),
  policyRisk: text("policy_risk").notNull().default("low"),
  reasonsJson: jsonb("reasons_json").$type<unknown[]>().notNull().default([]),
  citationsJson: jsonb("citations_json").$type<unknown[]>().notNull().default([]),
  createdAt: text("created_at").notNull(),
});
