from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

from yt_studio.clients.infra import CraGatewayClient, McpSandboxClient, RagEvalClient
from yt_studio.config import get_settings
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
ax.set_title("Ilm Decode — Quantum Tunneling Through a Nanometer Barrier", color="#f8fafc", fontsize=24, pad=22)
ax.set_xlabel("Position (nm)", color="#cbd5e1", fontsize=16)
ax.set_ylabel("Probability Amplitude", color="#cbd5e1", fontsize=16)
ax.tick_params(colors="#cbd5e1", labelsize=13)
ax.legend(facecolor="#1e293b", edgecolor="#475569", labelcolor="#f8fafc", fontsize=14, loc="upper right")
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


def _render_assets(episode_id: str, container_user: str) -> dict[str, str]:
    settings = get_settings()
    job_dir = validate_job_dir(episode_id, settings.media_jobs_root)
    job_dir.mkdir(parents=True, exist_ok=True)
    script_path = job_dir / "render_diagram.py"
    script_path.write_text(RENDER_SCRIPT, encoding="utf-8")

    # 1. Generate original scientific diagram via matplotlib inside air-gapped sandbox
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

    # 2. Mux silent 10s 1080p MP4 preview using ffmpeg in a second sequential run
    mp4_res = run_media_render(
        episode_id=episode_id,
        media_jobs_root=settings.media_jobs_root,
        container_args=[
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-i",
            "/work/barrier_diagram.png",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-t",
            "10",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            "/work/preview.mp4",
        ],
        image=settings.media_sandbox_image,
        memory_limit=settings.media_memory_limit,
        cpu_limit=settings.media_cpu_limit,
        pids_limit=settings.media_pids_limit,
        container_user=container_user,
    )
    if mp4_res.exit_code != 0:
        raise RuntimeError(f"FFmpeg mux failed:\n{mp4_res.stderr or mp4_res.stdout}")

    return {
        "diagram_png": str(job_dir / "barrier_diagram.png"),
        "diagram_sha256": _sha256_file(job_dir / "barrier_diagram.png"),
        "preview_mp4": str(job_dir / "preview.mp4"),
        "preview_sha256": _sha256_file(job_dir / "preview.mp4"),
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
                "preview_sha256": artifacts.get("preview_sha256", ""),
            },
        )
        print(f"Publish gate status: HTTP {pub_res.status_code}")
        print(json.dumps(pub_res.body, indent=2))
        if pub_res.approval_id:
            print(
                f"Approve after manual review:\n"
                f"curl -X POST {settings.cra_gateway_base_url}/admin/v1/approvals/"
                f"{pub_res.approval_id}/decision "
                f"-H 'X-Admin-Key: $CRA_ADMIN_API_KEY' -H 'Content-Type: application/json' "
                f"-d '{{\"approve\": true, \"reviewer\": \"rm-muzammil\", "
                f"\"reason\": \"Verified draft, citations, and audio.\"}}'"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Ilm Decode Episode Pipeline Driver")
    parser.add_argument("episode_json", type=Path, help="Path to EpisodePreflightRequest JSON")
    parser.add_argument("--mode", choices=("dry-run", "live"), default="dry-run")
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--with-rag-eval", action="store_true")
    parser.add_argument(
        "--container-user",
        default="65534:65534",
        help="UID:GID inside media container (use '$(id -u):$(id -g)' if /mnt/d denies writes).",
    )
    args = parser.parse_args()

    req = EpisodePreflightRequest.model_validate_json(args.episode_json.read_text(encoding="utf-8"))
    preflight = run_preflight_gate(req)
    print(json.dumps(preflight.compliance.model_dump(), indent=2))
    if not preflight.compliance.passed or preflight.cra_token_request is None:
        raise SystemExit("Preflight compliance gate FAILED. Fix draft before rendering or upload.")

    artifacts: dict[str, str] = {}
    if not args.skip_render:
        artifacts = _render_assets(req.episode.episode_id, args.container_user)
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
        os.environ.setdefault("CRA_ADMIN_API_KEY", settings.cra_admin_api_key)
        asyncio.run(
            _run_live(req, preflight.cra_token_request, artifacts, with_rag_eval=args.with_rag_eval)
        )


if __name__ == "__main__":
    main()
