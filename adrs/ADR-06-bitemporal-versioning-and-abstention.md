# ADR-06: Bi-Temporal Versioning, Retired Graph Isolation, and Principled Abstention

- **Status:** Accepted
- **Date:** 2026-12-26
- **Context Owners:** AKRP Architecture

## Context

Regulated enterprise policies change over time. Answering an October 2026 compliance question using a retired 2022–2024 US rule (`POL-US-001`) or a draft 2027 UK rule (`POL-UK-001`) produces plausible-sounding yet legally wrong advice. Likewise, when an LLM receives ambiguous or sparse context, default generation favors fluency over admitting uncertainty.

## Decision

1. **Bi-Temporal Metadata (`SH-06`):** Every governed policy, metric, and procedure records both **valid time** (`akrp:validFrom`, optional `akrp:validTo`) and **system/transaction time** (`akrp:recordedAt`, plus mandatory `akrp:retiredAt` and `akrp:validTo` when `Status_Retired`), alongside `akrp:reviewDueDate` for 30-day governance alerts (`CQ-22`).
2. **Physical Retired Isolation + `SH-03`:** Superseded definitions (`POL-US-001`, `Metric_MRR_v1`) reside exclusively in `urn:akrp:graph:retired:v1.0`. Live `resolve_applicable_rules()` queries never include the retired graph, while `SH-03` blocks any action or claim attempting to cite a `Status_Retired` or `Status_Draft` item.
3. **Principled Abstention & Escalation (`SH-05` + DMN P3/P4):**
   - Zero active evidence (`evidenceCount == 0`) or retired/draft grounding forces `INSUFFICIENT_EVIDENCE` (abstain before calling an LLM).
   - Confidence strictly below `0.85` without `akrp:requiresHumanReview = true` fails `SH-05` and escalates to `HUMAN_REVIEW_REQUIRED`.
   - Exact boundary `0.85` passes when all other constraints hold.

## Consequences

- **Positive:**
  - Supports point-in-time historical audits (`CQ-24`) without risking stale-rule leakage into live decisions (`CQ-23 = 0` rows).
  - Pre-flight `check_answerability()` allows orchestrators to short-circuit LLM generation on out-of-catalog KPIs (`ABS-06`, `ABS-07`) or formula conflicts (`CNF-12`–`CNF-15`).
  - Achieves `100.0%` abstention precision across the 60-scenario deterministic benchmark (vs. `16.7%` for the schema-only baseline).
- **Trade-Offs:**
  - The `0.85` confidence gate trusts upstream confidence calibration (`FM-09` in `eval/failure_taxonomy.md`); uncalibrated LLM self-reported probabilities can bypass `SH-05`.
  - Empty rule sets safely return `INSUFFICIENT_EVIDENCE` rather than distinguishing *"no law exists"* from *"law not yet ingested"* (`FM-11`).
  - Concurrent online updates require staging graphs and atomic pointer swaps after passing `GATE-01..GATE-08` (`FM-14`).

## Verification & Evidence

- `queries/02_applicability_precedence/cq_10_uk_draft_excluded_before_effective_date.rq` (excludes `POL-UK-001`).
- `queries/05_lifecycle_metrics/cq_22..cq_24` (30-day review alerts, `0` retired references, retired inventory).
- `tests/shacl-invalid/inv_03_sh03_retired_rule_execution.ttl`, `inv_05_sh05_low_confidence_no_review.ttl`, and `inv_06_sh06_bitemporal_violation.ttl`.