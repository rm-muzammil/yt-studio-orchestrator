from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import shutil
import wave

from yt_studio.clients.infra import CraGatewayClient, McpSandboxClient, RagEvalClient
from yt_studio.config import get_settings
from yt_studio.media.assembly import build_ffmpeg_assembly_args
from yt_studio.media.narration import (
    build_srt_cues,
    estimate_segment_seconds,
    write_offline_narration_wav,
)
from yt_studio.media.sandbox_runner import run_media_render, validate_job_dir
from yt_studio.pipeline.orchestrator import run_preflight_gate
from yt_studio.schemas import EpisodePreflightRequest

RENDER_SCRIPT = """
import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

x = np.linspace(0, 10, 1200)
y = np.where(
    x < 4.0,
    np.cos(4.0 * x),
    np.where(
        x < 5.6,
        np.cos(16.0) * np.exp(-1.55 * (x - 4.0)),
        (np.cos(16.0) * math.exp(-1.55 * 1.6)) * np.cos(4.0 * (x - 5.6)),
    ),
)

fig, ax = plt.subplots(figsize=(19.2, 10.8), dpi=100)
fig.patch.set_facecolor("#0f172a")
ax.set_facecolor("#0f172a")
ax.axvspan(4.0, 5.6, color="#334155", alpha=0.85, label="Oxide Barrier")
ax.plot(x, y, color="#38bdf8", linewidth=3.5, label="Electron Wavefunction")
ax.axhline(0, color="#64748b", linewidth=1.2)
ax.set_title(
    "Ilm Decode — Quantum Tunneling Through a Nanometer Barrier",
    color="#f8fafc",
    fontsize=24,
    pad=22,
)
ax.set_xlabel("Position (nm)", color="#cbd5e1", fontsize=16)
ax.set_ylabel("Probability Amplitude", color="#cbd5e1", fontsize=16)
ax.tick_params(colors="#cbd5e1", labelsize=13)
ax.legend(
    facecolor="#1e293b",
    edgecolor="#475569",
    labelcolor="#f8fafc",
    fontsize=14,
    loc="upper right",
)
ax.grid(color="#1e293b", linewidth=0.9)
fig.tight_layout()
fig.savefig("/work/barrier_diagram.png", dpi=100)
print("RENDERED_PNG=/work/barrier_diagram.png")
"""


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
        raise RuntimeError(f"ffprobe failed:\n{res.stderr or res.stdout}")
    return float(res.stdout.strip())


def _render_assets(
    req: EpisodePreflightRequest,
    container_user: str,
    audio_file: Path | None,
    burn_captions: bool,
) -> dict[str, str]:
    settings = get_settings()
    episode_id = req.episode.episode_id
    job_dir = validate_job_dir(episode_id, settings.media_jobs_root)
    job_dir.mkdir(parents=True, exist_ok=True)

    # 1. Prepare narration audio & proportional SRT caption cues
    raw_estimates = [estimate_segment_seconds(seg.text) for seg in req.draft.segments]
    if audio_file is not None:
        if not audio_file.is_file():
            raise FileNotFoundError(f"Audio file not found: {audio_file}")
        ext = audio_file.suffix.lower() or ".wav"
        target_audio = job_dir / f"narration{ext}"
        shutil.copy2(audio_file, target_audio)
        actual_total = _probe_audio_duration(episode_id, target_audio, container_user)
        est_total = sum(raw_estimates) or 1.0
        durations = [actual_total * (d / est_total) for d in raw_estimates]
    else:
        target_audio = job_dir / "narration.wav"
        durations = raw_estimates
        write_offline_narration_wav(target_audio, sum(durations))

    srt_path = job_dir / "captions_en.srt"
    srt_path.write_text(build_srt_cues(req.draft.segments, durations), encoding="utf-8")

    # 2. Generate original scientific diagram inside air-gapped sandbox
    script_path = job_dir / "render_diagram.py"
    script_path.write_text(RENDER_SCRIPT, encoding="utf-8")
    png_res = run_media_render(
        episode_id=episode_id,
        media_jobs_root=settings.media_jobs_root,
        container_args=["python3", "/work/render_diagram.py"],
        image=settings.media_sandbox_image,
        memory_limit=settings.media_memory_limit,
        cpu_limit=settings.media_cpu_limit,
        pids_limit=settings.media_pids_limit,
        container_user=container_user,
    )
    if png_res.exit_code != 0:
        raise RuntimeError(f"Diagram render failed:\n{png_res.stderr or png_res.stdout}")

    # 3. Assemble 1080p MP4 with timed narration (+ optional burned-in SRT)
    output_mp4 = "episode_en.mp4"
    ffmpeg_cmd = build_ffmpeg_assembly_args(
        image_filename="barrier_diagram.png",
        audio_filename=target_audio.name,
        output_filename=output_mp4,
        srt_filename=srt_path.name,
        burn_captions=burn_captions,
    )
    mp4_res = run_media_render(
        episode_id=episode_id,
        media_jobs_root=settings.media_jobs_root,
        container_args=ffmpeg_cmd,
        image=settings.media_sandbox_image,
        memory_limit=settings.media_memory_limit,
        cpu_limit=settings.media_cpu_limit,
        pids_limit=settings.media_pids_limit,
        container_user=container_user,
    )
    if mp4_res.exit_code != 0:
        raise RuntimeError(
            f"FFmpeg assembly failed (exit={mp4_res.exit_code}, "
            f"timed_out={mp4_res.timed_out}):\n{mp4_res.stderr or mp4_res.stdout}"
        )

    diagram_path = job_dir / "barrier_diagram.png"
    video_path = job_dir / output_mp4
    return {
        "diagram_png": str(diagram_path),
        "diagram_sha256": _sha256_file(diagram_path),
        "audio_file": str(target_audio),
        "audio_sha256": _sha256_file(target_audio),
        "captions_srt": str(srt_path),
        "captions_sha256": _sha256_file(srt_path),
        "video_mp4": str(video_path),
        "video_sha256": _sha256_file(video_path),
        "captions_burned_in": str(burn_captions).lower(),
    }


async def _run_live(
    req: EpisodePreflightRequest,
    token_req: dict[str, object],
    artifacts: dict[str, str],
    with_rag_eval: bool,
) -> None:
    settings = get_settings()
    session_id = f"yt-studio-{req.episode.episode_id}"

    if with_rag_eval:
        async with RagEvalClient(settings.rag_eval_base_url, settings.rag_eval_gate_path) as rag:
            eval_out = await rag.score_script_gate(req.model_dump(mode="json"))
            print("RAG eval gate:", json.dumps(eval_out, indent=2))
            if eval_out.get("passed") is False:
                raise SystemExit("Blocked by rag-eval-harness quality gate.")

    async with CraGatewayClient(settings.cra_gateway_base_url, settings.cra_admin_api_key) as cra:
        token = await cra.issue_episode_token(dict(token_req))

        async with McpSandboxClient(settings.mcp_sandbox_base_url) as mcp:
            upload_res = await mcp.trigger_n8n_workflow(
                settings.yt_upload_private_slug,
                {
                    "episode_id": req.episode.episode_id,
                    "title": req.episode.title,
                    "privacy_status": "private",
                    "ai_disclosure_required": req.episode.ai_disclosure_required,
                    "artifacts": artifacts,
                    "sources": [s.url for s in req.sources],
                },
                session_id=session_id,
                idempotency_key=f"upload-{req.episode.episode_id}",
            )
            print("Private upload triggered:", json.dumps(upload_res, indent=2))

        pub_res = await cra.proxy_call(
            "POST",
            "yt/publish_public",
            token,
            {
                "episode_id": req.episode.episode_id,
                "title": req.episode.title,
                "ai_disclosure_required": req.episode.ai_disclosure_required,
                "video_sha256": artifacts.get("video_sha256", ""),
            },
        )
        print(f"Publish gate status: HTTP {pub_res.status_code}")
        print(json.dumps(pub_res.body, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Ilm Decode Episode Pipeline Driver")
    parser.add_argument("episode_json", type=Path, help="Path to EpisodePreflightRequest JSON")
    parser.add_argument("--mode", choices=("dry-run", "live"), default="dry-run")
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--with-rag-eval", action="store_true")
    parser.add_argument("--audio-file", type=Path, default=None)
    parser.add_argument("--burn-captions", action="store_true")
    parser.add_argument(
        "--container-user",
        default="65534:65534",
        help="UID:GID inside media container.",
    )
    args = parser.parse_args()

    req = EpisodePreflightRequest.model_validate_json(args.episode_json.read_text(encoding="utf-8"))
    preflight = run_preflight_gate(req)
    print(json.dumps(preflight.compliance.model_dump(), indent=2))
    if not preflight.compliance.passed or preflight.cra_token_request is None:
        raise SystemExit("Preflight compliance gate FAILED. Fix draft before rendering or upload.")

    artifacts: dict[str, str] = {}
    if not args.skip_render:
        artifacts = _render_assets(
            req,
            args.container_user,
            audio_file=args.audio_file,
            burn_captions=args.burn_captions,
        )
        print("Rendered artifacts:", json.dumps(artifacts, indent=2))

    settings = get_settings()
    job_dir = validate_job_dir(req.episode.episode_id, settings.media_jobs_root)
    job_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = job_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "episode_id": req.episode.episode_id,
                "compliance": preflight.compliance.model_dump(),
                "cra_token_request": preflight.cra_token_request,
                "media_sandbox_spec": preflight.media_sandbox_spec,
                "artifacts": artifacts,
                "source_urls": [s.url for s in req.sources],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Manifest saved: {manifest_path}")

    if args.mode == "live":
        asyncio.run(
            _run_live(req, preflight.cra_token_request, artifacts, with_rag_eval=args.with_rag_eval)
        )


if __name__ == "__main__":
    main()
