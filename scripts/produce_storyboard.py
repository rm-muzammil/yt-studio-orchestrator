from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import wave
from pathlib import Path

from yt_studio.config import get_settings
from yt_studio.media.narration import (
    build_srt_cues,
    estimate_segment_seconds,
    write_offline_narration_wav,
)
from yt_studio.media.sandbox_runner import run_media_render, validate_job_dir
from yt_studio.media.storyboard import (
    STORYBOARD_RENDER_SCRIPT,
    build_ffmpeg_mux_args,
    build_ffmpeg_segment_args,
    build_segment_concat_content,
    compute_segment_frame_counts,
    write_storyboard_input,
)
from yt_studio.pipeline.orchestrator import run_preflight_gate
from yt_studio.schemas import EpisodePreflightRequest


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _probe_audio_duration(
    episode_id: str,
    audio_path: Path,
    container_user: str,
) -> float:
    if audio_path.suffix.lower() == ".wav":
        with wave.open(str(audio_path), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            if rate > 0 and frames > 0:
                return frames / float(rate)

    settings = get_settings()
    res = run_media_render(
        episode_id=episode_id,
        media_jobs_root=settings.media_jobs_root,
        container_args=[
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            f"/work/{audio_path.name}",
        ],
        image=settings.media_sandbox_image,
        memory_limit=settings.media_memory_limit,
        cpu_limit=settings.media_cpu_limit,
        pids_limit=settings.media_pids_limit,
        container_user=container_user,
    )
    if res.exit_code != 0:
        raise RuntimeError(f"ffprobe failed (exit={res.exit_code}):\n{res.stderr or res.stdout}")
    return float(res.stdout.strip())


def main() -> None:
    parser = argparse.ArgumentParser(description="Multi-slide storyboard video renderer")
    parser.add_argument("episode_json", type=Path)
    parser.add_argument("--audio-file", type=Path, default=None)
    parser.add_argument("--burn-captions", action="store_true")
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--output", default="episode_storyboard_en.mp4")
    parser.add_argument("--container-user", default="65534:65534")
    args = parser.parse_args()

    req = EpisodePreflightRequest.model_validate_json(args.episode_json.read_text(encoding="utf-8"))
    preflight = run_preflight_gate(req)
    print(json.dumps(preflight.compliance.model_dump(), indent=2))
    if not preflight.compliance.passed:
        raise SystemExit("Preflight compliance gate FAILED. Fix draft before rendering.")

    settings = get_settings()
    episode_id = req.episode.episode_id
    job_dir = validate_job_dir(episode_id, settings.media_jobs_root)
    job_dir.mkdir(parents=True, exist_ok=True)

    # 1. Prepare audio and per-segment durations
    raw_estimates = [estimate_segment_seconds(seg.text) for seg in req.draft.segments]
    if args.audio_file is not None:
        if not args.audio_file.is_file():
            raise FileNotFoundError(f"Audio file not found: {args.audio_file}")
        ext = args.audio_file.suffix.lower() or ".wav"
        audio_path = job_dir / f"narration{ext}"
        shutil.copy2(args.audio_file, audio_path)
        actual_total = _probe_audio_duration(episode_id, audio_path, args.container_user)
        est_total = sum(raw_estimates) or 1.0
        durations = [actual_total * (d / est_total) for d in raw_estimates]
    else:
        audio_path = job_dir / "narration.wav"
        durations = raw_estimates
        write_offline_narration_wav(audio_path, sum(durations))

    srt_path = job_dir / "captions_en.srt"
    srt_path.write_text(build_srt_cues(req.draft.segments, durations), encoding="utf-8")

    # 2. Render per-segment 1080p PNG slides inside air-gapped sandbox
    write_storyboard_input(req, job_dir)
    script_path = job_dir / "render_storyboard.py"
    script_path.write_text(STORYBOARD_RENDER_SCRIPT, encoding="utf-8")

    slide_res = run_media_render(
        episode_id=episode_id,
        media_jobs_root=settings.media_jobs_root,
        container_args=["python3", "/work/render_storyboard.py"],
        image=settings.media_sandbox_image,
        memory_limit=settings.media_memory_limit,
        cpu_limit=settings.media_cpu_limit,
        pids_limit=settings.media_pids_limit,
        container_user=args.container_user,
    )
    if slide_res.exit_code != 0:
        raise RuntimeError(
            f"Storyboard slide render failed (exit={slide_res.exit_code}, "
            f"timed_out={slide_res.timed_out}):\n{slide_res.stderr or slide_res.stdout}"
        )

    # 3. Encode each slide independently via -loop 1 (O(1) RAM regardless of episode length)
    frame_counts = compute_segment_frame_counts(durations, fps=args.fps)
    segment_files: list[str] = []
    slide_hashes: dict[str, str] = {}
    pairs = zip(req.draft.segments, durations, frame_counts, strict=True)

    for idx, (seg, dur, frames) in enumerate(pairs, start=1):
        img_name = f"slide_{idx:03d}.png"
        seg_mp4 = f"seg_{idx:03d}.mp4"
        seg_srt: str | None = None
        if args.burn_captions:
            seg_srt = f"seg_{idx:03d}.srt"
            (job_dir / seg_srt).write_text(build_srt_cues([seg], [dur]), encoding="utf-8")

        seg_args = build_ffmpeg_segment_args(
            image_filename=img_name,
            output_filename=seg_mp4,
            frame_count=frames,
            srt_filename=seg_srt,
            burn_captions=args.burn_captions,
            fps=args.fps,
        )
        seg_res = run_media_render(
            episode_id=episode_id,
            media_jobs_root=settings.media_jobs_root,
            container_args=seg_args,
            image=settings.media_sandbox_image,
            memory_limit=settings.media_memory_limit,
            cpu_limit=settings.media_cpu_limit,
            pids_limit=settings.media_pids_limit,
            container_user=args.container_user,
            timeout_seconds=120.0,
        )
        if seg_res.exit_code != 0:
            raise RuntimeError(
                f"Segment {idx:03d} encode failed (exit={seg_res.exit_code}, "
                f"timed_out={seg_res.timed_out}):\n{seg_res.stderr or seg_res.stdout}"
            )
        segment_files.append(seg_mp4)
        slide_hashes[img_name] = _sha256_file(job_dir / img_name)

    # 4. Stream-copy concat video segments + 48 kHz stereo AAC audio
    concat_path = job_dir / "segments.txt"
    concat_path.write_text(build_segment_concat_content(segment_files), encoding="utf-8")
    mux_args = build_ffmpeg_mux_args(
        concat_filename=concat_path.name,
        audio_filename=audio_path.name,
        output_filename=args.output,
    )
    mux_res = run_media_render(
        episode_id=episode_id,
        media_jobs_root=settings.media_jobs_root,
        container_args=mux_args,
        image=settings.media_sandbox_image,
        memory_limit=settings.media_memory_limit,
        cpu_limit=settings.media_cpu_limit,
        pids_limit=settings.media_pids_limit,
        container_user=args.container_user,
        timeout_seconds=120.0,
    )
    if mux_res.exit_code != 0:
        raise RuntimeError(
            f"Storyboard mux failed (exit={mux_res.exit_code}, "
            f"timed_out={mux_res.timed_out}):\n{mux_res.stderr or mux_res.stdout}"
        )

    video_path = job_dir / args.output
    manifest = {
        "episode_id": episode_id,
        "mode": "storyboard",
        "fps": args.fps,
        "captions_burned_in": args.burn_captions,
        "video_mp4": str(video_path),
        "video_sha256": _sha256_file(video_path),
        "audio_sha256": _sha256_file(audio_path),
        "captions_sha256": _sha256_file(srt_path),
        "slides": slide_hashes,
        "segment_frame_counts": frame_counts,
        "segment_durations_seconds": [round(d, 3) for d in durations],
    }
    manifest_path = job_dir / "storyboard_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    print(f"Manifest saved: {manifest_path}")


if __name__ == "__main__":
    main()
