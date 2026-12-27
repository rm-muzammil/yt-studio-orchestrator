import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core.config import STUDIO_ROOT, load_channel
from core.critic import resolve_job_dir
from core.llm_router import LLMRouter
from core.state_db import connect, init_db, upsert_channel, upsert_episode
from core.youtube_auth import build_clients


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "").replace("%", "")
    if not s or s in ("-", "—", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_duration_s(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s in ("-", "—", "N/A"):
        return None
    if ":" in s:
        parts = s.split(":")
        try:
            nums = [float(p) for p in parts]
        except ValueError:
            return None
        if len(nums) == 2:
            return nums[0] * 60 + nums[1]
        if len(nums) == 3:
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
        return None
    return _parse_float(s)


def _load_beats_doc(job_dir: Path, episode_slug: str) -> dict[str, Any] | None:
    for p in (job_dir / "beats.json", STUDIO_ROOT / "episodes" / f"{episode_slug}.beats.json"):
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            return {str(k): v for k, v in data.items()} if isinstance(data, dict) else None
    return None


def _normalize_retention(raw: Any) -> list[dict[str, float]]:
    pts: list[tuple[float, float]] = []
    if isinstance(raw, dict) and isinstance(raw.get("rows"), list):
        for r in raw["rows"]:
            if len(r) >= 2:
                pts.append((float(r[0]), float(r[1])))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                x = item.get("elapsed_ratio", item.get("t", item.get("position")))
                y = item.get("watch_ratio", item.get("retention", item.get("value")))
                if x is not None and y is not None:
                    pts.append((float(x), float(y)))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                pts.append((float(item[0]), float(item[1])))
    if not pts:
        return []
    max_x = max(p[0] for p in pts)
    max_y = max(p[1] for p in pts)
    x_div = 100.0 if max_x > 1.5 else 1.0
    y_div = 100.0 if max_y > 2.5 else 1.0
    out = [{"elapsed_ratio": round(x / x_div, 4), "watch_ratio": round(y / y_div, 4)} for x, y in pts]
    out.sort(key=lambda d: d["elapsed_ratio"])
    return out


def _load_retention_file(path: Path) -> list[dict[str, float]]:
    if path.suffix.lower() == ".json":
        return _normalize_retention(json.loads(path.read_text(encoding="utf-8")))
    rows: list[tuple[float, float]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            keys = {k.lower().strip(): k for k in row.keys() if k}
            xk = next((keys[k] for k in keys if "position" in k or "elapsed" in k or k in ("t", "ratio")), None)
            yk = next((keys[k] for k in keys if "watch ratio" in k or "retention" in k or k == "value"), None)
            if xk and yk:
                xv, yv = _parse_float(row[xk]), _parse_float(row[yk])
                if xv is not None and yv is not None:
                    rows.append((xv, yv))
    return _normalize_retention(rows)


def _interp_ratio(points: list[dict[str, float]], target: float) -> float:
    if not points:
        return 0.0
    if target <= points[0]["elapsed_ratio"]:
        return points[0]["watch_ratio"]
    if target >= points[-1]["elapsed_ratio"]:
        return points[-1]["watch_ratio"]
    for a, b in zip(points, points[1:]):
        x0, x1 = a["elapsed_ratio"], b["elapsed_ratio"]
        if x0 <= target <= x1:
            if abs(x1 - x0) < 1e-9:
                return b["watch_ratio"]
            frac = (target - x0) / (x1 - x0)
            return a["watch_ratio"] + frac * (b["watch_ratio"] - a["watch_ratio"])
    return points[-1]["watch_ratio"]


def compute_beat_retention(points: list[dict[str, float]], beats_doc: dict[str, Any]) -> list[dict[str, Any]]:
    total_dur = float(beats_doc.get("total_duration") or 0.0)
    beats = beats_doc.get("beats") or []
    if total_dur <= 0 and beats:
        total_dur = max(float(b.get("end", 0.0)) for b in beats)
    if total_dur <= 0 or not points:
        return []

    out: list[dict[str, Any]] = []
    for b in beats:
        st = float(b.get("start", 0.0))
        en = float(b.get("end", st))
        dur = max(0.01, en - st)
        s_pct = _interp_ratio(points, st / total_dur) * 100.0
        e_pct = _interp_ratio(points, en / total_dur) * 100.0
        drop = s_pct - e_pct  # positive = viewers lost during this beat
        out.append({
            "id": b.get("id", ""),
            "title": b.get("title", ""),
            "start": round(st, 2),
            "end": round(en, 2),
            "dur_s": round(dur, 2),
            "start_pct": round(s_pct, 1),
            "end_pct": round(e_pct, 1),
            "drop_pct": round(drop, 1),
            "drop_per_s": round(drop / dur, 2),
        })
    return out


def _insert_snapshot(
    ep_id: str,
    window_tag: str,
    *,
    views: int,
    avg_view_dur_s: float,
    avg_view_pct: float,
    ctr_pct: float | None,
    retention: list[dict[str, float]],
    raw: dict[str, Any],
    subscribers_gained: int = 0,
    estimated_minutes_watched: float = 0.0,
    likes: int = 0,
    comments_count: int = 0,
    db_path: Path | None = None,
) -> int:
    db = init_db(db_path)
    with connect(db) as conn:
        cur = conn.execute(
            """
            INSERT INTO analytics_snapshots
                (episode_id, window_tag, views, avg_view_dur_s, avg_view_pct,
                 ctr_pct, subscribers_gained, estimated_minutes_watched, likes, comments_count,
                 retention_json, raw_json, collected_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ep_id,
                window_tag,
                int(views),
                float(avg_view_dur_s),
                float(avg_view_pct),
                float(ctr_pct) if ctr_pct is not None else None,
                int(subscribers_gained),
                float(estimated_minutes_watched),
                int(likes),
                int(comments_count),
                json.dumps(retention),
                json.dumps(raw),
                _now_iso(),
            ),
        )
        return int(cur.lastrowid or 0)


def fetch_analytics_api(
    channel_slug: str,
    episode_slug: str,
    *,
    window_tag: str = "7d",
    days: int = 28,
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = init_db(db_path)
    ep_id = f"{channel_slug}:{episode_slug}"
    with connect(db) as conn:
        row = conn.execute("SELECT youtube_video_id FROM episodes WHERE id = ?", (ep_id,)).fetchone()
    if not row or not row["youtube_video_id"]:
        raise RuntimeError(f"Episode '{ep_id}' has no youtube_video_id recorded yet. Upload it or use import-analytics.")
    vid = str(row["youtube_video_id"])

    end_d = date.today()
    start_d = end_d - timedelta(days=max(1, days))
    _yt, yta = build_clients(channel_slug)

    summary_resp = yta.reports().query(
        ids="channel==MINE",
        startDate=start_d.isoformat(),
        endDate=end_d.isoformat(),
        dimensions="video",
        filters=f"video=={vid}",
        metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,subscribersGained",
    ).execute()

    s_rows = summary_resp.get("rows") or []
    s_headers = [h["name"] for h in (summary_resp.get("columnHeaders") or [])]
    s_map = dict(zip(s_headers, s_rows[0])) if s_rows else {}

    ret_resp = yta.reports().query(
        ids="channel==MINE",
        startDate=start_d.isoformat(),
        endDate=end_d.isoformat(),
        dimensions="elapsedVideoTimeRatio",
        filters=f"video=={vid}",
        metrics="audienceWatchRatio,relativeRetentionPerformance",
        sort="elapsedVideoTimeRatio",
    ).execute()
    retention = _normalize_retention(ret_resp)

    snap_id = _insert_snapshot(
        ep_id,
        window_tag,
        views=int(s_map.get("views") or 0),
        avg_view_dur_s=float(s_map.get("averageViewDuration") or 0.0),
        avg_view_pct=float(s_map.get("averageViewPercentage") or 0.0),
        ctr_pct=None,  # Studio CSV fills impressions CTR
        retention=retention,
        raw={"summary": s_map, "retention_points": len(retention), "window_days": days},
        subscribers_gained=int(s_map.get("subscribersGained") or 0),
        estimated_minutes_watched=float(s_map.get("estimatedMinutesWatched") or 0.0),
        likes=int(s_map.get("likes") or 0),
        comments_count=int(s_map.get("comments") or 0),
        db_path=db,
    )
    return {
        "snapshot_id": snap_id,
        "episode_id": ep_id,
        "video_id": vid,
        "views": int(s_map.get("views") or 0),
        "avg_view_dur_s": float(s_map.get("averageViewDuration") or 0.0),
        "avg_view_pct": float(s_map.get("averageViewPercentage") or 0.0),
        "subscribers_gained": int(s_map.get("subscribersGained") or 0),
        "estimated_minutes_watched": float(s_map.get("estimatedMinutesWatched") or 0.0),
        "likes": int(s_map.get("likes") or 0),
        "comments_count": int(s_map.get("comments") or 0),
        "retention_points": len(retention),
    }


def _parse_studio_csv(csv_path: Path, video_id: str, title: str) -> dict[str, Any]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError(f"Empty CSV: {csv_path}")

    chosen = None
    for r in rows:
        first_val = str(next(iter(r.values()), "")).strip()
        if first_val.lower() == "total":
            continue
        blob = " ".join(str(v) for v in r.values()).lower()
        if video_id and video_id.lower() in blob:
            chosen = r
            break
        if title and title.lower()[:24] in blob:
            chosen = r
            break
    if chosen is None:
        chosen = next(
            (r for r in rows if str(next(iter(r.values()), "")).strip().lower() != "total"),
            rows[0],
        )

    lmap = {k.lower().strip(): v for k, v in chosen.items() if k}
    def find_col(*needles: str) -> Any:
        for k, v in lmap.items():
            if all(n in k for n in needles):
                return v
        return None

    return {
        "views": int(_parse_float(find_col("views")) or 0),
        "avg_view_dur_s": _parse_duration_s(find_col("average view duration")) or 0.0,
        "avg_view_pct": _parse_float(find_col("average percentage viewed")) or 0.0,
        "ctr_pct": _parse_float(find_col("click-through rate")) or _parse_float(find_col("ctr")),
        "raw_row": chosen,
    }


def import_analytics(
    channel_slug: str,
    episode_slug: str,
    *,
    window_tag: str = "7d",
    csv_path: str = "",
    retention_path: str = "",
    views: int | None = None,
    avg_view_dur_s: float | None = None,
    avg_view_pct: float | None = None,
    ctr_pct: float | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = init_db(db_path)
    ch = load_channel(channel_slug)
    upsert_channel(ch, db_path=db)
    ep_id = f"{channel_slug}:{episode_slug}"
    with connect(db) as conn:
        row = conn.execute("SELECT title, youtube_video_id FROM episodes WHERE id = ?", (ep_id,)).fetchone()
    if not row:
        raise RuntimeError(f"Episode '{ep_id}' not found in DB.")

    parsed: dict[str, Any] = {
        "views": 0,
        "avg_view_dur_s": 0.0,
        "avg_view_pct": 0.0,
        "ctr_pct": None,
        "raw_row": {},
    }
    if csv_path:
        parsed = _parse_studio_csv(Path(csv_path), str(row["youtube_video_id"]), str(row["title"]))

    final_views = views if views is not None else int(parsed["views"])
    final_avd = avg_view_dur_s if avg_view_dur_s is not None else float(parsed["avg_view_dur_s"])
    final_avp = avg_view_pct if avg_view_pct is not None else float(parsed["avg_view_pct"])
    final_ctr: float | None = (
        ctr_pct
        if ctr_pct is not None
        else (float(parsed["ctr_pct"]) if parsed["ctr_pct"] is not None else None)
    )
    retention = _load_retention_file(Path(retention_path)) if retention_path else []

    snap_id = _insert_snapshot(
        ep_id,
        window_tag,
        views=final_views,
        avg_view_dur_s=final_avd,
        avg_view_pct=final_avp,
        ctr_pct=final_ctr,
        retention=retention,
        raw={"source": "csv_or_cli", "csv_row": parsed["raw_row"]},
        db_path=db,
    )
    return {
        "snapshot_id": snap_id,
        "episode_id": ep_id,
        "window_tag": window_tag,
        "views": final_views,
        "avg_view_dur_s": final_avd,
        "avg_view_pct": final_avp,
        "ctr_pct": final_ctr,
        "retention_points": len(retention),
    }


def _learnings_path(channel_slug: str) -> Path:
    return STUDIO_ROOT / "channels" / channel_slug / "learnings.json"


def load_learnings(channel_slug: str) -> list[dict[str, Any]]:
    p = _learnings_path(channel_slug)
    if not p.is_file():
        return []
    return list(json.loads(p.read_text(encoding="utf-8")))


def format_learnings_block(channel_slug: str, limit: int = 5) -> str:
    entries = load_learnings(channel_slug)[-limit:]
    if not entries:
        return ""
    lines: list[str] = []
    for e in entries:
        for rule in (e.get("next_script_rules") or [])[:3]:
            r = str(rule).strip()
            if r and r not in lines:
                lines.append(r)
    if not lines:
        return ""
    return "Past retention learnings to apply:\n" + "\n".join(f"- {r}" for r in lines[:8])


def _append_learning(channel_slug: str, episode_slug: str, window_tag: str, advice: dict[str, Any]) -> None:
    p = _learnings_path(channel_slug)
    cur = [e for e in load_learnings(channel_slug) if e.get("episode") != episode_slug]
    cur.append({
        "episode": episode_slug,
        "window_tag": window_tag,
        "recorded_at": _now_iso(),
        "diagnosis": str(advice.get("diagnosis", "")),
        "next_script_rules": [str(x) for x in (advice.get("next_script_rules") or [])[:5]],
    })
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cur[-20:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def analyze_episode(
    channel_slug: str,
    episode_slug: str,
    *,
    window_tag: str = "",
    dry_run: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    db = init_db(db_path)
    ch = load_channel(channel_slug)
    ep_id = f"{channel_slug}:{episode_slug}"
    job_dir, cur_stage = resolve_job_dir(ch, channel_slug, episode_slug, db_path=db)

    with connect(db) as conn:
        if window_tag:
            snap = conn.execute(
                "SELECT * FROM analytics_snapshots WHERE episode_id = ? AND window_tag = ? ORDER BY id DESC LIMIT 1",
                (ep_id, window_tag),
            ).fetchone()
        else:
            snap = conn.execute(
                "SELECT * FROM analytics_snapshots WHERE episode_id = ? ORDER BY id DESC LIMIT 1",
                (ep_id,),
            ).fetchone()
    if not snap:
        raise RuntimeError(f"No analytics snapshot found for '{ep_id}'. Run fetch-analytics or import-analytics first.")

    retention = json.loads(snap["retention_json"] or "[]")
    beats_doc = _load_beats_doc(job_dir, episode_slug)
    beat_stats = compute_beat_retention(retention, beats_doc) if (retention and beats_doc) else []
    steepest = sorted(beat_stats, key=lambda b: -b["drop_pct"])[:3]

    metrics_ctx = {
        "episode": episode_slug,
        "window_tag": snap["window_tag"],
        "views": snap["views"],
        "avg_view_dur_s": snap["avg_view_dur_s"],
        "avg_view_pct": snap["avg_view_pct"],
        "ctr_pct": snap["ctr_pct"],
        "beat_retention": beat_stats,
        "steepest_drops": steepest,
    }

    if dry_run:
        return {"dry_run": True, "metrics": metrics_ctx}

    plan_path = job_dir / "script_plan.json"
    script_ctx = plan_path.read_text(encoding="utf-8") if plan_path.is_file() else ""
    sys_prompt = (
        f"You are the Retention & Growth Analyst for YouTube channel '{ch['name']}' "
        f"(niche: {ch['niche']}, target_duration_s: {ch.get('target_duration_s', 60)}).\n"
        "Diagnose exact viewer drop-offs using beat_retention and give concrete, reusable scripting/visual rules.\n"
        "Respond with ONLY a single valid JSON object:\n"
        "{\n"
        '  "diagnosis": "2-3 sentence summary of performance and retention",\n'
        '  "hook_verdict": "strong|average|weak",\n'
        '  "drop_causes": [{"beat_id": "b01", "issue": "...", "fix": "..."}],\n'
        '  "next_script_rules": ["short actionable rule 1", "rule 2", "rule 3"],\n'
        '  "title_thumb_advice": "concrete packaging adjustment based on CTR/views"\n'
        "}"
    )
    user_prompt = f"Metrics & beat retention:\n{json.dumps(metrics_ctx, indent=2)}"
    if script_ctx:
        user_prompt += f"\n\nScript plan:\n{script_ctx[:3500]}"

    router = LLMRouter(db_path=db)
    res = router.complete(
        "analytics_advisor",
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        channel_slug=channel_slug,
        episode_slug=episode_slug,
        temperature=0.25,
        expect_json=True,
        required_keys=("diagnosis", "hook_verdict", "drop_causes", "next_script_rules", "title_thumb_advice"),
    )

    report = {
        "channel": channel_slug,
        "episode": episode_slug,
        "provider": res["provider"],
        "model": res["model"],
        "metrics": metrics_ctx,
        "advice": res["json"],
    }
    report_path = job_dir / "analytics_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if not str(snap["window_tag"]).startswith("test_"):
        _append_learning(channel_slug, episode_slug, str(snap["window_tag"]), res["json"])
        upsert_episode(
            channel_slug,
            episode_slug,
            stage="analyzed",
            job_dir=str(job_dir),
            artifacts={"analytics_report": "analytics_report.json"},
            db_path=db,
        )

    return {"report_path": str(report_path), "report": report, "prev_stage": cur_stage}


def get_performance_feedback(
    channel_slug: str,
    *,
    limit: int = 8,
    db_path: Path | None = None,
) -> str:
    """Summarize latest views, watch-time, and subscribers gained plus learnings for scouting."""
    db = init_db(db_path)
    with connect(db) as conn:
        rows = conn.execute(
            """
            SELECT e.episode_slug, e.title, e.topic, e.format,
                   a.views, a.subscribers_gained, a.estimated_minutes_watched,
                   a.avg_view_pct, a.ctr_pct
            FROM analytics_snapshots a
            JOIN episodes e ON e.id = a.episode_id
            WHERE e.channel_slug = ?
              AND a.id IN (
                  SELECT MAX(id) FROM analytics_snapshots GROUP BY episode_id
              )
            ORDER BY a.subscribers_gained DESC, a.views DESC, a.id DESC
            LIMIT ?
            """,
            (channel_slug, max(1, limit)),
        ).fetchall()

    parts: list[str] = []
    if rows:
        parts.append("Channel performance signals (prioritize patterns driving views, watch time, and subscribers):")
        for r in rows:
            ctr_s = f", ctr={float(r['ctr_pct']):.1f}%" if r["ctr_pct"] is not None else ""
            parts.append(
                f"- [{r['format']}] {r['episode_slug']} ({r['title'] or r['topic']}): "
                f"views={int(r['views'] or 0)}, subs={int(r['subscribers_gained'] or 0)}, "
                f"watch_min={float(r['estimated_minutes_watched'] or 0.0):.1f}, "
                f"avg_view_pct={float(r['avg_view_pct'] or 0.0):.1f}%{ctr_s}"
            )
    learnings = format_learnings_block(channel_slug, limit=5)
    if learnings:
        parts.append(learnings)
    return "\n".join(parts).strip()
