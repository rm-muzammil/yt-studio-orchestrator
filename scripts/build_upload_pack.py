from __future__ import annotations

import argparse
import json
from pathlib import Path

from yt_studio.config import get_settings
from yt_studio.media.localization import (
    build_aligned_localized_srt,
    build_studio_handoff_markdown,
    build_youtube_metadata_payload,
)
from yt_studio.media.narration import estimate_segment_seconds
from yt_studio.media.sandbox_runner import validate_job_dir
from yt_studio.schemas import EpisodePreflightRequest


def _load_artifacts(manifest_path: Path) -> dict[str, str]:
    if not manifest_path.is_file():
        return {}
    raw: object = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    items = raw.get("artifacts")
    if not isinstance(items, dict):
        return {}
    return {str(k): str(v) for k, v in items.items()}


def _load_localized_lines(path: Path) -> list[str]:
    raw: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Localized JSON must be an object with a 'segments' list.")
    entries = raw.get("segments")
    if not isinstance(entries, list) or not all(isinstance(x, str) for x in entries):
        raise ValueError("Localized JSON 'segments' must be a list of strings.")
    return [str(x) for x in entries]


def main() -> None:
    parser = argparse.ArgumentParser(description="Build metadata.json, handoff checklist, and SRT")
    parser.add_argument("episode_json", type=Path)
    parser.add_argument("--localized-json", type=Path, default=None)
    parser.add_argument("--localized-lang", default="ur")
    parser.add_argument("--approval-id", default=None)
    parser.add_argument("--audit-head-hash", default=None)
    args = parser.parse_args()

    req = EpisodePreflightRequest.model_validate_json(args.episode_json.read_text(encoding="utf-8"))
    settings = get_settings()
    job_dir = validate_job_dir(req.episode.episode_id, settings.media_jobs_root)
    job_dir.mkdir(parents=True, exist_ok=True)

    artifacts = _load_artifacts(job_dir / "manifest.json")
    localized_srt_name: str | None = None

    if args.localized_json is not None:
        translated = _load_localized_lines(args.localized_json)
        durations = [estimate_segment_seconds(seg.text) for seg in req.draft.segments]
        srt_text = build_aligned_localized_srt(req.draft.segments, durations, translated)
        localized_srt_name = f"captions_{args.localized_lang}.srt"
        (job_dir / localized_srt_name).write_text(srt_text, encoding="utf-8")
        print(f"Saved: {job_dir / localized_srt_name}")

    metadata = build_youtube_metadata_payload(req)
    metadata_path = job_dir / "metadata.json"
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Saved: {metadata_path}")

    handoff = build_studio_handoff_markdown(
        req,
        artifacts,
        approval_id=args.approval_id,
        audit_head_hash=args.audit_head_hash,
        localized_srt_name=localized_srt_name,
    )
    handoff_path = job_dir / "studio_handoff.md"
    handoff_path.write_text(handoff, encoding="utf-8")
    print(f"Saved: {handoff_path}")


if __name__ == "__main__":
    main()
