import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

from core.config import load_channel
from core.critic import resolve_job_dir
from core.llm_router import LLMRouter
from core.packager import rethumb_episode
from core.state_db import init_db, upsert_channel, upsert_episode

DEFAULT_NEG_PROMPT = (
    "text, letters, words, numbers, caption, label, logo, watermark, signature, "
    "blurry, muddy, low contrast, flat diagram, presentation slide, border, frame"
)

GEN_SCRIPT_TEMPLATE = r'''# Run on Kaggle GPU (T4) after attaching/uploading kaggle_manifest.json
# Outputs: /kaggle/working/hero_art.png and /kaggle/working/hero_alt.png (1280x720)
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
print(f"Loaded manifest: {manifest['channel']}:{manifest['episode']}")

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
        width=1344,
        height=768,
        num_inference_steps=28,
        guidance_scale=7.0,
        generator=gen,
    ).images[0]
    out_path = out_dir / fname
    img.resize((1280, 720), Image.Resampling.LANCZOS).save(out_path)
    print(f"Saved {out_path} ({out_path.stat().st_size // 1024} KB)")
'''


def _generate_hero_prompts(
    ch: dict[str, Any],
    plan: dict[str, Any],
    channel_slug: str,
    episode_slug: str,
    db_path: Path,
) -> tuple[str, str, str]:
    router = LLMRouter(db_path=db_path)
    sys_prompt = (
        f"You are the Thumbnail Art Director for YouTube channel '{ch['name']}' (niche: {ch['niche']}).\n"
        "Write TWO vivid, photorealistic/3D-cinematic, TEXT-FREE 16:9 image prompts for SDXL:\n"
        "1. `hero_art_prompt`: the core reveal/payoff visual, focal subject positioned RIGHT-OF-CENTER "
        "with clean dark negative space on the LEFT third for bold overlay text.\n"
        "2. `hero_alt_prompt`: a contrasting 'before/problem/wrong-way' visual for a 50/50 split thumbnail, "
        "strong central-left silhouette, high contrast.\n"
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
    regen_prompts: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = init_db(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)

    job_dir, _stage = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)
    plan_path = job_dir / "script_plan.json"
    if not plan_path.is_file():
        raise FileNotFoundError(f"Missing {plan_path} — run `plan-script` first.")

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    meta_path = job_dir / "package" / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}

    hero_prompt = "" if regen_prompts else str(meta.get("hero_art_prompt", "")).strip()
    alt_prompt = "" if regen_prompts else str(meta.get("hero_alt_prompt", "")).strip()
    prompt_source = "metadata.json"

    if not hero_prompt or not alt_prompt:
        gen_hero, gen_alt, prompt_source = _generate_hero_prompts(ch, plan, channel_slug, episode_slug, db)
        hero_prompt = hero_prompt or gen_hero
        alt_prompt = alt_prompt or gen_alt
        if meta_path.is_file():
            meta["hero_art_prompt"] = hero_prompt
            meta["hero_alt_prompt"] = alt_prompt
            meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    manifest = {
        "channel": channel_slug,
        "episode": episode_slug,
        "language": str(ch.get("language", "en")),
        "target_duration_s": int(ch.get("target_duration_s", 60)),
        "title": (meta.get("titles") or plan.get("title_ideas") or [episode_slug])[0],
        "narration_full": str(plan.get("narration_full", "")).strip(),
        "beats": plan.get("beats") or [],
        "hero_art_prompt": hero_prompt,
        "hero_alt_prompt": alt_prompt,
        "negative_prompt": DEFAULT_NEG_PROMPT,
        "expected_outputs": ["voice_en.wav", "words_en.json", "hero_art.png", "hero_alt.png"],
    }

    bundle_dir = job_dir / "kaggle_bundle"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = bundle_dir / "kaggle_manifest.json"
    script_path = bundle_dir / "generate_hero_art.py"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    script_path.write_text(GEN_SCRIPT_TEMPLATE, encoding="utf-8")

    return {
        "bundle_dir": str(bundle_dir),
        "manifest_path": str(manifest_path),
        "script_path": str(script_path),
        "prompt_source": prompt_source,
        "hero_art_prompt": hero_prompt,
        "hero_alt_prompt": alt_prompt,
    }


def _is_wanted_asset(name: str) -> bool:
    low = name.lower()
    if low in ("hero_art.png", "hero_art.jpg", "hero_alt.png", "hero_alt.jpg"):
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
        raise RuntimeError("No matching assets (hero_art/hero_alt/voice*.wav/words*.json/captions*) found.")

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
        elif low.endswith(".wav"):
            artifacts["voice_wav"] = n
        elif low.endswith(".json"):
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
