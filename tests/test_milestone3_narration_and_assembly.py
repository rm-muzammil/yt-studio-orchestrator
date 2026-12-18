import base64
import wave
from pathlib import Path

import pytest

from yt_studio.media.assembly import build_ffmpeg_assembly_args, validate_work_filename
from yt_studio.media.narration import (
    build_srt_cues,
    decode_gateway_tts_payload,
    estimate_segment_seconds,
    format_srt_timestamp,
    write_offline_narration_wav,
)
from yt_studio.schemas import ScriptSegment


def test_srt_timestamps_and_cue_wrapping() -> None:
    assert format_srt_timestamp(0.0) == "00:00:00,000"
    assert format_srt_timestamp(65.432) == "00:01:05,432"

    segments = [
        ScriptSegment(
            segment_id="hook",
            text=(
                "Imagine firing a tennis ball at concrete and watching it slip cleanly "
                "through the wall to the opposite room without leaving a scratch behind."
            ),
            cited_chunk_ids=["c1"],
        ),
        ScriptSegment(
            segment_id="body",
            text="Real electrons actually do this inside flash storage chips every second.",
            cited_chunk_ids=["c1"],
        ),
    ]
    durations = [estimate_segment_seconds(s.text) for s in segments]
    srt = build_srt_cues(segments, durations)

    assert "1\n00:00:00,000 --> " in srt
    assert "\n2\n" in srt
    assert "flash storage chips" in srt
    assert format_srt_timestamp(sum(durations)) in srt


def test_offline_wav_and_gateway_tts_decoder(tmp_path: Path) -> None:
    wav_path = write_offline_narration_wav(tmp_path / "narration.wav", 2.5, sample_rate=16_000)
    with wave.open(str(wav_path), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getframerate() == 16_000
        assert wav.getnframes() / wav.getframerate() == pytest.approx(2.5, abs=0.01)

    sample_bytes = b"ID3fake-mp3-bytes"
    encoded = base64.b64encode(sample_bytes).decode("ascii")
    mp3_path = decode_gateway_tts_payload({"audio_base64": encoded}, tmp_path / "out.mp3")
    assert mp3_path.read_bytes() == sample_bytes

    with pytest.raises(ValueError, match="audio_base64"):
        decode_gateway_tts_payload({}, tmp_path / "bad.mp3")


def test_ffmpeg_assembly_args_and_filename_guard() -> None:
    cmd = build_ffmpeg_assembly_args(
        image_filename="barrier_diagram.png",
        audio_filename="narration.wav",
        output_filename="episode_en.mp4",
        srt_filename="captions_en.srt",
        burn_captions=True,
    )
    assert cmd[0] == "ffmpeg"
    assert any("subtitles=/work/captions_en.srt" in arg for arg in cmd)
    assert "-movflags" in cmd and "+faststart" in cmd
    assert "veryfast" in cmd
    assert "-threads" in cmd and "1" in cmd
    assert any("format=yuv420p,subtitles=" in arg for arg in cmd)
    assert "rc-lookahead=10:ref=1:bframes=2:mbtree=0" in cmd

    with pytest.raises(ValueError, match="Unsafe media filename"):
        validate_work_filename("../escape.srt")

    with pytest.raises(ValueError, match="Unsafe media filename"):
        validate_work_filename("bad'name.srt")
