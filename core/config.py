import os
import re
from pathlib import Path
from typing import Any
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
    return _expand_env(data)


def load_channel(slug: str) -> dict[str, Any]:
    load_env()
    cfg_path = STUDIO_ROOT / "channels" / slug / "channel.yaml"
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Channel config not found: {cfg_path}")
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    data["_config_path"] = str(cfg_path)
    return _expand_env(data)


def list_channels() -> list[dict[str, Any]]:
    load_env()
    root = STUDIO_ROOT / "channels"
    out: list[dict[str, Any]] = []
    if not root.is_dir():
        return out
    for cfg_path in sorted(root.glob("*/channel.yaml")):
        if cfg_path.parent.name.startswith("_"):
            continue
        data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        data["_config_path"] = str(cfg_path)
        out.append(_expand_env(data))
    return out
