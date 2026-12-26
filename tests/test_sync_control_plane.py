from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from scripts.sync_control_plane import collect_payload


def test_collect_payload_reads_sqlite_and_manifest(tmp_path: Path):
    job_dir = tmp_path / "003-test"
    job_dir.mkdir()
    (job_dir / "manifest_short.json").write_text(json.dumps({
        "format": "short",
        "style_version": "2.0-kinetic",
        "git_commit": "abc1234",
        "hashes": {"master_mp4": "deadbeef"},
        "artifacts": {"master_mp4": "episode_smoke.mp4"},
        "media_probe": {"format": {"duration": "56.5"}},
        "generated_at": "2026-12-26T15:00:00+00:00",
    }), encoding="utf-8")

    db = tmp_path / "studio.db"
    con = sqlite3.connect(str(db))
    con.executescript("""
        CREATE TABLE channels (slug TEXT PRIMARY KEY, name TEXT, niche TEXT, made_for_kids INTEGER, renderer TEXT, config_path TEXT, updated_at TEXT);
        CREATE TABLE episodes (id TEXT PRIMARY KEY, channel_slug TEXT, episode_slug TEXT, title TEXT, topic TEXT, stage TEXT, job_dir TEXT, artifacts_json TEXT, error_msg TEXT, youtube_video_id TEXT, created_at TEXT, updated_at TEXT, format TEXT, parent_episode_id TEXT);
        CREATE TABLE analytics_snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, episode_id TEXT, window_tag TEXT, views INTEGER, avg_view_dur_s REAL, avg_view_pct REAL, ctr_pct REAL, retention_json TEXT, raw_json TEXT, collected_at TEXT);
        CREATE TABLE llm_calls (id INTEGER PRIMARY KEY AUTOINCREMENT, channel_slug TEXT, episode_slug TEXT, role TEXT, provider TEXT, model TEXT, status TEXT, latency_ms INTEGER, prompt_tokens INTEGER, completion_tokens INTEGER, error_msg TEXT, created_at TEXT);
        CREATE TABLE topic_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, channel_slug TEXT, slug TEXT, topic TEXT, hook_angle TEXT, score INTEGER, source TEXT, notes TEXT, status TEXT, created_at TEXT);
    """)
    con.execute("INSERT INTO channels VALUES ('ilm-decode','Ilm Decode','Science',0,'manim','channels/ilm-decode/channel.yaml','2026-12-26T00:00:00Z')")
    con.execute(
        "INSERT INTO episodes VALUES ('ilm-decode:003-test','ilm-decode','003-test','Test','Topic','voiced',?, '{\"script_plan\":\"script_plan.json\"}','','','2026-12-26T00:00:00Z','2026-12-26T01:00:00Z','short','')",
        (str(job_dir),),
    )
    con.execute("INSERT INTO topic_queue (channel_slug,slug,topic,hook_angle,score,source,notes,status,created_at) VALUES ('ilm-decode','solar-flare','Solar','Hook',88,'brave','','queued','2026-12-26T00:00:00Z')")
    con.commit()
    con.close()

    out = collect_payload(db)
    assert len(out["channels"]) == 1
    assert len(out["episodes"]) == 1
    assert out["episodes"][0]["artifacts_json"]["script_plan"] == "script_plan.json"
    assert len(out["manifests"]) == 1
    assert out["manifests"][0]["id"] == "ilm-decode:003-test:short"
    assert out["manifests"][0]["git_commit"] == "abc1234"
    assert out["topic_queue"][0]["local_id"] == 1
