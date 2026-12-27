import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.config import get_db_path

STAGES = (
    "idea",
    "scripted",
    "voiced",
    "rendered",
    "mastered",
    "packaged",
    "uploaded",
    "analyzed",
    "failed",
)

FORMATS = ("long", "short")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def _migrate_episodes(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(episodes)").fetchall()}
    if "format" not in cols:
        conn.execute("ALTER TABLE episodes ADD COLUMN format TEXT NOT NULL DEFAULT 'long'")
    if "parent_episode_id" not in cols:
        conn.execute("ALTER TABLE episodes ADD COLUMN parent_episode_id TEXT NOT NULL DEFAULT ''")


def init_db(db_path: Path | None = None) -> Path:
    path = db_path or get_db_path()
    with connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS channels (
                slug TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                niche TEXT NOT NULL,
                made_for_kids INTEGER NOT NULL DEFAULT 0,
                renderer TEXT NOT NULL,
                config_path TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS episodes (
                id TEXT PRIMARY KEY,
                channel_slug TEXT NOT NULL REFERENCES channels(slug),
                episode_slug TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                topic TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL,
                format TEXT NOT NULL DEFAULT 'long',
                parent_episode_id TEXT NOT NULL DEFAULT '',
                job_dir TEXT NOT NULL DEFAULT '',
                artifacts_json TEXT NOT NULL DEFAULT '{}',
                error_msg TEXT NOT NULL DEFAULT '',
                youtube_video_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS llm_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_slug TEXT NOT NULL DEFAULT '',
                episode_slug TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                status TEXT NOT NULL,
                latency_ms INTEGER NOT NULL DEFAULT 0,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                error_msg TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS analytics_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                episode_id TEXT NOT NULL REFERENCES episodes(id),
                window_tag TEXT NOT NULL,
                views INTEGER NOT NULL DEFAULT 0,
                avg_view_dur_s REAL NOT NULL DEFAULT 0.0,
                avg_view_pct REAL NOT NULL DEFAULT 0.0,
                ctr_pct REAL,
                retention_json TEXT NOT NULL DEFAULT '[]',
                raw_json TEXT NOT NULL DEFAULT '{}',
                collected_at TEXT NOT NULL
            );
            """
        )
        _migrate_episodes(conn)
        _migrate_c1_schema(conn)
    return path


def upsert_channel(cfg: dict[str, Any], db_path: Path | None = None) -> None:
    ts = _now_iso()
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO channels (slug, name, niche, made_for_kids, renderer, config_path, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                name=excluded.name,
                niche=excluded.niche,
                made_for_kids=excluded.made_for_kids,
                renderer=excluded.renderer,
                config_path=excluded.config_path,
                updated_at=excluded.updated_at
            """,
            (
                cfg["slug"],
                cfg["name"],
                cfg.get("niche", "general"),
                1 if cfg.get("made_for_kids") else 0,
                cfg.get("renderer", "manim_explainer"),
                cfg.get("_config_path", ""),
                ts,
            ),
        )


def upsert_episode(
    channel_slug: str,
    episode_slug: str,
    *,
    title: str = "",
    topic: str = "",
    stage: str = "idea",
    job_dir: str = "",
    artifacts: dict[str, Any] | None = None,
    error_msg: str = "",
    youtube_video_id: str = "",
    fmt: str = "",
    parent_episode_id: str = "",
    publish_at: str = "",
    privacy_mode: str = "",
    contains_synthetic_media: bool | None = None,
    db_path: Path | None = None,
) -> str:
    if stage not in STAGES:
        raise ValueError(f"Invalid stage '{stage}'. Expected one of {STAGES}")
    if fmt and fmt not in FORMATS:
        raise ValueError(f"Invalid format '{fmt}'. Expected one of {FORMATS}")
    ep_id = f"{channel_slug}:{episode_slug}"
    ts = _now_iso()
    with connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT title, topic, job_dir, artifacts_json, youtube_video_id, format, parent_episode_id,
                   publish_at, privacy_mode, contains_synthetic_media
            FROM episodes WHERE id = ?
            """,
            (ep_id,),
        ).fetchone()
        if row:
            merged_art = json.loads(row["artifacts_json"] or "{}")
            if artifacts:
                merged_art.update(artifacts)
            final_fmt = fmt or row["format"] or "long"
            final_parent = parent_episode_id or row["parent_episode_id"] or ""
            final_publish_at = publish_at or str(row["publish_at"] or "")
            final_privacy_mode = privacy_mode or str(row["privacy_mode"] or "draft")
            final_synth = (
                (1 if contains_synthetic_media else 0)
                if contains_synthetic_media is not None
                else int(row["contains_synthetic_media"] or 0)
            )
            conn.execute(
                """
                UPDATE episodes SET
                    title=?, topic=?, stage=?, format=?, parent_episode_id=?,
                    publish_at=?, privacy_mode=?, contains_synthetic_media=?,
                    job_dir=?, artifacts_json=?, error_msg=?, youtube_video_id=?, updated_at=?
                WHERE id=?
                """,
                (
                    title or row["title"],
                    topic or row["topic"],
                    stage,
                    final_fmt,
                    final_parent,
                    final_publish_at,
                    final_privacy_mode,
                    final_synth,
                    job_dir or row["job_dir"],
                    json.dumps(merged_art),
                    error_msg,
                    youtube_video_id or row["youtube_video_id"],
                    ts,
                    ep_id,
                ),
            )
        else:
            final_fmt = fmt or "long"
            conn.execute(
                """
                INSERT INTO episodes
                    (id, channel_slug, episode_slug, title, topic, stage, format, parent_episode_id,
                     publish_at, privacy_mode, contains_synthetic_media,
                     job_dir, artifacts_json, error_msg, youtube_video_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ep_id,
                    channel_slug,
                    episode_slug,
                    title,
                    topic,
                    stage,
                    final_fmt,
                    parent_episode_id,
                    publish_at,
                    privacy_mode or "draft",
                    1 if contains_synthetic_media else 0,
                    job_dir,
                    json.dumps(artifacts or {}),
                    error_msg,
                    youtube_video_id,
                    ts,
                    ts,
                ),
            )
    return ep_id


def log_llm_call(
    *,
    role: str,
    provider: str,
    model: str,
    status: str,
    latency_ms: int = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    error_msg: str = "",
    channel_slug: str = "",
    episode_slug: str = "",
    db_path: Path | None = None,
) -> None:
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO llm_calls
                (channel_slug, episode_slug, role, provider, model, status,
                 latency_ms, prompt_tokens, completion_tokens, error_msg, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                channel_slug,
                episode_slug,
                role,
                provider,
                model,
                status,
                latency_ms,
                prompt_tokens,
                completion_tokens,
                error_msg[:400],
                _now_iso(),
            ),
        )


def get_summary(db_path: Path | None = None) -> dict[str, Any]:
    with connect(db_path) as conn:
        channels = [dict(r) for r in conn.execute("SELECT * FROM channels ORDER BY slug").fetchall()]
        episodes = [dict(r) for r in conn.execute("SELECT * FROM episodes ORDER BY updated_at DESC").fetchall()]
        calls = [
            dict(r)
            for r in conn.execute(
                """
                SELECT provider, status, COUNT(*) AS cnt,
                       SUM(prompt_tokens) AS p_tok, SUM(completion_tokens) AS c_tok
                FROM llm_calls GROUP BY provider, status ORDER BY provider, status
                """
            ).fetchall()
        ]
    return {"channels": channels, "episodes": episodes, "llm_calls": calls}


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, ddl: str) -> None:
    cols = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def _migrate_c1_schema(conn: sqlite3.Connection) -> None:
    _ensure_column(conn, "episodes", "publish_at", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "episodes", "privacy_mode", "TEXT NOT NULL DEFAULT 'draft'")
    _ensure_column(conn, "episodes", "contains_synthetic_media", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "analytics_snapshots", "subscribers_gained", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "analytics_snapshots", "estimated_minutes_watched", "REAL NOT NULL DEFAULT 0.0")
    _ensure_column(conn, "analytics_snapshots", "likes", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "analytics_snapshots", "comments_count", "INTEGER NOT NULL DEFAULT 0")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS upload_quota_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pt_day TEXT NOT NULL,
            channel_slug TEXT NOT NULL,
            operation TEXT NOT NULL,
            units INTEGER NOT NULL DEFAULT 1,
            episode_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )


def record_quota_event(
    *,
    pt_day: str,
    channel_slug: str,
    operation: str,
    units: int = 1,
    episode_id: str = "",
    db_path: Path | None = None,
) -> None:
    db = init_db(db_path)
    with connect(db) as conn:
        conn.execute(
            """
            INSERT INTO upload_quota_log (pt_day, channel_slug, operation, units, episode_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (pt_day, channel_slug, operation, int(units), episode_id, _now_iso()),
        )


def count_quota_events(
    pt_day: str,
    operation: str,
    *,
    channel_slug: str = "",
    db_path: Path | None = None,
) -> int:
    db = init_db(db_path)
    with connect(db) as conn:
        if channel_slug:
            row = conn.execute(
                "SELECT COUNT(*) FROM upload_quota_log WHERE pt_day = ? AND operation = ? AND channel_slug = ?",
                (pt_day, operation, channel_slug),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) FROM upload_quota_log WHERE pt_day = ? AND operation = ?",
                (pt_day, operation),
            ).fetchone()
        return int(row[0] if row else 0)
