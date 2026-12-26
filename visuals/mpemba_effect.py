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


class MpembaLongScene(_TimedScene):
    def construct(self) -> None:
        _setup_canvas("long")
        self.camera.background_color = PALETTE["bg"]
        self.camera.frame.set(width=14.222, height=8.0)
        self.camera.frame.move_to(ORIGIN)
        self._init_beats()
        self.add(make_bg_field())

        self.hdr = None
        self.stage = VGroup()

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

    def _clear_stage(self, bid: str, accent: str) -> None:
        new_hdr = make_header(self.b[bid]["title"], self.b[bid]["subtitle"], accent=accent)
        anims = [FadeIn(new_hdr, shift=DOWN * 0.10)]
        if self.hdr is not None:
            anims.append(FadeOut(self.hdr, shift=UP * 0.14))
        if len(self.stage) > 0:
            anims.append(FadeOut(self.stage))
        self.anim(*anims, run_time=0.35)
        self.hdr = new_hdr
        self.stage = VGroup()

    def _b01_paradox(self) -> None:
        self.hdr = make_header(self.b["b01"]["title"], self.b["b01"]["subtitle"], accent=HEX_HOT)
        hot = make_beaker([-2.8, 0.1, 0], w=2.1, h=2.7, fill_color=HEX_HOT, fill_frac=0.68, border_color=HEX_HOT_SOFT, label="HOT WATER", temp_label="90\u00b0C", steam=True)
        cold = make_beaker([2.8, 0.1, 0], w=2.1, h=2.7, fill_color=HEX_COLD, fill_frac=0.68, border_color=HEX_COLD, label="COLD WATER", temp_label="10\u00b0C", frost=True)
        vs = txt("VS", size=34, color=PALETTE["text"], bold=True).move_to([0, 0.25, 0])
        badge = make_pill("FREEZER  -18\u00b0C", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=18, height=0.46).move_to([0, -2.15, 0])
        self.anim(FadeIn(self.hdr, shift=DOWN * 0.12), FadeIn(hot, shift=RIGHT * 0.25), FadeIn(cold, shift=LEFT * 0.25), run_time=0.80)
        self.anim(FadeIn(vs, scale=0.8), FadeIn(badge, shift=UP * 0.14), run_time=0.50)
        self.anim(hot[-3].animate.shift(UP * 0.18), run_time=0.65, rate_func=there_and_back)
        self.stage = VGroup(hot, cold, vs, badge)
        self.sync_to(self._beat_end("b01"))

    def _b02_promise(self) -> None:
        self._clear_stage("b02", PALETTE["cyan"])
        div = DashedLine([0, -2.0, 0], [0, 2.0, 0], color=PALETTE["border"], stroke_width=2.0)
        l_card = make_card(4.6, 3.2, border_color=PALETTE["amber"])
        l_card.move_to([-3.2, 0.0, 0])
        l_grp = VGroup(
            txt("~350 BCE", size=38, color=PALETTE["amber"], bold=True, mono=True),
            txt("Aristotle's observation", size=20, color=PALETTE["text"]),
            txt("More than 2,300 years ago", size=16, color=PALETTE["muted"]),
        ).arrange(DOWN, buff=0.22).move_to(l_card.get_center())

        r_card = make_card(4.6, 3.2, border_color=PALETTE["cyan"])
        r_card.move_to([3.2, 0.0, 0])
        r_grp = VGroup(
            txt("MODERN LABS", size=30, color=PALETTE["cyan"], bold=True, mono=True),
            txt("4 competing mechanisms", size=20, color=PALETTE["text"]),
            txt("Controlled tests vs analogs", size=16, color=PALETTE["muted"]),
        ).arrange(DOWN, buff=0.22).move_to(r_card.get_center())

        q_glow = make_glow([0, 0, 0], 0.56, PALETTE["amber"], core_opacity=0.35)
        q_ring = Circle(radius=0.55, fill_color=PALETTE["surface_1"], fill_opacity=0.95, stroke_color=PALETTE["amber"], stroke_width=3.2)
        q_txt = txt("?", size=42, color=PALETTE["amber"], bold=True)
        q_badge = VGroup(q_glow, q_ring, q_txt)

        self.anim(Create(div), FadeIn(l_card), FadeIn(l_grp, shift=UP * 0.12), FadeIn(r_card), FadeIn(r_grp, shift=UP * 0.12), run_time=0.80)
        self.anim(GrowFromCenter(q_badge), run_time=0.50)
        self.stage = VGroup(div, l_card, l_grp, r_card, r_grp, q_badge)
        self.sync_to(self._beat_end("b02"))

    def _b03_kitchen_myth(self) -> None:
        self._clear_stage("b03", PALETTE["amber"])
        pot = make_beaker([-3.0, 0.15, 0], w=2.2, h=1.8, fill_color=HEX_HOT, fill_frac=0.72, border_color=HEX_HOT_SOFT, label="HOT LIQUID", temp_label="BOILING", steam=True)
        arrow = Arrow(np.array([-1.35, 0.15, 0.0]), np.array([0.45, 0.15, 0.0]), buff=0.0, color=PALETTE["amber"], stroke_width=3.6, max_tip_length_to_length_ratio=0.18)
        tray_bg = make_card(4.2, 2.3, border_color=HEX_COLD).move_to([2.9, 0.15, 0])
        cells = VGroup(*[
            Rectangle(width=0.78, height=0.72, fill_color=HEX_COLD, fill_opacity=0.45, stroke_color=HEX_ICE, stroke_width=2.0)
            for _ in range(8)
        ]).arrange_in_grid(rows=2, cols=4, buff=0.14).move_to(tray_bg.get_center())
        tray_lbl = txt("HOME ICE TRAY", size=18, color=HEX_COLD, bold=True).next_to(tray_bg, DOWN, buff=0.18)
        myth_pill = make_pill("VIRAL KITCHEN SHORTCUT?", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=19, height=0.48).move_to([0, -2.05, 0])

        self.anim(FadeIn(pot, shift=RIGHT * 0.2), Create(arrow), FadeIn(tray_bg), FadeIn(cells), FadeIn(tray_lbl), run_time=0.85)
        self.anim(FadeIn(myth_pill, shift=UP * 0.14), run_time=0.45)
        self.stage = VGroup(pot, arrow, tray_bg, cells, tray_lbl, myth_pill)
        self.sync_to(self._beat_end("b03"))

    def _b04_skepticism(self) -> None:
        self._clear_stage("b04", PALETTE["red"])
        ax = make_base_axes(8.4, 4.1, [0, 10, 2], [0, 100, 20]).move_to([-1.2, -0.15, 0])
        x_lbl = txt("Time", size=17, color=PALETTE["muted"]).next_to(ax.x_axis, DOWN, buff=0.18)
        y_lbl = txt("Temp", size=17, color=PALETTE["muted"]).next_to(ax.y_axis, LEFT, buff=0.18)

        hot_curve = ax.plot(lambda t: 90.0 * np.exp(-0.22 * t), x_range=[0.0, 9.8], color=HEX_HOT, stroke_width=3.6)
        cold_curve = ax.plot(lambda t: 25.0 * np.exp(-0.22 * t), x_range=[0.0, 9.8], color=HEX_COLD, stroke_width=3.6)
        # Crossing point where hot equals cold's starting temp (25 C)
        t_cross = float(-np.log(25.0 / 90.0) / 0.22)
        t0_line = DashedLine(ax.c2p(0, 25), ax.c2p(t_cross, 25), color=HEX_COLD, stroke_width=2.0, stroke_opacity=0.65)
        cross_co = make_callout("MUST COOL HERE FIRST", ax.c2p(t_cross, 25), UR, color=HEX_HOT_SOFT, tick_len=0.55, size=16)

        flags = VGroup(
            make_pill("UNEVEN SHELF", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=15, height=0.44),
            make_pill("LEAKY LID", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=15, height=0.44),
            make_pill("SENSOR DRIFT", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=15, height=0.44),
        ).arrange(DOWN, buff=0.30).move_to([4.5, 0.0, 0])

        self.anim(Create(ax), FadeIn(x_lbl), FadeIn(y_lbl), Create(cold_curve), Create(hot_curve), run_time=1.0)
        self.anim(Create(t0_line), FadeIn(cross_co), run_time=0.65)
        self.anim(FadeIn(flags[0], shift=LEFT * 0.15), run_time=0.35)
        self.anim(FadeIn(flags[1], shift=LEFT * 0.15), run_time=0.35)
        self.anim(FadeIn(flags[2], shift=LEFT * 0.15), run_time=0.35)
        self.stage = VGroup(ax, x_lbl, y_lbl, hot_curve, cold_curve, t0_line, cross_co, flags)
        self.sync_to(self._beat_end("b04"))

    def _b05_evaporation(self) -> None:
        self._clear_stage("b05", HEX_HOT)
        bk = make_beaker([-3.7, -0.25, 0], w=2.3, h=2.7, fill_color=HEX_HOT, fill_frac=0.60, border_color=HEX_HOT_SOFT, label="OPEN HOT BEAKER", temp_label="STEAMING", steam=True)
        ev_arr = CurvedArrow(np.array([-2.2, 1.4, 0.0]), np.array([-0.9, 1.8, 0.0]), angle=-0.25, color=HEX_HOT_SOFT, stroke_width=2.8, tip_length=0.16)
        ev_lbl = txt("MASS LOSS +\nLATENT HEAT", size=17, color=HEX_HOT_SOFT, bold=True).next_to(ev_arr, RIGHT, buff=0.15)

        ax = make_base_axes(5.8, 3.6, [0, 10, 2], [0, 100, 25]).move_to([2.9, -0.35, 0])
        xl = txt("Time", size=16, color=PALETTE["muted"]).next_to(ax.x_axis, DOWN, buff=0.16)
        yl = txt("Mass", size=16, color=PALETTE["muted"]).next_to(ax.y_axis, LEFT, buff=0.14)
        c_mass = ax.plot(lambda t: 95.0 - 0.6 * t, x_range=[0.0, 9.8], color=HEX_COLD, stroke_width=3.2)
        h_mass = ax.plot(lambda t: 95.0 - 3.6 * t, x_range=[0.0, 9.8], color=HEX_HOT, stroke_width=3.6)
        co_h = make_callout("HOT (-STEAM)", ax.c2p(8.2, 95.0 - 3.6 * 8.2), DR, color=HEX_HOT, tick_len=0.35, size=15)
        co_c = make_callout("COLD", ax.c2p(8.2, 95.0 - 0.6 * 8.2), UR, color=HEX_COLD, tick_len=0.30, size=15)
        pill = make_pill("LESS WATER TO FREEZE + FASTER COOLING", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=16, height=0.46).move_to([0.0, -2.60, 0])

        self.anim(FadeIn(bk, shift=RIGHT * 0.2), Create(ev_arr), FadeIn(ev_lbl), run_time=0.80)
        self.anim(Create(ax), FadeIn(xl), FadeIn(yl), Create(c_mass), Create(h_mass), run_time=0.95)
        self.anim(FadeIn(co_h), FadeIn(co_c), FadeIn(pill, shift=UP * 0.12), run_time=0.55)
        self.stage = VGroup(bk, ev_arr, ev_lbl, ax, xl, yl, c_mass, h_mass, co_h, co_c, pill)
        self.sync_to(self._beat_end("b05"))

    def _b06_convection(self) -> None:
        self._clear_stage("b06", PALETTE["cyan"])
        hot_bk = make_beaker([-3.1, 0.05, 0], w=2.9, h=3.0, fill_color=HEX_HOT, fill_frac=0.78, border_color=HEX_HOT_SOFT, label="HOT: STRONG CURRENTS")
        hot_loops = make_convection_loops([-3.1, -0.15, 0], 2.5, 2.2, "#FEF08A", strong=True)
        cold_bk = make_beaker([3.1, 0.05, 0], w=2.9, h=3.0, fill_color=HEX_COLD, fill_frac=0.78, border_color=HEX_COLD, label="COLD: SLUGGISH FLOW")
        cold_loops = make_convection_loops([3.1, -0.15, 0], 2.5, 2.2, "#E0F2FE", strong=False)
        note = make_pill("HEAT MOVES FASTER TO COLD WALLS", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=17, height=0.46).move_to([0.0, -2.55, 0])

        self.anim(FadeIn(hot_bk), FadeIn(cold_bk), run_time=0.60)
        self.anim(Create(hot_loops), Create(cold_loops), run_time=0.95)
        self.anim(FadeIn(note, shift=UP * 0.12), run_time=0.40)
        self.anim(hot_loops.animate.scale(1.06), run_time=0.55, rate_func=there_and_back)
        self.stage = VGroup(hot_bk, hot_loops, cold_bk, cold_loops, note)
        self.sync_to(self._beat_end("b06"))

    def _b07_dissolved_gases(self) -> None:
        self._clear_stage("b07", HEX_SLATE)
        pre = make_beaker([-3.2, 0.10, 0], w=2.6, h=2.8, fill_color=HEX_HOT, fill_frac=0.72, border_color=HEX_HOT_SOFT, label="PRE-HEATED (LOW GAS)", bubbles=4)
        tap = make_beaker([3.2, 0.10, 0], w=2.6, h=2.8, fill_color=HEX_COLD, fill_frac=0.72, border_color=HEX_COLD, label="COLD TAP (HIGH GAS)", bubbles=22)
        badge = make_pill("MIXED EFFECT", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=20, height=0.52).move_to([0.0, 0.20, 0])
        sub = txt("Labs disagree whether fewer bubbles\nspeed up or delay freezing", size=17, color=PALETTE["muted"]).move_to([0.0, -2.45, 0])

        self.anim(FadeIn(pre, shift=RIGHT * 0.2), FadeIn(tap, shift=LEFT * 0.2), run_time=0.80)
        self.anim(GrowFromCenter(badge), FadeIn(sub, shift=UP * 0.10), run_time=0.55)
        self.stage = VGroup(pre, tap, badge, sub)
        self.sync_to(self._beat_end("b07"))

    def _b08_supercooling(self) -> None:
        self._clear_stage("b08", HEX_ICE)
        ax = make_base_axes(9.2, 4.3, [0, 10, 2], [-8, 8, 4]).move_to([0.0, -0.20, 0])
        zero_line = DashedLine(ax.c2p(0, 0), ax.c2p(10, 0), color=HEX_ICE, stroke_width=2.0, stroke_opacity=0.75)
        z_lbl = txt("0\u00b0C FREEZING", size=15, color=HEX_ICE, mono=True).next_to(zero_line, RIGHT, buff=0.14)

        # Hot nucleates shallower (-2 C) around t=4.2 and plateaus at 0 C
        def hot_fn(t: float) -> float:
            if t < 4.2:
                return 7.0 - 9.0 * (t / 4.2)
            if t < 4.7:
                return -2.0 + 2.0 * ((t - 4.2) / 0.5)
            return 0.0

        # Cold supercools deeper (-6 C) around t=6.8 before snapping up
        def cold_fn(t: float) -> float:
            if t < 6.8:
                return 4.5 - 10.5 * (t / 6.8)
            if t < 7.3:
                return -6.0 + 6.0 * ((t - 6.8) / 0.5)
            return 0.0

        h_plot = ax.plot(hot_fn, x_range=[0.0, 9.8, 0.08], color=HEX_HOT, stroke_width=3.6)
        c_plot = ax.plot(cold_fn, x_range=[0.0, 9.8, 0.08], color=HEX_COLD, stroke_width=3.6)
        h_co = make_callout("EARLY FREEZE (-2\u00b0C)", ax.c2p(4.2, -2.0), UL, color=HEX_HOT_SOFT, tick_len=0.55, size=15)
        c_co = make_callout("DEEPER SUPERCOOL (-6\u00b0C)", ax.c2p(6.8, -6.0), RIGHT, color=HEX_COLD, tick_len=0.45, size=15)

        self.anim(Create(ax), Create(zero_line), FadeIn(z_lbl), run_time=0.65)
        self.anim(Create(h_plot), Create(c_plot), run_time=1.20)
        self.anim(FadeIn(h_co), FadeIn(c_co), run_time=0.55)
        self.stage = VGroup(ax, zero_line, z_lbl, h_plot, c_plot, h_co, c_co)
        self.sync_to(self._beat_end("b08"))

    def _b09_history(self) -> None:
        self._clear_stage("b09", PALETTE["amber"])
        rail = Line([-5.6, 0.0, 0.0], [5.6, 0.0, 0.0], stroke_color=PALETTE["cyan"], stroke_width=3.6)
        items = [
            (-4.6, "~350 BCE", "Aristotle\nNoted effect", UP),
            (-1.6, "1620 / 1637", "Bacon & Descartes\nEchoed stories", DOWN),
            (1.6, "1963", "Erasto Mpemba\nIce-cream mix", UP),
            (4.6, "1969", "Mpemba & Osborne\nPublished paper", DOWN),
        ]
        nodes = VGroup()
        labels = VGroup()
        for x, yr, desc, direction in items:
            dot = Dot([x, 0.0, 0.0], radius=0.14, color=PALETTE["amber"], fill_opacity=1.0)
            tick = Line([x, 0.0, 0.0], [x, 0.52 if np.allclose(direction, UP) else -0.52, 0.0], stroke_color=PALETTE["muted"], stroke_width=2.0)
            box = VGroup(
                txt(yr, size=22, color=PALETTE["amber"], bold=True, mono=True),
                txt(desc, size=17, color=PALETTE["text"]),
            ).arrange(DOWN, buff=0.10).next_to(tick, direction, buff=0.14)
            nodes.add(VGroup(dot, tick))
            labels.add(box)

        self.anim(Create(rail), run_time=0.60)
        for i in range(len(items)):
            self.anim(GrowFromCenter(nodes[i]), FadeIn(labels[i], shift=UP * 0.08), run_time=0.42)
        self.stage = VGroup(rail, nodes, labels)
        self.sync_to(self._beat_end("b09"))

    def _b10_modern_studies(self) -> None:
        self._clear_stage("b10", PALETTE["cyan"])
        lc = make_card(5.3, 3.6, border_color=PALETTE["red"]).move_to([-3.2, -0.15, 0])
        lh = make_hatch(lc, spacing=0.45, color="#475569", opacity=0.18)
        lt = VGroup(
            txt("2016", size=40, color=PALETTE["red"], bold=True, mono=True),
            txt("Burridge & Linden", size=24, color=PALETTE["text"], bold=True),
            txt("Tightly controlled water samples", size=18, color=PALETTE["muted"]),
            make_pill("NO REPEATABLE EFFECT", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=16, height=0.46),
        ).arrange(DOWN, buff=0.28).move_to(lc.get_center())

        rc = make_card(5.3, 3.6, border_color=PALETTE["cyan"]).move_to([3.2, -0.15, 0])
        rh = make_hatch(rc, spacing=0.45, color="#0284C7", opacity=0.14)
        rt = VGroup(
            txt("2020", size=40, color=PALETTE["cyan"], bold=True, mono=True),
            txt("Laser-Trap Microbeads", size=24, color=PALETTE["text"], bold=True),
            txt("Controlled microscopic analog", size=18, color=PALETTE["muted"]),
            make_pill("REPEATABLE ANALOG", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=16, height=0.46),
        ).arrange(DOWN, buff=0.28).move_to(rc.get_center())

        self.anim(FadeIn(lc), FadeIn(lh), FadeIn(lt, shift=UP * 0.12), run_time=0.70)
        self.anim(FadeIn(rc), FadeIn(rh), FadeIn(rt, shift=UP * 0.12), run_time=0.70)
        self.stage = VGroup(lc, lh, lt, rc, rh, rt)
        self.sync_to(self._beat_end("b10"))

    def _b11_interplay(self) -> None:
        self._clear_stage("b11", PALETTE["amber"])
        hub = make_pill("FREEZING TIME", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=22, height=0.62).move_to([0.0, 0.25, 0.0])
        specs = [
            ([-4.0, 1.35, 0], "EVAPORATION", HEX_HOT),
            ([4.0, 1.35, 0], "CONVECTION", PALETTE["cyan"]),
            ([-4.0, -0.85, 0], "DISSOLVED GASES", HEX_SLATE),
            ([4.0, -0.85, 0], "SUPERCOOLING", HEX_ICE),
        ]
        spokes = VGroup()
        nodes = VGroup()
        for pos, name, col in specs:
            nd = make_pill(name, col, PALETTE["surface_0"], col, size=17, height=0.50).move_to(pos)
            ln = Line(nd.get_center(), hub.get_center(), stroke_color=col, stroke_width=2.4, stroke_opacity=0.65)
            spokes.add(ln)
            nodes.add(nd)

        vars_bar = VGroup(
            make_pill("CUP SHAPE", PALETTE["border"], PALETTE["surface_1"], PALETTE["muted"], size=14, height=0.38),
            make_pill("LID", PALETTE["border"], PALETTE["surface_1"], PALETTE["muted"], size=14, height=0.38),
            make_pill("PURITY", PALETTE["border"], PALETTE["surface_1"], PALETTE["muted"], size=14, height=0.38),
            make_pill("AIRFLOW", PALETTE["border"], PALETTE["surface_1"], PALETTE["muted"], size=14, height=0.38),
        ).arrange(RIGHT, buff=0.34).move_to([0.0, -2.55, 0.0])

        self.anim(GrowFromCenter(hub), run_time=0.45)
        self.anim(Create(spokes), FadeIn(nodes), run_time=0.75)
        self.anim(FadeIn(vars_bar, shift=UP * 0.14), run_time=0.50)
        self.stage = VGroup(spokes, nodes, hub, vars_bar)
        self.sync_to(self._beat_end("b11"))

    def _b12_answer_hook(self) -> None:
        self._clear_stage("b12", HEX_OK)
        q = txt("DOES HOT BEAT COLD?", size=46, color=PALETTE["text"], bold=True).move_to([0.0, 0.85, 0.0])
        ans = make_pill("ONLY IN EDGE CASES", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=26, height=0.68).move_to([0.0, -0.15, 0.0])
        checks = VGroup(
            txt("\u2022 Open container", size=19, color=PALETTE["muted"]),
            txt("\u2022 Strong convection", size=19, color=PALETTE["muted"]),
            txt("\u2022 Gas difference", size=19, color=PALETTE["muted"]),
            txt("\u2022 Early nucleation", size=19, color=PALETTE["muted"]),
        ).arrange_in_grid(rows=2, cols=2, buff=(0.95, 0.25), aligned_edge=LEFT).move_to([0.0, -1.65, 0.0])

        self.anim(FadeIn(q, scale=0.92), run_time=0.55)
        self.anim(FadeIn(ans, shift=UP * 0.15), run_time=0.50)
        self.anim(FadeIn(checks, shift=UP * 0.12), run_time=0.55)
        self.stage = VGroup(q, ans, checks)
        self.sync_to(self._beat_end("b12"))

    def _b13_takeaway(self) -> None:
        self._clear_stage("b13", PALETTE["cyan"])
        lc = make_card(5.3, 3.0, border_color=HEX_COLD).move_to([-3.2, 0.15, 0])
        lt = VGroup(
            txt("COVERED HOME TRAY", size=20, color=HEX_COLD, bold=True),
            txt("COLD WINS", size=34, color=PALETTE["text"], bold=True),
            txt("Starts closer to 0\u00b0C\nMinimal steam loss", size=18, color=PALETTE["muted"]),
        ).arrange(DOWN, buff=0.22).move_to(lc.get_center())

        rc = make_card(5.3, 3.0, border_color=HEX_HOT).move_to([3.2, 0.15, 0])
        rt = VGroup(
            txt("OPEN EDGE CASE", size=20, color=HEX_HOT_SOFT, bold=True),
            txt("HOT CAN WIN", size=34, color=PALETTE["text"], bold=True),
            txt("Evaporation + convection\n+ lucky nucleation align", size=18, color=PALETTE["muted"]),
        ).arrange(DOWN, buff=0.22).move_to(rc.get_center())

        brand = VGroup(
            txt("ILM DECODE", size=28, color=PALETTE["cyan"], bold=True, mono=True),
            txt("Simple questions. Real physics.", size=17, color=PALETTE["muted"]),
        ).arrange(DOWN, buff=0.06).move_to([0.0, -2.25, 0.0])

        self.anim(FadeIn(lc), FadeIn(lt), FadeIn(rc), FadeIn(rt), run_time=0.80)
        self.anim(FadeIn(brand, shift=UP * 0.14), run_time=0.55)
        self.stage = VGroup(lc, lt, rc, rt, brand)
        self.sync_to(self._beat_end("b13"))


class MpembaShortScene(_TimedScene):
    """9:16 vertical Short (1080x1920, frame 8.0 x 14.222). Content sits safely above bottom caption band."""

    def construct(self) -> None:
        _setup_canvas("short")
        self.camera.background_color = PALETTE["bg"]
        self.camera.frame.set(width=8.0, height=14.222)
        self.camera.frame.move_to(ORIGIN)
        self._init_beats()
        self.add(make_bg_field_vertical())

        self.hdr = None
        self.stage = VGroup()

        self._s01_hook()
        self._s02_evaporation()
        self._s03_convection()
        self._s04_payoff()

    def _clear_vertical(self, bid: str, accent: str) -> None:
        new_hdr = make_header_vertical(self.b[bid]["title"], self.b[bid]["subtitle"], accent=accent)
        anims = [FadeIn(new_hdr, shift=DOWN * 0.10)]
        if self.hdr is not None:
            anims.append(FadeOut(self.hdr, shift=UP * 0.14))
        if len(self.stage) > 0:
            anims.append(FadeOut(self.stage))
        self.anim(*anims, run_time=0.32)
        self.hdr = new_hdr
        self.stage = VGroup()

    def _s01_hook(self) -> None:
        t1 = txt("HOT WATER", size=44, color=HEX_HOT_SOFT, bold=True).move_to([0.0, 4.35, 0.0])
        t2 = txt("FREEZES FASTER?", size=38, color=PALETTE["text"], bold=True).move_to([0.0, 3.60, 0.0])
        hot = make_beaker([-1.65, 0.70, 0], w=2.0, h=2.5, fill_color=HEX_HOT, fill_frac=0.68, border_color=HEX_HOT_SOFT, label="HOT", temp_label="90\u00b0C", steam=True)
        cold = make_beaker([1.65, 0.70, 0], w=2.0, h=2.5, fill_color=HEX_COLD, fill_frac=0.68, border_color=HEX_COLD, label="COLD", temp_label="10\u00b0C", frost=True)
        pill = make_pill("EVEN WITH FURTHER TO COOL", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=17, height=0.50).move_to([0.0, -1.75, 0.0])

        self.anim(FadeIn(t1, shift=DOWN * 0.15), FadeIn(t2, shift=DOWN * 0.12), run_time=0.55)
        self.anim(FadeIn(hot, shift=RIGHT * 0.2), FadeIn(cold, shift=LEFT * 0.2), run_time=0.65)
        self.anim(FadeIn(pill, shift=UP * 0.14), run_time=0.40)
        self.stage = VGroup(t1, t2, hot, cold, pill)
        self.sync_to(self._beat_end("b01"))

    def _s02_evaporation(self) -> None:
        self._clear_vertical("b02", HEX_HOT)
        bk = make_beaker([0.0, 2.05, 0], w=2.5, h=2.6, fill_color=HEX_HOT, fill_frac=0.62, border_color=HEX_HOT_SOFT, temp_label="STEAM", steam=True)
        lbl = txt("MASS LOSS + LATENT HEAT", size=19, color=HEX_HOT_SOFT, bold=True).move_to([0.0, 0.15, 0.0])
        ax = make_base_axes(5.8, 2.8, [0, 10, 2], [0, 100, 25]).move_to([0.0, -1.75, 0.0])
        c_mass = ax.plot(lambda t: 95.0 - 0.6 * t, x_range=[0.0, 9.8], color=HEX_COLD, stroke_width=3.2)
        h_mass = ax.plot(lambda t: 95.0 - 3.6 * t, x_range=[0.0, 9.8], color=HEX_HOT, stroke_width=3.6)
        c_co = make_callout("COLD", ax.c2p(8.2, 95.0 - 0.6 * 8.2), UP, color=HEX_COLD, tick_len=0.25, size=15)
        h_co = make_callout("HOT", ax.c2p(8.2, 95.0 - 3.6 * 8.2), DOWN, color=HEX_HOT_SOFT, tick_len=0.25, size=15)

        self.anim(FadeIn(bk, shift=DOWN * 0.15), FadeIn(lbl), run_time=0.60)
        self.anim(Create(ax), Create(c_mass), Create(h_mass), FadeIn(c_co), FadeIn(h_co), run_time=0.95)
        self.stage = VGroup(bk, lbl, ax, c_mass, h_mass, c_co, h_co)
        self.sync_to(self._beat_end("b02"))

    def _s03_convection(self) -> None:
        self._clear_vertical("b03", PALETTE["cyan"])
        hot_bk = make_beaker([0.0, 2.25, 0], w=3.2, h=2.55, fill_color=HEX_HOT, fill_frac=0.78, border_color=HEX_HOT_SOFT, label="HOT: STRONG CURRENTS")
        hot_loops = make_convection_loops([0.0, 2.10, 0], 2.7, 1.9, "#FEF08A", strong=True)
        cold_bk = make_beaker([0.0, -1.55, 0], w=3.2, h=2.55, fill_color=HEX_COLD, fill_frac=0.78, border_color=HEX_COLD, label="COLD: SLUGGISH FLOW")
        cold_loops = make_convection_loops([0.0, -1.70, 0], 2.7, 1.9, "#E0F2FE", strong=False)

        self.anim(FadeIn(hot_bk), Create(hot_loops), run_time=0.80)
        self.anim(FadeIn(cold_bk), Create(cold_loops), run_time=0.80)
        self.anim(hot_loops.animate.scale(1.06), run_time=0.55, rate_func=there_and_back)
        self.stage = VGroup(hot_bk, hot_loops, cold_bk, cold_loops)
        self.sync_to(self._beat_end("b03"))

    def _s04_payoff(self) -> None:
        self._clear_vertical("b04", PALETTE["amber"])
        hot = make_beaker([-1.55, 1.90, 0], w=1.85, h=2.2, fill_color=HEX_HOT, fill_frac=0.66, border_color=HEX_HOT_SOFT, steam=True, temp_label="90\u00b0C")
        cold = make_beaker([1.55, 1.90, 0], w=1.85, h=2.2, fill_color=HEX_COLD, fill_frac=0.66, border_color=HEX_COLD, frost=True, temp_label="10\u00b0C")
        b1 = make_pill("STEAM LOSS", HEX_HOT, PALETTE["surface_1"], HEX_HOT_SOFT, size=18, height=0.46)
        b2 = make_pill("FASTER CONVECTION", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=18, height=0.46)
        stack = VGroup(b1, b2).arrange(DOWN, buff=0.26).move_to([0.0, -0.35, 0.0])
        cta = make_pill("FULL BREAKDOWN LINKED BELOW", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=17, height=0.52).move_to([0.0, -1.95, 0.0])

        self.anim(FadeIn(hot), FadeIn(cold), run_time=0.60)
        self.anim(FadeIn(stack, shift=UP * 0.14), run_time=0.55)
        self.anim(FadeIn(cta, scale=0.92), run_time=0.45)
        self.stage = VGroup(hot, cold, stack, cta)
        self.sync_to(self._beat_end("b04"))
