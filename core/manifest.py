"""Reproducible job manifest.json + atomic resumable state.json helpers."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import cast, Any


def sha256_file(path: str | Path | None) -> str:
    if path is None:
        return ""
    p = Path(path)
    if not p.is_file():
        return ""
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head_sha(repo_root: str | Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return out
    except Exception:
        return "unknown"


def probe_media(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        return cast(dict[str, Any], {"exists": False})
    try:
        raw = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_entries",
                "format=duration,size,bit_rate:stream=codec_type,codec_name,width,height,r_frame_rate,duration",
                str(p),
            ],
            text=True,
        )
        data = json.loads(raw)
        data["exists"] = True
        return cast(dict[str, Any], data)
    except Exception as exc:
        return cast(dict[str, Any], {"exists": True, "probe_error": str(exc)})


def write_manifest(
    job_dir: Path,
    *,
    repo_root: Path,
    channel_yaml: Path,
    style_version: str,
    fmt: str,
    beats_path: Path,
    scene_plan_path: Path | None,
    master_path: Path,
    composite_plan_path: Path | None = None,
    contact_sheet_path: Path | None = None,
) -> Path:
    manifest = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_head_sha(repo_root),
        "style_version": style_version,
        "format": fmt,
        "hashes": {
            "channel_yaml": sha256_file(channel_yaml),
            "beats_json": sha256_file(beats_path),
            "scene_plan_json": sha256_file(scene_plan_path),
            "composite_plan_json": sha256_file(composite_plan_path),
            "master_mp4": sha256_file(master_path),
        },
        "artifacts": {
            "master_mp4": master_path.name if master_path.is_file() else "",
            "contact_sheet": contact_sheet_path.name if (contact_sheet_path and contact_sheet_path.is_file()) else "",
        },
        "media_probe": probe_media(master_path),
    }
    out = job_dir / f"manifest_{fmt}.json"
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    tmp.replace(out)
    return out


def update_state(job_dir: Path, stage: str, status: str, detail: str = "") -> Path:
    state_path = job_dir / "state.json"
    if state_path.is_file():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        state = {"stages": {}}
    state["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state["last_stage"] = stage
    state["last_status"] = status
    state["stages"][stage] = {
        "status": status,
        "detail": detail,
        "at": state["updated_at"],
    }
    tmp = state_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(state_path)
    return state_path
