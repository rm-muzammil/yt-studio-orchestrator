import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from core.config import load_models_config
from core.state_db import log_llm_call

_THINK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def _strip_reasoning(text: str) -> str:
    return _THINK_RE.sub("", text).strip()


def extract_json(text: str) -> Any:
    s = _strip_reasoning(text)
    if not s:
        raise ValueError("Empty model response after stripping reasoning tags")
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    for match in _FENCE_RE.finditer(s):
        try:
            return json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            continue
    lo, hi = s.find("{"), s.rfind("}")
    if lo != -1 and hi > lo:
        try:
            return json.loads(s[lo : hi + 1])
        except json.JSONDecodeError:
            pass
    raise ValueError(f"Invalid JSON output (head={s[:180]!r})")


def _post_chat(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
    timeout: int,
    extra_headers: dict[str, str],
    use_json_mode: bool,
) -> tuple[str, int, int, str]:
    url = base_url.rstrip("/") + "/chat/completions"
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if use_json_mode:
        payload["response_format"] = {"type": "json_object"}

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "yt-studio-orchestrator/1.0",
        **extra_headers,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")[:400]
        if e.code == 400 and use_json_mode:
            return _post_chat(
                base_url=base_url,
                api_key=api_key,
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                extra_headers=extra_headers,
                use_json_mode=False,
            )
        raise RuntimeError(f"HTTP {e.code}: {err_body}") from e

    choices = body.get("choices") or []
    if not choices:
        raise RuntimeError(f"No choices returned: {str(body)[:300]}")
    ch0 = choices[0]
    finish = str(ch0.get("finish_reason") or "")
    content = (ch0.get("message") or {}).get("content", "")
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    content = str(content or "")
    if not content.strip():
        raise RuntimeError(f"Empty model response (finish_reason={finish!r}, raw={str(body)[:240]})")
    usage = body.get("usage") or {}
    return content, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0), finish


class LLMRouter:
    def __init__(self, db_path: Path | None = None) -> None:
        self.cfg = load_models_config()
        self.db_path = db_path

    def complete(
        self,
        role: str,
        messages: list[dict[str, str]],
        *,
        channel_slug: str = "",
        episode_slug: str = "",
        temperature: float = 0.45,
        max_tokens: int = 4096,
        timeout: int = 75,
        expect_json: bool = False,
        required_keys: tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        candidates = (self.cfg.get("roles") or {}).get(role) or []
        if not candidates:
            raise ValueError(f"Unknown LLM role: {role}")

        errors: list[str] = []
        providers = self.cfg.get("providers") or {}

        for idx, cand in enumerate(candidates):
            pname = cand["provider"]
            model = str(cand.get("model", "")).strip()
            pcfg = providers.get(pname)
            if not pcfg:
                errors.append(f"{pname}: provider not defined")
                continue
            api_key = os.environ.get(pcfg["api_key_env"], "").strip()
            if not api_key:
                errors.append(f"{pname}: {pcfg['api_key_env']} not set")
                continue
            if not model:
                errors.append(f"{pname}: model ID not set in .env")
                continue

            use_json = bool(expect_json and pcfg.get("supports_json_mode", False))
            t0 = time.monotonic()
            try:
                parsed = None
                text = ""
                p_tok = 0
                c_tok = 0
                attempt_msgs = list(messages)
                max_attempts = 2 if expect_json else 1
                for attempt in range(max_attempts):
                    temp = temperature if attempt == 0 else min(temperature, 0.2)
                    text, pt, ct, finish = _post_chat(
                        base_url=pcfg["base_url"],
                        api_key=api_key,
                        model=model,
                        messages=attempt_msgs,
                        temperature=temp,
                        max_tokens=max_tokens,
                        timeout=timeout,
                        extra_headers=pcfg.get("extra_headers") or {},
                        use_json_mode=use_json,
                    )
                    p_tok += pt
                    c_tok += ct
                    if not expect_json:
                        break
                    try:
                        parsed = extract_json(text)
                        if required_keys:
                            if not isinstance(parsed, dict):
                                raise ValueError("Expected JSON object")
                            missing = [k for k in required_keys if k not in parsed]
                            if missing:
                                raise ValueError(
                                    f"Missing JSON keys: {missing} (got={list(parsed.keys())})"
                                )
                        break
                    except ValueError as exc:
                        err_s = f"{exc} [finish={finish}]"
                        if attempt + 1 >= max_attempts:
                            raise ValueError(err_s) from exc
                        req_hint = f" Required top-level keys: {list(required_keys)}." if required_keys else ""
                        attempt_msgs = list(messages) + [
                            {
                                "role": "user",
                                "content": (
                                    f"Previous JSON output failed validation: {err_s}. "
                                    f"Return ONLY one complete, strictly valid JSON object "
                                    f"(every key and string double-quoted, no trailing text).{req_hint}"
                                ),
                            }
                        ]
                latency_ms = int((time.monotonic() - t0) * 1000)

                log_llm_call(
                    role=role,
                    provider=pname,
                    model=model,
                    status="ok",
                    latency_ms=latency_ms,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    channel_slug=channel_slug,
                    episode_slug=episode_slug,
                    db_path=self.db_path,
                )
                return {
                    "provider": pname,
                    "model": model,
                    "text": text,
                    "json": parsed,
                    "prompt_tokens": p_tok,
                    "completion_tokens": c_tok,
                    "latency_ms": latency_ms,
                }
            except Exception as exc:
                latency_ms = int((time.monotonic() - t0) * 1000)
                status = "bad_json" if isinstance(exc, (ValueError, json.JSONDecodeError)) else "error"
                msg = str(exc)
                log_llm_call(
                    role=role,
                    provider=pname,
                    model=model,
                    status=status,
                    latency_ms=latency_ms,
                    error_msg=msg,
                    channel_slug=channel_slug,
                    episode_slug=episode_slug,
                    db_path=self.db_path,
                )
                errors.append(f"{pname}/{model}: {msg}")
                if idx + 1 < len(candidates):
                    time.sleep(0.8)

        raise RuntimeError(f"All LLM candidates failed for role '{role}':\n  - " + "\n  - ".join(errors))
