"""Contract tests for core.scheduler cadence, Short stagger, PT day, and release policy."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core.scheduler import (
    check_buffer_capacity,
    companion_short_slot,
    current_pt_day,
    evaluate_release_mode,
    next_long_slots,
)


def _cfg(mode: str = "draft") -> dict[str, Any]:
    return {
        "publishing": {
            "mode": mode,
            "long_per_week": 2,
            "days_utc": ["wed", "sun"],
            "time_utc": "14:00",
            "short_offset_hours": 24,
            "min_lead_hours": 6,
            "min_worthiness_score": 78,
            "max_scripted_buffer": 100,
            "max_rendered_buffer": 6,
        },
        "policy": {
            "require_gate2_for_schedule": True,
            "ai_disclosure_default": False,
        },
    }


def test_next_long_slots_and_occupied_skip() -> None:
    # Sunday 2026-12-27 06:00 UTC -> 14:00 UTC same day is 8h away (> 6h lead)
    now = datetime(2026, 12, 27, 6, 0, tzinfo=UTC)
    slots = next_long_slots(
        _cfg(),
        count=3,
        occupied_iso={"2026-12-30T14:00:00+00:00"},
        now=now,
    )
    assert slots == [
        "2026-12-27T14:00:00Z",
        "2027-01-03T14:00:00Z",
        "2027-01-06T14:00:00Z",
    ]


def test_min_lead_hours_skips_same_day_slot() -> None:
    # 10:00 UTC -> 14:00 UTC is only 4h away (< 6h lead) -> skip to Wednesday Dec 30
    now = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
    assert next_long_slots(_cfg(), count=1, now=now) == ["2026-12-30T14:00:00Z"]


def test_companion_short_slot_staggers_and_avoids_collision() -> None:
    s1 = companion_short_slot(
        "2026-12-30T14:00:00Z",
        _cfg(),
        occupied_iso={"2026-12-31T14:00:00Z"},
        index=0,
    )
    assert s1 == "2026-12-31T15:00:00Z"


def test_release_mode_gate2_and_synthetic_disclosure() -> None:
    draft_res = evaluate_release_mode(_cfg("draft"), gate2_decision="PASS", gate2_score=90)
    assert draft_res["schedule"] is False
    assert draft_res["privacy"] == "private"

    blocked = evaluate_release_mode(_cfg("scheduled"), gate2_decision="MODIFY", gate2_score=85)
    assert blocked["schedule"] is False

    low_score = evaluate_release_mode(_cfg("scheduled"), gate2_decision="PASS", gate2_score=74)
    assert low_score["schedule"] is False

    ok = evaluate_release_mode(
        _cfg("scheduled"),
        gate2_decision="PASS",
        gate2_score=86,
        contains_synthetic_media=True,
    )
    assert ok["schedule"] is True
    assert ok["privacy"] == "private"
    assert ok["contains_synthetic_media"] is True


def test_pt_day_and_buffer_capacity() -> None:
    # 2026-12-27 06:00 UTC = 2026-12-26 22:00 PST
    assert current_pt_day(datetime(2026, 12, 27, 6, 0, tzinfo=UTC)) == "2026-12-26"
    cap = check_buffer_capacity(scripted_count=40, rendered_count=6, channel_cfg=_cfg())
    assert cap["can_script_more"] is True
    assert cap["scripted_headroom"] == 60
    assert cap["can_render_more"] is False
    assert cap["rendered_headroom"] == 0
