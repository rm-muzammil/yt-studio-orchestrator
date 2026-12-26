import json
from pathlib import Path
from typing import Any

from core.config import STUDIO_ROOT, get_profile, load_channel
from core.critic import resolve_job_dir
from core.llm_router import LLMRouter
from core.state_db import init_db, upsert_channel, upsert_episode
from core.thumb_renderer import build_thumb_html, render_html_to_png


def _unescape_text(val: Any) -> str:
    return str(val or "").replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t").strip()


def _fmt_yt_ts(sec: float) -> str:
    total = max(0, int(sec))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _build_chapters(
    job_dir: Path, episode_slug: str, plan: dict[str, Any] | None, target_dur_s: int
) -> tuple[list[dict[str, str]], str]:
    beats_candidates = [job_dir / "beats.json", STUDIO_ROOT / "episodes" / f"{episode_slug}.beats.json"]
    beats_file = next((p for p in beats_candidates if p.is_file()), None)

    raw_beats: list[tuple[float, str]] = []
    source = "none"
    if beats_file:
        doc = json.loads(beats_file.read_text(encoding="utf-8"))
        for b in doc.get("beats") or []:
            lbl = str(b.get("title") or b.get("id") or "Section").strip().title()
            raw_beats.append((float(b.get("start", 0.0)), lbl))
        source = f"exact:{beats_file.name}"
    elif plan and (plan.get("beats") or []):
        beats = plan["beats"]
        counts = [max(4, len(str(b.get("narration", "")).split())) for b in beats]
        total_w = sum(counts)
        cur = 0.0
        for b, wc in zip(beats, counts):
            lbl = str(b.get("title") or b.get("id") or "Section").strip().title()
            raw_beats.append((cur, lbl))
            cur += target_dur_s * (wc / total_w)
        source = "estimated_from_script"

    grouped: list[dict[str, str]] = []
    last_t = -999.0
    for t, lbl in raw_beats:
        if not grouped:
            grouped.append({"time": "0:00", "label": lbl})
            last_t = 0.0
        elif t - last_t >= 10.0:
            grouped.append({"time": _fmt_yt_ts(t), "label": lbl})
            last_t = t
    if len(grouped) < 3:
        return [], source
    return grouped, source


def _auto_find_hero(job_dir: Path, explicit: str, names: tuple[str, ...] = ("hero_art.jpg", "hero_art.png", "hero_bg.jpg", "hero_bg.png", "hero.jpg", "hero.png")) -> str:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise FileNotFoundError(f"Explicit hero image not found: {p}")
        return str(p.resolve())
    cands = [job_dir / name for name in names if (job_dir / name).is_file()]
    if cands:
        cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return str(cands[0].resolve())
    return ""


def _render_set(
    pkg_dir: Path,
    concepts: list[dict[str, Any]],
    ch: dict[str, Any],
    *,
    hero_left: str,
    hero_right: str,
    focus_x: float,
    focus_y: float,
    hero_shift: float = 160.0,
    left_fx: float = 64.0,
    right_fx: float = 50.0,
    no_render: bool,
) -> tuple[list[dict[str, str]], str]:
    layouts = ("dramatic_hero", "zoom_callout", "split_contrast")
    out: list[dict[str, str]] = []
    engine = "skipped"
    for idx in range(3):
        c = dict(concepts[idx]) if idx < len(concepts) else {}
        c["layout"] = layouts[idx]
        html_path = pkg_dir / f"thumb_v{idx + 1}.html"
        png_path = pkg_dir / f"thumb_v{idx + 1}.png"
        html_path.write_text(
            build_thumb_html(
                c, ch,
                hero_left=(hero_right if (layouts[idx] != 'split_contrast' and hero_right) else hero_left),
                hero_right=hero_right,
                focus_x=focus_x, focus_y=focus_y,
                hero_shift=hero_shift, left_fx=left_fx, right_fx=right_fx,
            ),
            encoding="utf-8",
        )
        if no_render:
            engine = "html_only"
            out.append({"layout": layouts[idx], "html": html_path.name, "png": ""})
        else:
            engine = render_html_to_png(html_path, png_path)
            out.append({
                "layout": layouts[idx],
                "html": html_path.name,
                "png": png_path.name if engine != "html_only" else "",
            })
    return out, engine


def rethumb_episode(
    channel_slug: str,
    episode_slug: str,
    *,
    hero_left: str = "",
    hero_right: str = "",
    focus_x: float = 62.0,
    focus_y: float = 50.0,
    hero_shift: float = 160.0,
    left_fx: float = 64.0,
    right_fx: float = 50.0,
    no_render: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Re-render 3 visual-first thumbnails from existing metadata.json with ZERO LLM calls."""
    db = init_db(db_path)
    ch = load_channel(channel_slug)
    job_dir, _stage = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)
    pkg_dir = job_dir / "package"
    meta_path = pkg_dir / "metadata.json"
    if not meta_path.is_file():
        raise FileNotFoundError(f"Missing {meta_path}. Run `package` first.")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    resolved_right = _auto_find_hero(job_dir, hero_right)
    resolved_left = _auto_find_hero(job_dir, hero_left, ("hero_alt.jpg", "hero_alt.png")) or resolved_right

    if not resolved_left:
        print(
            "[thumb] WARNING: no hero_art.png/hero_bg.png supplied — using procedural SVG backdrop. "
            "Drop a real text-free 1280x720 image and re-run `rethumb` for YouTube-ready results."
        )

    thumbs, engine = _render_set(
        pkg_dir,
        meta.get("thumb_concepts") or [],
        ch,
        hero_left=resolved_left,
        hero_right=resolved_right,
        focus_x=focus_x,
        focus_y=focus_y,
        hero_shift=hero_shift,
        left_fx=left_fx,
        right_fx=right_fx,
        no_render=no_render,
    )
    meta["render_engine"] = engine
    meta["thumbnails"] = thumbs
    meta["hero_left"] = resolved_left
    meta["hero_right"] = resolved_right
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"package_dir": str(pkg_dir), "render_engine": engine, "hero_left": resolved_left, "hero_right": resolved_right, "thumbnails": thumbs}


def package_episode(
    channel_slug: str,
    episode_slug: str,
    *,
    hero_frame: str = "",
    hero_right: str = "",
    focus_x: float = 62.0,
    focus_y: float = 48.0,
    hero_shift: float = 160.0,
    left_fx: float = 64.0,
    right_fx: float = 50.0,
    fmt: str = "",
    no_render: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = init_db(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)

    job_dir, cur_stage = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)
    plan_path = job_dir / "script_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.is_file() else None

    active_fmt = fmt or str((plan or {}).get("format") or (plan or {}).get("format_source") or "long")
    profile = get_profile(ch, active_fmt)
    aspect = profile["aspect"]
    hero_layout = (
        "centered in the upper-middle frame with clean dark negative space along the bottom third"
        if active_fmt == "short"
        else "positioned right-of-center with clean dark negative space on the left"
    )
    target_dur = int(profile["target_duration_s"])
    if active_fmt == "short":
        chapters, ch_source = [], "skipped_short"
    else:
        chapters, ch_source = _build_chapters(job_dir, episode_slug, plan, target_dur)

    if plan:
        source_ctx = f"Script plan:\n{json.dumps(plan, ensure_ascii=False)}"
    else:
        beats_file = STUDIO_ROOT / "episodes" / f"{episode_slug}.beats.json"
        if not beats_file.is_file():
            raise FileNotFoundError(f"Neither {plan_path} nor {beats_file} found.")
        source_ctx = f"Episode beats:\n{beats_file.read_text(encoding='utf-8')}"

    kids_rule = (
        "This video is Made for Kids: use warm, honest, non-scary titles/thumbnails and leave pinned_comment empty."
        if ch.get("made_for_kids")
        else "Keep titles punchy (< 65 chars), curiosity-driven, and strictly truthful."
    )
    sys_prompt = (
        f"You are the YouTube Packaging Strategist for '{ch['name']}' (niche: {ch['niche']}).\n"
        f"{kids_rule}\n"
        "IMPORTANT: Thumbnail text must be 2-3 ultra-punchy words (NOT repeating the title). "
        f"Include a vivid, TEXT-FREE {aspect} image-generation prompt (`hero_art_prompt`) for a dramatic focal subject {hero_layout}.\n"
        "Respond with ONLY a single valid JSON object matching this exact schema:\n"
        "{\n"
        '  "titles": ["option 1", "option 2", "option 3", "option 4"],\n'
        '  "description_hook": "2-3 crisp opening lines (use plain spaces/newlines, no literal backslash-n)",\n'
        '  "tags": ["tag1", "tag2", "tag3"],\n'
        '  "hashtags": ["#Tag1", "#Tag2", "#Tag3"],\n'
        '  "pinned_comment": "question to spark discussion (or empty string if made for kids)",\n'
        '  "shorts_caption": "short vertical caption under 120 chars",\n'
        f'  "hero_art_prompt": "cinematic {aspect} illustration prompt, vivid focal subject {hero_layout}, dramatic lighting, NO text, NO letters, NO watermark",\n'
        '  "thumb_concepts": [\n'
        '    {"layout": "dramatic_hero", "short_words": "2-3 WORDS"},\n'
        '    {"layout": "zoom_callout", "short_words": "2 WORDS"},\n'
        '    {"layout": "split_contrast", "short_words": "2 WORDS", "left_label": "1-WORD", "right_label": "1-WORD"}\n'
        "  ]\n"
        "}"
    )

    router = LLMRouter(db_path=db)
    res = router.complete(
        "seo_and_titles",
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": source_ctx},
        ],
        channel_slug=channel_slug,
        episode_slug=episode_slug,
        temperature=0.5,
        max_tokens=6144,
        timeout=90,
        expect_json=True,
        required_keys=("titles", "description_hook", "tags", "pinned_comment", "shorts_caption", "thumb_concepts"),
    )
    meta = res["json"]
    meta["description_hook"] = _unescape_text(meta.get("description_hook"))
    meta["pinned_comment"] = _unescape_text(meta.get("pinned_comment"))
    meta["shorts_caption"] = _unescape_text(meta.get("shorts_caption"))

    pkg_dir = job_dir / "package"
    pkg_dir.mkdir(parents=True, exist_ok=True)

    desc_lines = [meta["description_hook"]]
    if chapters:
        desc_lines += ["", "Chapters:"] + [f"{c['time']} {c['label']}" for c in chapters]
    hashtags = [str(h) for h in (meta.get("hashtags") or []) if str(h).strip()]
    if hashtags:
        desc_lines += ["", " ".join(hashtags[:5])]
    (pkg_dir / "description.txt").write_text("\n".join(desc_lines).strip() + "\n", encoding="utf-8")

    resolved_left = _auto_find_hero(job_dir, hero_frame)
    resolved_right = str(Path(hero_right).resolve()) if hero_right and Path(hero_right).is_file() else ""
    if not resolved_left:
        print(
            "[thumb] WARNING: no hero_art.png/hero_bg.png supplied — using procedural SVG backdrop. "
            "Generate hero_art.png with `hero_art_prompt` (Kaggle GPU or image tool) and run `rethumb`."
        )

    thumb_outputs, render_engine = _render_set(
        pkg_dir,
        meta.get("thumb_concepts") or [],
        ch,
        hero_left=resolved_left,
        hero_right=resolved_right,
        focus_x=focus_x,
        focus_y=focus_y,
        hero_shift=hero_shift,
        left_fx=left_fx,
        right_fx=right_fx,
        no_render=no_render,
    )

    full_meta = {
        "channel": channel_slug,
        "episode": episode_slug,
        "format": active_fmt,
        "aspect": aspect,
        "provider": res["provider"],
        "model": res["model"],
        "made_for_kids": bool(ch.get("made_for_kids")),
        "chapters_source": ch_source,
        "chapters": chapters,
        "render_engine": render_engine,
        "hero_left": resolved_left,
        "hero_right": resolved_right,
        "thumbnails": thumb_outputs,
        **meta,
    }
    (pkg_dir / "metadata.json").write_text(json.dumps(full_meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    new_stage = "packaged" if cur_stage in ("mastered", "packaged") else (cur_stage or "scripted")
    upsert_episode(
        channel_slug,
        episode_slug,
        title=(meta.get("titles") or [""])[0],
        stage=new_stage,
        job_dir=str(job_dir),
        artifacts={
            "package_dir": "package",
            "metadata_json": "package/metadata.json",
            "chapters_source": ch_source,
            "thumb_engine": render_engine,
        },
        db_path=db,
    )
    return {"package_dir": str(pkg_dir), "metadata": full_meta}
