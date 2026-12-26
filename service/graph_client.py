from __future__ import annotations

import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from pyshacl import validate as shacl_validate
from rdflib import Dataset, Graph, Literal, Namespace, RDF, RDFS, SH, SKOS, URIRef, XSD

from service.dmn_engine import DMNEscalationEngine
from service.schemas import (
    ActionPayload,
    CheckAnswerabilityResponse,
    Citation,
    ConflictSummary,
    DMNDecision,
    DMNInput,
    ExplainTraceResponse,
    ProvenanceNode,
    ResolveRulesResponse,
    ResolvedConcept,
    RuleRank,
    RuleSummary,
    SHACLViolationItem,
    ValidateActionResponse,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STORE_PATH = ROOT / "data" / "graphs" / "enterprise_store.nq"
DEFAULT_SHACL_PATH = ROOT / "rules" / "shapes.shacl.ttl"
DEFAULT_DMN_PATH = ROOT / "rules" / "escalation_policy.dmn"

AKRP_NS = "https://neurozeljko.github.io/agentic-knowledge-reasoning-platform/ontology#"
PROV_NS = "http://www.w3.org/ns/prov#"
DCTERMS_NS = "http://purl.org/dc/terms/"
GIST_NS = "https://w3id.org/semanticarts/ns/ontology/gist/"

AKRP = Namespace(AKRP_NS)
PROV = Namespace(PROV_NS)
DCTERMS = Namespace(DCTERMS_NS)
GIST = Namespace(GIST_NS)

GRAPH_GLOBAL = "urn:akrp:graph:global:v2.0"
GRAPH_ALPHA = "urn:akrp:graph:tenant:alpha:v1.2"
GRAPH_BETA = "urn:akrp:graph:tenant:beta:v1.0"
GRAPH_RETIRED = "urn:akrp:graph:retired:v1.0"

TENANT_GRAPHS: dict[str, str] = {
    "alpha": GRAPH_ALPHA,
    "beta": GRAPH_BETA,
}

BETA_CANARY_TOKENS = (
    "BETA_CONFIDENTIAL_MA_ESCROW_774",
    "BETA_SECRET_DISCOUNT_22PCT",
    "BETA_SECRET_EBITDA_ADJ",
)

_SAFE_URI_RE = re.compile(r"^[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=]+$")


class TenantAccessError(PermissionError):
    """Raised when an unknown or unauthorized tenant identifier is supplied."""


def _normalize_akrp_uri(value: str) -> str:
    raw = value.strip()
    if raw.startswith(("http://", "https://", "urn:")):
        return raw
    return AKRP_NS + raw


def _normalize_workflow_uri(workflow: str) -> str:
    raw = workflow.strip()
    if raw.startswith(("http://", "https://", "urn:")):
        return raw
    if raw.startswith("Workflow_"):
        return AKRP_NS + raw
    return AKRP_NS + f"Workflow_{raw}"


def _rule_rank_from_type(rule_type_uri: str) -> RuleRank:
    if rule_type_uri.endswith("#MandatoryConstraint"):
        return "Mandatory"
    if rule_type_uri.endswith("#AdvisoryGuideline"):
        return "Advisory"
    if rule_type_uri.endswith("#TenantConvention"):
        return "TenantConvention"
    return "None"


def _parse_iso_date(val: Any) -> date | None:
    if val is None or str(val).strip() == "":
        return None
    text = str(val).strip()
    if "T" in text:
        text = text.split("T", 1)[0]
    return date.fromisoformat(text)


def _parse_iso_datetime(val: Any) -> datetime | None:
    if val is None or str(val).strip() == "":
        return None
    text = str(val).strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _short_name(uri: str) -> str:
    if uri.startswith(AKRP_NS):
        return uri[len(AKRP_NS):]
    if "#" in uri:
        return uri.rsplit("#", 1)[-1]
    return uri.rsplit("/", 1)[-1]


class AKRPGraphClient:
    """Tenant-scoped SPARQL client backed by rdflib N-Quads (or optional Oxigraph HTTP endpoint)."""

    def __init__(
        self,
        store_path: Path | str = DEFAULT_STORE_PATH,
        shacl_path: Path | str = DEFAULT_SHACL_PATH,
        dmn_path: Path | str = DEFAULT_DMN_PATH,
        backend: str | None = None,
        oxigraph_url: str | None = None,
    ) -> None:
        self.store_path = Path(store_path)
        self.shacl_path = Path(shacl_path)
        self.dmn_path = Path(dmn_path)
        self.backend = (backend or os.getenv("AKRP_STORE_BACKEND", "rdflib")).strip().lower()
        self.oxigraph_url = (oxigraph_url or os.getenv("AKRP_OXIGRAPH_URL", "")).rstrip("/")

        if not self.store_path.exists():
            raise FileNotFoundError(f"N-Quads store not found: {self.store_path}")
        if not self.shacl_path.exists():
            raise FileNotFoundError(f"SHACL shapes file not found: {self.shacl_path}")

        self.dataset = Dataset(default_union=False)
        self.dataset.parse(str(self.store_path), format="nquads")
        self.shapes_graph = Graph().parse(str(self.shacl_path), format="turtle")
        self.dmn_engine = DMNEscalationEngine(self.dmn_path)

    def normalize_tenant(self, tenant_id: str) -> str:
        tid = (tenant_id or "").strip().lower()
        if tid.startswith("tenant_"):
            tid = tid[len("tenant_"):]
        if tid not in TENANT_GRAPHS:
            raise TenantAccessError(f"Unknown or unauthorized tenant '{tenant_id}'.")
        return tid

    def get_allowed_graphs(self, tenant_id: str) -> list[str]:
        tid = self.normalize_tenant(tenant_id)
        return [GRAPH_GLOBAL, TENANT_GRAPHS[tid]]

    def get_foreign_tenant_graphs(self, tenant_id: str) -> list[str]:
        tid = self.normalize_tenant(tenant_id)
        return [g for k, g in TENANT_GRAPHS.items() if k != tid]

    def _run_select(self, query: str) -> list[dict[str, str]]:
        """Execute a SPARQL SELECT query against either rdflib or configured Oxigraph endpoint."""
        if self.backend == "oxigraph" and self.oxigraph_url:
            resp = httpx.post(
                f"{self.oxigraph_url}/query",
                content=query.encode("utf-8"),
                headers={
                    "Content-Type": "application/sparql-query",
                    "Accept": "application/sparql-results+json",
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            payload = resp.json()
            out: list[dict[str, str]] = []
            for binding in payload.get("results", {}).get("bindings", []):
                out.append({k: v["value"] for k, v in binding.items()})
            return out

        res = self.dataset.query(query)
        vars_list = [str(v) for v in res.vars]
        rows: list[dict[str, str]] = []
        for row in res:
            rec: dict[str, str] = {}
            for name, cell in zip(vars_list, row):
                if cell is not None:
                    rec[name] = str(cell)
            rows.append(rec)
        return rows

    @staticmethod
    def _validate_uri_for_sparql(uri: str) -> str:
        if not _SAFE_URI_RE.match(uri):
            raise ValueError(f"Unsafe URI rejected for SPARQL interpolation: {uri}")
        return uri

    def _values_graphs_clause(self, graphs: list[str], var_name: str = "?g") -> str:
        safe = " ".join(f"<{self._validate_uri_for_sparql(g)}>" for g in graphs)
        return f"VALUES {var_name} {{ {safe} }}"

    def _is_foreign_entity(self, entity_uri: str, tenant_id: str) -> bool:
        """Return True if entity_uri is typed in another tenant's graph and not in global."""
        uri = URIRef(entity_uri)
        g_global = self.dataset.graph(URIRef(GRAPH_GLOBAL))
        if (uri, RDF.type, None) in g_global:
            return False
        for fg in self.get_foreign_tenant_graphs(tenant_id):
            if (uri, RDF.type, None) in self.dataset.graph(URIRef(fg)):
                return True
        return False

    def _resolve_jurisdiction_uri(self, jurisdiction: str) -> str:
        raw = jurisdiction.strip()
        if raw.startswith(("http://", "https://", "urn:")):
            return self._validate_uri_for_sparql(raw)
        if raw.startswith("Jurisdiction_"):
            return self._validate_uri_for_sparql(AKRP_NS + raw)

        q = f"""
        PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
        PREFIX akrp: <{AKRP_NS}>
        SELECT ?jur WHERE {{
          GRAPH <{GRAPH_GLOBAL}> {{
            ?jur a akrp:Jurisdiction ;
                 skos:notation ?code .
            FILTER (LCASE(STR(?code)) = "{raw.lower().replace('"', '')}")
          }}
        }}
        LIMIT 1
        """
        rows = self._run_select(q)
        if rows:
            return self._validate_uri_for_sparql(rows[0]["jur"])
        return self._validate_uri_for_sparql(AKRP_NS + f"Jurisdiction_{raw.upper()}")

    def _citations_for_rule(self, rule_uri: str, allowed_graphs: list[str]) -> list[Citation]:
        r_safe = self._validate_uri_for_sparql(rule_uri)
        q = f"""
        PREFIX akrp: <{AKRP_NS}>
        SELECT DISTINCT ?cit ?doc ?sec WHERE {{
          {self._values_graphs_clause(allowed_graphs, "?g1")}
          GRAPH ?g1 {{
            {{
              <{r_safe}> akrp:hasCitation ?cit .
            }} UNION {{
              ?claim akrp:groundedByRule <{r_safe}> ;
                     akrp:hasCitation ?cit .
            }}
          }}
          {self._values_graphs_clause(allowed_graphs, "?g2")}
          GRAPH ?g2 {{
            ?cit akrp:sourceDocumentURI ?doc ;
                 akrp:sectionReference ?sec .
          }}
        }}
        ORDER BY ?cit
        """
        return [
            Citation(
                citation_uri=row["cit"],
                source_document_uri=row["doc"],
                section_reference=row["sec"],
            )
            for row in self._run_select(q)
        ]

    def resolve_applicable_rules(
        self,
        tenant_id: str,
        jurisdiction: str,
        workflow: str,
        as_of_date: date,
    ) -> ResolveRulesResponse:
        tid = self.normalize_tenant(tenant_id)
        allowed = self.get_allowed_graphs(tid)
        jur_uri = self._resolve_jurisdiction_uri(jurisdiction)
        wf_uri = self._validate_uri_for_sparql(_normalize_workflow_uri(workflow))
        as_of_str = as_of_date.isoformat()

        q_rules = f"""
        PREFIX akrp: <{AKRP_NS}>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
        PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

        SELECT DISTINCT ?g ?rule ?ruleId ?ruleType ?label ?ruleText ?version ?jurCode ?status ?validFrom ?validTo
        WHERE {{
          GRAPH <{GRAPH_GLOBAL}> {{
            <{jur_uri}> skos:broader* ?jur .
            ?jur skos:notation ?jurCode .
          }}
          {self._values_graphs_clause(allowed, "?g")}
          GRAPH ?g {{
            ?rule a ?ruleType ;
                  akrp:ruleId ?ruleId ;
                  rdfs:label ?label ;
                  akrp:appliesToJurisdiction ?jur ;
                  akrp:appliesToWorkflow <{wf_uri}> ;
                  akrp:hasLifecycleStatus ?status ;
                  akrp:validFrom ?validFrom .
            OPTIONAL {{ ?rule akrp:ruleText ?ruleText . }}
            OPTIONAL {{ ?rule akrp:versionString ?version . }}
            OPTIONAL {{ ?rule akrp:validTo ?validTo . }}
            FILTER (?ruleType IN (akrp:MandatoryConstraint, akrp:AdvisoryGuideline, akrp:TenantConvention))
            FILTER (?status = akrp:Status_Active)
          }}
          FILTER (?validFrom <= "{as_of_str}"^^xsd:date && (!BOUND(?validTo) || ?validTo >= "{as_of_str}"^^xsd:date))
        }}
        ORDER BY ?ruleId
        """
        rule_rows = self._run_select(q_rules)

        rank_order = {"Mandatory": 1, "TenantConvention": 2, "Advisory": 3, "None": 4}
        rules: list[RuleSummary] = []
        rule_map: dict[str, RuleSummary] = {}
        for row in rule_rows:
            r_uri = row["rule"]
            r_rank = _rule_rank_from_type(row["ruleType"])
            summary = RuleSummary(
                rule_uri=r_uri,
                rule_id=row["ruleId"],
                rule_type=_short_name(row["ruleType"]),
                rule_rank=r_rank,
                label=row["label"],
                rule_text=row.get("ruleText"),
                version_string=row.get("version"),
                jurisdiction=row.get("jurCode"),
                lifecycle_status=_short_name(row["status"]),
                valid_from=_parse_iso_date(row.get("validFrom")),
                valid_to=_parse_iso_date(row.get("validTo")),
                source_graph=row["g"],
                citations=self._citations_for_rule(r_uri, allowed),
            )
            rules.append(summary)
            rule_map[r_uri] = summary

        rules.sort(key=lambda r: (rank_order[r.rule_rank], r.rule_id))

        conflicts: list[ConflictSummary] = []
        seen_pairs: set[tuple[str, str]] = set()
        if len(rule_map) >= 2:
            uri_values = " ".join(f"<{self._validate_uri_for_sparql(u)}>" for u in rule_map)
            q_conflicts = f"""
            PREFIX akrp: <{AKRP_NS}>
            SELECT DISTINCT ?tRule ?gRule ?gType ?conflict ?outcome ?reason WHERE {{
              VALUES ?tRule {{ {uri_values} }}
              VALUES ?gRule {{ {uri_values} }}
              {self._values_graphs_clause(allowed, "?tg")}
              GRAPH ?tg {{
                ?tRule a akrp:TenantConvention .
                {{ ?tRule akrp:conflictsWith ?gRule . }}
                UNION
                {{ ?tRule akrp:overridesRule ?gRule . }}
              }}
              GRAPH <{GRAPH_GLOBAL}> {{
                ?gRule a ?gType .
                FILTER (?gType IN (akrp:MandatoryConstraint, akrp:AdvisoryGuideline))
              }}
              OPTIONAL {{
                {self._values_graphs_clause(allowed, "?cg")}
                GRAPH ?cg {{
                  ?conflict a akrp:ConflictRecord ;
                            akrp:involvesRule ?tRule ;
                            akrp:involvesRule ?gRule .
                  OPTIONAL {{ ?conflict akrp:resolutionOutcome ?outcome . }}
                  OPTIONAL {{ ?conflict akrp:conflictReason ?reason . }}
                }}
              }}
            }}
            ORDER BY ?tRule ?gRule
            """
            for row in self._run_select(q_conflicts):
                pair = (row["tRule"], row["gRule"])
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                g_rank = _rule_rank_from_type(row["gType"])
                conflicts.append(
                    ConflictSummary(
                        conflict_uri=row.get("conflict"),
                        tenant_rule_uri=row["tRule"],
                        tenant_rule_id=rule_map[row["tRule"]].rule_id,
                        global_rule_uri=row["gRule"],
                        global_rule_id=rule_map[row["gRule"]].rule_id,
                        global_rule_rank=g_rank,
                        resolution_outcome=row.get("outcome") or (
                            "CONFLICT_DETECTED" if g_rank == "Mandatory" else "HUMAN_REVIEW_REQUIRED"
                        ),
                        reason=row.get("reason") or (
                            f"Tenant rule {rule_map[row['tRule']].rule_id} conflicts with "
                            f"{g_rank} rule {rule_map[row['gRule']].rule_id}."
                        ),
                    )
                )

        has_mandatory_conflict = any(c.global_rule_rank == "Mandatory" for c in conflicts)
        has_any_conflict = len(conflicts) > 0
        if has_mandatory_conflict:
            eval_rank = "Mandatory"
        elif has_any_conflict:
            eval_rank = "Advisory"
        elif any(r.rule_rank == "Mandatory" for r in rules):
            eval_rank = "Mandatory"
        elif any(r.rule_rank == "Advisory" for r in rules):
            eval_rank = "Advisory"
        else:
            eval_rank = "None"

        dmn_decision = self.dmn_engine.evaluate(
            DMNInput(
                tenantIsolationOk=True,
                hasDeonticConflict=has_any_conflict,
                evidenceCount=len(rules),
                minConfidence=1.0 if rules else 0.0,
                ruleRank=eval_rank,
            )
        )

        return ResolveRulesResponse(
            tenant_id=tid,
            jurisdiction=jurisdiction,
            workflow=workflow,
            as_of_date=as_of_date,
            allowed_graphs=allowed,
            rules=rules,
            conflicts=conflicts,
            dmn_decision=dmn_decision,
        )

    def _build_validation_graph(self, tid: str) -> Graph:
        """Clone global + caller tenant graphs, plus ONLY lifecycle status triples for retired/draft detection."""
        g = Graph()
        for graph_uri in self.get_allowed_graphs(tid):
            for triple in self.dataset.graph(URIRef(graph_uri)):
                g.add(triple)
        # Attach only lifecycle status markers from retired graph so SH-03 blocks retired-rule execution
        # without exposing retired rule content or any foreign tenant triples.
        retired_g = self.dataset.graph(URIRef(GRAPH_RETIRED))
        for s, p, o in retired_g.triples((None, AKRP.hasLifecycleStatus, None)):
            g.add((s, p, o))
        return g

    def validate_before_action(
        self,
        tenant_id: str,
        action_payload: ActionPayload,
    ) -> ValidateActionResponse:
        try:
            tid = self.normalize_tenant(tenant_id)
        except TenantAccessError as exc:
            decision = self.dmn_engine.evaluate(
                DMNInput(
                    tenantIsolationOk=False,
                    hasDeonticConflict=False,
                    evidenceCount=0,
                    minConfidence=0.0,
                    ruleRank="None",
                )
            )
            return ValidateActionResponse(
                tenant_id=tenant_id,
                action_id=action_payload.action_id,
                approved=False,
                shacl_conforms=False,
                violations=[SHACLViolationItem(severity="Violation", message=str(exc))],
                dmn_decision=decision,
            )

        # Cross-tenant URI reference check before SHACL.
        referenced_uris: list[str] = [
            action_payload.initiated_by_uri,
            *action_payload.grounded_by_rule_uris,
            *action_payload.evidence_uris,
        ]
        if action_payload.approved_by_uri:
            referenced_uris.append(action_payload.approved_by_uri)
        if action_payload.target_rule_uri:
            referenced_uris.append(action_payload.target_rule_uri)

        for raw in referenced_uris:
            norm = _normalize_akrp_uri(raw)
            if self._is_foreign_entity(norm, tid):
                decision = self.dmn_engine.evaluate(
                    DMNInput(
                        tenantIsolationOk=False,
                        hasDeonticConflict=False,
                        evidenceCount=0,
                        minConfidence=0.0,
                        ruleRank="None",
                    )
                )
                return ValidateActionResponse(
                    tenant_id=tid,
                    action_id=action_payload.action_id,
                    approved=False,
                    shacl_conforms=False,
                    violations=[
                        SHACLViolationItem(
                            focus_node=_normalize_akrp_uri(action_payload.action_id),
                            severity="Violation",
                            message=(
                                f"[TENANT_ISOLATION] Cross-tenant reference blocked: tenant '{tid}' "
                                "is not permitted to reference another tenant's resource."
                            ),
                        )
                    ],
                    dmn_decision=decision,
                )

        val_graph = self._build_validation_graph(tid)
        action_uri = URIRef(_normalize_akrp_uri(action_payload.action_id))
        initiator_uri = URIRef(_normalize_akrp_uri(action_payload.initiated_by_uri))
        tenant_uri = AKRP.Tenant_Alpha if tid == "alpha" else AKRP.Tenant_Beta

        val_graph.add((action_uri, RDF.type, AKRP.AgentAction))
        val_graph.add((action_uri, RDF.type, PROV.Activity))
        val_graph.add((action_uri, AKRP.actionType, Literal(action_payload.action_type, datatype=XSD.string)))
        val_graph.add(
            (action_uri, AKRP.monetaryImpact, Literal(f"{action_payload.monetary_impact:.2f}", datatype=XSD.decimal))
        )
        val_graph.add((action_uri, AKRP.actionCurrency, Literal(action_payload.action_currency, datatype=XSD.string)))
        val_graph.add((action_uri, AKRP.initiatedBy, initiator_uri))
        val_graph.add((action_uri, PROV.wasAssociatedWith, initiator_uri))
        val_graph.add((action_uri, AKRP.actionForTenant, tenant_uri))

        for r in action_payload.grounded_by_rule_uris:
            val_graph.add((action_uri, AKRP.groundedByRule, URIRef(_normalize_akrp_uri(r))))
        for ev in action_payload.evidence_uris:
            val_graph.add((action_uri, PROV.wasDerivedFrom, URIRef(_normalize_akrp_uri(ev))))

        if action_payload.approved_by_uri:
            approver_uri = URIRef(_normalize_akrp_uri(action_payload.approved_by_uri))
            val_graph.add((action_uri, AKRP.approvedBy, approver_uri))
            if action_payload.approver_is_authorized and (approver_uri, RDF.type, AKRP.AIAgent) not in val_graph:
                val_graph.add((approver_uri, RDF.type, AKRP.AuthorizedApprover))
            if action_payload.approval_event_uri:
                ev_uri = URIRef(_normalize_akrp_uri(action_payload.approval_event_uri))
                val_graph.add((ev_uri, RDF.type, AKRP.ApprovalEvent))
                val_graph.add((ev_uri, AKRP.performedBy, approver_uri))
                ts = (action_payload.approval_timestamp or datetime.now(timezone.utc)).isoformat()
                val_graph.add((ev_uri, AKRP.approvalTimestamp, Literal(ts, datatype=XSD.dateTime)))
                val_graph.add((action_uri, AKRP.hasApprovalEvent, ev_uri))

        # Trigger SH-04 deontic override check when action attempts to override a target rule.
        if action_payload.target_rule_uri and action_payload.grounded_by_rule_uris:
            target_uri = URIRef(_normalize_akrp_uri(action_payload.target_rule_uri))
            if action_payload.action_type.lower() in {"policy_override", "override"}:
                for g_rule in action_payload.grounded_by_rule_uris:
                    g_uri = URIRef(_normalize_akrp_uri(g_rule))
                    if (g_uri, RDF.type, AKRP.TenantConvention) in val_graph:
                        val_graph.add((g_uri, AKRP.overridesRule, target_uri))

        # Optional citation validation via SH-12 if any citation field is supplied.
        cit_uri: URIRef | None = None
        if action_payload.citation_document_uri is not None or action_payload.citation_section_ref is not None:
            cit_uri = URIRef(_normalize_akrp_uri(f"TempCitation_{action_payload.action_id}"))
            val_graph.add((cit_uri, RDF.type, AKRP.CitationSpan))
            if action_payload.citation_document_uri is not None:
                val_graph.add(
                    (cit_uri, AKRP.sourceDocumentURI, Literal(action_payload.citation_document_uri, datatype=XSD.anyURI))
                )
            if action_payload.citation_section_ref is not None:
                val_graph.add(
                    (cit_uri, AKRP.sectionReference, Literal(action_payload.citation_section_ref, datatype=XSD.string))
                )

        # Companion claim validation (SH-02 / SH-03 / SH-05) when grounding rules/evidence or confidence < 1.0 are provided.
        if (
            action_payload.grounded_by_rule_uris
            or action_payload.evidence_uris
            or action_payload.confidence_score < 0.85
            or action_payload.action_type.lower() == "policy_check"
        ):
            claim_uri = URIRef(_normalize_akrp_uri(f"TempClaim_{action_payload.action_id}"))
            claim_cls = AKRP.UnverifiedAgentClaim if action_payload.confidence_score < 0.85 else AKRP.VerifiedAgentClaim
            val_graph.add((claim_uri, RDF.type, claim_cls))
            val_graph.add((claim_uri, RDF.type, PROV.Entity))
            val_graph.add(
                (claim_uri, AKRP.confidenceScore, Literal(f"{action_payload.confidence_score:.2f}", datatype=XSD.decimal))
            )
            val_graph.add(
                (claim_uri, AKRP.requiresHumanReview, Literal(action_payload.requires_human_review, datatype=XSD.boolean))
            )
            now_iso = datetime.now(timezone.utc).isoformat()
            val_graph.add((claim_uri, AKRP.hasGeneratedAt, Literal(now_iso, datatype=XSD.dateTime)))
            val_graph.add((claim_uri, PROV.generatedAtTime, Literal(now_iso, datatype=XSD.dateTime)))
            for r in action_payload.grounded_by_rule_uris:
                val_graph.add((claim_uri, AKRP.groundedByRule, URIRef(_normalize_akrp_uri(r))))
            for ev in action_payload.evidence_uris:
                val_graph.add((claim_uri, PROV.wasDerivedFrom, URIRef(_normalize_akrp_uri(ev))))
            if cit_uri is not None:
                val_graph.add((claim_uri, AKRP.hasCitation, cit_uri))

        conforms, rep_g, _ = shacl_validate(
            data_graph=val_graph,
            shacl_graph=self.shapes_graph,
            inference="rdfs",
            advanced=True,
            abort_on_first=False,
        )

        violations: list[SHACLViolationItem] = []
        for res_node in rep_g.subjects(RDF.type, SH.ValidationResult):
            msg = str(rep_g.value(res_node, SH.resultMessage) or "SHACL validation violation")
            focus = rep_g.value(res_node, SH.focusNode)
            path = rep_g.value(res_node, SH.resultPath)
            sev = rep_g.value(res_node, SH.resultSeverity)
            violations.append(
                SHACLViolationItem(
                    focus_node=str(focus) if focus is not None else None,
                    result_path=str(path) if path is not None else None,
                    severity=_short_name(str(sev)) if sev is not None else "Violation",
                    message=msg,
                )
            )

        msgs = [v.message for v in violations]
        has_sh11 = any("[SH-11]" in m for m in msgs)
        has_sh04 = any("[SH-04]" in m or "CONFLICT_DEONTIC_OVERRIDE" in m for m in msgs)
        has_sh03 = any("[SH-03]" in m for m in msgs)
        has_sh02 = any("[SH-02]" in m for m in msgs)
        has_sh12 = any("[SH-12]" in m for m in msgs)
        has_sh01 = any("[SH-01]" in m for m in msgs)
        has_sh05 = any("[SH-05]" in m for m in msgs)

        evidence_count = len(set(action_payload.grounded_by_rule_uris) | set(action_payload.evidence_uris))
        if has_sh03 or has_sh02 or has_sh12:
            effective_evidence = 0
        else:
            effective_evidence = evidence_count

        effective_confidence = action_payload.confidence_score
        if has_sh01 or has_sh05:
            effective_confidence = min(effective_confidence, 0.80)

        if has_sh11:
            dmn_input = DMNInput(
                tenantIsolationOk=False,
                hasDeonticConflict=False,
                evidenceCount=effective_evidence,
                minConfidence=effective_confidence,
                ruleRank="Mandatory",
            )
        elif has_sh04:
            dmn_input = DMNInput(
                tenantIsolationOk=True,
                hasDeonticConflict=True,
                evidenceCount=max(1, effective_evidence),
                minConfidence=effective_confidence,
                ruleRank="Mandatory",
            )
        else:
            dmn_input = DMNInput(
                tenantIsolationOk=True,
                hasDeonticConflict=False,
                evidenceCount=effective_evidence,
                minConfidence=effective_confidence,
                ruleRank="Mandatory" if effective_evidence > 0 else "None",
            )

        decision = self.dmn_engine.evaluate(dmn_input)
        if has_sh01 and decision.decisionOutcome == "HUMAN_REVIEW_REQUIRED":
            decision = DMNDecision(
                decisionOutcome=decision.decisionOutcome,
                matchedRuleId=decision.matchedRuleId,
                priority=decision.priority,
                rationale="SH-01 triggered: monetaryImpact > 10000 requires AuthorizedApprover sign-off.",
            )
        if not conforms and decision.decisionOutcome == "ANSWER_GROUNDED":
            decision = DMNDecision(
                decisionOutcome="HUMAN_REVIEW_REQUIRED",
                matchedRuleId="FALLBACK_SHACL_BLOCK",
                priority=4,
                rationale="Blocked by SHACL validation violation(s).",
            )

        approved = bool(conforms) and (decision.decisionOutcome == "ANSWER_GROUNDED")
        return ValidateActionResponse(
            tenant_id=tid,
            action_id=action_payload.action_id,
            approved=approved,
            shacl_conforms=bool(conforms),
            violations=violations,
            dmn_decision=decision,
        )

    def explain_decision_trace(
        self,
        claim_uri: str,
        tenant_id: str,
    ) -> ExplainTraceResponse:
        norm_claim = self._validate_uri_for_sparql(_normalize_akrp_uri(claim_uri))
        try:
            tid = self.normalize_tenant(tenant_id)
        except TenantAccessError:
            decision = self.dmn_engine.evaluate(
                DMNInput(
                    tenantIsolationOk=False,
                    hasDeonticConflict=False,
                    evidenceCount=0,
                    minConfidence=0.0,
                    ruleRank="None",
                )
            )
            return ExplainTraceResponse(
                tenant_id=tenant_id,
                claim_uri=norm_claim,
                tenant_isolation_ok=False,
                found=False,
                trace=[],
                dmn_decision=decision,
            )

        if self._is_foreign_entity(norm_claim, tid):
            decision = self.dmn_engine.evaluate(
                DMNInput(
                    tenantIsolationOk=False,
                    hasDeonticConflict=False,
                    evidenceCount=0,
                    minConfidence=0.0,
                    ruleRank="None",
                )
            )
            return ExplainTraceResponse(
                tenant_id=tid,
                claim_uri=norm_claim,
                tenant_isolation_ok=False,
                found=False,
                trace=[],
                dmn_decision=decision,
            )

        allowed = self.get_allowed_graphs(tid)
        q_claim = f"""
        PREFIX akrp: <{AKRP_NS}>
        PREFIX prov: <{PROV_NS}>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        SELECT DISTINCT ?g ?cls ?label ?genAt ?conf ?needsReview WHERE {{
          {self._values_graphs_clause(allowed, "?g")}
          GRAPH ?g {{
            <{norm_claim}> a ?cls .
            FILTER (?cls IN (akrp:VerifiedEnterpriseFact, akrp:VerifiedAgentClaim, akrp:UnverifiedAgentClaim, akrp:AgentClaim))
            OPTIONAL {{ <{norm_claim}> rdfs:label ?label . }}
            OPTIONAL {{ <{norm_claim}> prov:generatedAtTime ?genAt . }}
            OPTIONAL {{ <{norm_claim}> akrp:confidenceScore ?conf . }}
            OPTIONAL {{ <{norm_claim}> akrp:requiresHumanReview ?needsReview . }}
          }}
        }}
        LIMIT 1
        """
        claim_rows = self._run_select(q_claim)
        if not claim_rows:
            decision = self.dmn_engine.evaluate(
                DMNInput(
                    tenantIsolationOk=True,
                    hasDeonticConflict=False,
                    evidenceCount=0,
                    minConfidence=0.0,
                    ruleRank="None",
                )
            )
            return ExplainTraceResponse(
                tenant_id=tid,
                claim_uri=norm_claim,
                tenant_isolation_ok=True,
                found=False,
                trace=[],
                dmn_decision=decision,
            )

        crow = claim_rows[0]
        q_cits = f"""
        PREFIX akrp: <{AKRP_NS}>
        SELECT DISTINCT ?cit ?doc ?sec WHERE {{
          {self._values_graphs_clause(allowed, "?g1")}
          GRAPH ?g1 {{ <{norm_claim}> akrp:hasCitation ?cit . }}
          {self._values_graphs_clause(allowed, "?g2")}
          GRAPH ?g2 {{
            ?cit akrp:sourceDocumentURI ?doc ;
                 akrp:sectionReference ?sec .
          }}
        }}
        """
        claim_cits = [
            Citation(
                citation_uri=r["cit"],
                source_document_uri=r["doc"],
                section_reference=r["sec"],
            )
            for r in self._run_select(q_cits)
        ]

        conf_val = float(crow["conf"]) if crow.get("conf") else 1.0
        trace: list[ProvenanceNode] = [
            ProvenanceNode(
                entity_uri=norm_claim,
                entity_type=_short_name(crow["cls"]),
                label=crow.get("label"),
                generated_at=_parse_iso_datetime(crow.get("genAt")),
                confidence_score=float(crow["conf"]) if crow.get("conf") else None,
                source_graph=crow["g"],
                citations=claim_cits,
            )
        ]

        q_ev = f"""
        PREFIX akrp: <{AKRP_NS}>
        PREFIX prov: <{PROV_NS}>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        SELECT DISTINCT ?eg ?ev ?evType ?label ?version ?status WHERE {{
          {self._values_graphs_clause(allowed, "?cg")}
          GRAPH ?cg {{
            <{norm_claim}> (akrp:groundedByRule|akrp:groundedByMetric|prov:wasDerivedFrom) ?ev .
          }}
          {self._values_graphs_clause(allowed, "?eg")}
          GRAPH ?eg {{
            ?ev a ?evType .
            FILTER (?evType IN (akrp:MandatoryConstraint, akrp:AdvisoryGuideline, akrp:TenantConvention, akrp:MetricDefinition))
            OPTIONAL {{ ?ev rdfs:label ?label . }}
            OPTIONAL {{ ?ev akrp:versionString ?version . }}
            OPTIONAL {{ ?ev akrp:hasLifecycleStatus ?status . }}
          }}
        }}
        ORDER BY ?ev
        """
        ev_rows = self._run_select(q_ev)
        ev_uris: list[str] = []
        for er in ev_rows:
            ev_uris.append(er["ev"])
            trace.append(
                ProvenanceNode(
                    entity_uri=er["ev"],
                    entity_type=_short_name(er["evType"]),
                    label=er.get("label"),
                    version_string=er.get("version"),
                    lifecycle_status=_short_name(er["status"]) if er.get("status") else None,
                    source_graph=er["eg"],
                )
            )

        has_conflict = False
        conflict_rank = "None"
        if ev_uris:
            ev_values = " ".join(f"<{self._validate_uri_for_sparql(u)}>" for u in set(ev_uris))
            q_conf = f"""
            PREFIX akrp: <{AKRP_NS}>
            SELECT DISTINCT ?otherType WHERE {{
              VALUES ?ev {{ {ev_values} }}
              {self._values_graphs_clause(allowed, "?cg")}
              GRAPH ?cg {{
                ?c a akrp:ConflictRecord ;
                   akrp:involvesRule ?ev ;
                   akrp:involvesRule ?other .
                FILTER (?other != ?ev)
              }}
              {self._values_graphs_clause(allowed, "?og")}
              GRAPH ?og {{
                ?other a ?otherType .
                FILTER (?otherType IN (akrp:MandatoryConstraint, akrp:AdvisoryGuideline, akrp:MetricDefinition))
              }}
            }}
            """
            c_rows = self._run_select(q_conf)
            if c_rows:
                has_conflict = True
                if any(r["otherType"].endswith(("#MandatoryConstraint", "#MetricDefinition")) for r in c_rows):
                    conflict_rank = "Mandatory"
                else:
                    conflict_rank = "Advisory"

        decision = self.dmn_engine.evaluate(
            DMNInput(
                tenantIsolationOk=True,
                hasDeonticConflict=has_conflict,
                evidenceCount=len(set(ev_uris)),
                minConfidence=conf_val,
                ruleRank=conflict_rank,
            )
        )
        return ExplainTraceResponse(
            tenant_id=tid,
            claim_uri=norm_claim,
            tenant_isolation_ok=True,
            found=True,
            trace=trace,
            dmn_decision=decision,
        )

    def check_answerability(
        self,
        tenant_id: str,
        query_concepts: list[str],
        as_of_date: date | None = None,
    ) -> CheckAnswerabilityResponse:
        del as_of_date  # reserved for future temporal concept deprecation checks
        tid = self.normalize_tenant(tenant_id)
        allowed = self.get_allowed_graphs(tid)

        resolved: list[ResolvedConcept] = []
        unresolved: list[str] = []
        resolved_concept_uris: list[str] = []
        pred_rank = {
            str(SKOS.prefLabel): 1,
            str(SKOS.altLabel): 2,
            str(SKOS.hiddenLabel): 3,
        }

        for term in query_concepts:
            clean = term.strip()
            escaped = clean.lower().replace('"', "")
            q = f"""
            PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
            SELECT ?concept ?notation ?prefEn ?prefDe ?pred
            WHERE {{
              GRAPH <{GRAPH_GLOBAL}> {{
                ?concept a skos:Concept ;
                         skos:prefLabel ?prefEn , ?prefDe ;
                         ?pred ?matched .
                FILTER (?pred IN (skos:prefLabel, skos:altLabel, skos:hiddenLabel))
                FILTER (LANG(?prefEn) = "en" && LANG(?prefDe) = "de")
                OPTIONAL {{ ?concept skos:notation ?notation . }}
              }}
              FILTER (LCASE(STR(?matched)) = "{escaped}")
            }}
            """
            rows = self._run_select(q)
            if not rows:
                unresolved.append(clean)
                resolved.append(ResolvedConcept(input_term=clean))
                continue

            rows.sort(key=lambda r: pred_rank.get(r["pred"], 9))
            best = rows[0]
            resolved_concept_uris.append(best["concept"])
            resolved.append(
                ResolvedConcept(
                    input_term=clean,
                    canonical_uri=best["concept"],
                    notation=best.get("notation"),
                    pref_label_en=best.get("prefEn"),
                    pref_label_de=best.get("prefDe"),
                    matched_via="skos:" + best["pred"].rsplit("#", 1)[-1],
                )
            )

        conflicts: list[ConflictSummary] = []
        if resolved_concept_uris:
            c_values = " ".join(f"<{self._validate_uri_for_sparql(u)}>" for u in set(resolved_concept_uris))
            q_kpi = f"""
            PREFIX akrp: <{AKRP_NS}>
            SELECT DISTINCT ?concept ?gMetric ?gFormula ?tMetric ?tFormula WHERE {{
              VALUES ?concept {{ {c_values} }}
              GRAPH <{GRAPH_GLOBAL}> {{
                ?gMetric a akrp:MetricDefinition ;
                         akrp:hasCanonicalConcept ?concept ;
                         akrp:metricFormula ?gFormula ;
                         akrp:hasLifecycleStatus akrp:Status_Active .
              }}
              GRAPH <{TENANT_GRAPHS[tid]}> {{
                ?tMetric a akrp:MetricDefinition ;
                         akrp:hasCanonicalConcept ?concept ;
                         akrp:metricFormula ?tFormula ;
                         akrp:hasLifecycleStatus akrp:Status_Active .
              }}
              FILTER (?gFormula != ?tFormula)
            }}
            """
            for row in self._run_select(q_kpi):
                conflicts.append(
                    ConflictSummary(
                        tenant_rule_uri=row["tMetric"],
                        tenant_rule_id=_short_name(row["tMetric"]),
                        global_rule_uri=row["gMetric"],
                        global_rule_id=_short_name(row["gMetric"]),
                        global_rule_rank="Mandatory",
                        resolution_outcome="CONFLICT_DETECTED",
                        reason=(
                            f"Conflicting metric definitions for {_short_name(row['concept'])}: "
                            f"global formula '{row['gFormula']}' vs tenant formula '{row['tFormula']}'."
                        ),
                    )
                )

        evidence_count = len(resolved_concept_uris) if not unresolved else 0
        decision = self.dmn_engine.evaluate(
            DMNInput(
                tenantIsolationOk=True,
                hasDeonticConflict=len(conflicts) > 0,
                evidenceCount=evidence_count,
                minConfidence=1.0 if evidence_count > 0 else 0.0,
                ruleRank="Mandatory" if conflicts else ("None" if evidence_count == 0 else "Mandatory"),
            )
        )
        answerable = (len(unresolved) == 0) and (len(conflicts) == 0) and (
            decision.decisionOutcome == "ANSWER_GROUNDED"
        )
        return CheckAnswerabilityResponse(
            tenant_id=tid,
            answerable=answerable,
            resolved_concepts=resolved,
            unresolved_terms=unresolved,
            conflicts=conflicts,
            dmn_decision=decision,
        )