from __future__ import annotations

from typing import Any

from yt_studio.compliance.originality import evaluate_script_compliance
from yt_studio.config import get_settings
from yt_studio.schemas import (
    EpisodePreflightRequest,
    EpisodePreflightResult,
    EpisodeSpec,
    FormatType,
)


def build_cra_token_request(episode: EpisodeSpec) -> dict[str, Any]:
    settings = get_settings()
    is_short = episode.format_type == FormatType.SHORT
    default_tokens = 15_000 if is_short else settings.default_max_tokens_longform
    default_cost = 0.40 if is_short else settings.default_max_cost_usd_longform

    return {
        "agent_sub": "ilm-decode-producer",
        "task_id": f"ep-{episode.episode_id}",
        "allowed_routes": [
            "llm/*",
            "tts/*",
            "yt/upload_private",
            "yt/publish_public",
            "yt/comment_reply",
        ],
        "hitl_routes": [
            "yt/publish_public",
            "yt/comment_reply",
        ],
        "max_tokens": episode.max_tokens or default_tokens,
        "max_cost_usd": episode.max_cost_usd or default_cost,
        "ttl_seconds": 3600,
    }


def build_media_sandbox_spec(episode: EpisodeSpec) -> dict[str, Any]:
    jobs_root = get_settings().media_jobs_root.rstrip("/")
    work_dir = f"{jobs_root}/{episode.episode_id}"
    return {
        "image": "mcp-sandbox-media:latest",
        "network": "none",
        "cap_drop": ["ALL"],
        "user": "65534:65534",
        "readonly_rootfs": True,
        "memory_limit": "768m",
        "cpu_limit": "1.0",
        "pids_limit": 128,
        "mounts": [f"{work_dir}:/work:rw"],
        "primary_language": episode.primary_language,
        "localized_dub_targets": episode.localized_audio_languages,
        "ai_disclosure_required": episode.ai_disclosure_required,
        "ai_disclosure_reason": episode.ai_disclosure_reason,
    }


def run_preflight_gate(req: EpisodePreflightRequest) -> EpisodePreflightResult:
    report = evaluate_script_compliance(
        episode=req.episode,
        draft=req.draft,
        sources=req.sources,
        prior_scripts=req.prior_scripts,
        enforce_midroll_length=req.enforce_midroll_length,
    )
    if not report.passed:
        return EpisodePreflightResult(compliance=report)

    return EpisodePreflightResult(
        compliance=report,
        cra_token_request=build_cra_token_request(req.episode),
        media_sandbox_spec=build_media_sandbox_spec(req.episode),
    )
