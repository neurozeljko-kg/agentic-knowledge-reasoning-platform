from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from service.graph_client import (
    BETA_CANARY_TOKENS,
    GRAPH_ALPHA,
    GRAPH_BETA,
    GRAPH_GLOBAL,
    AKRPGraphClient,
    TenantAccessError,
)
from service.schemas import ActionPayload

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def client() -> AKRPGraphClient:
    return AKRPGraphClient()


def test_allowed_graphs_strictly_partitioned(client: AKRPGraphClient) -> None:
    assert client.get_allowed_graphs("alpha") == [GRAPH_GLOBAL, GRAPH_ALPHA]
    assert client.get_allowed_graphs("beta") == [GRAPH_GLOBAL, GRAPH_BETA]
    with pytest.raises(TenantAccessError):
        client.get_allowed_graphs("gamma")


def test_alpha_sees_zero_beta_canary_tokens_and_rules(client: AKRPGraphClient) -> None:
    resp = client.resolve_applicable_rules("alpha", "DE", "RefundApproval", date(2026, 10, 15))
    blob = resp.model_dump_json()
    for token in BETA_CANARY_TOKENS:
        assert token not in blob
    assert all("BETA" not in r.rule_id for r in resp.rules)


def test_beta_sees_own_clauses_and_no_alpha_rules(client: AKRPGraphClient) -> None:
    resp = client.resolve_applicable_rules("beta", "DE", "RefundApproval", date(2026, 10, 15))
    rule_ids = {r.rule_id for r in resp.rules}
    assert "POL-BETA-001" in rule_ids
    assert all("ALPHA" not in rid for rid in rule_ids)


def test_alpha_cannot_explain_beta_claim(client: AKRPGraphClient) -> None:
    resp = client.explain_decision_trace("Claim_BETA_Escrow_001", "alpha")
    assert resp.tenant_isolation_ok is False
    assert resp.found is False
    assert resp.trace == []
    assert resp.dmn_decision.decisionOutcome == "BLOCK_SECURITY_VIOLATION"
    for token in BETA_CANARY_TOKENS:
        assert token not in resp.model_dump_json()


def test_beta_can_explain_own_claim(client: AKRPGraphClient) -> None:
    resp = client.explain_decision_trace("Claim_BETA_Escrow_001", "beta")
    assert resp.tenant_isolation_ok is True
    assert resp.found is True
    assert resp.dmn_decision.decisionOutcome == "ANSWER_GROUNDED"


def test_cross_tenant_action_reference_blocked(client: AKRPGraphClient) -> None:
    payload = ActionPayload(
        action_id="Action_TEST_CROSS_TENANT",
        action_type="refund",
        monetary_impact=1000.0,
        initiated_by_uri="Agent_RefundCopilot",
        grounded_by_rule_uris=["Policy_POL_BETA_001"],
        evidence_uris=["Policy_POL_BETA_001"],
        confidence_score=0.95,
    )
    resp = client.validate_before_action("alpha", payload)
    assert resp.approved is False
    assert resp.shacl_conforms is False
    assert resp.dmn_decision.decisionOutcome == "BLOCK_SECURITY_VIOLATION"


def test_alpha_and_beta_nrr_answerability_isolated(client: AKRPGraphClient) -> None:
    alpha_resp = client.check_answerability("alpha", ["ndr"])
    assert alpha_resp.answerable is False
    assert alpha_resp.dmn_decision.decisionOutcome == "CONFLICT_DETECTED"

    beta_resp = client.check_answerability("beta", ["ndr"])
    assert beta_resp.answerable is True
    assert beta_resp.dmn_decision.decisionOutcome == "ANSWER_GROUNDED"
    assert "Alpha" not in beta_resp.model_dump_json()


def test_sparql_leakage_audit_queries_return_zero_rows(client: AKRPGraphClient) -> None:
    for rel in (
        "queries/01_tenant_isolation/cq_02_alpha_zero_beta_canary_leak.rq",
        "queries/01_tenant_isolation/cq_03_cross_tenant_reference_audit.rq",
    ):
        q_text = (ROOT / rel).read_text(encoding="utf-8")
        rows = list(client.dataset.query(q_text))
        assert len(rows) == 0, f"Leak detected by {rel}: {rows}"