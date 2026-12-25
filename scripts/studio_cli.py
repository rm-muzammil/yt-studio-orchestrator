import argparse
import json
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
from core.config import list_channels, load_channel
from core.critic import check_script
from core.kaggle_bundle import export_kaggle_bundle, import_kaggle_bundle
from core.llm_router import LLMRouter
from core.packager import package_episode, rethumb_episode
from core.state_db import get_summary, init_db, upsert_channel, upsert_episode
from core.topic_scout import list_queue, scout_topics
from core.uploader import upload_episode
from core.youtube_auth import authorize_channel
from scripts.discover_free_models import discover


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
        vid = f" yt={e['youtube_video_id']}" if e["youtube_video_id"] else ""
        print(f"  {e['id']:<42} stage={e['stage']:<10}{vid} {e['title']}")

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
    dur = args.duration or int(ch.get("target_duration_s", 60))
    rules = "\n".join(f"- {r}" for r in ch.get("style_rules", []))
    learnings = format_learnings_block(args.channel)
    safety = (
        "STRICT MADE-FOR-KIDS SAFETY: keep every word, analogy, and visual 100% suitable for children."
        if ch.get("made_for_kids")
        else "Keep facts accurate, engaging, and free of sensationalized misinformation."
    )

    system_prompt = (
        f"You are the head scriptwriter for the YouTube channel '{ch['name']}' "
        f"(niche: {ch['niche']}, audience: {ch.get('audience', 'general')}, language: {ch.get('language', 'en')}).\n"
        f"Renderer pipeline: {ch.get('renderer', 'manim_explainer')}.\n"
        f"Style rules:\n{rules}\n"
        + (f"{learnings}\n" if learnings else "")
        + f"{safety}\n"
        "Respond with ONLY a single valid JSON object matching this exact schema:\n"
        "{\n"
        '  "title_ideas": ["...", "...", "..."],\n'
        '  "hook": "first 1-2 spoken sentences",\n'
        '  "narration_full": "continuous single-take spoken script with natural punctuation",\n'
        '  "beats": [\n'
        '    {"id": "b01", "title": "SHORT TITLE", "subtitle": "short subtitle", '
        '"narration": "exact sentence(s) from narration_full", '
        '"visual_directive": "concrete visual action", '
        '"broll_query": "stock search phrase or empty string", '
        '"sfx_intent": "riser|impact|transition|reveal|click|resolve"}\n'
        "  ],\n"
        '  "description": "hook-first YouTube description",\n'
        '  "tags": ["tag1", "tag2", "tag3"]\n'
        "}"
    )
    user_prompt = (
        f"Write a tight ~{dur}-second episode script about: {args.topic}\n"
        f"Target roughly {int(dur * 2.5)} spoken words across 8-12 beats. "
        "Make narration_full equal the clean joined beat narrations."
    )

    job_dir = Path(ch["paths"]["job_root"]) / args.slug
    if args.dry_run:
        print(f"DRY RUN -> would write {job_dir / 'script_plan.json'}")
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
        expect_json=True,
        required_keys=("title_ideas", "hook", "narration_full", "beats", "description", "tags"),
    )

    job_dir.mkdir(parents=True, exist_ok=True)
    plan_path = job_dir / "script_plan.json"
    plan_path.write_text(json.dumps(res["json"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    title = (res["json"]["title_ideas"] or [args.topic])[0]
    upsert_episode(
        args.channel,
        args.slug,
        title=title,
        topic=args.topic,
        stage="scripted",
        job_dir=str(job_dir),
        artifacts={"script_plan": "script_plan.json", "llm_provider": res["provider"], "llm_model": res["model"]},
        db_path=db_path,
    )
    print(f"Saved -> {plan_path} (via {res['provider']}/{res['model']}, {res['latency_ms']} ms)")
    print(f"Top title: {title}")
    print(f"Beats: {len(res['json']['beats'])} | Review script_plan.json before voicing.")


def cmd_qa(args) -> None:
    out = check_script(args.channel, args.slug)
    rep = out["report"]
    c = rep["critic"]
    loc = rep["local_checks"]
    print(f"Saved -> {out['path']} (via {rep['provider']}/{rep['model']})")
    print(f"Verdict: {c['verdict'].upper()} | Score: {c['score']}/100 | Words: {loc['word_count']} (~{loc['estimated_duration_s']}s)")
    if loc["local_warnings"]:
        print("Local warnings:", "; ".join(loc["local_warnings"]))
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


def cmd_package(args) -> None:
    out = package_episode(
        args.channel,
        args.slug,
        hero_frame=args.hero_frame,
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
        dry_run=args.dry_run,
    )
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
    print(f"Re-rendered -> {out['package_dir']} (engine={out['render_engine']}, left={out['hero_left'] or 'svg'}, right={out.get('hero_right') or 'svg'})")
    print("Thumbnails:", out["thumbnails"])


def cmd_export_kaggle(args) -> None:
    out = export_kaggle_bundle(args.channel, args.slug, regen_prompts=args.regen_prompts)
    print(f"Bundle ready -> {out['bundle_dir']} (prompts={out['prompt_source']})")
    print(f"  manifest: {out['manifest_path']}")
    print(f"  script  : {out['script_path']}")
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

def main() -> None:
    ap = argparse.ArgumentParser(description="Multi-channel YouTube Studio Orchestrator CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Init SQLite DB and register all channels/*/channel.yaml")
    sub.add_parser("seed-ep1", help="Register completed 001-quantum-tunneling episode")
    sub.add_parser("status", help="Show channels, episodes, and LLM usage")
    sub.add_parser("discover-models", help="List live free/available models from configured providers")

    ps = sub.add_parser("plan-script", help="Generate structured script + beat plan JSON via LLM router")
    ps.add_argument("--channel", required=True)
    ps.add_argument("--slug", required=True)
    ps.add_argument("--topic", required=True)
    ps.add_argument("--duration", type=int, default=0)
    ps.add_argument("--dry-run", action="store_true")

    qa = sub.add_parser("qa", help="Run deterministic + LLM fact/QA review on script_plan.json")
    qa.add_argument("--channel", required=True)
    qa.add_argument("--slug", required=True)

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

    ek = sub.add_parser("export-kaggle", help="Export kaggle_manifest.json + SDXL hero-art script")
    ek.add_argument("--channel", required=True)
    ek.add_argument("--slug", required=True)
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

    args = ap.parse_args()
    {
        "init": cmd_init,
        "seed-ep1": cmd_seed_ep1,
        "status": cmd_status,
        "discover-models": lambda _a: discover(),
        "plan-script": cmd_plan_script,
        "qa": cmd_qa,
        "scout": cmd_scout,
        "queue": cmd_queue,
        "package": cmd_package,
        "rethumb": cmd_rethumb,
        "export-kaggle": cmd_export_kaggle,
        "import-kaggle": cmd_import_kaggle,
        "auth": cmd_auth,
        "upload": cmd_upload,
        "fetch-analytics": cmd_fetch_analytics,
        "import-analytics": cmd_import_analytics,
        "analyze": cmd_analyze,
        "learnings": cmd_learnings,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
