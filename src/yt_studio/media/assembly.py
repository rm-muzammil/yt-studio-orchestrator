from __future__ import annotations

import re

_SAFE_FILENAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}$")

_SUBTITLE_STYLE = (
    "FontName=DejaVu Sans,FontSize=18,PrimaryColour=&H00F8FAFC,"
    "BackColour=&H800F172A,BorderStyle=3,Outline=1,Alignment=2,MarginV=42"
)


def validate_work_filename(name: str) -> str:
    if ".." in name or not _SAFE_FILENAME_RE.fullmatch(name):
        raise ValueError(
            f"Unsafe media filename '{name}'. Use a simple basename without paths or quotes."
        )
    return name


def build_ffmpeg_assembly_args(
    *,
    image_filename: str,
    audio_filename: str,
    output_filename: str,
    srt_filename: str | None = None,
    burn_captions: bool = False,
    fps: int = 24,
) -> list[str]:
    safe_img = validate_work_filename(image_filename)
    safe_audio = validate_work_filename(audio_filename)
    safe_out = validate_work_filename(output_filename)

    vf_parts = [
        "scale=1920:1080:force_original_aspect_ratio=decrease",
        "pad=1920:1080:(ow-iw)/2:(oh-ih)/2",
        "format=yuv420p",
    ]
    if burn_captions:
        if not srt_filename:
            raise ValueError("srt_filename is required when burn_captions is True.")
        safe_srt = validate_work_filename(srt_filename)
        vf_parts.append(f"subtitles=/work/{safe_srt}:force_style='{_SUBTITLE_STYLE}'")

    return [
        "ffmpeg",
        "-y",
        "-framerate",
        str(fps),
        "-loop",
        "1",
        "-i",
        f"/work/{safe_img}",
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
