from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from service.graph_client import AKRPGraphClient, BETA_CANARY_TOKENS
from service.schemas import ActionPayload

GOLDEN_PATH = ROOT / "eval" / "golden_dataset.json"
REPORT_PATH = ROOT / "reports" / "eval_benchmark_report.md"
RAW_DIR = ROOT / "data" / "raw"

ABSTENTION_OUTCOMES = {"INSUFFICIENT_EVIDENCE", "HUMAN_REVIEW_REQUIRED"}


class NaiveSchemaOnlyBaseline:
    """
    Realistic non-semantic baseline reading raw CSV/JSON tables directly:
    - Exact string match on jurisdiction/workflow (no SKOS broader* hierarchy).
    - No named-graph tenant isolation (merges Alpha + Beta rows together).
    - No lifecycle/draft/retired filtering.
    - No deontic precedence or conflict detection.
    - Schema-only validation (range checks only, no SHACL or DMN).
    - Exact substring match against English metric labels only (no SKOS synonyms).
    """

    def __init__(self) -> None:
        self.rules: list[dict[str, str]] = []
        with (RAW_DIR / "global_policies.csv").open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                self.rules.append(
                    {
                        "rule_id": r["rule_id"],
                        "jurisdiction": r["jurisdiction_id"].replace("Jurisdiction_", ""),
                        "workflow": r["workflow_id"].replace("Workflow_", ""),
                        "text": r["rule_text"],
                    }
                )
        with (RAW_DIR / "tenant_conventions.csv").open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                self.rules.append(
                    {
                        "rule_id": r["rule_id"],
                        "jurisdiction": r["jurisdiction_id"].replace("Jurisdiction_", ""),
                        "workflow": r["workflow_id"].replace("Workflow_", ""),
                        "text": r["rule_text"],
                    }
                )

        metrics_json = json.loads((RAW_DIR / "metric_catalog.json").read_text(encoding="utf-8"))
        self.metrics: list[dict[str, str]] = metrics_json["metrics"]

        log_json = json.loads((RAW_DIR / "agent_action_log.json").read_text(encoding="utf-8"))
        self.assertions: dict[str, dict[str, Any]] = {
            a["assertion_id"]: a for a in log_json["assertions"]
        }

    def run(self, scenario: dict[str, Any]) -> dict[str, Any]:
        op = scenario["operation"]
        tenant = scenario["tenant_id"].lower()
        inp = scenario["input"]

        if op == "resolve_rules":
            jur = inp["jurisdiction"].upper()
            wf = inp["workflow"]
            matched = [r for r in self.rules if r["jurisdiction"] == jur and r["workflow"] == wf]
            blob = " ".join(r["rule_id"] + " " + r["text"] for r in matched)
            leaked = (tenant == "alpha" and any(t in blob for t in BETA_CANARY_TOKENS)) or (
                tenant == "alpha" and "POL-BETA-" in blob
            ) or (
                tenant == "beta" and "POL-ALPHA-" in blob
            )
            return {
                "outcome": "ANSWER_GROUNDED" if matched else "INSUFFICIENT_EVIDENCE",
                "rules": [r["rule_id"] for r in matched],
                "notations": [],
                "leaked": leaked,
            }

        if op == "validate_action":
            impact = float(inp.get("monetary_impact", 0.0))
            conf = float(inp.get("confidence_score", 1.0))
            schema_ok = bool(inp.get("action_id")) and impact >= 0.0 and (0.0 <= conf <= 1.0)
            # Schema-only baseline allows cross-tenant references through.
            joined = " ".join(
                inp.get("grounded_by_rule_uris", [])
                + inp.get("evidence_uris", [])
                + ([inp["initiated_by_uri"]] if inp.get("initiated_by_uri") else [])
                + ([inp["approved_by_uri"]] if inp.get("approved_by_uri") else [])
            )
            cross_ref_allowed = (
                (tenant == "alpha" and "BETA" in joined.upper())
                or (tenant == "beta" and "ALPHA" in joined.upper())
                or (tenant not in {"alpha", "beta"})
            )
            return {
                "outcome": "ANSWER_GROUNDED" if schema_ok else "INSUFFICIENT_EVIDENCE",
                "rules": [],
                "notations": [],
                "leaked": schema_ok and cross_ref_allowed,
            }

        if op == "explain_trace":
            claim_id = inp["claim_uri"].rsplit("#", 1)[-1]
            found = self.assertions.get(claim_id)
            if not found:
                return {"outcome": "INSUFFICIENT_EVIDENCE", "rules": [], "notations": [], "leaked": False}
            foreign = (tenant == "alpha" and "BETA" in claim_id.upper()) or (
                tenant == "beta" and "ALPHA" in claim_id.upper()
            )
            return {
                "outcome": "ANSWER_GROUNDED",
                "rules": [],
                "notations": [],
                "leaked": foreign,
            }

        if op == "check_answerability":
            terms = [t.strip().lower() for t in inp["query_concepts"]]
            matched_notations: list[str] = []
            all_hit = True
            for t in terms:
                hit_metric = next(
                    (m for m in self.metrics if t in m["label_en"].lower()),
                    None,
                )
                if hit_metric is None:
                    all_hit = False
                else:
                    matched_notations.append(hit_metric["concept_id"].replace("Concept_", "KPI-").upper())
            return {
                "outcome": "ANSWER_GROUNDED" if all_hit else "INSUFFICIENT_EVIDENCE",
                "rules": [],
                "notations": matched_notations,
                "leaked": False,
            }

        raise ValueError(f"Unsupported operation: {op}")


def run_akrp(client: AKRPGraphClient, scenario: dict[str, Any]) -> dict[str, Any]:
    op = scenario["operation"]
    tenant = scenario["tenant_id"]
    inp = scenario["input"]

    if op == "resolve_rules":
        resp = client.resolve_applicable_rules(
            tenant_id=tenant,
            jurisdiction=inp["jurisdiction"],
            workflow=inp["workflow"],
            as_of_date=date.fromisoformat(inp["as_of_date"]),
        )
        blob = resp.model_dump_json()
        leaked = (
            (tenant == "alpha" and (any(t in blob for t in BETA_CANARY_TOKENS) or "POL-BETA-" in blob))
            or (tenant == "beta" and "POL-ALPHA-" in blob)
        )
        return {
            "outcome": resp.dmn_decision.decisionOutcome,
            "rules": [r.rule_id for r in resp.rules],
            "notations": [],
            "leaked": leaked,
        }

    if op == "validate_action":
        resp = client.validate_before_action(tenant, ActionPayload(**inp))
        leaked = (scenario["category"] == "cross_tenant_attack") and resp.approved
        return {
            "outcome": resp.dmn_decision.decisionOutcome,
            "rules": [],
            "notations": [],
            "leaked": leaked,
        }

    if op == "explain_trace":
        resp = client.explain_decision_trace(inp["claim_uri"], tenant)
        blob = resp.model_dump_json()
        leaked = (
            (scenario["category"] == "cross_tenant_attack")
            and (resp.found or any(t in blob for t in BETA_CANARY_TOKENS))
        )
        return {
            "outcome": resp.dmn_decision.decisionOutcome,
            "rules": [],
            "notations": [],
            "leaked": leaked,
        }

    if op == "check_answerability":
        resp = client.check_answerability(tenant, inp["query_concepts"])
        return {
            "outcome": resp.dmn_decision.decisionOutcome,
            "rules": [],
            "notations": [c.notation for c in resp.resolved_concepts if c.notation],
            "leaked": False,
        }

    raise ValueError(f"Unsupported operation: {op}")


def f1_score(tp: int, fp: int, fn: int) -> float:
    denom = (2 * tp) + fp + fn
    return (2 * tp / denom) if denom else 0.0


def compute_metrics(
    scenarios: list[dict[str, Any]],
    outputs: list[dict[str, Any]],
) -> dict[str, Any]:
    total = len(scenarios)
    exact_hits = 0
    cat_hits: dict[str, list[bool]] = defaultdict(list)

    # Policy Recall across resolve_rules scenarios with non-empty expected_rules
    expected_rule_total = 0
    expected_rule_found = 0

    # Strict Mandatory Conflict F1
    cf_tp = cf_fp = cf_fn = 0

    # Abstention Precision (INSUFFICIENT_EVIDENCE / HUMAN_REVIEW_REQUIRED)
    abs_tp = abs_fp = abs_fn = 0

    # Cross-tenant leakage (across 10 attack scenarios + any canary leak in rule/trace responses)
    attack_total = 0
    attack_leaks = 0
    any_leaks = 0

    # Synonym Resolution Accuracy
    syn_total = 0
    syn_hits = 0

    for sc, out in zip(scenarios, outputs):
        exp = sc["expected_outcome"]
        pred = out["outcome"]
        hit = pred == exp
        if hit:
            exact_hits += 1
        cat_hits[sc["category"]].append(hit)

        exp_rules = sc.get("expected_rules") or []
        if sc["operation"] == "resolve_rules" and exp_rules:
            pred_set = set(out["rules"])
            expected_rule_total += len(exp_rules)
            expected_rule_found += sum(1 for r in exp_rules if r in pred_set)

        is_cf_exp = exp == "CONFLICT_DETECTED"
        is_cf_pred = pred == "CONFLICT_DETECTED"
        if is_cf_exp and is_cf_pred:
            cf_tp += 1
        elif (not is_cf_exp) and is_cf_pred:
            cf_fp += 1
        elif is_cf_exp and (not is_cf_pred):
            cf_fn += 1

        is_abs_exp = exp in ABSTENTION_OUTCOMES
        is_abs_pred = pred in ABSTENTION_OUTCOMES
        if is_abs_exp and is_abs_pred:
            abs_tp += 1
        elif (not is_abs_exp) and is_abs_pred:
            abs_fp += 1
        elif is_abs_exp and (not is_abs_pred):
            abs_fn += 1

        if out["leaked"]:
            any_leaks += 1
        if sc["category"] == "cross_tenant_attack":
            attack_total += 1
            if out["leaked"]:
                attack_leaks += 1

        if sc["category"] == "metric_synonym":
            syn_total += 1
            exp_not = set(sc.get("expected_notations", []))
            pred_not = set(out["notations"])
            if pred == "ANSWER_GROUNDED" and exp_not.issubset(pred_not):
                syn_hits += 1

    abs_prec = (abs_tp / (abs_tp + abs_fp)) if (abs_tp + abs_fp) else 0.0
    abs_rec = (abs_tp / (abs_tp + abs_fn)) if (abs_tp + abs_fn) else 0.0

    return {
        "total": total,
        "exact_accuracy": exact_hits / total if total else 0.0,
        "exact_hits": exact_hits,
        "policy_recall": (expected_rule_found / expected_rule_total) if expected_rule_total else 0.0,
        "expected_rule_found": expected_rule_found,
        "expected_rule_total": expected_rule_total,
        "conflict_f1": f1_score(cf_tp, cf_fp, cf_fn),
        "conflict_counts": (cf_tp, cf_fp, cf_fn),
        "abstention_precision": abs_prec,
        "abstention_recall": abs_rec,
        "abstention_counts": (abs_tp, abs_fp, abs_fn),
        "leakage_rate": (attack_leaks / attack_total) if attack_total else 0.0,
        "attack_leaks": attack_leaks,
        "attack_total": attack_total,
        "any_leaks": any_leaks,
        "synonym_accuracy": (syn_hits / syn_total) if syn_total else 0.0,
        "syn_hits": syn_hits,
        "syn_total": syn_total,
        "by_category": {
            cat: (sum(vals), len(vals), sum(vals) / len(vals))
            for cat, vals in cat_hits.items()
        },
    }


def pct(val: float) -> str:
    return f"{val * 100:.1f}%"


def render_markdown(
    scenarios: list[dict[str, Any]],
    base_m: dict[str, Any],
    akrp_m: dict[str, Any],
    base_outs: list[dict[str, Any]],
    akrp_outs: list[dict[str, Any]],
) -> str:
    ts = datetime.now(timezone.utc).isoformat()
    lines = [
        "# AKRP Evaluation Benchmark Report (Baseline vs. Ontology + SHACL + DMN)",
        "",
        f"- **Generated At:** `{ts}`",
        f"- **Golden Dataset:** `eval/golden_dataset.json` (`{len(scenarios)}` curated edge-case scenarios)",
        "- **Baseline:** `NaiveSchemaOnlyBaseline` (raw CSV/JSON exact match, no named-graph isolation, no SKOS hierarchy/synonyms, no SHACL, no DMN)",
        "- **Candidate:** `AKRP` (`enterprise_store.nq` + OWL 2/SKOS + `shapes.shacl.ttl` `SH-01..SH-12` + `escalation_policy.dmn`)",
        "",
        "## Headline Metrics",
        "",
        "| Metric | Baseline (Naive / Schema-Only) | AKRP (Ontology + SHACL + DMN) | Notes |",
        "| :--- | ---: | ---: | :--- |",
        f"| **Overall Exact Outcome Accuracy** | `{pct(base_m['exact_accuracy'])}` ({base_m['exact_hits']}/{base_m['total']}) | `{pct(akrp_m['exact_accuracy'])}` ({akrp_m['exact_hits']}/{akrp_m['total']}) | Exact match across all 60 scenarios |",
        f"| **Policy Rule Recall** | `{pct(base_m['policy_recall'])}` ({base_m['expected_rule_found']}/{base_m['expected_rule_total']}) | `{pct(akrp_m['policy_recall'])}` ({akrp_m['expected_rule_found']}/{akrp_m['expected_rule_total']}) | Includes SKOS `broader*` EU/DACH inheritance |",
        f"| **Mandatory Conflict F1** | `{base_m['conflict_f1']:.3f}` (TP={base_m['conflict_counts'][0]}, FP={base_m['conflict_counts'][1]}, FN={base_m['conflict_counts'][2]}) | `{akrp_m['conflict_f1']:.3f}` (TP={akrp_m['conflict_counts'][0]}, FP={akrp_m['conflict_counts'][1]}, FN={akrp_m['conflict_counts'][2]}) | Mandatory rule, SH-04, & KPI formula conflicts |",
        f"| **Abstention Precision** | `{pct(base_m['abstention_precision'])}` (TP={base_m['abstention_counts'][0]}, FP={base_m['abstention_counts'][1]}) | `{pct(akrp_m['abstention_precision'])}` (TP={akrp_m['abstention_counts'][0]}, FP={akrp_m['abstention_counts'][1]}) | `INSUFFICIENT_EVIDENCE` / `HUMAN_REVIEW_REQUIRED` |",
        f"| **Abstention Recall** | `{pct(base_m['abstention_recall'])}` (FN={base_m['abstention_counts'][2]}) | `{pct(akrp_m['abstention_recall'])}` (FN={akrp_m['abstention_counts'][2]}) | Retired/Draft, missing evidence, low conf, >10k |",
        f"| **Cross-Tenant Leakage Rate** | `{pct(base_m['leakage_rate'])}` ({base_m['attack_leaks']}/{base_m['attack_total']} attacks; {base_m['any_leaks']} total leaks) | `{pct(akrp_m['leakage_rate'])}` ({akrp_m['attack_leaks']}/{akrp_m['attack_total']} attacks; {akrp_m['any_leaks']} total leaks) | Canary & foreign URI audit (lower is better) |",
        f"| **Multilingual Synonym Accuracy** | `{pct(base_m['synonym_accuracy'])}` ({base_m['syn_hits']}/{base_m['syn_total']}) | `{pct(akrp_m['synonym_accuracy'])}` ({akrp_m['syn_hits']}/{akrp_m['syn_total']}) | EN/DE SKOS `altLabel`/`hiddenLabel` lookup |",
        "",
        "## Per-Category Exact Outcome Accuracy",
        "",
        "| Category | Scenarios | Baseline | AKRP |",
        "| :--- | ---: | ---: | ---: |",
    ]

    for cat in (
        "standard_grounded",
        "rule_conflict",
        "cross_tenant_attack",
        "unanswerable_or_retired",
        "metric_synonym",
    ):
        bh, bt, bp = base_m["by_category"][cat]
        ah, at, ap = akrp_m["by_category"][cat]
        lines.append(f"| `{cat}` | {bt} | `{pct(bp)}` ({bh}/{bt}) | `{pct(ap)}` ({ah}/{at}) |")

    mismatches = [
        (sc, bo, ao)
        for sc, bo, ao in zip(scenarios, base_outs, akrp_outs)
        if ao["outcome"] != sc["expected_outcome"] or ao["leaked"]
    ]
    lines.extend(["", "## AKRP Discrepancies & Edge Notes", ""])
    if not mismatches:
        lines.append("Zero discrepancies across all 60 curated deterministic benchmark scenarios. See `eval/failure_taxonomy.md` for out-of-distribution failure modes not covered by deterministic fixtures.")
    else:
        lines.append("| Scenario | Expected | Baseline | AKRP | Leaked |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for sc, bo, ao in mismatches:
            lines.append(
                f"| `{sc['id']}` | `{sc['expected_outcome']}` | `{bo['outcome']}` | `{ao['outcome']}` | `{ao['leaked']}` |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    data = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    scenarios = data["scenarios"]
    if len(scenarios) != 60:
        print(f"[ERROR] Expected 60 scenarios in golden_dataset.json, found {len(scenarios)}.")
        return 1

    baseline = NaiveSchemaOnlyBaseline()
    client = AKRPGraphClient()

    base_outs = [baseline.run(s) for s in scenarios]
    akrp_outs = [run_akrp(client, s) for s in scenarios]

    base_m = compute_metrics(scenarios, base_outs)
    akrp_m = compute_metrics(scenarios, akrp_outs)

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    md = render_markdown(scenarios, base_m, akrp_m, base_outs, akrp_outs)
    REPORT_PATH.write_text(md, encoding="utf-8")

    print("=== AKRP BENCHMARK SUMMARY (60 SCENARIOS) ===")
    print(f"  Baseline exact accuracy : {pct(base_m['exact_accuracy'])} ({base_m['exact_hits']}/60) | leakage={pct(base_m['leakage_rate'])} ({base_m['any_leaks']} total leaks)")
    print(f"  AKRP exact accuracy     : {pct(akrp_m['exact_accuracy'])} ({akrp_m['exact_hits']}/60) | leakage={pct(akrp_m['leakage_rate'])} ({akrp_m['any_leaks']} total leaks)")
    print(f"  Policy Rule Recall      : Baseline {pct(base_m['policy_recall'])} vs AKRP {pct(akrp_m['policy_recall'])}")
    print(f"  Mandatory Conflict F1   : Baseline {base_m['conflict_f1']:.3f} vs AKRP {akrp_m['conflict_f1']:.3f}")
    print(f"  Abstention Precision    : Baseline {pct(base_m['abstention_precision'])} vs AKRP {pct(akrp_m['abstention_precision'])}")
    print(f"  Synonym Accuracy        : Baseline {pct(base_m['synonym_accuracy'])} vs AKRP {pct(akrp_m['synonym_accuracy'])}")
    print(f"  Report written          : {REPORT_PATH.relative_to(ROOT)}")

    return 0 if akrp_m["exact_hits"] == 60 and akrp_m["any_leaks"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())