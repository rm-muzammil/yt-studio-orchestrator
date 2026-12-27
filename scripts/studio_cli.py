import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.analytics import (
    analyze_episode,
    fetch_analytics_api,
    format_learnings_block,
    import_analytics,
    load_learnings,
)
from core.config import get_profile, list_channels, load_channel
from core.critic import check_script, resolve_job_dir
from core.editorial_queue import judge_queue
from core.kaggle_bundle import export_kaggle_bundle, import_kaggle_bundle
from core.llm_router import LLMRouter
from core.packager import package_episode, rethumb_episode
from core.state_db import connect, get_summary, init_db, upsert_channel, upsert_episode
from core.topic_scout import list_queue, scout_topics
from core.uploader import upload_episode
from core.youtube_auth import authorize_channel
from scripts.discover_free_models import discover


def _slugify_part(text: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", text.lower().strip()).strip("-")
    return clean or "short"


def cmd_init(_args) -> None:
    db_path = init_db()
    channels = list_channels()
    for ch in channels:
        upsert_channel(ch, db_path=db_path)
    print(f"DB ready: {db_path}")
    print(f"Registered {len(channels)} channel(s): {[c['slug'] for c in channels]}")


def cmd_seed_ep1(_args) -> None:
    db_path = init_db()
    ch = load_channel("ilm-decode")
    upsert_channel(ch, db_path=db_path)
    ep_id = upsert_episode(
        "ilm-decode",
        "001-quantum-tunneling",
        title="How Quantum Tunneling Stores Your Photos",
        topic="Quantum tunneling in NAND flash memory",
        stage="mastered",
        fmt="long",
        job_dir="/mnt/d/media-jobs/001-quantum-tunneling",
        artifacts={
            "voice_wav": "voice_en_v4_aiden.wav",
            "words_json": "words_en_v4.json",
            "captions_ass": "captions_en_v4_karaoke.ass",
            "master_mp4": "episode_master_v8_aiden.mp4",
        },
        db_path=db_path,
    )
    print(f"Seeded {ep_id} at stage=mastered")


def cmd_status(_args) -> None:
    db_path = init_db()
    s = get_summary(db_path=db_path)
    print(f"DB: {db_path}")
    print("\n=== CHANNELS ===")
    if not s["channels"]:
        print("  (none - run `studio_cli.py init`)")
    for c in s["channels"]:
        kids = "kids=YES" if c["made_for_kids"] else "kids=no"
        print(f"  {c['slug']:<16} niche={c['niche']:<20} renderer={c['renderer']:<16} {kids}")

    print("\n=== EPISODES ===")
    if not s["episodes"]:
        print("  (none)")
    for e in s["episodes"]:
        fmt = e.get("format") or "long"
        parent = f" parent={e['parent_episode_id']}" if e.get("parent_episode_id") else ""
        vid = f" yt={e['youtube_video_id']}" if e["youtube_video_id"] else ""
        print(f"  {e['id']:<44} [{fmt:<5}] stage={e['stage']:<9}{vid}{parent} {e['title']}")

    print("\n=== LLM CALLS ===")
    if not s["llm_calls"]:
        print("  (no calls logged yet)")
    for r in s["llm_calls"]:
        print(
            f"  {r['provider']:<12} status={r['status']:<9} count={r['cnt']:<4} "
            f"prompt_tok={r['p_tok']} comp_tok={r['c_tok']}"
        )


def cmd_plan_script(args) -> None:
    db_path = init_db()
    ch = load_channel(args.channel)
    upsert_channel(ch, db_path=db_path)
    fmt = args.format
    profile = get_profile(ch, fmt)
    short_profile = get_profile(ch, "short")

    dur = args.duration or int(profile["target_duration_s"])
    if args.duration:
        min_w, max_w = max(40, int(dur * 2.1)), max(80, int(dur * 3.0))
    else:
        min_w, max_w = profile["word_range"]
    target_w = (min_w + max_w) // 2

    rules = "\n".join(f"- {r}" for r in ch.get("style_rules", []))
    learnings = format_learnings_block(args.channel)
    safety = (
        "STRICT MADE-FOR-KIDS SAFETY: keep every word, analogy, and visual 100% suitable for children."
        if ch.get("made_for_kids")
        else "Keep facts accurate, engaging, and free of sensationalized misinformation."
    )

    if fmt == "long":
        schema_block = (
            "{\n"
            '  "title_ideas": ["...", "...", "..."],\n'
            '  "hook": "first 2-3 punchy spoken sentences establishing stakes + curiosity gap",\n'
            '  "hook_meta": {\n'
            '    "pattern": "paradox_stakes|mystery_reveal|myth_reversal",\n'
            '    "open_loop": "exact unanswered question created in the first 8s",\n'
            '    "why_watch_line": "explicit reason/payoff promised within the first 15s"\n'
            "  },\n"
            '  "sections": [\n'
            '    {"id": "s01_hook", "role": "hook", "target_s": 22, "beat_ids": ["b01", "b02"]},\n'
            '    {"id": "s02_myth", "role": "setup_myth", "target_s": 45, "beat_ids": ["b03", "b04"]},\n'
            '    {"id": "s03_mech", "role": "mechanism", "target_s": 95, "beat_ids": ["b05", "b06", "b07", "b08"]},\n'
            '    {"id": "s04_proof", "role": "proof_history", "target_s": 68, "beat_ids": ["b09", "b10", "b11"]},\n'
            '    {"id": "s05_payoff", "role": "payoff_bridge", "target_s": 40, "beat_ids": ["b12", "b13"]}\n'
            "  ],\n"
            '  "beats": [\n'
            '    {"id": "b01", "section_id": "s01_hook", "title": "SHORT TITLE", "subtitle": "short subtitle", '
            '"narration": "exact sentence(s) from narration_full", '
            '"visual_directive": "REQUIRED concrete Manim/diagram or scene action (never empty)", '
            '"broll_query": "stock/SDXL concept or empty string", '
            '"sfx_intent": "riser|impact|transition|reveal|click|resolve"}\n'
            "  ],\n"
            '  "shorts_cuts": [\n'
            '    {"id": "short-01", "slug_suffix": "s1-short-angle", '
            '"angle": "one punchy standalone revelation", '
            '"hook_override": "standalone 1-sentence 0-3s Shorts hook with high stakes", '
            '"reuse_beat_ids": ["b05", "b06", "b09"], '
            '"loop_tail": "1 crisp closing line looping cleanly back to hook_override", '
            '"title_idea": "punchy Shorts title under 65 chars", '
            '"cta_mode": "related_video_bridge"}\n'
            "  ],\n"
            '  "description": "hook-first YouTube description",\n'
            '  "tags": ["tag1", "tag2", "tag3"]\n'
            "}"
        )
        req_keys = (
            "title_ideas", "hook", "hook_meta", "sections",
            "beats", "shorts_cuts", "description", "tags",
        )
        user_prompt = (
            f"Write a {dur}-second ({round(dur / 60, 1)}-minute) 16:9 science explainer about: {args.topic}\n"
            f"WORD COUNT: strictly between {min_w} and {max_w} spoken words (target ~{target_w} words) "
            "across 13-18 beats grouped into the 5 required sections.\n"
            "CRITICAL HOOK RULE: Do NOT start with a bare analogy or filler ('hey guys', 'welcome back', 'in this video'). "
            "Open with real stakes/paradox/mystery + a clear why-watch promise inside 15 seconds.\n"
            "CRITICAL VISUAL RULE: Every single beat MUST have a non-empty, concrete `visual_directive`.\n"
            f"CRITICAL SHORTS RULE: Include 1-2 `shorts_cuts[]` recipes. Each Short's combined words "
            f"(`hook_override` + reused beats + `loop_tail`) MUST stay between {short_profile['word_range'][0]} "
            f"and {short_profile['word_range'][1]} words so it lands cleanly under 60 seconds.\n"
            "Return ALL top-level keys (do NOT nest beats inside sections)."
        )
    else:
        schema_block = (
            "{\n"
            '  "title_ideas": ["...", "...", "..."],\n'
            '  "hook": "first 1-2 punchy spoken sentences with stakes + open loop",\n'
            '  "hook_meta": {\n'
            '    "pattern": "paradox_stakes|mystery_reveal|myth_reversal",\n'
            '    "open_loop": "exact curiosity gap opened in 0-3s",\n'
            '    "why_watch_line": "payoff promised immediately"\n'
            "  },\n"
            '  "sections": [\n'
            '    {"id": "s01_hook", "role": "hook", "target_s": 8, "beat_ids": ["b01"]},\n'
            '    {"id": "s02_mech", "role": "mechanism", "target_s": 32, "beat_ids": ["b02", "b03", "b04", "b05"]},\n'
            '    {"id": "s03_loop", "role": "payoff_bridge", "target_s": 12, "beat_ids": ["b06"]}\n'
            "  ],\n"
            '  "beats": [\n'
            '    {"id": "b01", "section_id": "s01_hook", "title": "SHORT TITLE", "subtitle": "short subtitle", '
            '"narration": "exact sentence(s)", '
            '"visual_directive": "REQUIRED concrete 9:16 vertical visual action", '
            '"broll_query": "", '
            '"sfx_intent": "riser|impact|transition|reveal|click|resolve"}\n'
            "  ],\n"
            '  "description": "hook-first Shorts description",\n'
            '  "tags": ["tag1", "tag2", "tag3"]\n'
            "}"
        )
        req_keys = ("title_ideas", "hook", "hook_meta", "sections", "beats", "description", "tags")
        user_prompt = (
            f"Write a {dur}-second 9:16 vertical Short about: {args.topic}\n"
            f"WORD COUNT: strictly between {min_w} and {max_w} spoken words (target ~{target_w} words) across 6-8 beats.\n"
            "Open with immediate stakes/paradox in 0-3s, keep every beat's `visual_directive` non-empty, "
            "and end on a crisp line that loops cleanly back into the opening."
        )

    system_prompt = (
        f"You are the head scriptwriter for the YouTube channel '{ch['name']}' "
        f"(niche: {ch['niche']}, audience: {ch.get('audience', 'general')}, "
        f"language: {ch.get('language', 'en')}, format: {fmt} {profile['aspect']}).\n"
        f"Renderer pipeline: {ch.get('renderer', 'manim_explainer')}.\n"
        f"Style rules:\n{rules}\n"
        + (f"{learnings}\n" if learnings else "")
        + f"{safety}\n"
        "Respond with ONLY a single valid JSON object matching this exact schema:\n"
        + schema_block
    )

    job_dir = Path(ch["paths"]["job_root"]) / args.slug
    if args.dry_run:
        print(f"DRY RUN -> would write {job_dir / 'script_plan.json'} (format={fmt}, target={dur}s, words={min_w}-{max_w})")
        print("--- SYSTEM ---\n" + system_prompt)
        print("--- USER ---\n" + user_prompt)
        return

    router = LLMRouter(db_path=db_path)
    res = router.complete(
        "script_writer",
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        channel_slug=args.channel,
        episode_slug=args.slug,
        max_tokens=8192,
        timeout=120,
        expect_json=True,
        required_keys=req_keys,
    )

    plan_doc = dict(res["json"])

    def _join_beats(doc: dict) -> str:
        return " ".join(
            str(b.get("narration", "")).strip() for b in (doc.get("beats") or [])
        ).strip()

    joined = _join_beats(plan_doc)
    wc = len(joined.split()) if joined else 0
    if joined and wc < min_w:
        expand_msg = (
            f"Your draft came in at {wc} spoken words, below the minimum {min_w} words "
            f"(required range: {min_w}-{max_w}, target ~{target_w}).\n"
            f"Expand the mechanism/proof beats (preserving factual accuracy, strong hook, "
            f"and non-empty visual_directive on every beat) so total narration reaches "
            f"{target_w} words without padding or filler.\n"
            + (
                f"Keep each shorts_cuts[] combined length strictly within "
                f"{short_profile['word_range'][0]}-{short_profile['word_range'][1]} words.\n"
                if fmt == "long"
                else ""
            )
            + "Return ONLY the full revised JSON object matching the exact schema.\n\n"
            + f"Draft JSON:\n{json.dumps(plan_doc, indent=2, ensure_ascii=False)}"
        )
        try:
            retry_res = router.complete(
                "script_writer",
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": expand_msg},
                ],
                channel_slug=args.channel,
                episode_slug=args.slug,
                temperature=0.4,
                max_tokens=8192,
                timeout=120,
                expect_json=True,
                required_keys=req_keys,
            )
            retry_doc = dict(retry_res["json"])
            retry_joined = _join_beats(retry_doc)
            retry_wc = len(retry_joined.split()) if retry_joined else 0
            if retry_joined and wc < retry_wc <= max_w:
                print(f"Auto-expand retry accepted: {wc}w -> {retry_wc}w (target {min_w}-{max_w})")
                plan_doc = retry_doc
                joined = retry_joined
                res = retry_res
            else:
                print(f"Auto-expand retry skipped: {wc}w -> {retry_wc}w (outside improvement bounds)")
        except Exception as exc:
            print(f"Auto-expand retry failed ({exc}); keeping {wc}w draft.")

    plan_doc["schema_version"] = 2
    if fmt == "long":
        plan_doc["format_source"] = "long"
    else:
        plan_doc["format"] = "short"

    # Always derive narration_full from beats so narration and beats never drift
    if joined:
        plan_doc["narration_full"] = joined

    job_dir.mkdir(parents=True, exist_ok=True)
    plan_path = job_dir / "script_plan.json"
    plan_path.write_text(json.dumps(plan_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    title = (plan_doc.get("title_ideas") or [args.topic])[0]
    wc = len(str(plan_doc.get("narration_full", "")).split())
    upsert_episode(
        args.channel,
        args.slug,
        title=title,
        topic=args.topic,
        stage="scripted",
        fmt=fmt,
        job_dir=str(job_dir),
        artifacts={
            "script_plan": "script_plan.json",
            "schema_version": 2,
            "word_count": wc,
            "llm_provider": res["provider"],
            "llm_model": res["model"],
        },
        db_path=db_path,
    )
    print(f"Saved -> {plan_path} (format={fmt}, via {res['provider']}/{res['model']}, {res['latency_ms']} ms)")
    print(f"Top title: {title}")
    print(
        f"Words: {wc} | Beats: {len(plan_doc.get('beats') or [])} "
        f"| Sections: {len(plan_doc.get('sections') or [])} "
        f"| Shorts cuts: {len(plan_doc.get('shorts_cuts') or [])}"
    )
    print("Next step: run `qa` before voicing.")


def cmd_carve_short(args) -> None:
    db_path = init_db()
    ch = load_channel(args.channel)
    upsert_channel(ch, db_path=db_path)

    parent_dir, _stage = resolve_job_dir(ch, args.channel, args.slug, db_path=db_path)
    plan_path = parent_dir / "script_plan.json"
    if not plan_path.is_file():
        raise FileNotFoundError(f"Missing parent {plan_path}")

    parent = json.loads(plan_path.read_text(encoding="utf-8"))
    cuts = parent.get("shorts_cuts") or []
    if not cuts:
        raise RuntimeError(f"No shorts_cuts[] found in {plan_path}")

    if args.cut_id:
        selected = [c for c in cuts if str(c.get("id", "")) == args.cut_id]
        if not selected:
            avail = [c.get("id") for c in cuts]
            raise ValueError(f"cut_id {args.cut_id!r} not found. Available: {avail}")
    else:
        selected = cuts

    beat_map = {str(b.get("id", "")).strip(): b for b in (parent.get("beats") or [])}
    parent_ep_id = f"{args.channel}:{args.slug}"
    with connect(db_path) as conn:
        row = conn.execute("SELECT youtube_video_id, title FROM episodes WHERE id = ?", (parent_ep_id,)).fetchone()
    parent_yt_id = str(row["youtube_video_id"]) if row and row["youtube_video_id"] else ""
    parent_title = str(row["title"]) if row and row["title"] else (parent.get("title_ideas") or [args.slug])[0]

    for cut in selected:
        cid = str(cut.get("id", "short-01"))
        suffix = _slugify_part(str(cut.get("slug_suffix", cid)))
        child_slug = f"{args.slug}-{suffix}"
        child_dir = Path(ch["paths"]["job_root"]) / child_slug

        reuse_ids = [str(x).strip() for x in (cut.get("reuse_beat_ids") or [])]
        missing = [x for x in reuse_ids if x not in beat_map]
        if missing:
            raise ValueError(f"Short cut {cid} references missing parent beat(s): {missing}")

        hook_ov = str(cut.get("hook_override", "")).strip()
        loop_tail = str(cut.get("loop_tail", "")).strip()
        if not hook_ov or not loop_tail:
            raise ValueError(f"Short cut {cid} must have both hook_override and loop_tail.")

        angle_txt = str(cut.get("angle", "")).strip()
        if ":" in angle_txt:
            head = angle_txt.split(":", 1)[0].strip()
            hook_sub = head if 8 <= len(head) <= 44 else ""
        else:
            hook_sub = ""
        if not hook_sub:
            raw_sub = str(cut.get("title_idea") or angle_txt).strip()
            hook_sub = (
                raw_sub[:48].rsplit(" ", 1)[0].rstrip(" ,;:-") or raw_sub[:48]
                if len(raw_sub) > 48
                else raw_sub
            )
        s_beats = [{
            "id": "b01",
            "section_id": "s01_hook",
            "title": "HOOK",
            "subtitle": hook_sub,
            "narration": hook_ov,
            "visual_directive": (
                f"[9:16 HOOK] Tight vertical opener framing the paradox visually "
                f"(distinct establishing shot for '{angle_txt}' - kinetic hook caption + high-contrast hero subject, "
                f"before cutting into the detailed diagram in b02)."
            ),
            "broll_query": "",
            "sfx_intent": "impact",
        }]
        body_ids = []
        for idx, bid in enumerate(reuse_ids, start=2):
            src_b = beat_map[bid]
            new_id = f"b{idx:02d}"
            body_ids.append(new_id)
            s_beats.append({
                "id": new_id,
                "section_id": "s02_body",
                "source_parent_beat_id": bid,
                "title": str(src_b.get("title", "")),
                "subtitle": str(src_b.get("subtitle", "")),
                "narration": str(src_b.get("narration", "")).strip(),
                "visual_directive": str(src_b.get("visual_directive", "")).strip(),
                "broll_query": str(src_b.get("broll_query", "")),
                "sfx_intent": str(src_b.get("sfx_intent", "transition")),
            })
        loop_id = f"b{len(s_beats) + 1:02d}"
        s_beats.append({
            "id": loop_id,
            "section_id": "s03_loop",
            "title": "PAYOFF",
            "subtitle": "Full Explainer Linked Below",
            "narration": loop_tail,
            "visual_directive": f"[9:16 LOOP] Tie back visually to opening frame of b01 ({cut.get('angle', '')})",
            "broll_query": "",
            "sfx_intent": "resolve",
        })

        narration_full = " ".join(b["narration"] for b in s_beats).strip()
        wc = len(narration_full.split())
        title = str(cut.get("title_idea") or cut.get("angle") or parent_title).strip()[:95]
        link_line = (
            f"Watch the full breakdown: https://youtu.be/{parent_yt_id}"
            if parent_yt_id
            else f"Full breakdown on {ch['name']} (link via Studio Related Video after publishing)."
        )

        child_plan = {
            "schema_version": 2,
            "format": "short",
            "parent_episode_id": parent_ep_id,
            "parent_job_dir": str(parent_dir),
            "source_cut_id": cid,
            "title_ideas": [title, str(cut.get("angle", title)), parent_title],
            "hook": hook_ov,
            "hook_meta": {
                "pattern": "short_open_loop",
                "open_loop": str(cut.get("angle", "")).strip(),
                "why_watch_line": hook_ov,
            },
            "sections": [
                {"id": "s01_hook", "role": "hook", "target_s": 6, "beat_ids": ["b01"]},
                {"id": "s02_body", "role": "mechanism", "target_s": 36, "beat_ids": body_ids},
                {"id": "s03_loop", "role": "payoff_bridge", "target_s": 8, "beat_ids": [loop_id]},
            ],
            "narration_full": narration_full,
            "beats": s_beats,
            "description": f"{hook_ov}\n\n{link_line}\n\n#Shorts #Science #IlmDecode",
            "tags": list(dict.fromkeys(["shorts", *(parent.get("tags") or [])[:12]])),
        }

        child_dir.mkdir(parents=True, exist_ok=True)
        out_path = child_dir / "script_plan.json"
        out_path.write_text(json.dumps(child_plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        upsert_episode(
            args.channel,
            child_slug,
            title=title,
            topic=str(cut.get("angle", parent_title)),
            stage="scripted",
            fmt="short",
            parent_episode_id=parent_ep_id,
            job_dir=str(child_dir),
            artifacts={
                "script_plan": "script_plan.json",
                "source_cut_id": cid,
                "word_count": wc,
            },
            db_path=db_path,
        )
        print(f"Carved {child_slug} ({cid}) -> {out_path} | {wc} words (~{round(wc / 2.65, 1)}s)")
        print("  Reminder: after uploading both videos, link the parent inside YouTube Studio's Related Video picker.")


def cmd_qa(args) -> None:
    out = check_script(args.channel, args.slug, fmt=args.format)
    rep = out["report"]
    c = rep["critic"]
    loc = rep["local_checks"]
    print(f"Saved -> {out['path']} (format={rep.get('format', 'long')}, via {rep['provider']}/{rep['model']})")
    print(f"Verdict: {c['verdict'].upper()} | Score: {c['score']}/100 | Words: {loc['word_count']} (~{loc['estimated_duration_s']}s)")
    if loc.get("hard_failures"):
        print("Hard gate failures:")
        for hf in loc["hard_failures"]:
            print(f"  [FAIL] {hf}")
    if loc.get("local_warnings"):
        print("Local warnings:", "; ".join(loc["local_warnings"]))
    if loc.get("shorts_summary"):
        print("Shorts cuts:", json.dumps(loc["shorts_summary"]))
    print("Summary:", c["summary"])
    for iss in c.get("issues") or []:
        print(f"  [{iss.get('severity', '?')}] {iss.get('beat_id', 'global')}: {iss.get('problem', '')}")
        if iss.get("suggested_fix"):
            print(f"      fix -> {iss['suggested_fix']}")


def cmd_scout(args) -> None:
    out = scout_topics(args.channel, seed=args.seed, count=args.count)
    print(f"Scouted {len(out['topics'])} topic(s) | signals={out['source']} | via {out['provider']}/{out['model']}")
    for t in out["topics"]:
        print(f"  [{t['score']:>3}] {t['slug']} — {t['topic']}")
        print(f"        hook: {t['hook_angle']}")


def cmd_queue(args) -> None:
    rows = list_queue(args.channel, limit=args.limit)
    if not rows:
        print(f"No queued topics for '{args.channel}'. Run `scout` first.")
        return
    for r in rows:
        print(f"  #{r['id']} [{r['score']:>3}] ({r['status']}, {r['source']}) {r['slug']} — {r['topic']}")


def cmd_judge_queue(args: argparse.Namespace) -> None:
    id_list: list[int] | None = None
    if args.ids.strip():
        id_list = [int(part.strip()) for part in args.ids.split(",") if part.strip()]
    summary = judge_queue(
        args.channel,
        limit=args.limit,
        ids=id_list,
        apply=args.apply,
        force=args.force,
        use_search=not args.no_search,
        sleep_s=args.sleep,
        persist=not args.no_persist,
    )
    mode = "APPLY" if summary["apply"] else "PREVIEW"
    print(
        f"[{mode}] evaluated={summary['evaluated']} "
        f"already_judged={summary['skipped_already_judged']} "
        f"counts={summary['counts']}"
    )
    for item in summary["items"]:
        if item["decision"] == "ERROR":
            print(f"  #{item['id']} [ERROR] {item['orig_slug']} -> {item['error']}")
            continue
        slug_disp = (
            item["orig_slug"]
            if item["orig_slug"] == item["final_slug"]
            else f"{item['orig_slug']} -> {item['final_slug']}"
        )
        print(
            f"  #{item['id']} [{item['decision']:<6}] "
            f"{item['orig_score']:>3}->{item['final_score']:>3} "
            f"rounds={item['iterations']} sim={item['max_similarity']:.2f} "
            f"risk={item['policy_risk']} synth={item['contains_synthetic_media']} "
            f"| {slug_disp}"
        )
        if item["orig_topic"] != item["final_topic"]:
            print(f"      BEFORE: {item['orig_topic']}")
            print(f"      AFTER : {item['final_topic']}")
        for r in item["reasons"][:2]:
            print(f"      - {r}")
    if not summary["apply"] and summary["evaluated"] > 0:
        print("Preview only: topic_queue was not modified. Re-run with --apply to save.")


def cmd_package(args) -> None:
    out = package_episode(
        args.channel,
        args.slug,
        hero_frame=args.hero_frame,
        fmt=args.format,
        no_render=args.no_render,
    )
    m = out["metadata"]
    print(f"Packaged -> {out['package_dir']} (via {m['provider']}/{m['model']})")
    print(f"Chapters source: {m['chapters_source']} ({len(m['chapters'])} chapters)")
    print(f"Thumb renderer: {m['render_engine']}")
    print("Titles:")
    for t in m.get("titles") or []:
        print(f"  - {t}")
    print("Thumbnails:", m["thumbnails"])


def cmd_auth(args) -> None:
    tok = authorize_channel(args.channel, force_reauth=args.force)
    print(f"Saved OAuth token -> {tok}")


def cmd_upload(args) -> None:
    out = upload_episode(
        args.channel,
        args.slug,
        video_path=args.video,
        title_index=args.title_index,
        thumb_index=args.thumb_index,
        privacy=args.privacy,
        confirm_public=args.confirm_public,
        publish_at=args.publish_at,
        upload_captions=args.captions,
        contains_synthetic_media=args.synthetic_media,
        dry_run=args.dry_run,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))


def cmd_judge_episode(args) -> None:
    from core.editorial_judge import (
        DEFAULT_MIN_SCORE,
        DEFAULT_SIMILARITY_LIMIT,
        evaluate_topic,
    )
    from core.llm_router import LLMRouter
    from core.scheduler import evaluate_release_mode, get_publishing_config
    from core.state_db import connect, init_db
    from core.topic_scout import _gather_signals

    db = init_db()
    ch = load_channel(args.channel)
    pub_cfg = get_publishing_config(ch)
    min_score = int(pub_cfg["publishing"].get("min_worthiness_score", DEFAULT_MIN_SCORE))
    sim_limit = float(pub_cfg["policy"].get("max_similarity", DEFAULT_SIMILARITY_LIMIT))

    with connect(db) as conn:
        row = conn.execute(
            """
            SELECT id, episode_slug, title, topic, format, stage, job_dir, parent_episode_id
            FROM episodes
            WHERE channel_slug = ? AND episode_slug = ?
            """,
            (args.channel, args.slug),
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Episode '{args.channel}:{args.slug}' not found in DB.")
        ep_id = str(row["id"])
        ep_slug = str(row["episode_slug"])
        parent_id = str(row["parent_episode_id"] or "")
        companions = conn.execute(
            """
            SELECT id, episode_slug FROM episodes
            WHERE channel_slug = ? AND (id = ? OR parent_episode_id = ?)
            """,
            (args.channel, parent_id, ep_id),
        ).fetchall()

    exclude_refs: set[str] = {ep_id, ep_slug}
    for comp in companions:
        exclude_refs.add(str(comp["id"]))
        exclude_refs.add(str(comp["episode_slug"]))

    job_dir = Path(str(row["job_dir"] or ""))
    has_master = job_dir.is_dir() and bool(list(job_dir.glob("episode_master*.mp4")))
    has_pkg = job_dir.is_dir() and (job_dir / "package" / "metadata.json").is_file()
    if not args.allow_unpackaged and (not has_master or not has_pkg):
        out = {
            "episode_id": ep_id,
            "gate": "gate2_schedule",
            "decision": "BLOCKED",
            "reason": f"Missing required packaged assets (has_master={has_master}, has_package_metadata={has_pkg}).",
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return

    qa_path = job_dir / "qa_report.json" if job_dir.is_dir() else None
    if qa_path and qa_path.is_file():
        qa_doc = json.loads(qa_path.read_text(encoding="utf-8"))
        hard_fails = list((qa_doc.get("local_checks") or {}).get("hard_failures") or [])
        if hard_fails:
            out = {
                "episode_id": ep_id,
                "gate": "gate2_schedule",
                "decision": "BLOCKED",
                "reason": f"QA hard failures present: {hard_fails}",
            }
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return

    plan_path = job_dir / "script_plan.json" if job_dir.is_dir() else None
    plan_doc: dict[str, object] = {}
    if plan_path and plan_path.is_file():
        loaded = json.loads(plan_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            plan_doc = loaded

    titles_raw = plan_doc.get("title_ideas")
    first_title = str(titles_raw[0]) if isinstance(titles_raw, list) and titles_raw else ""
    topic_text = str(row["title"] or first_title or row["topic"] or ep_slug).strip()
    hook_text = str(plan_doc.get("hook") or "").strip()

    verdict = evaluate_topic(
        channel_cfg=ch,
        topic_slug=ep_slug,
        topic=topic_text,
        hook_angle=hook_text,
        episode_id=ep_id,
        gate="gate2_schedule",
        visual_style=str(ch.get("renderer") or "manim_diagram"),
        router=LLMRouter(db_path=db),
        search_fn=None if args.no_search else _gather_signals,
        min_score=min_score,
        similarity_limit=sim_limit,
        max_rewrite_loops=0,
        exclude_refs=exclude_refs,
        db_path=db,
        persist=not args.no_persist,
    )
    release = evaluate_release_mode(
        ch,
        gate2_decision=str(verdict["decision"]),
        gate2_score=int(verdict["weighted_score"]),
        contains_synthetic_media=bool(verdict["contains_synthetic_media"]),
    )
    out = {
        "episode_id": ep_id,
        "format": str(row["format"] or "long"),
        "verdict_id": verdict.get("verdict_id"),
        "gate": "gate2_schedule",
        "decision": str(verdict["decision"]),
        "weighted_score": int(verdict["weighted_score"]),
        "max_similarity": float(verdict["max_similarity"]),
        "excluded_companions": sorted(exclude_refs),
        "policy_risk": str(verdict["policy_risk"]),
        "contains_synthetic_media": bool(verdict["contains_synthetic_media"]),
        "reasons": list(verdict.get("reasons") or []),
        "release": release,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))


def cmd_schedule(args) -> None:
    from datetime import UTC, datetime

    from core.knowledge_store import get_latest_verdict
    from core.scheduler import (
        check_buffer_capacity,
        companion_short_slot,
        current_pt_day,
        evaluate_release_mode,
        get_publishing_config,
        next_long_slots,
    )
    from core.state_db import connect, count_quota_events, init_db

    db = init_db()
    ch = load_channel(args.channel)
    pub_cfg = get_publishing_config(ch)

    with connect(db) as conn:
        rows = conn.execute(
            """
            SELECT id, episode_slug, format, stage, parent_episode_id,
                   publish_at, privacy_mode, contains_synthetic_media
            FROM episodes
            WHERE channel_slug = ?
            ORDER BY updated_at DESC
            """,
            (args.channel,),
        ).fetchall()

    occupied = {str(r["publish_at"]) for r in rows if str(r["publish_at"] or "").strip()}
    by_stage: dict[str, int] = {}
    publish_by_id: dict[str, str] = {}
    for r in rows:
        st = str(r["stage"])
        by_stage[st] = by_stage.get(st, 0) + 1
        if str(r["publish_at"] or "").strip():
            publish_by_id[str(r["id"])] = str(r["publish_at"])

    scripted_count = sum(by_stage.get(s, 0) for s in ("scripted", "planned", "voiced"))
    rendered_count = sum(by_stage.get(s, 0) for s in ("rendered", "packaged"))
    capacity = check_buffer_capacity(scripted_count, rendered_count, ch)
    pt_day = current_pt_day()
    uploads_today = count_quota_events(pt_day, "videos.insert", db_path=db)
    daily_cap = int(pub_cfg["publishing"].get("quota_daily_uploads", 6))

    if not args.slug:
        out = {
            "channel": args.channel,
            "mode": str(pub_cfg["publishing"].get("mode", "draft")),
            "days_utc": pub_cfg["publishing"].get("days_utc"),
            "time_utc": pub_cfg["publishing"].get("time_utc"),
            "next_long_slots_utc": next_long_slots(
                ch, count=max(1, int(args.count)), occupied_iso=occupied
            ),
            "scheduled_episodes": [
                {
                    "episode_id": str(r["id"]),
                    "format": str(r["format"]),
                    "publish_at": str(r["publish_at"]),
                    "privacy_mode": str(r["privacy_mode"]),
                    "contains_synthetic_media": bool(r["contains_synthetic_media"]),
                }
                for r in rows
                if str(r["publish_at"] or "").strip()
            ],
            "by_stage": by_stage,
            "buffer": capacity,
            "quota": {"pt_day": pt_day, "uploads_used": uploads_today, "daily_cap": daily_cap},
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return

    target = next((r for r in rows if str(r["episode_slug"]) == args.slug), None)
    if target is None:
        raise RuntimeError(f"Episode '{args.channel}:{args.slug}' not found in DB.")

    ep_id = str(target["id"])
    ep_fmt = str(target["format"] or "long")
    parent_id = str(target["parent_episode_id"] or "")
    if ep_fmt == "short" and parent_id in publish_by_id:
        proposed_slot = companion_short_slot(publish_by_id[parent_id], ch, occupied_iso=occupied)
    else:
        proposed_slot = next_long_slots(ch, count=1, occupied_iso=occupied)[0]

    g2 = get_latest_verdict(args.channel, episode_id=ep_id, gate="gate2_schedule", db_path=db)
    any_v = g2 or get_latest_verdict(args.channel, episode_id=ep_id, db_path=db)
    ai_flag = (
        bool(args.synthetic_media)
        if args.synthetic_media is not None
        else (
            bool(any_v["contains_synthetic_media"])
            if any_v is not None
            else bool(pub_cfg["policy"].get("ai_disclosure_default", False))
        )
    )
    g2_decision = str(g2["decision"]) if g2 else "MISSING"
    g2_score = int(g2["weighted_score"]) if g2 else 0
    release = evaluate_release_mode(
        ch,
        gate2_decision=g2_decision,
        gate2_score=g2_score,
        contains_synthetic_media=ai_flag,
    )
    can_schedule = bool(release["schedule"])
    persisted_publish_at = proposed_slot if can_schedule else ""
    privacy_mode = "scheduled" if can_schedule else "draft"

    if args.apply:
        now_iso = datetime.now(UTC).isoformat(timespec="seconds")
        with connect(db) as conn:
            conn.execute(
                """
                UPDATE episodes
                SET publish_at = ?, privacy_mode = ?, contains_synthetic_media = ?, updated_at = ?
                WHERE id = ?
                """,
                (persisted_publish_at, privacy_mode, 1 if ai_flag else 0, now_iso, ep_id),
            )

    out = {
        "episode_id": ep_id,
        "format": ep_fmt,
        "applied": bool(args.apply),
        "proposed_slot_utc": proposed_slot,
        "persisted_publish_at": persisted_publish_at,
        "privacy_mode": privacy_mode,
        "contains_synthetic_media": ai_flag,
        "gate2": {"decision": g2_decision, "score": g2_score},
        "release_reason": str(release["reason"]),
        "buffer": capacity,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))


def cmd_fetch_analytics(args) -> None:
    out = fetch_analytics_api(args.channel, args.slug, window_tag=args.window, days=args.days)
    print(json.dumps(out, indent=2))


def cmd_import_analytics(args) -> None:
    out = import_analytics(
        args.channel,
        args.slug,
        window_tag=args.window,
        csv_path=args.csv,
        retention_path=args.retention,
        views=args.views,
        avg_view_dur_s=args.avd,
        avg_view_pct=args.avp,
        ctr_pct=args.ctr,
    )
    print(json.dumps(out, indent=2))


def cmd_analyze(args) -> None:
    out = analyze_episode(args.channel, args.slug, window_tag=args.window, dry_run=args.dry_run)
    if args.dry_run:
        print(json.dumps(out, indent=2))
        return
    rep = out["report"]
    adv = rep["advice"]
    print(f"Saved -> {out['report_path']} (via {rep['provider']}/{rep['model']})")
    print(f"Hook: {adv['hook_verdict']} | Diagnosis: {adv['diagnosis']}")
    print("Drop causes:")
    for d in adv.get("drop_causes") or []:
        print(f"  - {d.get('beat_id')}: {d.get('issue')} -> {d.get('fix')}")
    print("Next script rules:")
    for r in adv.get("next_script_rules") or []:
        print(f"  * {r}")


def cmd_learnings(args) -> None:
    entries = load_learnings(args.channel)
    if not entries:
        print(f"No recorded learnings yet for '{args.channel}'.")
        return
    for e in entries:
        print(f"=== {e['episode']} ({e['window_tag']}) ===")
        print(f"  {e['diagnosis']}")
        for r in e.get("next_script_rules") or []:
            print(f"  * {r}")


def cmd_rethumb(args) -> None:
    out = rethumb_episode(
        args.channel,
        args.slug,
        hero_left=args.hero_left,
        hero_right=args.hero_right,
        focus_x=args.focus_x,
        focus_y=args.focus_y,
        hero_shift=args.hero_shift,
        left_fx=args.left_fx,
        right_fx=args.right_fx,
        no_render=args.no_render,
    )
    print(
        f"Re-rendered -> {out['package_dir']} "
        f"(engine={out['render_engine']}, left={out['hero_left'] or 'svg'}, right={out.get('hero_right') or 'svg'})"
    )
    print("Thumbnails:", out["thumbnails"])


def cmd_export_kaggle(args) -> None:
    out = export_kaggle_bundle(args.channel, args.slug, fmt=args.format, regen_prompts=args.regen_prompts)
    print(
        f"Bundle ready -> {out['bundle_dir']} "
        f"(format={out['format']}, tts={out['tts_mode']}, sections={out['sections_count']}, prompts={out['prompt_source']})"
    )
    print(f"  manifest     : {out['manifest_path']}")
    print(f"  voice_script : {out['voice_script_path']}")
    print(f"  art_script   : {out['script_path']}")
    print(f"  readme       : {out['readme_path']}")
    print("  hero_art_prompt:", out["hero_art_prompt"])
    print("  hero_alt_prompt:", out["hero_alt_prompt"])


def cmd_import_kaggle(args) -> None:
    out = import_kaggle_bundle(
        args.channel,
        args.slug,
        zip_path=args.zip,
        from_dir=args.from_dir,
        run_rethumb=args.rethumb,
        hero_shift=args.hero_shift,
        left_fx=args.left_fx,
        right_fx=args.right_fx,
    )
    print(f"Imported into {out['job_dir']} (stage={out['stage']}): {out['imported']}")
    if out["rethumb"]:
        rt = out["rethumb"]
        print(f"Re-rendered -> {rt['package_dir']} (engine={rt['render_engine']})")




def cmd_run_kaggle(args) -> None:
    from core.kaggle_bundle import run_kaggle_job

    out = run_kaggle_job(
        args.channel,
        args.slug,
        fmt=args.format,
        dataset_slug=args.dataset_slug,
        kernel_slug=args.kernel_slug,
        poll_interval_s=args.poll_interval,
        timeout_s=args.timeout,
        dry_run=args.dry_run,
        skip_import=args.skip_import,
        run_rethumb=args.rethumb,
        no_push=args.no_push,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser(description="Multi-channel YouTube Studio Orchestrator CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Init SQLite DB and register all channels/*/channel.yaml")
    sub.add_parser("seed-ep1", help="Register completed 001-quantum-tunneling episode")
    sub.add_parser("status", help="Show channels, episodes, and LLM usage")
    sub.add_parser("discover-models", help="List live free/available models from configured providers")

    ps = sub.add_parser("plan-script", help="Generate v2 dual-profile script plan JSON via LLM router")
    ps.add_argument("--channel", required=True)
    ps.add_argument("--slug", required=True)
    ps.add_argument("--topic", required=True)
    ps.add_argument("--format", default="long", choices=("long", "short"))
    ps.add_argument("--duration", type=int, default=0)
    ps.add_argument("--dry-run", action="store_true")

    cs = sub.add_parser("carve-short", help="Carve self-contained 9:16 Short script(s) from a parent long-form plan")
    cs.add_argument("--channel", required=True)
    cs.add_argument("--slug", required=True)
    cs.add_argument("--cut-id", default="", help="Specific shorts_cuts[].id (default: carve all)")

    qa = sub.add_parser("qa", help="Run hard gates + LLM fact/retention QA on script_plan.json")
    qa.add_argument("--channel", required=True)
    qa.add_argument("--slug", required=True)
    qa.add_argument("--format", default="", choices=("", "long", "short"))

    sc = sub.add_parser("scout", help="Scout and score new topics (Serper/Brave + LLM)")
    sc.add_argument("--channel", required=True)
    sc.add_argument("--seed", default="")
    sc.add_argument("--count", type=int, default=5)

    qu = sub.add_parser("queue", help="List queued topics for a channel")
    qu.add_argument("--channel", required=True)
    qu.add_argument("--limit", type=int, default=20)

    pk = sub.add_parser("package", help="Generate SEO metadata, chapters & 3 A/B thumbnails")
    pk.add_argument("--channel", required=True)
    pk.add_argument("--slug", required=True)
    pk.add_argument("--hero-frame", default="")
    pk.add_argument("--format", default="", choices=("", "long", "short"))
    pk.add_argument("--no-render", action="store_true")

    au = sub.add_parser("auth", help="Run one-time OAuth flow for a channel")
    au.add_argument("--channel", required=True)
    au.add_argument("--force", action="store_true")

    up = sub.add_parser("upload", help="Upload packaged episode to YouTube (private by default)")
    up.add_argument("--channel", required=True)
    up.add_argument("--slug", required=True)
    up.add_argument("--video", default="")
    up.add_argument("--title-index", type=int, default=1)
    up.add_argument("--thumb-index", type=int, default=1)
    up.add_argument("--privacy", default="private", choices=("private", "unlisted", "public"))
    up.add_argument("--confirm-public", action="store_true")
    up.add_argument("--publish-at", default="")
    up.add_argument("--captions", action="store_true")
    up.add_argument("--synthetic-media", action=argparse.BooleanOptionalAction, default=None)
    up.add_argument("--dry-run", action="store_true")

    fa = sub.add_parser("fetch-analytics", help="Pull metrics & retention curve from YouTube Analytics API")
    fa.add_argument("--channel", required=True)
    fa.add_argument("--slug", required=True)
    fa.add_argument("--window", default="7d")
    fa.add_argument("--days", type=int, default=28)

    ia = sub.add_parser("import-analytics", help="Import YouTube Studio CSV / retention file into DB")
    ia.add_argument("--channel", required=True)
    ia.add_argument("--slug", required=True)
    ia.add_argument("--window", default="7d")
    ia.add_argument("--csv", default="")
    ia.add_argument("--retention", default="")
    ia.add_argument("--views", type=int, default=None)
    ia.add_argument("--avd", type=float, default=None)
    ia.add_argument("--avp", type=float, default=None)
    ia.add_argument("--ctr", type=float, default=None)

    an = sub.add_parser("analyze", help="Join retention curve to beats.json and generate learnings")
    an.add_argument("--channel", required=True)
    an.add_argument("--slug", required=True)
    an.add_argument("--window", default="")
    an.add_argument("--dry-run", action="store_true")

    lr = sub.add_parser("learnings", help="Print accumulated retention learnings for a channel")
    lr.add_argument("--channel", required=True)

    rt = sub.add_parser("rethumb", help="Re-render 3 visual-first thumbnails with zero LLM calls")
    rt.add_argument("--channel", required=True)
    rt.add_argument("--slug", required=True)
    rt.add_argument("--hero-left", default="")
    rt.add_argument("--hero-right", default="")
    rt.add_argument("--focus-x", type=float, default=62.0)
    rt.add_argument("--focus-y", type=float, default=48.0)
    rt.add_argument("--hero-shift", type=float, default=200.0)
    rt.add_argument("--left-fx", type=float, default=64.0)
    rt.add_argument("--right-fx", type=float, default=50.0)
    rt.add_argument("--no-render", action="store_true")

    ek = sub.add_parser("export-kaggle", help="Export manifest + separate voice/art Kaggle scripts")
    ek.add_argument("--channel", required=True)
    ek.add_argument("--slug", required=True)
    ek.add_argument("--format", default="", choices=("", "long", "short"))
    ek.add_argument("--regen-prompts", action="store_true")

    ik = sub.add_parser("import-kaggle", help="Import Kaggle GPU outputs (zip or dir) into episode job dir")
    ik.add_argument("--channel", required=True)
    ik.add_argument("--slug", required=True)
    ik.add_argument("--zip", default="")
    ik.add_argument("--from-dir", default="")
    ik.add_argument("--rethumb", action="store_true")
    ik.add_argument("--hero-shift", type=float, default=160.0)
    ik.add_argument("--left-fx", type=float, default=50.0)
    ik.add_argument("--right-fx", type=float, default=50.0)

    rk = sub.add_parser("run-kaggle", help="Push bundle, poll GPU kernel, download outputs & import")
    rk.add_argument("--channel", required=True)
    rk.add_argument("--slug", required=True)
    rk.add_argument("--format", default="long", choices=("long", "short"))
    rk.add_argument("--dataset-slug", default="")
    rk.add_argument("--kernel-slug", default="")
    rk.add_argument("--poll-interval", type=int, default=30)
    rk.add_argument("--timeout", type=int, default=3600)
    rk.add_argument("--rethumb", action="store_true")
    rk.add_argument("--skip-import", action="store_true")
    rk.add_argument("--no-push", action="store_true")
    rk.add_argument("--dry-run", action="store_true")

    jq = sub.add_parser("judge-queue", help="Run adversarial editorial council over topic_queue")
    jq.add_argument("--channel", required=True)
    jq.add_argument("--limit", type=int, default=10)
    jq.add_argument("--ids", default="", help="Comma-separated topic_queue IDs (e.g. 1,7)")
    jq.add_argument("--apply", action="store_true", help="Write verdicts/rewrites/skips to topic_queue")
    jq.add_argument("--force", action="store_true", help="Re-evaluate topics already tagged with [gate1 ...]")
    jq.add_argument("--no-search", action="store_true", help="Skip Serper/Brave live snippet lookup")
    jq.add_argument("--sleep", type=float, default=1.0, help="Seconds between topics for rate-limit safety")
    jq.add_argument("--no-persist", action="store_true", help="Do not insert rows into editorial_verdicts")

    je = sub.add_parser("judge-episode", help="Run Gate 2 pre-schedule editorial evaluation on a packaged episode")
    je.add_argument("--channel", required=True)
    je.add_argument("--slug", required=True)
    je.add_argument("--no-search", action="store_true", help="Skip Serper/Brave live snippet lookup")
    je.add_argument("--allow-unpackaged", action="store_true", help="Evaluate even before master/package exist")
    je.add_argument("--no-persist", action="store_true", help="Do not insert row into editorial_verdicts")

    sc = sub.add_parser("schedule", help="Show UTC cadence slots / buffer or assign episode release slot")
    sc.add_argument("--channel", required=True)
    sc.add_argument("--slug", default="", help="Target episode slug (omit to list slots & buffer)")
    sc.add_argument("--count", type=int, default=4, help="Upcoming long-form slots to display")
    sc.add_argument("--synthetic-media", action=argparse.BooleanOptionalAction, default=None)
    sc.add_argument("--apply", action="store_true", help="Persist schedule decision to SQLite")

    args = ap.parse_args()
    {
        "init": cmd_init,
        "seed-ep1": cmd_seed_ep1,
        "status": cmd_status,
        "discover-models": lambda _a: discover(),
        "plan-script": cmd_plan_script,
        "carve-short": cmd_carve_short,
        "qa": cmd_qa,
        "scout": cmd_scout,
        "queue": cmd_queue,
        "judge-queue": cmd_judge_queue,
        "package": cmd_package,
        "rethumb": cmd_rethumb,
        "export-kaggle": cmd_export_kaggle,
        "import-kaggle": cmd_import_kaggle,
        "run-kaggle": cmd_run_kaggle,
        "auth": cmd_auth,
        "upload": cmd_upload,
        "schedule": cmd_schedule,
        "judge-episode": cmd_judge_episode,
        "fetch-analytics": cmd_fetch_analytics,
        "import-analytics": cmd_import_analytics,
        "analyze": cmd_analyze,
        "learnings": cmd_learnings,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
