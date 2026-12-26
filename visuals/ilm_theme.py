import os
import numpy as np
from manim import (
    BOLD,
    Circle,
    Dot,
    Line,
    Rectangle,
    RoundedRectangle,
    Text,
    VGroup,
)

SANS_FONT = os.environ.get("ILM_FONT", "Ubuntu Sans")
MONO_FONT = os.environ.get("ILM_MONO_FONT", "Ubuntu Sans Mono")

PALETTE = {
    "bg": "#060913",
    "surface_0": "#0C1222",
    "surface_1": "#131D35",
    "surface_2": "#1B2947",
    "border": "#283855",
    "grid": "#24344F",
    "text": "#F8FAFC",
    "muted": "#CBD5E1",
    "dim": "#64748B",
    "cyan": "#38BDF8",
    "cyan_deep": "#0C4A6E",
    "amber": "#F59E0B",
    "green": "#22C55E",
    "red": "#F87171",
    "yellow": "#FDE047",
    "shadow": "#02040A",
}


def txt(
    content: str,
    size: int = 24,
    color: str = PALETTE["text"],
    bold: bool = False,
    mono: bool = False,
) -> Text:
    kwargs = {"font": MONO_FONT if mono else SANS_FONT, "font_size": size, "color": color}
    if bold:
        kwargs["weight"] = BOLD
    return Text(content, **kwargs)


def make_bg_field() -> VGroup:
    # Oversized dot grid + subtle ambient glow orbs so camera pans never hit bare edges
    dots = VGroup(
        *[
            Dot([x, y, 0], radius=0.016, color=PALETTE["grid"], fill_opacity=0.42)
            for x in np.linspace(-11.5, 11.5, 21)
            for y in np.linspace(-6.8, 6.8, 13)
        ]
    )
    orb_l = Circle(radius=5.8, stroke_width=0, fill_color="#0EA5E9", fill_opacity=0.035).move_to([-4.6, 1.8, 0])
    orb_r = Circle(radius=6.2, stroke_width=0, fill_color="#1D4ED8", fill_opacity=0.04).move_to([4.8, -2.0, 0])
    return VGroup(orb_l, orb_r, dots)


def make_glow(center, radius: float, color: str, core_opacity: float = 0.95) -> VGroup:
    h1 = Circle(radius=radius * 2.8, stroke_width=0, fill_color=color, fill_opacity=0.06)
    h2 = Circle(radius=radius * 1.95, stroke_width=0, fill_color=color, fill_opacity=0.13)
    h3 = Circle(radius=radius * 1.4, stroke_width=0, fill_color=color, fill_opacity=0.25)
    core = Circle(radius=radius, stroke_width=0, fill_color=color, fill_opacity=core_opacity)
    return VGroup(h1, h2, h3, core).move_to(center)


def make_depth_box(
    width: float,
    height: float,
    fill: str,
    stroke: str,
    fill_opacity: float = 0.92,
    stroke_width: float = 2.2,
    corner_radius: float = 0.12,
    shadow_dx: float = 0.09,
    shadow_dy: float = -0.10,
) -> VGroup:
    shadow = RoundedRectangle(
        corner_radius=corner_radius,
        width=width,
        height=height,
        fill_color=PALETTE["shadow"],
        fill_opacity=0.46,
        stroke_width=0,
    ).shift([shadow_dx, shadow_dy, 0])
    box = RoundedRectangle(
        corner_radius=corner_radius,
        width=width,
        height=height,
        fill_color=fill,
        fill_opacity=fill_opacity,
        stroke_color=stroke,
        stroke_width=stroke_width,
    )
    return VGroup(shadow, box)


def make_pill(
    label: str,
    fg: str,
    bg: str,
    stroke: str,
    size: int = 24,
    width: float | None = None,
    height: float = 0.62,
    mono: bool = False,
) -> VGroup:
    t = txt(label, size=size, color=fg, bold=True, mono=mono)
    w = width if width is not None else t.width + 0.56
    shell = make_depth_box(
        width=w, height=height, fill=bg, stroke=stroke,
        fill_opacity=0.95, stroke_width=2.6, corner_radius=0.14,
        shadow_dx=0.07, shadow_dy=-0.08,
    )
    t.move_to(shell[1].get_center())
    return VGroup(shell, t)


def make_hatch(
    rect: Rectangle,
    spacing: float = 0.30,
    color: str = "#475569",
    opacity: float = 0.28,
    stroke_width: float = 1.2,
) -> VGroup:
    x0, y0, _ = rect.get_corner([-1, -1, 0])
    x1, y1, _ = rect.get_corner([1, 1, 0])
    lines = VGroup()
    c = y0 - x1 + spacing
    c_end = y1 - x0 - spacing
    while c <= c_end:
        xa = max(x0, y0 - c)
        xb = min(x1, y1 - c)
        if xb > xa + 0.03:
            lines.add(
                Line(
                    [xa, xa + c, 0],
                    [xb, xb + c, 0],
                    stroke_color=color,
                    stroke_opacity=opacity,
                    stroke_width=stroke_width,
                )
            )
        c += spacing
    return lines


def make_callout(
    label: str,
    anchor_pt,
    direction,
    color: str = PALETTE["muted"],
    tick_len: float = 0.52,
    size: int = 21,
    mono: bool = False,
) -> VGroup:
    end_pt = anchor_pt + direction * tick_len
    dot = Dot(anchor_pt, radius=0.045, color=color, fill_opacity=0.95)
    tick = Line(anchor_pt, end_pt, stroke_color=color, stroke_width=1.8, stroke_opacity=0.80)
    t = txt(label, size=size, color=color, mono=mono).next_to(tick, direction, buff=0.12)
    return VGroup(dot, tick, t)
def configure_canvas(fmt: str = "long", fps: int = 24) -> dict[str, float]:
    """Configure Manim resolution/frame for 'long' (16:9) or 'short' (9:16)."""
    from manim import config as _manim_config

    if fmt == "short":
        _manim_config.pixel_width = 1080
        _manim_config.pixel_height = 1920
        _manim_config.frame_width = 8.0
        _manim_config.frame_height = 14.222
    else:
        _manim_config.pixel_width = 1920
        _manim_config.pixel_height = 1080
        _manim_config.frame_width = 14.222
        _manim_config.frame_height = 8.0
    _manim_config.frame_rate = int(fps)
    return {
        "frame_w": float(_manim_config.frame_width),
        "frame_h": float(_manim_config.frame_height),
        "safe_top": 5.5 if fmt == "short" else 3.4,
        "safe_bottom": -3.8 if fmt == "short" else -2.7,
        "safe_x": 3.0 if fmt == "short" else 6.4,
    }


def make_bg_field_vertical() -> VGroup:
    """Oversized dot grid + ambient orbs tailored for 9:16 Shorts (8.0 x 14.222)."""
    dots = VGroup(
        *[
            Dot([x, y, 0], radius=0.018, color=PALETTE["grid"], fill_opacity=0.42)
            for x in np.linspace(-5.5, 5.5, 13)
            for y in np.linspace(-9.0, 9.0, 21)
        ]
    )
    orb_t = Circle(radius=4.6, stroke_width=0, fill_color="#0EA5E9", fill_opacity=0.04).move_to([-2.4, 3.8, 0])
    orb_b = Circle(radius=5.0, stroke_width=0, fill_color="#1D4ED8", fill_opacity=0.045).move_to([2.6, -4.0, 0])
    return VGroup(orb_t, orb_b, dots)
