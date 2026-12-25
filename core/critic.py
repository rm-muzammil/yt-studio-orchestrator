import json
from pathlib import Path
from typing import Any

from core.config import load_channel
from core.llm_router import LLMRouter
from core.state_db import connect, init_db, upsert_channel, upsert_episode


def resolve_job_dir(
    ch: dict[str, Any], channel_slug: str, episode_slug: str, db_path: Path | None = None
) -> tuple[Path, str]:
    ep_id = f"{channel_slug}:{episode_slug}"
    with connect(db_path) as conn:
        row = conn.execute("SELECT job_dir, stage FROM episodes WHERE id = ?", (ep_id,)).fetchone()
    if row and row["job_dir"]:
        return Path(row["job_dir"]), str(row["stage"])
    return Path(ch["paths"]["job_root"]) / episode_slug, ""


def _local_checks(plan: dict[str, Any], target_dur_s: int) -> dict[str, Any]:
    narration = str(plan.get("narration_full", "")).strip()
    words = narration.split()
    word_count = len(words)
    est_dur_s = round(word_count / 2.55, 1)
    beats = plan.get("beats") or []

    warnings: list[str] = []
    if word_count == 0:
        warnings.append("narration_full is empty.")
    elif est_dur_s > target_dur_s * 1.25:
        warnings.append(f"Estimated read ({est_dur_s}s) runs long for target {target_dur_s}s.")
    elif est_dur_s < target_dur_s * 0.65:
        warnings.append(f"Estimated read ({est_dur_s}s) runs short for target {target_dur_s}s.")

    ids = [b.get("id", "") for b in beats]
    if len(ids) != len(set(ids)):
        warnings.append("Duplicate beat IDs detected.")
    empty_beats = [b.get("id", "?") for b in beats if not str(b.get("narration", "")).strip()]
    if empty_beats:
        warnings.append(f"Empty narration in beat(s): {empty_beats}")

    return {
        "word_count": word_count,
        "beat_count": len(beats),
        "estimated_duration_s": est_dur_s,
        "target_duration_s": target_dur_s,
        "local_warnings": warnings,
    }


def check_script(
    channel_slug: str,
    episode_slug: str,
    *,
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
    target_dur = int(ch.get("target_duration_s", 60))
    local = _local_checks(plan, target_dur)

    safety_note = (
        "Enforce strict child-safety (age-appropriate language, zero scary/unsafe themes)."
        if ch.get("made_for_kids")
        else "Check factual accuracy, physics/engineering precision, and avoid sensationalized myths."
    )
    sys_prompt = (
        f"You are the strict QA & Fact-Checking Editor for '{ch['name']}' "
        f"(niche: {ch['niche']}, audience: {ch.get('audience', 'general')}).\n"
        f"{safety_note}\n"
        "Check: (1) factual accuracy of every claim and number, "
        "(2) hook strength in the first 3 seconds, "
        "(3) spoken flow for single-take TTS (no awkward jargon stacks or filler), "
        "(4) concrete visual feasibility per beat.\n"
        "Respond with ONLY a single valid JSON object:\n"
        "{\n"
        '  "verdict": "pass" | "revise",\n'
        '  "score": 0,\n'
        '  "issues": [{"severity": "high|medium|low", "beat_id": "b01|global", '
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
        expect_json=True,
        required_keys=("verdict", "score", "issues", "summary"),
    )

    report = {
        "channel": channel_slug,
        "episode": episode_slug,
        "provider": res["provider"],
        "model": res["model"],
        "local_checks": local,
        "critic": res["json"],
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
            "qa_verdict": res["json"].get("verdict", ""),
            "qa_score": res["json"].get("score", 0),
        },
        db_path=db,
    )
    return {"path": str(out_path), "report": report}
