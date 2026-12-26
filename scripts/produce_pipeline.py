"""One-command Phase A episode producer: validate -> render -> composite -> contact sheet -> manifest."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from core.manifest import probe_media, update_state, write_manifest  # noqa: E402
from core.scene_plan import build_composite_plan, load_channel_yaml, load_json, validate_scene_plan  # noqa: E402


def _manim_python() -> str:
    cand = REPO_ROOT / ".venv-manim" / "bin" / "python"
    return str(cand) if cand.is_file() else sys.executable


def _run(cmd: list[str], env: dict[str, str] | None = None) -> None:
    print(">", " ".join(cmd))
    subprocess.run(cmd, check=True, env=env)


def cmd_produce(args: argparse.Namespace) -> None:
    job_dir = Path(args.job_dir).resolve()
    beats_path = Path(args.beats).resolve()
    scene_plan_path = Path(args.scene_plan).resolve()
    channel_yaml = Path(args.channel_yaml).resolve()
    words_path = Path(args.words).resolve() if args.words else (job_dir / "words_en_fixed.json")

    channel_cfg = load_channel_yaml(channel_yaml)
    beats_doc = load_json(beats_path)
    scene_plan = load_json(scene_plan_path)
    words_doc = load_json(words_path) if words_path.is_file() else None

    errors, warnings = validate_scene_plan(scene_plan, beats_doc, channel_cfg)
    for w in warnings:
        print(f"[WARN] {w}")
    if errors:
        update_state(job_dir, "validate", "failed", "; ".join(errors[:5]))
        raise SystemExit("scene_plan validation failed:\n  - " + "\n  - ".join(errors))
    update_state(job_dir, "validate", "ok")

    fmt = scene_plan["format"]
    audio_lib = Path((channel_cfg.get("paths") or {}).get("audio_library", "/mnt/d/media-jobs/_audio-library"))
    res = "640,360" if (args.smoke and fmt == "long") else ("360,640" if args.smoke else ("1920,1080" if fmt == "long" else "1080,1920"))
    fps = "12" if args.smoke else str((channel_cfg.get("profiles") or {}).get(fmt, {}).get("fps", 24))
    cache_dir = job_dir / ("manim_cache_smoke" if args.smoke else "manim_cache_auto")
    out_mp4_name = args.output_name or (f"episode_smoke_{fmt}.mp4" if args.smoke else f"episode_master_{fmt}.mp4")

    env = os.environ.copy()
    env.update({
        "SCENE_PLAN_JSON": str(scene_plan_path),
        "BEATS_JSON": str(beats_path),
        "CHANNEL_YAML": str(channel_yaml),
        "STRICT_LAYOUT": "1" if args.strict_layout else "0",
    })
    if words_path.is_file():
        env["WORDS_JSON"] = str(words_path)

    _run([
        _manim_python(), "-m", "manim", "--disable_caching",
        "-r", res, "--fps", fps,
        "--media_dir", str(cache_dir),
        str(REPO_ROOT / "visuals" / "archetype_renderer.py"),
        "ArchetypeScene",
    ], env=env)
    update_state(job_dir, "render", "ok", f"{res}@{fps}")

    # Locate rendered ArchetypeScene.mp4 reliably
    candidates = sorted(cache_dir.rglob("ArchetypeScene.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        raise FileNotFoundError(f"Rendered ArchetypeScene.mp4 not found under {cache_dir}")
    manim_rel = str(candidates[0].relative_to(job_dir))

    if args.skip_composite:
        print(f"Render complete (--skip-composite): {candidates[0]}")
        return

    cplan = build_composite_plan(
        scene_plan,
        beats_doc,
        channel_cfg,
        manim_video_rel=manim_rel,
        output_rel=out_mp4_name,
        words_doc=words_doc,
        audio_library_dir=audio_lib,
    )
    cplan_path = job_dir / f"composite_plan_{fmt}_auto.json"
    cplan_path.write_text(json.dumps(cplan, indent=2), encoding="utf-8")

    comp_env = os.environ.copy()
    comp_env["DOCKER_MEM"] = args.docker_mem
    _run([
        sys.executable,
        str(REPO_ROOT / "scripts" / "composite_hybrid.py"),
        str(cplan_path),
        "--job-dir", str(job_dir),
        "--audio-lib", str(audio_lib),
    ], env=comp_env)

    master_path = job_dir / out_mp4_name
    probe = probe_media(master_path)
    if not probe.get("exists") or "probe_error" in probe:
        update_state(job_dir, "composite", "failed", str(probe))
        raise SystemExit(f"ffprobe failed on {master_path}: {probe}")
    update_state(job_dir, "composite", "ok", out_mp4_name)

    cs_prefix = job_dir / f"contact_sheet_{fmt}"
    _run([
        _manim_python(),
        str(REPO_ROOT / "scripts" / "make_contact_sheet.py"),
        str(master_path), str(beats_path), str(cs_prefix),
    ])
    update_state(job_dir, "contact_sheet", "ok", f"{cs_prefix.name}.jpg")

    style_ver = str((channel_cfg.get("style_profile") or {}).get("style_version", "unknown"))
    manifest = write_manifest(
        job_dir,
        repo_root=REPO_ROOT,
        channel_yaml=channel_yaml,
        style_version=style_ver,
        fmt=fmt,
        beats_path=beats_path,
        scene_plan_path=scene_plan_path,
        master_path=master_path,
        composite_plan_path=cplan_path,
        contact_sheet_path=Path(f"{cs_prefix}.jpg"),
    )
    update_state(job_dir, "manifest", "ok", manifest.name)
    print(f"DONE: {master_path} | manifest={manifest.name} | contact={cs_prefix.name}.jpg")


def cmd_prune(args: argparse.Namespace) -> None:
    job_dir = Path(args.job_dir).resolve()
    keep = Path(args.keep_master).resolve()
    probe = probe_media(keep)
    if not probe.get("exists") or "probe_error" in probe:
        raise SystemExit(f"Refusing to prune: keep_master not valid ({keep}): {probe}")

    targets: list[Path] = []
    for p in sorted(job_dir.glob("manim_cache*")):
        if p.is_dir():
            targets.append(p)
    for p in sorted(job_dir.glob("episode_master*.mp4")):
        if p.resolve() != keep:
            targets.append(p)

    if not targets:
        print("Nothing to prune.")
        return
    print(f"Keeping verified master: {keep.name}")
    for t in targets:
        print(f"  [{'DELETE' if args.apply else 'DRY-RUN'}] {t.name}")
        if args.apply:
            shutil.rmtree(t) if t.is_dir() else t.unlink()


def _load_env_file(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def cmd_plan_scenes(args: argparse.Namespace) -> None:
    from core.scene_planner import generate_scene_plan, list_available_broll

    _load_env_file(REPO_ROOT / ".env")
    channel_yaml = Path(args.channel_yaml).resolve()
    job_dir = Path(args.job_dir).resolve()
    beats_path = Path(args.beats).resolve()
    script_path = Path(args.script_plan).resolve() if args.script_plan else (job_dir / "script_plan.json")
    out_path = Path(args.out).resolve() if args.out else (job_dir / "scene_plan.json")

    channel_cfg = load_channel_yaml(channel_yaml)
    beats_doc = load_json(beats_path)
    script_plan = load_json(script_path) if script_path.is_file() else None

    fmt = args.format or (script_plan or {}).get("format") or ""
    if fmt not in ("long", "short"):
        total_end = max(float(b["end"]) for b in beats_doc["beats"])
        fmt = "short" if total_end <= 90.0 else "long"

    broll_files = [] if args.no_broll else list_available_broll(job_dir)
    plan, meta = generate_scene_plan(
        beats_doc=beats_doc,
        channel_cfg=channel_cfg,
        fmt=fmt,
        script_plan=script_plan,
        available_broll=broll_files,
        role=args.role,
        channel_slug=str(channel_cfg.get("slug") or channel_yaml.parent.name),
        episode_slug=job_dir.name,
        max_attempts=args.max_attempts,
    )
    out_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    update_state(job_dir, "plan_scenes", "ok", f"{out_path.name} ({meta['provider']}/{meta['model']}, attempt={meta['attempts']})")
    for n in meta.get("sanitize_notes") or []:
        print(f"[SANITIZE] {n}")
    for w in meta.get("warnings") or []:
        print(f"[WARN] {w}")
    print(f"WROTE: {out_path} | format={fmt} | beats={len(plan['beats'])} | broll={len(plan.get('broll') or [])} | provider={meta['provider']}/{meta['model']} (attempts={meta['attempts']})")


def main() -> None:
    ap = argparse.ArgumentParser(description="Automated Phase A episode producer.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("produce", help="Validate, render, composite, contact-sheet, and manifest an episode.")
    p.add_argument("--channel-yaml", required=True)
    p.add_argument("--job-dir", required=True)
    p.add_argument("--beats", required=True)
    p.add_argument("--scene-plan", required=True)
    p.add_argument("--words", default="")
    p.add_argument("--output-name", default="")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--skip-composite", action="store_true")
    p.add_argument("--strict-layout", action="store_true")
    p.add_argument("--docker-mem", default="1536m")
    p.set_defaults(func=cmd_produce)

    pr = sub.add_parser("prune-cache", help="Delete superseded caches/masters after verifying kept MP4.")
    pr.add_argument("--job-dir", required=True)
    pr.add_argument("--keep-master", required=True)
    pr.add_argument("--apply", action="store_true")
    pr.set_defaults(func=cmd_prune)

    ps = sub.add_parser("plan-scenes", help="Generate validated scene_plan.json from beats + script_plan via LLMRouter.")
    ps.add_argument("--channel-yaml", required=True)
    ps.add_argument("--job-dir", required=True)
    ps.add_argument("--beats", required=True)
    ps.add_argument("--script-plan", default="")
    ps.add_argument("--out", default="")
    ps.add_argument("--format", choices=["long", "short", ""], default="")
    ps.add_argument("--role", default="script_writer")
    ps.add_argument("--max-attempts", type=int, default=3)
    ps.add_argument("--no-broll", action="store_true")
    ps.set_defaults(func=cmd_plan_scenes)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
