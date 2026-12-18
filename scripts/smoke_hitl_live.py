from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import httpx

from yt_studio.clients.infra import CraGatewayClient
from yt_studio.pipeline.orchestrator import run_preflight_gate
from yt_studio.schemas import EpisodePreflightRequest


async def _smoke(
    episode_json: Path,
    base_url: str,
    admin_key: str,
    with_retry: bool,
) -> None:
    req = EpisodePreflightRequest.model_validate_json(episode_json.read_text(encoding="utf-8"))
    # Give each smoke run a unique task_id so prior Redis budget state never interferes
    req.episode.episode_id = f"{req.episode.episode_id}-smoke-{uuid4().hex[:6]}"
    preflight = run_preflight_gate(req)
    if not preflight.compliance.passed or preflight.cra_token_request is None:
        raise SystemExit("Preflight gate failed.")

    async with CraGatewayClient(base_url, admin_key) as cra:
        token = await cra.issue_episode_token(preflight.cra_token_request)
        publish_payload = {
            "episode_id": req.episode.episode_id,
            "title": req.episode.title,
            "ai_disclosure_required": req.episode.ai_disclosure_required,
        }

        paused = await cra.proxy_call("POST", "yt/publish_public", token, publish_payload)
        if paused.status_code != 202 or not paused.approval_id:
            raise SystemExit(
                f"Expected HTTP 202 HITL pause, got {paused.status_code}: {paused.body}"
            )
        print(f"1. HITL pause confirmed: HTTP 202, approval_id={paused.approval_id}")

        async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=15.0) as http:
            decide = await http.post(
                f"/admin/v1/approvals/{paused.approval_id}/decision",
                headers={"X-Admin-Key": admin_key},
                json={
                    "approve": True,
                    "reviewer": "rm-muzammil",
                    "reason": "Milestone 3 live HITL smoke test",
                },
            )
            decide.raise_for_status()
            print("2. Operator approval recorded:", decide.json()["status"])

        if with_retry:
            resumed = await cra.proxy_call(
                "POST",
                "yt/publish_public",
                token,
                publish_payload,
                approval_id=paused.approval_id,
            )
            print(f"3. Post-approval retry status: HTTP {resumed.status_code}")

        ledger = await cra.verify_audit_ledger()
        print("4. Audit chain verify:", json.dumps(ledger))
        if not ledger.get("valid"):
            raise SystemExit("Audit ledger verification FAILED!")


def main() -> None:
    parser = argparse.ArgumentParser(description="Live HITL smoke test vs agent-cra-gateway")
    parser.add_argument("episode_json", type=Path)
    parser.add_argument("--base-url", default=os.getenv("CRA_GATEWAY_BASE_URL", "http://localhost:8095"))
    parser.add_argument("--admin-key", default=os.getenv("CRA_ADMIN_API_KEY", ""))
    parser.add_argument("--with-retry", action="store_true")
    args = parser.parse_args()
    if not args.admin_key:
        raise SystemExit("Pass --admin-key or set CRA_ADMIN_API_KEY.")
    asyncio.run(_smoke(args.episode_json, args.base_url, args.admin_key, args.with_retry))


if __name__ == "__main__":
    main()
