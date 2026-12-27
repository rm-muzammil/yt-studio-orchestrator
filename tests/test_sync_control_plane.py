from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

import pytest

from scripts.sync_control_plane import (
    build_command_argv,
    collect_payload,
    process_pending_once,
)


def _seed_workspace(tmp_path: Path) -> tuple[Path, Path, Path]:
    repo = tmp_path / "repo"
    (repo / "channels" / "ilm-decode").mkdir(parents=True)
    (repo / "episodes").mkdir(parents=True)
    (repo / "scripts").mkdir(parents=True)
    (repo / "channels" / "ilm-decode" / "channel.yaml").write_text("slug: ilm-decode\n", encoding="utf-8")
    (repo / "episodes" / "003-test.beats.json").write_text('{"beats":[]}\n', encoding="utf-8")
    (repo / "scripts" / "produce_pipeline.py").write_text("# stub\n", encoding="utf-8")

    job_dir = tmp_path / "003-test"
    job_dir.mkdir()
    (job_dir / "scene_plan.json").write_text('{"beats":[]}\n', encoding="utf-8")
    (job_dir / "words_en_fixed.json").write_text("[]\n", encoding="utf-8")
    (job_dir / "episode_master.mp4").write_bytes(b"mp4")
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
    return repo, job_dir, db


def test_collect_payload_reads_sqlite_and_manifest(tmp_path: Path) -> None:
    _, _, db = _seed_workspace(tmp_path)
    out = collect_payload(db)
    assert len(out["channels"]) == 1
    assert len(out["episodes"]) == 1
    assert out["episodes"][0]["artifacts_json"]["script_plan"] == "script_plan.json"
    assert len(out["manifests"]) == 1
    assert out["manifests"][0]["id"] == "ilm-decode:003-test:short"
    assert out["manifests"][0]["git_commit"] == "abc1234"
    assert out["topic_queue"][0]["local_id"] == 1


def test_build_command_argv_variants_and_guardrails(tmp_path: Path) -> None:
    repo, _job_dir, db = _seed_workspace(tmp_path)
    smoke_argv, smoke_t = build_command_argv(
        {
            "id": 1,
            "command": "produce_smoke",
            "episodeId": "ilm-decode:003-test",
            "channelSlug": "ilm-decode",
            "episodeSlug": "003-test",
            "payloadJson": {},
        },
        db_path=db,
        repo_root=repo,
        python_exe="/usr/bin/python3",
    )
    assert "--smoke" in smoke_argv
    assert "--strict-layout" in smoke_argv
    assert "episode_smoke_worker.mp4" in smoke_argv
    assert smoke_t == 900

    prune_dry, _ = build_command_argv(
        {
            "id": 2,
            "command": "prune_cache",
            "episode_id": "ilm-decode:003-test",
            "payload_json": {"keep_master": "episode_master.mp4"},
        },
        db_path=db,
        repo_root=repo,
        python_exe="/usr/bin/python3",
    )
    assert "prune-cache" in prune_dry and "--apply" not in prune_dry

    prune_apply, _ = build_command_argv(
        {
            "id": 3,
            "command": "prune_cache",
            "episode_id": "ilm-decode:003-test",
            "payload_json": {"keep_master": "episode_master.mp4", "apply": True},
        },
        db_path=db,
        repo_root=repo,
        python_exe="/usr/bin/python3",
    )
    assert "--apply" in prune_apply

    plan_argv, _ = build_command_argv(
        {
            "id": 4,
            "command": "plan_scenes",
            "episodeId": "ilm-decode:003-test",
            "payloadJson": {"max_attempts": 2, "no_broll": True},
        },
        db_path=db,
        repo_root=repo,
        python_exe="/usr/bin/python3",
    )
    assert "plan-scenes" in plan_argv and "--no-broll" in plan_argv and "2" in plan_argv

    with pytest.raises(ValueError, match="output_name"):
        build_command_argv(
            {"id": 5, "command": "produce_smoke", "episodeId": "ilm-decode:003-test", "payloadJson": {"output_name": "../evil.mp4"}},
            db_path=db,
            repo_root=repo,
        )

    with pytest.raises(ValueError, match="outside allowed roots"):
        build_command_argv(
            {"id": 6, "command": "produce_master", "episodeId": "ilm-decode:003-test", "payloadJson": {"scene_plan": "../../etc/passwd"}},
            db_path=db,
            repo_root=repo,
        )


def test_process_pending_once_lifecycle_and_manual_skip(tmp_path: Path) -> None:
    repo, _, db = _seed_workspace(tmp_path)
    patches: list[tuple[str, dict[str, Any]]] = []
    synced = 0

    def fake_http(url: str, *, method: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if method == "GET":
            return {
                "ok": True,
                "commands": [
                    {
                        "id": 10,
                        "command": "approve_upload",
                        "channelSlug": "ilm-decode",
                        "episodeSlug": "003-test",
                        "episodeId": "ilm-decode:003-test",
                        "payloadJson": {},
                    },
                    {
                        "id": 11,
                        "command": "produce_smoke",
                        "channelSlug": "ilm-decode",
                        "episodeSlug": "003-test",
                        "episodeId": "ilm-decode:003-test",
                        "payloadJson": {},
                    },
                    {
                        "id": 12,
                        "command": "unknown_cmd",
                        "channelSlug": "ilm-decode",
                        "episodeSlug": "003-test",
                        "episodeId": "ilm-decode:003-test",
                        "payloadJson": {},
                    },
                ],
            }
        assert method == "PATCH"
        patches.append((url, payload or {}))
        return {"ok": True}

    def fake_runner(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False
        return subprocess.CompletedProcess(argv, 0, stdout="DONE: episode_smoke_worker.mp4\n", stderr="")

    def fake_sync() -> dict[str, Any]:
        nonlocal synced
        synced += 1
        return {"ok": True}

    stats = process_pending_once(
        api_url="https://example.vercel.app",
        token="secret",
        db_path=db,
        repo_root=repo,
        worker_id="wsl2-test",
        max_jobs=2,
        http_fn=fake_http,
        runner_fn=fake_runner,
        sync_fn=fake_sync,
    )

    assert stats == {"checked": 3, "executed": 2, "done": 1, "failed": 1, "skipped_manual": 1}
    assert synced == 1
    assert [(u.rsplit("/", 1)[-1], p["status"]) for u, p in patches] == [
        ("11", "claimed"),
        ("11", "running"),
        ("11", "done"),
        ("12", "claimed"),
        ("12", "failed"),
    ]
    assert "DONE: episode_smoke_worker.mp4" in patches[2][1]["result_msg"]
    assert patches[2][1]["worker_id"] == "wsl2-test"


def test_collect_payload_includes_c1_fields_and_verdicts(tmp_path: Path) -> None:
    from core.analytics import _insert_snapshot
    from core.knowledge_store import record_verdict
    from core.state_db import init_db, upsert_channel, upsert_episode

    db = tmp_path / "c1_sync.db"
    init_db(db)
    upsert_channel(
        {"slug": "ilm-decode", "name": "Ilm Decode", "niche": "science", "renderer": "manim"},
        db_path=db,
    )
    ep_id = upsert_episode(
        "ilm-decode",
        "004-c1-sync",
        title="Black Box Armor",
        stage="packaged",
        publish_at="2026-12-30T14:00:00Z",
        privacy_mode="scheduled",
        contains_synthetic_media=True,
        db_path=db,
    )
    _insert_snapshot(
        ep_id,
        "7d",
        views=450,
        avg_view_dur_s=120.0,
        avg_view_pct=55.0,
        ctr_pct=6.1,
        subscribers_gained=19,
        estimated_minutes_watched=900.0,
        likes=32,
        comments_count=4,
        retention=[],
        raw={},
        db_path=db,
    )
    record_verdict(
        {
            "channel_slug": "ilm-decode",
            "topic_slug": "004-c1-sync",
            "episode_id": ep_id,
            "gate": "gate2_schedule",
            "decision": "PASS",
            "weighted_score": 91,
            "iterations": 1,
            "scores": {},
            "original_topic": "Black Box Armor",
            "final_topic": "Black Box Armor",
            "contains_synthetic_media": True,
            "policy_risk": "low",
            "reasons": ["Strong premise"],
            "citations": [],
            "history": [],
        },
        db_path=db,
    )

    out = collect_payload(db)
    ep = out["episodes"][0]
    assert ep["publish_at"] == "2026-12-30T14:00:00Z"
    assert ep["privacy_mode"] == "scheduled"
    assert ep["contains_synthetic_media"] is True

    snap = out["analytics_snapshots"][0]
    assert snap["subscribers_gained"] == 19
    assert snap["estimated_minutes_watched"] == 900.0
    assert snap["likes"] == 32
    assert snap["comments_count"] == 4

    v = out["editorial_verdicts"][0]
    assert v["decision"] == "PASS"
    assert v["weighted_score"] == 91
    assert v["contains_synthetic_media"] is True
    assert v["reasons_json"] == ["Strong premise"]
