import argparse
import wave
from pathlib import Path

import numpy as np

SR = 48000


def save_wav(path: Path, sig: np.ndarray) -> None:
    peak = float(np.max(np.abs(sig))) if sig.size else 1.0
    if peak > 0.96:
        sig = sig * (0.96 / peak)
    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    print(f"Saved: {path} ({len(sig) / SR:.2f}s)")


def butter_fft(sig: np.ndarray, f_lo: float | None = None, f_hi: float | None = None) -> np.ndarray:
    spec = np.fft.rfft(sig.astype(np.float64))
    freqs = np.fft.rfftfreq(len(sig), 1.0 / SR)
    mask = np.ones_like(freqs)
    if f_lo is not None:
        mask *= 1.0 / (1.0 + (f_lo / np.maximum(freqs, 1.0)) ** 4)
        mask[0] = 0.0
    if f_hi is not None:
        mask *= 1.0 / (1.0 + (freqs / f_hi) ** 4)
    return np.fft.irfft(spec * mask, n=len(sig)).astype(np.float32)


def add_delay(sig: np.ndarray, delay_s: float, taps: tuple[float, ...] = (0.38, 0.20, 0.09)) -> np.ndarray:
    out = sig.copy()
    d = int(round(delay_s * SR))
    for k, gain in enumerate(taps, start=1):
        shift = k * d
        if shift < len(sig):
            out[shift:] += sig[:-shift] * gain
    return out


def build_bed(duration_s: float, out_path: Path, bpm: float = 90.0, seed: int = 7) -> None:
    rng = np.random.default_rng(seed)
    n = int(round(duration_s * SR))
    beat_s = 60.0 / bpm
    chord_dur = beat_s * 8.0  # 2 bars per chord (~5.33s at 90 BPM)

    # Curious, warm science-explainer progression: Dm9 -> Bbmaj7 -> Fmaj7 -> Cadd9
    chords = [
        {
            "bass": 146.83,
            "pad": (146.83, 174.61, 220.00, 261.63, 329.63),
            "arp": (293.66, 349.23, 440.00, 659.25, 523.25, 440.00, 349.23, 329.63),
        },
        {
            "bass": 116.54,
            "pad": (116.54, 146.83, 174.61, 220.00, 293.66),
            "arp": (293.66, 349.23, 440.00, 587.33, 523.25, 440.00, 349.23, 293.66),
        },
        {
            "bass": 130.81,
            "pad": (130.81, 174.61, 220.00, 261.63, 329.63),
            "arp": (261.63, 349.23, 440.00, 659.25, 523.25, 440.00, 349.23, 261.63),
        },
        {
            "bass": 130.81,
            "pad": (130.81, 164.81, 196.00, 293.66, 392.00),
            "arp": (329.63, 392.00, 587.33, 659.25, 587.33, 392.00, 329.63, 293.66),
        },
    ]

    pad_bus = np.zeros(n, dtype=np.float32)
    arp_bus = np.zeros(n, dtype=np.float32)
    pulse_bus = np.zeros(n, dtype=np.float32)

    # 1. Warm evolving pad chords with smooth cosine crossfade
    fade_s = 0.85
    c_idx = 0
    t_cur = 0.0
    while t_cur < duration_s:
        ch = chords[c_idx % len(chords)]
        seg_start = max(0.0, t_cur - fade_s * 0.5)
        seg_end = min(duration_s, t_cur + chord_dur + fade_s * 0.5)
        i0, i1 = int(round(seg_start * SR)), int(round(seg_end * SR))
        ln = i1 - i0
        if ln > 16:
            lt = np.arange(ln, dtype=np.float32) / SR
            env = np.ones(ln, dtype=np.float32)
            fn = min(int(round(fade_s * SR)), ln // 2)
            if fn > 0:
                ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, fn, dtype=np.float32))
                env[:fn] *= ramp
                env[-fn:] *= ramp[::-1]

            voice = np.zeros(ln, dtype=np.float32)
            for f in ch["pad"]:
                for det in (0.9975, 1.0025):
                    fd = f * det
                    voice += (
                        np.sin(2.0 * np.pi * fd * lt)
                        + 0.28 * np.sin(2.0 * np.pi * (2.0 * fd) * lt)
                    )
            voice /= len(ch["pad"]) * 2.0
            bass = np.sin(2.0 * np.pi * ch["bass"] * lt) * 0.24
            pad_bus[i0:i1] += (voice * 0.85 + bass) * env

        # 2. Gentle marimba-like eighth-note arpeggio
        step_s = beat_s * 0.5
        vel = (0.95, 0.52, 0.78, 0.58, 1.00, 0.50, 0.74, 0.48)
        note_len = int(round(0.42 * SR))
        nt = np.arange(note_len, dtype=np.float32) / SR
        n_env = (1.0 - np.exp(-nt / 0.009)) * np.exp(-nt / 0.145)

        for step in range(16):
            st_t = t_cur + step * step_s
            if st_t >= duration_s:
                break
            ni = int(round(st_t * SR))
            end_i = min(n, ni + note_len)
            m = end_i - ni
            f = ch["arp"][step % len(ch["arp"])]
            pluck = (
                np.sin(2.0 * np.pi * f * nt[:m])
                + 0.24 * np.sin(2.0 * np.pi * (2.0 * f) * nt[:m]) * np.exp(-nt[:m] / 0.06)
            )
            arp_bus[ni:end_i] += pluck * n_env[:m] * vel[step % len(vel)] * 0.16

        t_cur += chord_dur
        c_idx += 1

    # Dotted-eighth echo gives ScienceClic-style motion
    arp_bus = add_delay(arp_bus, delay_s=0.75 * beat_s, taps=(0.40, 0.22, 0.10))

    # 3. Subtle rhythmic heartbeat kick + airy off-beat tick
    kick_len = int(round(0.22 * SR))
    kt = np.arange(kick_len, dtype=np.float32) / SR
    kick_freq = 58.0 + 62.0 * np.exp(-kt / 0.035)
    kick_phase = 2.0 * np.pi * np.cumsum(kick_freq) / SR
    kick = np.sin(kick_phase).astype(np.float32) * np.exp(-kt / 0.085) * 0.20

    shk_len = int(round(0.055 * SR))
    shk_env = np.exp(-np.arange(shk_len, dtype=np.float32) / (0.014 * SR))

    b_idx = 0
    bt = 0.0
    while bt < duration_s:
        bi = int(round(bt * SR))
        if b_idx % 2 == 0:
            end_i = min(n, bi + kick_len)
            pulse_bus[bi:end_i] += kick[: end_i - bi]
        off_i = int(round((bt + beat_s * 0.5) * SR))
        if off_i < n:
            end_s = min(n, off_i + shk_len)
            noise = rng.standard_normal(end_s - off_i).astype(np.float32)
            pulse_bus[off_i:end_s] += noise * shk_env[: end_s - off_i] * 0.022
        bt += beat_s
        b_idx += 1

    # Shape each bus cleanly so nothing clashes with spoken narration
    t_all = np.arange(n, dtype=np.float32) / SR
    pad_lfo = 0.88 + 0.12 * np.sin(2.0 * np.pi * 0.11 * t_all)
    pad_bus = butter_fft(pad_bus * pad_lfo, f_lo=90.0, f_hi=1350.0)
    arp_bus = butter_fft(arp_bus, f_lo=220.0, f_hi=2900.0)
    pulse_bus = butter_fft(pulse_bus, f_lo=55.0, f_hi=7500.0)

    mix = pad_bus * 0.72 + arp_bus * 0.58 + pulse_bus * 0.55
    mix = butter_fft(mix, f_lo=65.0, f_hi=8200.0)

    # Gentle intro swell + clean outro fade
    fi = min(int(round(1.1 * SR)), n // 6)
    fo = min(int(round(2.4 * SR)), n // 4)
    mix[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32) ** 1.4
    mix[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32) ** 1.5

    # Normalize to comfortable bed level (-1 dBFS peak; FFmpeg sets ducked level)
    peak = float(np.max(np.abs(mix)))
    if peak > 1e-6:
        mix *= 0.85 / peak
    save_wav(out_path, mix)


def build_sfx(sfx_dir: Path, seed: int = 9) -> None:
    rng = np.random.default_rng(seed)

    # Soft transition whoosh (0.45s)
    nw = int(round(0.45 * SR))
    tw = np.linspace(0.0, 1.0, nw, dtype=np.float32)
    env_w = (tw ** 1.7) * ((1.0 - tw) ** 2.3)
    env_w /= float(np.max(env_w))
    noise_w = butter_fft(rng.standard_normal(nw).astype(np.float32), f_lo=320.0, f_hi=2200.0)
    sweep_f = 130.0 + 240.0 * np.sin(np.pi * tw)
    tone_w = np.sin(2.0 * np.pi * np.cumsum(sweep_f) / SR).astype(np.float32) * 0.14
    save_wav(sfx_dir / "whoosh_soft.wav", (noise_w * 0.60 + tone_w) * env_w * 0.75)

    # Subtle UI reveal pop (0.14s)
    npop = int(round(0.14 * SR))
    tp = np.arange(npop, dtype=np.float32) / SR
    pf = 240.0 + 420.0 * np.exp(-tp / 0.025)
    pop = np.sin(2.0 * np.pi * np.cumsum(pf) / SR).astype(np.float32)
    pop *= (1.0 - np.exp(-tp / 0.004)) * np.exp(-tp / 0.038)
    save_wav(sfx_dir / "pop_reveal.wav", pop * 0.75)

    # Warm logo resolve chime (1.6s, D5 - A5 - E6)
    nc = int(round(1.60 * SR))
    tc = np.arange(nc, dtype=np.float32) / SR
    chime = np.zeros(nc, dtype=np.float32)
    for delay_s, freq, gain in ((0.00, 587.33, 0.45), (0.045, 880.00, 0.32), (0.095, 1318.51, 0.22)):
        i0 = int(round(delay_s * SR))
        lt = tc[: nc - i0]
        env = (1.0 - np.exp(-lt / 0.010)) * np.exp(-lt / 0.46)
        chime[i0:] += (np.sin(2.0 * np.pi * freq * lt) + 0.18 * np.sin(4.0 * np.pi * freq * lt)) * env * gain
    save_wav(sfx_dir / "chime_resolve.wav", chime * 0.85)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=Path("/mnt/d/media-jobs/_audio-library"))
    ap.add_argument("--duration", type=float, default=52.0)
    ap.add_argument("--bpm", type=float, default=90.0)
    args = ap.parse_args()

    (args.out_dir / "music").mkdir(parents=True, exist_ok=True)
    (args.out_dir / "sfx").mkdir(parents=True, exist_ok=True)

    build_bed(args.duration, args.out_dir / "music" / "ilm_decode_bed_v1.wav", bpm=args.bpm)
    build_sfx(args.out_dir / "sfx")


if __name__ == "__main__":
    main()
