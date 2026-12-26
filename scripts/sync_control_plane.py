#!/usr/bin/env python3
"""Read-only SQLite + manifest_*.json bridge syncing WSL2 studio state to Vercel/Neon."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_DB = Path("/mnt/d/media-jobs/_studio/studio.db")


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

        analytics = [
            {
                "local_id": int(r["id"]),
                "episode_id": r["episode_id"],
                "window_tag": r["window_tag"],
                "views": int(r["views"] or 0),
                "avg_view_dur_s": float(r["avg_view_dur_s"] or 0.0),
                "avg_view_pct": float(r["avg_view_pct"] or 0.0),
                "ctr_pct": float(r["ctr_pct"]) if r["ctr_pct"] is not None else None,
                "retention_json": _safe_json(r["retention_json"], []),
                "raw_json": _safe_json(r["raw_json"], {}),
                "collected_at": r["collected_at"],
            }
            for r in con.execute("SELECT * FROM analytics_snapshots").fetchall()
        ]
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
    finally:
        con.close()

    return {
        "channels": channels,
        "episodes": episodes,
        "analytics_snapshots": analytics,
        "llm_calls": llm_calls,
        "topic_queue": topics,
        "manifests": manifests,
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
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise SystemExit(f"HTTP {exc.code} from {url}: {detail}") from exc


def main() -> None:
    _load_env_file(Path(".env"))
    ap = argparse.ArgumentParser(description="Sync WSL2 studio.db & manifests to Vercel/Neon control plane.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_push = sub.add_parser("push", help="Collect studio.db + manifests and POST to /api/sync.")
    p_push.add_argument("--db", default=os.environ.get("STUDIO_DB", str(DEFAULT_DB)))
    p_push.add_argument("--api-url", default=os.environ.get("STUDIO_CONTROL_PLANE_URL", ""))
    p_push.add_argument("--secret-env", default="STUDIO_SYNC_SECRET")
    p_push.add_argument("--dry-run", action="store_true")

    p_poll = sub.add_parser("poll", help="Read pending commands from /api/commands (read-only).")
    p_poll.add_argument("--api-url", default=os.environ.get("STUDIO_CONTROL_PLANE_URL", ""))
    p_poll.add_argument("--secret-env", default="STUDIO_SYNC_SECRET")

    args = ap.parse_args()
    if args.cmd == "push":
        payload = collect_payload(Path(args.db))
        counts = {k: len(v) for k, v in payload.items()}
        if args.dry_run:
            print("DRY-RUN counts:", json.dumps(counts, indent=2))
            return
        if not args.api_url:
            raise SystemExit("Missing --api-url or STUDIO_CONTROL_PLANE_URL")
        token = os.environ.get(args.secret_env, "").strip()
        if not token:
            raise SystemExit(f"Missing env var {args.secret_env}")
        url = args.api_url.rstrip("/") + "/api/sync"
        resp = _http_json(url, method="POST", token=token, payload=payload)
        print("SYNC OK:", json.dumps(resp))
    elif args.cmd == "poll":
        if not args.api_url:
            raise SystemExit("Missing --api-url or STUDIO_CONTROL_PLANE_URL")
        token = os.environ.get(args.secret_env, "").strip()
        if not token:
            raise SystemExit(f"Missing env var {args.secret_env}")
        url = args.api_url.rstrip("/") + "/api/commands?status=pending"
        resp = _http_json(url, method="GET", token=token)
        print(json.dumps(resp, indent=2))


if __name__ == "__main__":
    main()
