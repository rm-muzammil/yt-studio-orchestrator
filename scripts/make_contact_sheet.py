"""Extract one midpoint keyframe per beat from an MP4 and write PNG + compact JPG contact sheets."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
        "/usr/share/fonts/truetype/ubuntu/UbuntuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for c in candidates:
        if Path(c).is_file():
            try:
                return ImageFont.truetype(c, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def build_contact_sheet(video_path: Path, beats_path: Path, out_prefix: Path, cols: int | None = None, frac: float = 0.82) -> tuple[Path, Path]:
    beats_doc = json.loads(beats_path.read_text(encoding="utf-8"))
    beats = beats_doc["beats"]
    n = len(beats)
    if n == 0:
        raise ValueError("beats.json has no beats")

    vid_dur = float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(video_path)],
            text=True,
        ).strip()
    )
    max_ts = max(0.0, vid_dur - 0.15)

    with tempfile.TemporaryDirectory(prefix="csheet_") as td:
        tiles: list[tuple[dict, Image.Image]] = []
        for b in beats:
            st, en = float(b["start"]), float(b["end"])
            mid = min(st + (en - st) * frac, max_ts)
            fp = Path(td) / f"{b['id']}.png"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-ss", f"{mid:.3f}",
                    "-i", str(video_path),
                    "-frames:v", "1",
                    str(fp),
                ],
                check=True,
            )
            if not fp.is_file():
                raise RuntimeError(f"ffmpeg wrote no frame for {b['id']} at {mid:.3f}s (video dur={vid_dur:.3f}s)")
            im = Image.open(fp).convert("RGB")
            tiles.append((b, im))

        w0, h0 = tiles[0][1].size
        is_short = h0 > w0
        ncols = cols or (4 if is_short else 3)
        nrows = math.ceil(n / ncols)
        tw = 300 if is_short else 420
        th = int(tw * (h0 / w0))
        bar_h = 34
        pad = 12
        font = _load_font(15)

        sheet_w = pad + ncols * (tw + pad)
        sheet_h = pad + nrows * (th + bar_h + pad)
        canvas = Image.new("RGB", (sheet_w, sheet_h), (6, 9, 19))
        draw = ImageDraw.Draw(canvas)

        for idx, (b, im) in enumerate(tiles):
            r, c = divmod(idx, ncols)
            x = pad + c * (tw + pad)
            y = pad + r * (th + bar_h + pad)
            resized = im.resize((tw, th), Image.Resampling.LANCZOS)
            canvas.paste(resized, (x, y))
            draw.rectangle([x, y, x + tw, y + th], outline=(56, 189, 248), width=1)
            draw.rectangle([x, y + th, x + tw, y + th + bar_h], fill=(15, 23, 42))
            label = f"{b['id']} {float(b['start']):.1f}-{float(b['end']):.1f}s | {str(b.get('title', ''))[:24]}"
            draw.text((x + 8, y + th + 8), label, fill=(248, 250, 252), font=font)

        png_out = Path(f"{out_prefix}.png")
        jpg_out = Path(f"{out_prefix}.jpg")
        canvas.save(png_out, format="PNG")
        max_w = 1280
        jpg_img = canvas if canvas.width <= max_w else canvas.resize(
            (max_w, int(canvas.height * max_w / canvas.width)), Image.Resampling.LANCZOS
        )
        jpg_img.save(jpg_out, format="JPEG", quality=82, optimize=True)
        return png_out, jpg_out


def main() -> None:
    ap = argparse.ArgumentParser(description="Build PNG + compact JPG beat contact sheets.")
    ap.add_argument("video", type=Path)
    ap.add_argument("beats", type=Path)
    ap.add_argument("out_prefix", type=Path)
    ap.add_argument("--cols", type=int, default=None)
    ap.add_argument("--frac", type=float, default=0.82)
    args = ap.parse_args()
    png_out, jpg_out = build_contact_sheet(args.video, args.beats, args.out_prefix, args.cols, args.frac)
    print(f"Wrote {png_out} and {jpg_out}")


if __name__ == "__main__":
    main()
