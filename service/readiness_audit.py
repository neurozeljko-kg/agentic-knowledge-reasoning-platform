from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from pyshacl import validate as shacl_validate
from rdflib import Dataset, Graph, RDF, SH, SKOS, URIRef

from service.dmn_engine import DMNEscalationEngine
from service.graph_client import (
    BETA_CANARY_TOKENS,
    DEFAULT_DMN_PATH,
    DEFAULT_SHACL_PATH,
    DEFAULT_STORE_PATH,
    GRAPH_ALPHA,
    GRAPH_BETA,
    GRAPH_GLOBAL,
    GRAPH_RETIRED,
)
from service.schemas import ReadinessAuditReport, ReadinessCheck

ROOT = Path(__file__).resolve().parent.parent
ONTOLOGY_DIR = ROOT / "ontology"
QUERIES_DIR = ROOT / "queries"
ONTOLOGY_FILES = [
    "core.ttl",
    "alignment.ttl",
    "metamodel_punning.ttl",
    "taxonomy.skos.ttl",
]


def _merge_dataset(ds: Dataset) -> Graph:
    merged = Graph()
    for ctx in ds.graphs():
        for triple in ctx:
            merged.add(triple)
    return merged


def run_readiness_audit(
    store_path: Path | str = DEFAULT_STORE_PATH,
    shacl_path: Path | str = DEFAULT_SHACL_PATH,
    dmn_path: Path | str = DEFAULT_DMN_PATH,
    extra_graph: Graph | None = None,
    extra_target_graph_uri: str = GRAPH_ALPHA,
) -> ReadinessAuditReport:
    """Execute the AKRP AI Data Readiness Gate and return PASS or BLOCK_RELEASE."""
    checks: list[ReadinessCheck] = []
    store_p = Path(store_path)
    shacl_p = Path(shacl_path)
    dmn_p = Path(dmn_path)

    # GATE-01: Modular ontology parsing.
    ont_errors: list[str] = []
    ont_triples = 0
    for fname in ONTOLOGY_FILES:
        fpath = ONTOLOGY_DIR / fname
        if not fpath.exists():
            ont_errors.append(f"missing {fname}")
            continue
        try:
            g = Graph().parse(str(fpath), format="turtle")
            ont_triples += len(g)
        except Exception as exc:
            ont_errors.append(f"{fname}: {exc}")
    checks.append(
        ReadinessCheck(
            check_id="GATE-01",
            description="All 4 modular OWL 2 / SKOS ontology files parse cleanly.",
            passed=len(ont_errors) == 0,
            details=(
                f"Parsed {len(ONTOLOGY_FILES)} modules ({ont_triples} raw triples)."
                if not ont_errors
                else f"Errors: {'; '.join(ont_errors)}"
            ),
        )
    )

    # GATE-02: Named-graph partitioning completeness.
    ds = Dataset(default_union=False)
    ds.parse(str(store_p), format="nquads")
    if extra_graph is not None:
        target = ds.graph(URIRef(extra_target_graph_uri))
        for triple in extra_graph:
            target.add(triple)

    graph_counts = {
        g_uri: len(ds.graph(URIRef(g_uri)))
        for g_uri in (GRAPH_GLOBAL, GRAPH_ALPHA, GRAPH_BETA, GRAPH_RETIRED)
    }
    all_populated = all(c > 0 for c in graph_counts.values())
    checks.append(
        ReadinessCheck(
            check_id="GATE-02",
            description="All 4 named graphs (global, alpha, beta, retired) are populated.",
            passed=all_populated,
            details=", ".join(f"{k.replace('urn:akrp:graph:', '')}={v}" for k, v in graph_counts.items()),
        )
    )

    # GATE-03: SHACL validation (SH-01 to SH-12).
    merged = _merge_dataset(ds)
    shapes = Graph().parse(str(shacl_p), format="turtle")
    shape_count = sum(1 for _ in shapes.subjects(RDF.type, SH.NodeShape))
    conforms, rep_g, _ = shacl_validate(
        data_graph=merged,
        shacl_graph=shapes,
        inference="rdfs",
        advanced=True,
        abort_on_first=False,
    )
    shacl_msgs = [str(m) for m in rep_g.objects(None, SH.resultMessage)]
    checks.append(
        ReadinessCheck(
            check_id="GATE-03",
            description="SHACL closed-world validation (SH-01 to SH-12) conforms with zero violations.",
            passed=bool(conforms),
            details=(
                f"{shape_count} NodeShapes validated; conforms=True."
                if conforms
                else f"conforms=False ({len(shacl_msgs)} violation(s)): {shacl_msgs[:3]}"
            ),
        )
    )

    # GATE-04: Cross-tenant isolation (CQ-02 canary audit + CQ-03 cross-reference audit).
    cq02_path = QUERIES_DIR / "01_tenant_isolation" / "cq_02_alpha_zero_beta_canary_leak.rq"
    cq03_path = QUERIES_DIR / "01_tenant_isolation" / "cq_03_cross_tenant_reference_audit.rq"
    cq02_rows = list(ds.query(cq02_path.read_text(encoding="utf-8"))) if cq02_path.exists() else []
    cq03_rows = list(ds.query(cq03_path.read_text(encoding="utf-8"))) if cq03_path.exists() else []

    # Secondary direct string scan across global + alpha graphs.
    direct_leaks = 0
    for g_uri in (GRAPH_GLOBAL, GRAPH_ALPHA):
        for _, _, o in ds.graph(URIRef(g_uri)):
            if any(tok in str(o) for tok in BETA_CANARY_TOKENS):
                direct_leaks += 1

    iso_ok = (len(cq02_rows) == 0) and (len(cq03_rows) == 0) and (direct_leaks == 0)
    checks.append(
        ReadinessCheck(
            check_id="GATE-04",
            description="Zero cross-tenant canary leaks or cross-graph references between Alpha and Beta.",
            passed=iso_ok,
            details=f"cq_02_rows={len(cq02_rows)}, cq_03_rows={len(cq03_rows)}, direct_leaks={direct_leaks}.",
        )
    )

    # GATE-05: Zero claims missing PROV-O provenance (CQ-20).
    cq20_path = QUERIES_DIR / "04_provenance_explainability" / "cq_20_claims_missing_provenance.rq"
    cq20_rows = list(ds.query(cq20_path.read_text(encoding="utf-8"))) if cq20_path.exists() else []
    checks.append(
        ReadinessCheck(
            check_id="GATE-05",
            description="Every committed AgentClaim carries PROV-O provenance (CQ-20 = 0 rows).",
            passed=len(cq20_rows) == 0,
            details=f"cq_20_rows={len(cq20_rows)}.",
        )
    )

    # GATE-06: Zero active references to retired graph (CQ-23).
    cq23_path = QUERIES_DIR / "05_lifecycle_metrics" / "cq_23_retired_graph_references_audit.rq"
    cq23_rows = list(ds.query(cq23_path.read_text(encoding="utf-8"))) if cq23_path.exists() else []
    checks.append(
        ReadinessCheck(
            check_id="GATE-06",
            description="Zero active rules, claims, or observations reference retired:v1.0 (CQ-23 = 0 rows).",
            passed=len(cq23_rows) == 0,
            details=f"cq_23_rows={len(cq23_rows)}.",
        )
    )

    # GATE-07: DMN 1.3 escalation policy valid.
    try:
        engine = DMNEscalationEngine(dmn_p)
        dmn_ok = (engine.hit_policy == "FIRST") and (len(engine.rules) == 6)
        dmn_detail = f"hitPolicy={engine.hit_policy}, rules={len(engine.rules)}."
    except Exception as exc:
        dmn_ok = False
        dmn_detail = f"DMN load error: {exc}"
    checks.append(
        ReadinessCheck(
            check_id="GATE-07",
            description="DMN 1.3 escalation table valid (Hit Policy: FIRST, 6 priority rules).",
            passed=dmn_ok,
            details=dmn_detail,
        )
    )

    # GATE-08: SKOS canonical terminology coverage.
    skos_concepts = sum(1 for _ in ds.graph(URIRef(GRAPH_GLOBAL)).subjects(RDF.type, SKOS.Concept))
    checks.append(
        ReadinessCheck(
            check_id="GATE-08",
            description="SKOS taxonomy contains canonical concepts across jurisdictions, statuses, and metrics.",
            passed=skos_concepts >= 17,
            details=f"skos_concepts={skos_concepts}.",
        )
    )

    status = "PASS" if all(c.passed for c in checks) else "BLOCK_RELEASE"
    return ReadinessAuditReport(
        status=status,
        generated_at=datetime.now(timezone.utc),
        checks=checks,
        summary={
            "total_quads": len(ds),
            "unique_triples": len(merged),
            "graph_counts": graph_counts,
            "shacl_shapes": shape_count,
            "skos_concepts": skos_concepts,
            "passed_checks": sum(1 for c in checks if c.passed),
            "total_checks": len(checks),
        },
    )


def render_readiness_markdown(report: ReadinessAuditReport) -> str:
    lines = [
        "# AI Data Readiness Audit Report",
        "",
        f"- **Gate Status:** `{report.status}`",
        f"- **Generated At:** `{report.generated_at.isoformat()}`",
        f"- **Checks Passed:** `{report.summary.get('passed_checks', 0)}/{report.summary.get('total_checks', len(report.checks))}`",
        f"- **Total Quads:** `{report.summary.get('total_quads', 0)}`",
        f"- **SHACL Shapes:** `{report.summary.get('shacl_shapes', 0)}`",
        "",
        "| Check ID | Result | Description | Details |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for c in report.checks:
        lines.append(f"| `{c.check_id}` | `{'PASS' if c.passed else 'FAIL'}` | {c.description} | {c.details} |")
    lines.append("")
    return "\n".join(lines)


def write_readiness_report(report: ReadinessAuditReport, output_path: Path | str) -> Path:
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_readiness_markdown(report), encoding="utf-8")
    return out