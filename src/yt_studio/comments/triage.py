from __future__ import annotations

import re
import secrets

from yt_studio.compliance.originality import jaccard_similarity, tokenize
from yt_studio.schemas import (
    CommentAction,
    CommentItem,
    CommentPolicy,
    ReplyValidationRequest,
    ReplyValidationResult,
    TriageResult,
)

_URL_OR_DOMAIN_RE = re.compile(
    r"(?:https?://|www\.)\S+|\b[a-z0-9-]+\.(?:com|org|net|io|ai|ly|gg|xyz|pk|de)\b",
    re.IGNORECASE,
)

_SPAM_TERMS: tuple[str, ...] = (
    "crypto",
    "whatsapp",
    "telegram",
    "free money",
    "dm for",
    "earn $",
    "airdrop",
    "giveaway",
    "click my profile",
)

_SPONSOR_TERMS: tuple[str, ...] = (
    "sponsor",
    "sponsorship",
    "collab",
    "collaboration",
    "partnership",
    "consulting",
    "hire you",
    "business inquiry",
    "work together",
)

_CORRECTION_TERMS: tuple[str, ...] = (
    "you're wrong",
    "you are wrong",
    "incorrect",
    "mistake",
    "misleading",
    "inaccurate",
    "correction",
    "fact check",
    "actually wrong",
)

_IDEA_TERMS: tuple[str, ...] = (
    "make a video",
    "please cover",
    "next video",
    "can you cover",
    "part 2",
    "topic idea",
    "would love a video",
)

_QUESTION_STARTERS: tuple[str, ...] = ("why ", "how ", "what if ", "does ", "can ", "is ")
_COMMENTS_INSERT_QUOTA_COST = 50


def triage_comment(comment: CommentItem, video_concepts: set[str]) -> TriageResult:
    text = comment.text.strip()
    lowered = text.lower()
    tokens = tokenize(text)
    normalized_concepts = {c.strip().lower() for c in video_concepts if c.strip()}

    if _URL_OR_DOMAIN_RE.search(text) or any(term in lowered for term in _SPAM_TERMS):
        return TriageResult(
            comment_id=comment.comment_id,
            action=CommentAction.HOLD_SPAM,
            reason="Detected external link or spam/scam signature.",
        )

    if any(term in lowered for term in _SPONSOR_TERMS):
        return TriageResult(
            comment_id=comment.comment_id,
            action=CommentAction.ESCALATE_SPONSOR,
            reason="Detected sponsorship, collaboration, or B2B inquiry.",
        )

    if any(term in lowered for term in _CORRECTION_TERMS):
        return TriageResult(
            comment_id=comment.comment_id,
            action=CommentAction.ESCALATE_CORRECTION,
            reason="Detected factual correction or critique requiring human review.",
        )

    if any(term in lowered for term in _IDEA_TERMS):
        return TriageResult(
            comment_id=comment.comment_id,
            action=CommentAction.BACKLOG_IDEA,
            reason="Viewer requested a future topic for the backlog.",
        )

    matched = sorted(
        concept for concept in normalized_concepts if concept in lowered
    )
    is_question = "?" in text or lowered.startswith(_QUESTION_STARTERS)
    if is_question and len(tokens) >= 6 and matched:
        return TriageResult(
            comment_id=comment.comment_id,
            action=CommentAction.DRAFT_REPLY_HITL,
            reason="Substantive technical question grounded in episode concepts.",
            matched_concepts=matched,
        )

    return TriageResult(
        comment_id=comment.comment_id,
        action=CommentAction.SKIP_NOISE,
        reason="Generic reaction or low-context comment; skip automated reply.",
    )


def validate_reply_safety(
    req: ReplyValidationRequest,
) -> ReplyValidationResult:
    policy: CommentPolicy = req.policy
    violations: list[str] = []
    text = req.reply_text.strip()
    lowered = text.lower()
    words = tokenize(text)

    if _URL_OR_DOMAIN_RE.search(text):
        violations.append("Outbound replies must not contain URLs or domain names.")

    hit_bait = [term for term in policy.forbidden_bait_terms if term in lowered]
    if hit_bait:
        violations.append(f"Engagement bait phrase(s) forbidden: {', '.join(hit_bait)}.")

    if len(words) < 8:
        violations.append("Reply must be at least 8 words and specific to the viewer's question.")

    if req.replies_sent_today >= policy.max_replies_per_video_per_day:
        violations.append(
            f"Daily reply cap reached "
            f"({req.replies_sent_today}/{policy.max_replies_per_video_per_day})."
        )

    if req.total_comments_seen >= 5:
        projected_ratio = (req.replies_sent_today + 1) / req.total_comments_seen
        if projected_ratio > policy.max_reply_ratio:
            violations.append(
                f"Projected reply ratio ({projected_ratio:.2f}) exceeds "
                f"cap ({policy.max_reply_ratio:.2f})."
            )

    if req.quota_units_used_today + _COMMENTS_INSERT_QUOTA_COST > policy.daily_quota_budget_units:
        violations.append(
            f"YouTube API quota budget exceeded "
            f"({req.quota_units_used_today + _COMMENTS_INSERT_QUOTA_COST}"
            f"/{policy.daily_quota_budget_units} units)."
        )

    recent = req.recent_replies[-20:]
    max_sim = max((jaccard_similarity(text, prev, n=2) for prev in recent), default=0.0)
    distinctness = round(1.0 - max_sim, 4)
    if distinctness < policy.min_lexical_diversity_vs_recent:
        violations.append(
            f"Reply distinctness ({distinctness:.2f}) below required "
            f"({policy.min_lexical_diversity_vs_recent:.2f})."
        )

    delay: int | None = None
    if not violations:
        span = policy.max_delay_seconds - policy.min_delay_seconds + 1
        delay = policy.min_delay_seconds + secrets.randbelow(span)

    return ReplyValidationResult(
        approved_for_hitl=len(violations) == 0,
        suggested_delay_seconds=delay,
        distinctness_score=distinctness,
        violations=violations,
    )
