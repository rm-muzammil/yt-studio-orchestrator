import json
from pathlib import Path

import pytest

from yt_studio.media.storyboard import (
    build_ffmpeg_mux_args,
    build_ffmpeg_segment_args,
    build_segment_concat_content,
    compute_segment_frame_counts,
    write_storyboard_input,
)
from yt_studio.schemas import EpisodePreflightRequest


def test_frame_counts_and_segment_concat_guards() -> None:
    counts = compute_segment_frame_counts([12.8, 14.0, 14.8], fps=24)
    assert counts == [307, 336, 356]
    assert sum(counts) / 24.0 >= 41.6

    out = build_segment_concat_content(["seg_001.mp4", "seg_002.mp4", "seg_003.mp4"])
    assert out.strip().splitlines() == [
        "file '/work/seg_001.mp4'",
        "file '/work/seg_002.mp4'",
        "file '/work/seg_003.mp4'",
    ]

    with pytest.raises(ValueError, match="At least one"):
        compute_segment_frame_counts([])

    with pytest.raises(ValueError, match="positive"):
        compute_segment_frame_counts([0.0])

    with pytest.raises(ValueError, match="Unsafe media filename"):
        build_segment_concat_content(["../escape.mp4"])


def test_segment_encode_and_stream_copy_mux_args() -> None:
    seg_args = build_ffmpeg_segment_args(
        image_filename="slide_001.png",
        output_filename="seg_001.mp4",
        frame_count=307,
        srt_filename="seg_001.srt",
        burn_captions=True,
        fps=24,
    )
    assert "-loop" in seg_args and "-frames:v" in seg_args and "307" in seg_args
    assert "-bf" in seg_args and "0" in seg_args
    assert "-video_track_timescale" in seg_args and "12288" in seg_args
    assert "-an" in seg_args
    vf_entry = next(arg for arg in seg_args if "format=yuv420p" in arg)
    assert vf_entry.index("format=yuv420p") < vf_entry.index("subtitles=/work/seg_001.srt")

    mux_args = build_ffmpeg_mux_args(
        concat_filename="segments.txt",
        audio_filename="narration.wav",
        output_filename="episode_storyboard_en.mp4",
    )
    assert "-c:v" in mux_args and "copy" in mux_args
    assert "-ar" in mux_args and "48000" in mux_args
    assert "-ac" in mux_args and "2" in mux_args
    assert "+faststart" in mux_args

    with pytest.raises(ValueError, match="srt_filename is required"):
        build_ffmpeg_segment_args(
            image_filename="slide_001.png",
            output_filename="seg_001.mp4",
            frame_count=24,
            burn_captions=True,
        )


def test_write_storyboard_input_matches_episode_001(tmp_path: Path) -> None:
    raw = Path("episodes/001-quantum-tunneling.json").read_text(encoding="utf-8")
    req = EpisodePreflightRequest.model_validate_json(raw)
    out = write_storyboard_input(req, tmp_path)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["episode_id"] == "001-quantum-tunneling"
    assert [s["segment_id"] for s in data["segments"]] == ["hook", "body-wave", "body-flash"]
