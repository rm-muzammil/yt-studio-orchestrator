"""Shared kinetic Manim engine primitives and bug-prevention guardrails for Ilm Decode."""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np
from manim import (
    Axes,
    Circle,
    CurvedArrow,
    DashedLine,
    DOWN,
    Dot,
    FadeIn,
    FadeOut,
    Indicate,
    LEFT,
    Line,
    Mobject,
    MovingCameraScene,
    ORIGIN,
    RIGHT,
    Rectangle,
    RoundedRectangle,
    UL,
    UP,
    VGroup,
    VMobject,
    ValueTracker,
    config as manim_config,
    smooth,
    there_and_back,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ilm_theme import (  # noqa: E402
    PALETTE,
    make_pill,
    txt,
)

# Semantic accent defaults (overridable per channel style_profile)
HEX_HOT = "#F97316"
HEX_HOT_SOFT = "#FB923C"
HEX_COLD = "#38BDF8"
HEX_ICE = "#BAE6FD"
HEX_OK = "#22C55E"
HEX_SLATE = "#94A3B8"

# Safe drawing bounds inside logical Manim frame coordinates.
# Leaves room for left-accent header (top) and ASS subtitles / Shorts UI chrome (bottom).
SAFE_BOUNDS: dict[str, tuple[float, float, float, float]] = {
    # (x_min, x_max, y_min, y_max)
    "long": (-6.76, 6.76, -3.05, 3.70),   # 14.222 x 8.0 frame
    "short": (-3.65, 3.65, -4.85, 6.05),  # 8.0 x 14.222 frame
}


def setup_canvas(fmt: str) -> tuple[float, float]:
    """Configure Manim logical frame dimensions for 'long' (16:9) or 'short' (9:16)."""
    if fmt == "short":
        w, h = 8.0, 14.222
    else:
        w, h = 14.222, 8.0
    manim_config.frame_width = w
    manim_config.frame_height = h
    return w, h


def mark_hollow(mob: VMobject) -> VMobject:
    """Lock fill_opacity=0.0 permanently on stroke-only shapes to prevent white-box flashes."""
    mob._ilm_hollow = True  # type: ignore[attr-defined]
    mob.set_fill(opacity=0.0)
    return mob


def is_hollow(mob: Mobject) -> bool:
    return bool(getattr(mob, "_ilm_hollow", False))


def _is_empty_mob(mob: Mobject) -> bool:
    if isinstance(mob, VMobject) and mob.get_num_points() > 0:
        return False
    return all(_is_empty_mob(sub) for sub in mob.submobjects)


def check_safe_zone(mob: Mobject, fmt: str = "long", label: str = "") -> list[str]:
    """Return violation messages if mob extends outside the format's caption-safe bounds."""
    if _is_empty_mob(mob):
        return []
    x_min, x_max, y_min, y_max = SAFE_BOUNDS[fmt]
    name = label or mob.__class__.__name__
    issues: list[str] = []
    if float(mob.get_left()[0]) < x_min:
        issues.append(f"{name}: left={mob.get_left()[0]:.2f} < {x_min:.2f}")
    if float(mob.get_right()[0]) > x_max:
        issues.append(f"{name}: right={mob.get_right()[0]:.2f} > {x_max:.2f}")
    if float(mob.get_bottom()[1]) < y_min:
        issues.append(f"{name}: bottom={mob.get_bottom()[1]:.2f} < {y_min:.2f}")
    if float(mob.get_top()[1]) > y_max:
        issues.append(f"{name}: top={mob.get_top()[1]:.2f} > {y_max:.2f}")
    return issues


def check_overlaps(
    items: Sequence[tuple[str, Mobject]],
    pad: float = 0.02,
) -> list[str]:
    """Return pairwise bounding-box overlap messages (positive pad enforces minimum spacing)."""
    issues: list[str] = []
    boxes: list[tuple[str, float, float, float, float]] = []
    for name, mob in items:
        if _is_empty_mob(mob):
            continue
        boxes.append((
            name,
            float(mob.get_left()[0]),
            float(mob.get_right()[0]),
            float(mob.get_bottom()[1]),
            float(mob.get_top()[1]),
        ))
    for i in range(len(boxes)):
        n1, l1, r1, b1, t1 = boxes[i]
        for j in range(i + 1, len(boxes)):
            n2, l2, r2, b2, t2 = boxes[j]
            if (r1 + pad > l2) and (r2 + pad > l1) and (t1 + pad > b2) and (t2 + pad > b1):
                issues.append(f"overlap: {n1} <-> {n2}")
    return issues


def assert_layout_clean(
    items: Sequence[tuple[str, Mobject]],
    fmt: str = "long",
    check_pairs: bool = True,
    pad: float = 0.0,
) -> None:
    """Fail fast before a 1080p render if any element violates safe margins or overlaps."""
    issues: list[str] = []
    for name, mob in items:
        issues.extend(check_safe_zone(mob, fmt=fmt, label=name))
    if check_pairs:
        issues.extend(check_overlaps(items, pad=pad))
    if issues:
        raise AssertionError("Layout guardrail failure:\n  - " + "\n  - ".join(issues))


def make_header(
    title: str,
    subtitle: str = "",
    accent: str = PALETTE["cyan"],
    palette: dict[str, str] | None = None,
) -> VGroup:
    pal = palette or PALETTE
    bar = Rectangle(width=0.09, height=0.58, fill_color=accent, fill_opacity=1.0, stroke_width=0)
    t_main = txt(title, size=27, color=pal["text"], bold=True)
    if subtitle:
        t_sub = txt(subtitle, size=18, color=pal["muted"])
        stack = VGroup(t_main, t_sub).arrange(DOWN, buff=0.05, aligned_edge=LEFT)
    else:
        stack = VGroup(t_main)
    group = VGroup(bar, stack).arrange(RIGHT, buff=0.20, aligned_edge=UP)
    group.to_corner(UL, buff=0.42)
    return group


def make_header_vertical(
    title: str,
    subtitle: str = "",
    accent: str = PALETTE["cyan"],
    palette: dict[str, str] | None = None,
) -> VGroup:
    pal = palette or PALETTE
    bar = Rectangle(width=0.08, height=0.54, fill_color=accent, fill_opacity=1.0, stroke_width=0)
    t_main = txt(title, size=25, color=pal["text"], bold=True)
    if subtitle:
        t_sub = txt(subtitle, size=16, color=pal["muted"])
        stack = VGroup(t_main, t_sub).arrange(DOWN, buff=0.04, aligned_edge=LEFT)
    else:
        stack = VGroup(t_main)
    group = VGroup(bar, stack).arrange(RIGHT, buff=0.16, aligned_edge=UP)
    group.move_to([0.0, 5.15, 0.0])
    group.align_to([-3.35, 0.0, 0.0], LEFT)
    return group


def make_card(
    width: float,
    height: float,
    border_color: str = PALETTE["border"],
    fill_color: str = PALETTE["surface_0"],
    fill_opacity: float = 0.92,
    radius: float = 0.16,
) -> RoundedRectangle:
    return RoundedRectangle(
        width=width,
        height=height,
        corner_radius=radius,
        fill_color=fill_color,
        fill_opacity=fill_opacity,
        stroke_color=border_color,
        stroke_width=2.2,
    )


def make_base_axes(
    x_len: float,
    y_len: float,
    x_range: Sequence[float],
    y_range: Sequence[float],
    color: str = PALETTE["muted"],
) -> Axes:
    return Axes(
        x_range=list(x_range),
        y_range=list(y_range),
        x_length=x_len,
        y_length=y_len,
        tips=False,
        axis_config={"color": color, "stroke_width": 2.2},
    )


def dim_card_anims(card: RoundedRectangle, factor: float) -> list[Any]:
    return [card.animate.set_fill(opacity=0.92 * factor).set_stroke(opacity=1.0 * factor)]


def safe_dim_leaves(
    mob: Mobject,
    factor: float,
    base_fill: float | None = None,
    base_stroke: float | None = None,
) -> list[Any]:
    """Safely dim or restore leaves without EVER filling hollow stroke-only VMobjects."""
    anims: list[Any] = []
    for leaf in mob.get_family():
        if len(leaf.submobjects) > 0:
            continue
        if not isinstance(leaf, VMobject):
            continue
        if is_hollow(leaf):
            st = (base_stroke if base_stroke is not None else 1.0) * factor
            anims.append(leaf.animate.set_stroke(opacity=st).set_fill(opacity=0.0))
        else:
            fl = (base_fill if base_fill is not None else float(leaf.get_fill_opacity())) * factor
            st_cur = float(leaf.get_stroke_opacity())
            if st_cur > 0:
                st = (base_stroke if base_stroke is not None else st_cur) * factor
                anims.append(leaf.animate.set_fill(opacity=fl).set_stroke(opacity=st))
            else:
                anims.append(leaf.animate.set_fill(opacity=fl))
    return anims


def pulse_ring(
    center: Sequence[float],
    w: float,
    h: float,
    color: str,
    corner_radius: float = 0.20,
) -> RoundedRectangle:
    ring = RoundedRectangle(
        width=w,
        height=h,
        corner_radius=corner_radius,
        fill_opacity=0.0,
        stroke_color=color,
        stroke_width=4.2,
        stroke_opacity=0.92,
    ).move_to(list(center))
    mark_hollow(ring)
    return ring


def attach_steam(
    base_x: float,
    base_y: float,
    span: float,
    height: float = 0.52,
    count: int = 8,
    speed: float = 0.85,
    color: str = HEX_HOT_SOFT,
    radius_base: float = 0.052,
) -> VGroup:
    layer = VGroup()
    for i in range(count):
        frac_x = (i / max(1, count - 1)) - 0.5 if count > 1 else 0.0
        x0 = base_x + frac_x * span
        phase = (i * 0.37) % 1.0
        amp = 0.045 + (i % 3) * 0.022
        dot = Dot(
            [x0, base_y + phase * height, 0.0],
            radius=radius_base + (i % 3) * 0.014,
            color=color,
            fill_opacity=0.0,
            stroke_width=0,
        )
        state = {"t": 0.0}

        def _upd(
            mob: Mobject,
            dt: float,
            _x0: float = x0,
            _by: float = base_y,
            _h: float = height,
            _ph: float = phase,
            _sp: float = speed,
            _amp: float = amp,
            _idx: int = i,
            _st: dict[str, float] = state,
        ) -> None:
            _st["t"] += dt
            u = (_ph + _st["t"] * _sp) % 1.0
            sx = _x0 + _amp * math.sin(u * math.tau + _idx * 1.1)
            sy = _by + u * _h
            mob.move_to([sx, sy, 0.0])
            if u < 0.18:
                op = (u / 0.18) * 0.68
            elif u > 0.62:
                op = max(0.0, (1.0 - u) / 0.38) * 0.68
            else:
                op = 0.68
            mob.set_fill(opacity=op)

        dot.add_updater(_upd)
        layer.add(dot)
    return layer


def attach_bubbles(
    center: Sequence[float],
    w: float,
    h: float,
    fill_frac: float = 0.72,
    count: int = 12,
    speed: float = 0.24,
    color: str = "#E0F2FE",
    radius_base: float = 0.036,
) -> VGroup:
    cx, cy = float(center[0]), float(center[1])
    hh = h * 0.5
    bot_y = cy - hh + 0.14
    liq_h = max(0.30, (h - 0.16) * fill_frac - 0.20)
    span = w - 0.38
    layer = VGroup()
    for i in range(count):
        fx = (((i * 37) % 100) / 100.0) - 0.5
        x0 = cx + fx * span
        phase = ((i * 0.29) + 0.13) % 1.0
        amp = 0.025 + (i % 3) * 0.012
        r = radius_base + (i % 3) * 0.012
        dot = Dot(
            [x0, bot_y + phase * liq_h, 0.0],
            radius=r,
            color=color,
            fill_opacity=0.38,
            stroke_color=color,
            stroke_width=1.2,
            stroke_opacity=0.80,
        )
        state = {"t": 0.0}

        def _upd(
            mob: Mobject,
            dt: float,
            _x0: float = x0,
            _by: float = bot_y,
            _lh: float = liq_h,
            _ph: float = phase,
            _sp: float = speed,
            _amp: float = amp,
            _idx: int = i,
            _st: dict[str, float] = state,
        ) -> None:
            _st["t"] += dt
            u = (_ph + _st["t"] * _sp) % 1.0
            sx = _x0 + _amp * math.sin(u * math.tau + _idx * 1.3)
            sy = _by + u * _lh
            mob.move_to([sx, sy, 0.0])
            fade = min(1.0, u / 0.12) * min(1.0, (1.0 - u) / 0.18) if (u > 0.82 or u < 0.12) else 1.0
            mob.set_fill(opacity=0.38 * fade)
            mob.set_stroke(opacity=0.80 * fade)

        dot.add_updater(_upd)
        layer.add(dot)
    return layer


def make_live_beaker(
    center: Sequence[float],
    w: float,
    h: float,
    fill_color: str,
    level_vt: ValueTracker,
    border_color: str = PALETTE["muted"],
    label: str = "",
    frost: bool = False,
) -> tuple[VGroup, dict[str, Any]]:
    """Hollow glass beaker tracking level_vt; glass/ticks/meniscus locked fill_opacity=0.0."""
    cx, cy = float(center[0]), float(center[1])
    hw, hh = w * 0.5, h * 0.5
    bot_y = cy - hh + 0.06
    max_h = h - 0.16

    init_h = max(0.14, max_h * float(level_vt.get_value()))
    liquid = Rectangle(
        width=w - 0.14,
        height=init_h,
        fill_color=fill_color,
        fill_opacity=0.62,
        stroke_width=0,
    ).move_to([cx, bot_y + init_h * 0.5, 0.0])

    meniscus = Line(
        [cx - hw + 0.08, bot_y + init_h, 0.0],
        [cx + hw - 0.08, bot_y + init_h, 0.0],
        stroke_color="#F8FAFC",
        stroke_opacity=0.72,
        stroke_width=2.5,
    )
    mark_hollow(meniscus)

    def _upd_liq(mob: Mobject, _vt: ValueTracker = level_vt, _cx: float = cx, _by: float = bot_y, _mh: float = max_h) -> None:
        lh = max(0.14, _mh * max(0.08, min(0.95, float(_vt.get_value()))))
        mob.stretch_to_fit_height(lh)
        mob.move_to([_cx, _by + lh * 0.5, 0.0])

    def _upd_men(mob: Mobject, _vt: ValueTracker = level_vt, _by: float = bot_y, _mh: float = max_h) -> None:
        lh = max(0.14, _mh * max(0.08, min(0.95, float(_vt.get_value()))))
        mob.set_y(_by + lh)

    liquid.add_updater(_upd_liq)
    meniscus.add_updater(_upd_men)

    glass = VMobject(stroke_color=border_color, stroke_width=3.8, fill_opacity=0.0)
    glass.set_points_as_corners([
        [cx - hw - 0.10, cy + hh + 0.06, 0.0],
        [cx - hw, cy + hh - 0.02, 0.0],
        [cx - hw, cy - hh, 0.0],
        [cx + hw, cy - hh, 0.0],
        [cx + hw, cy + hh - 0.02, 0.0],
        [cx + hw + 0.10, cy + hh + 0.06, 0.0],
    ])
    mark_hollow(glass)

    ticks = VGroup(*[
        mark_hollow(
            Line(
                [cx - hw + 0.12, cy - hh + f * h, 0.0],
                [cx - hw + 0.34, cy - hh + f * h, 0.0],
                stroke_color=PALETTE["muted"],
                stroke_opacity=0.45,
                stroke_width=1.5,
            )
        )
        for f in (0.25, 0.50, 0.75)
    ])

    grp = VGroup(liquid, meniscus, ticks, glass)
    crystals = None
    if frost:
        crystals = VGroup()
        for dx in np.linspace(-hw * 0.66, hw * 0.66, 5):
            crystals.add(Dot([cx + dx, bot_y + init_h + 0.04, 0.0], radius=0.042, color=HEX_ICE, fill_opacity=0.90, stroke_width=0))
        grp.add(crystals)

    lbl_mob = None
    if label:
        lbl_mob = txt(label, size=17, color=border_color, bold=True).next_to(glass, DOWN, buff=0.14)
        grp.add(lbl_mob)

    refs: dict[str, Any] = {
        "liquid": liquid,
        "meniscus": meniscus,
        "ticks": ticks,
        "glass": glass,
        "frost": crystals,
        "label": lbl_mob,
    }
    return grp, refs


def beaker_dim_anims(refs: dict[str, Any], factor: float) -> list[Any]:
    """Leaf-level beaker dim/restore guaranteeing hollow glass/ticks/meniscus stay unfilled."""
    anims: list[Any] = [
        refs["liquid"].animate.set_fill(opacity=0.62 * factor),
        refs["meniscus"].animate.set_stroke(opacity=0.72 * factor).set_fill(opacity=0.0),
        refs["glass"].animate.set_stroke(opacity=1.0 * factor).set_fill(opacity=0.0),
    ]
    for tk in refs["ticks"]:
        anims.append(tk.animate.set_stroke(opacity=0.45 * factor).set_fill(opacity=0.0))
    if refs["frost"] is not None:
        for cr in refs["frost"]:
            anims.append(cr.animate.set_fill(opacity=0.90 * factor).set_stroke(opacity=0.0))
    if refs["label"] is not None:
        anims.append(refs["label"].animate.set_fill(opacity=1.0 * factor).set_stroke(opacity=0.0))
    return anims


def make_bar_gauge(
    center: Sequence[float],
    w: float,
    h: float,
    vt: ValueTracker,
    min_val: float,
    max_val: float,
    fill_color: str,
    title: str,
    unit_lo: str,
    unit_hi: str,
) -> VGroup:
    cx, cy = float(center[0]), float(center[1])
    bg = RoundedRectangle(
        width=w,
        height=h,
        corner_radius=0.10,
        fill_color=PALETTE["surface_0"],
        fill_opacity=0.95,
        stroke_color=PALETTE["border"],
        stroke_width=2.2,
    ).move_to([cx, cy, 0.0])

    pad = 0.08
    inner_h = h - pad * 2
    bot_y = cy - h * 0.5 + pad
    init_frac = max(0.06, min(1.0, (float(vt.get_value()) - min_val) / max(1e-6, max_val - min_val)))
    init_h = max(0.08, inner_h * init_frac)
    bar = Rectangle(
        width=w - pad * 2,
        height=init_h,
        fill_color=fill_color,
        fill_opacity=0.92,
        stroke_width=0,
    ).move_to([cx, bot_y + init_h * 0.5, 0.0])

    def _upd_bar(
        mob: Mobject,
        _vt: ValueTracker = vt,
        _cx: float = cx,
        _by: float = bot_y,
        _ih: float = inner_h,
        _lo: float = min_val,
        _hi: float = max_val,
    ) -> None:
        frac = max(0.06, min(1.0, (float(_vt.get_value()) - _lo) / max(1e-6, _hi - _lo)))
        bh = max(0.08, _ih * frac)
        mob.stretch_to_fit_height(bh)
        mob.move_to([_cx, _by + bh * 0.5, 0.0])

    bar.add_updater(_upd_bar)
    lbl_top = txt(unit_hi, size=14, color=PALETTE["muted"], mono=True).next_to(bg, UP, buff=0.06)
    lbl_name = txt(title, size=16, color=fill_color, bold=True).next_to(lbl_top, UP, buff=0.08)
    lbl_bot = txt(unit_lo, size=13, color=PALETTE["muted"], mono=True).next_to(bg, DOWN, buff=0.08)
    return VGroup(bg, bar, lbl_top, lbl_name, lbl_bot)


def make_h_bar(
    x_left: float,
    y: float,
    vt: ValueTracker,
    max_w: float,
    height: float,
    color: str,
) -> Rectangle:
    init_w = max(0.18, max_w * max(0.02, min(1.0, float(vt.get_value()))))
    bar = Rectangle(
        width=init_w,
        height=height,
        fill_color=color,
        fill_opacity=0.95,
        stroke_width=0,
    ).move_to([x_left + init_w * 0.5, y, 0.0])

    def _upd(mob: Mobject, _vt: ValueTracker = vt, _xl: float = x_left, _y: float = y, _mw: float = max_w) -> None:
        bw = max(0.18, _mw * max(0.02, min(1.0, float(_vt.get_value()))))
        mob.stretch_to_fit_width(bw)
        mob.move_to([_xl + bw * 0.5, _y, 0.0])

    bar.add_updater(_upd)
    return bar


def make_live_curve_dot(
    ax: Axes,
    fn: Callable[[float], float],
    t_vt: ValueTracker,
    color: str,
    radius: float = 0.09,
) -> Dot:
    dot = Dot(
        ax.c2p(float(t_vt.get_value()), float(fn(float(t_vt.get_value())))),
        radius=radius,
        color=color,
        fill_opacity=1.0,
        stroke_color="#F8FAFC",
        stroke_width=1.6,
    )
    dot.add_updater(
        lambda mob, _ax=ax, _fn=fn, _vt=t_vt: mob.move_to(
            _ax.c2p(float(_vt.get_value()), float(_fn(float(_vt.get_value()))))
        )
    )
    return dot


def make_convection_loops(center: Sequence[float], w: float, h: float, color: str, strong: bool = True) -> VGroup:
    cx, cy = float(center[0]), float(center[1])
    dx = w * 0.25
    dy = h * 0.22
    sw = 3.2 if strong else 1.8
    op = 0.92 if strong else 0.45
    tl = 0.16 if strong else 0.11

    specs = [
        ([cx - dx * 0.35, cy - dy, 0.0], [cx - dx * 0.35, cy + dy, 0.0], -1.05),
        ([cx - dx * 1.10, cy + dy, 0.0], [cx - dx * 1.10, cy - dy, 0.0], -0.85),
        ([cx + dx * 0.35, cy - dy, 0.0], [cx + dx * 0.35, cy + dy, 0.0], 1.05),
        ([cx + dx * 1.10, cy + dy, 0.0], [cx + dx * 1.10, cy - dy, 0.0], 0.85),
    ]
    grp = VGroup()
    for p0, p1, ang in specs:
        arr = CurvedArrow(np.array(p0), np.array(p1), angle=ang, color=color, stroke_width=sw, tip_length=tl)
        mark_hollow(arr)
        arr.set_stroke(opacity=op)
        if hasattr(arr, "get_tip"):
            try:
                tip = arr.get_tip()
                tip.set_fill(opacity=op).set_stroke(opacity=0.0)
            except Exception:
                pass
        grp.add(arr)
    return grp


def make_convection_dots(
    center: Sequence[float],
    w: float,
    h: float,
    color: str,
    speed: float = 0.62,
    dots_per_loop: int = 6,
    radius: float = 0.072,
    opacity: float = 0.95,
) -> VGroup:
    cx, cy = float(center[0]), float(center[1])
    rx_off = w * 0.23
    a = w * 0.19
    b = h * 0.34
    layer = VGroup()

    for side, sign in ((-1.0, 1.0), (1.0, -1.0)):
        lx = cx + side * rx_off
        for i in range(dots_per_loop):
            phase = i / float(dots_per_loop)
            dot = Dot([lx, cy, 0.0], radius=radius, color=color, fill_opacity=opacity, stroke_width=0)
            state = {"t": 0.0}

            def _upd(
                mob: Mobject,
                dt: float,
                _lx: float = lx,
                _cy: float = cy,
                _a: float = a,
                _b: float = b,
                _ph: float = phase,
                _sp: float = speed,
                _sg: float = sign,
                _st: dict[str, float] = state,
                _side: float = side,
            ) -> None:
                _st["t"] += dt
                u = (_ph + _st["t"] * _sp) % 1.0
                base_ang = 0.0 if _side < 0 else math.pi
                theta = base_ang + _sg * math.tau * u
                mob.move_to([_lx + _a * math.cos(theta), _cy + _b * math.sin(theta), 0.0])

            dot.add_updater(_upd)
            layer.add(dot)
    return layer


def make_status_pill(text_str: str, color: str, pos: Sequence[float], size: int = 16, height: float = 0.44) -> VGroup:
    return make_pill(text_str, color, PALETTE["surface_1"], color, size=size, height=height).move_to(list(pos))


class TimedKineticScene(MovingCameraScene):
    """Base timed scene enforcing sequential reveals, clean header wipes, and exact beat syncing."""

    frame_w: float = 14.222
    frame_h: float = 8.0
    fmt: str = "long"

    def init_beats(self, beats_path: Path | None = None) -> None:
        bp = beats_path or Path(os.environ["BEATS_JSON"])
        data = json.loads(bp.read_text(encoding="utf-8"))
        self.beats_data = data
        self.b = {item["id"]: item for item in data["beats"]}
        self.elapsed = 0.0
        self.hdr: VGroup | None = None
        self.stage: VGroup = VGroup()
        self._vts: list[ValueTracker] = []
        self._beat_scale: float = 1.0
        self._beat_deadline: float | None = None
        self._frames: int = 0

    def _fps(self) -> float:
        return max(1.0, float(manim_config.frame_rate))

    def anim(self, *anims: Any, run_time: float, **kwargs: Any) -> None:
        fps = self._fps()
        rt = max(1.0 / fps, float(run_time) * self._beat_scale)
        if self._beat_deadline is not None:
            deadline_f = int(round(self._beat_deadline * fps))
            rem_f = deadline_f - self._frames
            if rem_f <= 0:
                print(f"[FRAME-OVER] {self._frames} >= {deadline_f} (rt={run_time:.2f}s)")
                q_f = 1
            else:
                q_f = min(rem_f, max(1, int(round(rt * fps))))
        else:
            q_f = max(1, int(round(rt * fps)))
        q_rt = max(1e-4, q_f / fps - 1e-4)
        self.play(*anims, run_time=q_rt, **kwargs)
        self._frames += q_f
        self.elapsed = self._frames / fps

    def at(self, target_t: float) -> None:
        fps = self._fps()
        target_f = int(round(float(target_t) * fps))
        wait_f = target_f - self._frames
        if wait_f >= 1:
            q_dt = wait_f / fps
            self.wait(q_dt)
            self._frames += wait_f
            self.elapsed = self._frames / fps

    def sync_to(self, target_t: float) -> None:
        self.at(target_t)

    def beat_end(self, bid: str) -> float:
        return float(self.b[bid]["end"])

    def reg_vt(self, value: float) -> ValueTracker:
        vt = ValueTracker(value)
        self.add(vt)
        self._vts.append(vt)
        return vt

    def stop_updaters(self) -> None:
        for m in self.stage.get_family():
            m.clear_updaters()

    def reveal_then_pulse(
        self,
        mob: Mobject,
        *,
        run_time_in: float = 0.38,
        run_time_pulse: float = 0.34,
        scale_factor: float = 1.07,
        pulse_color: str | None = None,
        shift: Any = None,
    ) -> None:
        """Guarantee FadeIn completes BEFORE Indicate starts (prevents vanished-label bugs)."""
        fade_kwargs: dict[str, Any] = {}
        if shift is not None:
            fade_kwargs["shift"] = shift
        self.anim(FadeIn(mob, **fade_kwargs), run_time=run_time_in)
        # Pure scale pulse (never calls Indicate(color=...), which floods dark pill fills & shadows)
        _ = pulse_color  # kept for API compatibility
        self.anim(
            mob.animate.scale(scale_factor),
            run_time=run_time_pulse,
            rate_func=there_and_back,
        )

    def punch_zoom(self, factor: float = 0.965, run_time: float = 0.18) -> None:
        self.anim(
            self.camera.frame.animate.set(width=self.frame_w * factor, height=self.frame_h * factor).move_to(ORIGIN),
            run_time=run_time,
        )
        self.anim(
            self.camera.frame.animate.set(width=self.frame_w, height=self.frame_h).move_to(ORIGIN),
            run_time=run_time,
        )

    def swap_header(self, bid: str, accent: str, vertical: bool = False) -> VGroup:
        fn = make_header_vertical if vertical else make_header
        new_hdr = fn(self.b[bid]["title"], self.b[bid].get("subtitle", ""), accent=accent)
        anims: list[Any] = [FadeIn(new_hdr, shift=DOWN * 0.12)]
        if self.hdr is not None:
            anims.append(FadeOut(self.hdr, shift=UP * 0.12))
        self.anim(*anims, run_time=0.28)
        self.hdr = new_hdr
        return new_hdr

    def wipe_out_stage(self, shift: Any = LEFT * 0.55, run_time: float = 0.30, wipe_hdr: bool = True) -> None:
        self.stop_updaters()
        anims: list[Any] = []
        if len(self.stage) > 0:
            anims.append(FadeOut(self.stage, shift=shift))
        if wipe_hdr and self.hdr is not None:
            anims.append(FadeOut(self.hdr, shift=UP * 0.12))
            self.hdr = None
        if anims:
            self.anim(*anims, run_time=run_time)
        self.stage = VGroup()
        for vt in self._vts:
            self.remove(vt)
        self._vts.clear()
        self.camera.frame.set(width=self.frame_w, height=self.frame_h).move_to(ORIGIN)

    def ease_vt(self, vt: ValueTracker, value: float, run_time: float = 1.0) -> None:
        self.anim(vt.animate.set_value(value), run_time=run_time, rate_func=smooth)
