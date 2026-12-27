import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.analytics import get_performance_feedback
from core.config import load_channel
from core.llm_router import LLMRouter
from core.state_db import connect, init_db, upsert_channel


def ensure_queue_table(db_path: Path | None = None) -> Path:
    db = init_db(db_path)
    with connect(db) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS topic_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_slug TEXT NOT NULL,
                slug TEXT NOT NULL,
                topic TEXT NOT NULL,
                hook_angle TEXT NOT NULL DEFAULT '',
                score INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT 'llm',
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'queued',
                created_at TEXT NOT NULL
            )
            """
        )
    return db


def _search_serper(query: str, api_key: str) -> list[dict[str, str]]:
    req = urllib.request.Request(
        "https://google.serper.dev/search",
        data=json.dumps({"q": query, "num": 8}).encode("utf-8"),
        headers={
            "X-API-KEY": api_key,
            "Content-Type": "application/json",
            "User-Agent": "yt-studio-orchestrator/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out: list[dict[str, str]] = []
    for item in (data.get("organic") or [])[:6]:
        out.append({
            "title": str(item.get("title", "")),
            "snippet": str(item.get("snippet", "")),
        })
    for paa in (data.get("peopleAlsoAsk") or [])[:5]:
        q = str(paa.get("question", "")).strip()
        if q:
            out.append({"title": f"PAA: {q}", "snippet": ""})
    return out


def _search_brave(query: str, api_key: str) -> list[dict[str, str]]:
    qs = urllib.parse.urlencode({"q": query, "count": 8})
    req = urllib.request.Request(
        f"https://api.search.brave.com/res/v1/web/search?{qs}",
        headers={
            "X-Subscription-Token": api_key,
            "Accept": "application/json",
            "User-Agent": "yt-studio-orchestrator/1.0",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out: list[dict[str, str]] = []
    for item in ((data.get("web") or {}).get("results") or [])[:8]:
        out.append({
            "title": str(item.get("title", "")),
            "snippet": str(item.get("description", "")),
        })
    return out


def _gather_signals(seed: str) -> tuple[str, list[dict[str, str]]]:
    serper_key = os.environ.get("SERPER_API_KEY", "").strip()
    if serper_key:
        try:
            return "serper", _search_serper(seed, serper_key)
        except Exception as exc:
            print(f"[scout] Serper failed ({exc}), trying fallback...")

    brave_key = os.environ.get("BRAVE_API_KEY", "").strip()
    if brave_key:
        try:
            return "brave", _search_brave(seed, brave_key)
        except Exception as exc:
            print(f"[scout] Brave failed ({exc}), falling back to LLM-only brainstorm...")

    return "llm_only", []


def scout_topics(
    channel_slug: str,
    *,
    seed: str = "",
    count: int = 5,
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = ensure_queue_table(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)

    with connect(db) as conn:
        existing_eps = [
            f"{r['episode_slug']} | {r['title']} | {r['topic']}"
            for r in conn.execute(
                "SELECT episode_slug, title, topic FROM episodes WHERE channel_slug = ?",
                (channel_slug,),
            ).fetchall()
        ]
        existing_q = [
            r["topic"]
            for r in conn.execute(
                "SELECT topic FROM topic_queue WHERE channel_slug = ?",
                (channel_slug,),
            ).fetchall()
        ]

    query = seed.strip() or f"surprising {ch['niche'].replace('-', ' ')} facts explained"
    source, signals = _gather_signals(query)

    rules = "\n".join(f"- {r}" for r in ch.get("style_rules", []))
    safety = (
        "All topics MUST be safe, wholesome, and appropriate for children."
        if ch.get("made_for_kids")
        else "Keep topics factually grounded and visually explainable."
    )
    sys_prompt = (
        f"You are the Topic Strategist for YouTube channel '{ch['name']}' "
        f"(niche: {ch['niche']}, audience: {ch.get('audience', 'general')}, renderer: {ch.get('renderer')}).\n"
        f"Style rules:\n{rules}\n{safety}\n"
        "Respond with ONLY a single valid JSON object:\n"
        "{\n"
        '  "topics": [\n'
        "    {\n"
        '      "slug": "short-kebab-slug",\n'
        '      "topic": "concrete episode topic",\n'
        '      "hook_angle": "3-second curiosity paradox",\n'
        '      "score": 85,\n'
        '      "notes": "why this works visually and for search"\n'
        "    }\n"
        "  ]\n"
        "}"
    )
    user_prompt = (
        f"Generate and rank {count} fresh episode ideas (score 1-100).\n"
        f"Seed direction: {query}\n"
        f"Search signals ({source}): {json.dumps(signals, ensure_ascii=False)}\n"
        f"DO NOT duplicate existing episodes:\n{json.dumps(existing_eps, ensure_ascii=False)}\n"
        f"DO NOT duplicate queued topics:\n{json.dumps(existing_q, ensure_ascii=False)}"
    )
    feedback = get_performance_feedback(channel_slug, db_path=db)
    if feedback:
        user_prompt += f"\n\n{feedback}"

    router = LLMRouter(db_path=db)
    res = router.complete(
        "research_scoring",
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        channel_slug=channel_slug,
        temperature=0.55,
        expect_json=True,
        required_keys=("topics",),
    )

    items = sorted(
        (res["json"].get("topics") or [])[:count],
        key=lambda x: -int(x.get("score") or 0),
    )
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    saved = []
    with connect(db) as conn:
        for item in items:
            slug = str(item.get("slug", "untitled")).strip().lower().replace(" ", "-")
            topic = str(item.get("topic", "")).strip()
            if not topic:
                continue
            row_data = {
                "channel_slug": channel_slug,
                "slug": slug,
                "topic": topic,
                "hook_angle": str(item.get("hook_angle", "")),
                "score": int(item.get("score") or 0),
                "source": source,
                "notes": str(item.get("notes", "")),
            }
            conn.execute(
                """
                INSERT INTO topic_queue
                    (channel_slug, slug, topic, hook_angle, score, source, notes, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?)
                """,
                (
                    row_data["channel_slug"],
                    row_data["slug"],
                    row_data["topic"],
                    row_data["hook_angle"],
                    row_data["score"],
                    row_data["source"],
                    row_data["notes"],
                    ts,
                ),
            )
            saved.append(row_data)

    return {"source": source, "provider": res["provider"], "model": res["model"], "topics": saved}


def list_queue(channel_slug: str, limit: int = 20, db_path: Path | None = None) -> list[dict[str, Any]]:
    db = ensure_queue_table(db_path)
    with connect(db) as conn:
        rows = conn.execute(
            """
            SELECT id, slug, topic, hook_angle, score, source, status, created_at
            FROM topic_queue
            WHERE channel_slug = ?
            ORDER BY CASE status WHEN 'queued' THEN 0 ELSE 1 END, score DESC, id DESC
            LIMIT ?
            """,
            (channel_slug, limit),
        ).fetchall()
    return [dict(r) for r in rows]
