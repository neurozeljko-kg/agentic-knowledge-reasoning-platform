from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from pyshacl import validate as shacl_validate
from rdflib import Dataset, Graph, Literal, Namespace, RDF, RDFS, SH, URIRef, XSD

ROOT = Path(__file__).resolve().parent.parent
ONTOLOGY_DIR = ROOT / "ontology"
RAW_DIR = ROOT / "data" / "raw"
GRAPHS_DIR = ROOT / "data" / "graphs"
NQ_OUTPUT = GRAPHS_DIR / "enterprise_store.nq"
SHACL_FILE = ROOT / "rules" / "shapes.shacl.ttl"

AKRP_NS = "https://neurozeljko.github.io/agentic-knowledge-reasoning-platform/ontology#"
GIST_NS = "https://w3id.org/semanticarts/ns/ontology/gist/"
PROV_NS = "http://www.w3.org/ns/prov#"
DCTERMS_NS = "http://purl.org/dc/terms/"

AKRP = Namespace(AKRP_NS)
GIST = Namespace(GIST_NS)
PROV = Namespace(PROV_NS)
DCTERMS = Namespace(DCTERMS_NS)

GRAPH_GLOBAL = URIRef("urn:akrp:graph:global:v2.0")
GRAPH_ALPHA = URIRef("urn:akrp:graph:tenant:alpha:v1.2")
GRAPH_BETA = URIRef("urn:akrp:graph:tenant:beta:v1.0")
GRAPH_RETIRED = URIRef("urn:akrp:graph:retired:v1.0")

SCOPE_MAP = {
    "global": GRAPH_GLOBAL,
    "alpha": GRAPH_ALPHA,
    "beta": GRAPH_BETA,
    "retired": GRAPH_RETIRED,
}

ONTOLOGY_FILES = [
    "core.ttl",
    "alignment.ttl",
    "metamodel_punning.ttl",
    "taxonomy.skos.ttl",
]


def resolve_graph_uri(scope: str, status_id: str = "", declared_graph: str = "") -> URIRef:
    expected = GRAPH_RETIRED if (status_id == "Status_Retired" or scope == "retired") else SCOPE_MAP.get(scope)
    if expected is None:
        raise ValueError(f"Unknown tenant_scope '{scope}'. Expected one of {sorted(SCOPE_MAP)}.")
    if declared_graph and declared_graph.strip() != str(expected):
        raise ValueError(
            f"target_graph mismatch for scope='{scope}', status='{status_id}': "
            f"declared '{declared_graph}', expected '{expected}'."
        )
    return expected


def add_opt_iri(g: Graph, s: URIRef, p: URIRef, value: str) -> None:
    raw = (value or "").strip()
    if not raw:
        return
    if raw.startswith(("http://", "https://", "urn:")):
        g.add((s, p, URIRef(raw)))
    else:
        g.add((s, p, AKRP[raw]))


def add_opt_lit(
    g: Graph,
    s: URIRef,
    p: URIRef,
    value: str,
    datatype: URIRef | None = None,
    lang: str | None = None,
) -> None:
    raw = (value or "").strip()
    if not raw:
        return
    if lang:
        g.add((s, p, Literal(raw, lang=lang)))
    else:
        g.add((s, p, Literal(raw, datatype=datatype)))


def build_store() -> tuple[Dataset, Graph]:
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)
    ds = Dataset(default_union=False)

    g_global = ds.graph(GRAPH_GLOBAL)
    g_alpha = ds.graph(GRAPH_ALPHA)
    g_beta = ds.graph(GRAPH_BETA)
    g_retired = ds.graph(GRAPH_RETIRED)

    # 1. Load ontology modules into global v2.0 graph.
    for filename in ONTOLOGY_FILES:
        mod_path = ONTOLOGY_DIR / filename
        if not mod_path.exists():
            raise FileNotFoundError(f"Missing ontology module: {mod_path}")
        g_global.parse(str(mod_path), format="turtle")

    # 2. Load global_policies.csv (Retired routed to urn:akrp:graph:retired:v1.0).
    with (RAW_DIR / "global_policies.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            g_uri = resolve_graph_uri("global", row["status_id"], row["target_graph"])
            target = ds.graph(g_uri)
            rule_uri = AKRP[row["rule_iri_id"]]
            add_opt_iri(target, rule_uri, RDF.type, row["owl_class"])
            add_opt_iri(target, rule_uri, RDF.type, row["domain_class"])
            target.add((rule_uri, RDF.type, PROV.Entity))
            add_opt_lit(target, rule_uri, RDFS.label, row["label_en"], lang="en")
            add_opt_lit(target, rule_uri, AKRP.ruleId, row["rule_id"], datatype=XSD.string)
            add_opt_lit(target, rule_uri, AKRP.ruleText, row["rule_text"], datatype=XSD.string)
            add_opt_lit(target, rule_uri, AKRP.versionString, row["version_string"], datatype=XSD.string)
            add_opt_iri(target, rule_uri, AKRP.appliesToJurisdiction, row["jurisdiction_id"])
            add_opt_iri(target, rule_uri, AKRP.appliesToWorkflow, row["workflow_id"])
            add_opt_iri(target, rule_uri, AKRP.hasLifecycleStatus, row["status_id"])
            add_opt_iri(target, rule_uri, AKRP.hasDataSteward, row["steward_id"])
            add_opt_iri(target, rule_uri, DCTERMS.creator, row["creator_id"])
            if row["creator_id"].strip():
                g_global.add((AKRP[row["creator_id"].strip()], RDF.type, PROV.Agent))
            add_opt_lit(target, rule_uri, AKRP.validFrom, row["valid_from"], datatype=XSD.date)
            add_opt_lit(target, rule_uri, AKRP.validTo, row["valid_to"], datatype=XSD.date)
            add_opt_lit(target, rule_uri, AKRP.recordedAt, row["recorded_at"], datatype=XSD.dateTime)
            add_opt_lit(target, rule_uri, AKRP.retiredAt, row["retired_at"], datatype=XSD.dateTime)
            add_opt_lit(target, rule_uri, AKRP.reviewDueDate, row["review_due_date"], datatype=XSD.date)

            cit_id = (row["citation_iri_id"] or "").strip()
            if cit_id:
                cit_uri = AKRP[cit_id]
                target.add((cit_uri, RDF.type, AKRP.CitationSpan))
                add_opt_lit(target, cit_uri, AKRP.sourceDocumentURI, row["source_doc_uri"], datatype=XSD.anyURI)
                add_opt_lit(target, cit_uri, AKRP.sectionReference, row["section_ref"], datatype=XSD.string)

    # 3. Load tenant_conventions.csv into Alpha / Beta named graphs.
    with (RAW_DIR / "tenant_conventions.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            g_uri = resolve_graph_uri(row["tenant_scope"], row["status_id"], row["target_graph"])
            target = ds.graph(g_uri)

            tenant_uri = AKRP[row["tenant_id"]]
            target.add((tenant_uri, RDF.type, AKRP.Tenant))
            add_opt_lit(target, tenant_uri, RDFS.label, row["tenant_label"], lang="en")

            rule_uri = AKRP[row["rule_iri_id"]]
            target.add((rule_uri, RDF.type, AKRP.TenantConvention))
            target.add((rule_uri, RDF.type, PROV.Entity))
            add_opt_iri(target, rule_uri, RDF.type, row["domain_class"])
            add_opt_lit(target, rule_uri, RDFS.label, row["label_en"], lang="en")
            add_opt_lit(target, rule_uri, AKRP.ruleId, row["rule_id"], datatype=XSD.string)
            add_opt_lit(target, rule_uri, AKRP.ruleText, row["rule_text"], datatype=XSD.string)
            add_opt_lit(target, rule_uri, AKRP.versionString, row["version_string"], datatype=XSD.string)
            add_opt_iri(target, rule_uri, AKRP.scopedToTenant, row["tenant_id"])
            add_opt_iri(target, rule_uri, AKRP.appliesToJurisdiction, row["jurisdiction_id"])
            add_opt_iri(target, rule_uri, AKRP.appliesToWorkflow, row["workflow_id"])
            add_opt_iri(target, rule_uri, AKRP.hasLifecycleStatus, row["status_id"])
            add_opt_iri(target, rule_uri, AKRP.hasDataSteward, row["steward_id"])
            add_opt_iri(target, rule_uri, DCTERMS.creator, row["creator_id"])
            if row["creator_id"].strip():
                target.add((AKRP[row["creator_id"].strip()], RDF.type, PROV.Agent))
            add_opt_lit(target, rule_uri, AKRP.validFrom, row["valid_from"], datatype=XSD.date)
            add_opt_lit(target, rule_uri, AKRP.validTo, row["valid_to"], datatype=XSD.date)
            add_opt_lit(target, rule_uri, AKRP.recordedAt, row["recorded_at"], datatype=XSD.dateTime)
            add_opt_lit(target, rule_uri, AKRP.reviewDueDate, row["review_due_date"], datatype=XSD.date)
            add_opt_iri(target, rule_uri, AKRP.overridesRule, row["overrides_rule_id"])
            add_opt_iri(target, rule_uri, AKRP.conflictsWith, row["conflicts_with_rule_id"])
            add_opt_lit(target, rule_uri, AKRP.sensitivityLevel, row["sensitivity_tag"], datatype=XSD.string)

    # 4. Load metric_catalog.json.
    metrics_data = json.loads((RAW_DIR / "metric_catalog.json").read_text(encoding="utf-8"))
    for u in metrics_data["units"]:
        u_uri = AKRP[u["unit_id"]]
        g_global.add((u_uri, RDF.type, AKRP.UnitOfMeasure))
        g_global.add((u_uri, RDF.type, GIST.UnitOfMeasure))
        add_opt_lit(g_global, u_uri, RDFS.label, u["label_en"], lang="en")

    for m in metrics_data["metrics"]:
        g_uri = resolve_graph_uri(m["tenant_scope"], m["status_id"], m["target_graph"])
        target = ds.graph(g_uri)
        m_uri = AKRP[m["metric_id"]]
        target.add((m_uri, RDF.type, AKRP.MetricDefinition))
        target.add((m_uri, RDF.type, PROV.Entity))
        add_opt_iri(target, m_uri, RDF.type, m["domain_class"])
        add_opt_lit(target, m_uri, RDFS.label, m["label_en"], lang="en")
        add_opt_lit(target, m_uri, AKRP.metricFormula, m["formula"], datatype=XSD.string)
        add_opt_lit(target, m_uri, AKRP.versionString, m["version_string"], datatype=XSD.string)
        add_opt_iri(target, m_uri, AKRP.hasCanonicalConcept, m["concept_id"])
        add_opt_iri(target, m_uri, AKRP.expectedUnit, m["expected_unit_id"])
        add_opt_iri(target, m_uri, AKRP.hasLifecycleStatus, m["status_id"])
        add_opt_iri(target, m_uri, AKRP.hasDataSteward, m["steward_id"])
        add_opt_iri(target, m_uri, DCTERMS.creator, m["creator_id"])
        if m["creator_id"].strip():
            target.add((AKRP[m["creator_id"].strip()], RDF.type, PROV.Agent))
        add_opt_lit(target, m_uri, AKRP.validFrom, m["valid_from"], datatype=XSD.date)
        add_opt_lit(target, m_uri, AKRP.validTo, m["valid_to"], datatype=XSD.date)
        add_opt_lit(target, m_uri, AKRP.recordedAt, m["recorded_at"], datatype=XSD.dateTime)
        add_opt_lit(target, m_uri, AKRP.retiredAt, m["retired_at"], datatype=XSD.dateTime)
        add_opt_lit(target, m_uri, AKRP.reviewDueDate, m["review_due_date"], datatype=XSD.date)

    for obs in metrics_data["observations"]:
        g_uri = resolve_graph_uri(obs["tenant_scope"], "", obs["target_graph"])
        target = ds.graph(g_uri)
        o_uri = AKRP[obs["obs_id"]]
        target.add((o_uri, RDF.type, AKRP.MetricObservation))
        add_opt_iri(target, o_uri, AKRP.observesMetric, obs["metric_id"])
        add_opt_iri(target, o_uri, AKRP.hasUnit, obs["unit_id"])
        add_opt_lit(target, o_uri, AKRP.numericValue, obs["numeric_value"], datatype=XSD.decimal)
        add_opt_lit(target, o_uri, AKRP.periodStart, obs["period_start"], datatype=XSD.date)
        add_opt_lit(target, o_uri, AKRP.periodEnd, obs["period_end"], datatype=XSD.date)

    # 5. Load agent_action_log.json (committed records only; simulated_requests kept for API/eval).
    log_data = json.loads((RAW_DIR / "agent_action_log.json").read_text(encoding="utf-8"))
    for wf in log_data["workflows"]:
        wf_uri = AKRP[wf["workflow_id"]]
        g_global.add((wf_uri, RDF.type, AKRP.WorkflowContext))
        add_opt_lit(g_global, wf_uri, RDFS.label, wf["label_en"], lang="en")

    for r in log_data["roles"]:
        r_uri = AKRP[r["role_id"]]
        g_global.add((r_uri, RDF.type, AKRP.ApproverRole))
        add_opt_lit(g_global, r_uri, RDFS.label, r["label_en"], lang="en")
        add_opt_iri(g_global, r_uri, AKRP.delegatesAuthorityTo, r["delegates_to_role_id"])

    for ag in log_data["ai_agents"]:
        target = ds.graph(resolve_graph_uri(ag["tenant_scope"], "", ag["target_graph"]))
        ag_uri = AKRP[ag["agent_id"]]
        target.add((ag_uri, RDF.type, AKRP.AIAgent))
        target.add((ag_uri, RDF.type, PROV.Agent))
        add_opt_lit(target, ag_uri, RDFS.label, ag["label_en"], lang="en")
        add_opt_iri(target, ag_uri, AKRP.actsUnderRole, ag["role_id"])

    for ap in log_data["human_approvers"]:
        target = ds.graph(resolve_graph_uri(ap["tenant_scope"], "", ap["target_graph"]))
        ap_uri = AKRP[ap["approver_id"]]
        target.add((ap_uri, RDF.type, AKRP.AuthorizedApprover))
        target.add((ap_uri, RDF.type, PROV.Agent))
        add_opt_lit(target, ap_uri, RDFS.label, ap["label_en"], lang="en")
        add_opt_iri(target, ap_uri, AKRP.actsUnderRole, ap["role_id"])

    for cit in log_data.get("extra_citations", []):
        target = ds.graph(resolve_graph_uri(cit["tenant_scope"], "", cit["target_graph"]))
        c_uri = AKRP[cit["citation_iri_id"]]
        target.add((c_uri, RDF.type, AKRP.CitationSpan))
        add_opt_lit(target, c_uri, AKRP.sourceDocumentURI, cit["source_doc_uri"], datatype=XSD.anyURI)
        add_opt_lit(target, c_uri, AKRP.sectionReference, cit["section_ref"], datatype=XSD.string)

    for ev in log_data["approval_events"]:
        target = ds.graph(resolve_graph_uri(ev["tenant_scope"], "", ev["target_graph"]))
        ev_uri = AKRP[ev["approval_id"]]
        target.add((ev_uri, RDF.type, AKRP.ApprovalEvent))
        add_opt_iri(target, ev_uri, AKRP.performedBy, ev["performed_by_id"])
        add_opt_lit(target, ev_uri, AKRP.approvalTimestamp, ev["approval_timestamp"], datatype=XSD.dateTime)

    for act in log_data["actions"]:
        target = ds.graph(resolve_graph_uri(act["tenant_scope"], "", act["target_graph"]))
        a_uri = AKRP[act["action_id"]]
        target.add((a_uri, RDF.type, AKRP.AgentAction))
        target.add((a_uri, RDF.type, PROV.Activity))
        add_opt_lit(target, a_uri, RDFS.label, act["label_en"], lang="en")
        add_opt_lit(target, a_uri, AKRP.actionType, act["action_type"], datatype=XSD.string)
        add_opt_lit(target, a_uri, AKRP.monetaryImpact, act["monetary_impact"], datatype=XSD.decimal)
        add_opt_lit(target, a_uri, AKRP.actionCurrency, act["action_currency"], datatype=XSD.string)
        add_opt_iri(target, a_uri, AKRP.initiatedBy, act["initiated_by_id"])
        add_opt_iri(target, a_uri, PROV.wasAssociatedWith, act["initiated_by_id"])
        add_opt_iri(target, a_uri, AKRP.actionForTenant, act["tenant_id"])
        add_opt_iri(target, a_uri, AKRP.hasApprovalEvent, act["approval_event_id"])
        add_opt_iri(target, a_uri, AKRP.approvedBy, act["approved_by_id"])

    for asr in log_data["assertions"]:
        target = ds.graph(resolve_graph_uri(asr["tenant_scope"], "", asr["target_graph"]))
        s_uri = AKRP[asr["assertion_id"]]
        add_opt_iri(target, s_uri, RDF.type, asr["owl_class"])
        target.add((s_uri, RDF.type, PROV.Entity))
        add_opt_lit(target, s_uri, RDFS.label, asr["label_en"], lang="en")
        add_opt_lit(target, s_uri, AKRP.confidenceScore, asr["confidence_score"], datatype=XSD.decimal)
        rev_raw = (asr["requires_human_review"] or "").strip().lower()
        if rev_raw in {"true", "false"}:
            target.add((s_uri, AKRP.requiresHumanReview, Literal(rev_raw == "true", datatype=XSD.boolean)))
        add_opt_lit(target, s_uri, AKRP.hasGeneratedAt, asr["has_generated_at"], datatype=XSD.dateTime)
        add_opt_lit(target, s_uri, PROV.generatedAtTime, asr["has_generated_at"], datatype=XSD.dateTime)
        add_opt_iri(target, s_uri, AKRP.groundedByRule, asr["grounded_by_rule_id"])
        add_opt_iri(target, s_uri, AKRP.groundedByMetric, asr["grounded_by_metric_id"])
        add_opt_iri(target, s_uri, AKRP.derivedFromEvidence, asr["derived_from_evidence_id"])
        add_opt_iri(target, s_uri, PROV.wasDerivedFrom, asr["derived_from_evidence_id"])
        add_opt_iri(target, s_uri, AKRP.hasCitation, asr["citation_iri_id"])

    for c in log_data["conflicts"]:
        target = ds.graph(resolve_graph_uri(c["tenant_scope"], "", c["target_graph"]))
        c_uri = AKRP[c["conflict_id"]]
        target.add((c_uri, RDF.type, AKRP.ConflictRecord))
        add_opt_iri(target, c_uri, AKRP.involvesRule, c["rule_a_id"])
        add_opt_iri(target, c_uri, AKRP.involvesRule, c["rule_b_id"])
        add_opt_lit(target, c_uri, AKRP.conflictReason, c["conflict_reason"], datatype=XSD.string)
        add_opt_lit(target, c_uri, AKRP.resolutionOutcome, c["resolution_outcome"], datatype=XSD.string)

    # 6. Serialize N-Quads dataset.
    ds.serialize(destination=str(NQ_OUTPUT), format="nquads")

    merged = Graph()
    for g in (g_global, g_alpha, g_beta, g_retired):
        for triple in g:
            merged.add(triple)

    print("=== ENTERPRISE N-QUADS STORE SUMMARY ===")
    print(f"  {GRAPH_GLOBAL} : {len(g_global)} triples")
    print(f"  {GRAPH_ALPHA} : {len(g_alpha)} triples")
    print(f"  {GRAPH_BETA} : {len(g_beta)} triples")
    print(f"  {GRAPH_RETIRED} : {len(g_retired)} triples")
    print(f"  Total quads serialized               : {len(ds)} -> {NQ_OUTPUT.relative_to(ROOT)}")
    print(f"  Merged unique triples (for SHACL)    : {len(merged)}")

    return ds, merged


def validate_store(merged: Graph) -> int:
    if not SHACL_FILE.exists():
        print(f"[ERROR] SHACL file missing: {SHACL_FILE}")
        return 1

    shapes = Graph().parse(str(SHACL_FILE), format="turtle")
    shape_count = sum(1 for _ in shapes.subjects(RDF.type, SH.NodeShape))
    conforms, _, report_text = shacl_validate(
        data_graph=merged,
        shacl_graph=shapes,
        inference="rdfs",
        advanced=True,
        abort_on_first=False,
    )
    print(f"\n=== SHACL VALIDATION ({shape_count} NodeShapes: SH-01 to SH-12) ===")
    print(f"  enterprise_store.nq conforms: {conforms}")
    if not conforms:
        print(report_text)
        return 1
    return 0


if __name__ == "__main__":
    _, merged_graph = build_store()
    sys.exit(validate_store(merged_graph))