from __future__ import annotations

from fastapi import FastAPI

from yt_studio.comments.triage import triage_comment, validate_reply_safety
from yt_studio.pipeline.orchestrator import run_preflight_gate
from yt_studio.schemas import (
    CommentTriageRequest,
    EpisodePreflightRequest,
    EpisodePreflightResult,
    ReplyValidationRequest,
    ReplyValidationResult,
    TriageResult,
)

app = FastAPI(
    title="Ilm Decode — YouTube Studio Orchestrator",
    version="0.1.0",
)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "yt-studio-orchestrator"}


@app.post("/v1/episodes/preflight", response_model=EpisodePreflightResult)
async def preflight_episode(payload: EpisodePreflightRequest) -> EpisodePreflightResult:
    return run_preflight_gate(payload)


@app.post("/v1/comments/triage", response_model=list[TriageResult])
async def triage_comments(payload: CommentTriageRequest) -> list[TriageResult]:
    concepts = set(payload.video_concepts)
    return [triage_comment(item, concepts) for item in payload.comments]


@app.post("/v1/comments/validate-reply", response_model=ReplyValidationResult)
async def check_reply(payload: ReplyValidationRequest) -> ReplyValidationResult:
    return validate_reply_safety(payload)
