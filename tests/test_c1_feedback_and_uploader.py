"""Contract tests for C1.2: schema migrations, analytics feedback, uploader guards."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from core.analytics import _insert_snapshot, get_performance_feedback
from core.knowledge_store import record_verdict
from core.scheduler import current_pt_day
from core.state_db import (
    connect,
    count_quota_events,
    init_db,
    record_quota_event,
    upsert_channel,
    upsert_episode,
)
from core.uploader import upload_episode


def _seed_packaged_ep(tmp_path: Path, slug: str = "004-test-ep") -> tuple[Path, Path]:
    db = tmp_path / "studio.db"
    init_db(db)
    cfg = {
        "slug": "ilm-decode",
        "name": "Ilm Decode",
        "niche": "science-explainers",
        "made_for_kids": False,
        "renderer": "manim_explainer",
        "language": "en",
        "publishing": {
            "mode": "scheduled",
            "min_worthiness_score": 78,
            "quota_daily_uploads": 1,
        },
        "policy": {
            "require_gate2_for_schedule": True,
            "ai_disclosure_default": False,
        },
    }
    upsert_channel(cfg, db_path=db)

    job_dir = tmp_path / "jobs" / slug
    pkg_dir = job_dir / "package"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "metadata.json").write_text(
        json.dumps({"titles": ["Why Rockets Shake"], "tags": ["physics"]}),
        encoding="utf-8",
    )
    (pkg_dir / "description.txt").write_text("Explainer description.", encoding="utf-8")
    (job_dir / "episode_master.mp4").write_bytes(b"fake-mp4")

    upsert_episode(
        "ilm-decode",
        slug,
        title="Why Rockets Shake",
        topic="Acoustic vibrations in rocket launches",
        stage="packaged",
        job_dir=str(job_dir),
        db_path=db,
    )
    return db, job_dir


def test_c1_migrations_and_quota_log(tmp_path: Path) -> None:
    db = tmp_path / "legacy.db"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE channels (
            slug TEXT PRIMARY KEY, name TEXT NOT NULL, niche TEXT NOT NULL,
            made_for_kids INTEGER NOT NULL DEFAULT 0, renderer TEXT NOT NULL,
            config_path TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE episodes (
            id TEXT PRIMARY KEY, channel_slug TEXT NOT NULL, episode_slug TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '', topic TEXT NOT NULL DEFAULT '',
            stage TEXT NOT NULL, job_dir TEXT NOT NULL DEFAULT '',
            artifacts_json TEXT NOT NULL DEFAULT '{}', error_msg TEXT NOT NULL DEFAULT '',
            youtube_video_id TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE analytics_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT, episode_id TEXT NOT NULL,
            window_tag TEXT NOT NULL, views INTEGER NOT NULL DEFAULT 0,
            avg_view_dur_s REAL NOT NULL DEFAULT 0.0, avg_view_pct REAL NOT NULL DEFAULT 0.0,
            ctr_pct REAL, retention_json TEXT NOT NULL DEFAULT '[]',
            raw_json TEXT NOT NULL DEFAULT '{}', collected_at TEXT NOT NULL
        );
        """
    )
    con.commit()
    con.close()

    init_db(db)
    with connect(db) as c:
        ep_cols = {str(r[1]) for r in c.execute("PRAGMA table_info(episodes)").fetchall()}
        an_cols = {str(r[1]) for r in c.execute("PRAGMA table_info(analytics_snapshots)").fetchall()}
    assert {"publish_at", "privacy_mode", "contains_synthetic_media"} <= ep_cols
    assert {"subscribers_gained", "estimated_minutes_watched", "likes", "comments_count"} <= an_cols

    pt = current_pt_day()
    assert count_quota_events(pt, "videos.insert", db_path=db) == 0
    record_quota_event(pt_day=pt, channel_slug="ilm-decode", operation="videos.insert", db_path=db)
    assert count_quota_events(pt, "videos.insert", db_path=db) == 1


def test_performance_feedback_includes_subscribers_and_watch_time(tmp_path: Path) -> None:
    db = tmp_path / "studio.db"
    init_db(db)
    upsert_channel(
        {"slug": "ilm-decode", "name": "Ilm Decode", "niche": "science", "renderer": "manim"},
        db_path=db,
    )
    ep_id = upsert_episode(
        "ilm-decode",
        "002-round-windows",
        title="Why Airplane Windows Are Round",
        stage="uploaded",
        db_path=db,
    )
    _insert_snapshot(
        ep_id,
        "7d",
        views=1200,
        avg_view_dur_s=155.0,
        avg_view_pct=62.5,
        ctr_pct=7.4,
        subscribers_gained=38,
        estimated_minutes_watched=3100.0,
        likes=95,
        comments_count=14,
        retention=[],
        raw={},
        db_path=db,
    )
    fb = get_performance_feedback("ilm-decode", db_path=db)
    assert "views=1200" in fb
    assert "subs=38" in fb
    assert "watch_min=3100.0" in fb
    assert "ctr=7.4%" in fb


def test_uploader_sets_synthetic_flag_and_blocks_without_gate2_or_quota(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db, _job_dir = _seed_packaged_ep(tmp_path)
    monkeypatch.setattr(
        "core.uploader.load_channel",
        lambda _slug: {
            "slug": "ilm-decode",
            "name": "Ilm Decode",
            "niche": "science-explainers",
            "renderer": "manim_explainer",
            "language": "en",
            "made_for_kids": False,
            "youtube_category_id": "27",
            "publishing": {
                "mode": "scheduled",
                "min_worthiness_score": 78,
                "quota_daily_uploads": 1,
            },
            "policy": {
                "require_gate2_for_schedule": True,
                "ai_disclosure_default": False,
            },
        },
    )

    # Dry-run shows containsSyntheticMedia=False and gate2_ok=False before Gate 2 runs
    dry = upload_episode(
        "ilm-decode",
        "004-test-ep",
        privacy="private",
        publish_at="2026-12-30T14:00:00Z",
        dry_run=True,
        db_path=db,
    )
    assert dry["payload"]["status"]["containsSyntheticMedia"] is False
    assert dry["gate2_ok"] is False
    assert dry["privacy_mode"] == "scheduled"

    # Live scheduled upload without Gate 2 verdict fails closed
    with pytest.raises(ValueError, match="Gate 2 PASS"):
        upload_episode(
            "ilm-decode",
            "004-test-ep",
            privacy="private",
            publish_at="2026-12-30T14:00:00Z",
            dry_run=False,
            db_path=db,
        )

    # Passing Gate 2 verdict with photoreal flag flips containsSyntheticMedia=True
    verdict: dict[str, Any] = {
        "channel_slug": "ilm-decode",
        "topic_slug": "004-test-ep",
        "episode_id": "ilm-decode:004-test-ep",
        "gate": "gate2_schedule",
        "decision": "PASS",
        "weighted_score": 88,
        "iterations": 1,
        "scores": {},
        "original_topic": "Why rockets shake",
        "final_topic": "Why rockets shake",
        "contains_synthetic_media": True,
        "policy_risk": "low",
        "reasons": [],
        "citations": [],
        "history": [],
    }
    record_verdict(verdict, db_path=db)

    dry2 = upload_episode(
        "ilm-decode",
        "004-test-ep",
        privacy="private",
        publish_at="2026-12-30T14:00:00Z",
        dry_run=True,
        db_path=db,
    )
    assert dry2["gate2_ok"] is True
    assert dry2["payload"]["status"]["containsSyntheticMedia"] is True

    # PT daily upload cap blocks live call once cap (1) is already consumed
    record_quota_event(
        pt_day=current_pt_day(),
        channel_slug="ilm-decode",
        operation="videos.insert",
        db_path=db,
    )
    with pytest.raises(RuntimeError, match="PT daily upload cap reached"):
        upload_episode(
            "ilm-decode",
            "004-test-ep",
            privacy="private",
            publish_at="2026-12-30T14:00:00Z",
            dry_run=False,
            db_path=db,
        )
