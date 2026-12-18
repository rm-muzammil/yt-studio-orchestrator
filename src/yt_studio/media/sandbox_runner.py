from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

_EPISODE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,79}$")


class MediaSandboxError(ValueError):
    """Raised when a media sandbox job path or invocation violates containment policy."""


@dataclass(frozen=True, slots=True)
class MediaRenderResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    job_dir: Path


def validate_job_dir(episode_id: str, media_jobs_root: str) -> Path:
    if not _EPISODE_ID_RE.fullmatch(episode_id):
        raise MediaSandboxError(
            f"Invalid episode_id '{episode_id}'. Use 2-80 alphanumeric, '-', or '_' characters."
        )
    root = Path(media_jobs_root).resolve()
    job_dir = (root / episode_id).resolve()
    if job_dir.parent != root:
        raise MediaSandboxError("Resolved media job directory escaped media_jobs_root.")
    return job_dir


def build_media_docker_command(
    *,
    episode_id: str,
    media_jobs_root: str,
    container_args: list[str],
    image: str = "mcp-sandbox-media:latest",
    memory_limit: str = "768m",
    cpu_limit: str = "1.0",
    pids_limit: int = 128,
    container_user: str = "65534:65534",
) -> tuple[list[str], Path]:
    job_dir = validate_job_dir(episode_id, media_jobs_root)
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        container_user,
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "--memory",
        memory_limit,
        "--memory-swap",
        memory_limit,
        "--cpus",
        cpu_limit,
        "--pids-limit",
        str(pids_limit),
        "-e",
        "MPLCONFIGDIR=/tmp/matplotlib",
        "-e",
        "HOME=/tmp",
        "-v",
        f"{job_dir}:/work:rw",
        image,
        *container_args,
    ]
    return cmd, job_dir


def run_media_render(
    *,
    episode_id: str,
    media_jobs_root: str,
    container_args: list[str],
    image: str = "mcp-sandbox-media:latest",
    memory_limit: str = "768m",
    cpu_limit: str = "1.0",
    pids_limit: int = 128,
    container_user: str = "65534:65534",
    timeout_seconds: float = 120.0,
) -> MediaRenderResult:
    cmd, job_dir = build_media_docker_command(
        episode_id=episode_id,
        media_jobs_root=media_jobs_root,
        container_args=container_args,
        image=image,
        memory_limit=memory_limit,
        cpu_limit=cpu_limit,
        pids_limit=pids_limit,
        container_user=container_user,
    )
    job_dir.mkdir(parents=True, exist_ok=True)
    try:
        completed = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        return MediaRenderResult(
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            timed_out=False,
            job_dir=job_dir,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else ""
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else ""
        return MediaRenderResult(
            exit_code=124,
            stdout=out,
            stderr=err or f"Media sandbox timed out after {timeout_seconds}s.",
            timed_out=True,
            job_dir=job_dir,
        )
