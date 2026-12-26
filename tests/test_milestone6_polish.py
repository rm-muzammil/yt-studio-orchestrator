from yt_studio.media.narration import _chunk_words, _wrap_two_lines, build_srt_cues
from yt_studio.schemas import ScriptSegment


def test_chunk_words_splits_on_sentence_boundaries() -> None:
    text = (
        "Throw a tennis ball at a brick wall and it bounces back. "
        "Applying a brief voltage spike pushes electrons through thin oxide."
    )
    chunks = [" ".join(c) for c in _chunk_words(text.split())]
    assert chunks[0].endswith("bounces back.")
    assert chunks[1].startswith("Applying a brief voltage spike")


def test_wrap_two_lines_avoids_dangling_articles_and_prepositions() -> None:
    wrapped = _wrap_two_lines(
        ["Electrons", "slip", "cleanly", "to", "the", "other", "side", "inside", "the", "chip."]
    )
    lines = wrapped.splitlines()
    assert len(lines) == 2
    assert lines[0].split()[-1].lower() not in {"to", "the", "in", "a", "of"}
    assert all(len(line) <= 42 for line in lines)


def test_build_srt_cues_with_clause_wrapping_is_monotonic() -> None:
    seg = ScriptSegment(
        segment_id="hook",
        text=(
            "A classical ball bounces off concrete. "
            "Inside flash memory, electrons cross an oxide barrier and stay trapped for years."
        ),
        cited_chunk_ids=["src-1"],
    )
    srt = build_srt_cues([seg], [12.0])
    assert srt.startswith("1\n00:00:00,000 --> ")
    assert "00:00:12,000" in srt
    assert "Inside flash memory," in srt
