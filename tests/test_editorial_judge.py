"""Contract tests for C0 knowledge store (FTS5) and adversarial editorial council."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from core.editorial_judge import evaluate_topic
from core.knowledge_store import (
    ensure_knowledge_tables,
    find_similar_episodes,
    index_source_snippets,
    list_verdicts,
    search_knowledge,
    seed_policy_and_channel_docs,
)
from core.state_db import init_db, upsert_channel, upsert_episode


class _QueuedRouter:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls: list[str] = []
        self.expect_json_flags: list[bool] = []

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
    ) -> dict[str, Any]:
        self.calls.append(role)
        self.expect_json_flags.append(expect_json)
        return self._responses[len(self.calls) - 1]


if TYPE_CHECKING:
    from core.editorial_judge import RouterProtocol
    from core.llm_router import LLMRouter

    _check_llm_router: RouterProtocol = LLMRouter()
    _check_queued_router: RouterProtocol = _QueuedRouter([])


def _seed_cfg() -> dict[str, Any]:
    return {
        "slug": "ilm-decode",
        "name": "Ilm Decode",
        "niche": "science-explainers",
        "audience": "curious viewers aged 16-35",
        "made_for_kids": False,
        "style_rules": ["Verify every physics claim and number."],
    }


def test_knowledge_store_fts_and_similarity(tmp_path: Path) -> None:
    db = tmp_path / "studio.db"
    init_db(db)
    cfg = _seed_cfg()
    upsert_channel(cfg, db_path=db)
    ensure_knowledge_tables(db)
    assert seed_policy_and_channel_docs(cfg, db_path=db) == 4

    index_source_snippets(
        "ilm-decode",
        "solar-flare",
        [
            {
                "title": "NASA Solar Storms",
                "snippet": "Solar flares disrupt radio and power grids; they do not block sunlight.",
                "url": "https://science.nasa.gov/sun/solar-storms/",
            }
        ],
        db_path=db,
    )

    # Punctuation / FTS5 operators must never raise OperationalError
    hits = search_knowledge('"solar-flare?" AND NOT sunlight', channel_slug="ilm-decode", db_path=db)
    assert any(h["doc_type"] == "source" for h in hits)

    policy_hits = search_knowledge("inauthentic repetitive AI persona", doc_types=("policy",), db_path=db)
    assert any("2026-07-16" in h["effective_date"] for h in policy_hits)

    upsert_episode(
        channel_slug="ilm-decode",
        episode_slug="003-mpemba-effect",
        title="Why Hot Water Freezes Faster Than Cold Water",
        topic="Mpemba effect hot water freezing faster than cold water",
        stage="voiced",
        db_path=db,
    )
    from core.knowledge_store import sync_episode_fingerprints

    assert sync_episode_fingerprints("ilm-decode", db_path=db) == 1
    sim, ref, _ = find_similar_episodes(
        "ilm-decode",
        "Why hot water freezes faster than cold water Mpemba effect",
        db_path=db,
    )
    assert sim >= 0.55
    assert "003-mpemba-effect" in ref
    # Gate 1 passes empty episode_id so "mpemba-effect" must not self-exclude "ilm-decode:003-mpemba-effect"
    sim_excl, _, _ = find_similar_episodes(
        "ilm-decode",
        "Why hot water freezes faster than cold water Mpemba effect",
        exclude_slug="ilm-decode:003-mpemba-effect",
        db_path=db,
    )
    assert sim_excl == 0.0


def test_judge_rewrites_false_premise_solar_flare(tmp_path: Path) -> None:
    db = tmp_path / "studio.db"
    init_db(db)
    cfg = _seed_cfg()
    upsert_channel(cfg, db_path=db)

    def fake_search(query: str) -> tuple[str, list[dict[str, str]]]:
        return (
            "stub",
            [
                {
                    "title": "NOAA Space Weather",
                    "snippet": "Coronal mass ejections trigger geomagnetic storms, not darkness.",
                    "url": "https://www.swpc.noaa.gov/",
                }
            ],
        )

    router = _QueuedRouter([
        # Round 1 advocate + critic (flags false premise and proposes accurate rewrite)
        {"json": {"angle": "Apocalyptic darkness", "trend_status": "evergreen"}},
        {
            "json": {
                "verdict": "PASS",
                "scores": {
                    "trend_freshness": 85,
                    "niche_fit": 90,
                    "originality": 90,
                    "fact_integrity": 88,
                    "monetization_safety": 95,
                },
                "policy_risk": "low",
                "false_premise": True,
                "sensitive_persona_risk": False,
                "photoreal_real_event": False,
                "reasons": ["Solar flares cannot block sunlight on Earth."],
                "citations": ["https://www.swpc.noaa.gov/"],
                "rewrite": {
                    "slug": "carrington-event-grid",
                    "topic": "What happens if a Carrington-level solar storm hits modern power grids?",
                    "hook_angle": "Your lights don't dim because sunlight vanishes—they blow out from the ground.",
                },
            }
        },
        # Round 2 advocate + critic (clean pass)
        {"json": {"angle": "Real geomagnetic grid risk", "trend_status": "evergreen"}},
        {
            "json": {
                "verdict": "PASS",
                "scores": {
                    "trend_freshness": 86,
                    "niche_fit": 94,
                    "originality": 91,
                    "fact_integrity": 92,
                    "monetization_safety": 95,
                },
                "policy_risk": "low",
                "false_premise": False,
                "sensitive_persona_risk": False,
                "photoreal_real_event": False,
                "reasons": ["Physics premise matches NOAA evidence."],
                "citations": ["https://www.swpc.noaa.gov/"],
                "rewrite": None,
            }
        },
    ])

    verdict = evaluate_topic(
        channel_cfg=cfg,
        topic_slug="solar-flare-darkness",
        topic="What would happen if a massive solar flare blocked sunlight on Earth?",
        router=router,
        search_fn=fake_search,
        db_path=db,
    )
    assert verdict["decision"] == "PASS"
    assert verdict["iterations"] == 2
    assert verdict["topic_slug"] == "carrington-event-grid"
    assert verdict["original_topic"] != verdict["final_topic"]
    assert verdict["contains_synthetic_media"] is False
    assert len(list_verdicts("ilm-decode", db_path=db)) == 1
    assert all(router.expect_json_flags)


def test_judge_hard_skips_sensitive_persona_and_duplicate(tmp_path: Path) -> None:
    db = tmp_path / "studio.db"
    init_db(db)
    cfg = _seed_cfg()
    upsert_channel(cfg, db_path=db)

    # 1. Sensitive AI persona must be forced to SKIP even if critic returns PASS
    r_persona = _QueuedRouter([
        {"json": {"angle": "Medical advice"}},
        {
            "json": {
                "verdict": "PASS",
                "scores": {
                    "trend_freshness": 95,
                    "niche_fit": 85,
                    "originality": 90,
                    "fact_integrity": 90,
                    "monetization_safety": 90,
                },
                "policy_risk": "medium",
                "false_premise": False,
                "sensitive_persona_risk": True,
                "photoreal_real_event": False,
                "reasons": ["AI host giving personal medical dosing advice."],
                "citations": ["https://support.google.com/youtube/answer/1311392"],
                "rewrite": None,
            }
        },
    ])
    v1 = evaluate_topic(
        channel_cfg=cfg,
        topic_slug="dose-guide",
        topic="Exact supplement dose you should take daily",
        router=r_persona,
        db_path=db,
    )
    assert v1["decision"] == "SKIP"
    assert any("sensitive AI-persona" in r for r in v1["reasons"])

    # 2. Near-duplicate against past episode on final round must be forced to SKIP
    upsert_episode(
        channel_slug="ilm-decode",
        episode_slug="002-round-windows",
        title="Why Airplane Windows Are Round",
        topic="Why airplane windows are round stress concentration corners",
        stage="uploaded",
        db_path=db,
    )
    r_dup = _QueuedRouter([
        {"json": {"angle": "Repeat"}},
        {
            "json": {
                "verdict": "PASS",
                "scores": {
                    "trend_freshness": 85,
                    "niche_fit": 90,
                    "originality": 95,
                    "fact_integrity": 95,
                    "monetization_safety": 95,
                },
                "policy_risk": "low",
                "false_premise": False,
                "sensitive_persona_risk": False,
                "photoreal_real_event": True,
                "reasons": ["Good physics"],
                "citations": [],
                "rewrite": None,
            }
        },
    ])
    v2 = evaluate_topic(
        channel_cfg=cfg,
        topic_slug="round-plane-windows-again",
        topic="Why airplane windows are round stress concentration corners",
        router=r_dup,
        max_rewrite_loops=0,
        db_path=db,
    )
    assert v2["decision"] == "SKIP"
    assert v2["contains_synthetic_media"] is True
    assert v2["max_similarity"] >= 0.55


def test_judge_queue_preview_apply_and_skip_already_judged(tmp_path: Path) -> None:
    from core.editorial_queue import judge_queue
    from core.state_db import connect
    from core.topic_scout import ensure_queue_table

    db = tmp_path / "studio.db"
    ensure_queue_table(db)
    cfg = _seed_cfg()
    upsert_channel(cfg, db_path=db)

    conn = connect(db)
    try:
        conn.executemany(
            "INSERT INTO topic_queue (channel_slug, slug, topic, hook_angle, score, source, notes, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    "ilm-decode",
                    "solar-flare-darkness",
                    "What if a solar flare blocked sunlight?",
                    "",
                    88,
                    "llm",
                    "seed note",
                    "queued",
                    "2026-12-27T00:00:00+00:00",
                ),
                (
                    "ilm-decode",
                    "bad-medical-dose",
                    "Exact daily pill dose you should take",
                    "",
                    70,
                    "llm",
                    "",
                    "queued",
                    "2026-12-27T00:00:00+00:00",
                ),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    def _responses() -> list[dict[str, Any]]:
        return [
            # Row 1 (score 88): round 1 false premise -> rewrite with dirty slug -> round 2 PASS
            {"json": {"angle": "darkness", "hook_0_8s": "Dark", "why_watch_15s": "Why", "trend_status": "evergreen"}},
            {
                "json": {
                    "verdict": "PASS",
                    "scores": {
                        "trend_freshness": 85,
                        "niche_fit": 90,
                        "originality": 90,
                        "fact_integrity": 80,
                        "monetization_safety": 95,
                    },
                    "policy_risk": "low",
                    "false_premise": True,
                    "sensitive_persona_risk": False,
                    "photoreal_real_event": False,
                    "reasons": ["Solar flares cannot block sunlight."],
                    "citations": [],
                    "rewrite": {
                        "slug": "Carrington Event / Grid!",
                        "topic": "What happens if a Carrington-level solar storm hits modern grids?",
                        "hook_angle": "The blackout starts underground.",
                    },
                }
            },
            {"json": {"angle": "grid", "hook_0_8s": "Grid", "why_watch_15s": "Why", "trend_status": "evergreen"}},
            {
                "json": {
                    "verdict": "PASS",
                    "scores": {
                        "trend_freshness": 88,
                        "niche_fit": 94,
                        "originality": 90,
                        "fact_integrity": 92,
                        "monetization_safety": 95,
                    },
                    "policy_risk": "low",
                    "false_premise": False,
                    "sensitive_persona_risk": False,
                    "photoreal_real_event": False,
                    "reasons": ["Verified CME mechanism."],
                    "citations": [],
                    "rewrite": None,
                }
            },
            # Row 2 (score 70): hard SKIP
            {"json": {"angle": "dose", "hook_0_8s": "Dose", "why_watch_15s": "Why", "trend_status": "rising"}},
            {
                "json": {
                    "verdict": "PASS",
                    "scores": {
                        "trend_freshness": 90,
                        "niche_fit": 80,
                        "originality": 85,
                        "fact_integrity": 85,
                        "monetization_safety": 80,
                    },
                    "policy_risk": "medium",
                    "false_premise": False,
                    "sensitive_persona_risk": True,
                    "photoreal_real_event": False,
                    "reasons": ["Sensitive medical dosing advice."],
                    "citations": [],
                    "rewrite": None,
                }
            },
        ]

    # Preview mode leaves topic_queue untouched
    preview = judge_queue(
        "ilm-decode",
        apply=False,
        use_search=False,
        sleep_s=0.0,
        channel_cfg=cfg,
        router=_QueuedRouter(_responses()),
        db_path=db,
    )
    assert preview["counts"] == {"PASS": 1, "MODIFY": 0, "SKIP": 1, "ERROR": 0}
    conn = connect(db)
    try:
        rows_before = [dict(r) for r in conn.execute("SELECT slug, status FROM topic_queue ORDER BY score DESC")]
    finally:
        conn.close()
    assert rows_before[0]["slug"] == "solar-flare-darkness"
    assert all(r["status"] == "queued" for r in rows_before)

    # Apply mode persists sanitized rewrite + skipped status
    applied = judge_queue(
        "ilm-decode",
        apply=True,
        use_search=False,
        sleep_s=0.0,
        channel_cfg=cfg,
        router=_QueuedRouter(_responses()),
        db_path=db,
    )
    assert applied["counts"] == {"PASS": 1, "MODIFY": 0, "SKIP": 1, "ERROR": 0}
    conn = connect(db)
    try:
        rows_after = [dict(r) for r in conn.execute("SELECT slug, topic, notes, status FROM topic_queue ORDER BY score DESC")]
    finally:
        conn.close()
    assert rows_after[0]["slug"] == "carrington-event-grid"
    assert rows_after[0]["status"] == "queued"
    assert "[gate1 PASS " in rows_after[0]["notes"]
    assert "seed note" in rows_after[0]["notes"]
    assert rows_after[1]["status"] == "skipped"
    assert "[gate1 SKIP " in rows_after[1]["notes"]

    # Re-run skips already-judged rows unless force=True
    rerun = judge_queue(
        "ilm-decode",
        apply=True,
        use_search=False,
        sleep_s=0.0,
        channel_cfg=cfg,
        router=_QueuedRouter([]),
        db_path=db,
    )
    assert rerun["evaluated"] == 0
    assert rerun["skipped_already_judged"] == 1


def test_judge_peer_cluster_similarity_detection(tmp_path: Path) -> None:
    db = tmp_path / "studio.db"
    init_db(db)
    cfg = _seed_cfg()
    upsert_channel(cfg, db_path=db)

    seen_payloads: list[str] = []

    class _CapturingRouter:
        def __init__(self, responses: list[dict[str, Any]]) -> None:
            self._responses = list(responses)
            self.calls = 0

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
        ) -> dict[str, Any]:
            if role == "fact_and_qa_critic":
                seen_payloads.append(messages[-1]["content"])
            res = self._responses[self.calls]
            self.calls += 1
            return res

    router = _CapturingRouter([
        {"json": {"angle": "repeat", "hook_0_8s": "h", "why_watch_15s": "w", "trend_status": "evergreen"}},
        {
            "json": {
                "verdict": "PASS",
                "scores": {
                    "trend_freshness": 85,
                    "niche_fit": 90,
                    "originality": 95,
                    "fact_integrity": 92,
                    "monetization_safety": 95,
                },
                "policy_risk": "low",
                "false_premise": False,
                "sensitive_persona_risk": False,
                "photoreal_real_event": False,
                "reasons": ["Solid physics"],
                "citations": [],
                "rewrite": None,
            }
        },
    ])
    verdict = evaluate_topic(
        channel_cfg=cfg,
        topic_slug="phone-explode-plane-2",
        topic="Can smartphones explode inside a plane pocket?",
        peer_topics=[
            {
                "slug": "phone-explosion-cabin",
                "topic": "Can a smartphone explode in your pocket on a plane?",
            }
        ],
        router=router,
        max_rewrite_loops=0,
        db_path=db,
    )
    assert verdict["decision"] == "SKIP"
    assert verdict["similar_ref"].startswith("peer:phone-explosion-cabin")
    assert verdict["max_similarity"] >= 0.55
    assert "batch_peer_topics" in seen_payloads[0]
    assert "phone-explosion-cabin" in seen_payloads[0]


def test_judge_queue_skips_post_rewrite_slug_collision(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from core.editorial_queue import judge_queue
    from core.state_db import connect
    from core.topic_scout import ensure_queue_table

    db = ensure_queue_table(tmp_path / "collision.db")
    with connect(db) as conn:
        conn.executemany(
            """
            INSERT INTO topic_queue
              (channel_slug, slug, topic, hook_angle, score, source, notes, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("ilm-decode", "existing-winner", "Existing topic", "", 90, "llm", "[gate1 PASS #1 score=90 sim=0.00]", "queued", "2026-12-27T06:00:00Z"),
                ("ilm-decode", "cand-a", "Topic A", "", 85, "llm", "", "queued", "2026-12-27T06:00:00Z"),
                ("ilm-decode", "cand-b", "Topic B", "", 80, "llm", "", "queued", "2026-12-27T06:00:00Z"),
                ("ilm-decode", "cand-c", "Topic C", "", 75, "llm", "", "queued", "2026-12-27T06:00:00Z"),
            ],
        )
        conn.commit()

    rewrites = {
        "cand-a": ("shared-rewrite", "MODIFY", 78),
        "cand-b": ("shared-rewrite", "MODIFY", 76),
        "cand-c": ("existing-winner", "PASS", 88),
    }

    def _fake_eval(**kwargs: Any) -> dict[str, Any]:
        slug = str(kwargs["topic_slug"])
        target_slug, decision, score = rewrites[slug]
        return {
            "verdict_id": 10,
            "decision": decision,
            "weighted_score": score,
            "max_similarity": 0.05,
            "topic_slug": target_slug,
            "final_topic": f"Rewritten {slug}",
            "final_hook_angle": "",
            "iterations": 1,
            "policy_risk": "low",
            "contains_synthetic_media": False,
            "reasons": ["mock reason"],
        }

    monkeypatch.setattr("core.editorial_queue.evaluate_topic", _fake_eval)

    res = judge_queue(
        "ilm-decode",
        limit=10,
        apply=True,
        use_search=False,
        sleep_s=0.0,
        persist=False,
        channel_cfg={"slug": "ilm-decode", "publishing": {"min_worthiness_score": 78}, "policy": {}},
        db_path=db,
    )
    assert res["counts"] == {"PASS": 0, "MODIFY": 1, "SKIP": 2, "ERROR": 0}
    with connect(db) as conn:
        rows = {
            int(r["id"]): (str(r["slug"]), str(r["status"]), str(r["notes"]))
            for r in conn.execute("SELECT id, slug, status, notes FROM topic_queue ORDER BY id").fetchall()
        }
    assert rows[2][0] == "shared-rewrite" and rows[2][1] == "queued"
    assert rows[3][0] == "cand-b" and rows[3][1] == "skipped" and "collision with #2" in rows[3][2]
    assert rows[4][0] == "cand-c" and rows[4][1] == "skipped" and "collision with #1" in rows[4][2]


def test_normalize_critic_score_upscales_ten_point_replies() -> None:
    from core.critic import _normalize_critic_score

    assert _normalize_critic_score(10, "pass") == 100
    assert _normalize_critic_score(9, "pass") == 90
    assert _normalize_critic_score(8.5, "revise") == 85
    assert _normalize_critic_score(0, "revise") == 0
    assert _normalize_critic_score(78, "pass") == 78
    assert _normalize_critic_score(140, "pass") == 100


def test_find_similar_episodes_honors_exclude_refs(tmp_path: Path) -> None:
    from core.knowledge_store import find_similar_episodes, sync_episode_fingerprints
    from core.state_db import init_db, upsert_channel, upsert_episode

    db = tmp_path / "sim_refs.db"
    init_db(db)
    upsert_channel(
        {"slug": "ilm-decode", "name": "Ilm Decode", "niche": "science", "renderer": "manim"},
        db_path=db,
    )
    parent_id = upsert_episode(
        "ilm-decode",
        "003-mpemba-effect",
        title="Mpemba Effect Hot Water Freezes Faster Than Cold",
        stage="packaged",
        db_path=db,
    )
    upsert_episode(
        "ilm-decode",
        "003-mpemba-effect-s1-short-angle",
        title="Mpemba Effect Hot Water Freezes Faster Than Cold Short",
        stage="packaged",
        db_path=db,
    )
    sync_episode_fingerprints("ilm-decode", db_path=db)

    sim_raw, ref_raw, _ = find_similar_episodes(
        "ilm-decode",
        "Mpemba Effect Hot Water Freezes Faster Than Cold Short",
        exclude_slug="ilm-decode:003-mpemba-effect-s1-short-angle",
        db_path=db,
    )
    assert sim_raw > 0.5 and "003-mpemba-effect" in ref_raw

    sim_ex, ref_ex, _ = find_similar_episodes(
        "ilm-decode",
        "Mpemba Effect Hot Water Freezes Faster Than Cold Short",
        exclude_slug="ilm-decode:003-mpemba-effect-s1-short-angle",
        exclude_refs={parent_id, "003-mpemba-effect"},
        db_path=db,
    )
    assert sim_ex == 0.0 and ref_ex == ""
