import json
from pathlib import Path

import pytest

from yt_studio.media.storyboard import (
    StoryboardSlide,
    build_concat_demuxer_content,
    build_ffmpeg_storyboard_args,
    write_storyboard_input,
)
from yt_studio.schemas import EpisodePreflightRequest


def test_concat_demuxer_repeats_final_slide_and_blocks_bad_paths() -> None:
    slides = [
        StoryboardSlide("hook", "slide_001.png", 12.8),
        StoryboardSlide("wave", "slide_002.png", 14.4),
        StoryboardSlide("flash", "slide_003.png", 14.4),
    ]
    out = build_concat_demuxer_content(slides)
    lines = out.strip().splitlines()
    assert lines[0] == "file '/work/slide_001.png'"
    assert lines[1] == "duration 12.800"
    assert lines[-1] == "file '/work/slide_003.png'"
    assert lines.count("file '/work/slide_003.png'") == 2

    with pytest.raises(ValueError, match="At least one"):
        build_concat_demuxer_content([])

    with pytest.raises(ValueError, match="positive"):
        build_concat_demuxer_content([StoryboardSlide("bad", "slide_001.png", 0.0)])

    with pytest.raises(ValueError, match="Unsafe media filename"):
        build_concat_demuxer_content([StoryboardSlide("bad", "../escape.png", 5.0)])


def test_ffmpeg_storyboard_args_places_fps_before_subtitles() -> None:
    args = build_ffmpeg_storyboard_args(
        concat_filename="slides.txt",
        audio_filename="narration.wav",
        output_filename="episode_storyboard_en.mp4",
        srt_filename="captions_en.srt",
        burn_captions=True,
        fps=24,
    )
    assert "-f" in args and "concat" in args
    assert "veryfast" in args and "rc-lookahead=10:ref=1:bframes=2:mbtree=0" in args
    vf_entry = next(arg for arg in args if arg.startswith("fps=24,"))
    assert "fps=24," in vf_entry
    assert vf_entry.index("fps=24") < vf_entry.index("subtitles=/work/captions_en.srt")

    with pytest.raises(ValueError, match="srt_filename is required"):
        build_ffmpeg_storyboard_args(
            concat_filename="slides.txt",
            audio_filename="narration.wav",
            output_filename="out.mp4",
            burn_captions=True,
        )


def test_write_storyboard_input_matches_episode_001(tmp_path: Path) -> None:
    raw = Path("episodes/001-quantum-tunneling.json").read_text(encoding="utf-8")
    req = EpisodePreflightRequest.model_validate_json(raw)
    out = write_storyboard_input(req, tmp_path)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["episode_id"] == "001-quantum-tunneling"
    assert [s["segment_id"] for s in data["segments"]] == ["hook", "body-wave", "body-flash"]
