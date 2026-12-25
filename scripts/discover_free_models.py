import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.config import load_env


def _get_json(url: str, api_key: str = "") -> dict:
    headers = {"User-Agent": "yt-studio-orchestrator/1.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _is_zero_price(val) -> bool:
    try:
        return float(val) == 0.0
    except (TypeError, ValueError):
        return False


def discover() -> None:
    load_env()
    print("=== OpenRouter Free Models ===")
    try:
        data = _get_json("https://openrouter.ai/api/v1/models", os.environ.get("OPENROUTER_API_KEY", ""))
        free = []
        for m in data.get("data", []):
            mid = m.get("id", "")
            pr = m.get("pricing") or {}
            if mid.endswith(":free") or (_is_zero_price(pr.get("prompt")) and _is_zero_price(pr.get("completion"))):
                free.append((mid, int(m.get("context_length") or 0)))
        free.sort(key=lambda x: (-x[1], x[0]))
        if not free:
            print("  (none returned)")
        for mid, ctx in free[:25]:
            print(f"  {mid:<55} ctx={ctx}")
    except Exception as exc:
        print(f"  OpenRouter query failed: {exc}")

    print("\n=== Gemini AI Studio Models ===")
    gkey = os.environ.get("GEMINI_API_KEY", "").strip()
    if not gkey:
        print("  (set GEMINI_API_KEY in .env to list live Gemini models)")
    else:
        try:
            data = _get_json("https://generativelanguage.googleapis.com/v1beta/openai/models", gkey)
            for m in sorted(data.get("data", []), key=lambda x: x.get("id", ""))[:25]:
                print(f"  {m.get('id', '')}")
        except Exception as exc:
            print(f"  Gemini query failed: {exc}")

    print("\n=== Groq Models ===")
    qkey = os.environ.get("GROQ_API_KEY", "").strip()
    if not qkey:
        print("  (set GROQ_API_KEY in .env to list live Groq models)")
    else:
        try:
            data = _get_json("https://api.groq.com/openai/v1/models", qkey)
            for m in sorted(data.get("data", []), key=lambda x: x.get("id", ""))[:25]:
                print(f"  {m.get('id', '')}")
        except Exception as exc:
            print(f"  Groq query failed: {exc}")


if __name__ == "__main__":
    discover()
