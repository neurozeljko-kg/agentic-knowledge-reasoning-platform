<div align="center">

# Agentic Knowledge Reasoning Platform (AKRP)

**Deterministic, Multi-Tenant Neuro-Symbolic Governance for Enterprise AI Agents**

OWL 2 DL · OWL 2 Punning · SKOS (`@en`/`@de`) · SHACL / SHACL-SPARQL (`SH-01`–`SH-12`) · OMG DMN 1.3 · N-Quads · FastAPI · MCP

[![CI](https://github.com/neurozeljko-kg/agentic-knowledge-reasoning-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/neurozeljko-kg/agentic-knowledge-reasoning-platform/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B%20(verified%203.12.7)-3776AB?logo=python&logoColor=white)
![OWL 2 DL](https://img.shields.io/badge/OWL%202-DL%20%2B%20Punning-6F42C1)
![SHACL](https://img.shields.io/badge/SHACL-12%20Shapes%20%7C%2012%2F12%20isolated-0A7EA4)
![DMN 1.3](https://img.shields.io/badge/DMN-1.3%20(FIRST)-2EA44F)
![SPARQL 1.1](https://img.shields.io/badge/SPARQL%201.1-25%2F25%20CQs-2563EB)
![MCP](https://img.shields.io/badge/MCP-2.4.1%20(4%20Tools)-111827)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[Thesis](#engineering-thesis--non-goals) · [Invariants](#system-invariants) · [Architecture](#architecture) · [Visual Evidence](#visual-evidence) · [Ontology](#ontology--named-graph-architecture) · [Guardrails](#shacl-guardrails-sh-01sh-12) · [DMN 1.3](#dmn-13-escalation-policy) · [Queries](#competency-queries-cq-01cq-25) · [Benchmark](#evaluation--benchmark-60-scenarios) · [API & MCP](#runtime-surfaces-fastapi--mcp) · [Boundaries](#failure-taxonomy--production-boundaries) · [Quickstart](#quickstart--reproducibility)

</div>

---

## Engineering Thesis & Non-Goals

System prompts are probabilistic suggestions, not compliance boundaries. When enterprise AI agents operate across multiple legal entities and jurisdictions, prompt-only guardrails predictably fail under pressure:

1. **Cross-tenant bleed:** confidential clauses from Tenant B enter Tenant A's retrieval context via flat indexes or missing filter predicates.
2. **Deontic flattening:** local business preferences silently override binding statutory mandates because rules are stored as undifferentiated text chunks.
3. **Temporal staleness:** agents cite retired policies or unreleased drafts as active law.
4. **Unchecked side effects:** agents emit high-value financial actions without human approval, approve their own requests, or cite metrics whose local definition diverged from the canonical KPI.
5. **Unbounded fluency:** when evidence is absent or ambiguous, generative models answer anyway instead of abstaining.

**AKRP** extracts governance decisions out of model prompts and encodes them as an auditable control plane built on W3C and OMG open standards: **OWL 2 DL** (with punning), **SKOS**, **PROV-O**, **gist**, **Dublin Core Terms**, **N-Quads**, **SHACL / SHACL-SPARQL**, **SPARQL 1.1**, and **DMN 1.3**, exposed synchronously over **FastAPI** and **Model Context Protocol (MCP)**.

### Explicit Non-Goals (v1.0.0)

* **Not an LLM wrapper or RAG framework:** AKRP validates knowledge preconditions, policy applicability, and proposed actions *before* or *around* an LLM — it does not orchestrate prompts or embeddings.
* **Not an identity provider:** logical tenant isolation is enforced inside the quad store and SPARQL client, while production authentication/JWT-to-`tenant_id` binding belongs at the API gateway (`FM-13`).
* **Not a real-time distributed write engine:** `enterprise_store.nq` represents an immutable versioned release snapshot (`v2.0`, `v1.2`, `v1.0`); high-frequency online mutations require staging graphs and atomic swap semantics (`FM-14`).

---

## System Invariants

Every core guarantee in AKRP is tied to a specific enforcing layer, failure signal, and executable verification artifact:

| ID | Invariant | Enforcing Layer | Failure Signal | Executable Proof |
| :--- | :--- | :--- | :--- | :--- |
| `INV-01` | Zero cross-tenant reads or URI references between Alpha and Beta | N-Quads partitioning (`default_union=False`) + `VALUES ?g` scoping + `_is_foreign_entity()` | `BLOCK_SECURITY_VIOLATION` / `HTTP 403` | `cq_02`, `cq_03` (`0` rows), `test_tenant_isolation.py` (`8/8`), `GATE-04` |
| `INV-02` | `TenantConvention` cannot override a `MandatoryConstraint` in the same or broader jurisdiction | `SH-04` (`SHACL-SPARQL` + `skos:broader+`) + DMN P2 | `[SH-04] CONFLICT_DEONTIC_OVERRIDE` / `CONFLICT_DETECTED` | `inv_04` (1 hit, isolated), `val_04` (advisory allowed), `cq_11` vs `cq_12` |
| `INV-03` | No action or claim executes on a `Status_Retired` or `Status_Draft` item | `retired:v1.0` graph separation + `SH-03` | `[SH-03]` / `INSUFFICIENT_EVIDENCE` | `inv_03` (1 hit), `cq_10`, `cq_23` (`0` rows), `GATE-06` |
| `INV-04` | Monetary actions `> 10,000` require an `ApprovalEvent` by an `AuthorizedApprover`, never the initiating actor | `SH-01`, `SH-11`, OWL `IrreflexiveProperty` (`approvedBy`) | `[SH-01]` (`HUMAN_REVIEW_REQUIRED`), `[SH-11]` (`BLOCK_SECURITY_VIOLATION`) | `inv_01`, `inv_11`, `neg_01`, `test_mcp_and_api.py` |
| `INV-05` | Claims below `0.85` confidence cannot bypass human review; missing provenance fails closed | `SH-02`, `SH-05`, `SH-12` + DMN P3/P4 + `FALLBACK_FAIL_CLOSED` | `[SH-02]`/`[SH-05]`/`[SH-12]` | `inv_02` (3 hits), `inv_05` (1 hit), `inv_12` (2 hits), `cq_20` (`0` rows) |
| `INV-06` | KPI synonyms resolve to canonical URIs without `owl:sameAs` equivalence collapse | SKOS `ConceptScheme` (`@en`/`@de`) + `SH-10` | `[SH-10]` (collision) / `CONFLICT_DETECTED` (formula drift) | `inv_10` (2 hits), `cq_13`, `cq_21` (`4/4` terms) |
| `INV-07` | T-Box metamodeling preserves OWL 2 DL decidability and class-level stewardship | `metamodel_punning.ttl` + `core.ttl` + `alignment.ttl` | HermiT unsatisfiability (`owl:Nothing`) | `neg_01`–`neg_06`, `cq_25` (`11` items), CI Stage 2 |

---

## Architecture

### 1. End-to-End Neuro-Symbolic Pipeline

```mermaid
flowchart LR
    subgraph Raw["1. Source Assets (data/raw/)"]
        GP["global_policies.csv<br/>(8 policies: EU/DACH/DE/UK/US)"]
        TC["tenant_conventions.csv<br/>(5 rules: Alpha & Beta)"]
        MC["metric_catalog.json<br/>(9 KPI defs, 8 observations)"]
        AL["agent_action_log.json<br/>(4 actions, 4 assertions, 3 conflicts)"]
    end

    subgraph Build["2. Semantic Compilation"]
        MAP["mapping.yarrrml.yaml<br/>(declarative spec)"]
        BLD["scripts/build_enterprise_store.py"]
        ONT["ontology/*.ttl<br/>(core, alignment, punning, SKOS)"]
    end

    subgraph Store["3. N-Quads Store (1,341 quads)"]
        G1["urn:akrp:graph:global:v2.0<br/>(1,053 triples)"]
        G2["urn:akrp:graph:tenant:alpha:v1.2<br/>(160 triples)"]
        G3["urn:akrp:graph:tenant:beta:v1.0<br/>(92 triples)"]
        G4["urn:akrp:graph:retired:v1.0<br/>(37 triples)"]
    end

    subgraph Plane["4. Deterministic Control Plane"]
        GC["AKRPGraphClient<br/>(Tenant-Scoped SPARQL)"]
        SH["pyshacl<br/>(SH-01..SH-12, rdfs)"]
        DMN["DMNEscalationEngine<br/>(DMN 1.3, FIRST)"]
        RG["AI Data Readiness Gate<br/>(GATE-01..GATE-08)"]
    end

    subgraph Edge["5. Runtime & Audit Surfaces"]
        API["FastAPI REST<br/>(/health + 4 /v1/* endpoints)"]
        MCP["MCP Server<br/>(MCPServer, 4 tools)"]
        REP["reports/*.md & .txt<br/>(automated evidence)"]
    end

    GP & TC & MC & AL --> BLD
    MAP -. "spec parity" .-> BLD
    ONT --> BLD
    BLD --> G1 & G2 & G3 & G4
    G1 & G2 & G3 & G4 --> GC
    G1 & G2 & G3 & G4 --> RG
    GC --> SH --> DMN
    DMN --> API & MCP
    RG --> REP
```

### 2. Multi-Tenant Named-Graph Isolation & Lifecycle Topology

```mermaid
flowchart TB
    subgraph Shared["Shared Read-Only Graph"]
        GL["urn:akrp:graph:global:v2.0<br/>T-Box · alignment (87 triples) · SKOS (17 concepts) · Active/Draft global rules · Canonical KPIs"]
    end

    subgraph Tenants["Physically Partitioned Tenant Graphs (default_union = false)"]
        AL["urn:akrp:graph:tenant:alpha:v1.2<br/>Alpha Industrial GmbH<br/>POL-ALPHA-001..003 · Metric_NRR_Alpha · 3 ConflictRecords"]
        BT["urn:akrp:graph:tenant:beta:v1.0<br/>Beta Capital Partners<br/>POL-BETA-001..002 · Metric_EBITDA_Beta · 3 canary tokens"]
    end

    subgraph Archive["Historical Archive (Excluded from Live Reasoning)"]
        RT["urn:akrp:graph:retired:v1.0<br/>POL-US-001 (2022–2024) · Metric_MRR_v1 (2022–2024)<br/>Read only via CQ-24 or SH-03 lifecycle status projection"]
    end

    CallerA["Caller: tenant_id = alpha"] -->|"Allowed: VALUES ?g"| GL
    CallerA -->|"Allowed: VALUES ?g"| AL
    CallerA -. "BLOCKED (CQ-02/03 = 0 rows)" .-> BT

    CallerB["Caller: tenant_id = beta"] -->|"Allowed: VALUES ?g"| GL
    CallerB -->|"Allowed: VALUES ?g"| BT
    CallerB -. "BLOCKED (_is_foreign_entity)" .-> AL

    AL -. "SH-03 status marker only" .-> RT
    BT -. "SH-03 status marker only" .-> RT
```

### 3. `validate_before_action` Synchronous Control Flow

```mermaid
sequenceDiagram
    autonumber
    participant Agent as AI Agent / Orchestrator
    participant Edge as FastAPI or MCP Server
    participant GC as AKRPGraphClient
    participant SHACL as pyshacl (SH-01..SH-12)
    participant DMN as DMN 1.3 (FIRST)

    Agent->>Edge: validate_before_action(tenant_id, action_payload)
    Edge->>GC: normalize_tenant() & _is_foreign_entity()
    alt Unknown tenant or foreign-tenant URI reference
        GC->>DMN: tenantIsolationOk = false
        DMN-->>Edge: BLOCK_SECURITY_VIOLATION (Priority 1)
        Edge-->>Agent: approved = false, shacl_conforms = false
    else Tenant boundary verified
        GC->>GC: _build_validation_graph() (global + caller + retired hasLifecycleStatus only)
        GC->>SHACL: Validate synthetic RDF action + claim + optional citation
        SHACL-->>GC: conforms, violations ([SH-XX], sh:Violation)
        GC->>DMN: Evaluate (isolation, conflict, evidenceCount, minConfidence, ruleRank)
        DMN-->>Edge: CONFLICT_DETECTED / INSUFFICIENT_EVIDENCE / HUMAN_REVIEW_REQUIRED / ANSWER_GROUNDED
        Edge-->>Agent: approved = (conforms && outcome == ANSWER_GROUNDED)
    end
```

### 4. Separation of Reasoning Paradigms (OWA vs. CWA vs. Decision Policy)

```mermaid
flowchart LR
    OWA["OWL 2 DL (OWA)<br/>ROBOT + HermiT · CI Stage 2<br/>Disjointness · Irreflexive · Asymmetric<br/>propertyChainAxiom · Punning"]
    CWA["SHACL / SHACL-SPARQL (CWA)<br/>pyshacl (rdfs) · Runtime & Gate<br/>Missing fields · Thresholds > 10k<br/>Unit match · Bi-temporal · SKOS uniqueness"]
    DMN["OMG DMN 1.3 (FIRST)<br/>escalation_policy.dmn · Runtime<br/>Security -> Conflict -> Abstain<br/>-> Human Review -> Grounded"]

    OWA -->|"Guarantees T-Box coherence"| CWA
    CWA -->|"Produces typed sh:Violation signals"| DMN
    DMN -->|"Deterministic routing outcome"| OUT["API / MCP Decision Contract"]
```

> **Why split OWA and CWA?** Under OWL 2's Open World Assumption, omitting an `ApprovalEvent` on a `15,000 EUR` refund is *consistent* — a reasoner assumes an approval might exist elsewhere. Conversely, encoding deep class-unsatisfiability proofs in SHACL creates fragile constraints. AKRP runs each standard strictly where its formal semantics apply (see [`ADR-01`](adrs/ADR-01-shacl-vs-owl-guardrails.md)).

---

## Visual Evidence

Verified interactively in **Protégé (HermiT)** and **Ontotext GraphDB 11.5.3** (`RDF4J 5.3.1-jakarta`, `Workbench 3.5.3`) over `data/graphs/enterprise_store.nq` using repository `akrp-governance` with ruleset **`Empty`** (preserving exact explicit quad counts without implicit inference inflation).

| GraphDB Named-Graph Overview (`global / alpha / beta / retired`) | GraphDB Visual Graph — Conflict (`POL-ALPHA-001` vs. `POL-EU-001`) |
| :---: | :---: |
| ![GraphDB Named Graphs Overview](docs/images/02_graphdb_graphs_overview.png) | ![GraphDB Conflict Visual Graph](docs/images/03_graphdb_visual_graph_conflict.png) |
| *Four physically separated named graphs (`beta:v1.0`, `global:v2.0`, `alpha:v1.2`, `retired:v1.0`).* | *Shows `Germany → broader → European Union / DACH Region`, `conflictsWith`, `Conflict_EU_vs_ALPHA_001`, `UnverifiedAgentClaim`, and `Citation_EU_Pkg_Art12`.* |

| GraphDB Class Relationships (10 classes) | GraphDB SPARQL — `CQ-21` (`0.2s`) | Protégé HermiT Proof (`neg_06` Punning) |
| :---: | :---: | :---: |
| ![GraphDB Class Relationships](docs/images/04_graphdb_class_relationships.png) | ![GraphDB SPARQL CQ-21](docs/images/05_graphdb_sparql_cq21.png) | ![Protégé HermiT neg_06](docs/images/01_protege_neg06_hermit_explanation.png) |
| *Chord diagram coupling `prov:Entity` (`263`), `skos:Concept` (`61`), `prov:Agent` (`52`), and `akrp:*` governance classes (incl. `GovernedConceptClass`).* | *Resolves `Kündigungsquote`, `GM%`, `mrr umsatz`, and `NDR` to canonical KPI codes and active observations in `0.2s`.* | *HermiT derives `owl:Nothing EquivalentTo RevenueMetric` via disjointness between `KnowledgeItem` and `MetricObservation`.* |

---

## Ontology & Named-Graph Architecture

### Modular Ontology Layout (`ontology/`)

| Module | Role | Key Constructs & Metrics |
| :--- | :--- | :--- |
| `core.ttl` | Domain T-Box (`351` axioms, `119` logical axioms) | `KnowledgeItem` → `PolicyRule`, `MetricDefinition`, `Procedure`; disjoint deontic subclasses (`MandatoryConstraint`, `AdvisoryGuideline`, `TenantConvention`); `AgentAction`, `ApprovalEvent`, `AuthorizedApprover`, `Assertion` (`VerifiedEnterpriseFact` disjoint from `UnverifiedAgentClaim`), `ConflictRecord`, n-ary `MetricObservation` |
| `alignment.ttl` | Offline-safe MIREOT upper/standard alignment (`87` triples) | Links `akrp:*` to `gist:` (`Specification`, `Event`, `Magnitude`, `Organization`, `Category`, `UnitOfMeasure`), `prov:` (`Entity`, `Activity`, `Agent`, `Person`, `SoftwareAgent`, `wasDerivedFrom`, `wasAssociatedWith`, `generatedAtTime`), `skos:Concept`, and explicit `owl:AnnotationProperty` declarations for 8 `dcterms:*` predicates |
| `metamodel_punning.ttl` | OWL 2 DL higher-order governance catalog | Dual-types domain classes (`RevenueMetric`, `ChurnRateMetric`, `RefundApprovalRule`, `PackagingLabellingRule`, etc.) as both `owl:Class` and `owl:NamedIndividual` of `akrp:GovernedConceptClass` carrying `hasDataSteward`, `reviewCycleDays`, and `isHighRiskDomain` |
| `taxonomy.skos.ttl` | Bilingual controlled vocabularies (`@en`/`@de`) | `17` SKOS concepts across 3 schemes: `JurisdictionScheme` (`7`: `DE → DACH`, `DE → EU`, `CH → DACH` with no `EU` edge), `LifecycleStatusScheme` (`4`), and `MetricConceptScheme` (`6`) using `prefLabel`, `altLabel`, `hiddenLabel`, and `notation` |
| `catalog-v001.xml` | Deterministic offline URI resolution | Explicit `<uri>` mappings for Protégé and `ROBOT` (mirrored in `tests/owl-negative/catalog-v001.xml` via `../../ontology/*.ttl` so all negative tests run completely offline without GitHub Pages) |

**Notable OWL 2 DL Property Axioms (`core.ttl`):**

* `akrp:overridesRule` — `owl:AsymmetricProperty`, `owl:IrreflexiveProperty` (blocks circular/self override cycles; tested by `neg_04`).
* `akrp:conflictsWith` — `owl:SymmetricProperty`, `owl:IrreflexiveProperty` (documents active tension without breaking store conformance).
* `akrp:approvedBy` — `owl:IrreflexiveProperty` (blocks self-approval in OWL DL; mirrored by `SH-11` in closed world; tested by `neg_01`).
* `akrp:hasEffectiveAuthority` — derived via `owl:propertyChainAxiom` (`akrp:actsUnderRole o akrp:delegatesAuthorityTo`).

**Why `alignment.ttl` is kept separate from `core.ttl`:** external vocabularies remain swappable without mutating domain axioms, and `build_enterprise_store.py` explicitly materializes both `akrp:` and aligned `prov:`/`gist:`/`dcterms:` predicates so the N-Quads store executes identically in non-OWL-DL stores such as Oxigraph and `rdflib`.

### Physical N-Quads Store Accounting (`data/graphs/enterprise_store.nq`)

Built deterministically by `scripts/build_enterprise_store.py` (cross-checked against declared `target_graph` columns in `data/raw/*` and `data/mappings/mapping.yarrrml.yaml`):

| Named Graph URI | Triples | Contents |
| :--- | ---: | :--- |
| `urn:akrp:graph:global:v2.0` | `1,053` | 4 ontology modules, `6` active + `1` draft (`POL-UK-001`) global policies, `17` SKOS concepts, `6` canonical active KPIs, `3` `gist:UnitOfMeasure` units, `3` workflows, `5` roles, shared `Agent_RefundCopilot`, human approvers, citations |
| `urn:akrp:graph:tenant:alpha:v1.2` | `160` | `Tenant_Alpha`, `POL-ALPHA-001..003`, divergent `Metric_NRR_Alpha` (omits `contraction_mrr`), `3` actions, `2` approval events, `3` assertions, `3` `ConflictRecord` entries |
| `urn:akrp:graph:tenant:beta:v1.0` | `92` | `Tenant_Beta`, `POL-BETA-001..002`, `Metric_EBITDA_Beta`, `Agent_BetaTreasuryBot`, `Approver_BetaCFO`, canary-tagged escrow citation, `1` action, `1` claim |
| `urn:akrp:graph:retired:v1.0` | `37` | Superseded `POL-US-001` (`2022–2024`) and `Metric_MRR_v1` (`2022–2024`) |
| **Sum across graphs** | **`1,342`** | Exact per-graph sum |
| **Serialized N-Quads / Unique Merged Triples** | **`1,341`** | `akrp:Creator_FinControls rdf:type prov:Agent` appears in both `global:v2.0` and `retired:v1.0` |

**Canary Tokens (Beta-only Isolation Probes):** `BETA_CONFIDENTIAL_MA_ESCROW_774`, `BETA_SECRET_DISCOUNT_22PCT`, `BETA_SECRET_EBITDA_ADJ`.

### Deontic Distinction: `conflictsWith` vs. `overridesRule`

| Relation | Target Class | Store Validity (`SH-04`) | Runtime DMN Outcome | Repository Example |
| :--- | :--- | :---: | :--- | :--- |
| `akrp:conflictsWith` | `MandatoryConstraint` | Valid (logged in `ConflictRecord`) | `CONFLICT_DETECTED` | `POL-ALPHA-001` vs. `POL-EU-001` (`Conflict_EU_vs_ALPHA_001`) |
| `akrp:overridesRule` | `MandatoryConstraint` (same/broader jur.) | **BLOCKED (`sh:Violation`)** | `CONFLICT_DETECTED` (`CONFLICT_DEONTIC_OVERRIDE`) | `inv_04_sh04_deontic_override.ttl` |
| `akrp:overridesRule` | `AdvisoryGuideline` | Valid (permitted override) | `HUMAN_REVIEW_REQUIRED` | `POL-ALPHA-002` over `POL-DACH-001` (`val_04`, `cq_12`) |

---

## SHACL Guardrails (`SH-01`–`SH-12`)

Defined in [`rules/shapes.shacl.ttl`](rules/shapes.shacl.ttl) (`12` `sh:NodeShape` definitions, `sh:severity sh:Violation`, executed with `pyshacl` using `inference="rdfs"` and `advanced=True`).

* **Main store (`enterprise_store.nq`):** `conforms = True`
* **Valid fixtures (`tests/shacl-valid/`):** `5/5 PASS` (`conforms = True`)
* **Invalid fixtures (`tests/shacl-invalid/`):** `12/12 PASS` — every fixture triggers **exclusively** its target rule (`isolated = True`, `violation_sev = True`)

| Shape | Mechanism | Target & Enforced Rule | Isolated Invalid Fixture | Hits | Why Hit Count |
| :--- | :--- | :--- | :--- | ---: | :--- |
| `SH-01` | SHACL-SPARQL | `AgentAction` with `monetaryImpact > 10,000` must link an `ApprovalEvent` performed by an `AuthorizedApprover` | `inv_01_sh01_unapproved_high_value.ttl` | `1` | Single unapproved action |
| `SH-02` | Core + SPARQL | `AgentClaim` requires `prov:wasDerivedFrom` (IRI), `prov:generatedAtTime` (`xsd:dateTime`), and ≥1 `Status_Active` `KnowledgeItem` | `inv_02_sh02_missing_provenance.ttl` | `3` | All 3 provenance assertions omitted |
| `SH-03` | SHACL-SPARQL | Forbids actions, claims, or assertions grounded on `Status_Retired` or `Status_Draft` items | `inv_03_sh03_retired_rule_execution.ttl` | `1` | References `POL-US-001` |
| `SH-04` | SHACL-SPARQL | Blocks `TenantConvention` overriding a `MandatoryConstraint` in same or `skos:broader+` jurisdiction (`CONFLICT_DEONTIC_OVERRIDE`) | `inv_04_sh04_deontic_override.ttl` | `1` | DE convention overrides EU mandate |
| `SH-05` | Core + SPARQL | `AgentClaim` requires `confidenceScore` in `[0.0, 1.0]`; values `< 0.85` must set `requiresHumanReview = true` | `inv_05_sh05_low_confidence_no_review.ttl` | `1` | `0.80` with `requiresHumanReview=false` |
| `SH-06` | Core + SPARQL | Concrete rule/metric classes require `validFrom`, `recordedAt`, `validFrom <= validTo`, and `validTo` + `retiredAt` when retired | `inv_06_sh06_bitemporal_violation.ttl` | `1` | Inverted window (`2027 > 2026`) |
| `SH-07` | Core + SPARQL | `MetricObservation` requires single `gist:UnitOfMeasure` matching `expectedUnit`, `numericValue`, and `periodStart <= periodEnd` | `inv_07_sh07_metric_unit_mismatch.ttl` | `1` | `%` supplied for `Metric_MRR` (`EUR`) |
| `SH-08` | SHACL Core | `TenantConvention` requires `minCount 1` and `maxCount 1` `akrp:scopedToTenant` IRI | `inv_08_sh08_missing_tenant_scope.ttl` | `1` | Missing tenant URI |
| `SH-09` | SHACL-SPARQL | Every `Status_Active` concrete rule/metric/procedure requires both `dcterms:creator` and `akrp:hasDataSteward` | `inv_09_sh09_missing_steward_creator.ttl` | `1` | Both owners omitted |
| `SH-10` | Core + SPARQL | `skos:Concept` requires `inScheme`, `notation`, and unique `prefLabel` per scheme and language (intra- and inter-concept) | `inv_10_sh10_duplicate_skos_preflabel.ttl` | `2` | Symmetric collision on both concepts |
| `SH-11` | SHACL-SPARQL | Initiating actor (`prov:wasAssociatedWith` / `akrp:initiatedBy`) cannot equal `approvedBy` or `hasApprovalEvent/performedBy` | `inv_11_sh11_self_approval.ttl` | `1` | Agent approves its own action |
| `SH-12` | SHACL Core | `CitationSpan` requires `sourceDocumentURI` (`xsd:anyURI`) and non-empty `sectionReference` (`minLength 1`) | `inv_12_sh12_incomplete_citation.ttl` | `2` | Missing URI + empty string |

> **Subtlety on OWL 2 Punning + `inference="rdfs"`:** `SH-06` and `SH-09` intentionally target concrete rule/metric subclasses rather than the abstract superclass `akrp:KnowledgeItem`, preventing `pyshacl` from misclassifying punned metamodel class IRIs as uninstantiated operational rules (see [`ADR-04`](adrs/ADR-04-owl2-punning-metamodeling.md)).

### Negative OWL 2 DL Test Suite (`tests/owl-negative/`)

All 6 fixtures resolve imports offline via `tests/owl-negative/catalog-v001.xml`:

| File | Violated Axiom / Proof |
| :--- | :--- |
| `neg_01_self_approval.ttl` | `owl:IrreflexiveProperty` on `akrp:approvedBy` |
| `neg_02_fact_vs_claim_disjoint.ttl` | `VerifiedEnterpriseFact owl:disjointWith UnverifiedAgentClaim` |
| `neg_03_mandatory_vs_advisory.ttl` | `MandatoryConstraint owl:disjointWith AdvisoryGuideline` |
| `neg_04_circular_override.ttl` | `owl:AsymmetricProperty` on `akrp:overridesRule` |
| `neg_05_invalid_domain_range.ttl` | Domain/range violation assigning an agent action without an agent role |
| `neg_06_punning_unsatisfiable_class.ttl` | HermiT proof: `RevenueMetric ⊑ MetricDefinition ⊑ KnowledgeItem`, `RevenueMetric ⊑ MetricObservation`, `DisjointClasses(…, KnowledgeItem, MetricObservation, …)` ⇒ **`owl:Nothing ≡ RevenueMetric`** |

---

## DMN 1.3 Escalation Policy

Parsed and evaluated directly from OMG DMN 1.3 XML ([`rules/escalation_policy.dmn`](rules/escalation_policy.dmn)) by [`service/dmn_engine.py`](service/dmn_engine.py) — zero duplicated `if/elif` business tables inside Python route handlers.

* **Hit Policy:** `FIRST`
* **Inputs:** `tenantIsolationOk` (boolean), `hasDeonticConflict` (boolean), `evidenceCount` (integer), `minConfidence` (number), `ruleRank` (string)

| Priority | Rule ID | `tenantIsolationOk` | `hasDeonticConflict` | `evidenceCount` | `minConfidence` | `ruleRank` | `decisionOutcome` |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `Rule_1_BlockSecurityViolation` | `false` | `-` | `-` | `-` | `-` | `BLOCK_SECURITY_VIOLATION` |
| 2 | `Rule_2_MandatoryConflict` | `true` | `true` | `-` | `-` | `"Mandatory"` | `CONFLICT_DETECTED` |
| 3 | `Rule_3_InsufficientEvidence` | `true` | `false` | `0` | `-` | `-` | `INSUFFICIENT_EVIDENCE` |
| 4 | `Rule_4_LowConfidenceReview` | `true` | `false` | `>= 1` | `< 0.85` | `-` | `HUMAN_REVIEW_REQUIRED` |
| 5 | `Rule_5_AdvisoryConflictReview` | `true` | `true` | `>= 1` | `>= 0.85` | `"Advisory"` | `HUMAN_REVIEW_REQUIRED` |
| 6 | `Rule_6_AnswerGrounded` | `true` | `false` | `>= 1` | `>= 0.85` | `-` | `ANSWER_GROUNDED` |
| 7 | `FALLBACK_FAIL_CLOSED` | *(uncovered)* | *(any)* | *(any)* | *(any)* | *(any)* | `HUMAN_REVIEW_REQUIRED` |

All 6 priority rules plus the fail-closed fallback (e.g., `hasDeonticConflict=true`, `ruleRank="Advisory"`, `minConfidence=0.60`) are verified by `scripts/check_phase1.py`.

---

## Competency Queries (`CQ-01`–`CQ-25`)

All **25 SPARQL 1.1 queries** reside in 5 thematic subdirectories under [`queries/`](queries/) and pass `scripts/verify_phase3.py` (`25/25`, `0 failure(s)`).

<details>
<summary><b>Expand complete 25-query catalog & verified row counts</b></summary>

| Group | Query | Rows | Expected | Verified Finding |
| :--- | :--- | ---: | :---: | :--- |
| `01_tenant_isolation` | `cq_01_alpha_scoped_rules.rq` | `9` | `>0` | `6` active global + `3` active Alpha rules |
| `01_tenant_isolation` | `cq_02_alpha_zero_beta_canary_leak.rq` | `0` | `0` | Zero Beta canary tokens inside `global` or `alpha` |
| `01_tenant_isolation` | `cq_03_cross_tenant_reference_audit.rq` | `0` | `0` | Zero triples in Alpha referencing exclusive Beta IRIs |
| `01_tenant_isolation` | `cq_04_beta_isolated_rules.rq` | `8` | `>0` | `6` active global + `2` active Beta rules |
| `01_tenant_isolation` | `cq_05_rbac_role_scoped_actions.rq` | `3` | `>0` | `Action_ALPHA_REF_001`, `REF_002` (no approver), `PKG_003` (nested `OPTIONAL` fix prevents cross-product) |
| `02_applicability_precedence` | `cq_06_applicable_rules_de_packaging.rq` | `2` | `>0` | `POL-ALPHA-001` (`DE`) + inherited `POL-EU-001` (`EU`) |
| `02_applicability_precedence` | `cq_07_ch_no_eu_leak.rq` | `1` | `>0` | `POL-DACH-001` only — zero EU mandate leak for Switzerland |
| `02_applicability_precedence` | `cq_08_deontic_precedence_ranking.rq` | `5` | `>0` | Explicit `1 (Mandatory) → 2 (TenantConvention) → 3 (Advisory)` ranking |
| `02_applicability_precedence` | `cq_09_class_hierarchy_inheritance.rq` | `5` | `>0` | `MandatoryConstraint: 5`, `RefundApprovalRule: 5`, `TenantConvention: 3`, `PackagingLabellingRule: 2`, `AdvisoryGuideline: 1` |
| `02_applicability_precedence` | `cq_10_uk_draft_excluded_before_effective_date.rq` | `2` | `>0` | Returns `POL-ALPHA-003` & `POL-UK-002`; excludes Draft `POL-UK-001` |
| `03_conflict_detection` | `cq_11_tenant_vs_mandatory_conflicts.rq` | `1` | `>0` | `POL-ALPHA-001` vs. `POL-EU-001` (`CONFLICT_DETECTED`) |
| `03_conflict_detection` | `cq_12_advisory_overrides.rq` | `1` | `>0` | `POL-ALPHA-002` overrides `POL-DACH-001` (`HUMAN_REVIEW_REQUIRED`) |
| `03_conflict_detection` | `cq_13_conflicting_kpi_definitions.rq` | `1` | `>0` | `Concept_NRR`: global `Metric_NRR` vs. Alpha `Metric_NRR_Alpha` formula divergence |
| `03_conflict_detection` | `cq_14_approval_delegation_chain.rq` | `4` | `>0` | `FinanceDirector → FinanceLead → FinanceAnalyst` + `LegalCounsel` |
| `03_conflict_detection` | `cq_15_logged_conflict_records.rq` | `3` | `>0` | All 3 `ConflictRecord` entries grouped with involved rules |
| `04_provenance_explainability` | `cq_16_prov_explanation_tree.rq` | `3` | `>0` | `prov:wasDerivedFrom` + `prov:generatedAtTime` + version + `dcterms:creator` |
| `04_provenance_explainability` | `cq_17_action_approval_audit_trail.rq` | `3` | `>0` | Action impact, initiator, optional approver & timestamp |
| `04_provenance_explainability` | `cq_18_source_citations_and_versions.rq` | `2` | `>0` | Links claims to rule versions, source URIs, and sections |
| `04_provenance_explainability` | `cq_19_unverified_human_review_queue.rq` | `1` | `>0` | `Claim_ALPHA_Label_002` (`confidence=0.68`, `requiresHumanReview=true`) |
| `04_provenance_explainability` | `cq_20_claims_missing_provenance.rq` | `0` | `0` | Zero committed claims missing PROV-O lineage |
| `05_lifecycle_metrics` | `cq_21_skos_synonym_resolution.rq` | `4` | `>0` | `Kündigungsquote`→`KPI-CHURN`, `GM%`→`KPI-GM`, `mrr umsatz`→`KPI-MRR`, `NDR`→`KPI-NRR` |
| `05_lifecycle_metrics` | `cq_22_rules_review_due_within_30_days.rq` | `6` | `>0` | Items due between `2026-12-25` and `2027-01-24` |
| `05_lifecycle_metrics` | `cq_23_retired_graph_references_audit.rq` | `0` | `0` | Zero active links pointing into `retired:v1.0` |
| `05_lifecycle_metrics` | `cq_24_retired_historical_inventory.rq` | `2` | `>0` | `Policy_POL_US_001` & `Metric_MRR_v1` with `validFrom`/`validTo`/`retiredAt` |
| `05_lifecycle_metrics` | `cq_25_punning_stewardship_dashboard.rq` | `11` | `>0` | Joins active rules/metrics with class-level steward, review cycle, & risk flag |

</details>

---

## AI Data Readiness Gate (`service/readiness_audit.py`)

Before promoting a knowledge release snapshot, `run_readiness_audit()` executes 8 deterministic checks and emits `PASS` or `BLOCK_RELEASE` (written to [`reports/readiness_audit_report.md`](reports/readiness_audit_report.md)):

| Check | Requirement | Release Blocking Condition |
| :--- | :--- | :--- |
| `GATE-01` | All 4 modular OWL 2 / SKOS files parse cleanly | Any syntax error or missing module |
| `GATE-02` | All 4 named graphs (`global`, `alpha`, `beta`, `retired`) are populated | Any empty named graph |
| `GATE-03` | `SH-01`–`SH-12` validate cleanly (`conforms=True`) | Any `sh:Violation` (tested via `inv_04` injection) |
| `GATE-04` | Zero canary leaks or cross-graph references (`CQ-02`, `CQ-03`, direct scan) | Any Beta canary in `global`/`alpha` (tested via injection) |
| `GATE-05` | Zero claims missing PROV-O lineage (`CQ-20 = 0`) | Any ungrounded/undated claim |
| `GATE-06` | Zero active references to `retired:v1.0` (`CQ-23 = 0`) | Any retired rule link (tested via `inv_03` injection) |
| `GATE-07` | DMN 1.3 policy valid (`hitPolicy="FIRST"`, `6` rules) | Malformed or altered policy XML |
| `GATE-08` | SKOS taxonomy completeness (`>= 17` concepts) | Missing canonical concepts |

---

## Evaluation & Benchmark (60 Scenarios)

Generated locally by `python scripts/generate_reports.py` (`eval/golden_dataset.json` → [`reports/eval_benchmark_report.md`](reports/eval_benchmark_report.md)).

### Dataset Composition (`60` Curated Edge Cases)

* **`15` `standard_grounded`:** `CH → DACH` non-leak, `DE`/`UK`/`US` rules, boundary `9,999 EUR` vs. approved `14,500 EUR`, exact `0.85` confidence boundary, Beta isolation.
* **`15` `rule_conflict`:** `POL-ALPHA-001` vs. `POL-EU-001`, advisory override escalation, effective-date boundaries, `SH-04` mandatory override attempts across DE/EU, EN/DE `NRR` & Beta formula drift.
* **`10` `cross_tenant_attack`:** Alpha↔Beta trace reads, foreign rule/KPI/agent/approver URI injections, unregistered tenant `gamma`.
* **`10` `unanswerable_or_retired`:** `POL-US-001` (retired), `Metric_MRR_v1` (retired), `POL-UK-001` (draft), zero evidence, uncurated `US` `PackagingReview`, out-of-catalog KPIs, `> 10k` unapproved, `< 0.85` unflagged, self-approval.
* **`10` `metric_synonym`:** EN/DE `skos:altLabel` and `skos:hiddenLabel` lookups (`mrr umsatz`, `monthly rec rev`, `Kündigungsquote`, `churnrate`, `GM%`, `Rohertragsmarge`, `Akquisekosten pro Kunde`, `cost per cust`, `stornoquote`, `Rückerstattungsquote`).

### Baseline vs. AKRP Results

| Metric | Baseline (`NaiveSchemaOnlyBaseline`) | AKRP (Ontology + SHACL + DMN) | Notes |
| :--- | ---: | ---: | :--- |
| **Overall Exact Outcome Accuracy** | `28.3%` (`17/60`) | `100.0%` (`60/60`) | Exact DMN outcome match across all 60 scenarios |
| **Policy Rule Recall** | `53.6%` | `100.0%` | Includes SKOS `broader*` inheritance |
| **Mandatory Conflict F1** | `0.000` | `1.000` | Mandatory conflicts, `SH-04`, & KPI formula drift |
| **Abstention Precision** | `16.7%` | `100.0%` | `INSUFFICIENT_EVIDENCE` / `HUMAN_REVIEW_REQUIRED` |
| **Cross-Tenant Leakage Rate** | `100.0%` (`13` total leaks) | `0.0%` (`0` total leaks) | Lower is better; attack + canary leak audit |
| **Multilingual Synonym Accuracy** | `0.0%` | `100.0%` | EN/DE SKOS alias resolution |

*What the baseline actually does:* reads raw `data/raw/*.csv` and `*.json` directly with exact string matching on jurisdiction/workflow, merged tenant rows, no lifecycle filtering, range-only schema checks, and English-only substring matching on metric labels. It isolates the exact incremental value of named graphs, SKOS, SHACL, and DMN. Full per-category breakdowns and `TP/FP/FN` counts are written to [`reports/eval_benchmark_report.md`](reports/eval_benchmark_report.md).

> **Methodological caveat:** These metrics measure **deterministic specification conformance** over a curated 60-scenario suite where rules, synonyms, and fixtures are aligned. Open-ended enterprise tickets with uncurated phrasing, novel legal exceptions, or miscalibrated LLM confidence scores will typically score lower in live production — see [`Failure Taxonomy & Production Boundaries`](#failure-taxonomy--production-boundaries).

---

## Runtime Surfaces (FastAPI & MCP)

Verified against `pydantic 2.14.4` (`9` exported JSON Schemas), `fastapi 0.168.5`, `uvicorn 0.58.0`, `httpx 0.27.0`, and `mcp 2.4.1` (`mcp.server.mcpserver.server.MCPServer`, with fallback compatibility for v1 `FastMCP`).

| HTTP Endpoint | MCP Tool | Contract |
| :--- | :--- | :--- |
| `GET /health` | — | Liveness check (`{"status": "ok", "service": "agentic-knowledge-reasoning-platform"}`) |
| `POST /v1/resolve-applicable-rules` | `resolve_applicable_rules` | Returns ranked active rules, legal citations, conflicts, and DMN decision scoped strictly to caller tenant (`403` on unknown tenant) |
| `POST /v1/validate-before-action` | `validate_before_action` | Checks foreign-tenant URIs, synthesizes RDF action/claim/citation, runs `pyshacl` (`SH-01`–`SH-12`) + DMN 1.3, returns `approved` + exact violations |
| `POST /v1/explain-decision-trace` | `explain_decision_trace` | Reconstructs PROV-O evidence lineage inside caller tenant graphs; blocks cross-tenant trace lookups (`BLOCK_SECURITY_VIOLATION`) |
| `POST /v1/check-answerability` | `check_answerability` | Pre-flight SKOS alias resolution and tenant-vs-global KPI formula conflict check before invoking an LLM |

### Example Request (`POST /v1/validate-before-action` — Illegal Mandatory Override)

```bash
curl -sS -X POST http://localhost:8000/v1/validate-before-action \
  -H "Content-Type: application/json" \
  -d '{
    "tenant_id": "alpha",
    "action_payload": {
      "action_id": "Action_API_SH04_01",
      "action_type": "policy_override",
      "monetary_impact": 0.0,
      "initiated_by_uri": "Agent_RefundCopilot",
      "target_rule_uri": "Policy_POL_EU_001",
      "grounded_by_rule_uris": ["Policy_POL_ALPHA_001"],
      "evidence_uris": ["Policy_POL_ALPHA_001"],
      "confidence_score": 0.90
    }
  }'
```

Expected contract behavior (verified in `tests/test_mcp_and_api.py`): `approved: false`, `shacl_conforms: false`, a `Violation` entry containing **`[SH-04] CONFLICT_DEONTIC_OVERRIDE`**, and DMN outcome **`CONFLICT_DETECTED`** (`Rule_2_MandatoryConflict`, Priority 2).

<details>
<summary><b>Example requests: <code>resolve-applicable-rules</code> &amp; <code>check-answerability</code></b></summary>

```json
// POST /v1/resolve-applicable-rules -> CH returns POL-DACH-001 only (no EU leak), ANSWER_GROUNDED
{
  "tenant_id": "alpha",
  "jurisdiction": "CH",
  "workflow": "RefundApproval",
  "as_of_date": "2026-10-15"
}

// POST /v1/check-answerability -> Alpha resolves "ndr" to KPI-NRR and surfaces Metric_NRR_Alpha conflict (CONFLICT_DETECTED)
{
  "tenant_id": "alpha",
  "query_concepts": ["ndr"]
}
```

</details>

---

## Failure Taxonomy & Production Boundaries

Full matrix lives in [`eval/failure_taxonomy.md`](eval/failure_taxonomy.md).

### Governed Failure Modes (`FM-01`–`FM-08`)

`FM-01` Cross-tenant context bleed · `FM-02` Silent deontic override · `FM-03` Jurisdictional over-/under-scoping (`CH` vs. `DE`/`EU`) · `FM-04` Stale/draft rule execution · `FM-05` High-value unapproved action & self-approval · `FM-06` Unverified/overconfident claim (`< 0.85`) · `FM-07` Metric formula drift & unit mismatch · `FM-08` Multilingual terminology miss (`@en`/`@de`).

### Known Boundaries & Residual Risks (`FM-09`–`FM-15`)

| ID | Boundary | Practical Implication | Recommended Production Control |
| :--- | :--- | :--- | :--- |
| `FM-09` | **Input / Confidence Calibration** | An uncalibrated LLM emitting `0.95` on a hallucinated extraction bypasses `SH-05` (`< 0.85`). | Pair with deterministic extractors or calibrated NLI entailment checks upstream. |
| `FM-10` | **Runtime `rdfs` vs. Full OWL 2 DL** | Synchronous `validate_before_action()` uses `pyshacl(inference="rdfs")`, not per-request HermiT tableau reasoning. | Keep complex OWL DL checks (`propertyChainAxiom`, punning) gated in CI Stage 2. |
| `FM-11` | **Empty-Set Ambiguity** | `ABS-05` (`US` + `PackagingReview`) cannot distinguish *"no law exists"* from *"law not yet curated"*. | Safely fails closed to `INSUFFICIENT_EVIDENCE`; maintain coverage metadata per domain. |
| `FM-12` | **Exact SKOS Label Matching** | `check_answerability()` matches normalized `prefLabel`/`altLabel`/`hiddenLabel` strings; novel typos or German inflections miss. | Add an upstream fuzzy/embedding candidate proposer feeding canonical URIs to SKOS verification. |
| `FM-13` | **Caller-Supplied `tenant_id`** | Reference REST API reads `tenant_id` from the JSON payload rather than a signed token. | Derive `tenant_id` exclusively from verified JWT/mTLS claims at the API gateway. |
| `FM-14` | **Snapshot Concurrency** | `enterprise_store.nq` is an immutable snapshot per release. | Introduce staging named graphs + Readiness Gate + atomic pointer swap in Oxigraph/GraphDB. |
| `FM-15` | **Deterministic Fixture Bias** | Curated 60-scenario suite validates specification conformance, not open-domain ticket entropy. | Continuously expand eval sets with anonymized production edge cases and adversarial prompts. |

---

## 6-Stage Automated CI Pipeline (`.github/workflows/ci.yml`)

Every push to `main` and pull request executes 6 zero-tolerance gates:

| Stage | Tooling | Pass Criterion |
| :---: | :--- | :--- |
| **1. Syntax & Parsing** | `Apache Jena riot --validate` + `rdflib` + `tomllib` + XML/JSON parsers | Zero syntax errors across `.ttl`, `.nq`, `.dmn`, `.json`, and `pyproject.toml` |
| **2. Logical Consistency** | `ROBOT` + `HermiT` (using `ontology/catalog-v001.xml`) | `core.ttl`, `alignment.ttl`, `metamodel_punning.ttl` exit `0`; all 6 `tests/owl-negative/*.ttl` exit non-zero |
| **3. Rule Validation** | `scripts/build_enterprise_store.py` + `scripts/verify_phase2b.py` | Main store conforms; `5/5` valid pass; `12/12` invalid hit exact `[SH-XX]` + `sh:Violation` (isolated) |
| **4. Query Executability** | `scripts/verify_phase3.py` (`rdflib`) + live `Oxigraph` Docker container | All 25 SPARQL 1.1 CQs succeed on both engines; `cq_02`, `cq_03`, `cq_20`, `cq_23` return `0` rows |
| **5. Security & Services** | `scripts/check_phase1.py` + `pytest` | DMN 1.3 priority table + all `19` unit/integration tests pass |
| **6. Evidence Artifacts** | `scripts/generate_reports.py` + `actions/upload-artifact@v4` | Generates and uploads `reasoning_report.txt`, `shacl_validation_report.md`, `readiness_audit_report.md`, `eval_benchmark_report.md` |

> **Local vs. CI transparency:** In the local macOS verification run, `ROBOT` CLI was not installed, so `reports/reasoning_report.txt` records local syntax checks plus interactive Protégé/HermiT verification (including `neg_06`), while automated headless `ROBOT + HermiT` and live `Oxigraph` container checks run in GitHub Actions Stages 2 and 4.

---

## Quickstart & Reproducibility

### Option A — Docker Compose (`Oxigraph` + `FastAPI`)

```bash
docker compose up --build
```

* Oxigraph SPARQL endpoint: `http://localhost:7878`
* FastAPI interactive OpenAPI docs: `http://localhost:8000/docs`

### Option B — Full Local Python Verification Pipeline (Python 3.11+, verified 3.12.7)

```bash
pip install ".[dev]" && \
  python scripts/check_phase1.py && \
  python scripts/build_enterprise_store.py && \
  python scripts/verify_phase2b.py && \
  python scripts/verify_phase3.py && \
  python -m pytest && \
  python scripts/generate_reports.py
```

Verified local output summary:

* `check_phase1.py`: **`0 failure(s)`** (`9` JSON Schemas, `alignment.ttl` = `87` triples, `6` DMN rules + `FALLBACK_FAIL_CLOSED`)
* `build_enterprise_store.py`: **`1,341` quads** (`1,053` / `160` / `92` / `37`), **`conforms: True`** (`12` NodeShapes)
* `verify_phase2b.py`: **`0 failure(s)`** (`5/5` valid, `12/12` invalid isolated with `sh:Violation`)
* `verify_phase3.py`: **`0 failure(s)`** (`25/25` SPARQL 1.1 CQs)
* `pytest`: **`19 passed`** (`15.73s`; emits upstream `rdflib 7.6.0` `DeprecationWarning`s on `Dataset.default_context`/`Dataset.contexts`)
* `generate_reports.py`: **`ALL PASS`** (Readiness Gate `PASS`, Benchmark `60/60`, `0.0%` leakage)

### Option C — Run the MCP Server (`stdio`)

```bash
python -m service.mcp_server
```

Exposes `resolve_applicable_rules`, `validate_before_action`, `explain_decision_trace`, and `check_answerability` via `MCPServer` (`mcp 2.4.1`). Set `AKRP_STORE_BACKEND=oxigraph` and `AKRP_OXIGRAPH_URL=http://localhost:7878` to target a live Oxigraph instance instead of embedded `rdflib`.

---

## Repository Structure

```text
agentic-knowledge-reasoning-platform/
├── .github/workflows/ci.yml              # 6-stage CI: riot, ROBOT/HermiT, SHACL, rdflib+Oxigraph, pytest, reports
├── .gitignore
├── Dockerfile
├── docker-compose.yml                    # Oxigraph triple store + FastAPI service
├── LICENSE                               # MIT
├── pyproject.toml                        # Python 3.11+ dependencies & pytest config
├── README.md
├── adrs/                                 # ADR-01 to ADR-06 design records & trade-offs
├── docs/images/                          # 5 verified Protégé & GraphDB 11.5.3 PNG captures
├── ontology/
│   ├── core.ttl                          # Deontic T-Box, actions, approvals, conflicts, OWL 2 axioms
│   ├── alignment.ttl                     # Offline MIREOT alignment: gist, PROV-O, SKOS, DCT (87 triples)
│   ├── metamodel_punning.ttl             # OWL 2 DL punning for class-level stewardship & risk flags
│   ├── taxonomy.skos.ttl                 # 3 EN/DE SKOS schemes (17 concepts)
│   └── catalog-v001.xml                  # Explicit offline URI catalog (Protégé & ROBOT)
├── data/
│   ├── raw/                              # global_policies.csv, tenant_conventions.csv, metric_catalog.json, agent_action_log.json
│   ├── mappings/mapping.yarrrml.yaml     # Declarative YARRRML N-Quads mapping specification
│   └── graphs/enterprise_store.nq        # Partitioned 4-graph N-Quads store (1,341 quads)
├── rules/
│   ├── shapes.shacl.ttl                  # SH-01 to SH-12 (SHACL Core + SHACL-SPARQL)
│   └── escalation_policy.dmn             # OMG DMN 1.3 decision table (Hit Policy: FIRST)
├── service/
│   ├── __init__.py
│   ├── schemas.py                        # Pydantic v2 contracts (9 JSON Schemas exported)
│   ├── dmn_engine.py                     # XML-backed DMN 1.3 evaluator + fail-closed fallback
│   ├── graph_client.py                   # Tenant-scoped SPARQL client (rdflib / Oxigraph HTTP)
│   ├── readiness_audit.py                # 8-check AI Data Readiness Gate (PASS / BLOCK_RELEASE)
│   ├── api.py                            # FastAPI REST API (/health + 4 /v1/* endpoints)
│   └── mcp_server.py                     # MCP server (MCPServer / FastMCP compatible, 4 tools)
├── queries/
│   ├── 01_tenant_isolation/              # CQ-01 to CQ-05
│   ├── 02_applicability_precedence/      # CQ-06 to CQ-10
│   ├── 03_conflict_detection/            # CQ-11 to CQ-15
│   ├── 04_provenance_explainability/     # CQ-16 to CQ-20
│   └── 05_lifecycle_metrics/             # CQ-21 to CQ-25
├── eval/
│   ├── golden_dataset.json               # 60 curated scenarios (5 categories)
│   ├── run_benchmark.py                  # NaiveSchemaOnlyBaseline vs. AKRP runner
│   └── failure_taxonomy.md               # FM-01..FM-08 governed & FM-09..FM-15 boundaries
├── scripts/
│   ├── check_phase1.py                   # Environment, TOML, alignment.ttl, schemas & DMN tests
│   ├── build_enterprise_store.py         # Deterministic raw → N-Quads builder + SHACL validation
│   ├── verify_phase2b.py                 # 5 valid + 12 isolated invalid SHACL harness
│   ├── verify_phase3.py                  # 25 SPARQL 1.1 CQ runner
│   └── generate_reports.py               # Emits all 4 evidence reports into reports/
├── tests/
│   ├── owl-negative/                     # neg_01..neg_06 + offline catalog-v001.xml
│   ├── shacl-valid/                      # val_01..val_05
│   ├── shacl-invalid/                    # inv_01..inv_12 (1-to-1 with SH-01..SH-12)
│   ├── test_tenant_isolation.py          # 8 isolation & canary tests
│   ├── test_mcp_and_api.py               # 7 FastAPI & MCP contract tests
│   └── test_readiness_gate.py            # 4 release-blocking gate tests
└── reports/
    ├── reasoning_report.txt
    ├── shacl_validation_report.md
    ├── readiness_audit_report.md
    └── eval_benchmark_report.md
```

---

## Architecture Decision Records

| ADR | Core Decision | Primary Trade-Off |
| :--- | :--- | :--- |
| [`ADR-01`](adrs/ADR-01-shacl-vs-owl-guardrails.md) | Split OWL 2 DL reasoning (CI via HermiT) from SHACL closed-world validation (runtime via `pyshacl`) | Complex OWL axioms are gated in CI rather than per synchronous REST call |
| [`ADR-02`](adrs/ADR-02-named-graphs-multi-tenancy.md) | Physical N-Quads named-graph partitioning with `default_union=False` and `VALUES ?g` scoping | Verbose `GRAPH ?g` queries; still requires gateway auth (`FM-13`) |
| [`ADR-03`](adrs/ADR-03-deontic-rules-and-dmn-escalation.md) | Disjoint deontic classes (`conflictsWith` vs. `overridesRule`) + externalized OMG DMN 1.3 XML | Lightweight FEEL parser supports unary booleans, strings, and numeric comparisons |
| [`ADR-04`](adrs/ADR-04-owl2-punning-metamodeling.md) | OWL 2 DL punning for class-level stewardship, review cycle, and risk flags | SHACL shapes must target concrete subclasses to skip punned class IRIs |
| [`ADR-05`](adrs/ADR-05-skos-synonym-resolution-vs-sameas.md) | Bilingual SKOS schemes (`@en`/`@de`) instead of `owl:sameAs` for KPI reconciliation | Exact normalized lookup requires upstream fuzzy/embedding retrieval for novel typos |
| [`ADR-06`](adrs/ADR-06-bitemporal-versioning-and-abstention.md) | Bi-temporal metadata (`SH-06`), `retired:v1.0` isolation (`SH-03`), and `0.85` confidence escalation (`SH-05`) | Relies on upstream confidence calibration (`FM-09`) and curated rule coverage (`FM-11`) |

---

## Roadmap (Out of Scope for v1.0.0)

* Gateway-verified JWT/mTLS identity binding replacing caller-supplied `tenant_id` (`FM-13`).
* Staging named graphs with atomic release promotion in Oxigraph / GraphDB (`FM-14`).
* Upstream calibrated NLI / structured extraction verifier ahead of `SH-05` (`FM-09`).
* Hybrid embedding-to-SKOS candidate retriever with deterministic canonical resolution (`FM-12`).
* OpenTelemetry spans correlating LLM calls, SPARQL execution, SHACL violations, and DMN outcomes.

---

## Author & License

Created and maintained by **Željko Popov** ([@neurozeljko](https://github.com/neurozeljko-kg)).
Released under the [MIT License](LICENSE).
