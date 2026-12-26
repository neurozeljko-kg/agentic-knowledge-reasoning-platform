from __future__ import annotations

from datetime import date
from typing import Any

from service.graph_client import AKRPGraphClient
from service.schemas import (
    ActionPayload,
    CheckAnswerabilityRequest,
    ExplainTraceRequest,
    ResolveRulesRequest,
    ValidateActionRequest,
)

_client_instance: AKRPGraphClient | None = None


def get_client() -> AKRPGraphClient:
    global _client_instance
    if _client_instance is None:
        _client_instance = AKRPGraphClient()
    return _client_instance


def set_client(client: AKRPGraphClient) -> None:
    global _client_instance
    _client_instance = client


MCP_TOOL_SPECS: dict[str, dict[str, Any]] = {
    "resolve_applicable_rules": {
        "description": "Resolve ranked active policies, legal citations, and deontic conflicts scoped to one tenant.",
        "inputSchema": ResolveRulesRequest.model_json_schema(),
    },
    "validate_before_action": {
        "description": "Convert a proposed AI agent action payload to RDF and validate it with SHACL (SH-01..SH-12) + DMN 1.3.",
        "inputSchema": ValidateActionRequest.model_json_schema(),
    },
    "explain_decision_trace": {
        "description": "Reconstruct the PROV-O provenance trace for a claim strictly inside the caller tenant's named graphs.",
        "inputSchema": ExplainTraceRequest.model_json_schema(),
    },
    "check_answerability": {
        "description": "Pre-flight SKOS synonym resolution and formula conflict check before invoking an LLM.",
        "inputSchema": CheckAnswerabilityRequest.model_json_schema(),
    },
}


def resolve_applicable_rules(
    tenant_id: str,
    jurisdiction: str,
    workflow: str,
    as_of_date: str,
) -> dict[str, Any]:
    parsed_date = date.fromisoformat(as_of_date)
    return get_client().resolve_applicable_rules(
        tenant_id=tenant_id,
        jurisdiction=jurisdiction,
        workflow=workflow,
        as_of_date=parsed_date,
    ).model_dump(mode="json")


def validate_before_action(
    tenant_id: str,
    action_payload: dict[str, Any],
) -> dict[str, Any]:
    payload = ActionPayload.model_validate(action_payload)
    return get_client().validate_before_action(
        tenant_id=tenant_id,
        action_payload=payload,
    ).model_dump(mode="json")


def explain_decision_trace(
    claim_uri: str,
    tenant_id: str,
) -> dict[str, Any]:
    return get_client().explain_decision_trace(
        claim_uri=claim_uri,
        tenant_id=tenant_id,
    ).model_dump(mode="json")


def check_answerability(
    tenant_id: str,
    query_concepts: list[str],
    as_of_date: str | None = None,
) -> dict[str, Any]:
    parsed_date = date.fromisoformat(as_of_date) if as_of_date else None
    return get_client().check_answerability(
        tenant_id=tenant_id,
        query_concepts=query_concepts,
        as_of_date=parsed_date,
    ).model_dump(mode="json")


def create_mcp_server() -> Any:
    """Instantiate an MCP server across v1 (FastMCP) and v2 (MCPServer) SDK layouts."""
    server_cls = None
    last_err: Exception | None = None
    for mod_name, cls_name in (
        ("mcp.server.fastmcp", "FastMCP"),
        ("mcp.server.mcpserver", "MCPServer"),
    ):
        try:
            mod = __import__(mod_name, fromlist=[cls_name])
            server_cls = getattr(mod, cls_name)
            break
        except (ImportError, AttributeError) as exc:
            last_err = exc

    if server_cls is None:
        raise RuntimeError(
            f"Unsupported installed 'mcp' SDK layout; could not load FastMCP or MCPServer ({last_err})."
        )

    server = server_cls("akrp-governance")
    server.tool()(resolve_applicable_rules)
    server.tool()(validate_before_action)
    server.tool()(explain_decision_trace)
    server.tool()(check_answerability)
    return server


if __name__ == "__main__":
    create_mcp_server().run()