import json
import os
import sys
from pathlib import Path

import numpy as np
from manim import (
    Arc,
    Arrow,
    Circle,
    Create,
    DashedLine,
    DL,
    Dot,
    DOWN,
    DR,
    FadeIn,
    FadeOut,
    GrowFromCenter,
    LEFT,
    Line,
    MovingCameraScene,
    ORIGIN,
    PI,
    Polygon,
    Rectangle,
    RIGHT,
    RoundedRectangle,
    Transform,
    UL,
    UP,
    UR,
    ValueTracker,
    VGroup,
    VMobject,
    always_redraw,
    linear,
    smooth,
    there_and_back,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ilm_theme import (
    PALETTE,
    make_bg_field,
    make_callout,
    make_depth_box,
    make_glow,
    make_hatch,
    make_pill,
    txt,
)

BEATS_PATH = Path(
    os.environ.get("BEATS_JSON", "episodes/002-why-plane-windows-are-round.beats.json")
)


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


def make_soda_can(center) -> VGroup:
    body = RoundedRectangle(
        corner_radius=0.14, width=1.45, height=2.25,
        fill_color="#1D4ED8", fill_opacity=0.88,
        stroke_color=PALETTE["cyan"], stroke_width=2.6,
    )
    rim_t = RoundedRectangle(
        corner_radius=0.06, width=1.30, height=0.22,
        fill_color="#94A3B8", fill_opacity=0.95, stroke_color="#E2E8F0", stroke_width=1.4,
    ).next_to(body, UP, buff=-0.06)
    rim_b = RoundedRectangle(
        corner_radius=0.06, width=1.28, height=0.16,
        fill_color="#64748B", fill_opacity=0.9, stroke_width=0,
    ).next_to(body, DOWN, buff=-0.06)
    band = Rectangle(
        width=1.41, height=0.55, fill_color=PALETTE["amber"], fill_opacity=0.22, stroke_width=0
    )
    lbl = txt("SODA\nCAN", size=20, color=PALETTE["text"], bold=True).move_to(body.get_center() + UP * 0.05)
    dots = VGroup(*[
        Dot(body.get_center() + np.array([dx, dy, 0]), radius=0.045, color=PALETTE["amber"], fill_opacity=0.85)
        for dx, dy in [(-0.42, 0.72), (0.38, 0.65), (-0.45, -0.62), (0.44, -0.58), (0.0, 0.78), (-0.12, -0.78)]
    ])
    arrows = VGroup(
        Arrow(body.get_left() + LEFT * 0.05, body.get_left() + LEFT * 0.50, buff=0, color=PALETTE["amber"], stroke_width=3.2, max_tip_length_to_length_ratio=0.35),
        Arrow(body.get_right() + RIGHT * 0.05, body.get_right() + RIGHT * 0.50, buff=0, color=PALETTE["amber"], stroke_width=3.2, max_tip_length_to_length_ratio=0.35),
        Arrow(rim_t.get_top() + UP * 0.04, rim_t.get_top() + UP * 0.44, buff=0, color=PALETTE["amber"], stroke_width=3.2, max_tip_length_to_length_ratio=0.35),
    )
    tag = txt("HIGHER PSI • TINY AREA", size=16, color=PALETTE["amber"], bold=True, mono=True).next_to(body, DOWN, buff=0.30)
    return VGroup(body, band, rim_t, rim_b, lbl, dots, arrows, tag).move_to(center)


def make_tray_window(center) -> VGroup:
    frame = make_depth_box(
        width=3.65, height=2.25, fill=PALETTE["surface_1"], stroke=PALETTE["cyan"],
        fill_opacity=0.92, stroke_width=3.0, corner_radius=0.34,
    )
    glass = RoundedRectangle(
        corner_radius=0.26, width=3.20, height=1.80,
        fill_color="#0C4A6E", fill_opacity=0.65,
        stroke_color="#7DD3FC", stroke_width=1.8,
    )
    sheen1 = Line([-0.9, -0.65, 0], [0.1, 0.65, 0], stroke_color="#E0F2FE", stroke_opacity=0.22, stroke_width=12)
    sheen2 = Line([-0.3, -0.65, 0], [0.55, 0.65, 0], stroke_color="#E0F2FE", stroke_opacity=0.14, stroke_width=6)
    lbl = txt("TRAY-SIZED\nWINDOW", size=21, color=PALETTE["text"], bold=True)
    # Distributed outward load arrows
    arrs = VGroup()
    for dx in (-1.15, -0.38, 0.38, 1.15):
        arrs.add(Arrow([dx, 1.05, 0], [dx, 1.50, 0], buff=0, color=PALETTE["cyan"], stroke_width=2.8, max_tip_length_to_length_ratio=0.36))
        arrs.add(Arrow([dx, -1.05, 0], [dx, -1.50, 0], buff=0, color=PALETTE["cyan"], stroke_width=2.8, max_tip_length_to_length_ratio=0.36))
    for dy in (-0.52, 0.52):
        arrs.add(Arrow([-1.72, dy, 0], [-2.18, dy, 0], buff=0, color=PALETTE["cyan"], stroke_width=2.8, max_tip_length_to_length_ratio=0.36))
        arrs.add(Arrow([1.72, dy, 0], [2.18, dy, 0], buff=0, color=PALETTE["cyan"], stroke_width=2.8, max_tip_length_to_length_ratio=0.36))
    tag = txt("~8 PSI \u0394P • HUGE AREA = BIG FORCE", size=16, color=PALETTE["cyan"], bold=True, mono=True).next_to(frame, DOWN, buff=0.58)
    return VGroup(frame, glass, sheen1, sheen2, lbl, arrs, tag).move_to(center)


def _cutout_half_height(dx: float, hw: float, hh: float, r: float) -> float:
    adx = abs(dx)
    if adx >= hw:
        return 0.0
    if r <= 0.01 or adx <= hw - r:
        return hh
    cx_r = hw - r
    cy_r = hh - r
    inner = max(0.0, r * r - (adx - cx_r) ** 2)
    return cy_r + float(np.sqrt(inner))


def make_stress_panel(
    center,
    plate_w: float,
    plate_h: float,
    hole_w: float,
    hole_h: float,
    *,
    rounded: bool = False,
    n_per_side: int = 5,
    label: str = "",
) -> tuple[VGroup, VGroup, VGroup]:
    cx, cy, _ = np.array(center, dtype=float)
    hw, hh = hole_w / 2.0, hole_h / 2.0
    r = (min(hw, hh) * 0.80) if rounded else 0.04

    outer_rect = Rectangle(
        width=plate_w, height=plate_h,
        fill_color=PALETTE["surface_0"], fill_opacity=0.92,
        stroke_color=PALETTE["border"], stroke_width=2.2,
    ).move_to(center)
    hatch = make_hatch(outer_rect, spacing=0.38, color="#334155", opacity=0.22, stroke_width=1.0)
    hole = RoundedRectangle(
        corner_radius=r, width=hole_w, height=hole_h,
        fill_color=PALETTE["bg"], fill_opacity=1.0,
        stroke_color=PALETTE["green"] if rounded else PALETTE["red"],
        stroke_width=3.0,
    ).move_to(center)

    lines = VGroup()
    xs = np.linspace(-plate_w * 0.47, plate_w * 0.47, 29)
    span_top = plate_h * 0.46
    for s in (-1.0, 1.0):
        for k in range(n_per_side):
            u = k / max(1, n_per_side - 1)
            y_far = 0.22 + u * (span_top - 0.22)
            # Compress lines tightly at sharp square corner, spread evenly over rounded arc
            gap_base = 0.22 if rounded else 0.11
            spread_span = (span_top - hh - gap_base) if not rounded else (span_top - hh - gap_base + 0.06)
            y_mid = hh + gap_base + (u ** (0.85 if not rounded else 1.0)) * max(0.32, spread_span)
            pts = []
            for dx in xs:
                if rounded:
                    prof = np.exp(-((dx / (hw * 1.42)) ** 2))
                else:
                    edge = max(0.0, abs(dx) - hw * 0.90)
                    prof = np.exp(-((edge / (hw * 0.56)) ** 2))
                y_val = y_far + max(0.0, y_mid - y_far) * prof
                # Analytically clear cutout perimeter + margin
                y_cut = _cutout_half_height(dx, hw, hh, r)
                if y_cut > 0.0:
                    y_val = max(y_val, y_cut + (0.18 if rounded else 0.09) + u * (0.20 if rounded else 0.07))
                pts.append([cx + dx, cy + s * min(span_top, y_val), 0.0])

            if not rounded and k == 0:
                col, sw, op = PALETTE["red"], 3.0, 0.95
            elif not rounded and k == 1:
                col, sw, op = PALETTE["amber"], 2.3, 0.85
            elif rounded and k <= 1:
                col, sw, op = PALETTE["green"] if k == 0 else PALETTE["cyan"], 2.5, 0.90
            else:
                col, sw, op = PALETTE["cyan"], 1.6, 0.55 - 0.06 * k
            vm = VMobject(stroke_color=col, stroke_width=sw, stroke_opacity=max(0.28, op))
            vm.set_points_smoothly(pts)
            lines.add(vm)

    # Subtle flow direction ticks on left/right edges
    edge_arrows = VGroup()
    for s in (-1.0, 1.0):
        yy = cy + s * (0.45 + 0.55 * (span_top - 0.45))
        edge_arrows.add(Line([cx - plate_w * 0.49, yy, 0], [cx - plate_w * 0.44, yy, 0], stroke_color=PALETTE["muted"], stroke_width=1.8))
        edge_arrows.add(Arrow([cx + plate_w * 0.42, yy, 0], [cx + plate_w * 0.50, yy, 0], buff=0, color=PALETTE["muted"], stroke_width=1.8, max_tip_length_to_length_ratio=0.45))

    hotspots = VGroup()
    if not rounded:
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                hotspots.add(make_glow([cx + sx * hw, cy + sy * hh, 0.0], 0.14, PALETTE["red"], core_opacity=0.92))
    else:
        for sx in (-1.0, 1.0):
            hotspots.add(make_glow([cx, cy + sx * hh, 0.0], 0.12, PALETTE["green"], core_opacity=0.65))

    base = VGroup(outer_rect, hatch, hole, edge_arrows)
    if label:
        lbl_col = PALETTE["green"] if rounded else PALETTE["red"]
        pill = make_pill(label, lbl_col, PALETTE["surface_1"], lbl_col, size=18, height=0.46)
        pill.next_to(outer_rect, DOWN, buff=0.18)
        base.add(pill)
    return base, lines, hotspots


def make_comet_profile(center) -> VGroup:
    body = Polygon(
        [-4.2, -0.25, 0],
        [-3.5, 0.35, 0],
        [-2.7, 0.58, 0],
        [3.1, 0.58, 0],
        [4.1, 0.18, 0],
        [3.6, -0.18, 0],
        [-3.6, -0.25, 0],
        fill_color=PALETTE["surface_1"], fill_opacity=0.95,
        stroke_color=PALETTE["muted"], stroke_width=2.6,
    )
    tail = Polygon(
        [2.7, 0.58, 0],
        [3.55, 2.05, 0],
        [4.15, 2.05, 0],
        [3.90, 0.32, 0],
        fill_color=PALETTE["surface_2"], fill_opacity=0.95,
        stroke_color=PALETTE["muted"], stroke_width=2.2,
    )
    wing = Polygon(
        [-0.75, -0.05, 0],
        [1.15, -0.05, 0],
        [2.05, -0.78, 0],
        [1.40, -0.78, 0],
        [-0.35, -0.18, 0],
        fill_color="#1E293B", fill_opacity=0.95,
        stroke_color=PALETTE["cyan"], stroke_width=2.0,
    )
    cockpit = Polygon(
        [-3.45, 0.25, 0], [-2.85, 0.45, 0], [-2.65, 0.22, 0],
        fill_color="#0C4A6E", fill_opacity=0.9, stroke_color=PALETTE["cyan"], stroke_width=1.4,
    )
    wins = VGroup(*[
        Rectangle(width=0.28, height=0.24, fill_color="#0C4A6E", fill_opacity=0.85, stroke_color=PALETTE["amber"], stroke_width=1.6)
        .move_to([-1.8 + i * 0.62, 0.22, 0])
        for i in range(6)
    ])
    roof_hatch = Rectangle(
        width=0.46, height=0.14, fill_color=PALETTE["amber"], fill_opacity=0.8,
        stroke_color=PALETTE["red"], stroke_width=2.0,
    ).move_to([-0.55, 0.58, 0])
    stress_line = DashedLine([-2.5, 0.72, 0], [2.4, 0.72, 0], color=PALETTE["amber"], stroke_width=2.0, dash_length=0.16)
    return VGroup(tail, body, wing, cockpit, wins, roof_hatch, stress_line).move_to(center)


class PlaneWindowsScene(MovingCameraScene):
    def construct(self) -> None:
        self.camera.background_color = PALETTE["bg"]
        self.orig_w = float(self.camera.frame.width)
        self.elapsed = 0.0

        data = json.loads(BEATS_PATH.read_text(encoding="utf-8"))
        self.b = {item["id"]: item for item in data["beats"]}

        self.add(make_bg_field())

        self._b01_soda_vs_window()
        self._b02_paradox_square()
        self._b03_corner_zoom()
        self._b04_pressurized_cabin()
        self._b05_stress_concentration()
        self._b06_comet_1954()
        self._b07_roof_hatch_crack()
        self._b08_round_the_cutouts()
        self._b09_smooth_load_flow()
        self._b10_pressure_bars()
        self._b11_villain_vs_hero()
        self._b12_outro()

    def anim(self, *anims, run_time: float, **kwargs) -> None:
        self.play(*anims, run_time=run_time, **kwargs)
        self.elapsed += run_time

    def sync_to(self, target_t: float) -> None:
        dt = float(target_t) - self.elapsed
        if dt > 1.0 / 24.0:
            self.wait(dt)
            self.elapsed += dt

    def _swap_header(self, old_hdr, bid: str, accent: str = PALETTE["cyan"]) -> VGroup:
        new_hdr = make_header(self.b[bid]["title"], self.b[bid]["subtitle"], accent=accent)
        if old_hdr is not None:
            self.anim(FadeOut(old_hdr, shift=UP * 0.15), FadeIn(new_hdr, shift=DOWN * 0.12), run_time=0.35)
        else:
            self.anim(FadeIn(new_hdr, shift=DOWN * 0.12), run_time=0.35)
        return new_hdr

    def _b01_soda_vs_window(self) -> None:
        self.hdr = make_header(self.b["b01"]["title"], self.b["b01"]["subtitle"], accent=PALETTE["amber"])
        can = make_soda_can([-3.35, 0.40, 0])
        win = make_tray_window([2.35, 0.40, 0])
        lt_sign = txt("<", size=54, color=PALETTE["cyan"], bold=True).move_to([-0.82, 0.48, 0])
        lt_sub = txt("CABIN \u0394P", size=14, color=PALETTE["muted"], mono=True).next_to(lt_sign, DOWN, buff=0.06)

        self.anim(FadeIn(self.hdr, shift=DOWN * 0.12), FadeIn(can, shift=RIGHT * 0.2), run_time=0.65)
        self.anim(FadeIn(VGroup(lt_sign, lt_sub), scale=0.8), FadeIn(win, shift=LEFT * 0.2), run_time=0.75)

        # Gentle emphasis pulse on window force arrows
        self.anim(win[5].animate.scale(1.09), run_time=0.55, rate_func=there_and_back)
        self.stage = VGroup(can, win, lt_sign, lt_sub)
        self.sync_to(self.b["b01"]["end"])

    def _b02_paradox_square(self) -> None:
        new_hdr = make_header(self.b["b02"]["title"], self.b["b02"]["subtitle"], accent=PALETTE["red"])
        skin = Rectangle(width=6.8, height=4.0, fill_color=PALETTE["surface_0"], fill_opacity=0.95, stroke_color=PALETTE["border"], stroke_width=2.6).move_to([0, 0.30, 0])
        hatch = make_hatch(skin, spacing=0.35, color="#334155", opacity=0.25)
        sq_win = Rectangle(width=3.2, height=2.55, fill_color="#0C4A6E", fill_opacity=0.70, stroke_color=PALETTE["muted"], stroke_width=3.8).move_to([0, 0.30, 0])
        sheen = VGroup(
            Line([-0.85, -0.75, 0], [0.25, 1.35, 0], stroke_color="#E0F2FE", stroke_opacity=0.24, stroke_width=14),
            Line([-0.15, -0.75, 0], [0.75, 1.35, 0], stroke_color="#E0F2FE", stroke_opacity=0.14, stroke_width=6),
        )
        not_pill = make_pill("NOT THE GLASS", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=20, height=0.50).move_to([0, -1.35, 0])

        self.anim(FadeOut(self.stage), FadeOut(self.hdr), FadeIn(new_hdr), run_time=0.35)
        self.hdr = new_hdr
        self.anim(FadeIn(skin), FadeIn(hatch), Create(sq_win), FadeIn(sheen), run_time=0.75)

        self.sync_to(10.50)
        self.anim(FadeIn(not_pill, shift=UP * 0.14), run_time=0.45)

        self.sq_group = VGroup(skin, hatch, sq_win, sheen, not_pill)
        self.sq_win = sq_win
        self.sync_to(self.b["b02"]["end"])

    def _b03_corner_zoom(self) -> None:
        corner = self.sq_win.get_corner(UR)  # [1.6, 1.575, 0]
        c_glow = make_glow(corner, 0.22, PALETTE["amber"], core_opacity=0.95)
        c_ring = Circle(radius=0.36, stroke_color=PALETTE["red"], stroke_width=4.0).move_to(corner)
        c_lbl = txt("THE 90\u00b0 CORNER", size=21, color=PALETTE["amber"], bold=True).next_to(c_ring, RIGHT, buff=0.18).shift(DOWN * 0.20)

        self.anim(
            FadeOut(self.hdr),
            self.camera.frame.animate.scale(0.58).move_to([1.45, 1.15, 0]),
            FadeIn(c_glow),
            Create(c_ring),
            run_time=0.52,
        )
        self.anim(FadeIn(c_lbl, shift=RIGHT * 0.1), run_time=0.24)
        self.stage = VGroup(self.sq_group, c_glow, c_ring, c_lbl)
        self.sync_to(self.b["b03"]["end"])

    def _b04_pressurized_cabin(self) -> None:
        self.hdr = make_header(self.b["b04"]["title"], self.b["b04"]["subtitle"], accent=PALETTE["cyan"])
        pulse = ValueTracker(1.0)

        def build_fuselage():
            s = pulse.get_value()
            r = 1.75 * s
            center = np.array([0.0, 0.28, 0.0])
            ring = Circle(radius=r, stroke_color=PALETTE["cyan"], stroke_width=7.5, fill_color="#0C4A6E", fill_opacity=0.30).move_to(center)
            floor = Line(center + np.array([-r * 0.85, -r * 0.38, 0]), center + np.array([r * 0.85, -r * 0.38, 0]), stroke_color=PALETTE["muted"], stroke_width=3.0)
            arrs = VGroup(*[
                Arrow(
                    center + np.array([np.cos(a) * (r * 0.62), np.sin(a) * (r * 0.62), 0]),
                    center + np.array([np.cos(a) * (r * 0.96), np.sin(a) * (r * 0.96), 0]),
                    buff=0, color=PALETTE["amber"], stroke_width=3.0, max_tip_length_to_length_ratio=0.35,
                )
                for a in np.linspace(0, 2 * PI, 11)[:-1]
            ])
            return VGroup(ring, floor, arrs)

        cabin = always_redraw(build_fuselage)
        lbl_in = txt("PRESSURIZED\nCABIN", size=20, color=PALETTE["text"], bold=True).move_to([0.0, 0.60, 0])
        lbl_out = txt("LOW OUTSIDE PRESSURE (35,000 FT)", size=16, color=PALETTE["muted"], mono=True).move_to([0.0, -1.92, 0])
        tension_lbl = txt("SKIN TENSION", size=17, color=PALETTE["amber"], bold=True, mono=True).move_to([3.55, 1.35, 0])
        t_arc = Arc(radius=2.12, start_angle=0.15, angle=0.65, stroke_color=PALETTE["amber"], stroke_width=3.0).move_arc_center_to([0.0, 0.28, 0])

        self.anim(
            FadeOut(self.stage),
            self.camera.frame.animate.set(width=self.orig_w).move_to(ORIGIN),
            FadeIn(self.hdr),
            run_time=0.55,
        )
        self.add(cabin)
        self.anim(FadeIn(lbl_in), FadeIn(lbl_out), Create(t_arc), FadeIn(tension_lbl), run_time=0.65)
        self.anim(pulse.animate.set_value(1.075), run_time=0.95, rate_func=smooth)
        self.anim(pulse.animate.set_value(1.025), run_time=0.70, rate_func=smooth)
        self.anim(pulse.animate.set_value(1.075), run_time=0.80, rate_func=there_and_back)

        cabin.clear_updaters()
        self.stage = VGroup(cabin, lbl_in, lbl_out, tension_lbl, t_arc)
        self.sync_to(self.b["b04"]["end"])

    def _b05_stress_concentration(self) -> None:
        new_hdr = make_header(self.b["b05"]["title"], self.b["b05"]["subtitle"], accent=PALETTE["red"])
        base, lines, hotspots = make_stress_panel(
            [0.0, 0.35, 0.0], plate_w=9.4, plate_h=4.35, hole_w=2.15, hole_h=1.95, rounded=False, n_per_side=5
        )
        callout = make_callout("STRESS\nPILES UP", np.array([1.08, 1.32, 0.0]), np.array([0.85, 0.45, 0.0]), color=PALETTE["red"], tick_len=0.72, size=18)
        pill = make_pill("STRESS CONCENTRATION", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=20, height=0.50).move_to([0.0, -2.02, 0.0])

        self.anim(FadeOut(self.stage), FadeOut(self.hdr), FadeIn(new_hdr), run_time=0.35)
        self.hdr = new_hdr
        self.anim(FadeIn(base), run_time=0.50)
        self.anim(*[Create(ln) for ln in lines], run_time=1.05, rate_func=linear)
        self.anim(FadeIn(hotspots, scale=0.6), FadeIn(callout), run_time=0.65)
        self.anim(hotspots.animate.scale(1.18), run_time=0.55, rate_func=there_and_back)

        self.sync_to(22.00)
        self.anim(FadeIn(pill, shift=UP * 0.12), run_time=0.45)

        self.stage = VGroup(base, lines, hotspots, callout, pill)
        self.sync_to(self.b["b05"]["end"])

    def _b06_comet_1954(self) -> None:
        new_hdr = make_header(self.b["b06"]["title"], self.b["b06"]["subtitle"], accent=PALETTE["amber"])
        comet = make_comet_profile([0.0, 0.30, 0.0])
        yr_pill = make_pill("1954", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=24, height=0.56).move_to([-4.2, 1.85, 0.0])
        sub = txt("de Havilland Comet  •  2 Fatal In-Flight Breakups", size=20, color=PALETTE["red"], bold=True).move_to([0.0, -1.55, 0.0])
        hatch_ptr = make_callout("ROOF CUTOUT", np.array([-0.55, 0.88, 0.0]), UP, color=PALETTE["amber"], tick_len=0.48, size=16)

        self.anim(FadeOut(self.stage), FadeOut(self.hdr), FadeIn(new_hdr), run_time=0.35)
        self.hdr = new_hdr
        self.anim(FadeIn(comet, shift=RIGHT * 0.35), FadeIn(yr_pill, scale=0.85), run_time=0.75)
        self.anim(FadeIn(sub), FadeIn(hatch_ptr), run_time=0.55)

        self.stage = VGroup(comet, yr_pill, sub, hatch_ptr)
        self.sync_to(self.b["b06"]["end"])

    def _b07_roof_hatch_crack(self) -> None:
        new_hdr = make_header(self.b["b07"]["title"], self.b["b07"]["subtitle"], accent=PALETTE["red"])
        crown = RoundedRectangle(
            corner_radius=0.38, width=9.6, height=3.8,
            fill_color=PALETTE["surface_0"], fill_opacity=0.95,
            stroke_color=PALETTE["border"], stroke_width=2.6,
        ).move_to([0.0, 0.25, 0.0])
        seam1 = DashedLine([-4.6, 1.25, 0], [4.6, 1.25, 0], color="#334155", stroke_width=1.6, dash_length=0.22)
        seam2 = DashedLine([-4.6, -0.75, 0], [4.6, -0.75, 0], color="#334155", stroke_width=1.6, dash_length=0.22)
        crown_lbl = txt("TOP-DOWN FUSELAGE CROWN", size=14, color=PALETTE["dim"], mono=True).move_to([-2.95, 1.72, 0])

        hatch = Rectangle(
            width=2.2, height=1.35, fill_color="#0C4A6E", fill_opacity=0.55,
            stroke_color=PALETTE["amber"], stroke_width=3.6,
        ).move_to([-0.85, 0.40, 0])
        h_lbl = txt("ADF / NAV\nHATCH", size=18, color=PALETTE["amber"], bold=True).move_to(hatch.get_center())

        sq_ref = Rectangle(
            width=1.15, height=0.92, fill_color="#0C4A6E", fill_opacity=0.40,
            stroke_color=PALETTE["muted"], stroke_width=2.2,
        ).move_to([3.0, -0.68, 0])
        sq_lbl = txt("SQUARE\nWINDOW", size=13, color=PALETTE["muted"], mono=True).next_to(sq_ref, UP, buff=0.14)

        ur = hatch.get_corner(UR)
        crack = VMobject(stroke_color=PALETTE["red"], stroke_width=4.2)
        crack.set_points_as_corners([
            ur,
            ur + np.array([0.28, 0.24, 0]),
            ur + np.array([0.52, 0.19, 0]),
            ur + np.array([0.92, 0.56, 0]),
            ur + np.array([1.22, 0.51, 0]),
            ur + np.array([1.68, 0.90, 0]),
        ])
        glow = make_glow(ur, 0.18, PALETTE["red"], core_opacity=0.95)
        call = make_callout("SHARP 90\u00b0 CORNER\nFATIGUE CRACK", ur + np.array([0.92, 0.56, 0]), np.array([1.0, 0.15, 0]), color=PALETTE["red"], tick_len=0.55, size=16)
        note = make_pill("SHARP CUTOUT = HIGH STRESS", PALETTE["amber"], PALETTE["surface_1"], PALETTE["amber"], size=18, height=0.46).move_to([0.0, -1.92, 0.0])

        self.anim(FadeOut(self.stage), FadeOut(self.hdr), FadeIn(new_hdr), run_time=0.35)
        self.hdr = new_hdr
        self.anim(FadeIn(crown), FadeIn(seam1), FadeIn(seam2), FadeIn(crown_lbl), Create(hatch), FadeIn(h_lbl), FadeIn(sq_ref), FadeIn(sq_lbl), run_time=0.90)
        self.anim(FadeIn(glow), Create(crack), run_time=1.15, rate_func=linear)
        self.anim(FadeIn(call), FadeIn(note, shift=UP * 0.10), run_time=0.55)

        self.stage = VGroup(crown, seam1, seam2, crown_lbl, hatch, h_lbl, sq_ref, sq_lbl, crack, glow, call, note)
        self.sync_to(self.b["b07"]["end"])

    def _b08_round_the_cutouts(self) -> None:
        new_hdr = make_header(self.b["b08"]["title"], self.b["b08"]["subtitle"], accent=PALETTE["green"])
        win = RoundedRectangle(
            corner_radius=0.04, width=3.1, height=2.5,
            fill_color="#0C4A6E", fill_opacity=0.72,
            stroke_color=PALETTE["red"], stroke_width=4.0,
        ).move_to([0.0, 0.30, 0.0])
        target_win = RoundedRectangle(
            corner_radius=0.95, width=3.1, height=2.5,
            fill_color="#0C4A6E", fill_opacity=0.75,
            stroke_color=PALETTE["green"], stroke_width=4.2,
        ).move_to([0.0, 0.30, 0.0])
        doubler = RoundedRectangle(
            corner_radius=1.15, width=3.75, height=3.15,
            fill_color="#1E3A5F", fill_opacity=0.22,
            stroke_color=PALETTE["cyan"], stroke_width=5.0,
        ).move_to([0.0, 0.30, 0.0])
        rivets = VGroup(*[
            Dot(doubler.point_from_proportion(t), radius=0.048, color=PALETTE["cyan"], fill_opacity=0.95)
            for t in np.linspace(0, 1, 17)[:-1]
        ])
        badge = make_pill("THICKER SKIN + ROUNDED CORNERS", PALETTE["green"], PALETTE["surface_1"], PALETTE["green"], size=19, height=0.48).move_to([0.0, -1.78, 0.0])

        self.anim(FadeOut(self.stage), FadeOut(self.hdr), FadeIn(new_hdr), run_time=0.35)
        self.hdr = new_hdr
        self.anim(Create(win), run_time=0.45)
        self.anim(Transform(win, target_win), FadeIn(doubler, scale=1.08), run_time=1.10, rate_func=smooth)
        self.anim(FadeIn(rivets), FadeIn(badge, shift=UP * 0.12), run_time=0.50)

        self.stage = VGroup(win, doubler, rivets, badge)
        self.sync_to(self.b["b08"]["end"])

    def _b09_smooth_load_flow(self) -> None:
        new_hdr = make_header(self.b["b09"]["title"], self.b["b09"]["subtitle"], accent=PALETTE["green"])
        sq_base, sq_lines, sq_hot = make_stress_panel(
            [-3.15, 0.55, 0.0], plate_w=5.1, plate_h=3.3, hole_w=1.65, hole_h=1.40, rounded=False, n_per_side=4, label="SQUARE"
        )
        rd_base, rd_lines, rd_hot = make_stress_panel(
            [3.15, 0.55, 0.0], plate_w=5.1, plate_h=3.3, hole_w=1.65, hole_h=1.40, rounded=True, n_per_side=4, label="ROUNDED"
        )
        div = DashedLine([0.0, -1.35, 0.0], [0.0, 2.35, 0.0], color=PALETTE["border"], stroke_width=2.0, dash_length=0.14)

        self.anim(FadeOut(self.stage), FadeOut(self.hdr), FadeIn(new_hdr), run_time=0.35)
        self.hdr = new_hdr
        self.anim(FadeIn(sq_base), FadeIn(rd_base), FadeIn(div), run_time=0.65)
        self.anim(*[Create(ln) for ln in sq_lines], *[Create(ln) for ln in rd_lines], run_time=0.95, rate_func=linear)
        self.anim(FadeIn(sq_hot), FadeIn(rd_hot), run_time=0.55)

        self.cmp_group = VGroup(sq_base, sq_lines, sq_hot, rd_base, rd_lines, rd_hot, div)
        self.sync_to(self.b["b09"]["end"])

    def _b10_pressure_bars(self) -> None:
        new_hdr = make_header(self.b["b10"]["title"], self.b["b10"]["subtitle"], accent=PALETTE["cyan"])
        same_pill = make_pill("CABIN PRESSURE: SAME", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=17, height=0.44).move_to([0.0, 2.35, 0.0])

        tr_l = Rectangle(width=4.4, height=0.34, fill_color=PALETTE["surface_1"], fill_opacity=0.9, stroke_color=PALETTE["border"], stroke_width=1.8).move_to([-3.15, -1.78, 0.0])
        tr_r = Rectangle(width=4.4, height=0.34, fill_color=PALETTE["surface_1"], fill_opacity=0.9, stroke_color=PALETTE["border"], stroke_width=1.8).move_to([3.15, -1.78, 0.0])
        bar_l = Rectangle(width=3.85, height=0.28, fill_color=PALETTE["red"], fill_opacity=0.95, stroke_width=0).align_to(tr_l, LEFT).shift(RIGHT * 0.04)
        bar_l.set_y(tr_l.get_y())
        bar_r = Rectangle(width=1.25, height=0.28, fill_color=PALETTE["green"], fill_opacity=0.95, stroke_width=0).align_to(tr_r, LEFT).shift(RIGHT * 0.04)
        bar_r.set_y(tr_r.get_y())
        lbl_l = txt("STRESS SPIKES", size=14, color=PALETTE["red"], bold=True, mono=True).next_to(tr_l, UP, buff=0.06)
        lbl_r = txt("LOWER STRESS", size=14, color=PALETTE["green"], bold=True, mono=True).next_to(tr_r, UP, buff=0.06)

        self.anim(
            FadeOut(self.hdr),
            FadeIn(new_hdr),
            FadeIn(same_pill, shift=DOWN * 0.1),
            self.cmp_group.animate.scale(0.84).shift(UP * 0.30),
            run_time=0.50,
        )
        self.hdr = new_hdr
        self.anim(FadeIn(tr_l), FadeIn(tr_r), FadeIn(lbl_l), FadeIn(lbl_r), run_time=0.35)
        self.anim(FadeIn(bar_l, shift=RIGHT * 0.2), FadeIn(bar_r, shift=RIGHT * 0.1), run_time=0.65)

        self.stage = VGroup(self.cmp_group, same_pill, tr_l, tr_r, bar_l, bar_r, lbl_l, lbl_r)
        self.sync_to(self.b["b10"]["end"])

    def _b11_villain_vs_hero(self) -> None:
        new_hdr = make_header(self.b["b11"]["title"], self.b["b11"]["subtitle"], accent=PALETTE["amber"])
        corner_icon = VGroup(
            Line([-0.85, 0.85, 0], [0.85, 0.85, 0], stroke_color=PALETTE["red"], stroke_width=8.0),
            Line([0.85, 0.85, 0], [0.85, -0.85, 0], stroke_color=PALETTE["red"], stroke_width=8.0),
            make_glow([0.85, 0.85, 0], 0.20, PALETTE["red"]),
        ).move_to([-2.95, 0.55, 0])
        c_title = txt("THE CORNER", size=28, color=PALETTE["text"], bold=True).next_to(corner_icon, DOWN, buff=0.35)
        v_pill = make_pill("VILLAIN", PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=22, height=0.52).next_to(c_title, DOWN, buff=0.18)

        curve_icon = VGroup(
            RoundedRectangle(
                corner_radius=0.72, width=1.95, height=1.95,
                fill_color="#0C4A6E", fill_opacity=0.38,
                stroke_color=PALETTE["green"], stroke_width=7.0,
            ),
            make_glow([0.0, 0.0, 0.0], 0.30, PALETTE["cyan"], core_opacity=0.22),
        ).move_to([2.95, 0.55, 0])
        h_title = txt("THE CURVE", size=28, color=PALETTE["text"], bold=True).next_to(curve_icon, DOWN, buff=0.35)
        h_pill = make_pill("HERO", PALETTE["green"], PALETTE["surface_1"], PALETTE["green"], size=22, height=0.52).next_to(h_title, DOWN, buff=0.18)

        self.anim(FadeOut(self.stage), FadeOut(self.hdr), FadeIn(new_hdr), run_time=0.35)
        self.hdr = new_hdr
        self.anim(FadeIn(corner_icon), FadeIn(curve_icon), run_time=0.65)

        self.sync_to(49.55)
        self.anim(FadeIn(c_title), GrowFromCenter(v_pill), run_time=0.45)

        self.sync_to(51.30)
        sweep = RoundedRectangle(
            corner_radius=0.72, width=1.95, height=1.95,
            fill_opacity=0, stroke_color=PALETTE["yellow"], stroke_width=5.5,
        ).move_to(curve_icon[0].get_center())
        self.anim(FadeIn(h_title), GrowFromCenter(h_pill), Create(sweep), run_time=0.60)
        self.anim(FadeOut(sweep), run_time=0.25)

        self.stage = VGroup(corner_icon, c_title, v_pill, curve_icon, h_title, h_pill)
        self.sync_to(self.b["b11"]["end"])

    def _b12_outro(self) -> None:
        ring = RoundedRectangle(
            corner_radius=0.65, width=6.0, height=2.3,
            fill_color=PALETTE["surface_0"], fill_opacity=0.9,
            stroke_color=PALETTE["cyan"], stroke_width=3.2,
        )
        logo = txt("ILM DECODE", size=50, color=PALETTE["text"], bold=True).move_to([0.0, 0.24, 0.0])
        tag = txt("Science, Decoded", size=24, color=PALETTE["cyan"]).move_to([0.0, -0.45, 0.0])
        outro = VGroup(ring, logo, tag)

        self.anim(FadeOut(self.stage), FadeOut(self.hdr), run_time=0.30)
        self.anim(FadeIn(outro, scale=0.92), run_time=0.55)
        self.sync_to(self.b["b12"]["end"])
