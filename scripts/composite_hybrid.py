import argparse
import json
import os
import subprocess
from pathlib import Path

IMAGE = "mcp-sandbox-media:latest"
DOCKER_MEM = os.environ.get("DOCKER_MEM", "2048m")
X264_THREADS = os.environ.get("X264_THREADS", "4")
X264_PRESET = os.environ.get("X264_PRESET", "fast")
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

DEFAULT_SFX_MAP = {
    "transition": {"file": "sfx/whoosh_soft.wav", "vol": 0.24, "punch": False},
    "reveal": {"file": "sfx/pop_reveal.wav", "vol": 0.26, "punch": False},
    "impact": {"file": "sfx/impact_sub.wav", "vol": 0.34, "punch": True},
    "riser": {"file": "sfx/riser_hook.wav", "vol": 0.28, "punch": False},
    "resolve": {"file": "sfx/chime_resolve.wav", "vol": 0.28, "punch": False},
    "click": {"file": "sfx/latch_click.wav", "vol": 0.26, "punch": False},
    "electric": {"file": "sfx/electric_pulse.wav", "vol": 0.28, "punch": False},
    "thud": {"file": "sfx/tennis_thud.wav", "vol": 0.34, "punch": True},
}


def docker_base(job_dir: Path, audio_lib: Path) -> list[str]:
    cmd = [
        "docker", "run", "--rm", "--network", "none",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "65534:65534", "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--memory", DOCKER_MEM, "--memory-swap", DOCKER_MEM,
        "-v", f"{job_dir}:/work:rw",
        "-v", f"{audio_lib}:/audio-lib:ro",
    ]
    if Path("/usr/share/fonts").is_dir():
        cmd += ["-v", "/usr/share/fonts:/fonts:ro"]
    cmd.append(IMAGE)
    return cmd


def has_ass_filter(job_dir: Path, audio_lib: Path) -> bool:
    cmd = [
        "docker", "run", "--rm", "--network", "none",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "65534:65534", "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        IMAGE, "ffmpeg", "-hide_banner", "-filters",
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg filter probe failed (exit {res.returncode}): {res.stderr.strip()}")
    return any(ln.split()[1] == "ass" for ln in res.stdout.splitlines() if len(ln.split()) >= 2)


def probe_video(job_dir: Path, audio_lib: Path, rel_path: str) -> tuple[int, int, float]:
    cmd = docker_base(job_dir, audio_lib) + [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height:format=duration",
        "-of", "json", f"/work/{rel_path}",
    ]
    data = json.loads(subprocess.check_output(cmd, text=True))
    st = data["streams"][0]
    return int(st["width"]), int(st["height"]), float(data["format"]["duration"])


def probe_duration(job_dir: Path, audio_lib: Path, rel_path: str) -> float:
    cmd = docker_base(job_dir, audio_lib) + [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=nk=1:nw=1", f"/work/{rel_path}",
    ]
    return float(subprocess.check_output(cmd, text=True).strip())


def collect_sfx_events(plan: dict, job_dir: Path, audio_lib: Path, vid_dur: float) -> list[dict]:
    sfx_map = {**DEFAULT_SFX_MAP, **plan.get("sfx_map", {})}
    raw: list[dict] = []

    for item in plan.get("sfx", []):
        raw.append({
            "file": item["file"],
            "at": float(item["at"]),
            "vol": float(item.get("vol", 0.25)),
            "punch": bool(item.get("punch", False)),
        })

    auto_rel = plan.get("auto_sfx_rel")
    if auto_rel:
        auto_path = job_dir / auto_rel
        if auto_path.is_file():
            for ev in json.loads(auto_path.read_text(encoding="utf-8")):
                spec = sfx_map.get(ev.get("kind", ""))
                if not spec and not ev.get("file"):
                    continue
                fname = ev.get("file") or spec["file"]
                raw.append({
                    "file": fname,
                    "at": float(ev["at"]),
                    "vol": float(ev.get("vol", spec["vol"] if spec else 0.25)),
                    "punch": bool(ev.get("punch", spec.get("punch", False) if spec else False)),
                })

    resolved = []
    for ev in raw:
        p = audio_lib / ev["file"]
        if not p.is_file():
            print(f"Skipping missing SFX: {p}")
            continue
        at_s = ev["at"]
        if at_s < 0:
            at_s = max(0.0, vid_dur + at_s)
        resolved.append({**ev, "at": at_s})

    # Sort and deduplicate same-file triggers within cooldown window (keep louder cue)
    cooldown = float(plan.get("sfx_cooldown", 0.18))
    resolved.sort(key=lambda e: e["at"])
    deduped: list[dict] = []
    for ev in resolved:
        dup_idx = next(
            (i for i in range(len(deduped) - 1, -1, -1)
             if deduped[i]["file"] == ev["file"] and ev["at"] - deduped[i]["at"] < cooldown),
            None,
        )
        if dup_idx is not None:
            if ev["vol"] > deduped[dup_idx]["vol"]:
                deduped[dup_idx] = ev
        else:
            deduped.append(ev)
    return deduped


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("plan_json", type=Path)
    ap.add_argument("--job-dir", type=Path, default=Path("/mnt/d/media-jobs/001-quantum-tunneling"))
    ap.add_argument("--audio-lib", type=Path, default=Path("/mnt/d/media-jobs/_audio-library"))
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--manim-video", help="Override manim_video_rel")
    ap.add_argument("--voice", help="Override voice_wav_rel")
    ap.add_argument("--captions-ass", help="Override captions_ass_rel (relative to job-dir)")
    ap.add_argument("--no-ass", action="store_true", help="Skip burning ASS captions")
    ap.add_argument("--output", help="Override output_rel")
    args = ap.parse_args()

    plan = json.loads(args.plan_json.read_text(encoding="utf-8"))
    video_rel = args.manim_video or plan["manim_video_rel"]
    voice_rel = args.voice or plan["voice_wav_rel"]
    out_rel = args.output or plan["output_rel"]
    grain = int(plan.get("grain", 3))
    broll_scale = float(plan.get("broll_scale", 0.80))

    ass_rel = None if args.no_ass else (args.captions_ass or plan.get("captions_ass_rel"))
    active_ass = None
    if ass_rel:
        ass_path = args.job_dir / ass_rel
        if ass_path.is_file():
            if not has_ass_filter(args.job_dir, args.audio_lib):
                raise RuntimeError(
                    "Docker FFmpeg image lacks libass (`ass` filter). "
                    "Run with --no-ass, then burn ASS captions using host /usr/bin/ffmpeg."
                )
            active_ass = ass_rel
        else:
            print(f"Skipping missing ASS captions: {ass_path}")

    w, h, vid_dur = probe_video(args.job_dir, args.audio_lib, video_rel)
    voice_dur = probe_duration(args.job_dir, args.audio_lib, voice_rel)
    pad_dur = max(0.0, vid_dur - voice_dur) + 0.50
    print(f"Base video: {w}x{h}, {vid_dur:.2f}s | Voice: {voice_dur:.2f}s (pad={pad_dur:.2f}s)")

    inputs = [
        "-i", f"/work/{video_rel}",
        "-i", f"/work/{voice_rel}",
        "-stream_loop", "-1", "-i", f"/audio-lib/{plan['music_wav']}",
    ]
    next_idx = 3

    active_broll = []
    for item in plan.get("broll", []):
        p = args.job_dir / "broll" / item["file"]
        if not p.is_file():
            print(f"Skipping missing B-roll/photo: {p}")
            continue
        is_img = p.suffix.lower() in IMAGE_EXTS
        active_broll.append((next_idx, item, is_img))
        if is_img:
            # Single-frame input; zoompan d=total_frames produces exact duration without loop bloat
            inputs += ["-i", f"/work/broll/{item['file']}"]
        else:
            dur = float(item["end"]) - float(item["start"])
            offset = float(item.get("offset", 0.0))
            inputs += [
                "-stream_loop", "-1", "-ss", f"{offset:.3f}",
                "-t", f"{dur:.3f}", "-i", f"/work/broll/{item['file']}",
            ]
        next_idx += 1

    sfx_events = collect_sfx_events(plan, args.job_dir, args.audio_lib, vid_dur)
    active_sfx = []
    for ev in sfx_events:
        active_sfx.append((next_idx, ev["at"], ev["vol"], ev["punch"]))
        inputs += ["-i", f"/audio-lib/{ev['file']}"]
        next_idx += 1

    fc: list[str] = []

    # --- Video chain: centered 80% viewport, muted slate frame, smooth 2x Ken Burns ---
    cw = int(round(w * broll_scale / 2)) * 2
    ch = int(round(h * broll_scale / 2)) * 2
    cx_pos = (w - cw) // 2
    cy_pos = (h - ch) // 2
    bt = max(2, int(round(h / 400)))

    cur_v = "0:v"
    for i, (inp_idx, item, is_img) in enumerate(active_broll):
        st, en = float(item["start"]), float(item["end"])
        dur = en - st
        total_frames = max(1, int(round(dur * args.fps)))
        max_n = max(1, total_frames - 1)
        default_fade = min(float(item.get("fade", 0.24)), dur / 3.0)
        fade_in = min(float(item.get("fade_in", default_fade)), dur / 2.0)
        fade_out = min(float(item.get("fade_out", default_fade)), dur / 2.0)
        br = float(item.get("brightness", 0.02))
        ct = float(item.get("contrast", 1.06))
        sat = float(item.get("saturation", 0.90))
        gm = float(item.get("gamma", 1.06))
        zf = float(item.get("zoom_from", 1.00))
        zt = float(item.get("zoom_to", 1.07))
        pan = str(item.get("pan", "center")).lower()
        if pan != "center" and abs(zf - 1.0) < 0.01 and abs(zt - 1.0) < 0.01:
            zf = zt = 1.08

        p_expr = f"(1-cos(PI*min(on/{max_n},1)))/2"
        z_expr = f"{zf:.4f}+({zt - zf:.4f})*{p_expr}"
        if pan == "lr":
            x_expr, y_expr = f"(iw-iw/zoom)*{p_expr}", "(ih-ih/zoom)/2"
        elif pan == "rl":
            x_expr, y_expr = f"(iw-iw/zoom)*(1-{p_expr})", "(ih-ih/zoom)/2"
        elif pan == "ud":
            x_expr, y_expr = "(iw-iw/zoom)/2", f"(ih-ih/zoom)*{p_expr}"
        elif pan == "du":
            x_expr, y_expr = "(iw-iw/zoom)/2", f"(ih-ih/zoom)*(1-{p_expr})"
        else:
            x_expr, y_expr = "(iw-iw/zoom)/2", "(ih-ih/zoom)/2"

        d_frames = total_frames if is_img else 1
        br_lbl = f"br{i}"
        out_v = f"v{i}"
        chain = []
        if not is_img:
            chain.append(f"fps={args.fps}")
        chain += [
            f"scale={cw * 2}:{ch * 2}:force_original_aspect_ratio=increase",
            f"crop={cw * 2}:{ch * 2}",
            f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={d_frames}:s={cw}x{ch}:fps={args.fps}",
            f"trim=duration={dur:.3f}",
            "setsar=1",
            f"eq=brightness={br:.3f}:contrast={ct:.3f}:saturation={sat:.3f}:gamma={gm:.3f}",
            "colorbalance=rs=-0.04:gs=-0.01:bs=0.06:rm=-0.03:gm=0.0:bm=0.05",
            "vignette=angle=PI/7:eval=init",
            f"drawbox=x=0:y=0:w=iw:h=ih:color=0x64748B@0.42:t={bt}",
            "format=yuva420p",
        ]
        if fade_in > 0.01:
            chain.append(f"fade=t=in:st=0:d={fade_in:.3f}:alpha=1")
        if fade_out > 0.01:
            chain.append(f"fade=t=out:st={max(0.0, dur - fade_out):.3f}:d={fade_out:.3f}:alpha=1")
        chain.append(f"setpts=PTS-STARTPTS+{st:.3f}/TB")

        fc.append(f"[{inp_idx}:v]{','.join(chain)}[{br_lbl}]")
        fc.append(
            f"[{cur_v}][{br_lbl}]overlay=x={cx_pos}:y={cy_pos}:eof_action=pass:"
            f"enable='between(t,{st:.3f},{en:.3f})'[{out_v}]"
        )
        cur_v = out_v

    apply_v = bool(active_broll) or grain > 0 or bool(active_ass)
    if apply_v:
        tail = []
        if grain > 0:
            tail.append(f"noise=alls={grain}:allf=t+u")
        if active_ass:
            if Path("/usr/share/fonts/truetype/ubuntu").is_dir():
                fonts_opt = ":fontsdir=/fonts/truetype/ubuntu"
            elif Path("/usr/share/fonts").is_dir():
                fonts_opt = ":fontsdir=/fonts"
            else:
                fonts_opt = ""
            tail.append(f"ass=/work/{active_ass}{fonts_opt}")
        tail.append("format=yuv420p")
        fc.append(f"[{cur_v}]{','.join(tail)}[vout]")

    # --- Audio chain ---
    it = plan["intensity"]
    outro_st = max(0.0, vid_dur - 2.30)
    voice_inner = f"1.0+{it['hook_voice_boost_lin']}*clip(({it['hook_end']}-t)/0.6,0,1)"
    voice_expr = f"if(isnan(t),1.0,{voice_inner})"

    base_bed_expr = (
        f"{it['base_bed']}"
        f"+{it['hook_boost']}*clip(({it['hook_end']}-t)/0.8,0,1)"
        f"+{it['mid_boost']}*clip((t-{it['mid_start']})/0.5,0,1)*clip(({it['mid_end']}-t)/0.8,0,1)"
        f"+{it['outro_boost']}*clip((t-{outro_st:.2f})/0.6,0,1)"
    )

    mute_terms = []
    for mw in plan.get("mute_windows", []):
        ms, me = float(mw["start"]), float(mw["end"])
        ramp = max(0.01, float(mw.get("ramp", 0.06)))
        fl = float(mw.get("floor", 0.0))
        mute_terms.append(
            f"(1-{1.0 - fl:.3f}*clip((t-{ms:.3f})/{ramp:.3f},0,1)*clip(({me:.3f}-t)/{ramp:.3f},0,1))"
        )
    mute_factor = "*".join(mute_terms) if mute_terms else "1"
    bed_expr = f"if(isnan(t),{it['base_bed']},({base_bed_expr})*{mute_factor})"

    fc.append(
        f"[1:a]volume='{voice_expr}':eval=frame,apad=pad_dur={pad_dur:.3f},asplit=2[vsc][vmix]"
    )
    fc.append("[vmix]aformat=channel_layouts=stereo[vmix_s]")
    fc.append(f"[2:a]volume='{bed_expr}':eval=frame,aformat=channel_layouts=stereo[bed]")
    fc.append(
        "[bed][vsc]sidechaincompress=threshold=0.03:ratio=4.5:attack=18:release=320[bed_d]"
    )

    mix_labels = ["[vmix_s]", "[bed_d]"]
    for i, (inp_idx, at_s, vol, punch) in enumerate(active_sfx):
        ms = int(round(at_s * 1000))
        lbl = f"sfx{i}"
        sfx_chain = []
        if punch:
            sfx_chain += [
                "volume=0.40",
                "equalizer=f=180:t=q:w=1.2:g=6",
                "equalizer=f=320:t=q:w=1.5:g=3",
                "acompressor=threshold=0.09:ratio=3.5:attack=4:release=70",
            ]
            out_vol = vol * 2.5
        else:
            out_vol = vol
        sfx_chain += [
            f"volume={out_vol:.3f}",
            f"adelay={ms}:all=1",
            "aformat=channel_layouts=stereo",
        ]
        fc.append(f"[{inp_idx}:a]{','.join(sfx_chain)}[{lbl}]")
        mix_labels.append(f"[{lbl}]")

    loudnorm_i = float(plan.get("loudnorm_i", -13.6))
    fade_out_st = max(0.0, vid_dur - 1.50)
    fc.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
        f"loudnorm=I={loudnorm_i:.1f}:TP=-1.5:LRA=7,"
        "aresample=48000,aformat=channel_layouts=stereo,"
        f"afade=t=out:st={fade_out_st:.2f}:d=1.40,"
        "alimiter=limit=0.84:attack=3:release=40:level=0[aout]"
    )

    cmd = docker_base(args.job_dir, args.audio_lib) + ["ffmpeg", "-y"] + inputs
    cmd += ["-filter_complex", ";".join(fc)]
    if apply_v:
        cmd += ["-map", "[vout]", "-c:v", "libx264", "-preset", X264_PRESET, "-crf", "20", "-threads", X264_THREADS]
    else:
        cmd += ["-map", "0:v:0", "-c:v", "copy"]
    cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", f"/work/{out_rel}"]

    print(
        f"Rendering {out_rel} ({len(active_broll)} B-roll/photo, {len(active_sfx)} SFX, "
        f"{len(mute_terms)} mute drop(s), grain={grain}, ass={active_ass or 'off'})..."
    )
    subprocess.run(cmd, check=True)
    print(f"Done: {args.job_dir / out_rel}")


if __name__ == "__main__":
    main()
