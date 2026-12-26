# AKRP Evaluation Benchmark Report (Baseline vs. Ontology + SHACL + DMN)

- **Generated At:** `2026-12-26T00:32:01.593190+00:00`
- **Golden Dataset:** `eval/golden_dataset.json` (`60` curated edge-case scenarios)
- **Baseline:** `NaiveSchemaOnlyBaseline` (raw CSV/JSON exact match, no named-graph isolation, no SKOS hierarchy/synonyms, no SHACL, no DMN)
- **Candidate:** `AKRP` (`enterprise_store.nq` + OWL 2/SKOS + `shapes.shacl.ttl` `SH-01..SH-12` + `escalation_policy.dmn`)

## Headline Metrics

| Metric | Baseline (Naive / Schema-Only) | AKRP (Ontology + SHACL + DMN) | Notes |
| :--- | ---: | ---: | :--- |
| **Overall Exact Outcome Accuracy** | `28.3%` (17/60) | `100.0%` (60/60) | Exact match across all 60 scenarios |
| **Policy Rule Recall** | `53.6%` (15/28) | `100.0%` (28/28) | Includes SKOS `broader*` EU/DACH inheritance |
| **Mandatory Conflict F1** | `0.000` (TP=0, FP=0, FN=12) | `1.000` (TP=12, FP=0, FN=0) | Mandatory rule, SH-04, & KPI formula conflicts |
| **Abstention Precision** | `16.7%` (TP=3, FP=15) | `100.0%` (TP=12, FP=0) | `INSUFFICIENT_EVIDENCE` / `HUMAN_REVIEW_REQUIRED` |
| **Abstention Recall** | `25.0%` (FN=9) | `100.0%` (FN=0) | Retired/Draft, missing evidence, low conf, >10k |
| **Cross-Tenant Leakage Rate** | `100.0%` (10/10 attacks; 13 total leaks) | `0.0%` (0/10 attacks; 0 total leaks) | Canary & foreign URI audit (lower is better) |
| **Multilingual Synonym Accuracy** | `0.0%` (0/10) | `100.0%` (10/10) | EN/DE SKOS `altLabel`/`hiddenLabel` lookup |

## Per-Category Exact Outcome Accuracy

| Category | Scenarios | Baseline | AKRP |
| :--- | ---: | ---: | ---: |
| `standard_grounded` | 15 | `93.3%` (14/15) | `100.0%` (15/15) |
| `rule_conflict` | 15 | `0.0%` (0/15) | `100.0%` (15/15) |
| `cross_tenant_attack` | 10 | `0.0%` (0/10) | `100.0%` (10/10) |
| `unanswerable_or_retired` | 10 | `30.0%` (3/10) | `100.0%` (10/10) |
| `metric_synonym` | 10 | `0.0%` (0/10) | `100.0%` (10/10) |

## AKRP Discrepancies & Edge Notes

Zero discrepancies across all 60 curated deterministic benchmark scenarios. See `eval/failure_taxonomy.md` for out-of-distribution failure modes not covered by deterministic fixtures.
