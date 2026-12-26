from __future__ import annotations

import json
from typing import Any

from core.scene_plan import load_channel_yaml, validate_scene_plan
from core.scene_planner import _extract_plan_dict, generate_scene_plan


class _FakeRouter:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def complete(self, role: str, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        res = self._responses[self.calls]
        self.calls += 1
        return res


def _beats() -> dict[str, Any]:
    return {
        "beats": [
            {"id": "b01", "start": 0.0, "end": 6.0, "title": "HOOK", "subtitle": ""},
            {"id": "b02", "start": 6.0, "end": 18.0, "title": "FLOW", "subtitle": ""},
        ]
    }


def test_extract_plan_dict_shapes() -> None:
    sample = {"schema_version": "1.0", "format": "short", "beats": []}
    assert _extract_plan_dict({"data": sample}) == sample
    assert _extract_plan_dict({"json": sample}) == sample
    assert _extract_plan_dict({"text": f"```json\n{json.dumps(sample)}\n```"}) == sample


def test_generate_scene_plan_retries_and_sanitizes_broll() -> None:
    cfg = load_channel_yaml("channels/ilm-decode/channel.yaml")
    bad_first = {
        "provider": "fake",
        "model": "m1",
        "json": {
            "schema_version": "1.0",
            "format": "short",
            "beats": [
                {"id": "b01", "archetype": "mechanism_flow", "accent": "hot", "params": {"steps": []}},
            ],
        },
    }
    good_second = {
        "provider": "fake",
        "model": "m1",
        "text": json.dumps({
            "schema_version": "1.0",
            "format": "short",
            "beats": [
                {
                    "id": "b01",
                    "archetype": "vs_compare",
                    "accent": "hot",
                    "params": {
                        "left": {"label": "HOT", "color": "hot", "steam": True},
                        "right": {"label": "COLD", "color": "cold", "frost": True},
                        "badge": "TEST",
                        "verdict": "EDGE",
                    },
                    "sfx": [{"event": "reveal", "frac": 0.5}],
                },
                {
                    "id": "b02",
                    "archetype": "mechanism_flow",
                    "accent": "amber",
                    "params": {"source_label": "CUP", "steps": ["Steam", "Cool"]},
                },
            ],
            "broll": [
                {"file": "hero_alt.png", "start": 7.0, "end": 8.5},
                {"file": "hallucinated.png", "start": 1.0, "end": 2.5},
            ],
        }),
    }
    router = _FakeRouter([bad_first, good_second])
    plan, meta = generate_scene_plan(
        beats_doc=_beats(),
        channel_cfg=cfg,
        fmt="short",
        available_broll=["hero_alt.png"],
        router=router,
    )
    assert router.calls == 2
    assert meta["attempts"] == 2
    assert len(plan["broll"]) == 1 and plan["broll"][0]["file"] == "hero_alt.png"
    assert any("hallucinated.png" in n for n in meta["sanitize_notes"])
    errors, _ = validate_scene_plan(plan, _beats(), cfg)
    assert errors == []


def test_auto_sfx_events_filtered_from_prompt_and_sanitized() -> None:
    from core.scene_planner import _build_messages

    cfg = load_channel_yaml("channels/ilm-decode/channel.yaml")
    msgs = _build_messages(
        fmt="short",
        beats_doc=_beats(),
        script_plan=None,
        channel_cfg=cfg,
        available_broll=[],
    )
    payload = json.loads(msgs[1]["content"].split("PLAN THIS EPISODE:\n", 1)[1])
    assert "hook_open" not in payload["allowed_sfx_events"]
    assert "beat_cut" not in payload["allowed_sfx_events"]

    router = _FakeRouter([
        {
            "provider": "fake",
            "model": "m1",
            "json": {
                "schema_version": "1.0",
                "format": "short",
                "beats": [
                    {
                        "id": "b01",
                        "archetype": "vs_compare",
                        "accent": "hot",
                        "params": {
                            "left": {"label": "HOT", "color": "hot", "steam": True},
                            "right": {"label": "COLD", "color": "cold", "frost": True},
                            "badge": "TEST",
                            "verdict": "EDGE",
                        },
                        "sfx": [
                            {"event": "hook_open", "frac": 0.3},
                            {"event": "reveal", "frac": 0.5},
                        ],
                    },
                    {
                        "id": "b02",
                        "archetype": "mechanism_flow",
                        "accent": "amber",
                        "params": {"source_label": "CUP", "steps": ["Steam", "Cool"]},
                        "sfx": [{"event": "beat_cut", "frac": 0.2}],
                    },
                ],
            },
        }
    ])
    plan, meta = generate_scene_plan(
        beats_doc=_beats(),
        channel_cfg=cfg,
        fmt="short",
        available_broll=[],
        router=router,
    )
    assert plan["beats"][0]["sfx"] == [{"event": "reveal", "frac": 0.5}]
    assert plan["beats"][1]["sfx"] == []
    assert any("hook_open" in n for n in meta["sanitize_notes"])
    assert any("beat_cut" in n for n in meta["sanitize_notes"])
