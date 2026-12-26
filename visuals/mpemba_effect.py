import json
import os
import sys
from pathlib import Path

import numpy as np
from manim import (
    Arrow,
    Axes,
    Circle,
    Create,
    CurvedArrow,
    DashedLine,
    DL,
    Dot,
    DOWN,
    DR,
    FadeIn,
    FadeOut,
    GrowArrow,
    GrowFromCenter,
    LEFT,
    Line,
    MovingCameraScene,
    ORIGIN,
    Polygon,
    Rectangle,
    RIGHT,
    RoundedRectangle,
    Transform,
    UL,
    UP,
    UR,
    VGroup,
    VMobject,
    there_and_back,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ilm_theme import (
    PALETTE,
    configure_canvas,
    make_bg_field,
    make_bg_field_vertical,
    make_callout,
    make_glow,
    make_hatch,
    make_pill,
    txt,
)

BEATS_PATH = Path(os.environ.get("BEATS_JSON", "episodes/003-mpemba-effect.beats.json"))

# Semantic accent colors (keeps lookups independent of unconfirmed PALETTE keys)
HEX_HOT = "#F97316"
HEX_HOT_SOFT = "#FB923C"
HEX_COLD = "#38BDF8"
HEX_ICE = "#BAE6FD"
HEX_OK = "#22C55E"
HEX_SLATE = "#94A3B8"


def make_header(title: str, subtitle: str = "", accent: str = PALETTE["cyan"]) -> VGroup:
    bar = Rectangle(width=0.09, height=0.58, fill_color=accent, fill_opacity=1.0, stroke_width=0)
    t_main = txt(title, size=27, color=PALETTE["text"], bold=True)
    if subtitle:
        t_sub = txt(subtitle, size=18, color=PALETTE["muted"])
        stack = VGroup(t_main, t_sub).arrange(DOWN, buff=0.05, aligned_edge=LEFT)
    else:
        stack = VGroup(t_main)
    group = VGroup(bar, stack).arrange(RIGHT, buff=0.20, aligned_edge=UP)
    group.to_corner(UL, buff=0.42)
    return group


def make_header_vertical(title: str, subtitle: str = "", accent: str = PALETTE["cyan"]) -> VGroup:
    bar = Rectangle(width=0.08, height=0.54, fill_color=accent, fill_opacity=1.0, stroke_width=0)
    t_main = txt(title, size=25, color=PALETTE["text"], bold=True)
    if subtitle:
        t_sub = txt(subtitle, size=16, color=PALETTE["muted"])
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


def make_steam(base_x: float, base_y: float, count: int = 3, span: float = 1.0, height: float = 0.68, color: str = HEX_HOT_SOFT) -> VGroup:
    wisps = VGroup()
    xs = np.linspace(base_x - span * 0.5, base_x + span * 0.5, count) if count > 1 else [base_x]
    for idx, x0 in enumerate(xs):
        dx = 0.09 if idx % 2 == 0 else -0.09
        pts = [
            np.array([x0, base_y, 0.0]),
            np.array([x0 + dx, base_y + height * 0.34, 0.0]),
            np.array([x0 - dx, base_y + height * 0.68, 0.0]),
            np.array([x0 + dx * 0.4, base_y + height, 0.0]),
        ]
        w = VMobject(stroke_color=color, stroke_width=2.6, stroke_opacity=0.80)
        w.set_points_smoothly(pts)
        wisps.add(w)
    return wisps


def make_beaker(
    center,
    w: float = 1.9,
    h: float = 2.4,
    fill_color: str = HEX_COLD,
    fill_frac: float = 0.66,
    border_color: str = PALETTE["muted"],
    label: str = "",
    temp_label: str = "",
    steam: bool = False,
    frost: bool = False,
    bubbles: int = 0,
) -> VGroup:
    cx, cy = float(center[0]), float(center[1])
    hw, hh = w * 0.5, h * 0.5
    liq_h = max(0.25, (h - 0.16) * fill_frac)
    liq_y = cy - hh + 0.06 + liq_h * 0.5

    liquid = Rectangle(
        width=w - 0.14,
        height=liq_h,
        fill_color=fill_color,
        fill_opacity=0.58,
        stroke_width=0,
    ).move_to([cx, liq_y, 0.0])

    meniscus = Line(
        [cx - hw + 0.08, cy - hh + 0.06 + liq_h, 0.0],
        [cx + hw - 0.08, cy - hh + 0.06 + liq_h, 0.0],
        stroke_color="#F8FAFC",
        stroke_opacity=0.55,
        stroke_width=2.2,
    )

    # Glass U-outline with subtle lip ticks
    glass = VMobject(stroke_color=border_color, stroke_width=3.6)
    glass.set_points_as_corners([
        [cx - hw - 0.10, cy + hh + 0.06, 0.0],
        [cx - hw, cy + hh - 0.02, 0.0],
        [cx - hw, cy - hh, 0.0],
        [cx + hw, cy - hh, 0.0],
        [cx + hw, cy + hh - 0.02, 0.0],
        [cx + hw + 0.10, cy + hh + 0.06, 0.0],
    ])

    ticks = VGroup(*[
        Line(
            [cx - hw + 0.12, cy - hh + frac * h, 0.0],
            [cx - hw + 0.34, cy - hh + frac * h, 0.0],
            stroke_color=PALETTE["muted"],
            stroke_opacity=0.45,
            stroke_width=1.4,
        )
        for frac in (0.28, 0.52, 0.76)
    ])

    parts = VGroup(liquid, meniscus, ticks, glass)

    if bubbles > 0:
        bubs = VGroup()
        # Deterministic scatter inside the liquid body
        for i in range(bubbles):
            fx = ((i * 37) % 100) / 100.0 * 0.74 + 0.13
            fy = ((i * 53 + 19) % 100) / 100.0 * 0.78 + 0.10
            r = 0.032 + (i % 3) * 0.015
            bx = cx - hw + 0.08 + fx * (w - 0.16)
            by = cy - hh + 0.08 + fy * (liq_h - 0.12)
            bubs.add(Circle(radius=r, stroke_color="#E0F2FE", stroke_width=1.4, fill_color="#E0F2FE", fill_opacity=0.28).move_to([bx, by, 0.0]))
        parts.add(bubs)

    if frost:
        crystals = VGroup()
        top_y = cy - hh + 0.06 + liq_h
        for dx in np.linspace(-hw * 0.65, hw * 0.65, 5):
            crystals.add(Dot([cx + dx, top_y, 0.0], radius=0.045, color=HEX_ICE, fill_opacity=0.92))
        parts.add(crystals)

    if steam:
        top_y = cy + hh + 0.10
        parts.add(make_steam(cx, top_y, count=3, span=w * 0.62, height=0.62, color=HEX_HOT_SOFT))

    if temp_label:
        parts.add(txt(temp_label, size=22, color=PALETTE["text"], bold=True, mono=True).move_to([cx, liq_y, 0.0]))

    if label:
        parts.add(txt(label, size=18, color=border_color, bold=True).next_to(glass, DOWN, buff=0.18))

    return parts


def make_convection_loops(center, w: float, h: float, color: str, strong: bool = True) -> VGroup:
    cx, cy = float(center[0]), float(center[1])
    dx = w * 0.25
    dy = h * 0.22
    sw = 3.2 if strong else 1.8
    op = 0.92 if strong else 0.45
    tl = 0.16 if strong else 0.11

    l_up = CurvedArrow(np.array([cx - dx * 0.35, cy - dy, 0.0]), np.array([cx - dx * 0.35, cy + dy, 0.0]), angle=-1.05, color=color, stroke_width=sw, tip_length=tl)
    l_dn = CurvedArrow(np.array([cx - dx * 1.10, cy + dy, 0.0]), np.array([cx - dx * 1.10, cy - dy, 0.0]), angle=-0.85, color=color, stroke_width=sw, tip_length=tl)
    r_up = CurvedArrow(np.array([cx + dx * 0.35, cy - dy, 0.0]), np.array([cx + dx * 0.35, cy + dy, 0.0]), angle=1.05, color=color, stroke_width=sw, tip_length=tl)
    r_dn = CurvedArrow(np.array([cx + dx * 1.10, cy + dy, 0.0]), np.array([cx + dx * 1.10, cy - dy, 0.0]), angle=0.85, color=color, stroke_width=sw, tip_length=tl)
    grp = VGroup(l_up, l_dn, r_up, r_dn)
    grp.set_opacity(op)
    return grp


def make_base_axes(x_len: float, y_len: float, x_range, y_range) -> Axes:
    return Axes(
        x_range=x_range,
        y_range=y_range,
        x_length=x_len,
        y_length=y_len,
        tips=False,
        axis_config={"color": PALETTE["muted"], "stroke_width": 2.2},
    )



def _setup_canvas(fmt: str) -> None:
    from manim import config as _cfg
    if fmt == "short":
        _cfg.frame_width = 8.0
        _cfg.frame_height = 14.222
    else:
        _cfg.frame_width = 14.222
        _cfg.frame_height = 8.0


class _TimedScene(MovingCameraScene):
    def _init_beats(self) -> None:
        data = json.loads(BEATS_PATH.read_text(encoding="utf-8"))
        self.b = {item["id"]: item for item in data["beats"]}
        self.elapsed = 0.0

    def anim(self, *anims, run_time: float, **kwargs) -> None:
        self.play(*anims, run_time=run_time, **kwargs)
        self.elapsed += run_time

    def sync_to(self, target_t: float) -> None:
        dt = float(target_t) - self.elapsed
        if dt > 1.0 / 24.0:
            self.wait(dt)
            self.elapsed += dt

    def _beat_end(self, bid: str) -> float:
        return float(self.b[bid]["end"])

    def _swap_hdr(self, old_hdr, bid: str, accent: str, vertical: bool = False) -> VGroup:
        fn = make_header_vertical if vertical else make_header
        new_hdr = fn(self.b[bid]["title"], self.b[bid]["subtitle"], accent=accent)
        if old_hdr is not None:
            self.anim(FadeOut(old_hdr, shift=UP * 0.14), FadeIn(new_hdr, shift=DOWN * 0.10), run_time=0.35)
        else:
            self.anim(FadeIn(new_hdr, shift=DOWN * 0.10), run_time=0.35)
        return new_hdr


import math
from manim import Indicate, ReplacementTransform, ValueTracker, linear, smooth


def _attach_steam(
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
        dot = Dot([x0, base_y + phase * height, 0.0], radius=radius_base + (i % 3) * 0.014, color=color, fill_opacity=0.0, stroke_width=0)
        state = {"t": 0.0}

        def _upd(mob, dt, _x0=x0, _by=base_y, _h=height, _ph=phase, _sp=speed, _amp=amp, _idx=i, _st=state):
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


def _make_live_beaker(
    center,
    w: float,
    h: float,
    fill_color: str,
    level_vt: ValueTracker,
    border_color: str = PALETTE["muted"],
    label: str = "",
    frost: bool = False,
) -> tuple[VGroup, dict]:
    """Hollow glass beaker tracking level_vt; glass/ticks/meniscus keep fill_opacity=0.0 permanently."""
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
    meniscus.set_fill(opacity=0.0)

    def _upd_liq(mob, _vt=level_vt, _cx=cx, _by=bot_y, _mh=max_h):
        lh = max(0.14, _mh * max(0.08, min(0.95, _vt.get_value())))
        mob.stretch_to_fit_height(lh)
        mob.move_to([_cx, _by + lh * 0.5, 0.0])

    def _upd_men(mob, _vt=level_vt, _cx=cx, _by=bot_y, _mh=max_h):
        lh = max(0.14, _mh * max(0.08, min(0.95, _vt.get_value())))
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
    glass.set_fill(opacity=0.0)

    ticks = VGroup(*[
        Line(
            [cx - hw + 0.12, cy - hh + f * h, 0.0],
            [cx - hw + 0.34, cy - hh + f * h, 0.0],
            stroke_color=PALETTE["muted"],
            stroke_opacity=0.45,
            stroke_width=1.5,
        ).set_fill(opacity=0.0)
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

    refs = {
        "liquid": liquid,
        "meniscus": meniscus,
        "ticks": ticks,
        "glass": glass,
        "frost": crystals,
        "label": lbl_mob,
    }
    return grp, refs


def _beaker_dim_anims(refs: dict, factor: float) -> list:
    """Safely dim or restore beaker leaves without EVER filling the hollow glass VMobject."""
    anims = [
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


def _make_bar_gauge(
    center,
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
    init_frac = max(0.06, min(1.0, (vt.get_value() - min_val) / max(1e-6, max_val - min_val)))
    bar = Rectangle(
        width=w - pad * 2,
        height=max(0.08, inner_h * init_frac),
        fill_color=fill_color,
        fill_opacity=0.92,
        stroke_width=0,
    ).move_to([cx, bot_y + max(0.08, inner_h * init_frac) * 0.5, 0.0])

    def _upd_bar(mob, _vt=vt, _cx=cx, _by=bot_y, _ih=inner_h, _lo=min_val, _hi=max_val):
        frac = max(0.06, min(1.0, (_vt.get_value() - _lo) / max(1e-6, _hi - _lo)))
        bh = max(0.08, _ih * frac)
        mob.stretch_to_fit_height(bh)
        mob.move_to([_cx, _by + bh * 0.5, 0.0])

    bar.add_updater(_upd_bar)
    lbl_top = txt(unit_hi, size=14, color=PALETTE["muted"], mono=True).next_to(bg, UP, buff=0.06)
    lbl_name = txt(title, size=16, color=fill_color, bold=True).next_to(lbl_top, UP, buff=0.08)
    lbl_bot = txt(unit_lo, size=13, color=PALETTE["muted"], mono=True).next_to(bg, DOWN, buff=0.08)
    return VGroup(bg, bar, lbl_top, lbl_name, lbl_bot)


def _make_convection_dots(
    center,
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

            def _upd(mob, dt, _lx=lx, _cy=cy, _a=a, _b=b, _ph=phase, _sp=speed, _sg=sign, _st=state, _side=side):
                _st["t"] += dt
                u = (_ph + _st["t"] * _sp) % 1.0
                base_ang = 0.0 if _side < 0 else math.pi
                theta = base_ang + _sg * math.tau * u
                mob.move_to([_lx + _a * math.cos(theta), _cy + _b * math.sin(theta), 0.0])

            dot.add_updater(_upd)
            layer.add(dot)
    return layer


def _pulse_ring(center, w: float, h: float, color: str, corner_radius: float = 0.20) -> RoundedRectangle:
    return RoundedRectangle(
        width=w,
        height=h,
        corner_radius=corner_radius,
        fill_opacity=0.0,
        stroke_color=color,
        stroke_width=4.2,
        stroke_opacity=0.92,
    ).move_to(center)


def _attach_bubbles(
    center,
    w: float,
    h: float,
    fill_frac: float = 0.72,
    count: int = 12,
    speed: float = 0.24,
    color: str = "#E0F2FE",
    radius_base: float = 0.036,
) -> VGroup:
    """Lightweight continuous rising bubbles clipped inside a beaker liquid body."""
    cx, cy = float(center[0]), float(center[1])
    hw, hh = w * 0.5, h * 0.5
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

        def _upd(mob, dt, _x0=x0, _by=bot_y, _lh=liq_h, _ph=phase, _sp=speed, _amp=amp, _idx=i, _st=state):
            _st["t"] += dt
            u = (_ph + _st["t"] * _sp) % 1.0
            sx = _x0 + _amp * math.sin(u * math.tau + _idx * 1.3)
            sy = _by + u * _lh
            mob.move_to([sx, sy, 0.0])
            fade = min(1.0, u / 0.12) * min(1.0, (1.0 - u) / 0.18) if u > 0.82 or u < 0.12 else 1.0
            mob.set_fill(opacity=0.38 * fade)
            mob.set_stroke(opacity=0.80 * fade)

        dot.add_updater(_upd)
        layer.add(dot)
    return layer


def _make_live_curve_dot(ax: Axes, fn, t_vt: ValueTracker, color: str, radius: float = 0.09) -> Dot:
    dot = Dot(ax.c2p(float(t_vt.get_value()), float(fn(t_vt.get_value()))), radius=radius, color=color, fill_opacity=1.0, stroke_color="#F8FAFC", stroke_width=1.6)
    dot.add_updater(lambda mob, _ax=ax, _fn=fn, _vt=t_vt: mob.move_to(_ax.c2p(float(_vt.get_value()), float(_fn(float(_vt.get_value()))))))
    return dot


def _make_h_bar(x_left: float, y: float, vt: ValueTracker, max_w: float, height: float, color: str) -> Rectangle:
    init_w = max(0.18, max_w * max(0.02, min(1.0, float(vt.get_value()))))
    bar = Rectangle(width=init_w, height=height, fill_color=color, fill_opacity=0.95, stroke_width=0).move_to([x_left + init_w * 0.5, y, 0.0])

    def _upd(mob, _vt=vt, _xl=x_left, _y=y, _mw=max_w):
        bw = max(0.18, _mw * max(0.02, min(1.0, float(_vt.get_value()))))
        mob.stretch_to_fit_width(bw)
        mob.move_to([_xl + bw * 0.5, _y, 0.0])

    bar.add_updater(_upd)
    return bar


def _dim_card_anims(card: RoundedRectangle, factor: float) -> list:
    return [card.animate.set_fill(opacity=0.92 * factor).set_stroke(opacity=1.0 * factor)]


class MpembaLongScene(_TimedScene):
    """High-retention 16:9 Long episode (1920x1080): word-locked micro-beats, live Cairo physics, clean headers."""

    def construct(self) -> None:
        _setup_canvas("long")
        self.camera.background_color = PALETTE["bg"]
        self.camera.frame.set(width=14.222, height=8.0)
        self.camera.frame.move_to(ORIGIN)
        self._init_beats()
        self.total_dur = float(self.b["b13"]["end"])
        self.add(make_bg_field())

        self.hdr = None
        self.stage = VGroup()
        self._vts: list[ValueTracker] = []

        self._b01_paradox()
        self._b02_promise()
        self._b03_kitchen_myth()
        self._b04_skepticism()
        self._b05_evaporation()
        self._b06_convection()
        self._b07_dissolved_gases()
        self._b08_supercooling()
        self._b09_history()
        self._b10_modern_studies()
        self._b11_interplay()
        self._b12_answer_hook()
        self._b13_takeaway()

    def _at(self, target_t: float) -> None:
        dt = float(target_t) - self.elapsed
        if dt > 1.0 / 24.0:
            self.wait(dt)
            self.elapsed += dt

    def _punch_zoom(self, factor: float = 0.965, run_time: float = 0.18) -> None:
        self.anim(self.camera.frame.animate.set(width=14.222 * factor, height=8.0 * factor).move_to(ORIGIN), run_time=run_time)
        self.anim(self.camera.frame.animate.set(width=14.222, height=8.0).move_to(ORIGIN), run_time=run_time)

    def _reg_vt(self, value: float) -> ValueTracker:
        vt = ValueTracker(value)
        self.add(vt)
        self._vts.append(vt)
        return vt

    def _stop_updaters(self) -> None:
        for m in self.stage.get_family():
            m.clear_updaters()

    def _swap_long_header(self, bid: str, accent: str) -> None:
        new_hdr = make_header(self.b[bid]["title"], self.b[bid]["subtitle"], accent=accent)
        anims = [FadeIn(new_hdr, shift=DOWN * 0.12)]
        if self.hdr is not None:
            anims.append(FadeOut(self.hdr, shift=UP * 0.12))
        self.anim(*anims, run_time=0.28)
        self.hdr = new_hdr

    def _wipe_out_stage(self, shift=LEFT * 0.55, run_time: float = 0.30, wipe_hdr: bool = True) -> None:
        self._stop_updaters()
        anims = []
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
        self.camera.frame.set(width=14.222, height=8.0).move_to(ORIGIN)

    def _b01_paradox(self) -> None:
        self.hdr = make_header(self.b["b01"]["title"], self.b["b01"]["subtitle"], accent=HEX_HOT)
        hot_vt = self._reg_vt(0.72)
        cold_vt = self._reg_vt(0.72)
        hot_bk, hot_refs = _make_live_beaker([-2.95, 0.05, 0], 2.20, 2.65, HEX_HOT, hot_vt, border_color=HEX_HOT_SOFT, label="HOT  90\u00b0C")
        hot_steam = _attach_steam(-2.95, 1.46, 1.35, height=0.52, count=8, speed=0.95, color=HEX_HOT_SOFT)
        cold_bk, cold_refs = _make_live_beaker([2.95, 0.05, 0], 2.20, 2.65, HEX_COLD, cold_vt, border_color=HEX_COLD, label="COLD  10\u00b0C", frost=True)

        chamber = RoundedRectangle(width=10.6, height=4.15, corner_radius=0.22, fill_opacity=0.0, stroke_color=PALETTE["cyan"], stroke_width=2.0, stroke_opacity=0.45).move_to([0.0, 0.0, 0.0])
        freezer_pill = make_pill("FREEZER  -18\u00b0C", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=17, height=0.44).move_to([0.0, -1.78, 0.0])
        vs = make_pill("VS", PALETTE["border"], PALETTE["surface_1"], PALETTE["text"], size=22, height=0.52).move_to([0.0, 0.36, 0.0])

        finish = DashedLine([-4.90, 2.04, 0], [4.90, 2.04, 0], color=HEX_ICE, stroke_width=2.2, dash_length=0.14)
        fin_lbl = txt("0\u00b0C FREEZE LINE", size=14, color=HEX_ICE, mono=True).move_to([0.0, 2.30, 0.0])
        h_bar_bg = RoundedRectangle(width=0.34, height=2.55, corner_radius=0.08, fill_color=PALETTE["surface_0"], stroke_color=HEX_HOT_SOFT, stroke_width=2.0).move_to([-4.68, 0.05, 0.0])
        h_bar_fill = Rectangle(width=0.24, height=2.20, fill_color=HEX_HOT, fill_opacity=0.95, stroke_width=0).move_to([-4.68, 0.05 - 1.22 + 1.10, 0.0])
        c_bar_bg = RoundedRectangle(width=0.34, height=2.55, corner_radius=0.08, fill_color=PALETTE["surface_0"], stroke_color=HEX_COLD, stroke_width=2.0).move_to([4.68, 0.05, 0.0])
        c_bar_fill = Rectangle(width=0.24, height=0.44, fill_color=HEX_COLD, fill_opacity=0.95, stroke_width=0).move_to([4.68, 0.05 - 1.22 + 0.22, 0.0])

        gap_pill = make_pill("\u0394 = 80\u00b0C MORE TO COOL", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=15, height=0.40).move_to([0.0, -0.58, 0.0])
        st_broken = make_pill("BROKEN PHYSICS?", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=18, height=0.46).move_to([0.0, -2.42, 0.0])
        st_cond = make_pill("UNDER SPECIFIC LAB CONDITIONS", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=17, height=0.46).move_to([0.0, -2.42, 0.0])
        st_yes = make_pill("\u2713 IT CAN ACTUALLY HAPPEN", HEX_OK, PALETTE["surface_1"], HEX_OK, size=18, height=0.46).move_to([0.0, -2.42, 0.0])
        win_ring = _pulse_ring([-2.95, 0.05, 0], 2.75, 3.30, HEX_OK, corner_radius=0.24)

        self.anim(FadeIn(self.hdr, shift=DOWN * 0.12), FadeIn(hot_bk, shift=RIGHT * 0.45), FadeIn(hot_steam), run_time=0.48)
        self._at(1.44)
        self.anim(Create(chamber), FadeIn(freezer_pill, shift=UP * 0.14), run_time=0.44)
        self._at(2.54)
        self.anim(FadeIn(cold_bk, shift=LEFT * 0.45), FadeIn(vs, scale=0.7), run_time=0.44)
        self._at(3.40)
        self.anim(*_beaker_dim_anims(hot_refs, 0.40), Indicate(cold_bk[0], scale_factor=1.04, color=HEX_COLD), run_time=0.42)
        self._at(4.60)
        self.anim(*_beaker_dim_anims(hot_refs, 1.0), Create(finish), FadeIn(fin_lbl), FadeIn(h_bar_bg), FadeIn(h_bar_fill, shift=UP * 0.2), FadeIn(c_bar_bg), FadeIn(c_bar_fill, shift=UP * 0.1), FadeIn(gap_pill, scale=0.88), run_time=0.52)
        self._at(6.16)
        self.anim(FadeIn(st_broken, scale=0.88), run_time=0.38)
        self.anim(Indicate(vs, scale_factor=1.10, color=PALETTE["amber"]), run_time=0.36)
        self._at(7.00)
        self._punch_zoom(0.96, run_time=0.18)
        self._at(8.58)
        self.anim(ReplacementTransform(st_broken, st_cond), run_time=0.44)
        self.anim(Indicate(freezer_pill, scale_factor=1.07, color=PALETTE["cyan"]), run_time=0.38)
        self._at(11.04)
        self.anim(ReplacementTransform(st_cond, st_yes), FadeIn(win_ring, scale=0.88), run_time=0.44)
        self.anim(Indicate(win_ring, scale_factor=1.04, color=HEX_OK), run_time=0.36)
        self._punch_zoom(0.965, run_time=0.18)

        self.stage = VGroup(hot_bk, hot_steam, cold_bk, chamber, freezer_pill, vs, finish, fin_lbl, h_bar_bg, h_bar_fill, c_bar_bg, c_bar_fill, gap_pill, st_yes, win_ring)
        self._at(12.66)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b02_promise(self) -> None:
        self._swap_long_header("b02", PALETTE["cyan"])
        # Note: hero_art.png full-bleed flash covers 13.00..15.05 in composite_plan_v2.json
        l_card = make_card(4.25, 2.45, border_color=PALETTE["amber"]).move_to([-4.05, 0.55, 0])
        l_grp = VGroup(
            txt("~350 BCE", size=34, color=PALETTE["amber"], bold=True, mono=True),
            txt("Aristotle's observation", size=19, color=PALETTE["text"]),
            txt("2,000+ years of debate", size=15, color=PALETTE["muted"]),
        ).arrange(DOWN, buff=0.20).move_to(l_card.get_center())

        r_card = make_card(4.25, 2.45, border_color=PALETTE["cyan"]).move_to([4.05, 0.55, 0])
        r_grp = VGroup(
            txt("MODERN LABS", size=28, color=PALETTE["cyan"], bold=True, mono=True),
            txt("Mixed experimental results", size=19, color=PALETTE["text"]),
            txt("Controlled tests vs analogs", size=15, color=PALETTE["muted"]),
        ).arrange(DOWN, buff=0.20).move_to(r_card.get_center())

        tl = Line([-1.85, 0.55, 0], [1.85, 0.55, 0], stroke_color=PALETTE["muted"], stroke_width=3.0)
        tl_dots = VGroup(*[Dot([x, 0.55, 0], radius=0.075, color=PALETTE["amber"], fill_opacity=0.9) for x in (-1.45, -0.50, 0.50, 1.45)])
        tl_lbl = txt("2,000+ YEARS", size=14, color=PALETTE["amber"], bold=True, mono=True).move_to([0.0, 1.05, 0.0])
        q_ring = Circle(radius=0.52, fill_color=PALETTE["surface_1"], fill_opacity=0.96, stroke_color=PALETTE["amber"], stroke_width=3.4).move_to([0.0, 0.55, 0.0])
        q_txt = txt("?", size=40, color=PALETTE["amber"], bold=True).move_to([0.0, 0.55, 0.0])
        q_badge = VGroup(q_ring, q_txt)

        m_specs = [
            (-4.65, "1. EVAPORATION", HEX_HOT),
            (-1.55, "2. CONVECTION", PALETTE["cyan"]),
            (1.55, "3. GASES", HEX_SLATE),
            (4.65, "4. SUPERCOOLING", HEX_ICE),
        ]
        m_pills = VGroup(*[
            make_pill(name, col, PALETTE["surface_1"], col, size=15, height=0.54).move_to([x, -1.45, 0.0])
            for x, name, col in m_specs
        ])
        m_hdr = txt("4 MECHANISMS WE'LL TEST", size=14, color=PALETTE["muted"], mono=True).move_to([0.0, -0.92, 0.0])
        verdict_pill = make_pill("DOES HOT REALLY BEAT COLD?", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=18, height=0.46).move_to([0.0, -2.32, 0.0])

        self.anim(FadeIn(l_card, shift=RIGHT * 0.25), FadeIn(l_grp, shift=UP * 0.12), run_time=0.45)
        self._at(15.26)
        self.anim(Create(tl), FadeIn(tl_dots), FadeIn(tl_lbl, shift=DOWN * 0.10), run_time=0.60)
        self._at(17.68)
        self.anim(FadeIn(m_hdr), run_time=0.22)
        self.anim(FadeIn(m_pills[0], shift=UP * 0.18), run_time=0.30)
        self._at(18.55)
        self.anim(FadeIn(m_pills[1], shift=UP * 0.18), run_time=0.30)
        self._at(19.25)
        self.anim(FadeIn(m_pills[2], shift=UP * 0.18), run_time=0.30)
        self._at(19.95)
        self.anim(FadeIn(m_pills[3], shift=UP * 0.18), run_time=0.30)
        self._at(21.70)
        self.anim(FadeIn(r_card, shift=LEFT * 0.25), FadeIn(r_grp, shift=UP * 0.12), run_time=0.48)
        self._at(24.02)
        self.anim(GrowFromCenter(q_badge), FadeIn(verdict_pill, scale=0.88), run_time=0.44)
        self.anim(Indicate(verdict_pill, scale_factor=1.06, color=PALETTE["amber"]), run_time=0.38)
        self._punch_zoom(0.965, run_time=0.18)

        self.stage = VGroup(l_card, l_grp, r_card, r_grp, tl, tl_dots, tl_lbl, q_badge, m_hdr, m_pills, verdict_pill)
        self._at(27.06)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b03_kitchen_myth(self) -> None:
        self._swap_long_header("b03", PALETTE["amber"])
        pot_lv = self._reg_vt(0.74)
        pot_bk, _ = _make_live_beaker([-3.95, 0.25, 0], 2.25, 2.05, HEX_HOT, pot_lv, border_color=HEX_HOT_SOFT, label="HOT SOUP / WATER")
        pot_steam = _attach_steam(-3.95, 1.35, 1.30, height=0.50, count=8, speed=0.95, color=HEX_HOT_SOFT)
        lore_pill = make_pill("GENERATIONS-OLD KITCHEN TRICK", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=16, height=0.44).move_to([0.0, 2.05, 0.0])

        arrow = Arrow(np.array([-2.30, 0.25, 0.0]), np.array([-0.15, 0.25, 0.0]), buff=0.0, color=PALETTE["amber"], stroke_width=4.0, max_tip_length_to_length_ratio=0.16)
        pour_lbl = txt("POUR HOT", size=14, color=HEX_HOT_SOFT, bold=True).next_to(arrow, UP, buff=0.12)

        tray_bg = make_card(4.65, 2.35, border_color=HEX_COLD).move_to([2.55, 0.25, 0])
        cells = VGroup(*[
            Rectangle(width=0.86, height=0.76, fill_color=PALETTE["surface_1"], fill_opacity=0.80, stroke_color=HEX_ICE, stroke_width=2.0)
            for _ in range(8)
        ]).arrange_in_grid(rows=2, cols=4, buff=0.16).move_to(tray_bg.get_center())
        hot_row_lbl = txt("HOT TRAY", size=12, color=HEX_HOT_SOFT, bold=True).next_to(cells[0], LEFT, buff=0.28)
        cold_row_lbl = txt("COLD REF", size=12, color=HEX_COLD, bold=True).next_to(cells[4], LEFT, buff=0.28)
        tray_lbl = txt("HOME FREEZER TRAY", size=16, color=HEX_COLD, bold=True).next_to(tray_bg, DOWN, buff=0.18)
        hot_first_tag = make_pill("TURNS SOLID FIRST?", HEX_ICE, PALETTE["surface_1"], HEX_ICE, size=15, height=0.38).move_to([2.55, 1.80, 0.0])

        shortcut_pill = make_pill("EASY ICE-CUBE SHORTCUT?", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=18, height=0.46).move_to([0.0, -2.05, 0.0])
        viral_pill = make_pill("WHY IT KEEPS GOING VIRAL", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=19, height=0.48).move_to([0.0, -2.05, 0.0])
        ripple = _pulse_ring([0.0, -2.05, 0.0], 5.6, 0.62, PALETTE["amber"], corner_radius=0.22)

        self.anim(FadeIn(lore_pill, shift=DOWN * 0.14), FadeIn(pot_bk, shift=RIGHT * 0.35), FadeIn(pot_steam), run_time=0.50)
        self._at(29.40)
        self.anim(GrowArrow(arrow), FadeIn(pour_lbl, shift=UP * 0.08), run_time=0.46)
        self._at(31.58)
        self.anim(FadeIn(tray_bg, shift=LEFT * 0.3), FadeIn(cells), FadeIn(tray_lbl), FadeIn(hot_row_lbl), FadeIn(cold_row_lbl), run_time=0.52)
        self.anim(*[cells[i].animate.set_fill(color=HEX_HOT, opacity=0.68) for i in range(4)], *[cells[i].animate.set_fill(color=HEX_COLD, opacity=0.48) for i in range(4, 8)], run_time=0.60)
        self._at(34.88)
        # Top row snaps to solid ice first
        self.anim(*[cells[i].animate.set_fill(color=HEX_ICE, opacity=0.92).set_stroke(color="#F8FAFC", width=2.4) for i in range(4)], run_time=0.72)
        self._at(37.20)
        self.anim(FadeIn(hot_first_tag, shift=DOWN * 0.10), run_time=0.34)
        self.anim(Indicate(hot_first_tag, scale_factor=1.07, color=HEX_ICE), run_time=0.34)
        self._at(38.42)
        self.anim(FadeIn(shortcut_pill, shift=UP * 0.16), run_time=0.42)
        self._at(42.04)
        self.anim(ReplacementTransform(shortcut_pill, viral_pill), FadeIn(ripple, scale=0.88), run_time=0.44)
        self.anim(ripple.animate.scale(1.14).set_stroke(opacity=0.0), run_time=0.55)
        self._punch_zoom(0.96, run_time=0.18)

        self.stage = VGroup(pot_bk, pot_steam, lore_pill, arrow, pour_lbl, tray_bg, cells, hot_row_lbl, cold_row_lbl, tray_lbl, hot_first_tag, viral_pill, ripple)
        self._at(44.70)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b04_skepticism(self) -> None:
        self._swap_long_header("b04", PALETTE["red"])
        hold_pill = make_pill("WAIT A SECOND...", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=26, height=0.60).move_to([0.0, 0.25, 0.0])

        ax = make_base_axes(7.6, 3.85, [0, 10, 2], [0, 100, 20]).move_to([-1.65, -0.10, 0])
        x_lbl = txt("Time", size=16, color=PALETTE["muted"]).next_to(ax.x_axis, DOWN, buff=0.15)
        y_lbl = txt("Temp (\u00b0C)", size=15, color=PALETTE["muted"]).next_to(ax.y_axis, LEFT, buff=0.12)

        def hot_fn(t: float) -> float:
            return 90.0 * float(np.exp(-0.22 * t))

        def cold_fn(t: float) -> float:
            return 25.0 * float(np.exp(-0.22 * t))

        t_cross = float(-np.log(25.0 / 90.0) / 0.22)
        cold_curve = ax.plot(cold_fn, x_range=[0.0, 9.8], color=HEX_COLD, stroke_width=3.6)
        hot_seg1 = ax.plot(hot_fn, x_range=[0.0, t_cross], color=HEX_HOT, stroke_width=4.0)
        hot_seg2 = ax.plot(hot_fn, x_range=[t_cross, 9.8], color=HEX_HOT, stroke_width=4.0)
        h_vt = self._reg_vt(0.0)
        h_dot = _make_live_curve_dot(ax, hot_fn, h_vt, HEX_HOT_SOFT, radius=0.095)

        t0_line = DashedLine(ax.c2p(0, 25), ax.c2p(t_cross, 25), color=HEX_COLD, stroke_width=2.2, stroke_opacity=0.80)
        cross_co = make_callout("MUST HIT 25\u00b0C FIRST", ax.c2p(t_cross, 25), UR, color=HEX_HOT_SOFT, tick_len=0.45, size=14)
        extra_bar = Line(ax.c2p(0, 21), ax.c2p(t_cross, 21), stroke_color=PALETTE["amber"], stroke_width=4.5)
        not_less = make_pill("LONGER — NOT SHORTER", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=16, height=0.44).move_to([-1.65, -2.42, 0.0])

        sloppy_hdr = txt("SLOPPY TESTING?", size=18, color=PALETTE["red"], bold=True).move_to([4.55, 1.58, 0.0])
        flags = VGroup(
            make_pill("1. UNEVEN SHELF", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=15, height=0.46),
            make_pill("2. LEAKY LID", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=15, height=0.46),
            make_pill("3. SENSOR DRIFT", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=15, height=0.46),
        ).arrange(DOWN, buff=0.34).move_to([4.55, -0.05, 0.0])

        self.anim(FadeIn(hold_pill, scale=0.82), run_time=0.36)
        self._at(46.08)
        self.anim(FadeOut(hold_pill, scale=1.08), Create(ax), FadeIn(x_lbl), FadeIn(y_lbl), FadeIn(h_dot), run_time=0.52)
        self._at(47.60)
        self.anim(Create(cold_curve), run_time=0.72)
        self._at(49.40)
        self.anim(Create(t0_line), Create(hot_seg1), h_vt.animate.set_value(t_cross), run_time=1.35, rate_func=smooth)
        self._at(51.40)
        self.anim(FadeIn(cross_co), Create(extra_bar), run_time=0.45)
        self.anim(Indicate(cross_co, scale_factor=1.06, color=HEX_HOT_SOFT), run_time=0.36)
        self._at(53.10)
        self.anim(Create(hot_seg2), h_vt.animate.set_value(9.8), run_time=0.95, rate_func=smooth)
        self._at(55.68)
        self.anim(FadeIn(not_less, scale=0.88), run_time=0.36)
        self._punch_zoom(0.96, run_time=0.18)
        self._at(57.20)
        self.anim(cold_curve.animate.set_stroke(opacity=0.42), hot_seg1.animate.set_stroke(opacity=0.50), hot_seg2.animate.set_stroke(opacity=0.50), FadeIn(sloppy_hdr, shift=DOWN * 0.14), run_time=0.44)
        self._at(62.46)
        self.anim(FadeIn(flags[0], shift=LEFT * 0.30), run_time=0.36)
        self._at(64.64)
        self.anim(FadeIn(flags[1], shift=LEFT * 0.30), run_time=0.36)
        self._at(65.62)
        self.anim(FadeIn(flags[2], shift=LEFT * 0.30), run_time=0.34)
        self.anim(Indicate(flags[2], scale_factor=1.07, color=PALETTE["red"]), run_time=0.34)

        self.stage = VGroup(ax, x_lbl, y_lbl, cold_curve, hot_seg1, hot_seg2, h_dot, t0_line, cross_co, extra_bar, not_less, sloppy_hdr, flags)
        self._at(67.12)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b05_evaporation(self) -> None:
        self._swap_long_header("b05", HEX_HOT)
        hot_lv = self._reg_vt(0.78)
        mass_vt = self._reg_vt(100.0)
        temp_vt = self._reg_vt(90.0)

        hot_bk, hot_refs = _make_live_beaker([-4.45, -0.05, 0], 2.20, 2.65, HEX_HOT, hot_lv, border_color=HEX_HOT_SOFT, label="OPEN HOT BEAKER")
        hot_steam = _attach_steam(-4.45, 1.35, 1.35, height=0.50, count=9, speed=1.05, color=HEX_HOT_SOFT)
        lid_line = DashedLine([-5.55, 1.34, 0], [-3.35, 1.34, 0], color=PALETTE["amber"], stroke_width=2.4, dash_length=0.14)
        lid_tag = make_pill("OPEN CONTAINER", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=13, height=0.34).move_to([-4.45, 2.02, 0.0])

        cold_lv = self._reg_vt(0.78)
        cold_bk, _ = _make_live_beaker([0.15, -0.05, 0], 2.10, 2.50, HEX_COLD, cold_lv, border_color=HEX_COLD, label="COLD BEAKER", frost=True)
        cold_steam = _attach_steam(0.15, 1.25, 1.0, height=0.36, count=3, speed=0.40, color=HEX_ICE, radius_base=0.04)
        rate_fast = make_pill("STEAM: FAST", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=14, height=0.34).move_to([-4.45, -2.05, 0.0])
        rate_slow = make_pill("STEAM: SLOW", HEX_COLD, PALETTE["surface_1"], HEX_COLD, size=14, height=0.34).move_to([0.15, -2.05, 0.0])

        mass_gauge = _make_bar_gauge([-2.15, -0.05, 0], 0.62, 2.10, mass_vt, 60.0, 100.0, HEX_HOT, "MASS", "60%", "100%")
        temp_gauge = _make_bar_gauge([-0.95, -0.05, 0], 0.62, 2.10, temp_vt, 0.0, 90.0, PALETTE["amber"], "TEMP", "0\u00b0C", "90\u00b0C")
        ghost_line = DashedLine([-5.45, 0.72, 0], [-3.45, 0.72, 0], color=HEX_ICE, stroke_width=2.0, dash_length=0.10)
        less_lbl = txt("LESS WATER", size=13, color=HEX_ICE, bold=True).move_to([-4.45, 1.04, 0.0])
        heat_arrs = VGroup(*[
            Arrow([-4.85 + i * 0.40, 0.25, 0], [-4.85 + i * 0.40, 1.65, 0], buff=0, color=PALETTE["amber"], stroke_width=3.2, max_tip_length_to_length_ratio=0.22)
            for i in range(3)
        ])

        ax = make_base_axes(5.40, 3.35, [0, 10, 2], [0, 100, 25]).move_to([3.25, -0.15, 0])
        ax_lbl = txt("REMAINING MASS / TEMP DROP", size=12, color=PALETTE["muted"], mono=True).next_to(ax, UP, buff=0.18).align_to(ax, LEFT)
        h_curve = ax.plot(lambda t: 92.0 - 4.4 * t, x_range=[0.0, 9.6], color=HEX_HOT, stroke_width=4.0)
        c_curve = ax.plot(lambda t: 92.0 - 0.7 * t, x_range=[0.0, 9.6], color=HEX_COLD, stroke_width=3.4)
        c_co = make_callout("COLD (SLOW)", ax.c2p(7.9, 92.0 - 0.7 * 7.9), DOWN, color=HEX_COLD, tick_len=0.22, size=13)
        h_co = make_callout("HOT (FAST)", ax.c2p(7.0, 92.0 - 4.4 * 7.0), DOWN, color=HEX_HOT_SOFT, tick_len=0.22, size=13)

        p_mass = make_pill("\u2460 MASS DROPS (-16%)", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=15, height=0.42).move_to([-2.35, -2.32, 0.0])
        p_heat = make_pill("\u2461 LATENT HEAT OUT", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=15, height=0.42).move_to([2.35, -2.32, 0.0])

        self.anim(FadeIn(hot_bk, shift=RIGHT * 0.3), FadeIn(hot_steam), run_time=0.48)
        self._at(69.76)
        self.anim(Create(lid_line), FadeIn(lid_tag, shift=DOWN * 0.14), run_time=0.42)
        self._at(71.28)
        self.anim(FadeIn(cold_bk, shift=LEFT * 0.35), FadeIn(cold_steam), FadeIn(rate_fast, scale=0.88), FadeIn(rate_slow, scale=0.88), run_time=0.52)
        self._at(72.92)
        self.anim(Indicate(rate_fast, scale_factor=1.08, color=HEX_HOT), run_time=0.36)
        self._at(74.82)
        for m in cold_steam.get_family():
            m.clear_updaters()
        self.anim(FadeOut(cold_bk, shift=RIGHT * 0.35), FadeOut(cold_steam), FadeOut(rate_fast), FadeOut(rate_slow), FadeIn(mass_gauge, shift=LEFT * 0.2), FadeIn(temp_gauge, shift=LEFT * 0.2), Create(ax), FadeIn(ax_lbl), run_time=0.52)
        self._at(76.48)
        self.anim(FadeIn(p_mass, shift=UP * 0.14), hot_lv.animate.set_value(0.56), mass_vt.animate.set_value(84.0), run_time=0.92)
        self._at(77.98)
        self.anim(Create(ghost_line), FadeIn(less_lbl, shift=UP * 0.08), Indicate(p_mass, scale_factor=1.06, color=HEX_HOT_SOFT), run_time=0.42)
        self._at(79.52)
        self.anim(FadeIn(p_heat, shift=UP * 0.14), FadeIn(heat_arrs, shift=UP * 0.30), run_time=0.44)
        self.anim(FadeOut(heat_arrs, shift=UP * 0.30), run_time=0.42)
        self._at(81.74)
        self.anim(Create(h_curve), temp_vt.animate.set_value(36.0), hot_lv.animate.set_value(0.48), mass_vt.animate.set_value(78.0), run_time=1.45)
        self._at(83.78)
        self.anim(Create(c_curve), FadeIn(c_co), FadeIn(h_co), run_time=0.70)
        self._punch_zoom(0.965, run_time=0.18)

        self.stage = VGroup(hot_bk, hot_steam, lid_line, lid_tag, mass_gauge, temp_gauge, ghost_line, less_lbl, ax, ax_lbl, h_curve, c_curve, c_co, h_co, p_mass, p_heat)
        self._at(86.22)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b06_convection(self) -> None:
        self._swap_long_header("b06", PALETTE["cyan"])
        # Flush inner coordinates for hot_bk: cx=-3.25, cy=-0.05, w=3.25, h=2.95, lv=0.84
        # bot_y=-1.465, max_h=2.79, liq_h=2.3436, top_y=0.8786, inner_x=-3.25 +- 1.555
        hot_lv = self._reg_vt(0.84)
        hot_bk, hot_refs = _make_live_beaker([-3.25, -0.05, 0], 3.25, 2.95, HEX_HOT, hot_lv, border_color=HEX_HOT_SOFT)
        hot_core = RoundedRectangle(width=1.20, height=1.70, corner_radius=0.32, fill_color="#FEF08A", fill_opacity=0.26, stroke_width=0).move_to([-3.25, -0.29, 0.0])
        cool_rim_l = Rectangle(width=0.22, height=2.344, fill_color=HEX_COLD, fill_opacity=0.0, stroke_width=0).move_to([-4.695, -0.293, 0.0])
        cool_rim_r = Rectangle(width=0.22, height=2.344, fill_color=HEX_COLD, fill_opacity=0.0, stroke_width=0).move_to([-1.805, -0.293, 0.0])
        cool_top = Rectangle(width=3.11, height=0.20, fill_color=HEX_COLD, fill_opacity=0.0, stroke_width=0).move_to([-3.25, 0.779, 0.0])

        surf_lbl = make_pill("COOL SURFACE", HEX_COLD, PALETTE["surface_1"], HEX_ICE, size=13, height=0.32).move_to([-3.25, 1.85, 0.0])
        even_pill = make_pill("HEAT FLATTENED OUT", HEX_OK, PALETTE["surface_1"], HEX_OK, size=13, height=0.32).move_to([-3.25, 1.85, 0.0])
        wall_l = txt("WALL", size=12, color=HEX_ICE, bold=True).move_to([-5.32, -0.05, 0.0])
        wall_r = txt("WALL", size=12, color=HEX_ICE, bold=True).move_to([-1.18, -0.05, 0.0])
        dt_badge = make_pill("HIGH \u0394T DRIVE", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=15, height=0.38).move_to([-3.25, -0.25, 0.0])

        hot_loops = make_convection_loops([-3.25, -0.29, 0], 2.75, 2.05, "#FEF08A", strong=True)
        hot_dots = _make_convection_dots([-3.25, -0.29, 0], 2.75, 2.05, "#FEF08A", speed=0.68, dots_per_loop=6, radius=0.068, opacity=0.95)
        hot_tag = make_pill("HOT: FAST CURRENTS", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=15, height=0.38).move_to([-3.25, -2.02, 0.0])

        sweep_arrs = VGroup(
            Arrow([-3.75, -0.25, 0], [-4.72, -0.25, 0], buff=0, color="#FEF08A", stroke_width=3.2, max_tip_length_to_length_ratio=0.22),
            Arrow([-2.75, -0.25, 0], [-1.78, -0.25, 0], buff=0, color="#FEF08A", stroke_width=3.2, max_tip_length_to_length_ratio=0.22),
            Arrow([-4.90, -0.25, 0], [-5.58, -0.25, 0], buff=0, color=HEX_ICE, stroke_width=3.0, max_tip_length_to_length_ratio=0.28),
            Arrow([-1.60, -0.25, 0], [-0.92, -0.25, 0], buff=0, color=HEX_ICE, stroke_width=3.0, max_tip_length_to_length_ratio=0.28),
        )

        cold_lv = self._reg_vt(0.84)
        cold_bk, _ = _make_live_beaker([3.25, -0.05, 0], 3.25, 2.95, HEX_COLD, cold_lv, border_color=HEX_COLD)
        cold_loops = make_convection_loops([3.25, -0.29, 0], 2.75, 2.05, "#E0F2FE", strong=False)
        cold_dots = _make_convection_dots([3.25, -0.29, 0], 2.75, 2.05, "#E0F2FE", speed=0.17, dots_per_loop=4, radius=0.056, opacity=0.72)
        cold_tag = make_pill("COLD: SLUGGISH (0.25\u00d7)", HEX_COLD, PALETTE["surface_1"], HEX_COLD, size=15, height=0.38).move_to([3.25, -2.02, 0.0])

        hotspots = VGroup(
            Dot([-3.65, 0.12, 0], radius=0.25, color="#FDE047", fill_opacity=0.76, stroke_width=0),
            Dot([-2.78, -0.60, 0], radius=0.21, color="#FB923C", fill_opacity=0.76, stroke_width=0),
            Dot([-3.18, 0.34, 0], radius=0.19, color="#FEF08A", fill_opacity=0.76, stroke_width=0),
        )
        still_pill = make_pill("STILL WARM \u2192 FASTER HEAT LOSS", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=16, height=0.40).move_to([0.0, -2.50, 0.0])

        self.anim(FadeIn(hot_bk, shift=RIGHT * 0.28), run_time=0.46)
        self._at(88.64)
        self.anim(cool_top.animate.set_fill(opacity=0.62), cool_rim_l.animate.set_fill(opacity=0.52), cool_rim_r.animate.set_fill(opacity=0.52), run_time=0.48)
        self._at(89.82)
        self.anim(FadeIn(surf_lbl, shift=DOWN * 0.12), run_time=0.32)
        self._at(90.52)
        self.anim(FadeIn(wall_l, shift=RIGHT * 0.12), FadeIn(wall_r, shift=LEFT * 0.12), run_time=0.32)
        self._at(91.62)
        self.anim(FadeIn(hot_core, scale=0.8), FadeIn(dt_badge, scale=0.84), run_time=0.42)
        self.anim(Indicate(dt_badge, scale_factor=1.08, color=PALETTE["amber"]), run_time=0.35)
        self._at(93.48)
        self.anim(FadeOut(dt_badge), Create(hot_loops), FadeIn(hot_dots), FadeIn(hot_tag, shift=UP * 0.12), run_time=0.64)
        self._at(96.72)
        self.anim(FadeIn(sweep_arrs, shift=RIGHT * 0.06), run_time=0.42)
        self.anim(FadeOut(sweep_arrs), run_time=0.40)
        self._at(99.62)
        self.anim(*_beaker_dim_anims(hot_refs, 0.42), FadeIn(cold_bk, shift=LEFT * 0.30), Create(cold_loops), FadeIn(cold_dots), run_time=0.60)
        self._at(100.66)
        self.anim(FadeIn(cold_tag, shift=UP * 0.12), run_time=0.34)
        self.anim(Indicate(cold_tag, scale_factor=1.06, color=HEX_COLD), run_time=0.35)
        self._at(102.42)
        self.anim(*_beaker_dim_anims(hot_refs, 1.0), FadeIn(hotspots, scale=0.7), run_time=0.42)
        self.anim(hotspots.animate.scale(2.0).set_fill(opacity=0.06), ReplacementTransform(surf_lbl, even_pill), run_time=0.95)
        self._at(105.16)
        self.anim(FadeIn(still_pill, shift=UP * 0.12), run_time=0.38)
        self._punch_zoom(0.965, run_time=0.18)

        self.stage = VGroup(hot_bk, hot_core, cool_rim_l, cool_rim_r, cool_top, even_pill, wall_l, wall_r, hot_loops, hot_dots, hot_tag, cold_bk, cold_loops, cold_dots, cold_tag, hotspots, still_pill)
        self._at(106.52)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b07_dissolved_gases(self) -> None:
        self._swap_long_header("b07", HEX_SLATE)
        pre_lv = self._reg_vt(0.74)
        tap_lv = self._reg_vt(0.74)
        pre_bk, pre_refs = _make_live_beaker([-3.65, -0.05, 0], 2.65, 2.75, HEX_HOT, pre_lv, border_color=HEX_HOT_SOFT, label="PRE-HEATED")
        pre_bubs = _attach_bubbles([-3.65, -0.05, 0], 2.65, 2.75, fill_frac=0.74, count=4, speed=0.22, color="#FEF08A", radius_base=0.040)
        tap_bk, tap_refs = _make_live_beaker([3.65, -0.05, 0], 2.65, 2.75, HEX_COLD, tap_lv, border_color=HEX_COLD, label="COLD TAP")
        tap_bubs = _attach_bubbles([3.65, -0.05, 0], 2.65, 2.75, fill_frac=0.74, count=22, speed=0.26, color="#E0F2FE", radius_base=0.036)

        pre_tag = make_pill("LOW TRAPPED AIR", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=14, height=0.36).move_to([-3.65, -2.06, 0.0])
        tap_tag = make_pill("HIGH TRAPPED AIR", HEX_COLD, PALETTE["surface_1"], HEX_COLD, size=14, height=0.36).move_to([3.65, -2.06, 0.0])

        bubble_hdr = txt("BUBBLE FORMATION SHIFTS:", size=14, color=PALETTE["muted"], bold=True, mono=True).move_to([0.0, 1.38, 0.0])
        ice_card = make_pill("1. ICE NUCLEATION", HEX_ICE, PALETTE["surface_1"], HEX_ICE, size=15, height=0.46).move_to([0.0, 0.56, 0.0])
        conv_card = make_pill("2. SLIGHT CONVECTION", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=15, height=0.46).move_to([0.0, -0.28, 0.0])
        disagree = make_pill("EXPERIMENTS DISAGREE", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=17, height=0.48).move_to([0.0, -1.25, 0.0])
        help_pill = make_pill("+ HELP?", HEX_OK, PALETTE["surface_1"], HEX_OK, size=15, height=0.40).move_to([-1.15, -2.18, 0.0])
        hind_pill = make_pill("- HINDER?", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=15, height=0.40).move_to([1.15, -2.18, 0.0])

        self.anim(FadeIn(pre_bk, shift=RIGHT * 0.3), FadeIn(pre_bubs), run_time=0.48)
        self._at(109.38)
        self.anim(FadeIn(pre_tag, shift=UP * 0.12), run_time=0.34)
        self._at(111.00)
        self.anim(FadeIn(tap_bk, shift=LEFT * 0.3), FadeIn(tap_bubs), FadeIn(tap_tag, shift=UP * 0.12), run_time=0.52)
        self._at(113.24)
        self.anim(FadeIn(bubble_hdr, shift=DOWN * 0.10), run_time=0.34)
        self.anim(Indicate(tap_tag, scale_factor=1.06, color=HEX_COLD), run_time=0.34)
        self._at(116.88)
        self.anim(FadeIn(ice_card, scale=0.88), run_time=0.38)
        self.anim(Indicate(ice_card, scale_factor=1.06, color=HEX_ICE), run_time=0.34)
        self._at(120.50)
        self.anim(FadeIn(conv_card, scale=0.88), run_time=0.38)
        self.anim(Indicate(conv_card, scale_factor=1.06, color=PALETTE["cyan"]), run_time=0.34)
        self._at(122.66)
        self.anim(FadeIn(disagree, scale=0.85), run_time=0.42)
        self._at(125.22)
        self.anim(FadeIn(help_pill, shift=RIGHT * 0.15), run_time=0.28)
        self._at(126.04)
        self.anim(FadeIn(hind_pill, shift=LEFT * 0.15), run_time=0.28)
        self.anim(Indicate(disagree, scale_factor=1.06, color=PALETTE["amber"]), run_time=0.34)

        self.stage = VGroup(pre_bk, pre_bubs, tap_bk, tap_bubs, pre_tag, tap_tag, bubble_hdr, ice_card, conv_card, disagree, help_pill, hind_pill)
        self._at(127.50)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b08_supercooling(self) -> None:
        self._swap_long_header("b08", HEX_ICE)
        ax = make_base_axes(8.0, 4.10, [0, 10, 2], [-8, 8, 4]).move_to([-1.25, -0.25, 0])
        x_lbl = txt("Time", size=15, color=PALETTE["muted"]).next_to(ax.x_axis, DOWN, buff=0.14)
        y_lbl = txt("Temp (\u00b0C)", size=14, color=PALETTE["muted"]).next_to(ax.y_axis, LEFT, buff=0.12)
        zero_line = DashedLine(ax.c2p(0, 0), ax.c2p(10, 0), color=HEX_ICE, stroke_width=2.2, stroke_opacity=0.85)
        z_lbl = txt("0\u00b0C FREEZING", size=13, color=HEX_ICE, mono=True).move_to(ax.c2p(1.4, 0.95))

        sc_zone = Rectangle(width=8.0, height=2.05, fill_color=HEX_COLD, fill_opacity=0.10, stroke_width=0).move_to(ax.c2p(5.0, -4.0))
        sc_lbl = txt("SUPERCOOLED LIQUID ZONE", size=12, color=HEX_ICE, mono=True).move_to(ax.c2p(2.4, -6.9))

        wild_pill = make_pill("BIGGEST WILD CARD", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=16, height=0.44).move_to([4.75, 2.00, 0.0])
        trig_card = make_card(3.05, 1.55, border_color=PALETTE["amber"]).move_to([4.75, 0.45, 0.0])
        speck = Dot([4.15, 0.55, 0], radius=0.09, color=PALETTE["amber"], fill_opacity=1.0)
        scratch = Line([5.05, 0.35, 0], [5.55, 0.72, 0], stroke_color=HEX_ICE, stroke_width=3.2)
        trig_lbl = txt("SPECK OR SCRATCH\nTRIGGERS CRYSTALS", size=13, color=PALETTE["text"], bold=True).move_to([4.75, 0.02, 0.0])
        trig_hdr = txt("NUCLEATION TRIGGER", size=12, color=PALETTE["amber"], bold=True, mono=True).move_to([4.75, 0.96, 0.0])

        def hot_fn(t: float) -> float:
            if t < 4.2:
                return 7.0 - 9.0 * (t / 4.2)
            if t < 4.7:
                return -2.0 + 2.0 * ((t - 4.2) / 0.5)
            return 0.0

        def cold_fn(t: float) -> float:
            if t < 6.8:
                return 4.5 - 10.5 * (t / 6.8)
            if t < 7.3:
                return -6.0 + 6.0 * ((t - 6.8) / 0.5)
            return 0.0

        h_plot = ax.plot(hot_fn, x_range=[0.0, 9.8, 0.08], color=HEX_HOT, stroke_width=3.8)
        c_plot = ax.plot(cold_fn, x_range=[0.0, 9.8, 0.08], color=HEX_COLD, stroke_width=3.8)
        c_vt = self._reg_vt(0.0)
        h_vt = self._reg_vt(0.0)
        c_dot = _make_live_curve_dot(ax, cold_fn, c_vt, HEX_COLD, radius=0.095)
        h_dot = _make_live_curve_dot(ax, hot_fn, h_vt, HEX_HOT_SOFT, radius=0.095)

        c_co = make_callout("DEEP (-6\u00b0C)", ax.c2p(6.8, -6.0), RIGHT, color=HEX_COLD, tick_len=0.35, size=14)
        h_co = make_callout("EARLY (-2\u00b0C)", ax.c2p(4.2, -2.0), UL, color=HEX_HOT_SOFT, tick_len=0.45, size=14)
        snap_ring = Circle(radius=0.28, fill_opacity=0.0, stroke_color=HEX_OK, stroke_width=3.6).move_to(ax.c2p(4.2, -2.0))
        win_pill = make_pill("\u2713 HOTTER CUP WINS!", HEX_OK, PALETTE["surface_1"], HEX_OK, size=16, height=0.46).move_to([4.75, -1.55, 0.0])

        self.anim(Create(ax), FadeIn(x_lbl), FadeIn(y_lbl), FadeIn(wild_pill, scale=0.88), run_time=0.48)
        self._at(130.76)
        self.anim(Indicate(wild_pill, scale_factor=1.08, color=PALETTE["amber"]), run_time=0.38)
        self._at(133.22)
        self.anim(Create(zero_line), FadeIn(z_lbl), run_time=0.52)
        self._at(137.24)
        self.anim(FadeIn(sc_zone), FadeIn(sc_lbl), run_time=0.55)
        self._at(140.82)
        self.anim(FadeIn(trig_card, shift=LEFT * 0.25), FadeIn(trig_hdr), FadeIn(speck, scale=0.5), Create(scratch), FadeIn(trig_lbl), run_time=0.46)
        self._at(143.58)
        self.anim(Indicate(speck, scale_factor=1.45, color=HEX_ICE), run_time=0.34)
        self._at(144.60)
        self.anim(FadeIn(c_dot), Create(c_plot), c_vt.animate.set_value(9.8), run_time=1.20, rate_func=smooth)
        self.anim(FadeIn(c_co), run_time=0.30)
        self._at(146.74)
        self.anim(FadeIn(h_dot), Create(h_plot), h_vt.animate.set_value(9.8), run_time=1.15, rate_func=smooth)
        self.anim(FadeIn(h_co), run_time=0.30)
        self._at(149.48)
        self.anim(FadeIn(win_pill, scale=0.85), FadeIn(snap_ring, scale=0.7), run_time=0.40)
        self.anim(Indicate(snap_ring, scale_factor=1.25, color=HEX_OK), run_time=0.36)
        self._punch_zoom(0.96, run_time=0.18)

        self.stage = VGroup(ax, x_lbl, y_lbl, zero_line, z_lbl, sc_zone, sc_lbl, wild_pill, trig_card, speck, scratch, trig_lbl, trig_hdr, h_plot, c_plot, h_dot, c_dot, c_co, h_co, snap_ring, win_pill)
        self._at(151.24)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b09_history(self) -> None:
        self._swap_long_header("b09", PALETTE["amber"])
        rail = Line([-5.6, -0.05, 0.0], [5.6, -0.05, 0.0], stroke_color=PALETTE["cyan"], stroke_width=3.6)
        runner = Dot([-4.6, -0.05, 0.0], radius=0.16, color="#FEF08A", fill_opacity=1.0, stroke_color=PALETTE["amber"], stroke_width=2.6)

        specs = [
            (-4.6, "~350 BCE", "Aristotle\nNoted effect", UP),
            (-1.6, "1620 / 1637", "Bacon & Descartes\nEchoed stories", DOWN),
            (1.6, "1963", "Erasto Mpemba\nTanzania", UP),
            (4.6, "1969", "Mpemba & Osborne\nPublished paper", DOWN),
        ]
        nodes = VGroup()
        labels = VGroup()
        for x, yr, desc, direction in specs:
            dot = Dot([x, -0.05, 0.0], radius=0.13, color=PALETTE["amber"], fill_opacity=1.0)
            y_end = 0.52 if np.allclose(direction, UP) else -0.62
            tick = Line([x, -0.05, 0.0], [x, y_end, 0.0], stroke_color=PALETTE["muted"], stroke_width=2.0)
            box = VGroup(
                txt(yr, size=22, color=PALETTE["amber"], bold=True, mono=True),
                txt(desc, size=16, color=PALETTE["text"]),
            ).arrange(DOWN, buff=0.09).next_to(tick, direction, buff=0.14)
            nodes.add(VGroup(dot, tick))
            labels.add(box)

        yrs_tag = make_pill("2,000+ YEARS AGO", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=13, height=0.34).move_to([-4.6, -1.15, 0.0])
        mix_tag = make_pill("HEATED ICE CREAM MIX", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=13, height=0.34).move_to([1.6, -1.15, 0.0])
        name_pill = make_pill("MODERN NAME: THE MPEMBA EFFECT", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=17, height=0.44).move_to([0.0, -2.38, 0.0])

        self.anim(Create(rail), FadeIn(runner, scale=0.6), run_time=0.45)
        self._at(152.42)
        self.anim(GrowFromCenter(nodes[0]), FadeIn(labels[0], shift=UP * 0.12), run_time=0.45)
        self._at(156.60)
        self.anim(FadeIn(yrs_tag, shift=UP * 0.10), run_time=0.36)
        self._at(158.72)
        self.anim(runner.animate.move_to([-1.6, -0.05, 0.0]), GrowFromCenter(nodes[1]), FadeIn(labels[1], shift=DOWN * 0.12), run_time=0.58)
        self._at(163.28)
        self.anim(labels[0].animate.set_fill(opacity=0.45), labels[1].animate.set_fill(opacity=0.45), runner.animate.move_to([1.6, -0.05, 0.0]), GrowFromCenter(nodes[2]), FadeIn(labels[2], shift=UP * 0.12), run_time=0.60)
        self._at(168.56)
        self.anim(FadeIn(mix_tag, shift=UP * 0.12), run_time=0.36)
        self.anim(Indicate(mix_tag, scale_factor=1.08, color=HEX_HOT), run_time=0.36)
        self._at(172.67)
        self.anim(runner.animate.move_to([4.6, -0.05, 0.0]), GrowFromCenter(nodes[3]), FadeIn(labels[3], shift=DOWN * 0.12), run_time=0.58)
        self._at(176.20)
        self.anim(labels[0].animate.set_fill(opacity=1.0), labels[1].animate.set_fill(opacity=1.0), FadeIn(name_pill, shift=UP * 0.14), run_time=0.44)

        self.stage = VGroup(rail, nodes, labels, runner, yrs_tag, mix_tag, name_pill)
        self._at(177.50)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b10_modern_studies(self) -> None:
        self._swap_long_header("b10", PALETTE["cyan"])
        mixed_pill = make_pill("LAB RESULTS: STUBBORNLY MIXED", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=16, height=0.40).move_to([0.0, 2.02, 0.0])
        mid_div = DashedLine([0.0, -2.02, 0.0], [0.0, 1.55, 0.0], color=PALETTE["border"], stroke_width=2.0)

        lc = make_card(5.20, 3.60, border_color=PALETTE["red"]).move_to([-3.35, -0.25, 0])
        lh = make_hatch(lc, spacing=0.48, color="#475569", opacity=0.14)
        l_yr = txt("2016", size=38, color=PALETTE["red"], bold=True, mono=True).move_to([-3.35, 1.05, 0])
        l_auth = txt("Burridge & Linden", size=22, color=PALETTE["text"], bold=True).move_to([-3.35, 0.44, 0])
        l_sub = txt("Tightly controlled water samples", size=16, color=PALETTE["muted"]).move_to([-3.35, -0.02, 0])
        l_badge = make_pill("NO REPEATABLE EFFECT", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=15, height=0.44).move_to([-3.35, -0.64, 0])
        l_checks = VGroup(
            make_pill("\u2713 SAME LID", PALETTE["border"], PALETTE["surface_1"], PALETTE["muted"], size=11, height=0.30),
            make_pill("\u2713 SAME CUP", PALETTE["border"], PALETTE["surface_1"], PALETTE["muted"], size=11, height=0.30),
            make_pill("\u2713 CALIBRATED", PALETTE["border"], PALETTE["surface_1"], PALETTE["muted"], size=11, height=0.30),
        ).arrange(RIGHT, buff=0.16).move_to([-3.35, -1.36, 0])
        l_foot = txt("Setup differences stripped away", size=13, color=PALETTE["red"]).move_to([-3.35, -1.80, 0])

        rc = make_card(5.20, 3.60, border_color=PALETTE["cyan"]).move_to([3.35, -0.25, 0])
        rh = make_hatch(rc, spacing=0.48, color="#0284C7", opacity=0.14)
        r_yr = txt("2020", size=38, color=PALETTE["cyan"], bold=True, mono=True).move_to([3.35, 1.05, 0])
        r_auth = txt("Laser-Trap Analog", size=22, color=PALETTE["text"], bold=True).move_to([3.35, 0.44, 0])
        r_sub = txt("Tiny beads in optical laser traps", size=16, color=PALETTE["muted"]).move_to([3.35, -0.02, 0])
        r_badge = make_pill("REPEATABLE ANALOG", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=15, height=0.44).move_to([3.35, -0.64, 0])

        # Mini animated optical laser trap with oscillating microbead
        beam_l = Polygon(np.array([1.75, -1.16, 0.0]), np.array([1.75, -1.60, 0.0]), np.array([3.35, -1.38, 0.0]), fill_color=PALETTE["cyan"], fill_opacity=0.22, stroke_width=0)
        beam_r = Polygon(np.array([4.95, -1.16, 0.0]), np.array([4.95, -1.60, 0.0]), np.array([3.35, -1.38, 0.0]), fill_color=PALETTE["cyan"], fill_opacity=0.22, stroke_width=0)
        bead = Dot([3.35, -1.38, 0.0], radius=0.11, color="#FDE047", fill_opacity=1.0, stroke_color=HEX_HOT, stroke_width=2.0)
        bead_st = {"t": 0.0}

        def _upd_bead(mob, dt, _st=bead_st):
            _st["t"] += dt
            mob.move_to([3.35 + 0.16 * math.sin(_st["t"] * 6.5), -1.38 + 0.03 * math.sin(_st["t"] * 11.0), 0.0])

        bead.add_updater(_upd_bead)
        r_foot = txt("Microscopic bead cooling", size=13, color=PALETTE["cyan"]).move_to([3.35, -1.80, 0])

        self.anim(FadeIn(mixed_pill, shift=DOWN * 0.12), Create(mid_div), run_time=0.40)
        self._at(181.46)
        self.anim(FadeIn(lc, shift=RIGHT * 0.25), FadeIn(lh), FadeIn(l_yr), FadeIn(l_auth), FadeIn(l_sub), run_time=0.52)
        self._at(185.22)
        self.anim(FadeIn(l_checks[0], shift=UP * 0.1), FadeIn(l_checks[1], shift=UP * 0.1), FadeIn(l_checks[2], shift=UP * 0.1), run_time=0.48)
        self._at(188.58)
        self.anim(FadeIn(l_badge, scale=0.86), run_time=0.38)
        self.anim(Indicate(l_badge, scale_factor=1.07, color=PALETTE["red"]), run_time=0.36)
        self._punch_zoom(0.965, run_time=0.18)
        self._at(190.68)
        self.anim(FadeIn(l_foot, shift=UP * 0.08), run_time=0.36)
        self._at(193.21)
        self.anim(*_dim_card_anims(lc, 0.45), FadeIn(rc, shift=LEFT * 0.25), FadeIn(rh), FadeIn(r_yr), FadeIn(r_auth), FadeIn(r_sub), run_time=0.54)
        self._at(196.46)
        self.anim(FadeIn(r_badge, scale=0.86), run_time=0.36)
        self.anim(Indicate(r_badge, scale_factor=1.07, color=PALETTE["cyan"]), run_time=0.36)
        self._at(198.54)
        self.anim(FadeIn(beam_l), FadeIn(beam_r), FadeIn(bead), FadeIn(r_foot), run_time=0.48)
        self._at(201.10)
        self.anim(*_dim_card_anims(lc, 1.0), run_time=0.36)

        self.stage = VGroup(mixed_pill, mid_div, lc, lh, l_yr, l_auth, l_sub, l_badge, l_checks, l_foot, rc, rh, r_yr, r_auth, r_sub, r_badge, beam_l, beam_r, bead, r_foot)
        self._at(202.08)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b11_interplay(self) -> None:
        self._swap_long_header("b11", PALETTE["amber"])
        hub = make_pill("FREEZING TIME", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=22, height=0.62).move_to([0.0, 0.35, 0.0])
        hub_vanish = make_pill("SPEED-UP VANISHES", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=20, height=0.62).move_to([0.0, 0.35, 0.0])
        hub_ring = _pulse_ring([0.0, 0.35, 0.0], 3.35, 0.86, PALETTE["amber"], corner_radius=0.30)
        top_lbl = txt("4 OVERLAPPING MECHANISMS", size=13, color=PALETTE["muted"], mono=True).move_to([0.0, 1.50, 0.0])

        specs = [
            ([-4.15, 1.35, 0], "EVAPORATION", HEX_HOT),
            ([4.15, 1.35, 0], "CONVECTION", PALETTE["cyan"]),
            ([-4.15, -0.65, 0], "DISSOLVED GASES", HEX_SLATE),
            ([4.15, -0.65, 0], "SUPERCOOLING", HEX_ICE),
        ]
        spokes = VGroup()
        nodes = VGroup()
        for pos, name, col in specs:
            nd = make_pill(name, col, PALETTE["surface_1"], col, size=16, height=0.50).move_to(pos)
            ln = Line(nd.get_center(), hub.get_center(), stroke_color=col, stroke_width=2.8, stroke_opacity=0.72)
            spokes.add(ln)
            nodes.add(nd)

        div_lbl = txt("SENSITIVE TO EVERY SETUP VARIABLE:", size=13, color=PALETTE["muted"], mono=True).move_to([0.0, -1.66, 0.0])
        v_pills = VGroup(
            make_pill("CUP SHAPE", PALETTE["border"], PALETTE["surface_1"], PALETTE["text"], size=14, height=0.40),
            make_pill("LID", PALETTE["border"], PALETTE["surface_1"], PALETTE["text"], size=14, height=0.40),
            make_pill("PURITY", PALETTE["border"], PALETTE["surface_1"], PALETTE["text"], size=14, height=0.40),
            make_pill("AIRFLOW", PALETTE["border"], PALETTE["surface_1"], PALETTE["text"], size=14, height=0.40),
        ).arrange(RIGHT, buff=0.42).move_to([0.0, -2.26, 0.0])

        self.anim(GrowFromCenter(hub), FadeIn(hub_ring, scale=0.85), run_time=0.44)
        self.anim(FadeOut(hub_ring, scale=1.12), run_time=0.38)
        self._at(206.76)
        self.anim(FadeIn(top_lbl, shift=DOWN * 0.08), run_time=0.34)
        self._at(209.20)
        self.anim(Create(spokes[0]), FadeIn(nodes[0], shift=RIGHT * 0.25), run_time=0.34)
        self._at(210.34)
        self.anim(Create(spokes[1]), FadeIn(nodes[1], shift=LEFT * 0.25), run_time=0.34)
        self._at(211.18)
        self.anim(Create(spokes[2]), FadeIn(nodes[2], shift=RIGHT * 0.25), run_time=0.34)
        self._at(212.34)
        self.anim(Create(spokes[3]), FadeIn(nodes[3], shift=LEFT * 0.25), run_time=0.34)
        self._at(214.22)
        self.anim(FadeIn(div_lbl, shift=UP * 0.08), run_time=0.30)
        self._at(215.92)
        self.anim(FadeIn(v_pills[0], shift=UP * 0.12), run_time=0.26)
        self._at(216.98)
        self.anim(FadeIn(v_pills[1], shift=UP * 0.12), run_time=0.26)
        self._at(217.42)
        self.anim(FadeIn(v_pills[2], shift=UP * 0.12), run_time=0.26)
        self._at(218.78)
        self.anim(FadeIn(v_pills[3], shift=UP * 0.12), run_time=0.26)
        self._at(220.24)
        self.anim(Indicate(v_pills[1], scale_factor=1.14, color=PALETTE["red"]), run_time=0.42)
        self._at(222.10)
        self.anim(*[s.animate.set_stroke(opacity=0.20) for s in spokes], ReplacementTransform(hub, hub_vanish), run_time=0.44)
        self._punch_zoom(0.965, run_time=0.18)

        self.stage = VGroup(spokes, nodes, hub_vanish, top_lbl, div_lbl, v_pills)
        self._at(223.69)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b12_answer_hook(self) -> None:
        self._swap_long_header("b12", HEX_OK)
        # Note: hero_alt.png full-bleed flash covers 224.05..225.60 in composite_plan_v2.json
        q = txt("DOES HOT BEAT COLD?", size=46, color=PALETTE["text"], bold=True).move_to([0.0, 1.15, 0.0])
        ans = make_pill("ONLY IN EDGE CASES", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=24, height=0.62).move_to([0.0, 0.05, 0.0])
        checks = VGroup(
            make_pill("\u2713 Open container", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=16, height=0.44),
            make_pill("\u2713 Strong convection", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=16, height=0.44),
            make_pill("\u2713 Gas difference", HEX_SLATE, PALETTE["surface_1"], HEX_SLATE, size=16, height=0.44),
            make_pill("\u2713 Early nucleation", HEX_ICE, PALETTE["surface_1"], HEX_ICE, size=16, height=0.44),
        ).arrange_in_grid(rows=2, cols=2, buff=(0.65, 0.28)).move_to([0.0, -1.45, 0.0])

        self.anim(FadeIn(q, scale=0.90), run_time=0.42)
        self._at(226.50)
        self.anim(FadeIn(ans, scale=0.84), run_time=0.40)
        self.anim(Indicate(ans, scale_factor=1.06, color=PALETTE["amber"]), run_time=0.36)
        self._punch_zoom(0.96, run_time=0.18)
        self._at(229.08)
        self.anim(FadeIn(checks[0], shift=UP * 0.14), run_time=0.28)
        self.anim(FadeIn(checks[1], shift=UP * 0.14), run_time=0.28)
        self.anim(FadeIn(checks[2], shift=UP * 0.14), run_time=0.28)
        self.anim(FadeIn(checks[3], shift=UP * 0.14), run_time=0.28)

        self.stage = VGroup(q, ans, checks)
        self._at(231.44)
        self._wipe_out_stage(shift=LEFT * 0.55, run_time=0.30, wipe_hdr=True)

    def _b13_takeaway(self) -> None:
        self._swap_long_header("b13", PALETTE["cyan"])
        lc = make_card(4.95, 2.40, border_color=HEX_COLD).move_to([-3.45, 0.72, 0])
        l_hdr = txt("HOME FREEZER + LID", size=19, color=HEX_COLD, bold=True).move_to([-3.45, 1.48, 0])
        l_no = make_pill("ANSWER: NO", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=21, height=0.52).move_to([-3.45, 0.72, 0])
        l_sub = txt("Cold starts closer to 0\u00b0C", size=15, color=PALETTE["muted"]).move_to([-3.45, 0.02, 0])

        rc = make_card(4.95, 2.40, border_color=PALETTE["amber"]).move_to([3.45, 0.72, 0])
        r_hdr = txt("WHAT IT REALLY IS", size=19, color=PALETTE["amber"], bold=True).move_to([3.45, 1.48, 0])
        r1 = txt("\u2717  Not broken physics", size=16, color=PALETTE["muted"]).move_to([3.45, 0.96, 0])
        r2 = txt("\u2717  Not a reliable kitchen hack", size=16, color=PALETTE["muted"]).move_to([3.45, 0.44, 0])
        r3 = make_pill("\u2713 COMPETING FORCES", HEX_OK, PALETTE["surface_1"], HEX_OK, size=15, height=0.40).move_to([3.45, -0.10, 0])

        # Center miniature cup fitting cleanly inside x in [-0.95, 0.95]
        mini_lv = self._reg_vt(0.66)
        mini_bk, _ = _make_live_beaker([0.0, 0.72, 0], 1.05, 1.32, HEX_HOT, mini_lv, border_color=HEX_HOT_SOFT)
        mini_steam = _attach_steam(0.0, 1.46, 0.62, height=0.38, count=5, speed=0.92, color=HEX_HOT_SOFT, radius_base=0.036)

        # Home-freezer horizontal Freeze Race Track (COLD WINS!)
        track_bg = make_card(9.80, 1.42, border_color=PALETTE["border"], fill_color=PALETTE["surface_0"]).move_to([0.0, -1.28, 0.0])
        t_hdr = txt("COVERED HOME FREEZER RACE", size=13, color=PALETTE["muted"], bold=True, mono=True).move_to([-2.95, -0.82, 0.0])
        fin = DashedLine([3.85, -1.86, 0.0], [3.85, -0.78, 0.0], color=HEX_ICE, stroke_width=2.6, dash_length=0.10)
        fin_txt = txt("0\u00b0C", size=13, color=HEX_ICE, bold=True, mono=True).move_to([4.35, -0.84, 0.0])
        h_lbl = txt("HOT", size=15, color=HEX_HOT_SOFT, bold=True).move_to([-4.25, -1.16, 0.0])
        c_lbl = txt("COLD", size=15, color=HEX_COLD, bold=True).move_to([-4.25, -1.62, 0.0])

        hot_race = self._reg_vt(0.05)
        cold_race = self._reg_vt(0.05)
        h_bar = _make_h_bar(-3.65, -1.16, hot_race, 7.45, 0.25, HEX_HOT)
        c_bar = _make_h_bar(-3.65, -1.62, cold_race, 7.45, 0.25, HEX_COLD)
        cold_win_tag = make_pill("\u2713 COLD WINS", HEX_OK, PALETTE["surface_1"], HEX_OK, size=12, height=0.28).move_to([2.90, -0.82, 0.0])

        takeaway = make_pill("SIMPLE WATER HIDES SURPRISING PHYSICS", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=17, height=0.44).move_to([0.0, -2.40, 0.0])

        self.anim(FadeIn(lc, shift=RIGHT * 0.25), FadeIn(l_hdr), run_time=0.44)
        self._at(234.74)
        self.anim(FadeIn(l_no, scale=0.84), FadeIn(l_sub, shift=UP * 0.10), run_time=0.38)
        self._at(236.48)
        self.anim(FadeIn(track_bg, scale=0.95), FadeIn(t_hdr), FadeIn(fin), FadeIn(fin_txt), FadeIn(h_lbl), FadeIn(c_lbl), FadeIn(h_bar), FadeIn(c_bar), run_time=0.42)
        self.anim(hot_race.animate.set_value(0.66), cold_race.animate.set_value(0.99), run_time=1.35)
        self._at(238.50)
        self.anim(FadeIn(cold_win_tag, scale=0.85), run_time=0.30)
        self.anim(Indicate(cold_win_tag, scale_factor=1.10, color=HEX_OK), run_time=0.34)
        self._at(239.62)
        self.anim(FadeIn(rc, shift=LEFT * 0.25), FadeIn(r_hdr), run_time=0.44)
        self._at(241.72)
        self.anim(FadeIn(r1, shift=LEFT * 0.14), run_time=0.34)
        self._at(243.54)
        self.anim(FadeIn(r2, shift=LEFT * 0.14), run_time=0.34)
        self._at(245.56)
        self.anim(FadeIn(r3, scale=0.88), run_time=0.36)
        self.anim(Indicate(r3, scale_factor=1.06, color=HEX_OK), run_time=0.36)
        self._at(247.58)
        self.anim(FadeIn(mini_bk, shift=UP * 0.20), FadeIn(mini_steam), run_time=0.42)
        self._at(249.44)
        self.anim(FadeIn(takeaway, shift=UP * 0.14), run_time=0.40)
        self._punch_zoom(0.97, run_time=0.20)
        self.anim(takeaway.animate.scale(1.04), run_time=0.38, rate_func=there_and_back)

        self.stage = VGroup(lc, l_hdr, l_no, l_sub, rc, r_hdr, r1, r2, r3, mini_bk, mini_steam, track_bg, t_hdr, fin, fin_txt, h_lbl, c_lbl, h_bar, c_bar, cold_win_tag, takeaway)
        self._at(self.total_dur)
        self._stop_updaters()


class MpembaShortScene(_TimedScene):
    """Clean high-retention 9:16 vertical Short (1080x1920): no top pill clutter, zero white-box artifacts."""

    def construct(self) -> None:
        _setup_canvas("short")
        self.camera.background_color = PALETTE["bg"]
        self.camera.frame.set(width=8.0, height=14.222)
        self.camera.frame.move_to(ORIGIN)
        self._init_beats()
        self.total_dur = float(self.b["b04"]["end"])
        self.add(make_bg_field_vertical())

        self.hdr = None
        self.stage = VGroup()
        self._vts: list[ValueTracker] = []

        self._s01_hook()
        self._s02_evaporation()
        self._s03_convection()
        self._s04_payoff()

    def _at(self, target_t: float) -> None:
        dt = float(target_t) - self.elapsed
        if dt > 1.0 / 24.0:
            self.wait(dt)
            self.elapsed += dt

    def _punch_zoom(self, factor: float = 0.96, run_time: float = 0.20) -> None:
        self.anim(self.camera.frame.animate.set(width=8.0 * factor, height=14.222 * factor).move_to(ORIGIN), run_time=run_time)
        self.anim(self.camera.frame.animate.set(width=8.0, height=14.222).move_to(ORIGIN), run_time=run_time)

    def _reg_vt(self, value: float) -> ValueTracker:
        vt = ValueTracker(value)
        self.add(vt)
        self._vts.append(vt)
        return vt

    def _stop_updaters(self) -> None:
        for m in self.stage.get_family():
            m.clear_updaters()

    def _swap_short_header(self, bid: str, accent: str, exit_shift=LEFT * 0.45) -> None:
        new_hdr = make_header_vertical(self.b[bid]["title"], self.b[bid]["subtitle"], accent=accent)
        new_hdr.move_to([0.0, 5.05, 0.0])
        new_hdr.align_to([-3.35, 0.0, 0.0], LEFT)
        anims = [FadeIn(new_hdr, shift=RIGHT * 0.35)]
        if self.hdr is not None:
            anims.append(FadeOut(self.hdr, shift=exit_shift))
        self.anim(*anims, run_time=0.28)
        self.hdr = new_hdr

    def _wipe_out_stage(self, shift=LEFT * 0.65, run_time: float = 0.28, wipe_hdr: bool = True) -> None:
        self._stop_updaters()
        anims = []
        if len(self.stage) > 0:
            anims.append(FadeOut(self.stage, shift=shift))
        if wipe_hdr and self.hdr is not None:
            anims.append(FadeOut(self.hdr, shift=shift))
            self.hdr = None
        if anims:
            self.anim(*anims, run_time=run_time)
        self.stage = VGroup()
        for vt in self._vts:
            self.remove(vt)
        self._vts.clear()
        self.camera.frame.set(width=8.0, height=14.222).move_to(ORIGIN)

    def _s01_hook(self) -> None:
        banner = make_pill("WHICH FREEZES FIRST?", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=18, height=0.46).move_to([0.0, 4.65, 0.0])
        t1 = txt("HOT WATER", size=44, color=HEX_HOT_SOFT, bold=True).move_to([0.0, 3.88, 0.0])
        t2 = txt("FREEZES FASTER?", size=34, color=PALETTE["text"], bold=True).move_to([0.0, 3.26, 0.0])

        hot_vt = self._reg_vt(0.72)
        cold_vt = self._reg_vt(0.72)
        hot_bk, hot_refs = _make_live_beaker([-1.72, 0.58, 0], 1.72, 2.20, HEX_HOT, hot_vt, border_color=HEX_HOT_SOFT, label="HOT 90\u00b0C")
        hot_steam = _attach_steam(-1.72, 1.76, 1.05, height=0.48, count=7, speed=0.95, color=HEX_HOT_SOFT)
        cold_bk, cold_refs = _make_live_beaker([1.72, 0.58, 0], 1.72, 2.20, HEX_COLD, cold_vt, border_color=HEX_COLD, label="COLD 10\u00b0C", frost=True)
        vs_badge = make_pill("VS", PALETTE["border"], PALETTE["surface_1"], PALETTE["text"], size=16, height=0.42).move_to([0.0, 0.58, 0.0])

        finish = DashedLine([-2.85, 2.48, 0], [2.85, 2.48, 0], color=HEX_ICE, stroke_width=2.2, dash_length=0.14)
        fin_lbl = txt("0\u00b0C FREEZE LINE", size=13, color=HEX_ICE, mono=True).next_to(finish, UP, buff=0.06)

        btn_hot = make_pill("PICK HOT?", HEX_HOT_SOFT, PALETTE["surface_0"], HEX_HOT_SOFT, size=15, height=0.46).move_to([-1.72, -1.48, 0.0])
        btn_cold = make_pill("PICK COLD?", HEX_COLD, PALETTE["surface_0"], HEX_COLD, size=15, height=0.46).move_to([1.72, -1.48, 0.0])

        hot_bar_bg = RoundedRectangle(width=0.28, height=2.20, corner_radius=0.08, fill_color=PALETTE["surface_0"], stroke_color=HEX_HOT_SOFT, stroke_width=2.0).move_to([-3.10, 0.58, 0.0])
        hot_bar_fill = Rectangle(width=0.20, height=1.90, fill_color=HEX_HOT, fill_opacity=0.95, stroke_width=0).move_to([-3.10, 0.58 - 1.04 + 0.95, 0.0])
        cold_bar_bg = RoundedRectangle(width=0.28, height=2.20, corner_radius=0.08, fill_color=PALETTE["surface_0"], stroke_color=HEX_COLD, stroke_width=2.0).move_to([3.10, 0.58, 0.0])
        cold_bar_fill = Rectangle(width=0.20, height=0.38, fill_color=HEX_COLD, fill_opacity=0.95, stroke_width=0).move_to([3.10, 0.58 - 1.04 + 0.19, 0.0])

        gap_pill = make_pill("\u0394 = 80\u00b0C MORE TO COOL!", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=15, height=0.44).move_to([0.0, -2.22, 0.0])
        how_pill = make_pill("SO HOW?!", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=20, height=0.52).move_to([0.0, -2.92, 0.0])

        # [0.00] Hot water slam
        self.anim(FadeIn(banner, shift=DOWN * 0.2), FadeIn(t1, shift=DOWN * 0.2), FadeIn(hot_bk, shift=RIGHT * 0.4), FadeIn(hot_steam), run_time=0.42)
        # [0.74] sometimes freeze -> cold + VS
        self._at(0.74)
        self.anim(FadeIn(t2, shift=UP * 0.14), FadeIn(cold_bk, shift=LEFT * 0.4), FadeIn(vs_badge, scale=0.6), run_time=0.38)
        # [1.22] freeze faster -> finish line + vote pills
        self._at(1.22)
        self.anim(Create(finish), FadeIn(fin_lbl), FadeIn(btn_hot, shift=UP * 0.14), FadeIn(btn_cold, shift=UP * 0.14), run_time=0.40)
        # Highlight HOT safely (dim COLD leaves only — NO solid white fill!)
        self.anim(Indicate(btn_hot, scale_factor=1.08, color=HEX_HOT), *_beaker_dim_anims(cold_refs, 0.36), run_time=0.40)
        # [2.24] than cold water -> flip spotlight to COLD
        self._at(2.24)
        self.anim(*_beaker_dim_anims(hot_refs, 0.36), *_beaker_dim_anims(cold_refs, 1.0), Indicate(btn_cold, scale_factor=1.08, color=HEX_COLD), run_time=0.42)
        # [3.20] even though it -> both crisp + thermometer gap bars
        self._at(3.20)
        self.anim(*_beaker_dim_anims(hot_refs, 1.0), FadeIn(hot_bar_bg), FadeIn(hot_bar_fill, shift=UP * 0.2), FadeIn(cold_bar_bg), FadeIn(cold_bar_fill, shift=UP * 0.1), run_time=0.42)
        # [4.34] further to cool -> delta badge + camera punch
        self._at(4.34)
        self.anim(FadeIn(gap_pill, scale=0.88), Indicate(hot_bar_fill, scale_factor=1.08, color=PALETTE["amber"]), run_time=0.36)
        self._punch_zoom(0.955, run_time=0.18)
        # [5.16] cool. -> SO HOW?! burst
        self._at(5.16)
        self.anim(FadeIn(how_pill, scale=0.82), run_time=0.32)

        self.stage = VGroup(banner, t1, t2, hot_bk, hot_steam, cold_bk, vs_badge, finish, fin_lbl, btn_hot, btn_cold, hot_bar_bg, hot_bar_fill, cold_bar_bg, cold_bar_fill, gap_pill, how_pill)
        self._at(5.76)
        self._wipe_out_stage(shift=LEFT * 0.65, run_time=0.28)

    def _s02_evaporation(self) -> None:
        self._swap_short_header("b02", HEX_HOT)

        hot_lv = self._reg_vt(0.76)
        mass_vt = self._reg_vt(100.0)
        temp_vt = self._reg_vt(90.0)

        hot_bk, hot_refs = _make_live_beaker([-1.55, 1.98, 0], 2.0, 2.30, HEX_HOT, hot_lv, border_color=HEX_HOT_SOFT, label="HOT CUP")
        hot_steam = _attach_steam(-1.55, 3.18, 1.25, height=0.46, count=9, speed=1.05, color=HEX_HOT_SOFT)

        mass_gauge = _make_bar_gauge([1.00, 1.98, 0], 0.64, 2.10, mass_vt, 60.0, 100.0, HEX_HOT, "MASS", "60%", "100%")
        temp_gauge = _make_bar_gauge([2.40, 1.98, 0], 0.64, 2.10, temp_vt, 0.0, 90.0, PALETTE["amber"], "TEMP", "0\u00b0C", "90\u00b0C")

        lid_line = DashedLine([-2.55, 3.24, 0], [-0.55, 3.24, 0], color=PALETTE["amber"], stroke_width=2.4, dash_length=0.14)
        lid_tag = make_pill("OPEN TOP", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=13, height=0.32).move_to([-1.55, 3.92, 0.0])

        cold_lv = self._reg_vt(0.76)
        cold_bk, _ = _make_live_beaker([1.62, 1.98, 0], 1.85, 2.15, HEX_COLD, cold_lv, border_color=HEX_COLD, label="COLD CUP", frost=True)
        cold_steam = _attach_steam(1.62, 3.10, 0.9, height=0.34, count=3, speed=0.40, color=HEX_ICE, radius_base=0.04)
        rate_fast = make_pill("STEAM: FAST", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=14, height=0.34).move_to([-1.55, 0.16, 0.0])
        rate_slow = make_pill("STEAM: SLOW", HEX_COLD, PALETTE["surface_1"], HEX_COLD, size=14, height=0.34).move_to([1.62, 0.16, 0.0])

        p_mass = make_pill("\u2460 MASS DROPS (-16%)", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=15, height=0.40).move_to([-1.65, 0.20, 0.0])
        p_heat = make_pill("\u2461 LATENT HEAT OUT", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=15, height=0.40).move_to([1.65, 0.20, 0.0])
        ghost_line = DashedLine([-2.46, 2.55, 0], [-0.64, 2.55, 0], color=HEX_ICE, stroke_width=2.0, dash_length=0.10)
        less_lbl = txt("LESS TO FREEZE", size=13, color=HEX_ICE, bold=True).move_to([-1.55, 2.89, 0.0])
        heat_arrs = VGroup(*[
            Arrow([-1.95 + i * 0.40, 2.34, 0], [-1.95 + i * 0.40, 3.45, 0], buff=0, color=PALETTE["amber"], stroke_width=3.0, max_tip_length_to_length_ratio=0.22)
            for i in range(3)
        ])

        ax = make_base_axes(5.6, 2.35, [0, 10, 2], [0, 100, 25]).move_to([0.0, -1.68, 0.0])
        ax_lbl = txt("REMAINING MASS / TEMP DROP", size=12, color=PALETTE["muted"], mono=True).next_to(ax, UP, buff=0.18).align_to(ax, LEFT)
        h_curve = ax.plot(lambda t: 92.0 - 4.4 * t, x_range=[0.0, 9.6], color=HEX_HOT, stroke_width=4.0)
        c_curve = ax.plot(lambda t: 92.0 - 0.7 * t, x_range=[0.0, 9.6], color=HEX_COLD, stroke_width=3.4)
        # Both callouts point DOWN cleanly — COLD sits inside the gap above HOT; zero collision with ax_lbl!
        c_co = make_callout("COLD (SLOW)", ax.c2p(7.9, 92.0 - 0.7 * 7.9), DOWN, color=HEX_COLD, tick_len=0.18, size=13)
        h_co = make_callout("HOT (FAST)", ax.c2p(7.3, 92.0 - 4.4 * 7.3), DOWN, color=HEX_HOT_SOFT, tick_len=0.18, size=13)

        # [6.08] First up is evaporation
        self.anim(FadeIn(hot_bk, shift=UP * 0.30), FadeIn(hot_steam), run_time=0.48)
        # [8.66] In an open container
        self._at(8.66)
        self.anim(Create(lid_line), FadeIn(lid_tag, shift=DOWN * 0.14), run_time=0.40)
        # [10.22] hot water sheds steam far faster (unobstructed!)
        self._at(10.22)
        self.anim(FadeIn(cold_bk, shift=LEFT * 0.35), FadeIn(cold_steam), run_time=0.45)
        # [11.58] far faster than cold water
        self._at(11.58)
        self.anim(FadeIn(rate_fast, scale=0.88), FadeIn(rate_slow, scale=0.88), run_time=0.34)
        self.anim(Indicate(rate_fast, scale_factor=1.08, color=HEX_HOT), run_time=0.34)
        # [13.98] escaping vapor -> swap cold comparator for live MASS + TEMP gauges
        self._at(13.98)
        for m in cold_steam.get_family():
            m.clear_updaters()
        self.anim(FadeOut(cold_bk, shift=RIGHT * 0.4), FadeOut(cold_steam), FadeOut(rate_fast), FadeOut(rate_slow), FadeIn(mass_gauge, shift=LEFT * 0.25), FadeIn(temp_gauge, shift=LEFT * 0.25), run_time=0.48)
        # [15.22] removes both mass
        self._at(15.22)
        self.anim(FadeIn(p_mass, shift=UP * 0.15), hot_lv.animate.set_value(0.56), mass_vt.animate.set_value(84.0), run_time=0.78)
        # [16.92] leaving less water to freeze
        self._at(16.92)
        self.anim(Create(ghost_line), FadeIn(less_lbl, shift=UP * 0.10), Indicate(p_mass, scale_factor=1.07, color=HEX_HOT_SOFT), run_time=0.46)
        # [18.98] large amounts of latent heat
        self._at(18.98)
        self.anim(FadeIn(p_heat, shift=UP * 0.15), FadeIn(heat_arrs, shift=UP * 0.30), run_time=0.44)
        self.anim(FadeOut(heat_arrs, shift=UP * 0.30), run_time=0.42)
        # [20.80] pulling remaining liquid's temp down -> live curve + temp gauge plunges
        self._at(20.80)
        self.anim(Create(ax), FadeIn(ax_lbl), run_time=0.44)
        self.anim(Create(h_curve), temp_vt.animate.set_value(36.0), hot_lv.animate.set_value(0.49), mass_vt.animate.set_value(78.0), run_time=1.35)
        # [23.28] much more steeply -> cold gentle curve + callouts + micro-punch
        self._at(23.28)
        self.anim(Create(c_curve), FadeIn(h_co), FadeIn(c_co), run_time=0.66)
        self._punch_zoom(0.96, run_time=0.18)
        # [25.12] completion ring around both takeaway badges
        self._at(25.12)
        ring = _pulse_ring(np.array([0.0, 0.20, 0.0]), 6.55, 0.56, HEX_OK)
        self.anim(FadeIn(ring), run_time=0.18)
        self.anim(FadeOut(ring, scale=1.04), run_time=0.22)

        self.stage = VGroup(hot_bk, hot_steam, mass_gauge, temp_gauge, lid_line, lid_tag, p_mass, p_heat, ghost_line, less_lbl, ax, ax_lbl, h_curve, c_curve, h_co, c_co)
        self._at(25.74)
        self._wipe_out_stage(shift=LEFT * 0.65, run_time=0.28)

    def _s03_convection(self) -> None:
        self._swap_short_header("b03", PALETTE["cyan"])

        # Hero HOT vessel — exact flush coordinates for cool rim & surface
        # w=4.25, h=2.45, center y=2.02 -> bot_y=0.855, max_h=2.29, lv=0.84 -> liq_h=1.924, top_y=2.779
        # liquid width=4.11 -> inner edges x = +-2.055
        hot_lv = self._reg_vt(0.84)
        hot_bk, hot_refs = _make_live_beaker([0.0, 2.02, 0], 4.25, 2.45, HEX_HOT, hot_lv, border_color=HEX_HOT_SOFT)
        hot_core = RoundedRectangle(width=1.45, height=1.42, corner_radius=0.35, fill_color="#FEF08A", fill_opacity=0.26, stroke_width=0).move_to([0.0, 1.82, 0.0])
        cool_rim_l = Rectangle(width=0.22, height=1.924, fill_color=HEX_COLD, fill_opacity=0.0, stroke_width=0).move_to([-1.945, 1.817, 0.0])
        cool_rim_r = Rectangle(width=0.22, height=1.924, fill_color=HEX_COLD, fill_opacity=0.0, stroke_width=0).move_to([1.945, 1.817, 0.0])
        cool_top = Rectangle(width=4.11, height=0.20, fill_color=HEX_COLD, fill_opacity=0.0, stroke_width=0).move_to([0.0, 2.679, 0.0])

        surf_lbl = make_pill("COOL SURFACE", HEX_COLD, PALETTE["surface_1"], HEX_ICE, size=13, height=0.32).move_to([0.0, 3.56, 0.0])
        wall_l = txt("WALL", size=12, color=HEX_ICE, bold=True).move_to([-2.68, 2.02, 0.0])
        wall_r = txt("WALL", size=12, color=HEX_ICE, bold=True).move_to([2.68, 2.02, 0.0])
        dt_badge = make_pill("HIGH \u0394T DRIVE", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=15, height=0.38).move_to([0.0, 1.86, 0.0])

        hot_loops = make_convection_loops([0.0, 1.84, 0], 3.55, 1.75, "#FEF08A", strong=True)
        hot_dots = _make_convection_dots([0.0, 1.84, 0], 3.55, 1.75, "#FEF08A", speed=0.68, dots_per_loop=6, radius=0.070, opacity=0.95)
        hot_tag = make_pill("HOT: FAST CIRCULATION", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=15, height=0.36).move_to([0.0, 0.42, 0.0])

        sweep_arrs = VGroup(
            Arrow([-0.6, 1.90, 0], [-1.95, 1.90, 0], buff=0, color="#FEF08A", stroke_width=3.2, max_tip_length_to_length_ratio=0.2),
            Arrow([0.6, 1.90, 0], [1.95, 1.90, 0], buff=0, color="#FEF08A", stroke_width=3.2, max_tip_length_to_length_ratio=0.2),
            Arrow([-2.18, 1.90, 0], [-2.95, 1.90, 0], buff=0, color=HEX_ICE, stroke_width=3.0, max_tip_length_to_length_ratio=0.28),
            Arrow([2.18, 1.90, 0], [2.95, 1.90, 0], buff=0, color=HEX_ICE, stroke_width=3.0, max_tip_length_to_length_ratio=0.28),
        )

        # Lower COLD vessel (slides in at 39.16)
        cold_lv = self._reg_vt(0.84)
        cold_bk, _ = _make_live_beaker([0.0, -1.32, 0], 4.25, 2.25, HEX_COLD, cold_lv, border_color=HEX_COLD)
        cold_loops = make_convection_loops([0.0, -1.42, 0], 3.55, 1.60, "#E0F2FE", strong=False)
        cold_dots = _make_convection_dots([0.0, -1.42, 0], 3.55, 1.60, "#E0F2FE", speed=0.17, dots_per_loop=4, radius=0.056, opacity=0.72)
        cold_tag = make_pill("COLD: SLUGGISH FLOW (0.25\u00d7)", HEX_COLD, PALETTE["surface_1"], HEX_COLD, size=14, height=0.36).move_to([0.0, -2.84, 0.0])

        hotspots = VGroup(
            Dot([-0.55, 2.15, 0], radius=0.26, color="#FDE047", fill_opacity=0.76, stroke_width=0),
            Dot([0.70, 1.56, 0], radius=0.22, color="#FB923C", fill_opacity=0.76, stroke_width=0),
            Dot([0.10, 2.30, 0], radius=0.20, color="#FEF08A", fill_opacity=0.76, stroke_width=0),
        )
        even_pill = make_pill("HEAT FLATTENED OUT", HEX_OK, PALETTE["surface_1"], HEX_OK, size=14, height=0.34).move_to([0.0, 3.56, 0.0])

        # [26.06] Next is convection (full-bleed hero_alt flash covers 26.05..27.00)
        self.anim(FadeIn(hot_bk, shift=UP * 0.25), run_time=0.45)
        # [28.48] Hot water cools rapidly at the surface and walls
        self._at(28.48)
        self.anim(cool_top.animate.set_fill(opacity=0.62), cool_rim_l.animate.set_fill(opacity=0.52), cool_rim_r.animate.set_fill(opacity=0.52), run_time=0.48)
        # [30.14] surface
        self._at(30.14)
        self.anim(FadeIn(surf_lbl, shift=DOWN * 0.14), run_time=0.32)
        # [30.90] walls
        self._at(30.90)
        self.anim(FadeIn(wall_l, shift=RIGHT * 0.15), FadeIn(wall_r, shift=LEFT * 0.15), run_time=0.32)
        # [31.70] steep temperature differences
        self._at(31.70)
        self.anim(FadeIn(hot_core, scale=0.8), FadeIn(dt_badge, scale=0.82), run_time=0.45)
        self.anim(Indicate(dt_badge, scale_factor=1.10, color=PALETTE["amber"]), run_time=0.36)
        # [33.96] drive strong circulating currents
        self._at(33.96)
        self.anim(FadeOut(dt_badge), Create(hot_loops), FadeIn(hot_dots), FadeIn(hot_tag, shift=UP * 0.12), run_time=0.65)
        # [36.72] sweep heat to outer boundaries
        self._at(36.72)
        self.anim(FadeIn(sweep_arrs, shift=RIGHT * 0.08), run_time=0.40)
        self.anim(FadeOut(sweep_arrs), run_time=0.40)
        # [39.16] faster than the sluggish flow in cooler water (dim HOT leaves cleanly — NO white box!)
        self._at(39.16)
        self.anim(*_beaker_dim_anims(hot_refs, 0.42), FadeIn(cold_bk, shift=UP * 0.30), Create(cold_loops), FadeIn(cold_dots), run_time=0.56)
        # [40.26] sluggish flow — FadeIn & Indicate MUST be separate calls!
        self._at(40.26)
        self.anim(FadeIn(cold_tag, shift=UP * 0.12), run_time=0.30)
        self.anim(Indicate(cold_tag, scale_factor=1.06, color=HEX_COLD), run_time=0.34)
        # [42.40] helping flatten internal hot spots (restore HOT cleanly to 1.0 orange)
        self._at(42.40)
        self.anim(*_beaker_dim_anims(hot_refs, 1.0), FadeIn(hotspots, scale=0.7), run_time=0.45)
        self.anim(hotspots.animate.scale(2.0).set_fill(opacity=0.06), ReplacementTransform(surf_lbl, even_pill), run_time=0.90)
        # [44.74] while the water is still warm
        self._at(44.74)
        self.anim(Indicate(hot_tag, scale_factor=1.08, color=HEX_HOT), run_time=0.36)
        self._punch_zoom(0.96, run_time=0.18)
        # [46.16] completion pulse
        self._at(46.16)
        ring = _pulse_ring([0.0, 0.42, 0.0], 5.1, 0.56, HEX_OK)
        self.anim(FadeIn(ring), run_time=0.18)
        self.anim(FadeOut(ring, scale=1.05), run_time=0.22)

        self.stage = VGroup(hot_bk, hot_core, cool_rim_l, cool_rim_r, cool_top, even_pill, wall_l, wall_r, hot_loops, hot_dots, hot_tag, cold_bk, cold_loops, cold_dots, cold_tag, hotspots)
        self._at(46.96)
        self._wipe_out_stage(shift=LEFT * 0.65, run_time=0.28, wipe_hdr=True)

    def _s04_payoff(self) -> None:
        self._swap_short_header("b04", PALETTE["amber"])

        card1 = make_pill("\u2713  1. STEAM LOSS  (LESS MASS + HEAT)", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=16, height=0.52).move_to([0.0, 3.06, 0.0])
        card2 = make_pill("\u2713  2. FASTER CONVECTION  (SWEEPS HEAT)", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=16, height=0.52).move_to([0.0, 2.30, 0.0])

        # Live horizontal Freeze Race Track (bottom = -0.27)
        track_bg = make_card(6.3, 1.78, border_color=PALETTE["border"], fill_color=PALETTE["surface_0"]).move_to([0.0, 0.62, 0.0])
        track_hdr = txt("RACE TO 0\u00b0C", size=15, color=PALETTE["muted"], bold=True, mono=True).move_to([-1.85, 1.22, 0.0])
        caveat = make_pill("SOMETIMES", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=11, height=0.26).move_to([2.05, 1.22, 0.0])
        fin = DashedLine([2.35, -0.06, 0], [2.35, 1.00, 0], color=HEX_ICE, stroke_width=2.6, dash_length=0.10)
        fin_txt = txt("0\u00b0C", size=13, color=HEX_ICE, bold=True, mono=True).move_to([2.72, 0.96, 0.0])

        h_lbl = txt("HOT", size=15, color=HEX_HOT_SOFT, bold=True).move_to([-2.55, 0.78, 0.0])
        c_lbl = txt("COLD", size=15, color=HEX_COLD, bold=True).move_to([-2.55, 0.22, 0.0])

        hot_race = self._reg_vt(0.08)
        cold_race = self._reg_vt(0.08)
        h_bar = Rectangle(width=0.25, height=0.28, fill_color=HEX_HOT, fill_opacity=0.95, stroke_width=0).move_to([-1.95, 0.78, 0.0])
        c_bar = Rectangle(width=0.25, height=0.28, fill_color=HEX_COLD, fill_opacity=0.95, stroke_width=0).move_to([-1.95, 0.22, 0.0])

        def _make_bar_upd(vt, y_pos):
            def _upd(mob, _vt=vt, _y=y_pos):
                w = max(0.18, 4.30 * max(0.02, min(1.0, _vt.get_value())))
                mob.stretch_to_fit_width(w)
                mob.move_to([-2.02 + w * 0.5, _y, 0.0])
            return _upd

        h_bar.add_updater(_make_bar_upd(hot_race, 0.78))
        c_bar.add_updater(_make_bar_upd(cold_race, 0.22))

        # Mini finale cups — win_ring bottom = -1.99, win_tag centered at -2.28 (top -2.13, clean air!)
        h_lv = self._reg_vt(0.60)
        c_lv = self._reg_vt(0.68)
        mini_hot, _ = _make_live_beaker([-1.50, -1.24, 0], 1.22, 1.20, HEX_HOT, h_lv, border_color=HEX_HOT_SOFT)
        mini_steam = _attach_steam(-1.50, -0.58, 0.72, height=0.24, count=5, speed=0.95, color=HEX_HOT_SOFT, radius_base=0.038)
        mini_cold, _ = _make_live_beaker([1.50, -1.24, 0], 1.22, 1.20, HEX_COLD, c_lv, border_color=HEX_COLD, frost=True)
        win_ring = _pulse_ring([-1.50, -1.24, 0], 1.60, 1.50, HEX_OK, corner_radius=0.22)
        win_tag = make_pill("HEAD START!", HEX_OK, PALETTE["surface_1"], HEX_OK, size=13, height=0.30).move_to([-1.50, -2.28, 0.0])

        cta = make_pill("FULL BREAKDOWN LINKED \u2193", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=17, height=0.52).move_to([0.0, -2.98, 0.0])

        # [47.28] Together
        self.anim(FadeIn(track_bg, scale=0.92), FadeIn(track_hdr), FadeIn(fin), FadeIn(fin_txt), FadeIn(h_lbl), FadeIn(c_lbl), FadeIn(h_bar), FadeIn(c_bar), run_time=0.40)
        # [48.06] steam loss
        self._at(48.06)
        self.anim(FadeIn(card1, shift=RIGHT * 0.55), run_time=0.38)
        # [49.12] faster circulation
        self._at(49.12)
        self.anim(FadeIn(card2, shift=LEFT * 0.55), run_time=0.38)
        # [50.18] head start -> race animates!
        self._at(50.18)
        self.anim(FadeIn(caveat, scale=0.8), hot_race.animate.set_value(0.50), cold_race.animate.set_value(0.32), run_time=0.72)
        # [50.90] surge to finish!
        self.anim(hot_race.animate.set_value(0.98), cold_race.animate.set_value(0.74), run_time=0.95)
        # [52.86] hotter cup can sometimes beat cold
        self._at(52.86)
        self.anim(FadeIn(mini_hot, shift=UP * 0.25), FadeIn(mini_steam), FadeIn(mini_cold, shift=UP * 0.25), FadeIn(win_ring, scale=0.85), FadeIn(win_tag, shift=UP * 0.12), run_time=0.52)
        # [54.22] CTA pop + pulse
        self._at(54.22)
        self.anim(FadeIn(cta, scale=0.85), run_time=0.36)
        self.anim(cta.animate.scale(1.06), run_time=0.38, rate_func=there_and_back)
        self.anim(cta.animate.scale(1.05), run_time=0.38, rate_func=there_and_back)

        self.stage = VGroup(card1, card2, track_bg, track_hdr, caveat, fin, fin_txt, h_lbl, c_lbl, h_bar, c_bar, mini_hot, mini_steam, mini_cold, win_ring, win_tag, cta)
        self._at(self.total_dur)
        self._stop_updaters()
