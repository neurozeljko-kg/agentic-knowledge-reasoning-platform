from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException

from service.graph_client import AKRPGraphClient, TenantAccessError
from service.schemas import (
    CheckAnswerabilityRequest,
    CheckAnswerabilityResponse,
    ExplainTraceRequest,
    ExplainTraceResponse,
    ResolveRulesRequest,
    ResolveRulesResponse,
    ValidateActionRequest,
    ValidateActionResponse,
)

app = FastAPI(
    title="AKRP — Agentic Knowledge Reasoning Platform API",
    version="1.0.0",
    description=(
        "Multi-tenant neuro-symbolic governance API enforcing OWL 2 semantics, "
        "SHACL closed-world guardrails (SH-01 to SH-12), named-graph isolation, "
        "and deterministic DMN 1.3 escalation."
    ),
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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "agentic-knowledge-reasoning-platform"}


@app.post("/v1/resolve-applicable-rules", response_model=ResolveRulesResponse)
def resolve_applicable_rules(
    req: ResolveRulesRequest,
    client: AKRPGraphClient = Depends(get_client),
) -> ResolveRulesResponse:
    try:
        return client.resolve_applicable_rules(
            tenant_id=req.tenant_id,
            jurisdiction=req.jurisdiction,
            workflow=req.workflow,
            as_of_date=req.as_of_date,
        )
    except TenantAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.post("/v1/validate-before-action", response_model=ValidateActionResponse)
def validate_before_action(
    req: ValidateActionRequest,
    client: AKRPGraphClient = Depends(get_client),
) -> ValidateActionResponse:
    return client.validate_before_action(
        tenant_id=req.tenant_id,
        action_payload=req.action_payload,
    )


@app.post("/v1/explain-decision-trace", response_model=ExplainTraceResponse)
def explain_decision_trace(
    req: ExplainTraceRequest,
    client: AKRPGraphClient = Depends(get_client),
) -> ExplainTraceResponse:
    return client.explain_decision_trace(
        claim_uri=req.claim_uri,
        tenant_id=req.tenant_id,
    )


@app.post("/v1/check-answerability", response_model=CheckAnswerabilityResponse)
def check_answerability(
    req: CheckAnswerabilityRequest,
    client: AKRPGraphClient = Depends(get_client),
) -> CheckAnswerabilityResponse:
    try:
        return client.check_answerability(
            tenant_id=req.tenant_id,
            query_concepts=req.query_concepts,
            as_of_date=req.as_of_date,
        )
    except TenantAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc