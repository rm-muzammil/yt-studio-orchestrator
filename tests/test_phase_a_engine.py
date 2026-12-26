"""Phase A contract tests: scene_plan schema, word anchors, composite builder, manifest."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.manifest import sha256_file, update_state, write_manifest
from core.scene_plan import (
    ARCHETYPES,
    build_composite_plan,
    load_channel_yaml,
    resolve_word_anchor,
    validate_scene_plan,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _sample_beats() -> dict[str, Any]:
    return {
        "beats": [
            {"id": "b01", "start": 0.0, "end": 3.0, "title": "VS", "subtitle": ""},
            {"id": "b02", "start": 3.0, "end": 6.0, "title": "FLOW", "subtitle": ""},
            {"id": "b03", "start": 6.0, "end": 9.0, "title": "CURVE", "subtitle": ""},
            {"id": "b04", "start": 9.0, "end": 12.0, "title": "CHAMBER", "subtitle": ""},
            {"id": "b05", "start": 12.0, "end": 15.0, "title": "TIME", "subtitle": ""},
            {"id": "b06", "start": 15.0, "end": 18.0, "title": "STUDIES", "subtitle": ""},
            {"id": "b07", "start": 18.0, "end": 21.0, "title": "HUB", "subtitle": ""},
            {"id": "b08", "start": 21.0, "end": 24.0, "title": "RACE", "subtitle": ""},
            {"id": "b09", "start": 24.0, "end": 27.0, "title": "VERDICT", "subtitle": ""},
        ]
    }


def _sample_plan(fmt: str = "long") -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "format": fmt,
        "beats": [
            {
                "id": "b01",
                "archetype": "vs_compare",
                "accent": "hot",
                "params": {
                    "left": {"label": "HOT", "color": "hot", "level": 0.72, "steam": True},
                    "right": {"label": "COLD", "color": "cold", "level": 0.72, "frost": True},
                    "badge": "HOT VS COLD",
                    "verdict": "EDGE CASES",
                    "winner": "left",
                },
                "sfx": [{"event": "resolve", "word_anchor": {"phrase": "hot wins"}}],
            },
            {
                "id": "b02",
                "archetype": "mechanism_flow",
                "accent": "amber",
                "params": {"source_label": "OPEN CUP", "steps": ["Steam", "Less Mass", "Faster Drop"], "steam": True, "takeaway": "MASS LOSS"},
            },
            {
                "id": "b03",
                "archetype": "dual_curve_graph",
                "accent": "red",
                "params": {
                    "x_range": [0, 10, 2],
                    "y_range": [-8, 10, 4],
                    "threshold": 0.0,
                    "curves": [
                        {"color": "hot", "points": [[0, 7], [4.2, -2], [4.8, 0], [10, 0]], "callout": "-2C", "callout_x": 4.2, "callout_dir": "DOWN"},
                        {"color": "cold", "points": [[0, 4.5], [6.8, -6], [7.4, 0], [10, 0]], "callout": "-6C", "callout_x": 6.8, "callout_dir": "RIGHT"},
                    ],
                    "flags": ["SHELF", "LID", "SENSOR"],
                    "takeaway": "SUPERCOOLING",
                },
            },
            {
                "id": "b04",
                "archetype": "particle_chamber",
                "accent": "cyan",
                "params": {"mode": "convection", "left_label": "HOT", "right_label": "COLD", "takeaway": "FAST CURRENTS"},
            },
            {
                "id": "b05",
                "archetype": "timeline_rail",
                "accent": "amber",
                "params": {
                    "nodes": [
                        {"year": "~350 BCE", "label": "Aristotle"},
                        {"year": "1963", "label": "Mpemba"},
                        {"year": "1969", "label": "Osborne"},
                    ],
                    "takeaway": "2,000+ YEARS",
                },
            },
            {
                "id": "b06",
                "archetype": "study_vs_study",
                "accent": "cyan",
                "params": {
                    "left": {"year": "2016", "title": "Burridge", "subtitle": "Water", "badge": "NO EFFECT", "color": "red"},
                    "right": {"year": "2020", "title": "Laser Trap", "subtitle": "Beads", "badge": "REPEATABLE", "color": "cyan", "optical_trap": True},
                },
            },
            {
                "id": "b07",
                "archetype": "factor_hub",
                "accent": "amber",
                "params": {
                    "hub_label": "FREEZE TIME",
                    "vanish_label": "VANISHES",
                    "factors": [
                        {"label": "EVAP", "color": "hot"},
                        {"label": "CONV", "color": "cyan"},
                        {"label": "GAS", "color": "slate"},
                        {"label": "SUPERCOOL", "color": "ice"},
                    ],
                    "variables": ["CUP", "LID", "PURITY", "AIRFLOW"],
                },
            },
            {
                "id": "b08",
                "archetype": "race_bars",
                "accent": "cyan",
                "params": {
                    "finish_label": "0C",
                    "lanes": [
                        {"label": "HOT", "color": "hot", "target": 0.65},
                        {"label": "COLD", "color": "cold", "target": 0.99},
                    ],
                    "winner_label": "COLD WINS",
                    "takeaway": "COVERED TRAY",
                },
            },
            {
                "id": "b09",
                "archetype": "verdict_card",
                "accent": "ok",
                "params": {
                    "question": "DOES HOT BEAT COLD?",
                    "verdict": "ONLY IN EDGE CASES",
                    "checks": ["Open cup", "Convection", "Gases", "Nucleation"],
                },
            },
        ],
    }


def test_channel_style_profile_loaded() -> None:
    cfg = load_channel_yaml(REPO_ROOT / "channels" / "ilm-decode" / "channel.yaml")
    sp = cfg["style_profile"]
    assert sp["style_version"] == "2.0-kinetic"
    assert cfg["profiles"]["long"]["broll_scale"] == 1.0
    assert cfg["profiles"]["short"]["broll_scale"] == 1.0
    assert "resolve" in sp["sfx_map"]


def test_all_9_archetypes_valid_and_composite_builds() -> None:
    cfg = load_channel_yaml(REPO_ROOT / "channels" / "ilm-decode" / "channel.yaml")
    beats = _sample_beats()
    plan = _sample_plan("long")
    errors, warnings = validate_scene_plan(plan, beats, cfg)
    assert not errors, errors
    assert not warnings, warnings
    assert {b["archetype"] for b in plan["beats"]} == set(ARCHETYPES) - {"custom_scene"}

    words = {"words": [{"word": "hot", "start": 1.2, "end": 1.4}, {"word": "wins!", "start": 1.4, "end": 1.8}]}
    assert resolve_word_anchor(words, "hot wins", after=0.0, before=3.0) == 1.2

    cplan = build_composite_plan(
        plan, beats, cfg, manim_video_rel="render.mp4", words_doc=words
    )
    assert cplan["broll_scale"] == 1.0
    assert any(s["file"].endswith("chime_resolve.wav") and s["at"] == 1.2 for s in cplan["sfx"])


def test_invalid_sfx_and_color_rejected() -> None:
    cfg = load_channel_yaml(REPO_ROOT / "channels" / "ilm-decode" / "channel.yaml")
    plan = _sample_plan("long")
    plan["beats"][0]["accent"] = "neon_magenta"
    plan["beats"][0]["sfx"] = [{"event": "fake_boom"}]
    errors, _ = validate_scene_plan(plan, _sample_beats(), cfg)
    assert any("invalid color" in e for e in errors)
    assert any("unknown event" in e for e in errors)


def test_manifest_and_state_atomic(tmp_path: Path) -> None:
    beats_f = tmp_path / "beats.json"
    mp4_f = tmp_path / "out.mp4"
    beats_f.write_text('{"beats":[]}', encoding="utf-8")
    mp4_f.write_bytes(b"fake")
    chan_f = REPO_ROOT / "channels" / "ilm-decode" / "channel.yaml"

    m = write_manifest(
        tmp_path,
        repo_root=REPO_ROOT,
        channel_yaml=chan_f,
        style_version="2.0-kinetic",
        fmt="long",
        beats_path=beats_f,
        scene_plan_path=None,
        master_path=mp4_f,
    )
    assert m.is_file()
    assert len(sha256_file(chan_f)) == 64

    st = update_state(tmp_path, "render", "ok", "test")
    assert st.is_file()
