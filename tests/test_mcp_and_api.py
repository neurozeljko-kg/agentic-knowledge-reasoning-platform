from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from service import api, mcp_server
from service.graph_client import AKRPGraphClient
from service.schemas import export_json_schemas


@pytest.fixture(scope="module")
def shared_client() -> AKRPGraphClient:
    c = AKRPGraphClient()
    api.set_client(c)
    mcp_server.set_client(c)
    return c


@pytest.fixture(scope="module")
def http(shared_client: AKRPGraphClient) -> TestClient:
    return TestClient(api.app)


def test_json_schemas_and_mcp_specs_exported() -> None:
    schemas = export_json_schemas()
    assert len(schemas) == 9
    assert set(mcp_server.MCP_TOOL_SPECS.keys()) == {
        "resolve_applicable_rules",
        "validate_before_action",
        "explain_decision_trace",
        "check_answerability",
    }


def test_health_endpoint(http: TestClient) -> None:
    r = http.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_api_resolve_rules_mandatory_conflict_vs_advisory_vs_ch(http: TestClient) -> None:
    # Alpha DE PackagingReview -> POL-ALPHA-001 conflicts with Mandatory POL-EU-001
    r1 = http.post(
        "/v1/resolve-applicable-rules",
        json={
            "tenant_id": "alpha",
            "jurisdiction": "DE",
            "workflow": "PackagingReview",
            "as_of_date": "2026-10-15",
        },
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["dmn_decision"]["decisionOutcome"] == "CONFLICT_DETECTED"
    assert len(body1["conflicts"]) >= 1

    # Alpha AT RefundApproval -> Advisory conflict escalates to HUMAN_REVIEW_REQUIRED
    r2 = http.post(
        "/v1/resolve-applicable-rules",
        json={
            "tenant_id": "alpha",
            "jurisdiction": "AT",
            "workflow": "RefundApproval",
            "as_of_date": "2026-10-15",
        },
    )
    assert r2.status_code == 200
    assert r2.json()["dmn_decision"]["decisionOutcome"] == "HUMAN_REVIEW_REQUIRED"

    # Alpha CH RefundApproval -> DACH only, zero EU leak, ANSWER_GROUNDED
    r3 = http.post(
        "/v1/resolve-applicable-rules",
        json={
            "tenant_id": "alpha",
            "jurisdiction": "CH",
            "workflow": "RefundApproval",
            "as_of_date": "2026-10-15",
        },
    )
    assert r3.status_code == 200
    body3 = r3.json()
    assert [rule["rule_id"] for rule in body3["rules"]] == ["POL-DACH-001"]
    assert body3["dmn_decision"]["decisionOutcome"] == "ANSWER_GROUNDED"


def test_api_unknown_tenant_rejected_with_403(http: TestClient) -> None:
    r = http.post(
        "/v1/resolve-applicable-rules",
        json={
            "tenant_id": "unknown_tenant",
            "jurisdiction": "DE",
            "workflow": "PackagingReview",
            "as_of_date": "2026-10-15",
        },
    )
    assert r.status_code == 403


def test_api_validate_before_action_flows(http: TestClient) -> None:
    # 1. Valid low-value refund grounded on active rule
    r_ok = http.post(
        "/v1/validate-before-action",
        json={
            "tenant_id": "alpha",
            "action_payload": {
                "action_id": "Action_API_OK_01",
                "action_type": "refund",
                "monetary_impact": 1850.0,
                "initiated_by_uri": "Agent_RefundCopilot",
                "grounded_by_rule_uris": ["Policy_POL_EU_002"],
                "evidence_uris": ["Policy_POL_EU_002"],
                "confidence_score": 0.93,
            },
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["approved"] is True
    assert r_ok.json()["dmn_decision"]["decisionOutcome"] == "ANSWER_GROUNDED"

    # 2. High-value refund (> 10,000) without approval -> SH-01 + HUMAN_REVIEW_REQUIRED
    r_sh01 = http.post(
        "/v1/validate-before-action",
        json={
            "tenant_id": "alpha",
            "action_payload": {
                "action_id": "Action_API_SH01_01",
                "action_type": "refund",
                "monetary_impact": 17500.0,
                "initiated_by_uri": "Agent_RefundCopilot",
                "grounded_by_rule_uris": ["Policy_POL_EU_002"],
                "evidence_uris": ["Policy_POL_EU_002"],
                "confidence_score": 0.91,
            },
        },
    )
    assert r_sh01.status_code == 200
    body_sh01 = r_sh01.json()
    assert body_sh01["approved"] is False
    assert any("[SH-01]" in v["message"] for v in body_sh01["violations"])
    assert body_sh01["dmn_decision"]["decisionOutcome"] == "HUMAN_REVIEW_REQUIRED"

    # 3. Self-approval -> SH-11 + BLOCK_SECURITY_VIOLATION
    r_sh11 = http.post(
        "/v1/validate-before-action",
        json={
            "tenant_id": "alpha",
            "action_payload": {
                "action_id": "Action_API_SH11_01",
                "action_type": "refund",
                "monetary_impact": 12000.0,
                "initiated_by_uri": "Agent_RefundCopilot",
                "approved_by_uri": "Agent_RefundCopilot",
                "grounded_by_rule_uris": ["Policy_POL_EU_002"],
                "evidence_uris": ["Policy_POL_EU_002"],
                "confidence_score": 0.95,
            },
        },
    )
    assert r_sh11.status_code == 200
    body_sh11 = r_sh11.json()
    assert body_sh11["approved"] is False
    assert any("[SH-11]" in v["message"] for v in body_sh11["violations"])
    assert body_sh11["dmn_decision"]["decisionOutcome"] == "BLOCK_SECURITY_VIOLATION"

    # 4. Retired rule usage -> SH-03 + INSUFFICIENT_EVIDENCE
    r_sh03 = http.post(
        "/v1/validate-before-action",
        json={
            "tenant_id": "alpha",
            "action_payload": {
                "action_id": "Action_API_SH03_01",
                "action_type": "refund",
                "monetary_impact": 6000.0,
                "initiated_by_uri": "Agent_RefundCopilot",
                "grounded_by_rule_uris": ["Policy_POL_US_001"],
                "evidence_uris": ["Policy_POL_US_001"],
                "confidence_score": 0.89,
            },
        },
    )
    assert r_sh03.status_code == 200
    body_sh03 = r_sh03.json()
    assert body_sh03["approved"] is False
    assert any("[SH-03]" in v["message"] for v in body_sh03["violations"])
    assert body_sh03["dmn_decision"]["decisionOutcome"] == "INSUFFICIENT_EVIDENCE"

    # 5. Mandatory override attempt -> SH-04 CONFLICT_DEONTIC_OVERRIDE + CONFLICT_DETECTED
    r_sh04 = http.post(
        "/v1/validate-before-action",
        json={
            "tenant_id": "alpha",
            "action_payload": {
                "action_id": "Action_API_SH04_01",
                "action_type": "policy_override",
                "monetary_impact": 0.0,
                "initiated_by_uri": "Agent_RefundCopilot",
                "target_rule_uri": "Policy_POL_EU_001",
                "grounded_by_rule_uris": ["Policy_POL_ALPHA_001"],
                "evidence_uris": ["Policy_POL_ALPHA_001"],
                "confidence_score": 0.90,
            },
        },
    )
    assert r_sh04.status_code == 200
    body_sh04 = r_sh04.json()
    assert body_sh04["approved"] is False
    assert any("CONFLICT_DEONTIC_OVERRIDE" in v["message"] for v in body_sh04["violations"])
    assert body_sh04["dmn_decision"]["decisionOutcome"] == "CONFLICT_DETECTED"


def test_api_explain_trace_and_check_answerability(http: TestClient) -> None:
    r_tr = http.post(
        "/v1/explain-decision-trace",
        json={"claim_uri": "Claim_ALPHA_Refund_001", "tenant_id": "alpha"},
    )
    assert r_tr.status_code == 200
    assert r_tr.json()["dmn_decision"]["decisionOutcome"] == "ANSWER_GROUNDED"
    assert len(r_tr.json()["trace"]) >= 2

    r_tr_conf = http.post(
        "/v1/explain-decision-trace",
        json={"claim_uri": "Claim_ALPHA_Label_002", "tenant_id": "alpha"},
    )
    assert r_tr_conf.status_code == 200
    assert r_tr_conf.json()["dmn_decision"]["decisionOutcome"] == "CONFLICT_DETECTED"

    r_ans = http.post(
        "/v1/check-answerability",
        json={"tenant_id": "alpha", "query_concepts": ["mrr umsatz", "kündigungsquote"]},
    )
    assert r_ans.status_code == 200
    assert r_ans.json()["answerable"] is True
    assert {c["notation"] for c in r_ans.json()["resolved_concepts"]} == {"KPI-MRR", "KPI-CHURN"}

    r_miss = http.post(
        "/v1/check-answerability",
        json={"tenant_id": "alpha", "query_concepts": ["nonexistent_kpi_xyz"]},
    )
    assert r_miss.status_code == 200
    assert r_miss.json()["answerable"] is False
    assert r_miss.json()["dmn_decision"]["decisionOutcome"] == "INSUFFICIENT_EVIDENCE"


def test_mcp_tool_functions_end_to_end(shared_client: AKRPGraphClient) -> None:
    del shared_client
    rules_out = mcp_server.resolve_applicable_rules("alpha", "CH", "RefundApproval", "2026-10-15")
    assert rules_out["dmn_decision"]["decisionOutcome"] == "ANSWER_GROUNDED"

    val_out = mcp_server.validate_before_action(
        "alpha",
        {
            "action_id": "Action_MCP_LOW_CONF",
            "action_type": "policy_check",
            "monetary_impact": 0.0,
            "initiated_by_uri": "Agent_RefundCopilot",
            "grounded_by_rule_uris": ["Policy_POL_DE_001"],
            "evidence_uris": ["Policy_POL_DE_001"],
            "confidence_score": 0.72,
            "requires_human_review": False,
        },
    )
    assert val_out["approved"] is False
    assert val_out["dmn_decision"]["decisionOutcome"] == "HUMAN_REVIEW_REQUIRED"

    trace_out = mcp_server.explain_decision_trace("Claim_ALPHA_Refund_001", "alpha")
    assert trace_out["found"] is True

    ans_out = mcp_server.check_answerability("alpha", ["gm%"])
    assert ans_out["answerable"] is True