from __future__ import annotations

import re

from yt_studio.schemas import (
    AssetSourceType,
    ComplianceReport,
    EpisodeSpec,
    FormatType,
    ScriptDraft,
    SourceChunk,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")

_ALLOWED_ASSETS: frozenset[AssetSourceType] = frozenset(
    {
        AssetSourceType.PYTHON_RENDER,
        AssetSourceType.CC0,
        AssetSourceType.PUBLIC_DOMAIN,
        AssetSourceType.LICENSED_ORIGINAL,
    }
)

_CLICHE_OPENERS: tuple[str, ...] = (
    "hey guys",
    "welcome back to my channel",
    "in this video we will",
    "hello everyone and welcome",
    "what is up guys",
)

_HOOK_CUES: tuple[str, ...] = (
    "?",
    "why",
    "how",
    "actually",
    "imagine",
    "never",
    "wrong",
    "problem",
    "break",
    "happens",
    "hidden",
    "almost nobody",
)


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def build_ngrams(tokens: list[str], n: int) -> set[tuple[str, ...]]:
    if len(tokens) < n or n <= 0:
        return set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def source_overlap_ratio(script_text: str, source_texts: list[str], n: int = 5) -> float:
    script_ngrams = build_ngrams(tokenize(script_text), n)
    if not script_ngrams:
        return 0.0
    source_ngrams: set[tuple[str, ...]] = set()
    for src in source_texts:
        source_ngrams.update(build_ngrams(tokenize(src), n))
    return round(len(script_ngrams & source_ngrams) / len(script_ngrams), 4)


def jaccard_similarity(text_a: str, text_b: str, n: int = 3) -> float:
    ngrams_a = build_ngrams(tokenize(text_a), n)
    ngrams_b = build_ngrams(tokenize(text_b), n)
    if not ngrams_a or not ngrams_b:
        return 0.0
    return len(ngrams_a & ngrams_b) / len(ngrams_a | ngrams_b)


def max_cross_video_similarity(
    script_text: str,
    prior_scripts: list[str],
    n: int = 3,
) -> float:
    recent = prior_scripts[-20:]
    if not recent:
        return 0.0
    return round(max(jaccard_similarity(script_text, prev, n=n) for prev in recent), 4)


def check_hook_quality(opening_text: str) -> tuple[bool, list[str]]:
    issues: list[str] = []
    lowered = opening_text.strip().lower()
    words = tokenize(opening_text)

    if any(lowered.startswith(prefix) for prefix in _CLICHE_OPENERS):
        issues.append("Opening hook uses a cliché filler intro.")
    if len(words) < 12 or len(words) > 75:
        issues.append(f"Opening hook length ({len(words)} words) must be between 12 and 75 words.")
    if not any(cue in lowered for cue in _HOOK_CUES):
        issues.append("Opening hook lacks a clear curiosity cue or question.")

    return len(issues) == 0, issues


def evaluate_script_compliance(
    episode: EpisodeSpec,
    draft: ScriptDraft,
    sources: list[SourceChunk],
    prior_scripts: list[str],
    *,
    max_source_overlap: float = 0.25,
    max_template_similarity: float = 0.35,
    min_citation_coverage: float = 1.0,
    enforce_midroll_length: bool = True,
) -> ComplianceReport:
    failures: list[str] = []
    warnings: list[str] = []

    valid_chunk_ids = {src.chunk_id for src in sources}
    claim_segments = [seg for seg in draft.segments if seg.requires_citation]
    cited_valid = 0

    for seg in claim_segments:
        if not seg.cited_chunk_ids:
            failures.append(f"Segment '{seg.segment_id}' requires citation but has none.")
            continue
        unknown = [cid for cid in seg.cited_chunk_ids if cid not in valid_chunk_ids]
        if unknown:
            failures.append(
                f"Segment '{seg.segment_id}' cites unknown chunk_ids: {', '.join(unknown)}."
            )
            continue
        cited_valid += 1

    citation_coverage = (
        round(cited_valid / len(claim_segments), 4) if claim_segments else 1.0
    )
    if citation_coverage < min_citation_coverage:
        failures.append(
            f"Citation coverage {citation_coverage:.2f} below required {min_citation_coverage:.2f}."
        )

    for seg in draft.segments:
        if seg.asset_source_type not in _ALLOWED_ASSETS:
            failures.append(
                f"Segment '{seg.segment_id}' uses disallowed asset type "
                f"'{seg.asset_source_type.value}'."
            )

    if episode.has_realistic_synthetic_media and not episode.ai_disclosure_required:
        failures.append(
            "Realistic synthetic media detected: ai_disclosure_required must be True "
            "before publishing."
        )

    full_text = draft.full_text
    overlap = source_overlap_ratio(full_text, [s.text for s in sources], n=5)
    if overlap > max_source_overlap:
        failures.append(
            f"Source 5-gram overlap ({overlap:.2f}) exceeds anti-parroting cap "
            f"({max_source_overlap:.2f})."
        )

    template_sim = max_cross_video_similarity(full_text, prior_scripts, n=3)
    if template_sim > max_template_similarity:
        failures.append(
            f"Cross-video similarity ({template_sim:.2f}) exceeds anti-template cap "
            f"({max_template_similarity:.2f})."
        )

    hook_ok, hook_issues = check_hook_quality(draft.segments[0].text)
    if not hook_ok:
        failures.extend(hook_issues)

    if (
        enforce_midroll_length
        and episode.format_type == FormatType.LONG_FORM
        and episode.estimated_duration_seconds < 480
    ):
        warnings.append(
            f"Long-form duration ({episode.estimated_duration_seconds}s) is under 480s (8 min); "
            "mid-roll ads will be unavailable."
        )

    return ComplianceReport(
        passed=len(failures) == 0,
        citation_coverage=citation_coverage,
        source_overlap_ratio=overlap,
        max_template_similarity=template_sim,
        hook_ok=hook_ok,
        failures=failures,
        warnings=warnings,
    )
