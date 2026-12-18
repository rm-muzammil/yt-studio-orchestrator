import pytest
from httpx import ASGITransport, AsyncClient

from yt_studio.api.main import app
from yt_studio.comments.triage import triage_comment, validate_reply_safety
from yt_studio.schemas import (
    AssetSourceType,
    CommentAction,
    CommentItem,
    ReplyValidationRequest,
)


@pytest.mark.asyncio
async def test_preflight_passes_clean_script_and_emits_cra_token_and_sandbox() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/v1/episodes/preflight",
            json={
                "episode": {
                    "episode_id": "001-quantum-tunneling",
                    "title": "Why Electrons Walk Through Solid Walls",
                    "format_type": "long_form",
                    "estimated_duration_seconds": 610,
                    "localized_audio_languages": ["ur"],
                },
                "draft": {
                    "segments": [
                        {
                            "segment_id": "hook",
                            "text": (
                                "Imagine firing a tennis ball at concrete and watching it appear "
                                "on the other side. Why do real particles actually break that rule "
                                "inside flash memory chips?"
                            ),
                            "cited_chunk_ids": ["arxiv-01"],
                            "asset_source_type": "python_render",
                        },
                        {
                            "segment_id": "body-1",
                            "text": (
                                "Because matter behaves as probability waves, a small tail leaks "
                                "past thin oxide barriers instead of bouncing cleanly off."
                            ),
                            "cited_chunk_ids": ["arxiv-01"],
                            "asset_source_type": "python_render",
                        },
                    ]
                },
                "sources": [
                    {
                        "chunk_id": "arxiv-01",
                        "url": "https://arxiv.org/abs/quant-ph/0000001",
                        "title": "Barrier Penetration Overview",
                        "text": (
                            "Wavefunctions decay exponentially across finite potential barriers, "
                            "yielding non-zero transmission probability in nanoscale transistors."
                        ),
                    }
                ],
                "prior_scripts": [
                    "How submarine fiber optics bounce light pulses across ocean floors."
                ],
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["compliance"]["passed"] is True
    assert data["cra_token_request"]["hitl_routes"] == ["yt/publish_public", "yt/comment_reply"]
    assert data["media_sandbox_spec"]["network"] == "none"
    assert data["media_sandbox_spec"]["localized_dub_targets"] == ["ur"]


@pytest.mark.asyncio
async def test_preflight_blocks_parroting_unlicensed_asset_and_undisclosed_ai() -> None:
    src_text = (
        "Wavefunctions decay exponentially across finite potential barriers yielding "
        "non zero transmission probability in nanoscale transistors across silicon wafers."
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/v1/episodes/preflight",
            json={
                "episode": {
                    "episode_id": "002-bad-draft",
                    "title": "Bad Draft",
                    "has_realistic_synthetic_media": True,
                    "ai_disclosure_required": False,
                },
                "draft": {
                    "segments": [
                        {
                            "segment_id": "bad-hook",
                            "text": f"Hey guys welcome back to my channel. {src_text}",
                            "cited_chunk_ids": ["missing-chunk"],
                            "asset_source_type": AssetSourceType.UNLICENSED.value,
                        }
                    ]
                },
                "sources": [
                    {
                        "chunk_id": "src-1",
                        "url": "https://example.org/paper",
                        "text": src_text,
                    }
                ],
            },
        )
    data = resp.json()
    assert data["compliance"]["passed"] is False
    assert data["cra_token_request"] is None
    assert data["media_sandbox_spec"] is None
    joined = " ".join(data["compliance"]["failures"]).lower()
    assert "unknown chunk_ids" in joined
    assert "unlicensed" in joined
    assert "ai_disclosure_required" in joined
    assert "overlap" in joined


def test_selective_comment_triage_and_reply_safety() -> None:
    concepts = {"tunneling", "oxide", "barrier"}
    assert (
        triage_comment(
            CommentItem(comment_id="c1", author="bot", text="Earn $500 at https://spam.xyz"),
            concepts,
        ).action
        == CommentAction.HOLD_SPAM
    )
    assert (
        triage_comment(
            CommentItem(comment_id="c2", author="brand", text="Interested in a sponsorship collab"),
            concepts,
        ).action
        == CommentAction.ESCALATE_SPONSOR
    )
    assert (
        triage_comment(
            CommentItem(comment_id="c3", author="fan", text="Nice video bro"),
            concepts,
        ).action
        == CommentAction.SKIP_NOISE
    )
    assert (
        triage_comment(
            CommentItem(
                comment_id="c4",
                author="eng",
                text="Why doesn't the oxide barrier wear out after millions of tunneling cycles?",
            ),
            concepts,
        ).action
        == CommentAction.DRAFT_REPLY_HITL
    )

    bad_reply = validate_reply_safety(
        ReplyValidationRequest(
            reply_text="Check my link at https://ilmdecode.com and subscribe now!",
            recent_replies=[],
            replies_sent_today=1,
            total_comments_seen=20,
        )
    )
    assert bad_reply.approved_for_hitl is False
    assert len(bad_reply.violations) >= 2

    good_reply = validate_reply_safety(
        ReplyValidationRequest(
            reply_text=(
                "High-voltage pulses actually trap stray electrons inside the oxide layer, "
                "which gradually limits how many write cycles each flash cell survives."
            ),
            recent_replies=["Different phrasing explaining photon wavelengths in glass fiber."],
            replies_sent_today=2,
            total_comments_seen=30,
        )
    )
    assert good_reply.approved_for_hitl is True
    assert good_reply.requires_hitl_approval is True
    assert good_reply.suggested_delay_seconds is not None
    assert 180 <= good_reply.suggested_delay_seconds <= 900
