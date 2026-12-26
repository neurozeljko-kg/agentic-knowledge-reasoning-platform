# AI Data Readiness Audit Report

- **Gate Status:** `PASS`
- **Generated At:** `2026-12-26T00:31:40.505518+00:00`
- **Checks Passed:** `8/8`
- **Total Quads:** `1341`
- **SHACL Shapes:** `12`

| Check ID | Result | Description | Details |
| :--- | :--- | :--- | :--- |
| `GATE-01` | `PASS` | All 4 modular OWL 2 / SKOS ontology files parse cleanly. | Parsed 4 modules (780 raw triples). |
| `GATE-02` | `PASS` | All 4 named graphs (global, alpha, beta, retired) are populated. | global:v2.0=1053, tenant:alpha:v1.2=160, tenant:beta:v1.0=92, retired:v1.0=37 |
| `GATE-03` | `PASS` | SHACL closed-world validation (SH-01 to SH-12) conforms with zero violations. | 12 NodeShapes validated; conforms=True. |
| `GATE-04` | `PASS` | Zero cross-tenant canary leaks or cross-graph references between Alpha and Beta. | cq_02_rows=0, cq_03_rows=0, direct_leaks=0. |
| `GATE-05` | `PASS` | Every committed AgentClaim carries PROV-O provenance (CQ-20 = 0 rows). | cq_20_rows=0. |
| `GATE-06` | `PASS` | Zero active rules, claims, or observations reference retired:v1.0 (CQ-23 = 0 rows). | cq_23_rows=0. |
| `GATE-07` | `PASS` | DMN 1.3 escalation table valid (Hit Policy: FIRST, 6 priority rules). | hitPolicy=FIRST, rules=6. |
| `GATE-08` | `PASS` | SKOS taxonomy contains canonical concepts across jurisdictions, statuses, and metrics. | skos_concepts=17. |
