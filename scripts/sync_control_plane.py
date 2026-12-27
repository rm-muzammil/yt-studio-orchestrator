#!/usr/bin/env python3
"""Read-only SQLite + manifest_*.json bridge and guarded WSL2 worker for Vercel/Neon."""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import cast, Any, Callable

DEFAULT_DB = Path("/mnt/d/media-jobs/_studio/studio.db")
REPO_ROOT = Path(__file__).resolve().parent.parent

ALLOWED_COMMANDS = frozenset({
    "plan_scenes",
    "produce_smoke",
    "produce_master",
    "prune_cache",
})
MANUAL_ONLY_COMMANDS = frozenset({"approve_upload"})
_DOCKER_MEM_RE = re.compile(r"^\d+[mMgG]$")
_ROLE_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

COMMAND_TIMEOUTS_S = {
    "plan_scenes": 300,
    "produce_smoke": 900,
    "produce_master": 3600,
    "prune_cache": 120,
}


def _safe_json(raw: Any, default: Any) -> Any:
    if isinstance(raw, type(default)):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return default
    try:
        val = json.loads(raw)
        return val if isinstance(val, type(default)) else default
    except json.JSONDecodeError:
        return default


def _load_env_file(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def _cmd_field(cmd: dict[str, Any], camel: str, snake: str, default: Any = "") -> Any:
    if camel in cmd and cmd[camel] is not None:
        return cmd[camel]
    if snake in cmd and cmd[snake] is not None:
        return cmd[snake]
    return default


def _safe_basename_mp4(raw: Any, field_name: str) -> str:
    val = str(raw or "").strip()
    if not val or "/" in val or "\\" in val or ".." in val or Path(val).name != val or not val.endswith(".mp4"):
        raise ValueError(f"Invalid {field_name}: must be an .mp4 filename without path segments (got {val!r})")
    return val


def _resolve_within(raw: str, allowed_roots: tuple[Path, ...], label: str) -> Path:
    s = raw.strip()
    if not s:
        raise ValueError(f"Empty path for {label}")
    p = Path(s)
    roots = tuple(r.resolve() for r in allowed_roots)
    if p.is_absolute():
        cand = p.resolve()
    else:
        cand = (roots[0] / p).resolve()
        for r in roots:
            probe = (r / p).resolve()
            if probe.exists():
                cand = probe
                break
    if not any(cand.is_relative_to(r) for r in roots):
        raise ValueError(f"Path outside allowed roots for {label}: {raw!r}")
    return cand


def _resolve_episode_context(
    db_path: Path,
    *,
    repo_root: Path,
    episode_id: str,
    channel_slug: str,
    episode_slug: str,
) -> dict[str, Any]:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite DB not found: {db_path}")

    uri = f"file:{db_path.resolve()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    try:
        row = None
        if episode_id:
            row = con.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
        if row is None and channel_slug and episode_slug:
            row = con.execute(
                "SELECT * FROM episodes WHERE channel_slug = ? AND episode_slug = ?",
                (channel_slug, episode_slug),
            ).fetchone()
        if row is None:
            raise ValueError(f"Episode not found in studio.db (id={episode_id!r}, {channel_slug}/{episode_slug})")

        ch_row = con.execute(
            "SELECT config_path FROM channels WHERE slug = ?",
            (row["channel_slug"],),
        ).fetchone()
    finally:
        con.close()

    job_dir_raw = str(row["job_dir"] or "").strip()
    if not job_dir_raw:
        raise ValueError(f"Episode {row['id']} has empty job_dir")
    job_dir = Path(job_dir_raw).resolve()
    if not job_dir.is_dir():
        raise FileNotFoundError(f"job_dir does not exist: {job_dir}")

    cfg_raw = str(ch_row["config_path"]) if ch_row and ch_row["config_path"] else f"channels/{row['channel_slug']}/channel.yaml"
    channel_yaml = _resolve_within(cfg_raw, (repo_root,), "channel_yaml")
    if not channel_yaml.is_file():
        raise FileNotFoundError(f"channel_yaml not found: {channel_yaml}")

    return {
        "id": str(row["id"]),
        "channel_slug": str(row["channel_slug"]),
        "episode_slug": str(row["episode_slug"]),
        "format": str(row["format"]) if row["format"] in ("long", "short") else "",
        "job_dir": job_dir,
        "channel_yaml": channel_yaml,
    }


def build_command_argv(
    cmd: dict[str, Any],
    *,
    db_path: Path,
    repo_root: Path,
    python_exe: str | None = None,
) -> tuple[list[str], int]:
    name = str(cmd.get("command") or "").strip()
    if name not in ALLOWED_COMMANDS:
        raise ValueError(f"Unsupported worker command: {name!r}")

    episode_id = str(_cmd_field(cmd, "episodeId", "episode_id", "")).strip()
    channel_slug = str(_cmd_field(cmd, "channelSlug", "channel_slug", "")).strip()
    episode_slug = str(_cmd_field(cmd, "episodeSlug", "episode_slug", "")).strip()
    payload = _safe_json(_cmd_field(cmd, "payloadJson", "payload_json", {}), {})

    ctx = _resolve_episode_context(
        db_path,
        repo_root=repo_root,
        episode_id=episode_id,
        channel_slug=channel_slug,
        episode_slug=episode_slug,
    )
    job_dir: Path = ctx["job_dir"]
    channel_yaml: Path = ctx["channel_yaml"]
    py = python_exe or sys.executable
    pipeline_script = str((repo_root / "scripts" / "produce_pipeline.py").resolve())

    if name == "prune_cache":
        if "keep_master" not in payload:
            raise ValueError("prune_cache requires payload_json.keep_master (.mp4 filename inside job_dir)")
        keep_name = _safe_basename_mp4(payload["keep_master"], "keep_master")
        keep_path = (job_dir / keep_name).resolve()
        if not keep_path.is_file():
            raise FileNotFoundError(f"keep_master not found: {keep_path}")
        argv = [py, pipeline_script, "prune-cache", "--job-dir", str(job_dir), "--keep-master", str(keep_path)]
        if payload.get("apply") is True:
            argv.append("--apply")
        return argv, COMMAND_TIMEOUTS_S[name]

    # Resolve beats.json
    if payload.get("beats"):
        beats_path = _resolve_within(str(payload["beats"]), (repo_root, job_dir), "beats")
    else:
        cand_ep = (repo_root / "episodes" / f"{ctx['episode_slug']}.beats.json").resolve()
        cand_job = (job_dir / "beats.json").resolve()
        beats_path = cand_ep if cand_ep.is_file() else cand_job
    if not beats_path.is_file():
        raise FileNotFoundError(f"beats file not found: {beats_path}")

    if name == "plan_scenes":
        argv = [
            py, pipeline_script, "plan-scenes",
            "--channel-yaml", str(channel_yaml),
            "--job-dir", str(job_dir),
            "--beats", str(beats_path),
        ]
        if payload.get("script_plan"):
            sp = _resolve_within(str(payload["script_plan"]), (job_dir, repo_root), "script_plan")
            if not sp.is_file():
                raise FileNotFoundError(f"script_plan not found: {sp}")
            argv += ["--script-plan", str(sp)]
        if payload.get("out"):
            out_p = _resolve_within(str(payload["out"]), (job_dir,), "out")
            argv += ["--out", str(out_p)]
        fmt = str(payload.get("format") or ctx["format"] or "").strip()
        if fmt in ("long", "short"):
            argv += ["--format", fmt]
        if payload.get("role"):
            role = str(payload["role"]).strip()
            if not _ROLE_RE.fullmatch(role):
                raise ValueError(f"Invalid role: {role!r}")
            argv += ["--role", role]
        if payload.get("max_attempts") is not None:
            attempts = int(payload["max_attempts"])
            if not (1 <= attempts <= 5):
                raise ValueError(f"max_attempts must be 1..5, got {attempts}")
            argv += ["--max-attempts", str(attempts)]
        if payload.get("no_broll") is True:
            argv.append("--no-broll")
        return argv, COMMAND_TIMEOUTS_S[name]

    # produce_smoke / produce_master
    if payload.get("scene_plan"):
        scene_plan = _resolve_within(str(payload["scene_plan"]), (job_dir, repo_root), "scene_plan")
    else:
        scene_plan = (job_dir / "scene_plan.json").resolve()
    if not scene_plan.is_file():
        raise FileNotFoundError(f"scene_plan not found: {scene_plan}")

    argv = [
        py, pipeline_script, "produce",
        "--channel-yaml", str(channel_yaml),
        "--job-dir", str(job_dir),
        "--beats", str(beats_path),
        "--scene-plan", str(scene_plan),
    ]

    if payload.get("words"):
        words_p = _resolve_within(str(payload["words"]), (job_dir, repo_root), "words")
        if not words_p.is_file():
            raise FileNotFoundError(f"words file not found: {words_p}")
        argv += ["--words", str(words_p)]
    else:
        for cand_name in ("words_en_fixed.json", "words_en.json"):
            cand_w = (job_dir / cand_name).resolve()
            if cand_w.is_file():
                argv += ["--words", str(cand_w)]
                break

    if payload.get("output_name"):
        out_name = _safe_basename_mp4(payload["output_name"], "output_name")
        argv += ["--output-name", out_name]
    elif name == "produce_smoke":
        argv += ["--output-name", "episode_smoke_worker.mp4"]

    if name == "produce_smoke":
        argv.append("--smoke")
    if payload.get("skip_composite") is True:
        argv.append("--skip-composite")
    if payload.get("strict_layout") is not False:
        argv.append("--strict-layout")

    docker_mem = str(payload.get("docker_mem") or "1536m").strip()
    if not _DOCKER_MEM_RE.fullmatch(docker_mem):
        raise ValueError(f"Invalid docker_mem: {docker_mem!r}")
    argv += ["--docker-mem", docker_mem]

    return argv, COMMAND_TIMEOUTS_S[name]


def _tail_msg(stdout: str, stderr: str, returncode: int, max_len: int = 380) -> str:
    combined = (stderr if returncode != 0 else stdout) or stdout or stderr
    lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]
    tail = lines[-1] if lines else f"exit={returncode}"
    prefix = "ok: " if returncode == 0 else f"exit={returncode}: "
    msg = prefix + tail
    return msg[:max_len]


def collect_payload(db_path: Path) -> dict[str, list[dict[str, Any]]]:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite DB not found: {db_path}")

    uri = f"file:{db_path.resolve()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    try:
        channels = [
            {
                "slug": r["slug"],
                "name": r["name"],
                "niche": r["niche"] or "",
                "made_for_kids": bool(r["made_for_kids"]),
                "renderer": r["renderer"] or "",
                "config_path": r["config_path"] or "",
                "updated_at": r["updated_at"],
            }
            for r in con.execute("SELECT * FROM channels").fetchall()
        ]
        episodes = []
        manifests = []
        for r in con.execute("SELECT * FROM episodes").fetchall():
            ep_keys = set(r.keys())
            ep = {
                "id": r["id"],
                "channel_slug": r["channel_slug"],
                "episode_slug": r["episode_slug"],
                "title": r["title"] or "",
                "topic": r["topic"] or "",
                "stage": r["stage"],
                "job_dir": r["job_dir"] or "",
                "artifacts_json": _safe_json(r["artifacts_json"], {}),
                "error_msg": r["error_msg"] or "",
                "youtube_video_id": r["youtube_video_id"] or "",
                "format": r["format"] if r["format"] in ("long", "short") else "long",
                "parent_episode_id": r["parent_episode_id"] or "",
                "publish_at": (r["publish_at"] or "") if "publish_at" in ep_keys else "",
                "privacy_mode": (r["privacy_mode"] or "draft") if "privacy_mode" in ep_keys else "draft",
                "contains_synthetic_media": bool(r["contains_synthetic_media"])
                if "contains_synthetic_media" in ep_keys
                else False,
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            episodes.append(ep)

            jdir = Path(ep["job_dir"]) if ep["job_dir"] else None
            if jdir and jdir.is_dir():
                for mf_path in sorted(jdir.glob("manifest_*.json")):
                    try:
                        mf = json.loads(mf_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    fmt = str(mf.get("format") or ep["format"])
                    if fmt not in ("long", "short"):
                        continue
                    manifests.append({
                        "id": f"{ep['id']}:{fmt}",
                        "episode_id": ep["id"],
                        "format": fmt,
                        "style_version": str(mf.get("style_version") or ""),
                        "git_commit": str(mf.get("git_commit") or ""),
                        "hashes_json": mf.get("hashes") if isinstance(mf.get("hashes"), dict) else {},
                        "artifacts_json": mf.get("artifacts") if isinstance(mf.get("artifacts"), dict) else {},
                        "media_probe_json": mf.get("media_probe") if isinstance(mf.get("media_probe"), dict) else {},
                        "generated_at": str(mf.get("generated_at") or ep["updated_at"]),
                    })

        analytics = []
        for r in con.execute("SELECT * FROM analytics_snapshots").fetchall():
            ak = set(r.keys())
            analytics.append({
                "local_id": int(r["id"]),
                "episode_id": r["episode_id"],
                "window_tag": r["window_tag"],
                "views": int(r["views"] or 0),
                "avg_view_dur_s": float(r["avg_view_dur_s"] or 0.0),
                "avg_view_pct": float(r["avg_view_pct"] or 0.0),
                "ctr_pct": float(r["ctr_pct"]) if r["ctr_pct"] is not None else None,
                "subscribers_gained": int(r["subscribers_gained"] or 0) if "subscribers_gained" in ak else 0,
                "estimated_minutes_watched": float(r["estimated_minutes_watched"] or 0.0)
                if "estimated_minutes_watched" in ak
                else 0.0,
                "likes": int(r["likes"] or 0) if "likes" in ak else 0,
                "comments_count": int(r["comments_count"] or 0) if "comments_count" in ak else 0,
                "retention_json": _safe_json(r["retention_json"], []),
                "raw_json": _safe_json(r["raw_json"], {}),
                "collected_at": r["collected_at"],
            })
        llm_calls = [
            {
                "local_id": int(r["id"]),
                "channel_slug": r["channel_slug"] or "",
                "episode_slug": r["episode_slug"] or "",
                "role": r["role"],
                "provider": r["provider"],
                "model": r["model"],
                "status": r["status"],
                "latency_ms": int(r["latency_ms"] or 0),
                "prompt_tokens": int(r["prompt_tokens"] or 0),
                "completion_tokens": int(r["completion_tokens"] or 0),
                "error_msg": r["error_msg"] or "",
                "created_at": r["created_at"],
            }
            for r in con.execute("SELECT * FROM llm_calls").fetchall()
        ]
        topics: list[dict[str, Any]] = []
        has_topics = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='topic_queue'"
        ).fetchone()
        if has_topics:
            topics = [
                {
                    "local_id": int(r["id"]),
                    "channel_slug": r["channel_slug"],
                    "slug": r["slug"],
                    "topic": r["topic"],
                    "hook_angle": r["hook_angle"] or "",
                    "score": int(r["score"] or 0),
                    "source": r["source"] or "llm",
                    "notes": r["notes"] or "",
                    "status": r["status"] or "queued",
                    "created_at": r["created_at"],
                }
                for r in con.execute("SELECT * FROM topic_queue").fetchall()
            ]
        verdicts: list[dict[str, Any]] = []
        has_verdicts = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='editorial_verdicts'"
        ).fetchone()
        if has_verdicts:
            for r in con.execute("SELECT * FROM editorial_verdicts").fetchall():
                vk = set(r.keys())
                verdicts.append({
                    "local_id": int(r["id"]),
                    "channel_slug": str(r["channel_slug"] or ""),
                    "topic_slug": str(r["topic_slug"] or "") if "topic_slug" in vk else "",
                    "episode_id": str(r["episode_id"] or "") if "episode_id" in vk else "",
                    "gate": str(r["gate"] or ""),
                    "decision": str(r["decision"] or ""),
                    "weighted_score": int(r["weighted_score"] or 0) if "weighted_score" in vk else 0,
                    "contains_synthetic_media": bool(r["contains_synthetic_media"])
                    if "contains_synthetic_media" in vk
                    else False,
                    "policy_risk": str(r["policy_risk"] or "low") if "policy_risk" in vk else "low",
                    "reasons_json": _safe_json(r["reasons_json"], []) if "reasons_json" in vk else [],
                    "citations_json": _safe_json(r["citations_json"], []) if "citations_json" in vk else [],
                    "created_at": str(r["created_at"] or ""),
                })
    finally:
        con.close()

    return {
        "channels": channels,
        "episodes": episodes,
        "analytics_snapshots": analytics,
        "llm_calls": llm_calls,
        "topic_queue": topics,
        "manifests": manifests,
        "editorial_verdicts": verdicts,
    }


def _http_json(url: str, *, method: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    bypass = os.environ.get("VERCEL_AUTOMATION_BYPASS_SECRET", "").strip()
    if bypass:
        headers["x-vercel-protection-bypass"] = bypass
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return cast(dict[str, Any], json.loads(resp.read().decode("utf-8")))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise SystemExit(f"HTTP {exc.code} from {url}: {detail}") from exc


def process_pending_once(
    *,
    api_url: str,
    token: str,
    db_path: Path,
    repo_root: Path,
    worker_id: str,
    max_jobs: int = 1,
    dry_run: bool = False,
    http_fn: Callable[..., dict[str, Any]] = _http_json,
    runner_fn: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    sync_fn: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, int]:
    base = api_url.rstrip("/")
    res = http_fn(f"{base}/api/commands?status=pending", method="GET", token=token)
    commands = res.get("commands") or []
    stats = {"checked": len(commands), "executed": 0, "done": 0, "failed": 0, "skipped_manual": 0}

    def _patch(cid: int, status: str, result_msg: str) -> None:
        http_fn(
            f"{base}/api/commands/{cid}",
            method="PATCH",
            token=token,
            payload={"status": status, "worker_id": worker_id, "result_msg": result_msg[:400]},
        )

    for cmd in commands:
        if max_jobs > 0 and stats["executed"] >= max_jobs:
            break
        cid = int(cmd["id"])
        cname = str(cmd.get("command") or "").strip()

        if cname in MANUAL_ONLY_COMMANDS:
            stats["skipped_manual"] += 1
            print(f"[SKIP] id={cid} command={cname} is manual-only; leaving pending.")
            continue

        if dry_run:
            try:
                argv, timeout_s = build_command_argv(cmd, db_path=db_path, repo_root=repo_root)
                print(f"[DRY-RUN] id={cid} command={cname} timeout={timeout_s}s argv={argv}")
            except (ValueError, FileNotFoundError) as exc:
                print(f"[DRY-RUN ERROR] id={cid} command={cname}: {exc}")
            stats["executed"] += 1
            continue

        _patch(cid, "claimed", f"claimed by {worker_id}")
        stats["executed"] += 1

        try:
            argv, timeout_s = build_command_argv(cmd, db_path=db_path, repo_root=repo_root)
        except (ValueError, FileNotFoundError) as exc:
            msg = f"rejected: {exc}"
            _patch(cid, "failed", msg)
            stats["failed"] += 1
            print(f"[FAIL] id={cid} {msg}")
            continue

        _patch(cid, "running", f"running {cname}")
        print(f"[RUN] id={cid} command={cname} timeout={timeout_s}s")
        try:
            proc = runner_fn(
                argv,
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                timeout=timeout_s,
                shell=False,
            )
            msg = _tail_msg(proc.stdout or "", proc.stderr or "", proc.returncode)
            final_status = "done" if proc.returncode == 0 else "failed"
        except subprocess.TimeoutExpired:
            msg = f"timeout after {timeout_s}s"
            final_status = "failed"
        except OSError as exc:
            msg = f"exec error: {exc}"
            final_status = "failed"

        _patch(cid, final_status, msg)
        stats[final_status] += 1
        print(f"[{final_status.upper()}] id={cid} {msg}")

        try:
            if sync_fn is not None:
                sync_fn()
            else:
                payload = collect_payload(db_path)
                http_fn(f"{base}/api/sync", method="POST", token=token, payload=payload)
            print(f"[SYNC] post-job state pushed after id={cid}")
        except (Exception, SystemExit) as exc:
            print(f"[WARN] post-job sync failed after id={cid}: {exc}")

    return stats


def _require_api_and_token(args: argparse.Namespace) -> tuple[str, str]:
    api_url = (args.api_url or "").strip()
    if not api_url:
        raise SystemExit("Missing --api-url or STUDIO_CONTROL_PLANE_URL")
    token = os.environ.get(args.secret_env, "").strip()
    if not token:
        raise SystemExit(f"Missing env var {args.secret_env}")
    return api_url, token


def main() -> None:
    _load_env_file(REPO_ROOT / ".env")
    _load_env_file(Path(".env"))
    ap = argparse.ArgumentParser(description="Sync WSL2 studio.db & run guarded worker commands for Vercel/Neon.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_push = sub.add_parser("push", help="Collect studio.db + manifests and POST to /api/sync.")
    p_push.add_argument("--db", default=os.environ.get("STUDIO_DB", str(DEFAULT_DB)))
    p_push.add_argument("--api-url", default=os.environ.get("STUDIO_CONTROL_PLANE_URL", ""))
    p_push.add_argument("--secret-env", default="STUDIO_SYNC_SECRET")
    p_push.add_argument("--dry-run", action="store_true")

    p_poll = sub.add_parser("poll", help="Read pending commands from /api/commands (read-only).")
    p_poll.add_argument("--api-url", default=os.environ.get("STUDIO_CONTROL_PLANE_URL", ""))
    p_poll.add_argument("--secret-env", default="STUDIO_SYNC_SECRET")

    p_work = sub.add_parser("work", help="Poll pending commands, run allow-listed local jobs, and sync state back.")
    p_work.add_argument("--db", default=os.environ.get("STUDIO_DB", str(DEFAULT_DB)))
    p_work.add_argument("--repo-root", default=str(REPO_ROOT))
    p_work.add_argument("--api-url", default=os.environ.get("STUDIO_CONTROL_PLANE_URL", ""))
    p_work.add_argument("--secret-env", default="STUDIO_SYNC_SECRET")
    p_work.add_argument("--worker-id", default=f"wsl2-{socket.gethostname()}")
    p_work.add_argument("--interval", type=float, default=15.0)
    p_work.add_argument("--max-jobs", type=int, default=1)
    p_work.add_argument("--once", action="store_true")
    p_work.add_argument("--dry-run", action="store_true")

    args = ap.parse_args()
    if args.cmd == "push":
        payload = collect_payload(Path(args.db))
        counts = {k: len(v) for k, v in payload.items()}
        if args.dry_run:
            print("DRY-RUN counts:", json.dumps(counts, indent=2))
            return
        api_url, token = _require_api_and_token(args)
        resp = _http_json(api_url.rstrip("/") + "/api/sync", method="POST", token=token, payload=payload)
        print("SYNC OK:", json.dumps(resp))
    elif args.cmd == "poll":
        api_url, token = _require_api_and_token(args)
        resp = _http_json(api_url.rstrip("/") + "/api/commands?status=pending", method="GET", token=token)
        print(json.dumps(resp, indent=2))
    elif args.cmd == "work":
        api_url, token = _require_api_and_token(args)
        db_path = Path(args.db)
        repo_root = Path(args.repo_root).resolve()
        try:
            while True:
                stats = process_pending_once(
                    api_url=api_url,
                    token=token,
                    db_path=db_path,
                    repo_root=repo_root,
                    worker_id=args.worker_id,
                    max_jobs=args.max_jobs,
                    dry_run=args.dry_run,
                )
                print(f"[POLL] {json.dumps(stats)}")
                if args.once:
                    break
                time.sleep(max(2.0, args.interval))
        except KeyboardInterrupt:
            print("\nWorker stopped.")


if __name__ == "__main__":
    main()
