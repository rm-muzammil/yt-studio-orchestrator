import json
from pathlib import Path

import pytest

from yt_studio.media.localization import (
    build_aligned_localized_srt,
    build_studio_handoff_markdown,
    build_youtube_metadata_payload,
)
from yt_studio.media.narration import estimate_segment_seconds, format_srt_timestamp
from yt_studio.schemas import EpisodePreflightRequest


def _load_ep001() -> EpisodePreflightRequest:
    raw = Path("episodes/001-quantum-tunneling.json").read_text(encoding="utf-8")
    return EpisodePreflightRequest.model_validate_json(raw)


def test_aligned_urdu_srt_matches_episode_timeline() -> None:
    req = _load_ep001()
    ur_data = json.loads(
        Path("episodes/001-quantum-tunneling.ur.json").read_text(encoding="utf-8")
    )
    translated = [str(line) for line in ur_data["segments"]]
    durations = [estimate_segment_seconds(seg.text) for seg in req.draft.segments]

    srt = build_aligned_localized_srt(req.draft.segments, durations, translated)
    assert srt.startswith("1\n00:00:00,000 --> ")
    assert format_srt_timestamp(sum(durations)) in srt
    assert "الیکٹران" in srt

    with pytest.raises(ValueError, match="equal length"):
        build_aligned_localized_srt(req.draft.segments, durations, translated[:1])

    with pytest.raises(ValueError, match="cannot be empty"):
        build_aligned_localized_srt(req.draft.segments, durations, ["", "x", "y"])


def test_metadata_and_studio_handoff_generation() -> None:
    req = _load_ep001()
    meta = build_youtube_metadata_payload(req)
    assert meta["status"]["privacyStatus"] == "private"
    assert meta["status"]["containsSyntheticMedia"] is False
    assert meta["snippet"]["defaultLanguage"] == "en"
    assert "https://arxiv.org/abs/quant-ph/0000001" in meta["snippet"]["description"]

    md = build_studio_handoff_markdown(
        req,
        {"video_sha256": "8566e5af"},
        approval_id="bbba2772-fb54-4230-8258-07fec116a570",
        audit_head_hash="149d03e61c76",
        localized_srt_name="captions_ur.srt",
    )
    assert "001-quantum-tunneling" in md
    assert "bbba2772-fb54-4230-8258-07fec116a570" in md
    assert "149d03e61c76" in md
    assert "captions_ur.srt" in md
    assert "YouTube Studio → Languages" in md
