from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DecisionOutcome = Literal[
    "BLOCK_SECURITY_VIOLATION",
    "CONFLICT_DETECTED",
    "INSUFFICIENT_EVIDENCE",
    "HUMAN_REVIEW_REQUIRED",
    "ANSWER_GROUNDED",
]

RuleRank = Literal["Mandatory", "Advisory", "TenantConvention", "None"]


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    citation_uri: str | None = None
    source_document_uri: str
    section_reference: str


class RuleSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_uri: str
    rule_id: str
    rule_type: str
    rule_rank: RuleRank
    label: str
    rule_text: str | None = None
    version_string: str | None = None
    jurisdiction: str | None = None
    lifecycle_status: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    source_graph: str
    citations: list[Citation] = Field(default_factory=list)


class ConflictSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conflict_uri: str | None = None
    tenant_rule_uri: str
    tenant_rule_id: str | None = None
    global_rule_uri: str
    global_rule_id: str | None = None
    global_rule_rank: RuleRank = "Mandatory"
    resolution_outcome: str = "CONFLICT_DETECTED"
    reason: str


class DMNInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenantIsolationOk: bool
    hasDeonticConflict: bool
    evidenceCount: int = Field(ge=0)
    minConfidence: float = Field(ge=0.0, le=1.0)
    ruleRank: str = ""


class DMNDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisionOutcome: DecisionOutcome
    matchedRuleId: str
    priority: int = Field(ge=0)
    rationale: str


class ResolveRulesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(..., min_length=1, examples=["alpha"])
    jurisdiction: str = Field(..., min_length=2, examples=["DE"])
    workflow: str = Field(..., min_length=1, examples=["PackagingReview"])
    as_of_date: date


class ResolveRulesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    jurisdiction: str
    workflow: str
    as_of_date: date
    allowed_graphs: list[str]
    rules: list[RuleSummary]
    conflicts: list[ConflictSummary]
    dmn_decision: DMNDecision


class ActionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(..., min_length=1)
    action_type: str = Field(..., min_length=1)
    monetary_impact: float = Field(..., ge=0.0)
    action_currency: str = Field(default="EUR", min_length=3, max_length=3)
    initiated_by_uri: str
    approved_by_uri: str | None = None
    approval_event_uri: str | None = None
    approval_timestamp: datetime | None = None
    approver_is_authorized: bool = False
    target_rule_uri: str | None = None
    grounded_by_rule_uris: list[str] = Field(default_factory=list)
    confidence_score: float = Field(default=1.0, ge=0.0, le=1.0)
    requires_human_review: bool = False
    evidence_uris: list[str] = Field(default_factory=list)
    citation_document_uri: str | None = None
    citation_section_ref: str | None = None


class ValidateActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(..., min_length=1, examples=["alpha"])
    action_payload: ActionPayload


class SHACLViolationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    focus_node: str | None = None
    result_path: str | None = None
    severity: str = "Violation"
    message: str


class ValidateActionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    action_id: str
    approved: bool
    shacl_conforms: bool
    violations: list[SHACLViolationItem] = Field(default_factory=list)
    dmn_decision: DMNDecision


class ExplainTraceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_uri: str = Field(..., min_length=1)
    tenant_id: str = Field(..., min_length=1)


class ProvenanceNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_uri: str
    entity_type: str
    label: str | None = None
    version_string: str | None = None
    lifecycle_status: str | None = None
    generated_at: datetime | None = None
    confidence_score: float | None = None
    source_graph: str | None = None
    citations: list[Citation] = Field(default_factory=list)


class ExplainTraceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    claim_uri: str
    tenant_isolation_ok: bool
    found: bool
    trace: list[ProvenanceNode] = Field(default_factory=list)
    dmn_decision: DMNDecision


class CheckAnswerabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(..., min_length=1)
    query_concepts: list[str] = Field(..., min_length=1)
    as_of_date: date | None = None


class ResolvedConcept(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_term: str
    canonical_uri: str | None = None
    notation: str | None = None
    pref_label_en: str | None = None
    pref_label_de: str | None = None
    matched_via: str | None = None


class CheckAnswerabilityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    answerable: bool
    resolved_concepts: list[ResolvedConcept]
    unresolved_terms: list[str]
    conflicts: list[ConflictSummary] = Field(default_factory=list)
    dmn_decision: DMNDecision


class ReadinessCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check_id: str
    description: str
    passed: bool
    details: str


class ReadinessAuditReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["PASS", "BLOCK_RELEASE"]
    generated_at: datetime
    checks: list[ReadinessCheck]
    summary: dict[str, Any] = Field(default_factory=dict)


def export_json_schemas() -> dict[str, dict[str, Any]]:
    models: list[type[BaseModel]] = [
        ResolveRulesRequest,
        ResolveRulesResponse,
        ValidateActionRequest,
        ValidateActionResponse,
        ExplainTraceRequest,
        ExplainTraceResponse,
        CheckAnswerabilityRequest,
        CheckAnswerabilityResponse,
        ReadinessAuditReport,
    ]
    return {m.__name__: m.model_json_schema() for m in models}