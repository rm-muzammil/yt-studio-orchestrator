import os
import re
from pathlib import Path
from typing import cast, Any
import yaml

STUDIO_ROOT = Path(__file__).resolve().parent.parent
_ENV_VAR_RE = re.compile(r"\$\{([A-Z0-9_]+)\}")


def load_env(env_path: Path | None = None) -> None:
    path = env_path or (STUDIO_ROOT / ".env")
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        os.environ.setdefault(key, val)


def _expand_env(obj: Any) -> Any:
    if isinstance(obj, str):
        return _ENV_VAR_RE.sub(lambda m: os.environ.get(m.group(1), ""), obj)
    if isinstance(obj, list):
        return [_expand_env(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _expand_env(v) for k, v in obj.items()}
    return obj


def get_db_path() -> Path:
    load_env()
    return Path(os.environ.get("STUDIO_DB", "/mnt/d/media-jobs/_studio/studio.db"))


def load_models_config() -> dict[str, Any]:
    load_env()
    cfg_path = STUDIO_ROOT / "config" / "models.yaml"
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    return cast(dict[str, Any], _expand_env(data))


def load_channel(slug: str) -> dict[str, Any]:
    load_env()
    cfg_path = STUDIO_ROOT / "channels" / slug / "channel.yaml"
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Channel config not found: {cfg_path}")
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    data["_config_path"] = str(cfg_path)
    return cast(dict[str, Any], _expand_env(data))


def get_profile(ch: dict[str, Any], fmt: str = "long") -> dict[str, Any]:
    """Return resolved render/script profile ('long' or 'short') with v1 fallback."""
    video = dict(ch.get("video") or {})
    captions = dict(ch.get("captions") or {})
    voice = dict(ch.get("voice") or {})
    audio = dict(ch.get("audio") or {})
    profiles = ch.get("profiles") or {}

    if fmt in profiles:
        p = profiles[fmt] or {}
    elif fmt == "long":
        p = {}
    elif fmt == "short":
        p = {
            "aspect": "9:16",
            "width": 1080,
            "height": 1920,
            "fps": int(video.get("fps", 24)),
            "target_duration_s": 52,
            "word_range": [115, 155],
            "broll_scale": 0.68,
            "tts_mode": "single_take",
            "captions": {"font_size": 72, "margin_v": 320},
        }
    else:
        raise ValueError(f"Unknown profile '{fmt}' (expected 'long', 'short', or one in channel.yaml profiles)")

    dur = int(p.get("target_duration_s", ch.get("target_duration_s", 60)))
    raw_range = p.get("word_range")
    if isinstance(raw_range, (list, tuple)) and len(raw_range) == 2:
        word_range = [int(raw_range[0]), int(raw_range[1])]
    else:
        word_range = [max(40, int(dur * 1.9)), max(60, int(dur * 3.1))]

    width = int(p.get("width", video.get("width", 1920)))
    height = int(p.get("height", video.get("height", 1080)))
    merged_caps = {**captions, **(p.get("captions") or {})}
    if height > width:
        merged_caps.setdefault("font_size", 72)
        merged_caps.setdefault("margin_v", 320)
    else:
        merged_caps.setdefault("font_size", 52)
        merged_caps.setdefault("margin_v", 68)

    return cast(dict[str, Any], {
        "format": fmt,
        "aspect": str(p.get("aspect", "9:16" if height > width else "16:9")),
        "width": width,
        "height": height,
        "fps": int(p.get("fps", video.get("fps", 24))),
        "target_duration_s": dur,
        "word_range": word_range,
        "broll_scale": float(p.get("broll_scale", video.get("broll_scale", 0.80))),
        "grain": int(p.get("grain", video.get("grain", 3))),
        "tts_mode": str(p.get("tts_mode", "sectioned" if dur >= 120 else "single_take")),
        "voice": voice,
        "audio": audio,
        "captions": merged_caps,
    })


def list_channels() -> list[dict[str, Any]]:
    load_env()
    root = STUDIO_ROOT / "channels"
    out: list[dict[str, Any]] = []
    if not root.is_dir():
        return cast(list[dict[str, Any]], out)
    for cfg_path in sorted(root.glob("*/channel.yaml")):
        if cfg_path.parent.name.startswith("_"):
            continue
        data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        data["_config_path"] = str(cfg_path)
        out.append(_expand_env(data))
    return cast(list[dict[str, Any]], out)
