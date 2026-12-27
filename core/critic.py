import json
from pathlib import Path
from typing import Any

from core.config import get_profile, load_channel
from core.llm_router import LLMRouter
from core.state_db import connect, init_db, upsert_channel, upsert_episode

BANNED_OPENERS = (
    "hey guys",
    "what's up guys",
    "welcome back",
    "in this video",
    "today we're going to",
    "today we will",
)
WORDS_PER_SEC = 2.65


def resolve_job_dir(
    ch: dict[str, Any], channel_slug: str, episode_slug: str, db_path: Path | None = None
) -> tuple[Path, str]:
    ep_id = f"{channel_slug}:{episode_slug}"
    with connect(db_path) as conn:
        row = conn.execute("SELECT job_dir, stage FROM episodes WHERE id = ?", (ep_id,)).fetchone()
    if row and row["job_dir"]:
        return Path(row["job_dir"]), str(row["stage"])
    return Path(ch["paths"]["job_root"]) / episode_slug, ""


def _beat_visual(beat: dict[str, Any]) -> str:
    return str(beat.get("visual_directive") or beat.get("visual_hint") or "").strip()


def _local_checks(
    plan: dict[str, Any],
    profile: dict[str, Any],
    *,
    short_profile: dict[str, Any] | None = None,
    legacy_v1: bool = False,
) -> dict[str, Any]:
    narration = str(plan.get("narration_full", "")).strip()
    word_count = len(narration.split())
    est_dur_s = round(word_count / WORDS_PER_SEC, 1)
    target_dur_s = int(profile["target_duration_s"])
    min_w, max_w = profile["word_range"]
    beats = plan.get("beats") or []

    hard_failures: list[str] = []
    warnings: list[str] = []

    if word_count == 0:
        hard_failures.append("narration_full is empty.")
    elif not legacy_v1:
        if word_count < min_w:
            hard_failures.append(
                f"Word count {word_count} (~{est_dur_s}s) is below {profile['format']} minimum {min_w} words."
            )
        elif word_count > max_w:
            hard_failures.append(
                f"Word count {word_count} (~{est_dur_s}s) exceeds {profile['format']} maximum {max_w} words."
            )
    else:
        if est_dur_s > target_dur_s * 1.25:
            warnings.append(f"Estimated read ({est_dur_s}s) runs long for target {target_dur_s}s.")
        elif est_dur_s < target_dur_s * 0.65:
            warnings.append(f"Estimated read ({est_dur_s}s) runs short for target {target_dur_s}s.")

    opener = (str(plan.get("hook", "")).strip() or narration)[:100].lower()
    for phrase in BANNED_OPENERS:
        if phrase in opener:
            hard_failures.append(f"Banned filler opener detected in hook: {phrase!r}")

    beat_ids = [str(b.get("id", "")).strip() for b in beats]
    beat_map = {str(b.get("id", "")).strip(): b for b in beats if str(b.get("id", "")).strip()}
    if len(beat_ids) != len(set(beat_ids)):
        hard_failures.append("Duplicate beat IDs detected.")
    empty_beats = [b.get("id", "?") for b in beats if not str(b.get("narration", "")).strip()]
    if empty_beats:
        hard_failures.append(f"Empty narration in beat(s): {empty_beats}")

    missing_vis = [b.get("id", "?") for b in beats if not _beat_visual(b)]
    if missing_vis:
        msg = f"Missing visual_directive in beat(s): {missing_vis}"
        (warnings if legacy_v1 else hard_failures).append(msg)

    shorts_summary: list[dict[str, Any]] = []
    if not legacy_v1:
        hook_meta = plan.get("hook_meta") or {}
        if not str(hook_meta.get("open_loop", "")).strip():
            hard_failures.append("hook_meta.open_loop is missing (define the curiosity gap).")
        if not str(hook_meta.get("why_watch_line", "")).strip():
            hard_failures.append("hook_meta.why_watch_line is missing (tell viewers why to stay).")

        sections = plan.get("sections") or []
        if not sections:
            hard_failures.append("sections[] is required for schema_version >= 2 (enables chunked TTS).")
        else:
            if str(sections[0].get("role", "")).strip().lower() != "hook":
                hard_failures.append("sections[0].role must be 'hook'.")
            covered: list[str] = []
            for sec in sections:
                s_ids = [str(x).strip() for x in (sec.get("beat_ids") or [])]
                unknown = [x for x in s_ids if x not in beat_map]
                if unknown:
                    hard_failures.append(f"Section {sec.get('id', '?')} references unknown beat(s): {unknown}")
                covered.extend(s_ids)
            if len(covered) != len(set(covered)):
                hard_failures.append("One or more beats are assigned to multiple sections.")
            orphans = [bid for bid in beat_map if bid not in set(covered)]
            if orphans:
                hard_failures.append(f"Beat(s) not assigned to any section: {orphans}")

        if profile["format"] == "long":
            cuts = plan.get("shorts_cuts") or []
            if not cuts:
                hard_failures.append("shorts_cuts[] must contain at least 1 self-contained Short recipe.")
            s_min, s_max = (short_profile["word_range"] if short_profile else [115, 155])
            for cut in cuts:
                cid = str(cut.get("id", "?")).strip()
                suffix = str(cut.get("slug_suffix", "")).strip()
                hook_ov = str(cut.get("hook_override", "")).strip()
                loop_tail = str(cut.get("loop_tail", "")).strip()
                reuse = [str(x).strip() for x in (cut.get("reuse_beat_ids") or [])]
                if not suffix:
                    hard_failures.append(f"Short cut {cid}: missing slug_suffix.")
                if not hook_ov:
                    hard_failures.append(f"Short cut {cid}: missing standalone hook_override.")
                if not loop_tail:
                    hard_failures.append(f"Short cut {cid}: missing loop_tail.")
                if not reuse:
                    hard_failures.append(f"Short cut {cid}: empty reuse_beat_ids.")
                bad_ids = [x for x in reuse if x not in beat_map]
                if bad_ids:
                    hard_failures.append(f"Short cut {cid}: unknown reuse_beat_ids {bad_ids}.")
                body_wc = sum(len(str(beat_map[x].get("narration", "")).split()) for x in reuse if x in beat_map)
                total_wc = len(hook_ov.split()) + body_wc + len(loop_tail.split())
                if total_wc > s_max:
                    hard_failures.append(
                        f"Short cut {cid}: {total_wc} words (~{round(total_wc / WORDS_PER_SEC, 1)}s) exceeds max {s_max}."
                    )
                elif total_wc < s_min:
                    warnings.append(f"Short cut {cid}: {total_wc} words is below recommended {s_min}.")
                shorts_summary.append({
                    "id": cid,
                    "slug_suffix": suffix,
                    "word_count": total_wc,
                    "estimated_duration_s": round(total_wc / WORDS_PER_SEC, 1),
                })

    return {
        "schema_version": int(plan.get("schema_version", 1)),
        "format": profile["format"],
        "word_count": word_count,
        "word_range": profile["word_range"],
        "beat_count": len(beats),
        "estimated_duration_s": est_dur_s,
        "target_duration_s": target_dur_s,
        "shorts_summary": shorts_summary,
        "hard_failures": hard_failures,
        "local_warnings": warnings,
    }


def _normalize_critic_score(raw_score: object, verdict: str) -> int:
    """Clamp QA score to 0-100 and upscale obvious 1-10 provider outputs."""
    try:
        val = float(str(raw_score))
    except (TypeError, ValueError):
        return 0
    v = verdict.strip().lower()
    if 0.0 < val <= 10.0 and (v == "pass" or val != int(val)):
        val *= 10.0
    return max(0, min(100, round(val)))


def check_script(
    channel_slug: str,
    episode_slug: str,
    *,
    fmt: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = init_db(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)

    job_dir, cur_stage = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)
    plan_path = job_dir / "script_plan.json"
    if not plan_path.is_file():
        raise FileNotFoundError(f"Missing {plan_path} — run plan-script first.")

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    schema_v = int(plan.get("schema_version", 1))
    legacy_v1 = schema_v < 2
    active_fmt = fmt or str(plan.get("format") or plan.get("format_source") or "long")
    profile = get_profile(ch, active_fmt)
    if legacy_v1 and not fmt:
        profile["target_duration_s"] = 60
    short_profile = get_profile(ch, "short")
    local = _local_checks(plan, profile, short_profile=short_profile, legacy_v1=legacy_v1)

    safety_note = (
        "Enforce strict child-safety (age-appropriate language, zero scary/unsafe themes)."
        if ch.get("made_for_kids")
        else "Check factual accuracy, physics/engineering precision, and avoid sensationalized myths."
    )
    sys_prompt = (
        f"You are the strict QA & Retention Editor for '{ch['name']}' "
        f"(niche: {ch['niche']}, audience: {ch.get('audience', 'general')}, format: {active_fmt}).\n"
        f"{safety_note}\n"
        "Check strictly:\n"
        "(1) Factual accuracy of every claim and number.\n"
        "(2) Hook & stakes in the first 0-8s: MUST establish a curiosity gap/paradox/stakes "
        "and tell viewers why watching pays off. Fail bare analogies without tension.\n"
        "(3) Narrative arc & retention pacing across sections (no bloated filler or premature payoff).\n"
        "(4) Spoken flow for TTS (natural cadence, clear pronunciation).\n"
        "(5) Concrete visual_directive feasibility on every beat.\n"
        "(6) For schema_version 2 long-form scripts: verify every shorts_cuts[] entry works standalone "
        "with a punchy hook_override, smooth transitions into reuse_beat_ids, and a looping loop_tail.\n"
        "Note: `source_parent_beat_id` or `parent_beat_id` inside a Short beat is provenance pointing to the parent long episode (NOT a local beat ID in this Short) - do not flag it as missing.\n"
        "Score MUST be an integer from 0 to 100 (NOT 1 to 10): "
        "80-100 for strong passable scripts, 60-79 for revise, below 60 for major rework.\n"
        "Respond with ONLY a single valid JSON object:\n"
        "{\n"
        '  "verdict": "pass" | "revise",\n'
        '  "score": 85,\n'
        '  "issues": [{"severity": "high|medium|low", "beat_id": "b01|short-01|global", '
        '"problem": "...", "suggested_fix": "..."}],\n'
        '  "summary": "1-2 sentence assessment"\n'
        "}"
    )
    user_prompt = (
        f"Local checks: {json.dumps(local)}\n\n"
        f"Script plan JSON:\n{json.dumps(plan, indent=2, ensure_ascii=False)}"
    )

    router = LLMRouter(db_path=db)
    res = router.complete(
        "fact_and_qa_critic",
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        channel_slug=channel_slug,
        episode_slug=episode_slug,
        temperature=0.2,
        max_tokens=6144,
        timeout=90,
        expect_json=True,
        required_keys=("verdict", "score", "issues", "summary"),
    )

    critic_out = dict(res["json"])
    critic_out["score"] = _normalize_critic_score(
        critic_out.get("score", 0),
        str(critic_out.get("verdict") or ""),
    )
    if local["hard_failures"]:
        critic_out["verdict"] = "revise"
        critic_out["score"] = min(int(critic_out["score"]), 69)
        issues = list(critic_out.get("issues") or [])
        for msg in reversed(local["hard_failures"]):
            issues.insert(
                0,
                {
                    "severity": "high",
                    "beat_id": "global",
                    "problem": f"[GATE] {msg}",
                    "suggested_fix": "Resolve this hard gate failure before voicing.",
                },
            )
        critic_out["issues"] = issues

    report = {
        "channel": channel_slug,
        "episode": episode_slug,
        "format": active_fmt,
        "provider": res["provider"],
        "model": res["model"],
        "local_checks": local,
        "critic": critic_out,
    }
    out_path = job_dir / "qa_report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    upsert_episode(
        channel_slug,
        episode_slug,
        stage=cur_stage or "scripted",
        job_dir=str(job_dir),
        artifacts={
            "qa_report": "qa_report.json",
            "qa_verdict": critic_out.get("verdict", ""),
            "qa_score": critic_out.get("score", 0),
        },
        db_path=db,
    )
    return {"path": str(out_path), "report": report}
