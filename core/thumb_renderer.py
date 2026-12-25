import base64
import html
import mimetypes
import shutil
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any

FONTS_DIR = Path("/mnt/d/media-jobs/_studio/fonts")


def _font_face_css() -> tuple[str, str]:
    if FONTS_DIR.is_dir():
        for ext in ("*.ttf", "*.otf", "*.woff2"):
            files = sorted(FONTS_DIR.glob(ext))
            if files:
                fp = files[0]
                mime = (
                    "font/woff2"
                    if fp.suffix.lower() == ".woff2"
                    else ("font/otf" if fp.suffix.lower() == ".otf" else "font/ttf")
                )
                b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
                css = f'@font-face {{ font-family: "StudioDisplay"; src: url("data:{mime};base64,{b64}"); font-weight: 800 900; }}'
                return css, '"StudioDisplay", "Segoe UI Black", "Bahnschrift", "Arial Black", sans-serif'
    return "", '"Segoe UI Black", "Bahnschrift", "Arial Black", "DejaVu Sans", sans-serif'


def _data_uri(path_str: str) -> str:
    if not path_str:
        return ""
    p = Path(path_str)
    if not p.is_file():
        raise FileNotFoundError(f"Thumbnail hero image not found: {p}")
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _accent_split_html(text: str, accent: str) -> str:
    words = [w for w in str(text or "").upper().split() if w][:3]
    if not words:
        words = ["HOW?"]
    if len(words) == 1:
        return f'<span style="color:{accent};">{html.escape(words[0])}</span>'
    head = "<br/>".join(html.escape(w) for w in words[:-1])
    tail = html.escape(words[-1])
    return f'{head}<br/><span style="color:{accent};">{tail}</span>'


def _fallback_svg_uri(accent: str, accent2: str, bg: str) -> str:
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">
      <defs>
        <radialGradient id="g1" cx="72%" cy="48%" r="55%">
          <stop offset="0%" stop-color="{accent2}" stop-opacity="0.65"/>
          <stop offset="45%" stop-color="#14213D" stop-opacity="0.95"/>
          <stop offset="100%" stop-color="{bg}"/>
        </radialGradient>
        <radialGradient id="g2" cx="74%" cy="50%" r="24%">
          <stop offset="0%" stop-color="{accent}" stop-opacity="0.95"/>
          <stop offset="55%" stop-color="{accent}" stop-opacity="0.22"/>
          <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
        </radialGradient>
      </defs>
      <rect width="1280" height="720" fill="url(#g1)"/>
      <circle cx="945" cy="360" r="245" fill="url(#g2)"/>
      <circle cx="945" cy="360" r="180" fill="none" stroke="{accent2}" stroke-opacity="0.5" stroke-width="5" stroke-dasharray="16 12"/>
      <circle cx="945" cy="360" r="105" fill="none" stroke="{accent}" stroke-opacity="0.9" stroke-width="7"/>
      <circle cx="945" cy="360" r="32" fill="#FFFFFF"/>
    </svg>"""
    return "data:image/svg+xml;charset=utf-8," + urllib.parse.quote(svg)


def _theme(ch: dict[str, Any]) -> dict[str, str]:
    th = ch.get("theme") or {}
    return {
        "bg": th.get("bg", "#050811"),
        "text": th.get("text", "#FFFFFF"),
        "accent": th.get("amber") or th.get("accent") or "#F59E0B",
        "accent2": th.get("cyan") or "#38BDF8",
        "danger": th.get("red") or "#EF4444",
        "good": th.get("green") or "#22C55E",
    }


def build_thumb_html(
    concept: dict[str, Any],
    ch: dict[str, Any],
    *,
    hero_left: str = "",
    hero_right: str = "",
    focus_x: float = 50.0,
    focus_y: float = 50.0,
    hero_shift: float = 200.0,
    left_fx: float = 64.0,
    right_fx: float = 50.0,
) -> str:
    col = _theme(ch)
    font_css, font_stack = _font_face_css()
    layout = str(concept.get("layout", "dramatic_hero")).lower()

    headline_raw = concept.get("short_words") or concept.get("headline") or "HOW?"
    headline_html = _accent_split_html(str(headline_raw), col["accent"])
    left_lbl = html.escape(str(concept.get("left_label") or "BLOCKED").upper().split()[0])
    right_lbl = html.escape(str(concept.get("right_label") or "TUNNELED").upper().split()[0])

    left_uri = _data_uri(hero_left) if hero_left else _fallback_svg_uri(col["accent"], col["accent2"], col["bg"])
    right_uri = _data_uri(hero_right) if hero_right else left_uri

    fx = max(12.0, min(88.0, float(focus_x)))
    fy = max(14.0, min(86.0, float(focus_y)))
    sx = max(0, min(260, int(hero_shift)))

    base = f"""
{font_css}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ width: 1280px; height: 720px; overflow: hidden; background: {col['bg']}; font-family: {font_stack}; }}
.full-bg {{
  position: absolute; top: 0; left: 0; width: 1280px; height: 720px;
  object-fit: cover; display: block; border: 0;
}}
.headline {{
  color: #FFFFFF;
  font-weight: 900;
  text-transform: uppercase;
  line-height: 0.98;
  letter-spacing: 1px;
  text-shadow:
    0 4px 0 rgba(4, 7, 15, 0.96),
    0 10px 26px rgba(0, 0, 0, 0.94),
    0 0 42px rgba(0, 0, 0, 0.72);
}}
.corner-label {{
  font-size: 56px;
  font-weight: 900;
  letter-spacing: 3px;
  text-transform: uppercase;
  text-shadow: 0 4px 16px rgba(0, 0, 0, 0.95), 0 0 30px rgba(0, 0, 0, 0.85);
}}
"""

    if layout == "zoom_callout":
        z = 2.3
        lens_d = 306
        lx, ly = (1045, 225) if fx < 72 else (950, 225)
        tx, ty = int(fx / 100.0 * 1280), int(fy / 100.0 * 720)
        sw, sh = int(1280 * z), int(720 * z)
        img_left = int(lens_d / 2 - (fx / 100.0) * sw)
        img_top = int(lens_d / 2 - (fy / 100.0) * sh)
        body = f"""
<img class="full-bg" src="{left_uri}" alt="" style="filter:contrast(1.14) saturate(1.22) brightness(0.95);" />
<div style="position:absolute;inset:0;background:radial-gradient(circle at 18% 82%,rgba(4,7,15,0.88) 0%,rgba(4,7,15,0.52) 28%,transparent 56%);"></div>
<svg width="1280" height="720" style="position:absolute;inset:0;">
  <line x1="{tx}" y1="{ty}" x2="{lx}" y2="{ly}" stroke="#050811" stroke-width="14" stroke-linecap="round"/>
  <line x1="{tx}" y1="{ty}" x2="{lx}" y2="{ly}" stroke="{col['accent']}" stroke-width="7" stroke-linecap="round"/>
  <circle cx="{tx}" cy="{ty}" r="38" fill="rgba(245,158,11,0.12)" stroke="{col['accent']}" stroke-width="6"/>
</svg>
<div style="position:absolute;left:{lx - lens_d // 2}px;top:{ly - lens_d // 2}px;width:{lens_d}px;height:{lens_d}px;border-radius:50%;overflow:hidden;border:8px solid {col['accent']};box-shadow:0 0 0 5px rgba(5,8,17,0.92),0 18px 46px rgba(0,0,0,0.88);">
  <img src="{left_uri}" alt="" style="position:absolute;width:{sw}px;height:{sh}px;left:{img_left}px;top:{img_top}px;max-width:none;border:0;filter:contrast(1.24) saturate(1.36) brightness(1.08);" />
</div>
<div style="position:absolute;left:54px;bottom:54px;max-width:540px;">
  <div class="headline" style="font-size:98px;">{headline_html}</div>
</div>
"""
    elif layout == "split_contrast":
        # Center each panel's focal subject without ever exposing empty edges
        lfx = max(0.0, min(100.0, float(left_fx))) / 100.0
        rfx = max(0.0, min(100.0, float(right_fx))) / 100.0
        l_tx = int(max(692 - 1280, min(0, round(320 - lfx * 1280))))
        r_tx = int(max(0, min(588, round(960 - rfx * 1280))))
        body = f"""
<div style="position:absolute;inset:0;clip-path:polygon(0 0,54% 0,46% 100%,0 100%);overflow:hidden;">
  <img class="full-bg" src="{left_uri}" alt="" style="left:{l_tx}px;filter:contrast(1.16) saturate(1.18);" />
  <div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(8,10,18,0.62) 0%,transparent 30%,rgba(0,0,0,0.18) 100%);"></div>
</div>
<div style="position:absolute;inset:0;clip-path:polygon(54% 0,100% 0,100% 100%,46% 100%);overflow:hidden;">
  <img class="full-bg" src="{right_uri}" alt="" style="left:{r_tx}px;filter:contrast(1.18) saturate(1.30) brightness(1.05);" />
  <div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(8,10,18,0.62) 0%,transparent 30%,rgba(0,0,0,0.18) 100%);"></div>
</div>
<svg width="1280" height="720" style="position:absolute;inset:0;">
  <line x1="691" y1="-8" x2="589" y2="728" stroke="#050811" stroke-width="22"/>
  <line x1="691" y1="-8" x2="589" y2="728" stroke="#FFFFFF" stroke-width="7"/>
</svg>
<div style="position:absolute;top:40px;left:50px;" class="corner-label"><span style="color:#FFFFFF;border-bottom:8px solid {col['danger']};padding-bottom:4px;">{left_lbl}</span></div>
<div style="position:absolute;top:40px;right:50px;" class="corner-label"><span style="color:#FFFFFF;border-bottom:8px solid {col['good']};padding-bottom:4px;">{right_lbl}</span></div>
"""
    else:
        # dramatic_hero: nudge centered hero right by hero_shift px + seamless dark fade behind text
        seam_solid = max(0, sx - 8)
        body = f"""
<img class="full-bg" src="{left_uri}" alt="" style="left:{sx}px;filter:contrast(1.16) saturate(1.26) brightness(1.04);" />
<div style="position:absolute;inset:0;background:linear-gradient(90deg,{col['bg']} 0px,{col['bg']} {seam_solid}px,rgba(5,8,17,0.88) {sx + 95}px,rgba(5,8,17,0.34) {sx + 250}px,rgba(5,8,17,0) {sx + 400}px);"></div>
<div style="position:absolute;left:48px;top:50%;transform:translateY(-50%);max-width:500px;">
  <div class="headline" style="font-size:94px;">{headline_html}</div>
</div>
"""

    return f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><style>{base}</style></head><body>{body}</body></html>\n'


def _verify_png(png_path: Path) -> bool:
    if not png_path.is_file() or png_path.stat().st_size < 15_000:
        return False
    try:
        from PIL import Image, ImageStat  # type: ignore

        with Image.open(png_path) as im:
            if im.size != (1280, 720):
                return False
            stat = ImageStat.Stat(im.convert("RGB"))
            avg_std = sum(stat.stddev) / 3.0
            if avg_std < 18.0:
                print(f"[thumb] WARNING: {png_path.name} looks flat/empty (stddev={avg_std:.1f})")
                return False
    except Exception:
        pass
    return True


def render_html_to_png(html_path: Path, png_path: Path) -> str:
    if shutil.which("wslpath"):
        win_browsers = [
            Path("/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
            Path("/mnt/c/Program Files/Microsoft/Edge/Application/msedge.exe"),
            Path("/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"),
        ]
        for wb in win_browsers:
            if not wb.is_file():
                continue
            win_html = subprocess.check_output(["wslpath", "-w", str(html_path.resolve())], text=True).strip()
            win_png = subprocess.check_output(["wslpath", "-w", str(png_path.resolve())], text=True).strip()
            uri = "file:///" + win_html.replace("\\", "/")
            for flag in ("--headless=new", "--headless"):
                try:
                    subprocess.run(
                        [
                            str(wb), flag, "--disable-gpu", "--hide-scrollbars",
                            "--force-device-scale-factor=1", "--window-size=1280,720",
                            f"--screenshot={win_png}", uri,
                        ],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=True,
                    )
                    if _verify_png(png_path):
                        return wb.name
                except Exception:
                    continue

    for bin_name in ("chromium", "chromium-browser", "google-chrome"):
        exe = shutil.which(bin_name)
        if not exe:
            continue
        for flag in ("--headless=new", "--headless"):
            try:
                subprocess.run(
                    [
                        exe, flag, "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
                        "--force-device-scale-factor=1", "--window-size=1280,720",
                        f"--screenshot={png_path}", html_path.resolve().as_uri(),
                    ],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=True,
                )
                if _verify_png(png_path):
                    return bin_name
            except Exception:
                continue

    return "html_only"
