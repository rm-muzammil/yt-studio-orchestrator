from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AssetSourceType(StrEnum):
    PYTHON_RENDER = "python_render"
    CC0 = "cc0"
    PUBLIC_DOMAIN = "public_domain"
    LICENSED_ORIGINAL = "licensed_original"
    UNLICENSED = "unlicensed"


class FormatType(StrEnum):
    LONG_FORM = "long_form"
    SHORT = "short"


class CommentAction(StrEnum):
    HOLD_SPAM = "hold_spam"
    ESCALATE_SPONSOR = "escalate_sponsor"
    ESCALATE_CORRECTION = "escalate_correction"
    BACKLOG_IDEA = "backlog_idea"
    DRAFT_REPLY_HITL = "draft_reply_hitl"
    SKIP_NOISE = "skip_noise"


class SourceChunk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=500)
    title: str = Field(default="", max_length=250)
    text: str = Field(min_length=1)


class ScriptSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1)
    requires_citation: bool = True
    cited_chunk_ids: list[str] = Field(default_factory=list)
    asset_source_type: AssetSourceType = AssetSourceType.PYTHON_RENDER


class EpisodeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=3, max_length=120)
    format_type: FormatType = FormatType.LONG_FORM
    primary_language: Literal["en"] = "en"
    localized_audio_languages: list[str] = Field(default_factory=lambda: ["ur"])
    estimated_duration_seconds: int = Field(default=600, ge=15, le=7200)
    has_realistic_synthetic_media: bool = False
    ai_disclosure_required: bool = False
    ai_disclosure_reason: str = Field(default="", max_length=300)
    max_tokens: int | None = Field(default=None, ge=1_000, le=500_000)
    max_cost_usd: float | None = Field(default=None, gt=0.0, le=50.0)


class ScriptDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segments: list[ScriptSegment] = Field(min_length=1)

    @property
    def full_text(self) -> str:
        return " ".join(seg.text.strip() for seg in self.segments)


class ComplianceReport(BaseModel):
    passed: bool
    citation_coverage: float
    source_overlap_ratio: float
    max_template_similarity: float
    hook_ok: bool
    failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class EpisodePreflightRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode: EpisodeSpec
    draft: ScriptDraft
    sources: list[SourceChunk] = Field(min_length=1)
    prior_scripts: list[str] = Field(default_factory=list)
    enforce_midroll_length: bool = True


class EpisodePreflightResult(BaseModel):
    compliance: ComplianceReport
    cra_token_request: dict[str, Any] | None = None
    media_sandbox_spec: dict[str, Any] | None = None


class CommentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment_id: str = Field(min_length=1, max_length=120)
    author: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=4000)


class TriageResult(BaseModel):
    comment_id: str
    action: CommentAction
    reason: str
    matched_concepts: list[str] = Field(default_factory=list)


class CommentTriageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_concepts: list[str] = Field(default_factory=list)
    comments: list[CommentItem] = Field(min_length=1)


class CommentPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_replies_per_video_per_day: int = Field(default=15, ge=1, le=50)
    max_reply_ratio: float = Field(default=0.20, gt=0.0, le=0.50)
    min_delay_seconds: int = Field(default=180, ge=30, le=3600)
    max_delay_seconds: int = Field(default=900, ge=60, le=7200)
    min_lexical_diversity_vs_recent: float = Field(default=0.65, ge=0.1, le=1.0)
    daily_quota_budget_units: int = Field(default=1500, ge=50, le=10000)
    forbidden_bait_terms: tuple[str, ...] = (
        "subscribe",
        "like this",
        "check my link",
        "comment below",
        "hit the bell",
        "dm me",
    )


class ReplyValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply_text: str = Field(min_length=1, max_length=2000)
    recent_replies: list[str] = Field(default_factory=list)
    replies_sent_today: int = Field(default=0, ge=0)
    total_comments_seen: int = Field(default=0, ge=0)
    quota_units_used_today: int = Field(default=0, ge=0)
    policy: CommentPolicy = Field(default_factory=CommentPolicy)


class ReplyValidationResult(BaseModel):
    approved_for_hitl: bool
    requires_hitl_approval: Literal[True] = True
    suggested_delay_seconds: int | None = None
    distinctness_score: float
    violations: list[str] = Field(default_factory=list)
