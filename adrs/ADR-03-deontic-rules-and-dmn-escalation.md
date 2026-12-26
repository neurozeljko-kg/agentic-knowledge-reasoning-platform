# ADR-03: Deontic Rule Stratification and Externalized DMN 1.3 Escalation Logic

- **Status:** Accepted
- **Date:** 2026-12-26
- **Context Owners:** AKRP Architecture

## Context

Enterprise rules do not carry equal legal force: statutory mandates (e.g., EU packaging language law), internal corporate guidelines (e.g., DACH bilingual invoice guidance), and tenant conventions (e.g., Alpha's printing preference) behave differently when they collide. Hardcoding `if/elif` resolution trees inside Python API handlers hides business policy from compliance reviewers and conflates two distinct scenarios:

1. **Documented Conflict State:** Recording that `POL-ALPHA-001` contradicts `POL-EU-001` (`akrp:conflictsWith` + `akrp:ConflictRecord`) so queries and audits surface the risk.
2. **Illegal Override Attempt:** Attempting to supersede a `MandatoryConstraint` (`akrp:overridesRule`) in the same or narrower jurisdiction, which must hard-fail validation.

## Decision

1. **Disjoint Deontic Class Hierarchy (`ontology/core.ttl`):** `akrp:MandatoryConstraint`, `akrp:AdvisoryGuideline`, and `akrp:TenantConvention` are declared mutually disjoint.
   - `conflictsWith` records an active tension inside the knowledge graph (`Conflict_EU_vs_ALPHA_001`) while keeping the store valid for auditing.
   - `overridesRule` targeting a `MandatoryConstraint` in the same or broader jurisdiction triggers SHACL **`SH-04` (`CONFLICT_DEONTIC_OVERRIDE`)**, blocking both runtime actions and release gates.
   - `overridesRule` targeting an `AdvisoryGuideline` (`POL-ALPHA-002` over `POL-DACH-001`) is syntactically allowed by `SH-04` and escalated to `HUMAN_REVIEW_REQUIRED`.
2. **Externalized DMN 1.3 Decision Table (`rules/escalation_policy.dmn`):** Final decision routing (`BLOCK_SECURITY_VIOLATION`, `CONFLICT_DETECTED`, `INSUFFICIENT_EVIDENCE`, `HUMAN_REVIEW_REQUIRED`, `ANSWER_GROUNDED`) is encoded as an OMG DMN 1.3 XML table using `hitPolicy="FIRST"` with 6 ordered priority rules. `service/dmn_engine.py` parses and evaluates this XML directly at runtime — with a `FALLBACK_FAIL_CLOSED` guard returning `HUMAN_REVIEW_REQUIRED` if an uncovered input combination arrives.

## Consequences

- **Positive:**
  - Legal, risk, and compliance teams can inspect and audit escalation priorities directly in standard DMN 1.3 XML without reading Python code.
  - Strictly distinguishes *mandatory conflict* (`CONFLICT_DETECTED`) from *advisory divergence* (`HUMAN_REVIEW_REQUIRED`), preventing both silent compliance breaches and excessive hard blocks.
  - Eliminates hidden fallback approvals via `FALLBACK_FAIL_CLOSED`.
- **Trade-Offs:**
  - Custom lightweight FEEL unary matching in `service/dmn_engine.py` covers booleans, quoted strings, and numeric comparisons (`<`, `<=`, `>`, `>=`, `=`); advanced FEEL expressions (lists, date arithmetic, contexts) would require adopting a full FEEL engine.
  - `SH-04` requires callers to distinguish `conflictsWith` (documented discrepancy) from `overridesRule` (attempted supersession).

## Verification & Evidence

- `scripts/check_phase1.py` verifies all 6 DMN priority rules plus `FALLBACK_FAIL_CLOSED`.
- `tests/shacl-valid/val_04_advisory_override_by_tenant.ttl` passes (`conforms=True`), while `tests/shacl-invalid/inv_04_sh04_deontic_override.ttl` fails with `[SH-04] CONFLICT_DEONTIC_OVERRIDE`.
- `queries/03_conflict_detection/cq_11..cq_15` and `tests/test_mcp_and_api.py` confirm mandatory vs. advisory routing end to end.