"""Generic declarative Manim scene rendering 9 reusable kinetic archetypes in 16:9 and 9:16.

Env vars:
  SCENE_PLAN_JSON  Path to scene_plan.json (required)
  BEATS_JSON       Path to beats.json (required)
  WORDS_JSON       Optional path to words_en_fixed.json for word-locked cues
  CHANNEL_YAML     Optional path to channels/<slug>/channel.yaml
  STRICT_LAYOUT    If "1", raise on any safe-zone violation before finishing a beat
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
from manim import (
    Arrow,
    Circle,
    Create,
    DashedLine,
    DOWN,
    Dot,
    FadeIn,
    FadeOut,
    GrowArrow,
    GrowFromCenter,
    Indicate,
    LEFT,
    Line,
    ORIGIN,
    Polygon,
    RIGHT,
    Rectangle,
    ReplacementTransform,
    UP,
    UL,
    UR,
    VGroup,
    smooth,
    there_and_back,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.scene_plan import load_channel_yaml, resolve_cue_time, validate_scene_plan  # noqa: E402
from ilm_theme import PALETTE, make_bg_field, make_bg_field_vertical, make_callout, make_hatch, make_pill, txt  # noqa: E402
import kinetic_core as kc  # noqa: E402

COLOR_MAP: dict[str, str] = {
    "hot": kc.HEX_HOT,
    "hot_soft": kc.HEX_HOT_SOFT,
    "cold": kc.HEX_COLD,
    "ice": kc.HEX_ICE,
    "ok": kc.HEX_OK,
    "cyan": PALETTE["cyan"],
    "amber": PALETTE["amber"],
    "red": PALETTE["red"],
    "yellow": PALETTE["yellow"],
    "slate": kc.HEX_SLATE,
    "muted": PALETTE["muted"],
    "text": PALETTE["text"],
    "border": PALETTE["border"],
}


def _col(name: str | None, fallback: str = PALETTE["cyan"]) -> str:
    if not name:
        return fallback
    return COLOR_MAP.get(name, name)


def _curve_fn(spec: dict[str, Any]) -> Callable[[float], float]:
    if "exp_decay" in spec:
        cfg = spec["exp_decay"]
        y0 = float(cfg.get("y0", 90.0))
        k = float(cfg.get("k", 0.22))
        y_inf = float(cfg.get("y_inf", 0.0))
        return lambda t, _y0=y0, _k=k, _yi=y_inf: _yi + (_y0 - _yi) * float(np.exp(-_k * t))
    pts = sorted([(float(x), float(y)) for x, y in spec["points"]], key=lambda p: p[0])
    xs = np.array([p[0] for p in pts], dtype=float)
    ys = np.array([p[1] for p in pts], dtype=float)
    return lambda t, _xs=xs, _ys=ys: float(np.interp(t, _xs, _ys))


def _dir_vec(code: str) -> Any:
    return {"UP": UP, "DOWN": DOWN, "LEFT": LEFT, "RIGHT": RIGHT, "UL": UL, "UR": UR}.get(code.upper(), UR)


class ArchetypeScene(kc.TimedKineticScene):
    """Drives any episode from scene_plan.json + beats.json using 9 battle-tested archetypes."""

    def construct(self) -> None:
        plan_path = Path(os.environ["SCENE_PLAN_JSON"])
        beats_path = Path(os.environ["BEATS_JSON"])
        words_path = Path(os.environ["WORDS_JSON"]) if os.environ.get("WORDS_JSON") else None
        chan_path = Path(os.environ["CHANNEL_YAML"]) if os.environ.get("CHANNEL_YAML") else None
        self.strict_layout = os.environ.get("STRICT_LAYOUT", "0") == "1"

        self.scene_plan = json.loads(plan_path.read_text(encoding="utf-8"))
        self.init_beats(beats_path)
        self.words_doc = json.loads(words_path.read_text(encoding="utf-8")) if (words_path and words_path.is_file()) else None
        self.channel_cfg = load_channel_yaml(chan_path) if (chan_path and chan_path.is_file()) else None

        errors, warnings = validate_scene_plan(self.scene_plan, self.beats_data, self.channel_cfg)
        for w in warnings:
            print(f"[WARN] {w}")
        if errors:
            raise ValueError("Invalid scene_plan.json:\n  - " + "\n  - ".join(errors))

        self.fmt = self.scene_plan["format"]
        self.is_short = self.fmt == "short"
        self.frame_w, self.frame_h = kc.setup_canvas(self.fmt)
        self.camera.background_color = PALETTE["bg"]
        self.camera.frame.set(width=self.frame_w, height=self.frame_h).move_to(ORIGIN)
        self.add(make_bg_field_vertical() if self.is_short else make_bg_field())

        nominal_dur = {
            "vs_compare": 4.0,
            "mechanism_flow": 3.8,
            "dual_curve_graph": 5.6,
            "particle_chamber": 3.8,
            "timeline_rail": 4.0,
            "study_vs_study": 3.2,
            "factor_hub": 4.0,
            "race_bars": 4.3,
            "verdict_card": 3.8,
        }
        strict_timing = os.environ.get("STRICT_TIMING", "0") == "1"

        beats = self.scene_plan["beats"]
        for idx, entry in enumerate(beats):
            bid = str(entry["id"])
            accent = _col(entry.get("accent"), PALETTE["cyan"])
            arch = entry["archetype"]
            is_last = idx == len(beats) - 1
            b_start = float(self.b[bid]["start"])
            b_end = float(self.b[bid]["end"])
            b_dur = max(0.8, b_end - b_start)
            wipe_rt = 0.0 if is_last else min(0.28, b_dur * 0.09)

            self.at(b_start)
            self._beat_deadline = b_end - wipe_rt
            self._beat_scale = min(1.0, max(0.35, b_dur / 3.5))

            if idx == 0:
                fn = kc.make_header_vertical if self.is_short else kc.make_header
                self.hdr = fn(self.b[bid]["title"], self.b[bid].get("subtitle", ""), accent=accent)
                self.anim(FadeIn(self.hdr, shift=DOWN * 0.12), run_time=0.28)
            else:
                self.swap_header(bid, accent, vertical=self.is_short)

            avail = max(0.45, (b_end - wipe_rt) - self.elapsed)
            self._beat_scale = min(1.0, max(0.18, avail / nominal_dur.get(arch, 3.8)))

            params = entry.get("params") or {}
            handler = getattr(self, f"_arch_{arch}", None)
            if handler is None:
                raise NotImplementedError(f"Archetype handler missing: {arch}")
            handler(bid, b_start, b_end, accent, params)

            # Safe-zone guardrail check on rendered stage (excluding header)
            issues = kc.check_safe_zone(self.stage, fmt=self.fmt, label=f"{bid}:{arch}")
            if issues:
                msg = f"[LAYOUT] {'; '.join(issues)}"
                if self.strict_layout:
                    raise AssertionError(msg)
                print(msg)

            self._beat_scale = 1.0
            if not is_last:
                self._beat_deadline = b_end
                self.at(b_end - wipe_rt)
                self.wipe_out_stage(
                    shift=LEFT * 0.50 if not self.is_short else DOWN * 0.45,
                    run_time=wipe_rt,
                    wipe_hdr=True,
                )
            else:
                self._beat_deadline = None
                self.at(b_end)
                self.stop_updaters()

            drift = self.elapsed - b_end
            if abs(drift) > 0.25:
                msg = f"[TIMING] {bid}:{arch} drift={drift:+.2f}s (elapsed={self.elapsed:.2f}s, end={b_end:.2f}s)"
                if strict_timing:
                    raise AssertionError(msg)
                print(msg)
        self._beat_deadline = None
        self._beat_scale = 1.0

    def _t(self, b_start: float, b_end: float, frac: float) -> float:
        span = max(0.4, b_end - b_start)
        max_frac = 0.88 if span >= 5.5 else 0.54
        return b_start + max(0.0, min(max_frac, frac * (max_frac / 0.90))) * span

    # ------------------------------------------------------------------
    # 1. vs_compare — side-by-side (or stacked) live beakers + verdict
    # ------------------------------------------------------------------
    def _arch_vs_compare(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        left_p, right_p = p["left"], p["right"]
        l_col = _col(left_p.get("color"), kc.HEX_HOT)
        r_col = _col(right_p.get("color"), kc.HEX_COLD)
        l_vt = self.reg_vt(float(left_p.get("level", 0.72)))
        r_vt = self.reg_vt(float(right_p.get("level", 0.72)))

        if self.is_short:
            l_pos, r_pos, bw, bh = [0.0, 2.65, 0.0], [0.0, -1.25, 0.0], 2.05, 1.90
            vs_pos, st_pos = [0.0, 0.65, 0.0], [0.0, -3.35, 0.0]
        else:
            l_pos, r_pos, bw, bh = [-2.95, 0.08, 0.0], [2.95, 0.08, 0.0], 2.15, 2.55
            vs_pos, st_pos = [0.0, 0.35, 0.0], [0.0, -2.35, 0.0]

        lb, l_refs = kc.make_live_beaker(l_pos, bw, bh, l_col, l_vt, border_color=l_col, label=str(left_p.get("label", "A")), frost=bool(left_p.get("frost", False)))
        rb, r_refs = kc.make_live_beaker(r_pos, bw, bh, r_col, r_vt, border_color=r_col, label=str(right_p.get("label", "B")), frost=bool(right_p.get("frost", False)))
        extras = VGroup()
        if left_p.get("steam"):
            extras.add(kc.attach_steam(l_pos[0], l_pos[1] + bh * 0.5 + 0.08, bw * 0.58, height=0.44, count=6, color=l_col))
        if right_p.get("steam"):
            extras.add(kc.attach_steam(r_pos[0], r_pos[1] + bh * 0.5 + 0.08, bw * 0.58, height=0.44, count=6, color=r_col))

        vs = make_pill(str(p.get("vs_label", "VS")), PALETTE["text"], PALETTE["surface_1"], PALETTE["cyan"], size=20, height=0.48).move_to(vs_pos)
        status_1 = kc.make_status_pill(str(p.get("badge", "COMPARING...")), accent, st_pos, size=16, height=0.44)
        verdict = kc.make_status_pill(str(p.get("verdict", "")), _col(p.get("verdict_color"), kc.HEX_OK), st_pos, size=16, height=0.44) if p.get("verdict") else None

        _vs_ov = kc.check_overlaps([("left", lb), ("vs", vs), ("right", rb), ("status", status_1)], pad=0.05)
        if _vs_ov and self.strict_layout:
            raise AssertionError(f"[OVERLAP] {bid}:vs_compare: " + "; ".join(_vs_ov))
        win_side = p.get("winner")
        win_ring = None
        if win_side in ("left", "right"):
            target_bk = lb if win_side == "left" else rb
            win_ring = kc.pulse_ring(
                target_bk.get_center(),
                target_bk.width + 0.30,
                target_bk.height + 0.28,
                _col(p.get("verdict_color"), kc.HEX_OK),
                corner_radius=0.22,
            )

        self.anim(FadeIn(lb, shift=RIGHT * 0.25), FadeIn(extras), run_time=0.45)
        self.at(self._t(bs, be, 0.22))
        self.anim(FadeIn(rb, shift=LEFT * 0.25), FadeIn(vs, scale=0.75), run_time=0.44)
        self.at(self._t(bs, be, 0.44))
        self.anim(*kc.beaker_dim_anims(l_refs, 0.42), Indicate(rb[3], scale_factor=1.04, color=r_col), run_time=0.40)
        self.at(self._t(bs, be, 0.60))
        self.anim(*kc.beaker_dim_anims(l_refs, 1.0), FadeIn(status_1, shift=UP * 0.14), run_time=0.38)

        stage = VGroup(lb, rb, extras, vs)
        if verdict is not None:
            self.at(self._t(bs, be, 0.78))
            anims = [ReplacementTransform(status_1, verdict)]
            if win_ring is not None:
                anims.append(FadeIn(win_ring, scale=0.88))
                stage.add(win_ring)
            self.anim(*anims, run_time=0.42)
            self.anim(Indicate(verdict, scale_factor=1.06, color=_col(p.get("verdict_color"), kc.HEX_OK)), run_time=0.34)
            stage.add(verdict)
            self.punch_zoom(0.965, run_time=0.16)
        else:
            stage.add(status_1)
        self.stage = stage

    # ------------------------------------------------------------------
    # 2. mechanism_flow — source card/beaker -> arrow -> grid/steps
    # ------------------------------------------------------------------
    def _arch_mechanism_flow(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        src_col = _col(p.get("source_color"), kc.HEX_HOT)
        steps = [str(s) for s in p["steps"]][:4]
        src_lv = self.reg_vt(0.72)

        if self.is_short:
            src_pos, dst_pos, dw, dh = [0.0, 3.00, 0.0], [0.0, -0.58, 0.0], 5.6, 2.55
            arr = Arrow([0.0, 1.46, 0.0], [0.0, 0.84, 0.0], buff=0.0, color=accent, stroke_width=3.8)
            bot_pos = [0.0, -3.15, 0.0]
        else:
            src_pos, dst_pos, dw, dh = [-3.95, 0.12, 0.0], [2.45, 0.12, 0.0], 4.85, 2.55
            arr = Arrow([-2.30, 0.12, 0.0], [-0.10, 0.12, 0.0], buff=0.0, color=accent, stroke_width=3.8)
            bot_pos = [0.0, -2.15, 0.0]

        src_bk, _ = kc.make_live_beaker(src_pos, 2.05, 1.95, src_col, src_lv, border_color=src_col, label=str(p.get("source_label", "INPUT")))
        steam = kc.attach_steam(src_pos[0], src_pos[1] + 1.05, 1.15, height=0.38, count=6, color=src_col) if p.get("steam") else VGroup()
        dst_card = kc.make_card(dw, dh, border_color=accent).move_to(dst_pos)
        step_pills = VGroup(*[
            make_pill(s, PALETTE["text"], PALETTE["surface_1"], accent, size=14 if not self.is_short else 15, height=0.46)
            for s in steps
        ])
        _mf_ov = kc.check_overlaps([("src", src_bk), ("arrow", arr), ("dst", dst_card)], pad=0.04)
        if _mf_ov and self.strict_layout:
            raise AssertionError(f"[OVERLAP] {bid}:mechanism_flow: " + "; ".join(_mf_ov))
        if len(step_pills) <= 3:
            step_pills.arrange(DOWN, buff=0.22).move_to(dst_card.get_center())
        else:
            step_pills.arrange_in_grid(rows=2, cols=2, buff=(0.24, 0.24)).move_to(dst_card.get_center())
            if step_pills.width > dw - 0.36:
                step_pills.scale_to_fit_width(dw - 0.36)

        foot = kc.make_status_pill(str(p.get("takeaway", "")), accent, bot_pos, size=16, height=0.44) if p.get("takeaway") else None
        self.anim(FadeIn(src_bk, shift=RIGHT * 0.2), FadeIn(steam), run_time=0.45)
        self.at(self._t(bs, be, 0.20))
        self.anim(GrowArrow(arr), FadeIn(dst_card), run_time=0.46)
        for i, pill in enumerate(step_pills):
            self.at(self._t(bs, be, 0.32 + i * 0.12))
            self.anim(FadeIn(pill, shift=UP * 0.12), run_time=0.28)

        stage = VGroup(src_bk, steam, arr, dst_card, step_pills)
        if foot is not None:
            self.at(self._t(bs, be, 0.80))
            self.reveal_then_pulse(foot, pulse_color=accent, shift=UP * 0.12)
            stage.add(foot)
        self.stage = stage

    # ------------------------------------------------------------------
    # 3. dual_curve_graph — live ValueTracker dots tracing curves + flags
    # ------------------------------------------------------------------
    def _arch_dual_curve_graph(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        xr = p.get("x_range", [0, 10, 2])
        yr = p.get("y_range", [0, 100, 20])
        flags_txt = [str(f) for f in (p.get("flags") or [])][:3]
        if self.is_short:
            ax = kc.make_base_axes(5.8, 3.4, xr, yr).move_to([0.0, 1.45, 0.0])
            flags_pos, bot_pos = [0.0, -1.75, 0.0], [0.0, -3.35, 0.0]
        else:
            has_flags = bool(flags_txt)
            ax = kc.make_base_axes(7.3 if has_flags else 9.0, 3.75, xr, yr).move_to([-1.55 if has_flags else 0.0, -0.08, 0.0])
            flags_pos, bot_pos = [4.55, 0.0, 0.0], [-1.55 if has_flags else 0.0, -2.42, 0.0]

        x_lbl = txt(str(p.get("x_label", "Time")), size=15, color=PALETTE["muted"]).next_to(ax, DOWN, buff=0.14).align_to(ax.x_axis, RIGHT)
        y_lbl = txt(str(p.get("y_label", "Value")), size=15, color=PALETTE["muted"]).next_to(ax.y_axis, UP, buff=0.12)
        stage = VGroup(ax, x_lbl, y_lbl)

        self.anim(Create(ax), FadeIn(x_lbl), FadeIn(y_lbl), run_time=0.48)

        if "threshold" in p and p["threshold"] is not None:
            ty = float(p["threshold"])
            tline = DashedLine(ax.c2p(xr[0], ty), ax.c2p(xr[1], ty), color=kc.HEX_ICE, stroke_width=2.0, stroke_opacity=0.75)
            self.anim(Create(tline), run_time=0.36)
            stage.add(tline)

        x_end = float(xr[1]) - 0.15
        for idx, cspec in enumerate(p["curves"][:2]):
            cc = _col(cspec.get("color"), kc.HEX_HOT if idx == 0 else kc.HEX_COLD)
            fn = _curve_fn(cspec)
            curve = ax.plot(fn, x_range=[float(xr[0]), x_end, max(0.08, (x_end - float(xr[0])) / 90.0)], color=cc, stroke_width=3.8)
            vt = self.reg_vt(float(xr[0]))
            dot = kc.make_live_curve_dot(ax, fn, vt, cc, radius=0.085)
            self.at(self._t(bs, be, 0.18 + idx * 0.28))
            self.anim(FadeIn(dot), Create(curve), vt.animate.set_value(x_end), run_time=1.05, rate_func=smooth)
            stage.add(curve, dot)
            if cspec.get("callout"):
                cx = float(cspec.get("callout_x", (float(xr[0]) + x_end) * 0.5))
                co = make_callout(str(cspec["callout"]), ax.c2p(cx, fn(cx)), _dir_vec(str(cspec.get("callout_dir", "UR"))), color=cc, tick_len=0.45, size=14)
                self.anim(FadeIn(co), run_time=0.30)
                stage.add(co)

        if flags_txt:
            flags = VGroup(*[
                make_pill(f, PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=14, height=0.42)
                for f in flags_txt
            ]).arrange(DOWN, buff=0.26).move_to(flags_pos)
            for i, fl in enumerate(flags):
                self.at(self._t(bs, be, 0.65 + i * 0.08))
                self.anim(FadeIn(fl, shift=LEFT * 0.20), run_time=0.28)
            stage.add(flags)

        if p.get("takeaway"):
            pill = kc.make_status_pill(str(p["takeaway"]), accent, bot_pos, size=15, height=0.42)
            self.at(self._t(bs, be, 0.85))
            self.reveal_then_pulse(pill, pulse_color=accent, shift=UP * 0.10)
            stage.add(pill)
        self.stage = stage

    # ------------------------------------------------------------------
    # 4. particle_chamber — continuous convection loops OR rising bubbles
    # ------------------------------------------------------------------
    def _arch_particle_chamber(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        mode = str(p.get("mode", "convection"))
        l_col = _col(p.get("left_color"), kc.HEX_HOT)
        r_col = _col(p.get("right_color"), kc.HEX_COLD)
        l_lv, r_lv = self.reg_vt(0.76), self.reg_vt(0.76)

        if self.is_short:
            lp, rp, bw, bh = [-1.85, 1.55, 0.0], [1.85, 1.55, 0.0], 2.15, 2.25
            bot_pos = [0.0, -2.55, 0.0]
        else:
            lp, rp, bw, bh = [-3.55, 0.0, 0.0], [3.55, 0.0, 0.0], 2.65, 2.75
            bot_pos = [0.0, -2.42, 0.0]

        lb, l_refs = kc.make_live_beaker(lp, bw, bh, l_col, l_lv, border_color=l_col, label=str(p.get("left_label", "HOT")))
        rb, _ = kc.make_live_beaker(rp, bw, bh, r_col, r_lv, border_color=r_col, label=str(p.get("right_label", "COLD")))

        if mode == "bubbles":
            lp_fx = kc.attach_bubbles(lp, bw, bh, fill_frac=0.76, count=int(p.get("left_count", 4)), speed=0.22, color="#FEF08A")
            rp_fx = kc.attach_bubbles(rp, bw, bh, fill_frac=0.76, count=int(p.get("right_count", 22)), speed=0.26, color="#E0F2FE")
        else:
            lp_fx = VGroup(
                kc.make_convection_loops([lp[0], lp[1] - 0.12, 0.0], bw - 0.35, bh - 0.55, "#FEF08A", strong=True),
                kc.make_convection_dots([lp[0], lp[1] - 0.12, 0.0], bw - 0.35, bh - 0.55, "#FEF08A", speed=0.68, dots_per_loop=5, radius=0.06),
            )
            rp_fx = VGroup(
                kc.make_convection_loops([rp[0], rp[1] - 0.12, 0.0], bw - 0.35, bh - 0.55, "#E0F2FE", strong=False),
                kc.make_convection_dots([rp[0], rp[1] - 0.12, 0.0], bw - 0.35, bh - 0.55, "#E0F2FE", speed=0.17, dots_per_loop=4, radius=0.05),
            )

        self.anim(FadeIn(lb, shift=RIGHT * 0.25), FadeIn(lp_fx), run_time=0.50)
        self.at(self._t(bs, be, 0.28))
        self.anim(*kc.beaker_dim_anims(l_refs, 0.45), FadeIn(rb, shift=LEFT * 0.25), FadeIn(rp_fx), run_time=0.55)
        self.at(self._t(bs, be, 0.52))
        self.anim(*kc.beaker_dim_anims(l_refs, 1.0), run_time=0.32)

        stage = VGroup(lb, rb, lp_fx, rp_fx)
        notes = [str(n) for n in (p.get("notes") or [])][:3]
        if notes:
            center_x, start_y = (0.0, -0.55) if self.is_short else (0.0, 0.65)
            n_pills = VGroup(*[
                make_pill(n, accent, PALETTE["surface_1"], accent, size=14, height=0.42)
                for n in notes
            ]).arrange(DOWN, buff=0.22).move_to([center_x, start_y, 0.0])
            for npill in n_pills:
                self.anim(FadeIn(npill, scale=0.88), run_time=0.30)
            stage.add(n_pills)

        if p.get("takeaway"):
            pill = kc.make_status_pill(str(p["takeaway"]), accent, bot_pos, size=15, height=0.42)
            self.at(self._t(bs, be, 0.80))
            self.reveal_then_pulse(pill, pulse_color=accent, shift=UP * 0.12)
            stage.add(pill)
        self.stage = stage

    # ------------------------------------------------------------------
    # 5. timeline_rail — horizontal (long) / vertical (short) animated rail
    # ------------------------------------------------------------------
    def _arch_timeline_rail(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        raw_nodes = p["nodes"][:5]
        count = len(raw_nodes)
        stage = VGroup()
        nodes = VGroup()
        labels = VGroup()

        if self.is_short:
            ys = np.linspace(3.15, -1.75, count)
            rail = Line([-1.95, 3.35, 0.0], [-1.95, -1.95, 0.0], stroke_color=accent, stroke_width=3.6)
            runner = Dot([-1.95, float(ys[0]), 0.0], radius=0.14, color=PALETTE["yellow"], fill_opacity=1.0, stroke_color=accent, stroke_width=2.2)
            node_pts = [np.array([-1.95, float(y), 0.0]) for y in ys]
            for pt, nd in zip(node_pts, raw_nodes):
                dot = Dot(pt, radius=0.12, color=accent, fill_opacity=1.0)
                tk = Line(pt, pt + RIGHT * 0.45, stroke_color=PALETTE["muted"], stroke_width=2.0)
                box = VGroup(
                    txt(str(nd["year"]), size=20, color=accent, bold=True, mono=True),
                    txt(str(nd["label"]), size=15, color=PALETTE["text"]),
                ).arrange(DOWN, buff=0.06, aligned_edge=LEFT).next_to(tk, RIGHT, buff=0.16)
                nodes.add(VGroup(dot, tk))
                labels.add(box)
            bot_pos = [0.0, -3.25, 0.0]
        else:
            xs = np.linspace(-4.7, 4.7, count)
            rail = Line([-5.4, 0.0, 0.0], [5.4, 0.0, 0.0], stroke_color=accent, stroke_width=3.6)
            runner = Dot([float(xs[0]), 0.0, 0.0], radius=0.15, color=PALETTE["yellow"], fill_opacity=1.0, stroke_color=accent, stroke_width=2.4)
            node_pts = [np.array([float(x), 0.0, 0.0]) for x in xs]
            for i, (pt, nd) in enumerate(zip(node_pts, raw_nodes)):
                d_vec = UP if i % 2 == 0 else DOWN
                dot = Dot(pt, radius=0.13, color=accent, fill_opacity=1.0)
                tk = Line(pt, pt + d_vec * 0.52, stroke_color=PALETTE["muted"], stroke_width=2.0)
                box = VGroup(
                    txt(str(nd["year"]), size=20, color=accent, bold=True, mono=True),
                    txt(str(nd["label"]), size=15, color=PALETTE["text"]),
                ).arrange(DOWN, buff=0.08).next_to(tk, d_vec, buff=0.14)
                nodes.add(VGroup(dot, tk))
                labels.add(box)
            bot_pos = [0.0, -2.35, 0.0]

        self.anim(Create(rail), FadeIn(runner, scale=0.6), run_time=0.45)
        for i in range(count):
            self.at(self._t(bs, be, 0.14 + i * (0.64 / max(1, count))))
            self.anim(runner.animate.move_to(node_pts[i]), GrowFromCenter(nodes[i]), FadeIn(labels[i], shift=UP * 0.08), run_time=0.44)
        stage.add(rail, nodes, labels, runner)

        if p.get("takeaway"):
            pill = kc.make_status_pill(str(p["takeaway"]), PALETTE["cyan"], bot_pos, size=16, height=0.44)
            self.at(self._t(bs, be, 0.84))
            self.reveal_then_pulse(pill, pulse_color=PALETTE["cyan"], shift=UP * 0.12)
            stage.add(pill)
        self.stage = stage

    # ------------------------------------------------------------------
    # 6. study_vs_study — split evidence cards + optional optical bead
    # ------------------------------------------------------------------
    def _arch_study_vs_study(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        left_p, right_p = p["left"], p["right"]
        l_col = _col(left_p.get("color"), PALETTE["red"])
        r_col = _col(right_p.get("color"), PALETTE["cyan"])
        if self.is_short:
            cw, ch, lp, rp = 6.1, 2.55, [0.0, 2.05, 0.0], [0.0, -1.20, 0.0]
        else:
            cw, ch, lp, rp = 5.15, 3.55, [-3.30, -0.18, 0.0], [3.30, -0.18, 0.0]

        def _build_card(spec: dict[str, Any], pos: list[float], col: str) -> tuple[VGroup, Any, VGroup]:
            card = kc.make_card(cw, ch, border_color=col).move_to(pos)
            hatch = make_hatch(card, spacing=0.50, color="#475569", opacity=0.14)
            elems = [
                txt(str(spec.get("year", "")), size=34 if not self.is_short else 28, color=col, bold=True, mono=True),
                txt(str(spec.get("title", "")), size=20, color=PALETTE["text"], bold=True),
                txt(str(spec.get("subtitle", "")), size=14, color=PALETTE["muted"]),
            ]
            if spec.get("badge"):
                elems.append(make_pill(str(spec["badge"]), col, PALETTE["surface_1"], col, size=14, height=0.40))
            body = VGroup(*elems).arrange(DOWN, buff=0.18 if not self.is_short else 0.12).move_to(card.get_center())
            if body.height > ch - 0.36:
                body.scale_to_fit_height(ch - 0.36)
            extra = VGroup()
            if spec.get("optical_trap"):
                cx, cy = pos[0], pos[1] - ch * 0.33
                bl = Polygon([cx - 1.3, cy + 0.16, 0], [cx - 1.3, cy - 0.16, 0], [cx, cy, 0], fill_color=col, fill_opacity=0.22, stroke_width=0)
                br = Polygon([cx + 1.3, cy + 0.16, 0], [cx + 1.3, cy - 0.16, 0], [cx, cy, 0], fill_color=col, fill_opacity=0.22, stroke_width=0)
                bead = Dot([cx, cy, 0], radius=0.09, color=PALETTE["yellow"], fill_opacity=1.0, stroke_color=kc.HEX_HOT, stroke_width=1.8)
                st = {"t": 0.0}
                bead.add_updater(lambda mob, dt, _cx=cx, _cy=cy, _st=st: (_st.__setitem__("t", _st["t"] + dt), mob.move_to([_cx + 0.14 * math.sin(_st["t"] * 6.5), _cy, 0.0])))
                extra.add(bl, br, bead)
                body.shift(UP * 0.22)
            return VGroup(card, hatch, body, extra), card, extra

        lg, lc, _ = _build_card(left_p, lp, l_col)
        rg, _, _ = _build_card(right_p, rp, r_col)
        self.anim(FadeIn(lg, shift=RIGHT * 0.22), run_time=0.52)
        self.at(self._t(bs, be, 0.45))
        self.anim(*kc.dim_card_anims(lc, 0.45), FadeIn(rg, shift=LEFT * 0.22), run_time=0.52)
        self.at(self._t(bs, be, 0.78))
        self.anim(*kc.dim_card_anims(lc, 1.0), run_time=0.32)
        self.stage = VGroup(lg, rg)

    # ------------------------------------------------------------------
    # 7. factor_hub — central hub + radial spokes + variable chips row
    # ------------------------------------------------------------------
    def _arch_factor_hub(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        factors = list(p["factors"])[:4]
        variables = [str(v) for v in (p.get("variables") or [])][:4]
        if self.is_short:
            hub_pos = [0.0, 1.45, 0.0]
            slot_pts = [[-1.95, 3.05, 0], [1.95, 3.05, 0], [-1.95, -0.15, 0], [1.95, -0.15, 0]]
            vars_pos = [0.0, -2.25, 0.0]
        else:
            hub_pos = [0.0, 0.30, 0.0]
            slot_pts = [[-4.10, 1.32, 0], [4.10, 1.32, 0], [-4.10, -0.68, 0], [4.10, -0.68, 0]]
            vars_pos = [0.0, -2.28, 0.0]

        hub = make_pill(str(p["hub_label"]), accent, PALETTE["surface_1"], accent, size=20 if not self.is_short else 17, height=0.58).move_to(hub_pos)
        ring = kc.pulse_ring(hub_pos, hub.width + 0.34, hub.height + 0.28, accent, corner_radius=0.26)
        spokes, nodes = VGroup(), VGroup()
        for fspec, pos in zip(factors, slot_pts):
            label = str(fspec["label"]) if isinstance(fspec, dict) else str(fspec)
            fcol = _col(fspec.get("color") if isinstance(fspec, dict) else None, PALETTE["cyan"])
            nd = make_pill(label, fcol, PALETTE["surface_1"], fcol, size=14, height=0.46).move_to(pos)
            ln = Line(nd.get_center(), hub.get_center(), stroke_color=fcol, stroke_width=2.6, stroke_opacity=0.72)
            spokes.add(ln)
            nodes.add(nd)

        self.anim(GrowFromCenter(hub), FadeIn(ring, scale=0.85), run_time=0.42)
        self.anim(FadeOut(ring, scale=1.12), run_time=0.32)
        for i in range(len(nodes)):
            self.at(self._t(bs, be, 0.18 + i * 0.10))
            self.anim(Create(spokes[i]), FadeIn(nodes[i], scale=0.88), run_time=0.30)

        stage = VGroup(spokes, nodes)
        if variables:
            vp = VGroup(*[
                make_pill(v, PALETTE["text"], PALETTE["surface_1"], PALETTE["cyan"], size=14, height=0.40)
                for v in variables
            ])
            if self.is_short:
                vp.arrange_in_grid(rows=2, cols=2, buff=(0.25, 0.20)).move_to(vars_pos)
            else:
                vp.arrange(RIGHT, buff=0.38).move_to(vars_pos)
            self.at(self._t(bs, be, 0.62))
            self.anim(FadeIn(vp, shift=UP * 0.12), run_time=0.38)
            stage.add(vp)

        if p.get("vanish_label"):
            hub2 = make_pill(str(p["vanish_label"]), PALETTE["red"], PALETTE["surface_1"], PALETTE["red"], size=18 if not self.is_short else 16, height=0.58).move_to(hub_pos)
            self.at(self._t(bs, be, 0.82))
            self.anim(*[s.animate.set_stroke(opacity=0.22) for s in spokes], FadeOut(hub, scale=0.90), FadeIn(hub2, scale=1.06), run_time=0.38)
            self.punch_zoom(0.965, run_time=0.16)
            stage.add(hub2)
        else:
            stage.add(hub)
        self.stage = stage

    # ------------------------------------------------------------------
    # 8. race_bars — live ValueTracker horizontal bars to finish line
    # ------------------------------------------------------------------
    def _arch_race_bars(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        lanes = list(p["lanes"])[:4]
        n = len(lanes)
        if self.is_short:
            box_w, box_h, box_pos = 6.2, 0.72 * n + 0.90, [0.0, 0.25, 0.0]
            x_left, max_w, fin_x = -1.65, 3.95, 2.35
            bot_pos = [0.0, -2.95, 0.0]
        else:
            box_w, box_h, box_pos = 9.8, 0.64 * n + 0.95, [0.0, 0.05, 0.0]
            x_left, max_w, fin_x = -3.25, 6.95, 3.75
            bot_pos = [0.0, -2.35, 0.0]

        bg = kc.make_card(box_w, box_h, border_color=PALETTE["border"], fill_color=PALETTE["surface_0"]).move_to(box_pos)
        fin = DashedLine([fin_x, box_pos[1] - box_h * 0.42, 0.0], [fin_x, box_pos[1] + box_h * 0.34, 0.0], color=kc.HEX_ICE, stroke_width=2.6, dash_length=0.10)
        fin_lbl = txt(str(p.get("finish_label", "GOAL")), size=15, color=kc.HEX_ICE, bold=True, mono=True).next_to(fin, UP, buff=0.10)

        ys = np.linspace(box_pos[1] + box_h * 0.22, box_pos[1] - box_h * 0.28, n)
        bars, lbls, vts, targets = VGroup(), VGroup(), [], []
        for y, lane in zip(ys, lanes):
            col = _col(lane.get("color"), kc.HEX_COLD)
            vt = self.reg_vt(0.06)
            vts.append(vt)
            targets.append(float(lane.get("target", 0.75)))
            bars.add(kc.make_h_bar(x_left, float(y), vt, max_w, 0.28, col))
            lbls.add(txt(str(lane.get("label", "")), size=15, color=col, bold=True).move_to([x_left - 0.80, float(y), 0.0]))

        self.anim(FadeIn(bg), Create(fin), FadeIn(fin_lbl), FadeIn(lbls), FadeIn(bars), run_time=0.45)
        self.at(self._t(bs, be, 0.24))
        self.anim(*[vt.animate.set_value(tg) for vt, tg in zip(vts, targets)], run_time=1.45, rate_func=smooth)

        stage = VGroup(bg, fin, fin_lbl, lbls, bars)
        if p.get("winner_label"):
            wp = kc.make_status_pill(str(p["winner_label"]), kc.HEX_OK, [box_pos[0], box_pos[1] + box_h * 0.5 + 0.42, 0.0], size=15, height=0.40)
            self.reveal_then_pulse(wp, pulse_color=kc.HEX_OK, shift=DOWN * 0.08)
            stage.add(wp)
        if p.get("takeaway"):
            tp = kc.make_status_pill(str(p["takeaway"]), accent, bot_pos, size=16, height=0.44)
            self.at(self._t(bs, be, 0.80))
            self.reveal_then_pulse(tp, pulse_color=accent, shift=UP * 0.10)
            stage.add(tp)
        self.stage = stage

    # ------------------------------------------------------------------
    # 9. verdict_card — bold question + verdict pill + 2x2 checklist
    # ------------------------------------------------------------------
    def _arch_verdict_card(self, bid: str, bs: float, be: float, accent: str, p: dict[str, Any]) -> None:
        q_size = 38 if not self.is_short else 28
        q_pos = [0.0, 1.15, 0.0] if not self.is_short else [0.0, 2.35, 0.0]
        a_pos = [0.0, 0.02, 0.0] if not self.is_short else [0.0, 0.90, 0.0]
        c_pos = [0.0, -1.52, 0.0] if not self.is_short else [0.0, -1.25, 0.0]

        q = txt(str(p["question"]), size=q_size, color=PALETTE["text"], bold=True).move_to(q_pos)
        if q.width > (11.5 if not self.is_short else 6.4):
            q.scale_to_fit_width(11.5 if not self.is_short else 6.4)
        ans = make_pill(str(p["verdict"]), accent, PALETTE["surface_1"], accent, size=22 if not self.is_short else 18, height=0.58).move_to(a_pos)

        items = [str(x) for x in (p.get("checks") or [])][:4]
        checks = VGroup(*[
            make_pill(f"\u2713 {it}", PALETTE["cyan"], PALETTE["surface_1"], PALETTE["cyan"], size=15, height=0.44)
            for it in items
        ])
        if checks:
            if self.is_short:
                checks.arrange(DOWN, buff=0.24).move_to(c_pos)
            else:
                if len(checks) <= 2:
                    checks.arrange(RIGHT, buff=0.50).move_to(c_pos)
                else:
                    checks.arrange_in_grid(rows=2, cols=2, buff=(0.55, 0.26)).move_to(c_pos)

        self.anim(FadeIn(q, scale=0.90), run_time=0.42)
        self.at(self._t(bs, be, 0.30))
        self.reveal_then_pulse(ans, pulse_color=accent)
        self.punch_zoom(0.96, run_time=0.16)
        stage = VGroup(q, ans)
        for i, ch in enumerate(checks):
            self.at(self._t(bs, be, 0.55 + i * 0.08))
            self.anim(FadeIn(ch, shift=UP * 0.12), run_time=0.26)
        if checks:
            stage.add(checks)
        self.anim(ans.animate.scale(1.03), run_time=0.30, rate_func=there_and_back)
        self.stage = stage
