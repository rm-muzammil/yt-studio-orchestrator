"""Lightweight SQLite FTS5 knowledge store and editorial verdict ledger."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.state_db import connect

_FTS_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_FTS_STOPWORDS = frozenset({
    "and",
    "are",
    "but",
    "can",
    "for",
    "from",
    "how",
    "into",
    "its",
    "near",
    "not",
    "the",
    "that",
    "this",
    "what",
    "when",
    "why",
    "with",
    "you",
    "your",
    "or",
    "an",
    "as",
    "at",
    "be",
    "by",
    "do",
    "does",
    "go",
    "if",
    "in",
    "is",
    "it",
    "no",
    "of",
    "on",
    "so",
    "to",
    "up",
    "us",
    "we",
    "will",
    "would",
    "could",
    "should",
    "about",
    "inside",
    "actually",
    "really",
})

POLICY_SEED_DOCS: tuple[dict[str, str], ...] = (
    {
        "doc_id": "policy:yt-inauthentic-2026-07",
        "doc_type": "policy",
        "title": "YouTube Inauthentic Content Policy (July 2025 / July 2026)",
        "source_ref": "https://support.google.com/youtube/answer/1311392",
        "effective_date": "2026-07-16",
        "body": (
            "Renamed from repetitious content on 2025-07-15 and split into three types on "
            "2026-07-16: (1) generic or repetitive template-made videos that feel interchangeable "
            "watching several in a row, (2) unsatisfying or off-putting content, and (3) AI "
            "personas giving advice on sensitive topics such as health, finance, or legal guidance. "
            "Reviewed holistically across channel theme, top videos, newest uploads, watch time, "
            "and metadata. Reused content policy remains separate and unchanged."
        ),
    },
    {
        "doc_id": "policy:yt-genai-disclosure",
        "doc_type": "policy",
        "title": "YouTube Altered or Synthetic (GenAI) Content Disclosure",
        "source_ref": "https://support.google.com/youtube/answer/14328491",
        "effective_date": "2026-05-01",
        "body": (
            "Disclosure is required when realistic AI-generated or meaningfully altered content "
            "makes a real person appear to say or do something they did not, alters footage of a "
            "real event or place, generates a realistic scene that did not occur, or makes AI "
            "music the main focus. Disclosure is NOT required for clearly non-realistic content "
            "such as stylized animation/Manim diagrams or production assistance (scripts, outlines, "
            "titles, thumbnails, infographics, captions). YouTube may auto-label via internal "
            "detection, YouTube GenAI tools, or C2PA metadata. Disclosure alone does not limit "
            "reach or monetization."
        ),
    },
    {
        "doc_id": "policy:yt-ypp-2027-02",
        "doc_type": "policy",
        "title": "YPP Eligibility & Activity Thresholds (Feb 1, 2027)",
        "source_ref": "https://support.google.com/youtube/answer/12843009",
        "effective_date": "2027-02-01",
        "body": (
            "Starting 2027-02-01, new creators applying for full ads and Premium revenue sharing "
            "need 8,000 qualified watch hours in 365 days or 20 million qualified Shorts views in "
            "90 days (Fan Funding/Shopping remains 500 subscribers with 3,000 watch hours or 3M "
            "Shorts views). Ongoing Shorts Creator Pool revenue sharing requires 10M qualified "
            "Shorts views per 90 days. Active channel requirement: 1,000 qualified watch hours "
            "(365d), 1M qualified Shorts views (90d), or 2 long-form videos / 5 Shorts per 90 days. "
            "Prioritize watch-hour depth, retention, and original insight over filler volume."
        ),
    },
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def tokenize_text(text: str) -> set[str]:
    return {t for t in _FTS_TOKEN_RE.findall(text.lower()) if t not in _FTS_STOPWORDS}


def jaccard_sim(tokens_a: set[str], tokens_b: set[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    inter = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return inter / union if union else 0.0


def build_fts_query(text: str, max_terms: int = 12) -> str:
    seen: list[str] = []
    for tok in _FTS_TOKEN_RE.findall(text.lower()):
        if tok in _FTS_STOPWORDS or tok in seen:
            continue
        seen.append(tok)
        if len(seen) >= max_terms:
            break
    if not seen:
        return ""
    return " OR ".join(f'"{tok}"' for tok in seen)


def ensure_knowledge_tables(db_path: Path | None = None) -> None:
    conn = connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS knowledge_docs (
                doc_id TEXT PRIMARY KEY,
                channel_slug TEXT NOT NULL DEFAULT '',
                doc_type TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                source_ref TEXT NOT NULL DEFAULT '',
                effective_date TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                doc_id UNINDEXED,
                channel_slug UNINDEXED,
                doc_type UNINDEXED,
                title,
                body
            );

            CREATE TABLE IF NOT EXISTS editorial_verdicts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_slug TEXT NOT NULL,
                topic_slug TEXT NOT NULL,
                episode_id TEXT NOT NULL DEFAULT '',
                gate TEXT NOT NULL,
                decision TEXT NOT NULL,
                weighted_score INTEGER NOT NULL,
                iterations INTEGER NOT NULL,
                scores_json TEXT NOT NULL,
                original_topic TEXT NOT NULL,
                final_topic TEXT NOT NULL,
                final_hook_angle TEXT NOT NULL DEFAULT '',
                max_similarity REAL NOT NULL DEFAULT 0.0,
                similar_ref TEXT NOT NULL DEFAULT '',
                contains_synthetic_media INTEGER NOT NULL DEFAULT 0,
                policy_risk TEXT NOT NULL DEFAULT 'low',
                reasons_json TEXT NOT NULL,
                citations_json TEXT NOT NULL,
                history_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def upsert_doc(
    *,
    doc_id: str,
    doc_type: str,
    title: str,
    body: str,
    channel_slug: str = "",
    source_ref: str = "",
    effective_date: str = "",
    db_path: Path | None = None,
) -> None:
    ensure_knowledge_tables(db_path)
    now = _now_iso()
    conn = connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO knowledge_docs
                (doc_id, channel_slug, doc_type, title, body, source_ref, effective_date, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(doc_id) DO UPDATE SET
                channel_slug = excluded.channel_slug,
                doc_type = excluded.doc_type,
                title = excluded.title,
                body = excluded.body,
                source_ref = excluded.source_ref,
                effective_date = excluded.effective_date,
                updated_at = excluded.updated_at
            """,
            (doc_id, channel_slug, doc_type, title, body, source_ref, effective_date, now),
        )
        conn.execute("DELETE FROM knowledge_fts WHERE doc_id = ?", (doc_id,))
        conn.execute(
            "INSERT INTO knowledge_fts (doc_id, channel_slug, doc_type, title, body) VALUES (?, ?, ?, ?, ?)",
            (doc_id, channel_slug, doc_type, title, body),
        )
        conn.commit()
    finally:
        conn.close()


def seed_policy_and_channel_docs(channel_cfg: dict[str, Any], db_path: Path | None = None) -> int:
    ensure_knowledge_tables(db_path)
    count = 0
    for doc in POLICY_SEED_DOCS:
        upsert_doc(
            doc_id=doc["doc_id"],
            doc_type=doc["doc_type"],
            title=doc["title"],
            body=doc["body"],
            channel_slug="",
            source_ref=doc["source_ref"],
            effective_date=doc["effective_date"],
            db_path=db_path,
        )
        count += 1

    slug = str(channel_cfg.get("slug") or "").strip()
    if slug:
        rules = channel_cfg.get("style_rules") or []
        rules_text = " ".join(str(r) for r in rules) if isinstance(rules, list) else str(rules)
        body = (
            f"Channel: {channel_cfg.get('name', slug)}. "
            f"Niche: {channel_cfg.get('niche', '')}. "
            f"Audience: {channel_cfg.get('audience', '')}. "
            f"Made for kids: {bool(channel_cfg.get('made_for_kids', False))}. "
            f"Rules: {rules_text}"
        )
        upsert_doc(
            doc_id=f"channel_rule:{slug}",
            doc_type="channel_rule",
            title=f"{channel_cfg.get('name', slug)} Editorial Rules",
            body=body,
            channel_slug=slug,
            source_ref=f"channels/{slug}/channel.yaml",
            effective_date=_now_iso()[:10],
            db_path=db_path,
        )
        count += 1
    return count


def sync_episode_fingerprints(channel_slug: str, db_path: Path | None = None) -> int:
    ensure_knowledge_tables(db_path)
    conn = connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, episode_slug, title, topic, stage FROM episodes WHERE channel_slug = ?",
            (channel_slug,),
        ).fetchall()
    except sqlite3.OperationalError:
        return 0
    finally:
        conn.close()

    count = 0
    for row in rows:
        ep_id = str(row["id"])
        ep_slug = str(row["episode_slug"])
        title = str(row["title"] or ep_slug)
        topic = str(row["topic"] or "")
        stage = str(row["stage"] or "")
        upsert_doc(
            doc_id=f"episode:{ep_id}",
            doc_type="episode",
            title=title,
            body=topic if topic else ep_slug.replace("-", " "),
            channel_slug=channel_slug,
            source_ref=ep_id,
            db_path=db_path,
        )
        count += 1
    return count


def index_source_snippets(
    channel_slug: str,
    topic_slug: str,
    snippets: list[dict[str, str]],
    db_path: Path | None = None,
) -> int:
    count = 0
    for idx, item in enumerate(snippets[:8]):
        title = str(item.get("title") or "").strip()
        snippet = str(item.get("snippet") or item.get("description") or "").strip()
        url = str(item.get("url") or item.get("link") or "").strip()
        if not (title or snippet):
            continue
        upsert_doc(
            doc_id=f"source:{channel_slug}:{topic_slug}:{idx}",
            doc_type="source",
            title=title or f"Source {idx + 1} for {topic_slug}",
            body=snippet,
            channel_slug=channel_slug,
            source_ref=url,
            effective_date=_now_iso()[:10],
            db_path=db_path,
        )
        count += 1
    return count


def search_knowledge(
    query: str,
    *,
    doc_types: tuple[str, ...] | None = None,
    channel_slug: str | None = None,
    limit: int = 6,
    db_path: Path | None = None,
) -> list[dict[str, str]]:
    ensure_knowledge_tables(db_path)
    fts_q = build_fts_query(query)
    conn = connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        where_parts: list[str] = []
        params: list[Any] = []
        if doc_types:
            ph = ",".join("?" for _ in doc_types)
            where_parts.append(f"d.doc_type IN ({ph})")
            params.extend(doc_types)
        if channel_slug is not None:
            where_parts.append("(d.channel_slug = ? OR d.channel_slug = '')")
            params.append(channel_slug)

        where_sql = (" AND " + " AND ".join(where_parts)) if where_parts else ""
        if fts_q:
            sql = (
                "SELECT d.doc_id, d.doc_type, d.title, d.body, d.source_ref, d.effective_date "
                "FROM knowledge_fts f "
                "JOIN knowledge_docs d ON d.doc_id = f.doc_id "
                f"WHERE knowledge_fts MATCH ?{where_sql} "
                "ORDER BY bm25(knowledge_fts) "
                "LIMIT ?"
            )
            rows = conn.execute(sql, [fts_q, *params, limit]).fetchall()
        else:
            rows = []

        if not rows:
            fallback_where = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
            sql_fb = (
                "SELECT doc_id, doc_type, title, body, source_ref, effective_date "
                f"FROM knowledge_docs d {fallback_where} "
                "ORDER BY updated_at DESC LIMIT ?"
            )
            rows = conn.execute(sql_fb, [*params, limit]).fetchall()

        return [
            {
                "doc_id": str(r["doc_id"]),
                "doc_type": str(r["doc_type"]),
                "title": str(r["title"]),
                "body": str(r["body"]),
                "source_ref": str(r["source_ref"]),
                "effective_date": str(r["effective_date"]),
            }
            for r in rows
        ]
    finally:
        conn.close()


def find_similar_episodes(
    channel_slug: str,
    candidate_text: str,
    *,
    exclude_slug: str = "",
    exclude_refs: set[str] | None = None,
    db_path: Path | None = None,
) -> tuple[float, str, list[dict[str, Any]]]:
    ensure_knowledge_tables(db_path)
    cand_tokens = tokenize_text(candidate_text)
    if not cand_tokens:
        return 0.0, "", []

    conn = connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT doc_id, title, body, source_ref FROM knowledge_docs "
            "WHERE doc_type = 'episode' AND channel_slug = ?",
            (channel_slug,),
        ).fetchall()
    finally:
        conn.close()

    excluded: set[str] = set()
    if exclude_slug:
        excluded.add(exclude_slug)
    if exclude_refs:
        excluded.update(r for r in exclude_refs if r)
    scored: list[dict[str, Any]] = []
    for row in rows:
        source_ref = str(row["source_ref"])
        if excluded and (source_ref in excluded or str(row["doc_id"]) in excluded):
            continue
        ref_text = f"{row['title']} {row['body']}"
        sim = jaccard_sim(cand_tokens, tokenize_text(ref_text))
        if sim > 0.0:
            scored.append({
                "ref": source_ref or str(row["doc_id"]),
                "title": str(row["title"]),
                "similarity": round(sim, 3),
            })
    scored.sort(key=lambda x: float(x["similarity"]), reverse=True)
    if not scored:
        return 0.0, "", []
    top = scored[0]
    return float(top["similarity"]), str(top["ref"]), scored[:5]


def record_verdict(verdict: dict[str, Any], db_path: Path | None = None) -> int:
    ensure_knowledge_tables(db_path)
    conn = connect(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO editorial_verdicts (
                channel_slug, topic_slug, episode_id, gate, decision,
                weighted_score, iterations, scores_json, original_topic,
                final_topic, final_hook_angle, max_similarity, similar_ref,
                contains_synthetic_media, policy_risk, reasons_json,
                citations_json, history_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(verdict["channel_slug"]),
                str(verdict["topic_slug"]),
                str(verdict.get("episode_id", "")),
                str(verdict.get("gate", "gate1_queue")),
                str(verdict["decision"]),
                int(verdict["weighted_score"]),
                int(verdict["iterations"]),
                json.dumps(verdict.get("scores", {})),
                str(verdict["original_topic"]),
                str(verdict["final_topic"]),
                str(verdict.get("final_hook_angle", "")),
                float(verdict.get("max_similarity", 0.0)),
                str(verdict.get("similar_ref", "")),
                1 if verdict.get("contains_synthetic_media") else 0,
                str(verdict.get("policy_risk", "low")),
                json.dumps(verdict.get("reasons", [])),
                json.dumps(verdict.get("citations", [])),
                json.dumps(verdict.get("history", [])),
                _now_iso(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


def list_verdicts(channel_slug: str, limit: int = 20, db_path: Path | None = None) -> list[dict[str, Any]]:
    ensure_knowledge_tables(db_path)
    conn = connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT * FROM editorial_verdicts WHERE channel_slug = ? ORDER BY id DESC LIMIT ?",
            (channel_slug, limit),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            out.append({
                "id": int(r["id"]),
                "topic_slug": str(r["topic_slug"]),
                "gate": str(r["gate"]),
                "decision": str(r["decision"]),
                "weighted_score": int(r["weighted_score"]),
                "iterations": int(r["iterations"]),
                "original_topic": str(r["original_topic"]),
                "final_topic": str(r["final_topic"]),
                "max_similarity": float(r["max_similarity"]),
                "contains_synthetic_media": bool(r["contains_synthetic_media"]),
                "policy_risk": str(r["policy_risk"]),
                "reasons": json.loads(str(r["reasons_json"])),
                "citations": json.loads(str(r["citations_json"])),
                "created_at": str(r["created_at"]),
            })
        return out
    finally:
        conn.close()


def get_latest_verdict(
    channel_slug: str,
    *,
    episode_id: str = "",
    topic_slug: str = "",
    gate: str = "",
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    ensure_knowledge_tables(db_path)
    clauses = ["channel_slug = ?"]
    params: list[Any] = [channel_slug]
    if episode_id:
        clauses.append("episode_id = ?")
        params.append(episode_id)
    if topic_slug:
        clauses.append("topic_slug = ?")
        params.append(topic_slug)
    if gate:
        clauses.append("gate = ?")
        params.append(gate)
    sql = (
        "SELECT * FROM editorial_verdicts WHERE "
        + " AND ".join(clauses)
        + " ORDER BY id DESC LIMIT 1"
    )
    conn = connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(sql, params).fetchone()
        if not row:
            return None
        return {
            "id": int(row["id"]),
            "channel_slug": str(row["channel_slug"]),
            "topic_slug": str(row["topic_slug"]),
            "episode_id": str(row["episode_id"]),
            "gate": str(row["gate"]),
            "decision": str(row["decision"]),
            "weighted_score": int(row["weighted_score"]),
            "contains_synthetic_media": bool(row["contains_synthetic_media"]),
            "policy_risk": str(row["policy_risk"]),
            "reasons": json.loads(str(row["reasons_json"])),
            "citations": json.loads(str(row["citations_json"])),
            "created_at": str(row["created_at"]),
        }
    finally:
        conn.close()
