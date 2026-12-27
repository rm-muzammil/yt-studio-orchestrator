"""Adversarial editorial council: trend, niche, anti-template, fact & YouTube policy gate."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Protocol

from core.knowledge_store import (
    find_similar_episodes,
    index_source_snippets,
    jaccard_sim,
    record_verdict,
    search_knowledge,
    seed_policy_and_channel_docs,
    sync_episode_fingerprints,
    tokenize_text,
)

DEFAULT_MIN_SCORE = 78
DEFAULT_SIMILARITY_LIMIT = 0.55
MIN_FACT_SCORE = 60
MAX_REWRITE_LOOPS = 2

SCORE_WEIGHTS: dict[str, float] = {
    "trend_freshness": 0.15,
    "niche_fit": 0.20,
    "originality": 0.25,
    "fact_integrity": 0.25,
    "monetization_safety": 0.15,
}

ADVOCATE_REQUIRED_KEYS: tuple[str, ...] = (
    "angle",
    "hook_0_8s",
    "why_watch_15s",
    "trend_status",
)
CRITIC_REQUIRED_KEYS: tuple[str, ...] = (
    "verdict",
    "scores",
    "policy_risk",
    "false_premise",
    "sensitive_persona_risk",
    "photoreal_real_event",
    "reasons",
)

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


class RouterProtocol(Protocol):
    def complete(
        self,
        role: str,
        messages: list[dict[str, str]],
        *,
        channel_slug: str = "",
        episode_slug: str = "",
        temperature: float = 0.45,
        max_tokens: int = 4096,
        timeout: int = 75,
        expect_json: bool = False,
        required_keys: tuple[str, ...] | None = None,
    ) -> dict[str, Any]: ...


class SearchFnProtocol(Protocol):
    def __call__(self, query: str, /) -> tuple[str, list[dict[str, str]]]: ...


def _to_str_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return {str(k): v for k, v in obj.items()}
    return {}


def _extract_json_dict(resp: dict[str, Any]) -> dict[str, Any]:
    for key in ("json", "data"):
        cand = _to_str_dict(resp.get(key))
        if cand:
            return cand
    raw = str(resp.get("text") or resp.get("content") or "").strip()
    if not raw:
        return {}
    match = _FENCE_RE.search(raw)
    snippet = match.group(1).strip() if match else raw
    try:
        parsed = json.loads(snippet)
    except json.JSONDecodeError:
        return {}
    return _to_str_dict(parsed)


def _clamp_score(val: Any, fallback: int = 50) -> int:
    try:
        n = int(round(float(val)))
    except (TypeError, ValueError):
        return fallback
    return max(0, min(100, n))


def _weighted_score(scores: dict[str, int]) -> int:
    total = sum(scores.get(k, 0) * w for k, w in SCORE_WEIGHTS.items())
    return int(round(total))


def _stem_token(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _find_similar_peers(
    candidate_text: str,
    peers: list[dict[str, str]],
) -> tuple[float, str, list[dict[str, Any]]]:
    cand_stems = {_stem_token(t) for t in tokenize_text(candidate_text)}
    if not cand_stems or not peers:
        return 0.0, "", []
    scored: list[dict[str, Any]] = []
    for peer in peers:
        peer_slug = str(peer.get("slug") or "")
        peer_topic = str(peer.get("topic") or "")
        peer_text = peer_topic if peer_topic else peer_slug.replace("-", " ")
        peer_stems = {_stem_token(t) for t in tokenize_text(peer_text)}
        sim = jaccard_sim(cand_stems, peer_stems)
        if sim >= 0.15:
            scored.append({"slug": peer_slug, "topic": peer_topic, "similarity": round(sim, 3)})
    scored.sort(key=lambda x: float(x["similarity"]), reverse=True)
    if not scored:
        return 0.0, "", []
    top = scored[0]
    return float(top["similarity"]), str(top["slug"]), scored[:5]


def _build_advocate_messages(
    *,
    topic_slug: str,
    topic: str,
    hook_angle: str,
    channel_cfg: dict[str, Any],
    sources: list[dict[str, str]],
) -> list[dict[str, str]]:
    payload = {
        "channel_name": channel_cfg.get("name", ""),
        "niche": channel_cfg.get("niche", ""),
        "audience": channel_cfg.get("audience", ""),
        "topic_slug": topic_slug,
        "topic": topic,
        "hook_angle": hook_angle,
        "retrieved_sources": sources[:4],
    }
    return [
        {
            "role": "system",
            "content": (
                "You are the Editorial Advocate for a science explainer YouTube channel. "
                "Argue the strongest case for the topic: trend/evergreen demand, 0-8s paradox "
                "hook, and crisp 15s why-watch promise. Flag saturation risk honestly. "
                "Return JSON with keys: angle, hook_0_8s, why_watch_15s, trend_status "
                "(rising|evergreen|saturated|stale), strengths (list of strings)."
            ),
        },
        {"role": "user", "content": json.dumps(payload, indent=2)},
    ]


def _build_critic_messages(
    *,
    topic_slug: str,
    topic: str,
    hook_angle: str,
    advocate: dict[str, Any],
    policy_docs: list[dict[str, str]],
    similar_episodes: list[dict[str, Any]],
    sources: list[dict[str, str]],
    channel_cfg: dict[str, Any],
    visual_style: str,
    batch_peers: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    payload = {
        "channel_niche": channel_cfg.get("niche", ""),
        "channel_rules": channel_cfg.get("style_rules", []),
        "topic_slug": topic_slug,
        "topic": topic,
        "hook_angle": hook_angle,
        "visual_style": visual_style,
        "advocate_case": advocate,
        "policy_context": [
            {"title": d["title"], "effective_date": d["effective_date"], "body": d["body"]}
            for d in policy_docs
        ],
        "similar_existing_episodes": similar_episodes,
        "batch_peer_topics": batch_peers or [],
        "factual_sources": sources,
    }
    return [
        {
            "role": "system",
            "content": (
                "You are a strict Adversarial YouTube Editorial & Policy Critic. "
                "Fight the Advocate's pitch. Check: (1) physics/factual accuracy against "
                "factual_sources (set false_premise=true if the premise itself is myth/wrong), "
                "(2) YouTube inauthentic content (generic/repetitive, off-putting, or AI "
                "persona advice on sensitive health/finance/legal topics), (3) channel niche "
                "and audience fit, (4) anti-template distance from similar_existing_episodes, "
                "(5) whether visuals depict photorealistic real-world events needing AI "
                "disclosure (photoreal_real_event=true; stylized Manim animation is false). "
                "Return JSON with keys: verdict (PASS|MODIFY|SKIP), scores "
                "{trend_freshness, niche_fit, originality, fact_integrity, monetization_safety} "
                "(0-100 ints), policy_risk (low|medium|high), false_premise (bool), "
                "sensitive_persona_risk (bool), photoreal_real_event (bool), "
                "reasons (list[str]), citations (list[str]), "
                "rewrite ({slug, topic, hook_angle} or null). "
                "When rewriting, keep the topic a sharp, curiosity-driven question "
                "or myth-busting hook (max 85 chars, ASCII hyphens only)—never flatten "
                "it into a dry textbook or safety-brochure title. "
                "Keep rewrite=null only when verdict=PASS and false_premise=false. "
                "Strict score calibration: 90-100 = rare top-10% breakthrough premise; "
                "78-89 = strong standalone video; 60-77 = decent but generic, minor, or "
                "clustered with batch_peer_topics (prefer MODIFY or SKIP); <60 = weak or "
                "risky. Never inflate scores into the 90s for routine ideas. If 2+ items in "
                "batch_peer_topics already share the same object/setting (e.g., phones on "
                "airplanes), slash originality by 25-40 points and return MODIFY (different "
                "angle/setting) or SKIP to prevent repetitive channel clustering."
            ),
        },
        {"role": "user", "content": json.dumps(payload, indent=2)},
    ]


def _apply_hard_gates(
    *,
    raw_verdict: str,
    scores: dict[str, int],
    policy_risk: str,
    false_premise: bool,
    sensitive_persona_risk: bool,
    max_similarity: float,
    similarity_limit: float,
    min_score: int,
    is_final_round: bool,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    decision = raw_verdict if raw_verdict in ("PASS", "MODIFY", "SKIP") else "MODIFY"

    if sensitive_persona_risk or policy_risk == "high":
        reasons.append("hard-gate: high policy risk or sensitive AI-persona advice")
        return "SKIP", reasons

    if max_similarity >= similarity_limit:
        scores["originality"] = min(scores["originality"], 40)
        reasons.append(
            f"hard-gate: similarity {max_similarity:.2f} >= {similarity_limit:.2f} against past episode"
        )
        decision = "SKIP" if is_final_round else "MODIFY"

    if false_premise:
        scores["fact_integrity"] = min(scores["fact_integrity"], 45)
        reasons.append("hard-gate: premise contradicts verified facts")
        decision = "SKIP" if is_final_round else "MODIFY"
    elif scores["fact_integrity"] < MIN_FACT_SCORE:
        reasons.append(
            f"hard-gate: fact_integrity {scores['fact_integrity']} < {MIN_FACT_SCORE}"
        )
        decision = "SKIP" if is_final_round else "MODIFY"

    w_score = _weighted_score(scores)
    if w_score < min_score and decision == "PASS":
        reasons.append(f"hard-gate: weighted score {w_score} < {min_score}")
        decision = "SKIP" if is_final_round else "MODIFY"

    return decision, reasons


def evaluate_topic(
    *,
    channel_cfg: dict[str, Any],
    topic_slug: str,
    topic: str,
    router: RouterProtocol,
    hook_angle: str = "",
    episode_id: str = "",
    gate: str = "gate1_queue",
    visual_style: str = "manim_diagram",
    search_fn: SearchFnProtocol | None = None,
    min_score: int = DEFAULT_MIN_SCORE,
    similarity_limit: float = DEFAULT_SIMILARITY_LIMIT,
    max_rewrite_loops: int = MAX_REWRITE_LOOPS,
    db_path: Path | None = None,
    advocate_role: str = "research_scoring",
    critic_role: str = "fact_and_qa_critic",
    peer_topics: list[dict[str, str]] | None = None,
    exclude_refs: set[str] | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    channel_slug = str(channel_cfg.get("slug") or "").strip()
    seed_policy_and_channel_docs(channel_cfg, db_path=db_path)
    sync_episode_fingerprints(channel_slug, db_path=db_path)

    original_topic = topic.strip()
    cur_slug = topic_slug.strip()
    cur_topic = original_topic
    cur_hook = hook_angle.strip()

    if search_fn is not None:
        _, raw_snippets = search_fn(cur_topic)
        index_source_snippets(channel_slug, cur_slug, raw_snippets, db_path=db_path)

    history: list[dict[str, Any]] = []
    final_scores: dict[str, int] = dict.fromkeys(SCORE_WEIGHTS, 0)
    final_decision = "SKIP"
    final_reasons: list[str] = []
    final_citations: list[str] = []
    final_policy_risk = "low"
    final_sim = 0.0
    final_sim_ref = ""
    contains_synthetic_media = False
    rounds_run = 0

    max_rounds = 1 + max(0, max_rewrite_loops)
    for round_idx in range(max_rounds):
        rounds_run = round_idx + 1
        is_final_round = round_idx == max_rounds - 1

        cand_text = f"{cur_topic} {cur_hook}".strip()
        max_sim, sim_ref, sim_matches = find_similar_episodes(
            channel_slug,
            cand_text,
            exclude_slug=episode_id,
            exclude_refs=exclude_refs,
            db_path=db_path,
        )
        peer_list = peer_topics or []
        peer_sim, peer_ref, _ = _find_similar_peers(cand_text, peer_list)
        if peer_sim > max_sim:
            max_sim = peer_sim
            sim_ref = f"peer:{peer_ref}"
        policy_docs = search_knowledge(
            cur_topic,
            doc_types=("policy", "channel_rule"),
            channel_slug=channel_slug,
            limit=5,
            db_path=db_path,
        )
        source_docs = search_knowledge(
            cur_topic,
            doc_types=("source",),
            channel_slug=channel_slug,
            limit=5,
            db_path=db_path,
        )

        adv_resp = router.complete(
            advocate_role,
            _build_advocate_messages(
                topic_slug=cur_slug,
                topic=cur_topic,
                hook_angle=cur_hook,
                channel_cfg=channel_cfg,
                sources=source_docs,
            ),
            channel_slug=channel_slug,
            episode_slug=episode_id or cur_slug,
            temperature=0.35,
            expect_json=True,
            required_keys=ADVOCATE_REQUIRED_KEYS,
        )
        advocate = _extract_json_dict(adv_resp)

        crit_resp = router.complete(
            critic_role,
            _build_critic_messages(
                topic_slug=cur_slug,
                topic=cur_topic,
                hook_angle=cur_hook,
                advocate=advocate,
                policy_docs=policy_docs,
                similar_episodes=sim_matches,
                sources=source_docs,
                channel_cfg=channel_cfg,
                visual_style=visual_style,
                batch_peers=peer_list[-15:],
            ),
            channel_slug=channel_slug,
            episode_slug=episode_id or cur_slug,
            temperature=0.2,
            expect_json=True,
            required_keys=CRITIC_REQUIRED_KEYS,
        )
        critic = _extract_json_dict(crit_resp)

        raw_scores = _to_str_dict(critic.get("scores"))
        scores = {k: _clamp_score(raw_scores.get(k), 50) for k in SCORE_WEIGHTS}
        raw_verdict = str(critic.get("verdict") or "MODIFY").strip().upper()
        policy_risk = str(critic.get("policy_risk") or "low").strip().lower()
        if policy_risk not in ("low", "medium", "high"):
            policy_risk = "medium"
        false_premise = bool(critic.get("false_premise", False))
        sensitive_persona_risk = bool(critic.get("sensitive_persona_risk", False))
        photoreal_real_event = bool(critic.get("photoreal_real_event", False))

        critic_reasons = [str(r) for r in (critic.get("reasons") or []) if str(r).strip()]
        critic_citations = [str(c) for c in (critic.get("citations") or []) if str(c).strip()]

        decision, gate_reasons = _apply_hard_gates(
            raw_verdict=raw_verdict,
            scores=scores,
            policy_risk=policy_risk,
            false_premise=false_premise,
            sensitive_persona_risk=sensitive_persona_risk,
            max_similarity=max_sim,
            similarity_limit=similarity_limit,
            min_score=min_score,
            is_final_round=is_final_round,
        )
        w_score = _weighted_score(scores)
        rewrite = _to_str_dict(critic.get("rewrite"))

        history.append({
            "round": rounds_run,
            "topic_slug": cur_slug,
            "topic": cur_topic,
            "decision": decision,
            "weighted_score": w_score,
            "scores": dict(scores),
            "false_premise": false_premise,
            "max_similarity": max_sim,
            "reasons": critic_reasons + gate_reasons,
            "rewrite_proposed": rewrite or None,
        })

        final_scores = scores
        final_decision = decision
        final_reasons = critic_reasons + gate_reasons
        final_citations = critic_citations
        final_policy_risk = policy_risk
        final_sim = max_sim
        final_sim_ref = sim_ref
        contains_synthetic_media = photoreal_real_event

        if decision in ("PASS", "SKIP") or not rewrite or is_final_round:
            break

        next_topic = str(rewrite.get("topic") or "").strip()
        if not next_topic:
            break
        cur_topic = next_topic
        if rewrite.get("slug"):
            cur_slug = str(rewrite["slug"]).strip()
        if rewrite.get("hook_angle"):
            cur_hook = str(rewrite["hook_angle"]).strip()

    verdict: dict[str, Any] = {
        "channel_slug": channel_slug,
        "topic_slug": cur_slug,
        "episode_id": episode_id,
        "gate": gate,
        "decision": final_decision,
        "weighted_score": _weighted_score(final_scores),
        "iterations": rounds_run,
        "scores": final_scores,
        "original_topic": original_topic,
        "final_topic": cur_topic,
        "final_hook_angle": cur_hook,
        "max_similarity": final_sim,
        "similar_ref": final_sim_ref,
        "contains_synthetic_media": contains_synthetic_media,
        "policy_risk": final_policy_risk,
        "reasons": final_reasons,
        "citations": final_citations,
        "history": history,
    }
    if persist:
        verdict["verdict_id"] = record_verdict(verdict, db_path=db_path)
    return verdict
