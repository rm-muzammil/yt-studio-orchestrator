import argparse
import json
import re
from pathlib import Path

ACCENTS = {
    # ASS uses &HAABBGGRR (alpha, blue, green, red)
    "amber": "&H000B9EF5&",   # #F59E0B
    "cyan": "&H00F8BD38&",    # #38BDF8
    "yellow": "&H0047E0FD&",  # #FDE047
    "green": "&H005EC522&",   # #22C55E
}
WHITE_ASS = "&H00FCFAF8&"     # #F8FAFC
OUTLINE_ASS = "&H00130906&"   # #060913
BACK_ASS = "&H80130906&"


def parse_srt_ts(ts: str) -> float:
    h, m, rest = ts.strip().replace(".", ",").split(":")
    s, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def fmt_ass_ts(seconds: float) -> str:
    total_cs = max(0, int(round(seconds * 100)))
    h, rem = divmod(total_cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def clean_word(text: str) -> str:
    return text.strip().replace("{", "(").replace("}", ")").replace("\n", " ")


def load_words(path: Path) -> list[dict]:
    ext = path.suffix.lower()
    if ext == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        raw = []
        if isinstance(data, list):
            raw = data
        elif isinstance(data, dict) and "segments" in data:
            for seg in data["segments"]:
                raw.extend(seg.get("words") or [])
        elif isinstance(data, dict) and "words" in data:
            raw = data["words"]
        else:
            raise ValueError(f"Unrecognized word JSON schema in {path}")
        out = []
        for w in raw:
            tok = clean_word(str(w.get("word", w.get("text", ""))))
            if not tok:
                continue
            st = float(w["start"])
            en = max(st + 0.04, float(w["end"]))
            out.append({"word": tok, "start": st, "end": en})
        return out

    if ext == ".srt":
        content = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()
        blocks = re.split(r"\n\s*\n", content)
        out = []
        for blk in blocks:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            ts_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
            if ts_idx is None:
                continue
            st_s, en_s = lines[ts_idx].split("-->")
            st, en = parse_srt_ts(st_s), parse_srt_ts(en_s)
            toks = [clean_word(t) for t in " ".join(lines[ts_idx + 1:]).split() if clean_word(t)]
            if not toks or en <= st:
                continue
            # Weighted duration distribution (chars + light punctuation pause)
            weights = []
            for t in toks:
                core = len(re.sub(r"[^A-Za-z0-9]", "", t))
                pause = 1.5 if t[-1] in ".?!" else (0.8 if t[-1] in ",;:" else 0.0)
                weights.append(max(2.0, core + pause))
            w_sum = sum(weights)
            cur = st
            for t, wt in zip(toks, weights):
                dur = (en - st) * (wt / w_sum)
                out.append({"word": t, "start": cur, "end": cur + dur})
                cur += dur
        return out

    raise ValueError(f"Unsupported input format: {path.suffix} (use .json or .srt)")


def chunk_words(words: list[dict], max_words: int, max_chars: int, gap_split: float = 0.35) -> list[list[dict]]:
    chunks, buf = [], []
    for w in words:
        if buf:
            gap = w["start"] - buf[-1]["end"]
            proj_len = len(" ".join(x["word"] for x in buf)) + 1 + len(w["word"])
            end_punct = buf[-1]["word"][-1] in ".?!"
            if gap > gap_split or len(buf) >= max_words or proj_len > max_chars or end_punct:
                chunks.append(buf)
                buf = []
        buf.append(w)
    if buf:
        chunks.append(buf)
    return chunks


def build_ass(
    words: list[dict],
    width: int,
    height: int,
    font: str,
    mode: str,
    accent_hex: str,
    max_words: int,
    max_chars: int,
    font_size: int,
    margin_v: int,
) -> str:
    # For \kf: PrimaryColour is filled/highlight, SecondaryColour is unfilled base.
    # For highlight: PrimaryColour is base text, active word uses \1c override.
    prim_col = accent_hex if mode == "kf" else WHITE_ASS
    sec_col = WHITE_ASS if mode == "kf" else accent_hex

    header = f"""[Script Info]
Title: Ilm Decode Karaoke Captions
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{font_size},{prim_col},{sec_col},{OUTLINE_ASS},{BACK_ASS},-1,0,0,0,100,100,0.4,0,1,3.6,2.0,2,80,80,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    chunks = chunk_words(words, max_words=max_words, max_chars=max_chars)
    events: list[str] = []

    for ch in chunks:
        c_start = ch[0]["start"]
        c_end = ch[-1]["end"]
        if mode == "kf":
            parts = []
            for i, w in enumerate(ch):
                seg_end = ch[i + 1]["start"] if i + 1 < len(ch) else w["end"]
                cs = max(1, int(round((seg_end - w["start"]) * 100)))
                parts.append(f"{{\\kf{cs}}}{w['word']}")
            events.append(f"Dialogue: 0,{fmt_ass_ts(c_start)},{fmt_ass_ts(c_end)},Default,,0,0,0,,{' '.join(parts)}")
        else:
            for i, active in enumerate(ch):
                ev_st = active["start"]
                ev_en = ch[i + 1]["start"] if i + 1 < len(ch) else active["end"]
                if ev_en <= ev_st:
                    ev_en = ev_st + 0.04
                rendered = []
                for j, w in enumerate(ch):
                    if j == i:
                        rendered.append(f"{{\\1c{accent_hex}\\fscx108\\fscy108}}{w['word']}{{\\1c{WHITE_ASS}\\fscx100\\fscy100}}")
                    else:
                        rendered.append(w["word"])
                events.append(f"Dialogue: 0,{fmt_ass_ts(ev_st)},{fmt_ass_ts(ev_en)},Default,,0,0,0,,{' '.join(rendered)}")

    return header + "\n".join(events) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path, help="word timestamps .json or fallback .srt")
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--mode", choices=("highlight", "kf"), default="highlight")
    ap.add_argument("--res", default="1920x1080", help="WxH, e.g. 1920x1080 or 1080x1920")
    ap.add_argument("--font", default="Ubuntu Sans")
    ap.add_argument("--accent", choices=tuple(ACCENTS), default="amber")
    ap.add_argument("--max-words", type=int, default=0)
    ap.add_argument("--font-size", type=int, default=0)
    ap.add_argument("--margin-v", type=int, default=0)
    args = ap.parse_args()

    w, h = (int(x) for x in args.res.lower().split("x"))
    vertical = h > w
    max_words = args.max_words or (3 if vertical else 5)
    max_chars = 20 if vertical else 34
    font_size = args.font_size or (72 if vertical else 52)
    margin_v = args.margin_v or (320 if vertical else 68)

    words = load_words(args.input)
    if not words:
        raise SystemExit(f"No words parsed from {args.input}")
    ass_text = build_ass(
        words, width=w, height=h, font=args.font, mode=args.mode,
        accent_hex=ACCENTS[args.accent], max_words=max_words,
        max_chars=max_chars, font_size=font_size, margin_v=margin_v,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(ass_text, encoding="utf-8")
    print(f"Wrote {args.output} ({len(words)} words, ends at {words[-1]['end']:.2f}s, {w}x{h}, mode={args.mode})")


if __name__ == "__main__":
    main()
