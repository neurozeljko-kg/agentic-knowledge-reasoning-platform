# ADR-02: Named-Graph Partitioning for Multi-Tenant Isolation

- **Status:** Accepted
- **Date:** 2026-12-26
- **Context Owners:** AKRP Architecture

## Context

In a multi-tenant enterprise reasoning platform serving independent legal entities (e.g., **Alpha Industrial GmbH** and **Beta Capital Partners**), a single flat triple store creates severe data-leakage risk:

- Confidential tenant policies (such as Beta's M&A escrow rules or commercial rebate caps) can bleed into another tenant's retrieval context through shared `rdfs:subClassOf` hierarchies, `skos:broader*` paths, or unconstrained SPARQL patterns.
- Historical/retired policies (`POL-US-001`, `Metric_MRR_v1`) pollute live rule lookups unless separated from active graphs.
- Filter-only multi-tenancy (`FILTER (?tenant = ...)`) fails silently whenever a single query author forgets the predicate.

## Decision

AKRP partitions the knowledge store physically in **N-Quads** (`data/graphs/enterprise_store.nq`) across four immutable, versioned named graphs with `default_union=False`:

| Named Graph URI | Purpose |
| :--- | :--- |
| `urn:akrp:graph:global:v2.0` | Shared OWL 2 T-Box, SKOS schemes, active global mandates, canonical KPIs, and shared units/roles |
| `urn:akrp:graph:tenant:alpha:v1.2` | Alpha conventions, KPI overrides, actions, approvals, assertions, and conflict records |
| `urn:akrp:graph:tenant:beta:v1.0` | Confidential Beta policies, KPIs, citations, actions, and claims (seeded with canary tokens) |
| `urn:akrp:graph:retired:v1.0` | Superseded policies and metrics retained for audit only; excluded from live reasoning |

Every SPARQL call in `service/graph_client.py` explicitly constructs a `VALUES ?g { <global> <caller_tenant> }` scope via `get_allowed_graphs(tenant_id)`. Unknown tenants raise `TenantAccessError` (`HTTP 403` / DMN `BLOCK_SECURITY_VIOLATION`). Additionally, `validate_before_action()` and `explain_decision_trace()` call `_is_foreign_entity()` before evaluating SHACL or traversing provenance. When validating an action, `_build_validation_graph()` attaches *only* `akrp:hasLifecycleStatus` triples from `retired:v1.0` so `SH-03` blocks retired-rule execution without exposing retired rule content.

## Consequences

- **Positive:**
  - Enforces structural isolation at the RDF quad level; even an omitted tenant predicate in a tenant-scoped query cannot read a foreign named graph.
  - Supports deterministic canary testing (`CQ-02`, `CQ-03`, `GATE-04`, and `tests/test_tenant_isolation.py`), demonstrating `0.0%` leakage across 10 cross-tenant attack scenarios.
  - Simplifies versioned snapshot releases and rollback per tenant (`v1.2`, `v1.0`).
- **Trade-Offs:**
  - Callers must still bind `tenant_id` from verified JWT/mTLS credentials at an API gateway in production (`FM-13` in `eval/failure_taxonomy.md`); graph scoping alone does not replace authentication.
  - Cross-graph SPARQL queries require explicit `VALUES ?g { ... } GRAPH ?g { ... }` blocks, slightly increasing query verbosity.
  - Release-time `SH-04`/`SH-10` validation merges graphs temporarily inside the Readiness Gate (`service/readiness_audit.py`), requiring careful scoping when tenant-specific rules share global classes.

## Verification & Evidence

- `queries/01_tenant_isolation/cq_02_alpha_zero_beta_canary_leak.rq` (`0` rows).
- `queries/01_tenant_isolation/cq_03_cross_tenant_reference_audit.rq` (`0` rows).
- `tests/test_tenant_isolation.py` (`8/8` passing) and `reports/eval_benchmark_report.md` (`0.0%` leakage across 10 attacks vs. `100.0%` on naive baseline).