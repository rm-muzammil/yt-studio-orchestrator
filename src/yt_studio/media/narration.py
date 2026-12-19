from __future__ import annotations

import base64
import binascii
import re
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


_SENTENCE_END_RE = re.compile(r"[.!?][\"')\]]*$")
_ABBREVIATIONS = frozenset({"dr.", "e.g.", "etc.", "i.e.", "mr.", "mrs.", "ms.", "st.", "vs."})
_SOFT_BREAK_BEFORE = frozenset(
    {
        "and",
        "because",
        "but",
        "for",
        "from",
        "if",
        "inside",
        "into",
        "or",
        "so",
        "that",
        "then",
        "through",
        "when",
        "where",
        "which",
        "while",
        "with",
        "without",
        "yet",
    }
)
_NO_TRAILING_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "is",
        "its",
        "of",
        "on",
        "or",
        "our",
        "the",
        "their",
        "to",
        "was",
        "were",
        "with",
        "your",
    }
)


def _is_sentence_end(word: str) -> bool:
    return word.lower() not in _ABBREVIATIONS and bool(_SENTENCE_END_RE.search(word))


def _is_clause_end(word: str) -> bool:
    return word.rstrip("\"'").endswith((",", ";", ":", "\u2014", "\u2013"))


def _split_long_sentence(sentence: list[str], max_chars: int) -> list[list[str]]:
    chunks: list[list[str]] = []
    remaining = sentence
    min_left = max(1, int(max_chars * 0.4))

    while remaining:
        if len(" ".join(remaining)) <= max_chars:
            chunks.append(remaining)
            break

        limit = 1
        for idx in range(1, len(remaining)):
            if len(" ".join(remaining[:idx])) <= max_chars:
                limit = idx
            else:
                break

        split_idx: int | None = None
        if limit > 1:
            for idx in range(limit, 0, -1):
                if (
                    len(" ".join(remaining[:idx])) >= min_left
                    and _is_clause_end(remaining[idx - 1])
                ):
                    split_idx = idx
                    break
            if split_idx is None:
                for idx in range(limit, 0, -1):
                    prev_word = remaining[idx - 1].lower().strip("\"'")
                    curr_word = remaining[idx].lower().strip("\"'()")
                    if (
                        len(" ".join(remaining[:idx])) >= min_left
                        and curr_word in _SOFT_BREAK_BEFORE
                        and prev_word not in _NO_TRAILING_WORDS
                    ):
                        split_idx = idx
                        break
            if split_idx is None:
                for idx in range(limit, 0, -1):
                    prev_word = remaining[idx - 1].lower().strip("\"'")
                    if (
                        len(" ".join(remaining[:idx])) >= min_left
                        and prev_word not in _NO_TRAILING_WORDS
                    ):
                        split_idx = idx
                        break

        chosen = split_idx if split_idx is not None else limit
        chunks.append(remaining[:chosen])
        remaining = remaining[chosen:]

    return chunks


def _chunk_words(words: list[str], max_chars: int = 84) -> list[list[str]]:
    sentences: list[list[str]] = []
    current: list[str] = []
    for word in words:
        current.append(word)
        if _is_sentence_end(word):
            sentences.append(current)
            current = []
    if current:
        sentences.append(current)

    chunks: list[list[str]] = []
    for sentence in sentences:
        chunks.extend(_split_long_sentence(sentence, max_chars))
    return chunks


def _wrap_two_lines(words: list[str], line_chars: int = 42) -> str:
    full = " ".join(words)
    if len(full) <= line_chars or len(words) < 2:
        return full

    midpoint = len(full) / 2.0
    best_split = 1
    best_score = float("inf")
    for idx in range(1, len(words)):
        left = " ".join(words[:idx])
        right = " ".join(words[idx:])
        fits_penalty = 0.0 if len(left) <= line_chars and len(right) <= line_chars else 1000.0
        dist = abs(len(left) - midpoint)

        prev_raw = words[idx - 1]
        prev_word = prev_raw.lower().strip("\"'")
        curr_word = words[idx].lower().strip("\"'()")

        adjust = 0.0
        if _is_sentence_end(prev_raw) or _is_clause_end(prev_raw):
            adjust -= 10.0
        elif curr_word in _SOFT_BREAK_BEFORE:
            adjust -= 4.0
        if prev_word in _NO_TRAILING_WORDS:
            adjust += 12.0

        score = fits_penalty + dist + adjust
        if score < best_score:
            best_score = score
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
