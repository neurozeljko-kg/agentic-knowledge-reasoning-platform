# ADR-04: OWL 2 DL Punning for Class-Level Governance Metadata

- **Status:** Accepted
- **Date:** 2026-12-26
- **Context Owners:** AKRP Architecture

## Context

In enterprise governance, metadata such as **Data Steward**, **review cycle (days)**, and **high-risk domain flag** belong to entire *categories* of knowledge (e.g., all `RefundApprovalRule` items are governed by `Finance Data Steward` on a 60-day cycle and marked high-risk; `ChurnRateMetric` uses a 180-day cycle and is lower risk).

Two naive alternatives fall short:
- Repeating stewardship metadata on every individual policy/metric instance causes drift and hides domain-wide defaults.
- Modeling domains strictly as OWL 2 Full metaclasses breaks OWL 2 DL decidability, blocking HermiT verification.

## Decision

AKRP applies **OWL 2 DL punning** in `ontology/metamodel_punning.ttl`. Domain classes such as `akrp:RevenueMetric`, `akrp:ChurnRateMetric`, `akrp:RefundApprovalRule`, and `akrp:PackagingLabellingRule` are typed simultaneously as:

1. `owl:Class` — classifying runtime instances (`Metric_MRR`, `Policy_POL_EU_002`).
2. `owl:NamedIndividual` of `akrp:GovernedConceptClass` — carrying object/data properties (`akrp:hasDataSteward`, `akrp:reviewCycleDays`, `akrp:isHighRiskDomain`).

Because `pyshacl` runs with `inference="rdfs"`, shapes **`SH-06`** and **`SH-09`** deliberately target concrete rule/metric subclasses (`MandatoryConstraint`, `AdvisoryGuideline`, `TenantConvention`, `MetricDefinition`, `Procedure`) instead of the abstract superclass `KnowledgeItem`. This avoids accidentally validating punned class IRIs as if they were operational policy instances.

## Consequences

- **Positive:**
  - Preserves full OWL 2 DL decidability under HermiT while enabling rich SPARQL governance dashboards (`CQ-25`) that join instance items with class-level stewardship rules in one query.
  - Catches metamodeling errors cleanly: `tests/owl-negative/neg_06_punning_unsatisfiable_class.ttl` demonstrates HermiT deriving `owl:Nothing EquivalentTo akrp:RevenueMetric` when conflicting subclass axioms are asserted against a punned class.
- **Trade-Offs:**
  - Punning requires careful reasoning awareness: OWL 2 treats the class interpretation and individual interpretation of the same IRI independently during inference, which can surprise maintainers unfamiliar with Description Logics.
  - SHACL target selectors must avoid abstract superclasses that encompass punned metamodel IRIs.

## Verification & Evidence

- `ontology/metamodel_punning.ttl` verified for OWL 2 DL coherence in HermiT.
- `tests/owl-negative/neg_06_punning_unsatisfiable_class.ttl` (Protégé HermiT screenshot in `docs/images/01_protege_neg06_hermit_explanation.jpg`).
- `queries/05_lifecycle_metrics/cq_25_punning_stewardship_dashboard.rq` (`11` active items resolved with class-level steward, review cycle, and risk flag).