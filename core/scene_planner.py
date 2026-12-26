"""LLM-backed declarative scene_plan.json generator with strict validation retry."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.llm_router import LLMRouter, extract_json
from core.scene_plan import SEMANTIC_COLORS, validate_scene_plan

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov"}
AUTO_SFX_EVENTS = frozenset({"hook_open", "beat_cut"})

ARCHETYPE_SPEC = """
Use ONLY these 9 built-in kinetic archetypes (never custom_scene). Keep labels concise (2-4 words / <=22 chars) so pills never overflow.
Color tokens allowed: semantic names {colors} or #RRGGBB hex.

1. vs_compare:
   params: {{
     "left":  {{"label": "HOT",  "color": "hot",  "level": 0.72, "steam": true,  "frost": false}},
     "right": {{"label": "COLD", "color": "cold", "level": 0.72, "steam": false, "frost": true}},
     "vs_label": "VS", "badge": "SHORT COMPARE", "verdict": "EDGE CASES", "verdict_color": "ok",
     "winner": "left" | "right" | null
   }}
2. mechanism_flow:
   params: {{
     "source_label": "OPEN CUP", "source_color": "hot", "steam": true,
     "steps": ["Step 1", "Step 2", "Step 3"],   // 1..4 short pills
     "takeaway": "MASS LOSS"
   }}
3. dual_curve_graph:
   params: {{
     "x_range": [0, 10, 2], "y_range": [-10, 100, 20],
     "x_label": "Time", "y_label": "Temp C",
     "threshold": 0,                            // optional horizontal dashed line
     "curves": [                                // 1..2 curves
       {{"color": "hot",  "points": [[0,80],[3,20],[5,0],[10,0]], "callout": "0C", "callout_x": 5, "callout_dir": "UR"}},
       {{"color": "cold", "points": [[0,30],[4,-4],[6,0],[10,0]], "callout": "-4C", "callout_x": 4, "callout_dir": "DOWN"}}
     ],
     "flags": ["EVAPORATION", "CONVECTION"],    // optional, max 3 short pills
     "takeaway": "CURVE CROSSING"
   }}
4. particle_chamber:
   params: {{
     "mode": "convection" | "bubbles",
     "left_label": "HOT",  "left_color": "hot",  "left_count": 4,
     "right_label": "COLD", "right_color": "cold", "right_count": 20,
     "notes": ["FAST LOOPS", "HEAT DROP"],      // optional, max 3 short pills
     "takeaway": "FAST CURRENTS"
   }}
5. timeline_rail:
   params: {{
     "nodes": [{{"year": "1963", "label": "Mpemba"}}, {{"year": "2020", "label": "Laser Trap"}}], // 2..5 nodes
     "takeaway": "2,000+ YEARS"
   }}
6. study_vs_study:
   params: {{
     "left":  {{"year": "2016", "title": "Burridge",   "subtitle": "Water", "badge": "NO EFFECT",  "color": "red",  "optical_trap": false}},
     "right": {{"year": "2020", "title": "Laser Trap", "subtitle": "Beads", "badge": "REPEATABLE", "color": "cyan", "optical_trap": true}}
   }}
7. factor_hub:
   params: {{
     "hub_label": "FREEZE TIME", "vanish_label": "VANISHES",
     "factors": [{{"label": "EVAP", "color": "hot"}}, {{"label": "CONV", "color": "cyan"}}], // 2..4
     "variables": ["CUP", "LID", "AIRFLOW"]     // optional, max 4 short chips
   }}
8. race_bars:
   params: {{
     "lanes": [{{"label": "HOT", "color": "hot", "target": 0.80}}, {{"label": "COLD", "color": "cold", "target": 0.96}}], // 2..4; target 0.1..1.0
     "finish_label": "0C", "winner_label": "COLD WINS", "takeaway": "CONTEXT MATTERS"
   }}
9. verdict_card:
   params: {{
     "question": "DOES HOT BEAT COLD?",
     "verdict": "ONLY IN EDGE CASES",
     "checks": ["Open cup", "Convection", "Gases", "Nucleation"] // optional, max 4 short items
   }}
""".format(colors=", ".join(SEMANTIC_COLORS))


def list_available_broll(job_dir: Path) -> list[str]:
    bdir = job_dir / "broll"
    if not bdir.is_dir():
        return []
    return sorted(p.name for p in bdir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS)


def _extract_plan_dict(res: Any) -> dict[str, Any]:
    if isinstance(res, dict):
        for k in ("json", "parsed", "data"):
            val = res.get(k)
            if isinstance(val, dict):
                return val
        for k in ("content", "text", "raw", "message"):
            val = res.get(k)
            if isinstance(val, str) and val.strip():
                parsed = extract_json(val)
                if isinstance(parsed, dict):
                    return parsed
        if "beats" in res and isinstance(res["beats"], list):
            return res
        raise ValueError(f"Unable to extract scene_plan JSON from response keys: {sorted(res.keys())}")
    if isinstance(res, str):
        parsed = extract_json(res)
        if isinstance(parsed, dict):
            return parsed
    raise ValueError(f"Unexpected LLMRouter response type: {type(res).__name__}")


def _sanitize_plan(
    raw_plan: dict[str, Any],
    *,
    fmt: str,
    beats_doc: dict[str, Any],
    available_broll: list[str],
) -> tuple[dict[str, Any], list[str]]:
    notes: list[str] = []
    plan = dict(raw_plan)
    plan["schema_version"] = "1.0"
    plan["format"] = fmt

    beats_out: list[dict[str, Any]] = []
    for entry in plan.get("beats") or []:
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        if "id" in item:
            item["id"] = str(item["id"]).strip()
        raw_sfx = item.get("sfx")
        if "sfx" in item and raw_sfx is None:
            item["sfx"] = []
        elif isinstance(raw_sfx, list):
            kept_sfx = []
            for ev in raw_sfx:
                if isinstance(ev, dict) and str(ev.get("event", "")).strip() in AUTO_SFX_EVENTS:
                    notes.append(f"dropped auto-inserted sfx {ev.get('event')!r} on beat {item.get('id', '?')}")
                    continue
                kept_sfx.append(ev)
            item["sfx"] = kept_sfx
        beats_out.append(item)
    plan["beats"] = beats_out

    total_end = max(float(b["end"]) for b in beats_doc["beats"])
    allowed = set(available_broll)
    clean_broll: list[dict[str, Any]] = []
    for br in plan.get("broll") or []:
        if not isinstance(br, dict):
            continue
        fname = str(br.get("file", "")).strip()
        if fname not in allowed:
            notes.append(f"dropped unavailable broll file: {fname!r}")
            continue
        try:
            st = max(0.0, float(br["start"]))
            en = min(total_end, float(br["end"]))
        except (KeyError, TypeError, ValueError):
            notes.append(f"dropped malformed broll entry: {br}")
            continue
        if en - st < 0.4:
            notes.append(f"dropped too-short broll window: {fname} ({st:.2f}->{en:.2f})")
            continue
        clean_broll.append({
            "file": fname,
            "start": round(st, 2),
            "end": round(en, 2),
            "fade_in": float(br.get("fade_in", 0.12)),
            "fade_out": float(br.get("fade_out", 0.14)),
            "zoom_from": float(br.get("zoom_from", 1.0)),
            "zoom_to": float(br.get("zoom_to", 1.06)),
            "pan": str(br.get("pan", "center")),
        })
    plan["broll"] = clean_broll
    return plan, notes


def _build_messages(
    *,
    fmt: str,
    beats_doc: dict[str, Any],
    script_plan: dict[str, Any] | None,
    channel_cfg: dict[str, Any],
    available_broll: list[str],
) -> list[dict[str, str]]:
    sfx_map = (channel_cfg.get("style_profile") or {}).get("sfx_map") or {}
    sfx_keys = sorted(k for k in sfx_map.keys() if k not in AUTO_SFX_EVENTS)
    sp_beats = {str(b.get("id")): b for b in ((script_plan or {}).get("beats") or []) if isinstance(b, dict)}

    beat_rows = []
    for b in beats_doc["beats"]:
        bid = str(b["id"])
        sb = sp_beats.get(bid, {})
        st, en = float(b["start"]), float(b["end"])
        beat_rows.append({
            "id": bid,
            "start": round(st, 2),
            "end": round(en, 2),
            "duration_s": round(en - st, 2),
            "title": b.get("title", ""),
            "subtitle": b.get("subtitle", ""),
            "narration": sb.get("narration", ""),
            "visual_directive": sb.get("visual_directive", ""),
            "sfx_intent": sb.get("sfx_intent", ""),
        })

    system = (
        "You are a senior motion-graphics director compiling a declarative scene_plan.json for Manim. "
        "Respond with ONLY a valid JSON object matching schema_version '1.0'. "
        "Every single beat in beats.json must appear exactly once in the same order. "
        "Avoid repeating the same archetype on adjacent beats when possible. "
        "Keep every label, pill, and takeaway ultra-concise so it never clips or wraps awkwardly in "
        + ("9:16 vertical Short frames." if fmt == "short" else "16:9 widescreen frames.")
    )

    user_payload = {
        "format": fmt,
        "style_version": (channel_cfg.get("style_profile") or {}).get("style_version", "2.0-kinetic"),
        "allowed_sfx_events": sfx_keys,
        "available_broll_files": available_broll,
        "beats": beat_rows,
        "output_shape": {
            "schema_version": "1.0",
            "format": fmt,
            "beats": [
                {
                    "id": "b01",
                    "archetype": "<one of 9 archetypes>",
                    "accent": "<semantic color>",
                    "params": {},
                    "sfx": [{"event": "<allowed_sfx_event>", "frac": 0.5, "vol": 0.17, "punch": False}],
                }
            ],
            "broll": [
                {
                    "file": "<exact filename from available_broll_files, or omit broll>",
                    "start": 0.0,
                    "end": 1.5,
                    "zoom_from": 1.0,
                    "zoom_to": 1.06,
                    "pan": "center",
                }
            ],
        },
        "rules": [
            "Match each beat's visual_directive and narration directly (e.g., graphs -> dual_curve_graph, convection/bubbles -> particle_chamber, causal steps -> mechanism_flow, payoff/loop -> verdict_card).",
            "For sfx, use only allowed_sfx_events with frac between 0.15 and 0.80 (max 2 events per beat; beat_cut/hook_open are added automatically by the compiler).",
            "Include 0-2 brief broll cutaway windows (1.0-2.5s each) ONLY using filenames listed in available_broll_files; leave broll as [] if none fit cleanly.",
            "For dual_curve_graph, ensure every point [x, y] stays inside x_range [min, max] and y_range [min, max], and keep callout_x inside x_range.",
        ],
    }

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": ARCHETYPE_SPEC + "\n\nPLAN THIS EPISODE:\n" + json.dumps(user_payload, indent=2)},
    ]


def generate_scene_plan(
    *,
    beats_doc: dict[str, Any],
    channel_cfg: dict[str, Any],
    fmt: str,
    script_plan: dict[str, Any] | None = None,
    available_broll: list[str] | None = None,
    router: Any | None = None,
    role: str = "script_writer",
    channel_slug: str = "",
    episode_slug: str = "",
    max_attempts: int = 3,
    temperature: float = 0.25,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if fmt not in ("long", "short"):
        raise ValueError(f"format must be 'long' or 'short', got {fmt!r}")
    broll_files = list(available_broll or [])
    expected_ids = {str(b["id"]) for b in beats_doc["beats"]}

    llm = router if router is not None else LLMRouter()
    messages = _build_messages(
        fmt=fmt,
        beats_doc=beats_doc,
        script_plan=script_plan,
        channel_cfg=channel_cfg,
        available_broll=broll_files,
    )

    last_errors: list[str] = []
    for attempt in range(1, max_attempts + 1):
        res = llm.complete(
            role,
            messages,
            channel_slug=channel_slug,
            episode_slug=episode_slug,
            temperature=temperature,
            max_tokens=4096,
            expect_json=True,
            required_keys=("beats",),
        )
        try:
            raw_plan = _extract_plan_dict(res)
        except ValueError as exc:
            last_errors = [str(exc)]
            messages.append({
                "role": "user",
                "content": f"Your previous reply could not be parsed as a scene_plan JSON object: {exc}. Return ONLY valid JSON.",
            })
            continue

        plan, sanitize_notes = _sanitize_plan(
            raw_plan,
            fmt=fmt,
            beats_doc=beats_doc,
            available_broll=broll_files,
        )
        errors, warnings = validate_scene_plan(plan, beats_doc, channel_cfg)
        got_ids = {str(e.get("id", "")) for e in plan.get("beats") or []}
        missing = sorted(expected_ids - got_ids)
        if missing:
            errors.append(f"missing beats from beats.json: {missing}")

        if not errors:
            meta = {
                "attempts": attempt,
                "provider": res.get("provider", "") if isinstance(res, dict) else "",
                "model": res.get("model", "") if isinstance(res, dict) else "",
                "warnings": warnings,
                "sanitize_notes": sanitize_notes,
            }
            return plan, meta

        last_errors = errors
        messages.append({"role": "assistant", "content": json.dumps(plan)})
        messages.append({
            "role": "user",
            "content": (
                "Validation failed. Fix ALL errors below and return ONLY the corrected complete JSON object:\n- "
                + "\n- ".join(errors)
            ),
        })

    raise ValueError(
        f"Failed to produce valid scene_plan.json after {max_attempts} attempts:\n- " + "\n- ".join(last_errors)
    )
