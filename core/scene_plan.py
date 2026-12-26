"""Declarative scene_plan.json validator, word-anchor resolver, and composite_plan builder.

Uses only stdlib + PyYAML so both `.venv` (API/CLI) and `.venv-manim` (renderer) import it identically.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import cast, Any

import yaml

ARCHETYPES: tuple[str, ...] = (
    "vs_compare",
    "mechanism_flow",
    "dual_curve_graph",
    "particle_chamber",
    "timeline_rail",
    "study_vs_study",
    "factor_hub",
    "race_bars",
    "verdict_card",
    "custom_scene",
)

SEMANTIC_COLORS: tuple[str, ...] = (
    "hot",
    "hot_soft",
    "cold",
    "ice",
    "ok",
    "cyan",
    "amber",
    "red",
    "yellow",
    "slate",
    "muted",
    "text",
    "border",
)

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_WORD_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def load_channel_yaml(path: str | Path) -> dict[str, Any]:
    return cast(dict[str, Any], yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def _norm_token(word: str) -> str:
    return _WORD_CLEAN_RE.sub("", word.lower())


def resolve_word_anchor(
    words_doc: dict[str, Any] | None,
    phrase: str,
    *,
    after: float = 0.0,
    before: float | None = None,
    offset: float = 0.0,
) -> float | None:
    """Find first occurrence of `phrase` in words_en_fixed.json within [after, before]."""
    if not words_doc or "words" not in words_doc:
        return None
    target = [_norm_token(t) for t in phrase.split() if _norm_token(t)]
    if not target:
        return None
    words = words_doc["words"]
    n = len(target)
    for idx in range(len(words) - n + 1):
        st = float(words[idx]["start"])
        if st < after - 0.05:
            continue
        if before is not None and st > before + 0.05:
            break
        window = [_norm_token(str(words[idx + k]["word"])) for k in range(n)]
        if window == target:
            return max(0.0, st + float(offset))
    return None


def resolve_cue_time(
    cue: dict[str, Any],
    beat_start: float,
    beat_end: float,
    words_doc: dict[str, Any] | None = None,
) -> float:
    """Resolve cue time from explicit `at`, `frac`, or `word_anchor`, clamped inside beat."""
    if "at" in cue and cue["at"] is not None:
        return float(cue["at"])
    anchor = cue.get("word_anchor")
    if isinstance(anchor, dict) and anchor.get("phrase"):
        found = resolve_word_anchor(
            words_doc,
            str(anchor["phrase"]),
            after=float(anchor.get("after", beat_start)),
            before=float(anchor.get("before", beat_end)),
            offset=float(anchor.get("offset", 0.0)),
        )
        if found is not None:
            return max(beat_start, min(beat_end - 0.10, found))
    frac = float(cue.get("frac", 0.0))
    return beat_start + max(0.0, min(0.95, frac)) * max(0.1, beat_end - beat_start)


def _check_color(val: Any, ctx: str, errors: list[str]) -> None:
    if val is None:
        return
    if not isinstance(val, str):
        errors.append(f"{ctx}: color must be string, got {type(val).__name__}")
        return
    if val not in SEMANTIC_COLORS and not HEX_RE.match(val):
        errors.append(f"{ctx}: invalid color token '{val}'")


def validate_scene_plan(
    plan: dict[str, Any],
    beats_doc: dict[str, Any] | None = None,
    channel_cfg: dict[str, Any] | None = None,
) -> tuple[list[str], list[str]]:
    """Validate scene_plan.json. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    if plan.get("schema_version") != "1.0":
        errors.append("schema_version must be '1.0'")
    fmt = plan.get("format")
    if fmt not in ("long", "short"):
        errors.append(f"format must be 'long' or 'short', got {fmt!r}")

    beats_list = plan.get("beats")
    if not isinstance(beats_list, list) or not beats_list:
        errors.append("beats must be a non-empty list")
        return errors, warnings

    beats_by_id: dict[str, dict[str, Any]] = {}
    if beats_doc and isinstance(beats_doc.get("beats"), list):
        beats_by_id = {str(b["id"]): b for b in beats_doc["beats"]}

    sfx_map: dict[str, str] = {}
    if channel_cfg:
        sfx_map = (channel_cfg.get("style_profile") or {}).get("sfx_map") or {}

    seen_ids: set[str] = set()
    prev_end = -1.0
    for idx, entry in enumerate(beats_list):
        ctx = f"beats[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{ctx}: must be an object")
            continue
        bid = str(entry.get("id", "")).strip()
        if not bid:
            errors.append(f"{ctx}: missing beat id")
            continue
        if bid in seen_ids:
            errors.append(f"{ctx}: duplicate beat id '{bid}'")
        seen_ids.add(bid)

        arch = entry.get("archetype")
        if arch not in ARCHETYPES:
            errors.append(f"{ctx} ({bid}): unknown archetype '{arch}'")
            continue

        _check_color(entry.get("accent"), f"{bid}.accent", errors)
        params = entry.get("params")
        if not isinstance(params, dict):
            errors.append(f"{ctx} ({bid}): params must be an object")
            params = {}

        if beats_by_id:
            if bid not in beats_by_id:
                errors.append(f"{ctx} ({bid}): id not present in beats.json")
            else:
                b = beats_by_id[bid]
                st, en = float(b["start"]), float(b["end"])
                if en <= st:
                    errors.append(f"{ctx} ({bid}): end ({en}) <= start ({st})")
                if st < prev_end - 0.05:
                    warnings.append(f"{ctx} ({bid}): overlaps previous beat ({st:.2f} < {prev_end:.2f})")
                prev_end = en

        # Archetype-specific contract checks
        if arch == "vs_compare":
            for side in ("left", "right"):
                if not isinstance(params.get(side), dict):
                    errors.append(f"{bid}: vs_compare requires params.{side} dict")
        elif arch == "mechanism_flow":
            if not isinstance(params.get("steps"), list) or not params["steps"]:
                errors.append(f"{bid}: mechanism_flow requires non-empty params.steps list")
        elif arch == "dual_curve_graph":
            curves = params.get("curves")
            if not isinstance(curves, list) or not (1 <= len(curves) <= 2):
                errors.append(f"{bid}: dual_curve_graph requires 1 or 2 params.curves")
            else:
                for ci, c in enumerate(curves):
                    if not isinstance(c, dict) or ("points" not in c and "exp_decay" not in c):
                        errors.append(f"{bid}: curves[{ci}] requires 'points' or 'exp_decay'")
                    _check_color(c.get("color") if isinstance(c, dict) else None, f"{bid}.curves[{ci}]", errors)
        elif arch == "particle_chamber":
            if params.get("mode", "convection") not in ("convection", "bubbles"):
                errors.append(f"{bid}: particle_chamber mode must be 'convection' or 'bubbles'")
        elif arch == "timeline_rail":
            nodes = params.get("nodes")
            if not isinstance(nodes, list) or not (2 <= len(nodes) <= 5):
                errors.append(f"{bid}: timeline_rail requires 2..5 params.nodes")
        elif arch == "study_vs_study":
            for side in ("left", "right"):
                if not isinstance(params.get(side), dict):
                    errors.append(f"{bid}: study_vs_study requires params.{side} dict")
        elif arch == "factor_hub":
            if not params.get("hub_label"):
                errors.append(f"{bid}: factor_hub requires params.hub_label")
            factors = params.get("factors")
            if not isinstance(factors, list) or not (2 <= len(factors) <= 4):
                errors.append(f"{bid}: factor_hub requires 2..4 params.factors")
        elif arch == "race_bars":
            lanes = params.get("lanes")
            if not isinstance(lanes, list) or not (2 <= len(lanes) <= 4):
                errors.append(f"{bid}: race_bars requires 2..4 params.lanes")
        elif arch == "verdict_card":
            if not params.get("question") or not params.get("verdict"):
                errors.append(f"{bid}: verdict_card requires params.question and params.verdict")
        elif arch == "custom_scene":
            if not params.get("module") or not params.get("scene_class"):
                errors.append(f"{bid}: custom_scene requires params.module and params.scene_class")

        for sfx_i, ev in enumerate(entry.get("sfx") or []):
            if not isinstance(ev, dict):
                errors.append(f"{bid}.sfx[{sfx_i}]: must be an object")
                continue
            event_key = ev.get("event")
            if sfx_map and event_key not in sfx_map:
                errors.append(f"{bid}.sfx[{sfx_i}]: unknown event '{event_key}' (allowed: {sorted(sfx_map)})")

    if beats_by_id:
        missing = sorted(set(beats_by_id) - seen_ids)
        if missing:
            warnings.append(f"beats present in beats.json but omitted from scene_plan: {missing}")

    return errors, warnings


def build_composite_plan(
    scene_plan: dict[str, Any],
    beats_doc: dict[str, Any],
    channel_cfg: dict[str, Any],
    *,
    manim_video_rel: str,
    voice_wav_rel: str = "voice_en.wav",
    captions_ass_rel: str = "captions_en.ass",
    output_rel: str = "episode_master.mp4",
    words_doc: dict[str, Any] | None = None,
    audio_library_dir: Path | None = None,
) -> dict[str, Any]:
    """Deterministically compile composite_plan.json from scene_plan + beats + channel.yaml."""
    fmt = scene_plan["format"]
    style = channel_cfg.get("style_profile") or {}
    audio = channel_cfg.get("audio") or {}
    video = channel_cfg.get("video") or {}
    profile = (channel_cfg.get("profiles") or {}).get(fmt) or {}
    sfx_map: dict[str, str] = style.get("sfx_map") or {}
    inten = style.get("intensity_defaults") or {}

    beats_by_id = {str(b["id"]): b for b in beats_doc["beats"]}
    total_end = max(float(b["end"]) for b in beats_doc["beats"])
    first_end = float(beats_doc["beats"][0]["end"])
    mid_start = total_end * 0.60
    mid_end = total_end * 0.80

    sfx_list: list[dict[str, Any]] = []
    # Automatic subtle transitions + explicit plan events
    for idx, entry in enumerate(scene_plan["beats"]):
        bid = str(entry["id"])
        b = beats_by_id[bid]
        b_start, b_end = float(b["start"]), float(b["end"])

        if idx == 0 and "hook_open" in sfx_map:
            sfx_list.append({
                "file": sfx_map["hook_open"],
                "at": round(max(0.03, b_start + 0.05), 3),
                "vol": 0.24,
                "punch": False,
            })
        elif idx > 0 and entry.get("cut_sfx", True) and "beat_cut" in sfx_map:
            sfx_list.append({
                "file": sfx_map["beat_cut"],
                "at": round(b_start, 3),
                "vol": 0.20,
                "punch": False,
            })

        for ev in entry.get("sfx") or []:
            rel = sfx_map.get(ev["event"], ev.get("file", ""))
            if not rel:
                continue
            if audio_library_dir is not None and not (audio_library_dir / rel).is_file():
                raise FileNotFoundError(f"SFX asset missing in audio library: {audio_library_dir / rel}")
            t = resolve_cue_time(ev, b_start, b_end, words_doc)
            sfx_list.append({
                "file": rel,
                "at": round(t, 3),
                "vol": float(ev.get("vol", 0.17)),
                "punch": bool(ev.get("punch", False)),
            })

    sfx_list.sort(key=lambda x: x["at"])

    broll_list: list[dict[str, Any]] = []
    for br in scene_plan.get("broll") or []:
        broll_list.append({
            "file": br["file"],
            "start": float(br["start"]),
            "end": float(br["end"]),
            "fade_in": float(br.get("fade_in", 0.14)),
            "fade_out": float(br.get("fade_out", 0.18)),
            "zoom_from": float(br.get("zoom_from", 1.0)),
            "zoom_to": float(br.get("zoom_to", 1.07)),
            "pan": str(br.get("pan", "center")),
        })

    broll_scale = float(profile.get("broll_scale", style.get("broll_scale_default", 1.0)))

    return cast(dict[str, Any], {
        "manim_video_rel": manim_video_rel,
        "voice_wav_rel": voice_wav_rel,
        "captions_ass_rel": captions_ass_rel,
        "output_rel": output_rel,
        "music_wav": str(audio.get("music_bed", "music/ilm_decode_bed_v1.wav")),
        "broll_scale": broll_scale,
        "grain": int(video.get("grain", 3)),
        "loudnorm_i": float(audio.get("loudnorm_i", -13.6)),
        "intensity": {
            "hook_voice_boost_lin": float(inten.get("hook_voice_boost_lin", 0.08)),
            "hook_end": round(first_end, 3),
            "base_bed": float(inten.get("base_bed", 0.17)),
            "hook_boost": float(inten.get("hook_boost", 0.09)),
            "mid_start": round(mid_start, 3),
            "mid_end": round(mid_end, 3),
            "mid_boost": float(inten.get("mid_boost", 0.07)),
            "outro_boost": float(inten.get("outro_boost", 0.11)),
        },
        "mute_windows": list(scene_plan.get("mute_windows") or []),
        "broll": broll_list,
        "sfx": sfx_list,
    })


def load_json(path: str | Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(Path(path).read_text(encoding="utf-8")))
