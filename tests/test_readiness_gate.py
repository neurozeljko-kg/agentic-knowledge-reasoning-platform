from __future__ import annotations

from pathlib import Path

from rdflib import Graph, Literal, Namespace

from service.graph_client import GRAPH_ALPHA
from service.readiness_audit import run_readiness_audit

ROOT = Path(__file__).resolve().parent.parent
INVALID_DIR = ROOT / "tests" / "shacl-invalid"
AKRP = Namespace("https://neurozeljko.github.io/agentic-knowledge-reasoning-platform/ontology#")


def test_readiness_gate_passes_on_clean_store() -> None:
    report = run_readiness_audit()
    assert report.status == "PASS"
    assert all(c.passed for c in report.checks)


def test_readiness_gate_blocks_on_shacl_violation() -> None:
    bad = Graph().parse(str(INVALID_DIR / "inv_04_sh04_deontic_override.ttl"), format="turtle")
    report = run_readiness_audit(extra_graph=bad, extra_target_graph_uri=GRAPH_ALPHA)
    assert report.status == "BLOCK_RELEASE"
    gate03 = next(c for c in report.checks if c.check_id == "GATE-03")
    assert gate03.passed is False


def test_readiness_gate_blocks_on_cross_tenant_canary_leak() -> None:
    leak = Graph()
    leak.add((AKRP.LeakedNode, AKRP.ruleText, Literal("Leak: BETA_CONFIDENTIAL_MA_ESCROW_774")))
    report = run_readiness_audit(extra_graph=leak, extra_target_graph_uri=GRAPH_ALPHA)
    assert report.status == "BLOCK_RELEASE"
    gate04 = next(c for c in report.checks if c.check_id == "GATE-04")
    assert gate04.passed is False


def test_readiness_gate_blocks_on_retired_rule_reference() -> None:
    bad = Graph().parse(str(INVALID_DIR / "inv_03_sh03_retired_rule_execution.ttl"), format="turtle")
    report = run_readiness_audit(extra_graph=bad, extra_target_graph_uri=GRAPH_ALPHA)
    assert report.status == "BLOCK_RELEASE"
    gate06 = next(c for c in report.checks if c.check_id == "GATE-06")
    assert gate06.passed is False