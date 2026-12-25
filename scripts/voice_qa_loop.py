import argparse
import json
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path

SR = 48000
FILLERS = {"uh", "um", "er", "ah", "hmm", "uhh", "umm"}


def normalize_for_tts(text: str) -> str:
    s = text.strip()
    s = s.replace("SiO₂", "silicon dioxide").replace("SiO2", "silicon dioxide")
    s = s.replace("e⁻", "electron")
    s = re.sub(r"\s*≠\s*0", " not zero", s)
    s = re.sub(r"\+(\d+)\s*V\b", r"plus \1 volts", s)
    s = re.sub(r"\b(\d+)\s*V\b", r"\1 volts", s)
    s = re.sub(r"\bNAND\b", "nand", s)
    # Ellipses frequently trigger "uh"/hesitation hallucinations in neural TTS
    s = re.sub(r"\.{2,}|…", ", ", s)
    s = re.sub(r"\s*,\s*,+", ", ", s)
    s = re.sub(r"\s+([,.?!;:])", r"\1", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    s = s.rstrip(",")
    if s and s[-1] not in ".?!":
        s += "."
    return s


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def wer(ref_words: list[str], hyp_words: list[str]) -> float:
    n, m = len(ref_words), len(hyp_words)
    if n == 0:
        return 0.0 if m == 0 else 1.0
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref_words[i - 1] == hyp_words[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    return dp[n][m] / n


def to_48k_mono_pcm(src_wav: Path, dst_wav: Path) -> float:
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not found on PATH (run on Kaggle or inside a container with ffmpeg).")
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(src_wav),
            "-af", "afade=t=in:st=0:d=0.015,areverse,afade=t=in:st=0:d=0.025,areverse",
            "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(dst_wav),
        ],
        check=True,
    )
    with wave.open(str(dst_wav), "rb") as wf:
        return wf.getnframes() / wf.getframerate()


def format_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms_total, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def synthesize_beat(text: str, style: str, seed: int, out_wav: Path) -> None:
    """
    Swap-in TTS adapter (one interface for free local, Kaggle GPU, or future paid API).
    Set TTS_BACKEND=external and verify the exact call syntax from your chosen model card:
      - Qwen3-TTS-1.7B on Kaggle T4 (primary free English voice with style prompt)
      - Kokoro-82M locally (fast CPU draft timing)
      - Any future API backend after monetization
    """
    backend = os.environ.get("TTS_BACKEND", "stub")
    if backend == "stub":
        raise NotImplementedError(
            "Wire your chosen TTS model call inside synthesize_beat() "
            "(copy the inference snippet from the official Qwen3-TTS or Kokoro-82M model card README)."
        )
    raise ValueError(f"Unknown TTS_BACKEND: {backend}")


def score_take(
    whisper_model,
    wav_path: Path,
    ref_text: str,
    max_dur: float,
    min_wps: float = 1.6,
    max_wps: float = 3.8,
) -> tuple[float, dict]:
    segments, _ = whisper_model.transcribe(str(wav_path), beam_size=3, vad_filter=False)
    hyp_text = " ".join(seg.text.strip() for seg in segments).strip()
    ref_w = tokenize(ref_text)
    hyp_w = tokenize(hyp_text)

    err = wer(ref_w, hyp_w)
    extra_fillers = sorted((set(hyp_w) & FILLERS) - set(ref_w))
    with wave.open(str(wav_path), "rb") as wf:
        dur = wf.getnframes() / wf.getframerate()
    wps = len(ref_w) / max(dur, 0.05)

    # Lower total penalty = better take
    penalty = err * 100.0
    penalty += len(extra_fillers) * 25.0
    if dur > max_dur:
        penalty += (dur - max_dur) * 40.0
    if wps < min_wps:
        penalty += (min_wps - wps) * 18.0
    elif wps > max_wps:
        penalty += (wps - max_wps) * 18.0

    passed = (err <= 0.12) and (not extra_fillers) and (dur <= max_dur) and (min_wps <= wps <= max_wps)
    report = {
        "passed": passed,
        "penalty": round(penalty, 2),
        "wer": round(err, 3),
        "fillers": extra_fillers,
        "dur": round(dur, 3),
        "max_dur": round(max_dur, 3),
        "wps": round(wps, 2),
        "transcript": hyp_text,
    }
    return penalty, report


def run_pipeline(manifest_path: Path, beats_path: Path, out_dir: Path, max_retries: int, whisper_size: str) -> None:
    from faster_whisper import WhisperModel

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    beats_spec = json.loads(beats_path.read_text(encoding="utf-8"))
    beats_by_id = {b["id"]: b for b in beats_spec["beats"]}
    total_dur = float(beats_spec["total_duration"])

    out_dir.mkdir(parents=True, exist_ok=True)
    takes_dir = out_dir / "takes"
    takes_dir.mkdir(exist_ok=True)

    device = os.environ.get("WHISPER_DEVICE", "auto")
    compute = os.environ.get("WHISPER_COMPUTE", "int8")
    print(f"Loading faster-whisper ({whisper_size}, {device}, {compute})...")
    wm = WhisperModel(whisper_size, device=device, compute_type=compute)

    final_clips: list[tuple[float, str, Path, dict]] = []
    qa_log: list[dict] = []

    for item in manifest["beats"]:
        if not item["text"].strip():
            continue
        bid = item["id"]
        beat = beats_by_id[bid]
        win_start = float(beat["start"])
        win_end = float(beat["end"])
        breath = float(item.get("tail_pad", 0.12))
        max_dur = max(0.5, (win_end - win_start) - breath)
        norm_text = normalize_for_tts(item["text"])
        style = item.get("style", "calm, curious science narrator, clear articulation")

        best_take = None
        for attempt in range(max_retries):
            seed = int(item.get("seed", 42)) + attempt * 17
            raw_wav = takes_dir / f"{bid}_try{attempt}_raw.wav"
            norm_wav = takes_dir / f"{bid}_try{attempt}.wav"
            synthesize_beat(norm_text, style, seed, raw_wav)
            to_48k_mono_pcm(raw_wav, norm_wav)
            pen, rep = score_take(wm, norm_wav, norm_text, max_dur=max_dur)
            print(f"[{bid} try {attempt}] pass={rep['passed']} wer={rep['wer']} dur={rep['dur']}s/{rep['max_dur']}s fillers={rep['fillers']}")
            if best_take is None or pen < best_take[0]:
                best_take = (pen, norm_wav, rep, attempt)
            if rep["passed"]:
                break

        assert best_take is not None
        _, win_wav, win_rep, win_try = best_take
        final_clips.append((win_start, item["text"].strip(), win_wav, win_rep))
        qa_log.append({"id": bid, "winner_try": win_try, "normalized_text": norm_text, **win_rep})

    # Stitch onto exact beats.json timeline (48kHz mono PCM)
    out_samples = bytearray(int(round(total_dur * SR)) * 2)
    srt_lines = []
    cursor_end = 0.0

    for idx, (st, disp_text, wav_path, rep) in enumerate(final_clips, start=1):
        with wave.open(str(wav_path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        dur = len(raw) / 2 / SR
        actual_start = max(st, cursor_end + 0.05) if idx > 1 else st
        if actual_start > st + 0.02:
            print(f"WARNING: beat {idx} nudged +{actual_start - st:.2f}s to avoid overlap (shorten text or raise beat end).")
        s_off = int(round(actual_start * SR)) * 2
        e_off = s_off + len(raw)
        if e_off > len(out_samples):
            out_samples.extend(bytearray(e_off - len(out_samples)))
        out_samples[s_off:e_off] = raw
        cursor_end = actual_start + dur

        srt_lines.append(
            f"{idx}\n{format_srt_ts(actual_start)} --> {format_srt_ts(actual_start + dur)}\n{disp_text}\n"
        )

    master_wav = out_dir / manifest.get("output_wav", "voice_en_v3.wav")
    with wave.open(str(master_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(out_samples)

    srt_path = out_dir / manifest.get("output_srt", "captions_en.srt")
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    qa_path = out_dir / "voice_qa_report.json"
    qa_path.write_text(json.dumps(qa_log, indent=2), encoding="utf-8")
    print(f"Saved -> {master_wav}, {srt_path}, {qa_path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest_json", type=Path)
    ap.add_argument("--beats", type=Path, default=Path("episodes/001-quantum-tunneling.beats.json"))
    ap.add_argument("--out-dir", type=Path, default=Path("/mnt/d/media-jobs/001-quantum-tunneling/voice_v3"))
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--whisper-model", default="small")
    ap.add_argument("--dry-normalize", action="store_true", help="Print normalized TTS text only")
    args = ap.parse_args()

    if args.dry_normalize:
        m = json.loads(args.manifest_json.read_text(encoding="utf-8"))
        for b in m["beats"]:
            print(f"{b['id']}: {normalize_for_tts(b['text'])}")
        return

    run_pipeline(args.manifest_json, args.beats, args.out_dir, args.retries, args.whisper_model)


if __name__ == "__main__":
    main()
