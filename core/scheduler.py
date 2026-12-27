"""Channel publishing cadence, companion Short stagger, and release-mode policy."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAY_TO_WEEKDAY: dict[str, int] = {
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}

DEFAULT_PUBLISHING: dict[str, Any] = {
    "mode": "draft",
    "long_per_week": 2,
    "days_utc": ["wed", "sun"],
    "time_utc": "14:00",
    "short_offset_hours": 24,
    "min_lead_hours": 6,
    "min_worthiness_score": 78,
    "max_scripted_buffer": 100,
    "max_rendered_buffer": 6,
    "quota_daily_uploads": 6,
}

DEFAULT_POLICY: dict[str, Any] = {
    "max_similarity": 0.55,
    "max_rewrite_loops": 1,
    "require_gate2_for_schedule": True,
    "ai_disclosure_default": False,
}


def get_publishing_config(channel_cfg: dict[str, Any]) -> dict[str, Any]:
    raw_pub = channel_cfg.get("publishing")
    raw_pol = channel_cfg.get("policy")
    pub = dict(DEFAULT_PUBLISHING)
    if isinstance(raw_pub, dict):
        pub.update(raw_pub)
    pol = dict(DEFAULT_POLICY)
    if isinstance(raw_pol, dict):
        pol.update(raw_pol)
    return {"publishing": pub, "policy": pol}


def _parse_utc_iso(iso_ts: str) -> datetime:
    cleaned = iso_ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _format_utc_z(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_occupied(occupied_iso: set[str] | None) -> set[str]:
    if not occupied_iso:
        return set()
    return {_format_utc_z(_parse_utc_iso(ts)) for ts in occupied_iso if ts.strip()}


def _parse_hhmm(raw: str) -> tuple[int, int]:
    parts = raw.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"publishing.time_utc must be HH:MM (got '{raw}')")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"publishing.time_utc out of range (got '{raw}')")
    return hour, minute


def current_pt_day(now: datetime | None = None) -> str:
    base = now.astimezone(UTC) if now is not None else datetime.now(UTC)
    try:
        pt_tz = ZoneInfo("America/Los_Angeles")
        return base.astimezone(pt_tz).strftime("%Y-%m-%d")
    except ZoneInfoNotFoundError:
        return (base - timedelta(hours=8)).strftime("%Y-%m-%d")


def next_long_slots(
    channel_cfg: dict[str, Any],
    *,
    count: int = 1,
    occupied_iso: set[str] | None = None,
    now: datetime | None = None,
) -> list[str]:
    if count <= 0:
        return []
    pub = get_publishing_config(channel_cfg)["publishing"]
    raw_days = pub.get("days_utc") or []
    weekdays: set[int] = set()
    for d in raw_days:
        key = str(d).strip().lower()[:3]
        if key not in DAY_TO_WEEKDAY:
            raise ValueError(f"Invalid weekday in publishing.days_utc: '{d}'")
        weekdays.add(DAY_TO_WEEKDAY[key])
    if not weekdays:
        raise ValueError("publishing.days_utc must contain at least one weekday.")

    hour, minute = _parse_hhmm(str(pub.get("time_utc", "14:00")))
    lead_hours = max(0, int(pub.get("min_lead_hours", 6)))
    base = now.astimezone(UTC) if now is not None else datetime.now(UTC)
    min_dt = base + timedelta(hours=lead_hours)
    taken = _normalize_occupied(occupied_iso)

    slots: list[str] = []
    start_date = base.date()
    for day_offset in range(400):
        cand_date = start_date + timedelta(days=day_offset)
        if cand_date.weekday() not in weekdays:
            continue
        cand_dt = datetime(
            cand_date.year,
            cand_date.month,
            cand_date.day,
            hour,
            minute,
            tzinfo=UTC,
        )
        if cand_dt < min_dt:
            continue
        formatted = _format_utc_z(cand_dt)
        if formatted in taken:
            continue
        slots.append(formatted)
        taken.add(formatted)
        if len(slots) >= count:
            break
    return slots


def companion_short_slot(
    parent_publish_at: str,
    channel_cfg: dict[str, Any],
    *,
    occupied_iso: set[str] | None = None,
    index: int = 0,
) -> str:
    pub = get_publishing_config(channel_cfg)["publishing"]
    offset_hours = max(1, int(pub.get("short_offset_hours", 24)))
    taken = _normalize_occupied(occupied_iso)
    cand = _parse_utc_iso(parent_publish_at) + timedelta(hours=offset_hours * (index + 1))
    while _format_utc_z(cand) in taken:
        cand += timedelta(hours=1)
    return _format_utc_z(cand)


def evaluate_release_mode(
    channel_cfg: dict[str, Any],
    *,
    gate2_decision: str,
    gate2_score: int,
    contains_synthetic_media: bool = False,
) -> dict[str, Any]:
    resolved = get_publishing_config(channel_cfg)
    pub = resolved["publishing"]
    pol = resolved["policy"]

    mode = str(pub.get("mode", "draft")).strip().lower()
    min_score = int(pub.get("min_worthiness_score", 78))
    require_g2 = bool(pol.get("require_gate2_for_schedule", True))
    ai_disclosure = bool(contains_synthetic_media or pol.get("ai_disclosure_default", False))

    if mode != "scheduled":
        return {
            "privacy": "private",
            "schedule": False,
            "contains_synthetic_media": ai_disclosure,
            "reason": "Channel publishing.mode is 'draft'; leaving unpublished.",
        }

    decision_norm = gate2_decision.strip().upper()
    if require_g2 and (decision_norm != "PASS" or gate2_score < min_score):
        return {
            "privacy": "private",
            "schedule": False,
            "contains_synthetic_media": ai_disclosure,
            "reason": (
                f"Gate 2 did not clear schedule threshold "
                f"(decision={decision_norm}, score={gate2_score}, required>={min_score})."
            ),
        }

    return {
        "privacy": "private",
        "schedule": True,
        "contains_synthetic_media": ai_disclosure,
        "reason": f"Cleared for scheduled publish (score={gate2_score}).",
    }


def check_buffer_capacity(
    scripted_count: int,
    rendered_count: int,
    channel_cfg: dict[str, Any],
) -> dict[str, Any]:
    pub = get_publishing_config(channel_cfg)["publishing"]
    max_scripted = max(0, int(pub.get("max_scripted_buffer", 100)))
    max_rendered = max(0, int(pub.get("max_rendered_buffer", 6)))
    scripted_headroom = max(0, max_scripted - max(0, scripted_count))
    rendered_headroom = max(0, max_rendered - max(0, rendered_count))
    return {
        "can_script_more": scripted_headroom > 0,
        "can_render_more": rendered_headroom > 0,
        "scripted_headroom": scripted_headroom,
        "rendered_headroom": rendered_headroom,
        "max_scripted_buffer": max_scripted,
        "max_rendered_buffer": max_rendered,
    }
