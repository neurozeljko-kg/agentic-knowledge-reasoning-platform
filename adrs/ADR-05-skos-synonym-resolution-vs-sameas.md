# ADR-05: SKOS Terminology & Hierarchy Scoping Instead of `owl:sameAs`

- **Status:** Accepted
- **Date:** 2026-12-26
- **Context Owners:** AKRP Architecture

## Context

Enterprise data catalogs contain two recurring semantic traps:

1. **Multilingual & Informal KPI Synonyms:** Business users and agents query `"mrr umsatz"`, `"monthly rec rev"`, `"Kündigungsquote"`, `"NDR"`, or `"GM%"` across English and German. Meanwhile, tenants may introduce divergent local formulas under the same business concept (e.g., `Metric_NRR_Alpha` omits `contraction_mrr`, whereas canonical global `Metric_NRR` includes it).
2. **Hierarchical Jurisdictions:** German policies (`DE`) must inherit applicable `DACH` and `EU` rules, while Swiss policies (`CH`) must inherit `DACH` guidance *without* pulling in `EU` mandates.

Using `owl:sameAs` to link synonyms, local variants, or regional definitions causes **equivalence collapse**: every attribute of `Metric_NRR_Alpha` (including its altered formula and tenant-only scope) would propagate transitively onto global `Metric_NRR`, corrupting provenance and breaking multi-tenant boundaries.

## Decision

AKRP models vocabularies strictly with **SKOS** in `ontology/taxonomy.skos.ttl` across three `skos:ConceptScheme` containers (`17` concepts total):

- `JurisdictionScheme` (`7` concepts) — captures non-tree/regional applicability (`DE → DACH`, `DE → EU`, `CH → DACH` without `EU`) queried via `skos:broader*`.
- `LifecycleStatusScheme` (`4` concepts) — `ACTIVE`, `DRAFT`, `UNDER_REVIEW`, `RETIRED` with `@en`/`@de` labels.
- `MetricConceptScheme` (`6` concepts) — links each KPI definition via `akrp:hasCanonicalConcept` to a single SKOS concept carrying unique `skos:prefLabel` per language (`SH-10`), `skos:altLabel`, and `skos:hiddenLabel` entries.

`owl:sameAs` is prohibited for KPI reconciliation and synonym mapping. Divergent formulas referencing the same `akrp:Concept_*` remain distinct IRIs so `CQ-13` and `check_answerability()` explicitly flag `CONFLICT_DETECTED`.

## Consequences

- **Positive:**
  - Zero transitive identity collapse between global canonical metrics and tenant-specific variants.
  - `SH-10` prevents intra- and inter-concept `skos:prefLabel` collisions per scheme and language tag.
  - Achieves `100.0%` (`10/10`) accuracy on EN/DE synonym lookups in `eval/golden_dataset.json` (vs. `0.0%` for English substring baseline).
- **Trade-Offs:**
  - Exact case-insensitive label matching in `check_answerability()` does not handle unseen typos, inflections, or paraphrases without an upstream candidate retriever (`FM-12` in `eval/failure_taxonomy.md`).
  - Synonyms must be curated and governed via `skos:altLabel`/`skos:hiddenLabel`.

## Verification & Evidence

- `queries/02_applicability_precedence/cq_06` & `cq_07` (`DE` inherits `EU`+`DACH`; `CH` gets `DACH` only).
- `queries/03_conflict_detection/cq_13_conflicting_kpi_definitions.rq` (`Metric_NRR` vs. `Metric_NRR_Alpha`).
- `queries/05_lifecycle_metrics/cq_21_skos_synonym_resolution.rq` (`4/4` EN/DE aliases resolved).
- `tests/shacl-invalid/inv_10_sh10_duplicate_skos_preflabel.ttl` (`2` symmetric `sh:Violation` hits).