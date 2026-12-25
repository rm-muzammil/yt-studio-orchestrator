import json
import os
import sys
from pathlib import Path

import numpy as np
from manim import (
    Arc,
    Axes,
    Circle,
    Create,
    DashedLine,
    Dot,
    DR,
    Ellipse,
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
    UP,
    DOWN,
    ValueTracker,
    VGroup,
    VMobject,
    always_redraw,
    config,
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
    os.environ.get("BEATS_JSON", "episodes/001-quantum-tunneling.beats.json")
)


def make_tennis_ball(center, radius: float = 0.28) -> VGroup:
    shadow = Circle(radius=radius * 1.05, stroke_width=0, fill_color=PALETTE["shadow"], fill_opacity=0.38).shift([0.05, -0.07, 0])
    body = Circle(
        radius=radius,
        fill_color="#A3E635",
        fill_opacity=1.0,
        stroke_color="#4D7C0F",
        stroke_width=2.2,
    )
    seam_l = Arc(
        radius=radius * 0.85,
        start_angle=-PI * 0.36,
        angle=PI * 0.72,
        stroke_color="#F7FEE7",
        stroke_width=2.2,
    ).shift(LEFT * radius * 0.82)
    seam_r = Arc(
        radius=radius * 0.85,
        start_angle=PI * 0.64,
        angle=PI * 0.72,
        stroke_color="#F7FEE7",
        stroke_width=2.2,
    ).shift(RIGHT * radius * 0.82)
    return VGroup(shadow, body, seam_l, seam_r).move_to(center)


def make_photo_card(center, sky: str, hill: str, sun_color: str) -> VGroup:
    shadow = RoundedRectangle(
        corner_radius=0.12, width=1.75, height=1.22,
        fill_color=PALETTE["shadow"], fill_opacity=0.45, stroke_width=0,
    ).shift([0.08, -0.09, 0])
    frame = RoundedRectangle(
        corner_radius=0.12,
        width=1.75,
        height=1.22,
        fill_color=sky,
        fill_opacity=1.0,
        stroke_color="#CBD5E1",
        stroke_width=2.2,
    )
    sun = Circle(radius=0.16, stroke_width=0, fill_color=sun_color, fill_opacity=0.95).move_to([0.42, 0.24, 0])
    m1 = Polygon([-0.82, -0.56, 0], [-0.18, 0.14, 0], [0.46, -0.56, 0], stroke_width=0, fill_color=hill, fill_opacity=1.0)
    m2 = Polygon([0.05, -0.56, 0], [0.48, -0.04, 0], [0.83, -0.56, 0], stroke_width=0, fill_color=hill, fill_opacity=0.80)
    return VGroup(shadow, frame, sun, m1, m2).move_to(center)


def make_wave(
    axes: Axes,
    xs: np.ndarray,
    ys: np.ndarray,
    color: str,
    width: float = 3.8,
    opacity: float = 1.0,
) -> VMobject:
    pts = [axes.c2p(float(x), float(y)) for x, y in zip(xs, ys)]
    mob = VMobject()
    mob.set_stroke(color=color, width=width, opacity=opacity)
    mob.set_points_as_corners(pts)
    return mob


def make_mini_nand_array(center, bits: tuple[int, ...] = (0, 1, 0, 1)) -> VGroup:
    """Physically accurate single-level NAND convention: charged floating gate = 0, empty = 1."""
    cells = VGroup()
    for bit in bits:
        charged = bit == 0
        shell = make_depth_box(
            width=0.72, height=0.86,
            fill=PALETTE["surface_1"] if charged else PALETTE["surface_0"],
            stroke=PALETTE["cyan"] if charged else PALETTE["dim"],
            stroke_width=2.2, corner_radius=0.09,
            shadow_dx=0.04, shadow_dy=-0.05,
        )
        fg_slot = Rectangle(
            width=0.46, height=0.30,
            fill_color=PALETTE["cyan_deep"] if charged else "#0A101D",
            fill_opacity=0.95,
            stroke_color=PALETTE["cyan"] if charged else "#334155",
            stroke_width=1.6,
        ).move_to(shell[1].get_center() + UP * 0.14)
        dots = VGroup()
        if charged:
            for dx in (-0.12, 0.0, 0.12):
                dots.add(Dot(fg_slot.get_center() + [dx, 0, 0], radius=0.042, color=PALETTE["cyan"]))
        val_txt = txt(
            str(bit), size=24,
            color=PALETTE["cyan"] if charged else PALETTE["muted"],
            bold=True, mono=True,
        ).move_to(shell[1].get_center() + DOWN * 0.21)
        cells.add(VGroup(shell, fg_slot, dots, val_txt))

    cells.arrange(RIGHT, buff=0.14)
    legend = txt("Charged = 0  ·  Empty = 1", size=16, color=PALETTE["muted"], mono=True)
    sub = txt("4 single-level NAND cells", size=15, color=PALETTE["dim"])
    grp = VGroup(cells, legend, sub).arrange(DOWN, buff=0.14).move_to(center)
    return grp


class QuantumTunnelingFlash(MovingCameraScene):
    def setup(self) -> None:
        super().setup()
        self.spec = json.loads(BEATS_PATH.read_text(encoding="utf-8"))
        self.beats = {b["id"]: b for b in self.spec["beats"]}
        self._fps = int(self.spec.get("fps", 24))
        config.frame_rate = self._fps
        self.camera.background_color = PALETTE["bg"]
        self._base_fw = float(self.camera.frame.width)
        self._frame = 0

    def _snap_frames(self, duration: float) -> int:
        return round(duration * self._fps)

    def play_timed(self, *anims, run_time: float, **kwargs) -> None:
        frames = max(1, self._snap_frames(run_time))
        self.play(*anims, run_time=frames / self._fps, **kwargs)
        self._frame += frames

    def wait_until(self, target_t: float) -> None:
        rem_frames = self._snap_frames(target_t) - self._frame
        if rem_frames >= 1:
            self.wait(rem_frames / self._fps)
            self._frame += rem_frames

    def make_axes(self, y_center: float = -0.35) -> Axes:
        axes = Axes(
            x_range=[-5.6, 5.6, 1],
            y_range=[-1.6, 2.2, 1],
            x_length=11.4,
            y_length=4.0,
            axis_config={
                "color": PALETTE["border"],
                "stroke_width": 1.6,
                "include_ticks": False,
                "include_tip": False,
            },
        )
        axes.shift(UP * y_center)
        return axes

    def construct(self) -> None:
        cam = self.camera.frame
        self.add(make_bg_field())

        # Camera-locked subtle corner brand mark (zero zoom drift)
        watermark = txt("ILM DECODE", size=14, color="#94A3B8", bold=True).set_opacity(0.38)
        wm_base_w = watermark.width

        def pin_watermark(mob) -> None:
            s = cam.width / self._base_fw
            mob.scale_to_fit_width(wm_base_w * s)
            mob.move_to(cam.get_corner(DR) + np.array([-mob.width / 2 - 0.26 * s, mob.height / 2 + 0.18 * s, 0]))

        pin_watermark(watermark)
        watermark.add_updater(pin_watermark)
        self.add(watermark)

        # ---- BEAT 01: Tennis Ball Thrown at Concrete (0.000 - 3.840) ----
        b = self.beats["b01"]
        floor = Line([-6.8, -1.65, 0], [6.8, -1.65, 0], color=PALETTE["border"], stroke_width=2.4)
        wall_shadow = Rectangle(
            width=1.32, height=3.45, fill_color=PALETTE["shadow"], fill_opacity=0.45, stroke_width=0,
        ).move_to([0.12, -0.04, 0])
        wall_body = Rectangle(
            width=1.32, height=3.45,
            fill_color="#253248", fill_opacity=0.96,
            stroke_color="#64748B", stroke_width=2.5,
        ).move_to([0.0, 0.08, 0])
        wall_hatch = make_hatch(wall_body, spacing=0.34, color="#475569", opacity=0.34)
        brick_lines = VGroup(*[
            Line([-0.66, y, 0], [0.66, y, 0], color="#334155", stroke_width=1.4)
            for y in np.linspace(-1.15, 1.30, 6)
        ])
        wall_lbl = txt("CONCRETE", size=19, color=PALETTE["muted"], bold=True, mono=True).next_to(wall_body, UP, buff=0.16)
        wall = VGroup(wall_shadow, wall_body, wall_hatch, brick_lines, wall_lbl)

        ball = make_tennis_ball([-5.2, -0.15, 0], radius=0.29)
        self.play_timed(Create(floor), FadeIn(wall), FadeIn(ball, scale=0.75), run_time=0.40)
        # Hold quietly under b01 real tennis footage (0.00 - 1.88)
        self.wait_until(1.85)
        self.play_timed(
            ball.animate(rate_func=linear).move_to([-0.94, -0.15, 0]),
            cam.animate(rate_func=smooth).set(width=13.3).move_to([-0.55, -0.05, 0]),
            run_time=1.05,
        )
        self.wait_until(b["end"])

        # ---- BEAT 02: Walks Cleanly Out the Other Side (3.840 - 7.450) ----
        b = self.beats["b02"]
        ring = Circle(radius=0.20, stroke_color=PALETTE["cyan"], stroke_width=4.0).move_to([-0.66, -0.15, 0])
        trail = DashedLine([-0.94, -0.15, 0], [3.95, -0.15, 0], dash_length=0.16, color=PALETTE["cyan"], stroke_width=2.6)
        ghost_ball = make_glow([-0.94, -0.15, 0], radius=0.26, color=PALETTE["cyan"], core_opacity=0.84)
        self.play_timed(
            FadeOut(ball),
            FadeIn(ghost_ball),
            FadeIn(ring, scale=0.4),
            ring.animate.scale(3.4).set_stroke(opacity=0.0),
            cam.animate(rate_func=smooth).set(width=12.8).move_to([0.25, -0.05, 0]),
            run_time=0.40,
        )
        self.remove(ring)

        self.play_timed(
            ghost_ball.animate(rate_func=linear).move_to([4.05, -0.15, 0]),
            Create(trail, rate_func=linear),
            cam.animate(rate_func=smooth).set(width=self._base_fw).move_to(ORIGIN),
            run_time=1.40,
        )
        # HERO REVEAL #1 — aligns with mute_window (4.82 - 5.18) and "Wait, how?" (5.20)
        self.wait_until(5.12)
        hero_how = make_pill(
            "WAIT... HOW?", fg=PALETTE["amber"], bg=PALETTE["bg"], stroke=PALETTE["amber"],
            size=30, height=0.78,
        ).move_to([2.65, 1.32, 0])
        self.play_timed(FadeIn(hero_how, scale=0.82), run_time=0.28)
        self.wait_until(b["end"] - 0.28)
        self.play_timed(
            FadeOut(wall), FadeOut(floor), FadeOut(ghost_ball), FadeOut(trail), FadeOut(hero_how),
            run_time=0.25,
        )
        self.wait_until(b["end"])

        # ---- BEAT 03: Inside Phone Memory -> Dive Into NAND Chip (7.450 - 11.900) ----
        b = self.beats["b03"]
        phone_shell = make_depth_box(
            width=2.55, height=4.25, fill=PALETTE["surface_0"], stroke="#94A3B8",
            stroke_width=3.0, corner_radius=0.30,
        ).move_to([-2.75, -0.15, 0])
        phone_notch = RoundedRectangle(
            corner_radius=0.06, width=0.68, height=0.14,
            fill_color="#334155", fill_opacity=1.0, stroke_width=0,
        ).move_to([-2.75, 1.72, 0])
        chip = RoundedRectangle(
            corner_radius=0.09, width=1.22, height=1.22,
            fill_color="#172554", fill_opacity=1.0,
            stroke_color=PALETTE["cyan"], stroke_width=2.8,
        ).move_to([-2.75, -0.20, 0])
        chip_pins = VGroup(*[
            Line([x, -0.82, 0], [x, -1.00, 0], color=PALETTE["cyan"], stroke_width=2.2)
            for x in np.linspace(-3.18, -2.32, 5)
        ] + [
            Line([x, 0.42, 0], [x, 0.60, 0], color=PALETTE["cyan"], stroke_width=2.2)
            for x in np.linspace(-3.18, -2.32, 5)
        ])
        chip_lbl = txt("NAND", size=22, color=PALETTE["cyan"], bold=True, mono=True).move_to(chip.get_center())
        phone_outer = VGroup(phone_shell, phone_notch)
        chip_grp = VGroup(chip, chip_pins, chip_lbl)

        p1 = make_photo_card([2.05, 0.55, 0], "#1E3A8A", "#0F172A", "#FDE047").rotate(0.08)
        p2 = make_photo_card([3.55, -0.10, 0], "#7C2D12", "#292524", "#FDBA74").rotate(-0.07)
        p3 = make_photo_card([2.35, -1.05, 0], "#064E3B", "#022C22", "#6EE7B7").rotate(-0.03)
        photos_lbl = txt("Photos & Files", size=22, color=PALETTE["muted"]).move_to([2.80, -2.25, 0])
        link_line = DashedLine([-2.10, -0.20, 0], [1.15, -0.20, 0], dash_length=0.14, color=PALETTE["amber"], stroke_width=2.6)
        pulse_ring = Circle(radius=0.75, stroke_color=PALETTE["cyan"], stroke_width=3.2).move_to(chip.get_center())

        self.play_timed(
            FadeIn(phone_outer), FadeIn(chip_grp), FadeIn(p1), FadeIn(p2), FadeIn(p3), FadeIn(photos_lbl),
            run_time=0.50,
        )
        self.play_timed(
            Create(link_line),
            FadeIn(pulse_ring, scale=0.8),
            pulse_ring.animate.scale(1.65).set_stroke(opacity=0.0),
            run_time=1.20,
        )
        self.remove(pulse_ring)
        # Dive into NAND chip right after b03 phone clip clears (8.58)
        self.wait_until(8.58)
        self.play_timed(
            FadeOut(p1), FadeOut(p2), FadeOut(p3), FadeOut(photos_lbl), FadeOut(link_line), FadeOut(phone_outer),
            cam.animate(rate_func=smooth).set(width=8.2).move_to(chip.get_center()),
            run_time=0.45,
        )
        self.play_timed(FadeOut(chip_grp, scale=1.2), run_time=0.22)
        self.wait_until(b["end"])

        # ---- BEAT 04: Electron Breaks That Exact Rule (11.900 - 14.730) ----
        b = self.beats["b04"]
        cam.set(width=13.8).move_to(ORIGIN)
        field_bg = VGroup(*[
            Rectangle(width=0.55, height=4.4, fill_color=PALETTE["amber"], fill_opacity=0.035, stroke_width=0).move_to([dx, -0.1, 0])
            for dx in (-1.1, 0.0, 1.1)
        ])
        barrier_thin = Rectangle(
            width=0.56, height=3.35,
            fill_color=PALETTE["amber"], fill_opacity=0.18,
            stroke_color=PALETTE["amber"], stroke_width=2.8,
        ).move_to([0.0, -0.10, 0])
        bar_lbl = txt("ENERGY BARRIER", size=18, color=PALETTE["amber"], bold=True, mono=True).next_to(barrier_thin, UP, buff=0.16)
        electron = make_glow([-4.6, -0.10, 0], radius=0.23, color=PALETTE["cyan"])
        e_minus = txt("e⁻", size=20, color=PALETTE["bg"], bold=True).move_to(electron.get_center())
        e_grp = VGroup(electron, e_minus)
        e_trail = DashedLine([-4.6, -0.10, 0], [4.1, -0.10, 0], dash_length=0.16, stroke_color=PALETTE["cyan"], stroke_width=2.4, stroke_opacity=0.55)

        self.play_timed(
            FadeIn(field_bg), FadeIn(barrier_thin), FadeIn(bar_lbl), FadeIn(e_grp, scale=0.7),
            run_time=0.35,
        )
        self.play_timed(
            Create(e_trail),
            e_grp.animate(rate_func=smooth).move_to([4.1, -0.10, 0]),
            cam.animate(rate_func=smooth).set(width=12.4).move_to([0.2, -0.10, 0]),
            run_time=1.25,
        )
        tunnel_pill = make_pill(
            "QUANTUM TUNNELING", fg=PALETTE["green"], bg=PALETTE["surface_0"], stroke=PALETTE["green"],
            size=22, height=0.58,
        ).move_to([0.0, -2.15, 0])
        self.play_timed(FadeIn(tunnel_pill, shift=UP * 0.14), run_time=0.30)
        b04_all = VGroup(field_bg, barrier_thin, bar_lbl, e_grp, e_trail, tunnel_pill)
        self.wait_until(b["end"])

        # ---- BEAT 05: Not Just a Tiny Solid Marble (14.730 - 20.410) ----
        b = self.beats["b05"]
        orbit_outer = Circle(radius=1.55, stroke_color=PALETTE["border"], stroke_width=1.6, stroke_opacity=0.65).move_to([0.0, -0.10, 0])
        orbit_inner = DashedLine([-1.9, -0.10, 0], [1.9, -0.10, 0], dash_length=0.12, stroke_color=PALETTE["dim"], stroke_width=1.2, stroke_opacity=0.35)
        marble_shadow = Ellipse(width=1.35, height=0.28, fill_color=PALETTE["shadow"], fill_opacity=0.50, stroke_width=0).move_to([0.0, -1.25, 0])
        marble = make_glow([0.0, -0.10, 0], radius=0.68, color="#94A3B8", core_opacity=0.96)
        marble_hi = Circle(radius=0.19, stroke_width=0, fill_color="#F8FAFC", fill_opacity=0.55).move_to([-0.22, 0.14, 0])
        marble_grp = VGroup(marble, marble_hi)
        marble_scene = VGroup(orbit_outer, orbit_inner, marble_shadow, marble_grp)

        x1 = Line([-0.92, -1.02, 0], [0.92, 0.82, 0], stroke_color=PALETTE["red"], stroke_width=6.4)
        x2 = Line([-0.92, 0.82, 0], [0.92, -1.02, 0], stroke_color=PALETTE["red"], stroke_width=6.4)
        cross = VGroup(x1, x2)
        not_pill = make_pill(
            "NOT A SOLID MARBLE", fg=PALETTE["red"], bg=PALETTE["surface_0"], stroke=PALETTE["red"],
            size=22, height=0.56,
        ).move_to([0.0, -2.02, 0])

        self.play_timed(
            FadeOut(b04_all),
            FadeIn(marble_scene, scale=0.85),
            cam.animate(rate_func=smooth).set(width=13.2).move_to([0.0, -0.15, 0]),
            run_time=0.45,
        )
        self.play_timed(
            marble_grp.animate(rate_func=there_and_back).scale(1.07),
            cam.animate(rate_func=smooth).set(width=12.0).move_to([0.0, -0.10, 0]),
            run_time=1.50,
        )
        self.wait_until(14.32)
        self.play_timed(Create(x1), Create(x2), FadeIn(not_pill, shift=UP * 0.12), run_time=0.50)
        b05_all = VGroup(marble_scene, cross, not_pill)
        self.wait_until(b["end"])

        # ---- BEAT 06: Spreading Ripples of Probability (20.410 - 23.710) ----
        b = self.beats["b06"]
        ref_rings = VGroup(*[
            Circle(radius=r, stroke_color=PALETTE["border"], stroke_width=1.2, stroke_opacity=0.35).move_to([0.0, -0.10, 0])
            for r in (1.2, 2.2, 3.2)
        ])
        phase = ValueTracker(0.0)
        ripple_fade = ValueTracker(0.0)

        def make_ripples() -> VGroup:
            t_val = phase.get_value()
            fade_mul = ripple_fade.get_value()
            rings = VGroup()
            for k in range(5):
                r = 0.28 + ((t_val * 1.45 + k * 0.56) % 2.95)
                op = float(np.clip(1.0 - r / 3.25, 0.0, 0.90)) * fade_mul
                rings.add(
                    Circle(
                        radius=r, stroke_color=PALETTE["cyan"], stroke_width=3.2, stroke_opacity=op,
                    ).move_to([0.0, -0.10, 0])
                )
            return rings

        ripples = always_redraw(make_ripples)
        core_dot = make_glow([0.0, -0.10, 0], radius=0.18, color=PALETTE["cyan"])
        wave_lbl = txt("PROBABILITY WAVE", size=22, color=PALETTE["cyan"], bold=True, mono=True).move_to([0.0, -2.28, 0])

        self.add(ripples)
        self.play_timed(
            FadeOut(b05_all, scale=1.12),
            FadeIn(ref_rings), FadeIn(core_dot), FadeIn(wave_lbl),
            ripple_fade.animate.set_value(1.0),
            phase.animate(rate_func=linear).set_value(0.50),
            cam.animate(rate_func=smooth).set(width=self._base_fw).move_to(ORIGIN),
            run_time=0.40,
        )
        self.play_timed(phase.animate(rate_func=linear).set_value(2.35), run_time=1.74)
        self.play_timed(
            phase.animate(rate_func=linear).set_value(2.70),
            ripple_fade.animate.set_value(0.0),
            FadeOut(ref_rings), FadeOut(core_dot), FadeOut(wave_lbl),
            run_time=0.35,
        )
        self.remove(ripples)
        self.wait_until(b["end"])

        # ---- BEATS 07 & 08: Wave Hits Thin Wall & Leaks Out (23.710 - 29.540) ----
        b7 = self.beats["b07"]
        b8 = self.beats["b08"]
        axes = self.make_axes(y_center=0.10)
        baseline = Line(axes.c2p(-5.6, 0.0), axes.c2p(5.6, 0.0), color=PALETTE["border"], stroke_width=2.2)
        b0, b1 = -0.60, 0.65
        bw = b1 - b0

        bl = axes.c2p(b0, -1.35)
        tr = axes.c2p(b1, 1.90)
        ox_rect = Rectangle(
            width=tr[0] - bl[0], height=tr[1] - bl[1],
            fill_color=PALETTE["amber"], fill_opacity=0.14,
            stroke_color=PALETTE["amber"], stroke_width=2.6,
        ).move_to([(bl[0] + tr[0]) / 2, (bl[1] + tr[1]) / 2, 0])
        ox_hatch = make_hatch(ox_rect, spacing=0.28, color=PALETTE["amber"], opacity=0.16)
        ox_lbl = txt("INSULATOR", size=19, color=PALETTE["amber"], bold=True, mono=True).next_to(ox_rect, UP, buff=0.14)
        wall_grp = VGroup(ox_rect, ox_hatch, ox_lbl)

        kappa = 0.88
        t_amp = float(np.exp(-kappa * bw))
        xs_l = np.linspace(-5.4, b0, 120)
        xs_m = np.linspace(b0, b1, 40)
        xs_r = np.linspace(b1, 5.4, 120)

        decay_guide = make_wave(axes, xs_m, 1.15 * np.exp(-kappa * (xs_m - b0)), PALETTE["amber"], width=2.2, opacity=0.72)
        prog = ValueTracker(0.0)
        wave_fade = ValueTracker(1.0)

        def inc_fn() -> VMobject:
            xc = -4.2 + prog.get_value() * 8.2
            ys = 1.12 * np.exp(-((xs_l - xc) ** 2) / (2 * 0.92 ** 2)) * np.cos(5.3 * (xs_l - xc))
            return make_wave(axes, xs_l, ys, PALETTE["cyan"], width=4.2, opacity=wave_fade.get_value())

        def ref_fn() -> VMobject:
            xc = -4.2 + prog.get_value() * 8.2
            xr = 2.0 * b0 - xc
            fade = float(np.clip((prog.get_value() - 0.34) / 0.18, 0.0, 1.0))
            ys = 0.52 * fade * np.exp(-((xs_l - xr) ** 2) / (2 * 0.92 ** 2)) * np.cos(-5.3 * (xs_l - xr))
            return make_wave(axes, xs_l, ys, PALETTE["muted"], width=2.6, opacity=0.75 * fade * wave_fade.get_value())

        def dec_fn() -> VMobject:
            xc = -4.2 + prog.get_value() * 8.2
            edge = 1.12 * np.exp(-((b0 - xc) ** 2) / (2 * 0.92 ** 2)) * np.cos(5.3 * (b0 - xc))
            ys = edge * np.exp(-kappa * (xs_m - b0))
            return make_wave(axes, xs_m, ys, PALETTE["amber"], width=4.4, opacity=wave_fade.get_value())

        def trn_fn() -> VMobject:
            xc = -4.2 + prog.get_value() * 8.2
            xt = xc - 0.35 * bw
            ys = 1.12 * t_amp * np.exp(-((xs_r - xt) ** 2) / (2 * 0.92 ** 2)) * np.cos(5.3 * (xs_r - xt))
            return make_wave(axes, xs_r, ys, PALETTE["green"], width=4.2, opacity=wave_fade.get_value())

        inc_m, ref_m, dec_m, trn_m = (always_redraw(f) for f in (inc_fn, ref_fn, dec_fn, trn_fn))
        legend = VGroup(
            txt("Incoming", size=20, color=PALETTE["cyan"]),
            txt("Steep Decay", size=20, color=PALETTE["amber"]),
            txt("Leaked Wave", size=20, color=PALETTE["green"]),
        ).arrange(RIGHT, buff=0.75).move_to([0.0, -2.14, 0])

        self.add(inc_m, ref_m, dec_m, trn_m)
        self.play_timed(Create(baseline), FadeIn(wall_grp), FadeIn(decay_guide), FadeIn(legend), run_time=0.45)
        self.play_timed(prog.animate(rate_func=linear).set_value(0.56), run_time=2.55)
        # Brief breath across silence mute_window (22.38 - 22.64)
        self.wait_until(b7["end"])

        # HERO REVEAL #2 — NOT ZERO (pops on "Not zero." 22.66 - 23.24)
        leak_ring = Circle(radius=0.62, stroke_color=PALETTE["green"], stroke_width=3.2).move_to(axes.c2p(3.15, 0.0))
        hero_nz = make_pill(
            "NOT ZERO  ≠ 0", fg=PALETTE["green"], bg=PALETTE["surface_0"], stroke=PALETTE["green"],
            size=26, height=0.68, mono=True,
        ).next_to(leak_ring, UP, buff=0.22)
        self.play_timed(
            prog.animate(rate_func=linear).set_value(0.95),
            cam.animate(rate_func=smooth).set(width=12.6).move_to([1.65, -0.05, 0]),
            Create(leak_ring),
            FadeIn(hero_nz, scale=0.84),
            run_time=1.10,
        )
        # Exit cleanly before b09_chip_macro.mp4 enters at 24.50s
        self.wait_until(b8["end"] - 0.30)
        self.play_timed(
            wave_fade.animate.set_value(0.0),
            FadeOut(baseline), FadeOut(wall_grp), FadeOut(decay_guide),
            FadeOut(legend), FadeOut(leak_ring), FadeOut(hero_nz),
            cam.animate(rate_func=smooth).set(width=self._base_fw).move_to(ORIGIN),
            run_time=0.25,
        )
        self.remove(inc_m, ref_m, dec_m, trn_m)
        self.wait_until(b8["end"])

        # ---- BEAT 09: NAND Flash Cell Cross-Section (29.540 - 35.320) ----
        b = self.beats["b09"]
        cx = -1.65
        cw = 5.30

        def layer_box(y0: float, y1: float, fill: str, stroke: str, opacity: float = 0.92) -> Rectangle:
            return Rectangle(
                width=cw, height=y1 - y0,
                fill_color=fill, fill_opacity=opacity,
                stroke_color=stroke, stroke_width=2.3,
            ).move_to([cx, (y0 + y1) / 2, 0])

        stack_shadow = Rectangle(
            width=cw, height=3.88, fill_color=PALETTE["shadow"], fill_opacity=0.45, stroke_width=0,
        ).move_to([cx + 0.12, -0.62, 0])
        ch_box = layer_box(-2.42, -1.48, PALETTE["surface_0"], "#475569")
        ch_hatch = make_hatch(ch_box, spacing=0.30, color="#334155", opacity=0.32)
        tox_box = layer_box(-1.48, -1.06, PALETTE["amber"], PALETTE["amber"], opacity=0.28)
        fg_box = layer_box(-1.06, 0.12, "#172554", PALETTE["cyan"], opacity=0.90)
        cox_box = layer_box(0.12, 0.64, PALETTE["surface_2"], "#64748B", opacity=0.94)
        cg_box = layer_box(0.64, 1.42, "#334155", "#CBD5E1", opacity=0.96)
        cg_lead = Line([cx, 1.42, 0], [cx, 1.80, 0], color="#CBD5E1", stroke_width=3.0)
        stack_all = VGroup(stack_shadow, ch_box, ch_hatch, tox_box, fg_box, cox_box, cg_box, cg_lead)

        right_edge = cx + cw / 2 + 0.08
        lbl_cg = make_callout("Control Gate", np.array([right_edge, cg_box.get_y(), 0]), RIGHT, "#F1F5F9")
        lbl_fg = make_callout("Floating Gate", np.array([right_edge, fg_box.get_y(), 0]), RIGHT, PALETTE["cyan"])
        lbl_tox = make_callout("Tunnel Oxide (SiO₂)", np.array([right_edge, tox_box.get_y(), 0]), RIGHT, PALETTE["amber"], mono=False)
        lbl_ch = make_callout("Silicon Channel", np.array([right_edge, ch_box.get_y(), 0]), RIGHT, PALETTE["muted"])
        labels_grp = VGroup(lbl_cg, lbl_fg, lbl_tox, lbl_ch)

        e_starts = [[cx - 1.5, -1.96, 0], [cx - 0.5, -1.96, 0], [cx + 0.5, -1.96, 0], [cx + 1.5, -1.96, 0]]
        electrons = VGroup(*[make_glow(p, radius=0.145, color=PALETTE["cyan"]) for p in e_starts])

        self.play_timed(FadeIn(stack_all), run_time=0.65)
        # Hold labels until b09_chip_macro.mp4 finishes clearing at 26.75s
        self.wait_until(26.78)
        self.play_timed(FadeIn(labels_grp, shift=LEFT * 0.14), FadeIn(electrons, scale=0.65), run_time=0.70)

        gap_hi = Rectangle(
            width=cw + 0.16, height=0.54, stroke_color=PALETTE["amber"], stroke_width=3.2, fill_opacity=0,
        ).move_to(tox_box.get_center())
        self.play_timed(
            Create(gap_hi),
            electrons.animate.shift(RIGHT * 0.20),
            cam.animate(rate_func=smooth).set(width=12.8).move_to([-0.55, -0.35, 0]),
            run_time=0.70,
        )
        self.play_timed(FadeOut(gap_hi), electrons.animate.shift(LEFT * 0.20), run_time=0.45)
        self.play_timed(electrons.animate(rate_func=there_and_back).shift(UP * 0.08), run_time=1.35)
        self.wait_until(b["end"])

        # ---- BEAT 10: +20V Voltage Spike -> Tunneling Into Floating Gate (35.320 - 40.700) ----
        b = self.beats["b10"]
        # HERO REVEAL #3 — +20V PULSE
        volt_grp = make_pill(
            "+20V PULSE", fg=PALETTE["yellow"], bg="#422006", stroke=PALETTE["yellow"],
            size=25, height=0.62, mono=True,
        ).move_to([cx, 2.08, 0])
        cg_glow = Rectangle(
            width=cw, height=0.78,
            stroke_color=PALETTE["yellow"], stroke_width=4.0,
            fill_color=PALETTE["yellow"], fill_opacity=0.18,
        ).move_to(cg_box.get_center())
        paths_grp = VGroup(*[
            DashedLine([cx + dx, -1.96, 0], [cx + dx, -0.48, 0], dash_length=0.10, stroke_color=PALETTE["yellow"], stroke_width=2.0, stroke_opacity=0.55)
            for dx in (-1.5, -0.5, 0.5, 1.5)
        ])

        self.play_timed(
            FadeIn(volt_grp, scale=0.82), FadeIn(cg_glow), FadeIn(paths_grp),
            cam.animate(rate_func=smooth).set(width=11.4).move_to([cx + 0.55, -0.20, 0]),
            run_time=0.55,
        )
        self.wait_until(31.80)
        e_targets = [[cx + dx, -0.48, 0] for dx in (-1.5, -0.5, 0.5, 1.5)]
        self.play_timed(
            *[el.animate.move_to(pt) for el, pt in zip(electrons, e_targets)],
            run_time=2.20,
            rate_func=smooth,
        )
        self.play_timed(
            FadeOut(paths_grp), FadeOut(cg_glow), FadeOut(volt_grp),
            cam.animate(rate_func=smooth).set(width=self._base_fw).move_to(ORIGIN),
            run_time=0.45,
        )
        self.play_timed(*[el.animate(rate_func=there_and_back).scale(1.10) for el in electrons], run_time=0.65)
        self.wait_until(b["end"])

        # ---- BEAT 11: Power Off -> 4-Cell Array + Retention Counter (40.700 - 46.170) ----
        b = self.beats["b11"]
        rx = 3.85

        # Fix 00:41 text ghosting: clear callout labels COMPLETELY before NO POWER enters
        self.play_timed(FadeOut(labels_grp, shift=RIGHT * 0.12), run_time=0.22)

        bat_body = RoundedRectangle(corner_radius=0.05, width=0.92, height=0.46, stroke_color=PALETTE["red"], stroke_width=2.6, fill_opacity=0)
        bat_tip = Rectangle(width=0.10, height=0.22, fill_color=PALETTE["red"], fill_opacity=1.0, stroke_width=0).next_to(bat_body, RIGHT, buff=0.02)
        bat_slash = Line([-0.52, -0.30, 0], [0.52, 0.30, 0], color=PALETTE["red"], stroke_width=3.2)
        pwr_grp = VGroup(VGroup(bat_body, bat_tip, bat_slash), txt("NO POWER", size=24, color=PALETTE["red"], bold=True)).arrange(RIGHT, buff=0.22).move_to([rx, 1.15, 0])

        fg_lock_glow = Rectangle(
            width=cw, height=1.18,
            stroke_color=PALETTE["green"], stroke_width=3.8,
            fill_color=PALETTE["green"], fill_opacity=0.12,
        ).move_to(fg_box.get_center())

        self.play_timed(FadeIn(fg_lock_glow), FadeIn(pwr_grp, shift=DOWN * 0.12), run_time=0.50)

        # Physically accurate 4-cell mini NAND array (Charged = 0, Empty = 1)
        array_grp = make_mini_nand_array([rx, -0.30, 0], bits=(0, 1, 0, 1))
        yrs = ValueTracker(0.0)
        yr_fade = ValueTracker(0.0)

        def make_yr_badge() -> VGroup:
            val = int(round(yrs.get_value()))
            pill = RoundedRectangle(
                corner_radius=0.12, width=2.85, height=0.54,
                fill_color=PALETTE["surface_0"], fill_opacity=0.92 * yr_fade.get_value(),
                stroke_color=PALETTE["cyan"], stroke_width=2.0, stroke_opacity=0.85 * yr_fade.get_value(),
            ).move_to([rx, -1.92, 0])
            label = txt(f"Retained: {val:>2d}+ yrs", size=20, color=PALETTE["cyan"], bold=True, mono=True)
            label.set_opacity(yr_fade.get_value()).move_to(pill.get_center())
            return VGroup(pill, label)

        yr_badge = always_redraw(make_yr_badge)
        self.add(yr_badge)
        self.play_timed(GrowFromCenter(array_grp), yr_fade.animate.set_value(1.0), run_time=0.80)
        self.play_timed(
            yrs.animate(rate_func=linear).set_value(10.0),
            cam.animate(rate_func=smooth).set(width=13.0).move_to([0.75, -0.22, 0]),
            fg_lock_glow.animate(rate_func=there_and_back).set_stroke(opacity=0.38),
            run_time=3.45,
        )
        self.wait_until(b["end"] - 0.30)

        cell_all = VGroup(stack_all, electrons, fg_lock_glow, pwr_grp, array_grp)
        watermark.clear_updaters()
        self.play_timed(FadeOut(cell_all), FadeOut(watermark), yr_fade.animate.set_value(0.0), run_time=0.30)
        self.remove(yr_badge)
        self.wait_until(b["end"])

        # ---- BEAT 12: Clean 2s Closing Brand Card (46.170 - 48.170) ----
        b = self.beats["b12"]
        cam.set(width=self._base_fw).move_to(ORIGIN)
        brand = txt(b["title"], size=60, color=PALETTE["text"], bold=True)
        rule = Line(LEFT * 2.1, RIGHT * 2.1, color=PALETTE["amber"], stroke_width=3.6)
        tag = txt(b["subtitle"], size=28, color=PALETTE["muted"])
        end_grp = VGroup(brand, rule, tag).arrange(DOWN, buff=0.24).move_to(ORIGIN)
        self.play_timed(FadeIn(end_grp, scale=0.92), run_time=0.25)
        self.play_timed(end_grp.animate(rate_func=smooth).scale(1.05), run_time=1.75)
        self.wait_until(b["end"])
