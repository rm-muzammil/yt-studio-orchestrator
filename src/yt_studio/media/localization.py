from __future__ import annotations

from typing import Any

from yt_studio.media.narration import build_srt_cues
from yt_studio.schemas import EpisodePreflightRequest, ScriptSegment


def build_aligned_localized_srt(
    segments: list[ScriptSegment],
    durations: list[float],
    translated_lines: list[str],
) -> str:
    if not segments:
        raise ValueError("At least one script segment is required.")
    if len(segments) != len(durations) or len(segments) != len(translated_lines):
        raise ValueError("segments, durations, and translated_lines must have equal length.")

    aligned: list[ScriptSegment] = []
    for seg, line in zip(segments, translated_lines, strict=True):
        cleaned = line.strip()
        if not cleaned:
            raise ValueError(f"Translated text for segment '{seg.segment_id}' cannot be empty.")
        aligned.append(seg.model_copy(update={"text": cleaned}))

    return build_srt_cues(aligned, durations)


def build_youtube_metadata_payload(
    req: EpisodePreflightRequest,
    *,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    source_lines = [
        f"- {src.title or src.chunk_id}: {src.url}"
        for src in req.sources
    ]
    description = "\n".join(
        [
            req.episode.title,
            "",
            "Sources & References:",
            *source_lines,
        ]
    )
    return {
        "episode_id": req.episode.episode_id,
        "snippet": {
            "title": req.episode.title,
            "description": description,
            "defaultLanguage": req.episode.primary_language,
            "defaultAudioLanguage": req.episode.primary_language,
            "tags": tags or ["science", "engineering", "IlmDecode"],
        },
        "status": {
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": req.episode.ai_disclosure_required,
        },
        "localized_audio_targets": list(req.episode.localized_audio_languages),
        "ai_disclosure_reason": req.episode.ai_disclosure_reason,
    }


def build_studio_handoff_markdown(
    req: EpisodePreflightRequest,
    artifacts: dict[str, str],
    *,
    approval_id: str | None = None,
    audit_head_hash: str | None = None,
    localized_srt_name: str | None = None,
) -> str:
    disclosure = "Yes" if req.episode.ai_disclosure_required else "No"
    dub_targets = ", ".join(req.episode.localized_audio_languages) or "none"
    lines = [
        f"# YouTube Studio Pre-Publish Handoff — {req.episode.episode_id}",
        "",
        f"- **Title:** {req.episode.title}",
        (
            f"- **Format:** `{req.episode.format_type.value}` "
            f"({req.episode.estimated_duration_seconds}s target)"
        ),
        f"- **Primary Language:** `{req.episode.primary_language}`",
        f"- **Multi-Language Audio Targets:** `{dub_targets}`",
        f"- **Altered / Synthetic Media Disclosure:** **{disclosure}**",
    ]
    if req.episode.ai_disclosure_reason:
        lines.append(f"  - Reason: {req.episode.ai_disclosure_reason}")
    if approval_id:
        lines.append(f"- **CRA HITL Approval ID:** `{approval_id}`")
    if audit_head_hash:
        lines.append(f"- **Audit Ledger Head Hash:** `{audit_head_hash}`")

    lines.extend(["", "## Verified Artifacts (SHA-256)", ""])
    if artifacts:
        for key in sorted(artifacts):
            lines.append(f"- **{key}:** `{artifacts[key]}`")
    else:
        lines.append("- No rendered artifacts recorded.")

    lines.extend(["", "## Cited Sources", ""])
    for src in req.sources:
        label = src.title or src.chunk_id
        lines.append(f"- {label}: {src.url}")

    lines.extend(
        [
            "",
            "## Manual Review & Multi-Language Steps (Before Switching to Public)",
            "",
            "- [ ] Watch `episode_en.mp4` end-to-end for pacing, visual clarity, and caption sync.",
            f"- [ ] Confirm YouTube Studio AI disclosure toggle is set to **{disclosure}**.",
            "- [ ] Confirm ad-suitability and copyright checks show green on the private draft.",
        ]
    )
    if localized_srt_name:
        lines.append(
            f"- [ ] Upload `{localized_srt_name}` and the synced Urdu audio dub + localized "
            "thumbnail under **YouTube Studio → Languages**."
        )
    lines.extend(
        [
            "- [ ] Switch visibility from `private` to `public` only after operator approval.",
            "",
        ]
    )
    return "\n".join(lines)
