from __future__ import annotations

import base64
import binascii
import wave
from pathlib import Path
from typing import Any

from yt_studio.schemas import ScriptSegment


def estimate_segment_seconds(
    text: str,
    *,
    words_per_minute: float = 150.0,
    min_seconds: float = 2.0,
) -> float:
    if words_per_minute <= 0:
        raise ValueError("words_per_minute must be positive.")
    word_count = len(text.split())
    return round(max(min_seconds, (word_count / words_per_minute) * 60.0), 3)


def format_srt_timestamp(seconds: float) -> str:
    clamped = max(0.0, seconds)
    total_ms = round(clamped * 1000.0)
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _chunk_words(words: list[str], max_chars: int = 84) -> list[list[str]]:
    chunks: list[list[str]] = []
    current: list[str] = []
    current_len = 0
    for word in words:
        added = len(word) if not current else len(word) + 1
        if current and current_len + added > max_chars:
            chunks.append(current)
            current = [word]
            current_len = len(word)
        else:
            current.append(word)
            current_len += added
    if current:
        chunks.append(current)
    return chunks


def _wrap_two_lines(words: list[str], line_chars: int = 42) -> str:
    full = " ".join(words)
    if len(full) <= line_chars or len(words) < 2:
        return full
    midpoint = len(full) / 2.0
    best_split = 1
    best_dist = float("inf")
    for idx in range(1, len(words)):
        left_len = len(" ".join(words[:idx]))
        dist = abs(left_len - midpoint)
        if dist < best_dist:
            best_dist = dist
            best_split = idx
    return " ".join(words[:best_split]) + "\n" + " ".join(words[best_split:])


def build_srt_cues(segments: list[ScriptSegment], durations: list[float]) -> str:
    if not segments:
        raise ValueError("At least one script segment is required.")
    if len(segments) != len(durations):
        raise ValueError("segments and durations must have the same length.")

    blocks: list[str] = []
    cursor = 0.0
    cue_index = 1

    for segment, seg_dur in zip(segments, durations, strict=True):
        if seg_dur <= 0:
            raise ValueError(f"Segment '{segment.segment_id}' duration must be positive.")
        words = segment.text.split()
        if not words:
            cursor += seg_dur
            continue

        seg_end = cursor + seg_dur
        chunks = _chunk_words(words)
        total_words = len(words)

        for idx, chunk in enumerate(chunks):
            c_start = cursor
            if idx == len(chunks) - 1:
                c_end = seg_end
            else:
                c_end = cursor + seg_dur * (len(chunk) / total_words)
            blocks.append(
                f"{cue_index}\n"
                f"{format_srt_timestamp(c_start)} --> {format_srt_timestamp(c_end)}\n"
                f"{_wrap_two_lines(chunk)}"
            )
            cue_index += 1
            cursor = c_end

    return "\n\n".join(blocks) + "\n"


def write_offline_narration_wav(
    output_path: Path,
    duration_seconds: float,
    *,
    sample_rate: int = 22_050,
) -> Path:
    if duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive.")
    total_frames = max(1, round(duration_seconds * sample_rate))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"\x00\x00" * total_frames)
    return output_path


def decode_gateway_tts_payload(body: dict[str, Any], output_path: Path) -> Path:
    raw_b64 = body.get("audio_base64")
    if not isinstance(raw_b64, str) or not raw_b64.strip():
        raise ValueError("Gateway TTS response missing non-empty 'audio_base64' string.")
    try:
        audio_bytes = base64.b64decode(raw_b64.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid base64 encoding in 'audio_base64'.") from exc
    if not audio_bytes:
        raise ValueError("Decoded TTS audio payload is empty.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(audio_bytes)
    return output_path
