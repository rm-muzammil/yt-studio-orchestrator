"""Batch runner connecting the adversarial editorial council to topic_queue."""

from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path
from typing import Any

from core.config import load_channel
from core.editorial_judge import (
    DEFAULT_MIN_SCORE,
    DEFAULT_SIMILARITY_LIMIT,
    MAX_REWRITE_LOOPS,
    RouterProtocol,
    SearchFnProtocol,
    evaluate_topic,
)
from core.llm_router import LLMRouter
from core.state_db import connect
from core.topic_scout import _gather_signals, ensure_queue_table

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")
_VERDICT_TAG_RE = re.compile(r"\[gate1 [^\]]+\]")


def _sanitize_slug(raw: str, fallback: str) -> str:
    clean = _SLUG_CLEAN_RE.sub("-", raw.lower().strip()).strip("-")[:64].strip("-")
    return clean or fallback


def _merge_verdict_note(existing: str, tag: str, reason: str) -> str:
    base = _VERDICT_TAG_RE.sub("", existing).strip(" |")
    snippet = reason.strip().replace("\n", " ")[:180]
    note = f"{tag} {snippet}".strip() if snippet else tag
    return f"{base} | {note}".strip(" |") if base else note


def judge_queue(
    channel_slug: str,
    *,
    limit: int = 10,
    ids: list[int] | None = None,
    apply: bool = False,
    force: bool = False,
    use_search: bool = True,
    sleep_s: float = 1.0,
    persist: bool = True,
    channel_cfg: dict[str, Any] | None = None,
    router: RouterProtocol | None = None,
    search_fn: SearchFnProtocol | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = ensure_queue_table(db_path)
    ch = channel_cfg if channel_cfg is not None else load_channel(channel_slug)

    pub_raw = ch.get("publishing")
    pub_cfg: dict[str, Any] = pub_raw if isinstance(pub_raw, dict) else {}
    pol_raw = ch.get("policy")
    pol_cfg: dict[str, Any] = pol_raw if isinstance(pol_raw, dict) else {}

    min_score = int(pub_cfg.get("min_worthiness_score", DEFAULT_MIN_SCORE))
    sim_limit = float(pol_cfg.get("max_similarity", DEFAULT_SIMILARITY_LIMIT))
    max_loops = int(pol_cfg.get("max_rewrite_loops", MAX_REWRITE_LOOPS))

    conn = connect(db)
    conn.row_factory = sqlite3.Row
    try:
        if ids:
            ph = ",".join("?" for _ in ids)
            rows = conn.execute(
                f"SELECT id, slug, topic, hook_angle, score, source, notes, status "
                f"FROM topic_queue WHERE channel_slug = ? AND id IN ({ph}) "
                f"ORDER BY score DESC, id DESC",
                [channel_slug, *ids],
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, slug, topic, hook_angle, score, source, notes, status "
                "FROM topic_queue WHERE channel_slug = ? AND status = 'queued' "
                "ORDER BY score DESC, id DESC",
                (channel_slug,),
            ).fetchall()
        active_rows = conn.execute(
            "SELECT id, slug FROM topic_queue "
            "WHERE channel_slug = ? AND status IN ('queued', 'produced')",
            (channel_slug,),
        ).fetchall()
    finally:
        conn.close()

    candidates: list[dict[str, Any]] = []
    already_judged = 0
    for row in rows:
        item = dict(row)
        if not force and "[gate1 " in str(item.get("notes") or ""):
            already_judged += 1
            continue
        candidates.append(item)
        if len(candidates) >= max(0, limit):
            break

    active_router: RouterProtocol = router if router is not None else LLMRouter(db_path=db)
    active_search: SearchFnProtocol | None = (
        search_fn if search_fn is not None else (_gather_signals if use_search else None)
    )

    counts: dict[str, int] = {"PASS": 0, "MODIFY": 0, "SKIP": 0, "ERROR": 0}
    results: list[dict[str, Any]] = []
    candidate_ids = {int(c['id']) for c in candidates}
    reserved_slugs: dict[str, int] = {
        str(r["slug"]): int(r["id"])
        for r in active_rows
        if int(r["id"]) not in candidate_ids
    }
    batch_peers: list[dict[str, str]] = []

    for idx, row in enumerate(candidates):
        row_id = int(row["id"])
        orig_slug = str(row["slug"])
        orig_topic = str(row["topic"])
        orig_hook = str(row.get("hook_angle") or "")
        orig_score = int(row.get("score") or 0)
        orig_notes = str(row.get("notes") or "")

        try:
            verdict = evaluate_topic(
                channel_cfg=ch,
                topic_slug=orig_slug,
                topic=orig_topic,
                hook_angle=orig_hook,
                gate="gate1_queue",
                router=active_router,
                search_fn=active_search,
                min_score=min_score,
                similarity_limit=sim_limit,
                max_rewrite_loops=max_loops,
                peer_topics=list(batch_peers),
                db_path=db,
                persist=persist,
            )
        except Exception as exc:
            counts["ERROR"] += 1
            results.append({
                "id": row_id,
                "decision": "ERROR",
                "orig_slug": orig_slug,
                "final_slug": orig_slug,
                "orig_topic": orig_topic,
                "final_topic": orig_topic,
                "orig_score": orig_score,
                "final_score": orig_score,
                "error": str(exc),
            })
            if sleep_s > 0 and idx + 1 < len(candidates):
                time.sleep(sleep_s)
            continue

        decision = str(verdict["decision"])
        counts[decision] = counts.get(decision, 0) + 1
        w_score = int(verdict["weighted_score"])
        max_sim = float(verdict["max_similarity"])
        vid = verdict.get("verdict_id")
        reasons = [str(r) for r in (verdict.get("reasons") or [])]

        next_slug = _sanitize_slug(str(verdict["topic_slug"]), orig_slug)
        next_topic = str(verdict["final_topic"]).replace("\u2011", "-").strip() or orig_topic
        next_hook = str(verdict.get("final_hook_angle") or "").strip() or orig_hook
        next_status = "skipped" if decision == "SKIP" else "queued"
        colliding_slug = next_slug
        collision_id = reserved_slugs.get(colliding_slug)
        if decision in ("PASS", "MODIFY") and collision_id is not None and collision_id != row_id:
            counts[decision] = max(0, counts.get(decision, 0) - 1)
            decision = "SKIP"
            counts["SKIP"] = counts.get("SKIP", 0) + 1
            next_slug = orig_slug
            next_status = "skipped"
            reasons.insert(
                0,
                f"Post-rewrite slug collision with #{collision_id} ('{colliding_slug}').",
            )
        elif decision in ("PASS", "MODIFY"):
            reserved_slugs[next_slug] = row_id
            batch_peers.append({"slug": next_slug, "topic": next_topic})

        if apply:
            tag = f"[gate1 {decision} #{vid or 'nop'} score={w_score} sim={max_sim:.2f}]"
            merged_note = _merge_verdict_note(orig_notes, tag, reasons[0] if reasons else "")
            conn = connect(db)
            try:
                conn.execute(
                    "UPDATE topic_queue "
                    "SET slug = ?, topic = ?, hook_angle = ?, score = ?, notes = ?, status = ? "
                    "WHERE id = ? AND channel_slug = ?",
                    (
                        next_slug,
                        next_topic,
                        next_hook,
                        w_score,
                        merged_note,
                        next_status,
                        row_id,
                        channel_slug,
                    ),
                )
                conn.commit()
            finally:
                conn.close()

        results.append({
            "id": row_id,
            "verdict_id": vid,
            "decision": decision,
            "iterations": int(verdict["iterations"]),
            "orig_slug": orig_slug,
            "final_slug": next_slug,
            "orig_topic": orig_topic,
            "final_topic": next_topic,
            "orig_score": orig_score,
            "final_score": w_score,
            "max_similarity": max_sim,
            "policy_risk": str(verdict["policy_risk"]),
            "contains_synthetic_media": bool(verdict["contains_synthetic_media"]),
            "reasons": reasons[:3],
            "applied_status": next_status if apply else str(row["status"]),
        })

        if sleep_s > 0 and idx + 1 < len(candidates):
            time.sleep(sleep_s)

    return {
        "channel": channel_slug,
        "apply": apply,
        "evaluated": len(results),
        "skipped_already_judged": already_judged,
        "counts": counts,
        "items": results,
    }
