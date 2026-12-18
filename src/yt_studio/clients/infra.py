from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Self

import httpx


class UpstreamServiceError(RuntimeError):
    """Raised when a downstream infrastructure repository rejects or fails a call."""


@dataclass(frozen=True, slots=True)
class ProxyCallResult:
    status_code: int
    body: dict[str, Any]
    audit_hash: str
    redactions: str
    approval_id: str | None


class CraGatewayClient:
    """Async client for agent-cra-gateway (scoped tokens, HITL proxy, audit verify)."""

    def __init__(
        self,
        base_url: str,
        admin_api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._admin_api_key = admin_api_key
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def issue_episode_token(self, token_request: dict[str, Any]) -> str:
        resp = await self._client.post(
            "/admin/v1/tokens",
            headers={"X-Admin-Key": self._admin_api_key},
            json=token_request,
        )
        if resp.status_code != 201:
            raise UpstreamServiceError(
                f"CRA token issuance failed ({resp.status_code}): {resp.text[:300]}"
            )
        data: Any = resp.json()
        if not isinstance(data, dict) or not isinstance(data.get("access_token"), str):
            raise UpstreamServiceError("CRA token response missing string 'access_token'.")
        return str(data["access_token"])

    async def proxy_call(
        self,
        method: str,
        route_path: str,
        bearer_token: str,
        payload: dict[str, Any],
        *,
        approval_id: str | None = None,
    ) -> ProxyCallResult:
        headers = {"Authorization": f"Bearer {bearer_token}"}
        if approval_id:
            headers["X-HITL-Approval-Id"] = approval_id

        resp = await self._client.request(
            method=method.upper(),
            url=f"/proxy/{route_path.lstrip('/')}",
            headers=headers,
            json=payload,
        )
        raw: Any = resp.json() if resp.content else {}
        body: dict[str, Any] = (
            {str(k): v for k, v in raw.items()} if isinstance(raw, dict) else {"data": raw}
        )
        body_approval = body.get("approval_id")
        header_approval = resp.headers.get("X-HITL-Approval-Id")
        resolved_approval = header_approval or (
            body_approval if isinstance(body_approval, str) else None
        )
        return ProxyCallResult(
            status_code=resp.status_code,
            body=body,
            audit_hash=resp.headers.get("X-CRA-Audit-Hash", ""),
            redactions=resp.headers.get("X-CRA-Redactions", ""),
            approval_id=resolved_approval,
        )

    async def verify_audit_ledger(self) -> dict[str, Any]:
        resp = await self._client.get(
            "/admin/v1/audit/verify",
            headers={"X-Admin-Key": self._admin_api_key},
        )
        if resp.status_code != 200:
            raise UpstreamServiceError(
                f"CRA audit verification failed ({resp.status_code}): {resp.text[:300]}"
            )
        data: Any = resp.json()
        if not isinstance(data, dict):
            raise UpstreamServiceError("Unexpected non-object CRA audit verify response.")
        return {str(k): v for k, v in data.items()}


class McpSandboxClient:
    """Async JSON-RPC 2.0 client for mcp-sandbox-server."""

    def __init__(
        self,
        base_url: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        session_id: str,
        request_id: int = 1,
    ) -> dict[str, Any]:
        resp = await self._client.post(
            "/mcp",
            headers={"X-MCP-Session-Id": session_id},
            json={
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            },
        )
        if resp.status_code != 200:
            raise UpstreamServiceError(
                f"MCP HTTP call failed ({resp.status_code}): {resp.text[:300]}"
            )
        envelope: Any = resp.json()
        if not isinstance(envelope, dict):
            raise UpstreamServiceError("Invalid non-object MCP JSON-RPC envelope.")
        if envelope.get("error"):
            raise UpstreamServiceError(f"MCP JSON-RPC error: {envelope['error']}")
        result = envelope.get("result")
        if not isinstance(result, dict):
            raise UpstreamServiceError("MCP response missing 'result' object.")
        structured = result.get("structuredContent")
        if result.get("isError"):
            raise UpstreamServiceError(f"MCP tool '{tool_name}' failed: {structured}")
        if isinstance(structured, dict):
            return {str(k): v for k, v in structured.items()}
        return {"content": result.get("content", [])}

    async def trigger_n8n_workflow(
        self,
        workflow_slug: str,
        payload: dict[str, Any],
        *,
        session_id: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        return await self.call_tool(
            "trigger_n8n_workflow",
            {
                "workflow_slug": workflow_slug,
                "payload": payload,
                "idempotency_key": idempotency_key,
            },
            session_id=session_id,
        )

    async def run_readonly_query(
        self,
        sql: str,
        *,
        session_id: str,
        max_rows: int = 50,
    ) -> dict[str, Any]:
        return await self.call_tool(
            "pg_readonly_query",
            {"sql": sql, "max_rows": max_rows},
            session_id=session_id,
        )


class RagEvalClient:
    """Async client for rag-eval-harness editorial quality gate."""

    def __init__(
        self,
        base_url: str,
        gate_path: str = "/v1/evaluate",
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._gate_path = "/" + gate_path.lstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def score_script_gate(
        self,
        payload: dict[str, Any],
        *,
        min_score: float = 0.75,
    ) -> dict[str, Any]:
        resp = await self._client.post(self._gate_path, json=payload)
        if resp.status_code not in (200, 201):
            raise UpstreamServiceError(
                f"RAG eval gate failed ({resp.status_code}) on {self._gate_path}: {resp.text[:300]}"
            )
        data: Any = resp.json()
        if not isinstance(data, dict):
            raise UpstreamServiceError("RAG eval gate returned non-object JSON.")
        out = {str(k): v for k, v in data.items()}
        if "passed" not in out and isinstance(out.get("score"), (int, float)):
            out["passed"] = float(out["score"]) >= min_score
        return out
