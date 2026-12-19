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


def _load_manifest_data(manifest_path: Path) -> tuple[dict[str, str], list[float] | None]:
    if not manifest_path.is_file():
        return {}, None
    raw: object = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}, None

    # Legacy single-diagram manifest.json format
    items = raw.get("artifacts")
    if isinstance(items, dict):
        return {str(k): str(v) for k, v in items.items()}, None

    # Storyboard manifest format (storyboard_manifest.json)
    artifacts: dict[str, str] = {}
    for key in (
        "mode",
        "fps",
        "captions_burned_in",
        "video_mp4",
        "video_sha256",
        "audio_sha256",
        "captions_sha256",
    ):
        val = raw.get(key)
        if val is not None:
            artifacts[key] = str(val).lower() if isinstance(val, bool) else str(val)

    slides = raw.get("slides")
    if isinstance(slides, dict):
        for name, digest in slides.items():
            artifacts[str(name)] = str(digest)

    durations: list[float] | None = None
    raw_durs = raw.get("segment_durations_seconds")
    if (
        isinstance(raw_durs, list)
        and raw_durs
        and all(
            isinstance(d, int | float) and not isinstance(d, bool) and d > 0
            for d in raw_durs
        )
    ):
        durations = [float(d) for d in raw_durs]

    return artifacts, durations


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
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--approval-id", default=None)
    parser.add_argument("--audit-head-hash", default=None)
    args = parser.parse_args()

    req = EpisodePreflightRequest.model_validate_json(args.episode_json.read_text(encoding="utf-8"))
    settings = get_settings()
    job_dir = validate_job_dir(req.episode.episode_id, settings.media_jobs_root)
    job_dir.mkdir(parents=True, exist_ok=True)

    if args.manifest is not None:
        manifest_path = args.manifest
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Manifest file not found: {manifest_path}")
    else:
        storyboard_manifest = job_dir / "storyboard_manifest.json"
        manifest_path = (
            storyboard_manifest if storyboard_manifest.is_file() else job_dir / "manifest.json"
        )

    artifacts, manifest_durations = _load_manifest_data(manifest_path)
    localized_srt_name: str | None = None

    if args.localized_json is not None:
        translated = _load_localized_lines(args.localized_json)
        if manifest_durations is not None and len(manifest_durations) == len(req.draft.segments):
            durations = manifest_durations
        else:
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
