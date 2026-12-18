import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from yt_studio.clients.infra import (
    CraGatewayClient,
    McpSandboxClient,
    RagEvalClient,
    UpstreamServiceError,
)
from yt_studio.media.sandbox_runner import MediaSandboxError, build_media_docker_command
from yt_studio.pipeline.orchestrator import run_preflight_gate
from yt_studio.schemas import EpisodePreflightRequest


@pytest.mark.asyncio
async def test_cra_gateway_client_token_hitl_pause_and_verify() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/admin/v1/tokens":
            assert request.headers["X-Admin-Key"] == "test-admin"
            return httpx.Response(201, json={"access_token": "cra1.abc.def"})
        if request.url.path == "/proxy/yt/publish_public":
            assert request.headers["Authorization"] == "Bearer cra1.abc.def"
            return httpx.Response(
                202,
                headers={"X-HITL-Approval-Id": "11111111-1111-1111-1111-111111111111"},
                json={"status": "paused_for_human_approval"},
            )
        if request.url.path == "/admin/v1/audit/verify":
            return httpx.Response(200, json={"valid": True, "checked_entries": 12})
        return httpx.Response(404, json={"error": "not found"})

    mock_http = httpx.AsyncClient(
        base_url="http://cra.local",
        transport=httpx.MockTransport(_handler),
    )
    try:
        async with CraGatewayClient("http://cra.local", "test-admin", client=mock_http) as client:
            token = await client.issue_episode_token({"task_id": "ep-001"})
            assert token == "cra1.abc.def"

            outcome = await client.proxy_call("POST", "yt/publish_public", token, {"ep": "001"})
            assert outcome.status_code == 202
            assert outcome.approval_id == "11111111-1111-1111-1111-111111111111"

            verify = await client.verify_audit_ledger()
            assert verify["valid"] is True
    finally:
        await mock_http.aclose()


@pytest.mark.asyncio
async def test_mcp_and_rag_eval_clients() -> None:
    def _mcp_handler(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content.decode("utf-8"))
        slug = body["params"]["arguments"]["workflow_slug"]
        if slug == "blocked-slug":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {"isError": True, "structuredContent": {"error": "blocked"}},
                },
            )
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {"isError": False, "structuredContent": {"accepted": True}},
            },
        )

    def _rag_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/evaluate"
        return httpx.Response(200, json={"score": 0.88})

    mcp_http = httpx.AsyncClient(
        base_url="http://mcp.local",
        transport=httpx.MockTransport(_mcp_handler),
    )
    rag_http = httpx.AsyncClient(
        base_url="http://rag.local",
        transport=httpx.MockTransport(_rag_handler),
    )
    try:
        async with McpSandboxClient("http://mcp.local", client=mcp_http) as mcp:
            ok = await mcp.trigger_n8n_workflow(
                "upload-yt-private",
                {"ep": "001"},
                session_id="sess-1",
                idempotency_key="idem-1",
            )
            assert ok["accepted"] is True

            with pytest.raises(UpstreamServiceError):
                await mcp.trigger_n8n_workflow(
                    "blocked-slug",
                    {},
                    session_id="sess-1",
                    idempotency_key="idem-2",
                )

        async with RagEvalClient("http://rag.local", "/v1/evaluate", client=rag_http) as rag:
            scored = await rag.score_script_gate({"episode_id": "001"}, min_score=0.75)
            assert scored["passed"] is True
    finally:
        await mcp_http.aclose()
        await rag_http.aclose()


def test_media_docker_command_isolation_and_path_traversal_block() -> None:
    cmd, job_dir = build_media_docker_command(
        episode_id="001-quantum-tunneling",
        media_jobs_root="/mnt/d/media-jobs",
        container_args=["python3", "/work/render_diagram.py"],
    )
    assert "--network" in cmd and "none" in cmd
    assert "--cap-drop" in cmd and "ALL" in cmd
    assert "--read-only" in cmd
    assert "65534:65534" in cmd
    assert "MPLCONFIGDIR=/tmp/matplotlib" in cmd
    assert f"{job_dir}:/work:rw" in cmd

    with pytest.raises(MediaSandboxError):
        build_media_docker_command(
            episode_id="../escape",
            media_jobs_root="/mnt/d/media-jobs",
            container_args=["ls"],
        )


def test_episode_001_json_passes_preflight() -> None:
    raw = Path("episodes/001-quantum-tunneling.json").read_text(encoding="utf-8")
    req = EpisodePreflightRequest.model_validate_json(raw)
    result = run_preflight_gate(req)
    assert result.compliance.passed is True
    assert result.cra_token_request is not None
    assert result.media_sandbox_spec is not None
