from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from yt_studio.media.assembly import validate_work_filename
from yt_studio.schemas import EpisodePreflightRequest

SUBTITLE_STYLE = (
    "FontName=DejaVu Sans,FontSize=18,PrimaryColour=&H00F8FAFC,"
    "BackColour=&H800F172A,BorderStyle=3,Outline=1,Alignment=2,MarginV=42"
)

STORYBOARD_RENDER_SCRIPT = '''
from __future__ import annotations

import json
import math
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np

BG = "#0f172a"
PANEL = "#1e293b"
BORDER = "#475569"
TEXT = "#f8fafc"
MUTED = "#cbd5e1"
CYAN = "#38bdf8"
RED = "#f87171"
YELLOW = "#facc15"


def _render_hook_slide(out_path: Path, title: str) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(19.2, 10.8), dpi=100)
    fig.patch.set_facecolor(BG)
    fig.suptitle(title, color=TEXT, fontsize=25, fontweight="bold", y=0.95)

    for ax in (ax1, ax2):
        ax.set_facecolor(PANEL)
        ax.set_xlim(0, 8)
        ax.set_ylim(0, 6)
        ax.set_aspect("equal", adjustable="box")
        ax.axis("off")

    ax1.set_title("Classical Tennis Ball", color=RED, fontsize=21, pad=14)
    ax1.add_patch(patches.Rectangle((3.6, 0.9), 0.8, 4.2, facecolor="#475569", edgecolor="#94a3b8"))
    ax1.add_patch(patches.Circle((1.7, 3.1), 0.42, facecolor=YELLOW, edgecolor="#fef08a", lw=2))
    ax1.annotate(
        "", xy=(3.5, 3.35), xytext=(2.2, 3.15),
        arrowprops={"arrowstyle": "->", "color": CYAN, "lw": 3.5},
    )
    ax1.annotate(
        "", xy=(1.8, 2.2), xytext=(3.5, 2.85),
        arrowprops={"arrowstyle": "->", "color": RED, "lw": 3.5},
    )
    ax1.text(4.0, 0.35, "Concrete Wall  |  Transmission = 0%", color=MUTED, fontsize=15, ha="center")

    ax2.set_title("Quantum Electron Wave", color=CYAN, fontsize=21, pad=14)
    ax2.add_patch(patches.Rectangle((3.6, 0.9), 0.65, 4.2, facecolor="#334155", edgecolor=CYAN))
    x_l = np.linspace(0.6, 3.6, 200)
    x_m = np.linspace(3.6, 4.25, 80)
    x_r = np.linspace(4.25, 7.4, 200)
    ax2.plot(x_l, 3.0 + 0.75 * np.sin(5.0 * (x_l - 0.6)), color=CYAN, lw=3.2)
    ax2.plot(x_m, 3.0 + 0.75 * np.sin(15.0) * np.exp(-2.3 * (x_m - 3.6)), color=YELLOW, lw=3.0)
    amp_r = 0.75 * math.sin(15.0) * math.exp(-2.3 * 0.65)
    ax2.plot(x_r, 3.0 + amp_r * np.cos(5.0 * (x_r - 4.25)), color=CYAN, lw=3.2)
    ax2.text(
        4.0, 0.35, "Thin nm Barrier  |  Transmission > 0%", color=MUTED, fontsize=15, ha="center"
    )

    fig.tight_layout(rect=(0.0, 0.02, 1.0, 0.90))
    fig.savefig(out_path, dpi=100, facecolor=BG)
    plt.close(fig)


def _render_wave_slide(out_path: Path, title: str) -> None:
    x = np.linspace(0, 10, 1200)
    y = np.where(
        x < 4.0,
        np.cos(4.0 * x),
        np.where(
            x < 5.6,
            np.cos(16.0) * np.exp(-1.55 * (x - 4.0)),
            (np.cos(16.0) * math.exp(-1.55 * 1.6)) * np.cos(4.0 * (x - 5.6)),
        ),
    )

    fig, ax = plt.subplots(figsize=(19.2, 10.8), dpi=100)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.axvspan(4.0, 5.6, color="#334155", alpha=0.88, label="Oxide Barrier")
    ax.plot(x, y, color=CYAN, linewidth=3.8, label="Probability Amplitude")
    ax.axhline(0, color="#64748b", linewidth=1.3)
    ax.set_title(title, color=TEXT, fontsize=25, fontweight="bold", pad=22)
    ax.set_xlabel("Position (nm)", color=MUTED, fontsize=17)
    ax.set_ylabel("Wavefunction Amplitude", color=MUTED, fontsize=17)
    ax.tick_params(colors=MUTED, labelsize=14)
    ax.legend(facecolor=PANEL, edgecolor=BORDER, labelcolor=TEXT, fontsize=15, loc="upper right")
    ax.grid(color=PANEL, linewidth=0.9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=100, facecolor=BG)
    plt.close(fig)


def _render_flash_slide(out_path: Path, title: str) -> None:
    fig, ax = plt.subplots(figsize=(19.2, 10.8), dpi=100)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 7)
    ax.axis("off")

    ax.text(6.0, 6.45, title, color=TEXT, fontsize=25, fontweight="bold", ha="center")

    layers = [
        (3.0, 5.15, 6.0, 0.72, "#334155", "#94a3b8", "Control Gate (Voltage Pulse)"),
        (3.0, 4.25, 6.0, 0.65, "#1e293b", "#64748b", "Blocking Oxide"),
        (3.0, 3.05, 6.0, 0.92, "#0369a1", CYAN, "Floating Gate (Trapped Electrons e-)"),
        (3.0, 2.10, 6.0, 0.68, "#1e293b", YELLOW, "Tunnel Oxide (~8-10 nm SiO2)"),
    ]
    for lx, ly, lw, lh, fc, ec, label in layers:
        box = patches.FancyBboxPatch(
            (lx, ly), lw, lh,
            boxstyle="round,pad=0.04,rounding_size=0.08",
            facecolor=fc, edgecolor=ec, linewidth=2.4,
        )
        ax.add_patch(box)
        ax.text(lx + lw / 2, ly + lh / 2, label, color=TEXT, fontsize=16, ha="center", va="center")

    sub = patches.FancyBboxPatch(
        (1.6, 0.75), 8.8, 1.05,
        boxstyle="round,pad=0.04,rounding_size=0.08",
        facecolor=PANEL, edgecolor=BORDER, linewidth=2.0,
    )
    ax.add_patch(sub)
    ax.text(6.0, 1.27, "Silicon Substrate  |  Source  <--->  Drain", color=MUTED, fontsize=16, ha="center")

    ax.annotate(
        "", xy=(6.0, 3.02), xytext=(6.0, 1.82),
        arrowprops={"arrowstyle": "->", "color": YELLOW, "lw": 4.0, "ls": "--"},
    )
    ax.text(
        9.35, 2.45, "Fowler-Nordheim\\nTunneling",
        color=YELLOW, fontsize=15, va="center", fontweight="bold",
    )

    fig.tight_layout()
    fig.savefig(out_path, dpi=100, facecolor=BG)
    plt.close(fig)


def _render_card_slide(out_path: Path, index: int, seg_id: str, text: str, cites: list[str]) -> None:
    fig, ax = plt.subplots(figsize=(19.2, 10.8), dpi=100)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 7)
    ax.axis("off")

    card = patches.FancyBboxPatch(
        (0.8, 0.9), 10.4, 5.2,
        boxstyle="round,pad=0.08,rounding_size=0.18",
        facecolor=PANEL, edgecolor=BORDER, linewidth=2.5,
    )
    ax.add_patch(card)
    ax.text(1.3, 5.45, f"SEGMENT {index:02d}  |  {seg_id.upper()}", color=CYAN, fontsize=16)
    wrapped = textwrap.fill(text, width=62)
    ax.text(1.3, 4.7, wrapped, color=TEXT, fontsize=22, va="top", linespacing=1.45)
    cite_label = "Sources: " + (", ".join(cites) if cites else "none")
    ax.text(1.3, 1.35, cite_label, color=MUTED, fontsize=14)

    fig.tight_layout()
    fig.savefig(out_path, dpi=100, facecolor=BG)
    plt.close(fig)


def main() -> None:
    payload = json.loads(Path("/work/storyboard_input.json").read_text(encoding="utf-8"))
    episode_title = str(payload["title"])
    segments = payload["segments"]

    for idx, seg in enumerate(segments, start=1):
        seg_id = str(seg["segment_id"])
        text = str(seg["text"])
        cites = [str(c) for c in seg.get("cited_chunk_ids", [])]
        out_path = Path(f"/work/slide_{idx:03d}.png")
        lowered_id = seg_id.lower()

        if "hook" in lowered_id:
            _render_hook_slide(out_path, f"Ilm Decode — {episode_title}")
        elif "wave" in lowered_id:
            _render_wave_slide(out_path, "Exponential Barrier Decay (nm Scale)")
        elif "flash" in lowered_id:
            _render_flash_slide(out_path, "NAND Flash Memory Uses Controlled Tunneling")
        else:
            _render_card_slide(out_path, idx, seg_id, text, cites)
        print(f"RENDERED_SLIDE={out_path}")


if __name__ == "__main__":
    main()
'''


@dataclass(frozen=True, slots=True)
class StoryboardSlide:
    segment_id: str
    image_filename: str
    duration_seconds: float


def write_storyboard_input(req: EpisodePreflightRequest, job_dir: Path) -> Path:
    job_dir.mkdir(parents=True, exist_ok=True)
    input_path = job_dir / "storyboard_input.json"
    payload = {
        "episode_id": req.episode.episode_id,
        "title": req.episode.title,
        "segments": [
            {
                "segment_id": seg.segment_id,
                "text": seg.text,
                "cited_chunk_ids": list(seg.cited_chunk_ids),
            }
            for seg in req.draft.segments
        ],
    }
    input_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return input_path


def build_concat_demuxer_content(slides: list[StoryboardSlide]) -> str:
    if not slides:
        raise ValueError("At least one storyboard slide is required.")

    lines: list[str] = []
    for slide in slides:
        safe_img = validate_work_filename(slide.image_filename)
        if slide.duration_seconds <= 0:
            raise ValueError(f"Slide '{slide.segment_id}' duration must be positive.")
        lines.append(f"file '/work/{safe_img}'")
        lines.append(f"duration {slide.duration_seconds:.3f}")

    # Repeat final file entry without trailing duration so FFmpeg holds the last frame cleanly.
    last_img = validate_work_filename(slides[-1].image_filename)
    lines.append(f"file '/work/{last_img}'")
    return "\n".join(lines) + "\n"


def build_ffmpeg_storyboard_args(
    *,
    concat_filename: str,
    audio_filename: str,
    output_filename: str,
    srt_filename: str | None = None,
    burn_captions: bool = False,
    fps: int = 24,
) -> list[str]:
    if fps < 1 or fps > 60:
        raise ValueError("fps must be between 1 and 60.")

    safe_concat = validate_work_filename(concat_filename)
    safe_audio = validate_work_filename(audio_filename)
    safe_out = validate_work_filename(output_filename)

    vf_parts = [
        f"fps={fps}",
        "scale=1920:1080:force_original_aspect_ratio=decrease",
        "pad=1920:1080:(ow-iw)/2:(oh-ih)/2",
        "format=yuv420p",
    ]
    if burn_captions:
        if not srt_filename:
            raise ValueError("srt_filename is required when burn_captions is True.")
        safe_srt = validate_work_filename(srt_filename)
        vf_parts.append(f"subtitles=/work/{safe_srt}:force_style='{SUBTITLE_STYLE}'")

    return [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        f"/work/{safe_concat}",
        "-i",
        f"/work/{safe_audio}",
        "-vf",
        ",".join(vf_parts),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-tune",
        "stillimage",
        "-threads",
        "1",
        "-x264-params",
        "rc-lookahead=10:ref=1:bframes=2:mbtree=0",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        "-shortest",
        f"/work/{safe_out}",
    ]
