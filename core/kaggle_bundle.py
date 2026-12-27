import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

from core.config import get_profile, load_channel
from core.critic import resolve_job_dir
from core.llm_router import LLMRouter
from core.packager import rethumb_episode
from core.state_db import init_db, upsert_channel, upsert_episode

DEFAULT_NEG_PROMPT = (
    "text, letters, words, numbers, caption, label, logo, watermark, signature, "
    "blurry, muddy, low contrast, flat diagram, presentation slide, border, frame"
)

GEN_SCRIPT_TEMPLATE = r'''# Notebook B (SDXL Hero Art) — Run on Kaggle GPU (T4) in its OWN session.
# Do NOT mix with qwen-tts in the same Kaggle session (diffusers vs huggingface-hub conflict).
# Outputs: /kaggle/working/hero_art.png and /kaggle/working/hero_alt.png
import json
from pathlib import Path

import torch
from diffusers import DPMSolverMultistepScheduler, StableDiffusionXLPipeline
from PIL import Image

MANIFEST_CANDIDATES = [
    Path("kaggle_manifest.json"),
    Path("/kaggle/working/kaggle_manifest.json"),
    *sorted(Path("/kaggle/input").glob("**/kaggle_manifest.json")),
]
manifest_path = next((p for p in MANIFEST_CANDIDATES if p.is_file()), None)
if manifest_path is None:
    raise FileNotFoundError("kaggle_manifest.json not found in working dir or /kaggle/input")

manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
aspect = str(manifest.get("aspect", "16:9"))
if aspect == "9:16":
    gen_w, gen_h, out_w, out_h = 768, 1344, 1080, 1920
else:
    gen_w, gen_h, out_w, out_h = 1344, 768, 1280, 720
print(f"Loaded manifest: {manifest['channel']}:{manifest['episode']} | aspect={aspect} ({out_w}x{out_h})")

neg = manifest.get("negative_prompt", "")
jobs = [
    ("hero_art.png", manifest["hero_art_prompt"], 42),
    ("hero_alt.png", manifest["hero_alt_prompt"], 77),
]

pipe = StableDiffusionXLPipeline.from_pretrained(
    "stabilityai/stable-diffusion-xl-base-1.0",
    torch_dtype=torch.float16,
    variant="fp16",
    use_safetensors=True,
).to("cuda")
pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config)

out_dir = Path("/kaggle/working")
out_dir.mkdir(parents=True, exist_ok=True)

for fname, prompt, seed in jobs:
    gen = torch.Generator("cuda").manual_seed(seed)
    img = pipe(
        prompt=prompt,
        negative_prompt=neg,
        width=gen_w,
        height=gen_h,
        num_inference_steps=28,
        guidance_scale=7.0,
        generator=gen,
    ).images[0]
    out_path = out_dir / fname
    img.resize((out_w, out_h), Image.Resampling.LANCZOS).save(out_path)
    print(f"Saved {out_path} ({out_path.stat().st_size // 1024} KB)")
'''

VOICE_SCRIPT_TEMPLATE = r'''# Notebook A (Voice + Timestamps) — Run on Kaggle GPU (T4) in its OWN session.
# First cell in Kaggle:
#   !pip install -q "qwen-tts==0.1.1" "transformers==4.57.3" "accelerate==1.12.0" soundfile faster-whisper
# Do NOT install/import diffusers in this session (huggingface-hub pin conflict).
# Outputs: voice_en.wav, words_en.json, words_en_fixed.json, section_timings.json
import inspect
import json
import os
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from faster_whisper import WhisperModel
from qwen_tts import Qwen3TTSModel

MANIFEST_CANDIDATES = [
    Path("kaggle_manifest.json"),
    Path("/kaggle/working/kaggle_manifest.json"),
    *sorted(Path("/kaggle/input").glob("**/kaggle_manifest.json")),
]
manifest_path = next((p for p in MANIFEST_CANDIDATES if p.is_file()), None)
if manifest_path is None:
    raise FileNotFoundError("kaggle_manifest.json not found in working dir or /kaggle/input")

manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
voice_cfg = manifest.get("voice") or {}
speaker = str(voice_cfg.get("speaker", "Aiden"))
tts_mode = str(manifest.get("tts_mode", "sectioned"))
lang_raw = str(manifest.get("language", "en")).lower()
language = "English" if lang_raw.startswith("en") else str(manifest.get("language", "English"))
model_id = os.environ.get("QWEN_TTS_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice")
whisper_model_name = os.environ.get("WHISPER_MODEL", "small")
target_sr = 48000

print(f"Manifest: {manifest['channel']}:{manifest['episode']} | mode={tts_mode} | speaker={speaker}")
print(f"Loading TTS model: {model_id}")

device = "cuda:0" if torch.cuda.is_available() else "cpu"
dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
model = Qwen3TTSModel.from_pretrained(model_id, device_map=device, dtype=dtype)
print("generate_custom_voice sig:", inspect.signature(model.generate_custom_voice))

sections = manifest.get("sections") or []
if tts_mode == "single_take" or not sections:
    jobs = [{
        "id": "full",
        "role": "single_take",
        "beat_ids": [b.get("id", "") for b in (manifest.get("beats") or [])],
        "text": str(manifest.get("narration_full", "")).strip(),
    }]
else:
    jobs = [s for s in sections if str(s.get("text", "")).strip()]

if not jobs:
    raise RuntimeError("No non-empty narration sections found in kaggle_manifest.json")

INSTRUCT_BY_ROLE = {
    "hook": "Clear, intriguing science storyteller with crisp energy and slight suspense.",
    "setup_myth": "Conversational, clear explainer setting up a surprising contrast.",
    "mechanism": "Calm, articulate science explainer with steady pacing and clear emphasis.",
    "proof_history": "Grounded documentary storyteller, crisp pronunciation of dates and names.",
    "payoff_bridge": "Satisfied, confident science explainer bringing the story full circle.",
    "single_take": "Engaging, crisp science explainer with natural pacing and clear pauses.",
}


def to_mono_float(wav) -> np.ndarray:
    arr = np.asarray(wav[0] if isinstance(wav, (list, tuple)) else wav, dtype=np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=0 if arr.shape[0] < arr.shape[-1] else -1)
    return arr.reshape(-1)


def resample_linear(arr: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or len(arr) < 2:
        return arr
    new_len = int(round(len(arr) * (sr_out / sr_in)))
    x_old = np.linspace(0.0, 1.0, len(arr))
    x_new = np.linspace(0.0, 1.0, new_len)
    return np.interp(x_new, x_old, arr).astype(np.float32)


def trim_silence(arr: np.ndarray, sr: int, thresh: float = 0.008, pad_s: float = 0.04) -> np.ndarray:
    idx = np.where(np.abs(arr) > thresh)[0]
    if len(idx) == 0:
        return arr
    pad = int(sr * pad_s)
    return arr[max(0, int(idx[0]) - pad): min(len(arr), int(idx[-1]) + pad)]


chunks = []
timings = []
cursor_s = 0.0

for i, job in enumerate(jobs):
    role = str(job.get("role", "mechanism")).lower()
    instruct = INSTRUCT_BY_ROLE.get(role, INSTRUCT_BY_ROLE["mechanism"])
    print(f"Synthesizing [{i + 1}/{len(jobs)}] {job['id']} ({role}, {len(job['text'].split())} words)...")
    wavs, sr = model.generate_custom_voice(
        text=job["text"],
        language=language,
        speaker=speaker,
        instruct=instruct,
    )
    clip = trim_silence(resample_linear(to_mono_float(wavs), int(sr), target_sr), target_sr)
    peak = float(np.max(np.abs(clip))) if len(clip) else 0.0
    if peak > 0.92:
        clip = clip * (0.92 / peak)

    dur_s = len(clip) / target_sr
    timings.append({
        "id": job["id"],
        "role": role,
        "beat_ids": job.get("beat_ids") or [],
        "start": round(cursor_s, 3),
        "end": round(cursor_s + dur_s, 3),
        "duration": round(dur_s, 3),
    })
    chunks.append(clip)
    cursor_s += dur_s

    if i < len(jobs) - 1:
        pause_s = 0.40 if role == "hook" else 0.26
        chunks.append(np.zeros(int(target_sr * pause_s), dtype=np.float32))
        cursor_s += pause_s

chunks.append(np.zeros(int(target_sr * 0.22), dtype=np.float32))
full_audio = np.concatenate(chunks)
out_dir = Path("/kaggle/working")
out_dir.mkdir(parents=True, exist_ok=True)

wav_path = out_dir / "voice_en.wav"
sf.write(wav_path, full_audio, target_sr, subtype="PCM_16")
timings_path = out_dir / "section_timings.json"
timings_path.write_text(json.dumps(timings, indent=2) + "\n", encoding="utf-8")
total_dur = len(full_audio) / target_sr
print(f"Saved {wav_path} ({total_dur:.2f}s @ {target_sr}Hz) and {timings_path}")

# Word alignment on CPU (avoids cuDNN version friction on Kaggle T4)
print(f"Aligning words with faster-whisper ({whisper_model_name}, cpu/int8)...")
w_model = WhisperModel(whisper_model_name, device="cpu", compute_type="int8")
from math import gcd as _gcd
if target_sr != 16000:
    try:
        from scipy.signal import resample_poly as _resample_poly
        _g = _gcd(int(target_sr), 16000)
        _audio_16k = _resample_poly(full_audio, 16000 // _g, int(target_sr) // _g).astype(np.float32)
    except Exception:
        _n_out = int(round(len(full_audio) * 16000 / float(target_sr)))
        _audio_16k = np.interp(np.linspace(0.0, 1.0, _n_out, endpoint=False), np.linspace(0.0, 1.0, len(full_audio), endpoint=False), full_audio).astype(np.float32)
else:
    _audio_16k = full_audio
_audio_16k = np.ascontiguousarray(_audio_16k, dtype=np.float32)
segs, _info = w_model.transcribe(_audio_16k, language="en" if lang_raw.startswith("en") else None, word_timestamps=True, vad_filter=False)
words = []
text_parts = []
for seg in segs:
    text_parts.append(seg.text.strip())
    for w in seg.words or []:
        tok = w.word.strip()
        if not tok:
            continue
        words.append({
            "word": tok,
            "start": round(float(w.start), 3),
            "end": round(float(w.end), 3),
            "probability": round(float(getattr(w, "probability", 1.0)), 3),
        })

raw_doc = {"duration": round(total_dur, 3), "text": " ".join(text_parts).strip(), "words": words}
words_path = out_dir / "words_en.json"
words_path.write_text(json.dumps(raw_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Saved {words_path} ({len(words)} words)")


# RMS pause-onset fixer (corrects Whisper zero-duration clamped starts after pauses)
def find_onset(t_lo: float, t_hi: float) -> float | None:
    i0 = max(0, int(t_lo * target_sr))
    i1 = min(len(full_audio), int(t_hi * target_sr))
    hop = max(1, int(0.01 * target_sr))
    seg = full_audio[i0:i1]
    n = len(seg) // hop
    if n < 3:
        return None
    rms = np.sqrt(np.mean(seg[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    thresh = max(0.012, 0.14 * float(np.percentile(rms, 90)))
    for k in range(n - 1):
        if rms[k] >= thresh and rms[k + 1] >= thresh:
            return t_lo + k * 0.01
    return None


fixed_words = [dict(w) for w in words]
adjusted = 0
for i, w in enumerate(fixed_words):
    dur = float(w["end"]) - float(w["start"])
    prev_end = float(fixed_words[i - 1]["end"]) if i > 0 else 0.0
    gap = float(w["start"]) - prev_end
    if dur < 0.08 and gap >= 0.25:
        onset = find_onset(prev_end + 0.04, float(w["end"]) + 0.02)
        if onset is None:
            new_start = max(prev_end + 0.04, float(w["start"]) - min(0.35, gap * 0.6))
        else:
            new_start = max(prev_end + 0.03, min(onset, float(w["start"]) - 0.10))
        if new_start < float(w["start"]) - 0.02:
            w["start"] = round(new_start, 3)
            if float(w["end"]) - float(w["start"]) < 0.08:
                nxt = float(fixed_words[i + 1]["start"]) if i + 1 < len(fixed_words) else total_dur
                w["end"] = round(min(nxt, float(w["start"]) + 0.12), 3)
            adjusted += 1

fixed_doc = {**raw_doc, "words": fixed_words}
fixed_path = out_dir / "words_en_fixed.json"
fixed_path.write_text(json.dumps(fixed_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Saved {fixed_path} (adjusted {adjusted} paused word onset(s))")
'''

KAGGLE_README_TEMPLATE = """# Kaggle GPU Workflow (Run in 2 Separate Notebooks)

1. **Notebook A — Voice + Word Timestamps (`generate_voice_tts.py`)**
   - Cell 1: `!pip install -q "qwen-tts==0.1.1" "transformers==4.57.3" "accelerate==1.12.0" soundfile faster-whisper`
   - Cell 2: run `generate_voice_tts.py` with `kaggle_manifest.json` attached.
   - Outputs: `voice_en.wav`, `words_en.json`, `words_en_fixed.json`, `section_timings.json`.

2. **Notebook B — SDXL Hero Art (`generate_hero_art.py`)**
   - Run in a fresh Kaggle GPU session (avoids `diffusers` vs `huggingface-hub 0.36.2` conflict).
   - Outputs: `hero_art.png`, `hero_alt.png`.

Download outputs to `D:\\Downloads` and run:
`python3 scripts/studio_cli.py import-kaggle --channel <ch> --slug <ep> --from-dir /mnt/d/Downloads`
"""


def _build_resolved_sections(plan: dict[str, Any]) -> list[dict[str, Any]]:
    beats = plan.get("beats") or []
    beat_map = {str(b.get("id", "")).strip(): b for b in beats if str(b.get("id", "")).strip()}
    raw_sections = plan.get("sections") or []
    resolved: list[dict[str, Any]] = []
    if raw_sections:
        for sec in raw_sections:
            b_ids = [str(x).strip() for x in (sec.get("beat_ids") or []) if str(x).strip() in beat_map]
            text = " ".join(str(beat_map[bid].get("narration", "")).strip() for bid in b_ids).strip()
            if not text:
                continue
            resolved.append({
                "id": str(sec.get("id", f"s{len(resolved) + 1:02d}")),
                "role": str(sec.get("role", "mechanism")),
                "target_s": int(sec.get("target_s", 0) or 0),
                "beat_ids": b_ids,
                "text": text,
            })
    if not resolved:
        full_text = str(plan.get("narration_full", "")).strip()
        if full_text:
            resolved.append({
                "id": "full",
                "role": "single_take",
                "target_s": 0,
                "beat_ids": [str(b.get("id", "")).strip() for b in beats],
                "text": full_text,
            })
    return resolved


def _generate_hero_prompts(
    ch: dict[str, Any],
    plan: dict[str, Any],
    aspect: str,
    channel_slug: str,
    episode_slug: str,
    db_path: Path,
) -> tuple[str, str, str]:
    router = LLMRouter(db_path=db_path)
    composition_note = (
        "focal subject positioned in the UPPER-MIDDLE band with clean dark negative space at the BOTTOM third for vertical captions"
        if aspect == "9:16"
        else "focal subject positioned RIGHT-OF-CENTER with clean dark negative space on the LEFT third for bold overlay text"
    )
    sys_prompt = (
        f"You are the Thumbnail Art Director for YouTube channel '{ch['name']}' (niche: {ch['niche']}).\n"
        f"Write TWO vivid, photorealistic/3D-cinematic, TEXT-FREE {aspect} image prompts for SDXL:\n"
        f"1. `hero_art_prompt`: the core reveal/payoff visual, {composition_note}.\n"
        "2. `hero_alt_prompt`: a contrasting 'before/problem/wrong-way' visual for a split contrast layout, "
        "strong central silhouette, high contrast.\n"
        "Rules: NO text, NO letters, NO numbers, NO diagrams, NO borders, NO watermarks.\n"
        "Respond with ONLY a single valid JSON object:\n"
        '{"hero_art_prompt": "...", "hero_alt_prompt": "..."}'
    )
    ctx = {
        "title_ideas": plan.get("title_ideas") or [],
        "hook": plan.get("hook", ""),
        "narration_full": str(plan.get("narration_full", ""))[:1200],
    }
    res = router.complete(
        "seo_and_titles",
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": json.dumps(ctx, ensure_ascii=False)},
        ],
        channel_slug=channel_slug,
        episode_slug=episode_slug,
        temperature=0.55,
        expect_json=True,
        required_keys=("hero_art_prompt", "hero_alt_prompt"),
    )
    j = res["json"]
    return (
        str(j["hero_art_prompt"]).strip(),
        str(j["hero_alt_prompt"]).strip(),
        f"{res['provider']}/{res['model']}",
    )


def export_kaggle_bundle(
    channel_slug: str,
    episode_slug: str,
    *,
    fmt: str = "",
    regen_prompts: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = init_db(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)

    job_dir, _stage = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)
    plan_path = job_dir / "script_plan.json"
    if not plan_path.is_file():
        raise FileNotFoundError(f"Missing {plan_path} — run `plan-script` or `carve-short` first.")

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    active_fmt = fmt or str(plan.get("format") or plan.get("format_source") or "long")
    profile = get_profile(ch, active_fmt)
    meta_path = job_dir / "package" / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}

    hero_prompt = "" if regen_prompts else str(meta.get("hero_art_prompt", "")).strip()
    alt_prompt = "" if regen_prompts else str(meta.get("hero_alt_prompt", "")).strip()
    prompt_source = "metadata.json"

    if not hero_prompt or not alt_prompt:
        gen_hero, gen_alt, prompt_source = _generate_hero_prompts(
            ch, plan, profile["aspect"], channel_slug, episode_slug, db
        )
        hero_prompt = hero_prompt or gen_hero
        alt_prompt = alt_prompt or gen_alt
        if meta_path.is_file():
            meta["hero_art_prompt"] = hero_prompt
            meta["hero_alt_prompt"] = alt_prompt
            meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    resolved_sections = _build_resolved_sections(plan)
    manifest = {
        "schema_version": int(plan.get("schema_version", 1)),
        "channel": channel_slug,
        "episode": episode_slug,
        "format": active_fmt,
        "aspect": profile["aspect"],
        "width": profile["width"],
        "height": profile["height"],
        "language": str(ch.get("language", "en")),
        "target_duration_s": int(profile["target_duration_s"]),
        "tts_mode": profile["tts_mode"],
        "voice": profile["voice"],
        "title": (meta.get("titles") or plan.get("title_ideas") or [episode_slug])[0],
        "narration_full": str(plan.get("narration_full", "")).strip(),
        "sections": resolved_sections,
        "beats": plan.get("beats") or [],
        "hero_art_prompt": hero_prompt,
        "hero_alt_prompt": alt_prompt,
        "negative_prompt": DEFAULT_NEG_PROMPT,
        "expected_outputs": [
            "voice_en.wav",
            "words_en.json",
            "words_en_fixed.json",
            "section_timings.json",
            "hero_art.png",
            "hero_alt.png",
        ],
    }

    bundle_dir = job_dir / "kaggle_bundle"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = bundle_dir / "kaggle_manifest.json"
    art_script_path = bundle_dir / "generate_hero_art.py"
    voice_script_path = bundle_dir / "generate_voice_tts.py"
    readme_path = bundle_dir / "README_KAGGLE.md"

    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    art_script_path.write_text(GEN_SCRIPT_TEMPLATE, encoding="utf-8")
    voice_script_path.write_text(VOICE_SCRIPT_TEMPLATE, encoding="utf-8")
    readme_path.write_text(KAGGLE_README_TEMPLATE, encoding="utf-8")

    return {
        "bundle_dir": str(bundle_dir),
        "format": active_fmt,
        "tts_mode": profile["tts_mode"],
        "sections_count": len(resolved_sections),
        "manifest_path": str(manifest_path),
        "script_path": str(art_script_path),
        "voice_script_path": str(voice_script_path),
        "readme_path": str(readme_path),
        "prompt_source": prompt_source,
        "hero_art_prompt": hero_prompt,
        "hero_alt_prompt": alt_prompt,
    }


def _is_wanted_asset(name: str) -> bool:
    low = name.lower()
    if low in ("hero_art.png", "hero_art.jpg", "hero_alt.png", "hero_alt.jpg"):
        return True
    if low == "section_timings.json":
        return True
    if low.startswith("voice") and low.endswith(".wav"):
        return True
    if low.startswith("words") and low.endswith(".json"):
        return True
    if low.startswith("captions") and low.endswith((".srt", ".ass")):
        return True
    return False


def _clear_sibling_ext(job_dir: Path, filename: str) -> None:
    p = Path(filename)
    stem = p.stem.lower()
    if stem in ("hero_art", "hero_alt"):
        for ext in (".png", ".jpg", ".jpeg"):
            cand = job_dir / f"{stem}{ext}"
            if cand.is_file() and cand.name.lower() != filename.lower():
                cand.unlink()


def import_kaggle_bundle(
    channel_slug: str,
    episode_slug: str,
    *,
    zip_path: str = "",
    from_dir: str = "",
    run_rethumb: bool = False,
    hero_shift: float = 160.0,
    left_fx: float = 50.0,
    right_fx: float = 50.0,
    db_path: Path | None = None,
) -> dict[str, Any]:
    if bool(zip_path) == bool(from_dir):
        raise ValueError("Pass exactly one of --zip or --from-dir.")

    db = init_db(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)
    job_dir, cur_stage = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)
    job_dir.mkdir(parents=True, exist_ok=True)

    imported: list[str] = []
    if zip_path:
        zp = Path(zip_path)
        if not zp.is_file():
            raise FileNotFoundError(f"Zip not found: {zp}")
        with zipfile.ZipFile(zp, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                base = Path(info.filename).name
                if not _is_wanted_asset(base):
                    continue
                _clear_sibling_ext(job_dir, base)
                dest = job_dir / base
                with zf.open(info, "r") as src, dest.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                imported.append(base)
    else:
        src_dir = Path(from_dir)
        if not src_dir.is_dir():
            raise FileNotFoundError(f"Directory not found: {src_dir}")
        for f in sorted(src_dir.iterdir()):
            if not f.is_file() or not _is_wanted_asset(f.name):
                continue
            _clear_sibling_ext(job_dir, f.name)
            shutil.copy2(f, job_dir / f.name)
            imported.append(f.name)

    if not imported:
        raise RuntimeError(
            "No matching assets (hero_art/hero_alt/voice*.wav/words*.json/section_timings.json/captions*) found."
        )

    got_wav = any(n.lower().endswith(".wav") for n in imported)
    keep_stages = ("mastered", "packaged", "uploaded", "analyzed")
    new_stage = cur_stage if cur_stage in keep_stages else ("voiced" if got_wav else (cur_stage or "scripted"))

    artifacts: dict[str, str] = {}
    for n in imported:
        low = n.lower()
        if low.startswith("hero_art."):
            artifacts["hero_art"] = n
        elif low.startswith("hero_alt."):
            artifacts["hero_alt"] = n
        elif low == "section_timings.json":
            artifacts["section_timings"] = n
        elif low.endswith(".wav"):
            artifacts["voice_wav"] = n
        elif low.startswith("words") and low.endswith("_fixed.json"):
            artifacts["words_fixed_json"] = n
        elif low.startswith("words") and low.endswith(".json"):
            artifacts["words_json"] = n

    upsert_episode(
        channel_slug,
        episode_slug,
        stage=new_stage,
        job_dir=str(job_dir),
        artifacts=artifacts,
        db_path=db,
    )

    rethumb_out = None
    if run_rethumb and (job_dir / "package" / "metadata.json").is_file():
        rethumb_out = rethumb_episode(
            channel_slug,
            episode_slug,
            hero_shift=hero_shift,
            left_fx=left_fx,
            right_fx=right_fx,
            db_path=db,
        )

    return {
        "job_dir": str(job_dir),
        "imported": imported,
        "stage": new_stage,
        "rethumb": rethumb_out,
    }


def _kaggle_auth_ready() -> tuple[bool, str]:
    import os
    cred_path = Path.home() / ".kaggle" / "kaggle.json"
    if cred_path.is_file():
        return True, str(cred_path)
    token_path = Path.home() / ".kaggle" / "access_token"
    if token_path.is_file() and token_path.read_text(encoding="utf-8").strip():
        return True, str(token_path)
    if os.environ.get("KAGGLE_API_TOKEN"):
        return True, "env:KAGGLE_API_TOKEN"
    if os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY"):
        return True, "env:KAGGLE_USERNAME/KAGGLE_KEY"
    return False, f"Missing {cred_path}, {token_path}, or KAGGLE_* env vars."


def _kaggle_cli_cmd() -> list[str]:
    import shutil, sys
    exe = shutil.which("kaggle")
    if exe:
        return [exe]
    return [sys.executable, "-m", "kaggle"]


_KAGGLE_WRAPPER_PY = """import os
import shutil
import subprocess
import sys
from pathlib import Path

WORK = Path("/kaggle/working") if Path("/kaggle/working").is_dir() else Path.cwd()
WORK.mkdir(parents=True, exist_ok=True)
INPUT_ROOT = Path("/kaggle/input")

def find_file(name: str) -> Path:
    for base in (WORK, Path.cwd()):
        cand = base / name
        if cand.is_file():
            return cand
    if INPUT_ROOT.is_dir():
        matches = sorted(INPUT_ROOT.rglob(name))
        if matches:
            return matches[0]
    found = sorted(str(x) for x in INPUT_ROOT.rglob("*"))[:50] if INPUT_ROOT.is_dir() else []
    raise FileNotFoundError(f"{name} not found in {WORK} or /kaggle/input. Saw: {found}")

def sh(cmd: list[str], *, check: bool = True) -> int:
    print(f"[run_bundle] $ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=str(WORK), check=False)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command failed (rc={proc.returncode}): {' '.join(cmd)}")
    return proc.returncode

manifest_src = find_file("kaggle_manifest.json")
tts_src = find_file("generate_voice_tts.py")
art_src = find_file("generate_hero_art.py")

if manifest_src.resolve() != (WORK / "kaggle_manifest.json").resolve():
    shutil.copy2(manifest_src, WORK / "kaggle_manifest.json")

# Step 1: Notebook A (Qwen3-TTS + Faster-Whisper) in isolated child process
print("[run_bundle] === Step 1/2: Voice TTS + Timestamps ===", flush=True)
sh([
    sys.executable, "-m", "pip", "install", "-q",
    "qwen-tts==0.1.1", "transformers==4.57.3", "accelerate==1.12.0",
    "soundfile", "faster-whisper",
])
sh([sys.executable, str(tts_src)])

# Step 2: Notebook B (SDXL Hero Art) in a fresh process (VRAM freed after Step 1)
print("[run_bundle] === Step 2/2: SDXL Hero Art ===", flush=True)
probe_rc = sh([
    sys.executable, "-c",
    "from diffusers import DPMSolverMultistepScheduler, StableDiffusionXLPipeline; from PIL import Image; print('diffusers probe OK')",
], check=False)
upgraded_art = False
if probe_rc != 0:
    print("[run_bundle] diffusers probe failed; upgrading art stack...", flush=True)
    sh([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "transformers", "diffusers", "huggingface-hub", "accelerate", "pillow"])
    upgraded_art = True

art_rc = sh([sys.executable, str(art_src)], check=False)
if art_rc != 0 and not upgraded_art:
    print("[run_bundle] hero art failed under qwen-tts pins; upgrading art stack & retrying once...", flush=True)
    sh([sys.executable, "-m", "pip", "install", "-q", "--upgrade", "transformers", "diffusers", "huggingface-hub", "accelerate", "pillow"])
    sh([sys.executable, str(art_src)])
elif art_rc != 0:
    raise RuntimeError(f"generate_hero_art.py failed (rc={art_rc}) even after upgrading art stack")

outputs = sorted(x.name for x in WORK.iterdir() if x.is_file())
print(f"[run_bundle] DONE. Working dir files: {outputs}", flush=True)
"""


def run_kaggle_job(
    channel_slug: str,
    episode_slug: str,
    *,
    fmt: str = "long",
    dataset_slug: str = "",
    kernel_slug: str = "",
    poll_interval_s: int = 30,
    timeout_s: int = 3600,
    dry_run: bool = False,
    skip_import: bool = False,
    run_rethumb: bool = False,
    update_dataset: bool = False,
    no_push: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    import json, os, re, subprocess, time

    def _log(msg: str) -> None:
        print(f"[run-kaggle {time.strftime('%H:%M:%S')}] {msg}", flush=True)

    db = init_db(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)
    job_dir, _ = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)
    bundle_dir = job_dir / "kaggle_bundle"
    kernel_dir = job_dir / "kaggle_kernel"

    if not bundle_dir.is_dir() and not dry_run:
        export_kaggle_bundle(channel_slug, episode_slug, fmt=fmt, db_path=db)

    safe_slug = re.sub(r"[^a-z0-9-]+", "-", f"{channel_slug}-{episode_slug}".lower()).strip("-")
    ds_slug = dataset_slug or f"{safe_slug}-bundle"
    kn_slug = kernel_slug or f"{safe_slug}-runner"

    auth_ok, auth_src = _kaggle_auth_ready()
    out_dir = job_dir / "kaggle_out"

    # Syntax-check generated wrapper locally every time
    compile(_KAGGLE_WRAPPER_PY, "run_bundle.py", "exec")

    plan = {
        "channel": channel_slug,
        "episode": episode_slug,
        "format": fmt,
        "bundle_dir": str(bundle_dir),
        "kernel_dir": str(kernel_dir),
        "dataset_slug": ds_slug,
        "kernel_slug": kn_slug,
        "out_dir": str(out_dir),
        "auth_ready": auth_ok,
        "auth_source": auth_src,
    }
    if dry_run:
        plan["status"] = "dry_run"
        return plan

    if not auth_ok:
        raise RuntimeError(f"Kaggle auth not configured: {auth_src}")

    cli = _kaggle_cli_cmd()
    probe = subprocess.run(cli + ["--version"], capture_output=True, text=True, check=False)
    if probe.returncode != 0:
        raise RuntimeError(f"Kaggle CLI unavailable ({probe.stderr.strip() or probe.stdout.strip()}). Install `kaggle` in .venv.")

    username = os.environ.get("KAGGLE_USERNAME", "")
    cred_file = Path.home() / ".kaggle" / "kaggle.json"
    if not username and cred_file.is_file():
        username = str(json.loads(cred_file.read_text(encoding="utf-8")).get("username", "")).strip()
    if not username:
        probe_user = subprocess.run(cli + ["config", "view"], capture_output=True, text=True, check=False)
        for line in (probe_user.stdout or "").splitlines():
            if "username" in line.lower() and ":" in line:
                val = line.split(":", 1)[1].strip()
                if val and val.lower() not in ("none", "null"):
                    username = val
                    break
    if not username:
        raise RuntimeError("Set KAGGLE_USERNAME (or add username to ~/.kaggle/kaggle.json) for dataset/kernel refs.")

    dataset_ref = f"{username}/{ds_slug}"
    kernel_ref = f"{username}/{kn_slug}"

    def _run(args: list[str], cwd: Path) -> str:
        proc = subprocess.run(cli + args, cwd=str(cwd), capture_output=True, text=True, check=False)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if proc.returncode != 0:
            raise RuntimeError(f"kaggle {' '.join(args)} failed (rc={proc.returncode}): {out}")
        return out

    # Clean stray kernel metadata from bundle_dir so the dataset stays pure
    stray_km = bundle_dir / "kernel-metadata.json"
    if stray_km.is_file():
        stray_km.unlink()

    ds_meta = bundle_dir / "dataset-metadata.json"
    ds_meta.write_text(json.dumps({
        "title": ds_slug,
        "id": dataset_ref,
        "licenses": [{"name": "CC0-1.0"}],
    }, indent=2) + "\n", encoding="utf-8")

    # Stage wrapper + metadata inside dedicated kernel_dir
    kernel_dir.mkdir(parents=True, exist_ok=True)
    (kernel_dir / "run_bundle.py").write_text(_KAGGLE_WRAPPER_PY, encoding="utf-8")
    (kernel_dir / "kernel-metadata.json").write_text(json.dumps({
        "id": kernel_ref,
        "title": kn_slug,
        "code_file": "run_bundle.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": True,
        "enable_tpu": False,
        "enable_internet": True,
        "keywords": [],
        "dataset_sources": [dataset_ref],
        "competition_sources": [],
        "kernel_sources": [],
        "model_sources": [],
        "machine_shape": "NvidiaTeslaT4",
    }, indent=2) + "\n", encoding="utf-8")

    def _is_transient_net_err(msg: str) -> bool:
        m = msg.lower()
        return any(tok in m for tok in (
            "errno -3",
            "temporary failure in name resolution",
            "nameresolutionerror",
            "max retries exceeded",
            "connection aborted",
            "connection reset",
            "remote end closed",
            "timed out",
            "502",
            "503",
            "504",
        ))

    if no_push:
        _log(f"re-attaching to existing kernel {kernel_ref} (skipping dataset/kernel push)...")
    else:
        # 1/4 Dataset create or skip/version
        ds_ready = False
        try:
            ds_status = _run(["datasets", "status", dataset_ref], bundle_dir).lower()
            ds_ready = "ready" in ds_status
            _log(f"dataset {dataset_ref}: {ds_status}")
        except RuntimeError:
            _log(f"creating dataset {dataset_ref}...")
            _run(["datasets", "create", "-p", ".", "--dir-mode", "zip"], bundle_dir)
            ds_ready = True

        if ds_ready and update_dataset:
            _log(f"updating dataset {dataset_ref}...")
            _run(["datasets", "version", "-p", ".", "-m", f"update {episode_slug}", "--dir-mode", "zip"], bundle_dir)

        # 2/4 Push kernel
        _log(f"pushing kernel {kernel_ref} (run_bundle.py: TTS + SDXL)...")
        push_out = _run(["kernels", "push", "-p", "."], kernel_dir)
        _log(push_out.replace("\n", " | "))

    # 3/4 Poll status with live progress + transient network/DNS retry
    start_ts = time.monotonic()
    deadline = start_ts + timeout_s
    last_status = ""
    net_errs = 0
    while True:
        elapsed = int(time.monotonic() - start_ts)
        try:
            status_out = _run(["kernels", "status", kernel_ref], kernel_dir)
            net_errs = 0
        except RuntimeError as exc:
            if _is_transient_net_err(str(exc)) and net_errs < 20 and time.monotonic() < deadline:
                net_errs += 1
                first_line = str(exc).splitlines()[0][:180]
                _log(f"poll {elapsed}s -> transient net/DNS error ({net_errs}/20), retrying: {first_line}")
                time.sleep(max(5, poll_interval_s))
                continue
            raise

        low = status_out.lower()
        _log(f"poll {elapsed}s -> {status_out.replace(chr(10), ' ')}")
        last_status = low
        if "complete" in low:
            break
        if any(tok in low for tok in ("error", "failed", "cancel")):
            out_dir.mkdir(parents=True, exist_ok=True)
            logs_tail = ""
            try:
                logs_tail = _run(["kernels", "logs", kernel_ref], kernel_dir)[-2500:]
            except RuntimeError as log_exc:
                logs_tail = f"(could not fetch logs: {log_exc})"
            raise RuntimeError(f"Kaggle kernel {kernel_ref} failed: {status_out}\n--- kernel logs (tail) ---\n{logs_tail}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out after {timeout_s}s waiting for {kernel_ref} (last: {status_out})")
        time.sleep(max(5, poll_interval_s))

    # 4/4 Download (with retry) & import
    out_dir.mkdir(parents=True, exist_ok=True)
    _log(f"downloading outputs -> {out_dir}")
    for attempt in range(1, 5):
        try:
            _run(["kernels", "output", kernel_ref, "-p", str(out_dir)], kernel_dir)
            break
        except RuntimeError as exc:
            if _is_transient_net_err(str(exc)) and attempt < 4:
                _log(f"download attempt {attempt}/4 hit transient net/DNS error, retrying in 15s...")
                time.sleep(15)
                continue
            raise

    imported = None
    if not skip_import:
        _log("importing assets into job_dir...")
        imported = import_kaggle_bundle(
            channel_slug,
            episode_slug,
            from_dir=str(out_dir),
            run_rethumb=run_rethumb,
            db_path=db,
        )

    return {
        **plan,
        "dataset_ref": dataset_ref,
        "kernel_ref": kernel_ref,
        "status": last_status,
        "imported": imported,
    }
