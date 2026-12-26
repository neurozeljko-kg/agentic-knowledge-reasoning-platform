# ADR-01: Separation of OWL 2 DL Reasoning and SHACL Closed-World Guardrails

- **Status:** Accepted
- **Date:** 2026-12-26
- **Context Owners:** AKRP Architecture

## Context

Enterprise AI agent governance requires two fundamentally different forms of logical enforcement:

1. **Open-World Conceptual Reasoning (T-Box Coherence):** Verifying class disjointness (`VerifiedEnterpriseFact` vs. `UnverifiedAgentClaim`), property characteristics (`owl:IrreflexiveProperty` on `approvedBy`, `owl:AsymmetricProperty` on `overridesRule`), transitive authority delegation (`owl:propertyChainAxiom`), and OWL 2 punning satisfiability.
2. **Closed-World Operational Validation (Data & Action Integrity):** Rejecting missing citations, missing `prov:wasDerivedFrom` links, refunds exceeding `10,000 EUR` without an `ApprovalEvent`, inverted temporal ranges, unit mismatches, or low-confidence claims (`< 0.85`) missing human-review flags.

Under the **Open World Assumption (OWA)** of OWL 2, omitting an `ApprovalEvent` is *not* an inconsistency — a reasoner simply assumes the approval may exist somewhere outside the current graph. Treating OWL axioms as runtime form validators therefore fails silently on missing data. Conversely, encoding deep class-level unsatisfiability proofs in SHACL creates brittle, non-standard constraint graphs.

## Decision

AKRP splits logical enforcement into two complementary layers:

1. **Design-Time / CI-Time OWL 2 DL Verification (`ROBOT + HermiT`):** Enforced over `ontology/core.ttl`, `ontology/alignment.ttl`, and `ontology/metamodel_punning.ttl`, paired with 6 negative OWL ontologies in `tests/owl-negative/` (`neg_01`–`neg_06`) that must all fail reasoning.
2. **Runtime & Release-Time Closed-World Validation (`pyshacl`):** Enforced via 12 shapes in `rules/shapes.shacl.ttl` (`SH-01`–`SH-12`) with `inference="rdfs"`, `advanced=True`, and `sh:severity sh:Violation`. Shapes execute both at release time (`scripts/build_enterprise_store.py`, Readiness Gate `GATE-03`) and synchronously inside `validate_before_action()` before an AI agent executes a sensitive action.

## Consequences

- **Positive:**
  - Missing provenance, missing citations, and unapproved high-value actions are rejected deterministically with exact rule IDs (`[SH-01]`–`[SH-12]`) and `sh:Violation` severity.
  - Synchronous REST/MCP validation avoids the latency and nondeterministic timeout spikes of running full HermiT tableau reasoning per request.
  - Every axiom is validated by the W3C standard best suited to its logical assumption (OWA vs. CWA).
- **Trade-Offs:**
  - Complex OWL 2 DL axioms (e.g., `owl:propertyChainAxiom`, `owl:AsymmetricProperty`) are enforced in CI/build pipelines rather than dynamically inside every `pyshacl(..., inference="rdfs")` call (`FM-10` in `eval/failure_taxonomy.md`).
  - Dual maintenance requires keeping `ontology/core.ttl`, `ontology/alignment.ttl`, and `rules/shapes.shacl.ttl` semantically aligned.

## Verification & Evidence

- `tests/owl-negative/neg_01..neg_06` — verified with HermiT in Protégé and automated in `.github/workflows/ci.yml` Stage 2.
- `tests/shacl-valid/` (`5/5` pass) and `tests/shacl-invalid/` (`12/12` pass, isolated hits with `sh:Violation`) — recorded in `reports/shacl_validation_report.md`.