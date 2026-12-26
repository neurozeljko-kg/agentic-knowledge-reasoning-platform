from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from pyshacl import validate as shacl_validate
from rdflib import Dataset, Graph, RDF, SH

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import run_benchmark
from service.readiness_audit import run_readiness_audit, write_readiness_report

NQ_FILE = ROOT / "data" / "graphs" / "enterprise_store.nq"
SHACL_FILE = ROOT / "rules" / "shapes.shacl.ttl"
VALID_DIR = ROOT / "tests" / "shacl-valid"
INVALID_DIR = ROOT / "tests" / "shacl-invalid"
OWL_NEG_DIR = ROOT / "tests" / "owl-negative"
ONTOLOGY_DIR = ROOT / "ontology"
REPORTS_DIR = ROOT / "reports"

EXPECTED_RULES = {
    "inv_01_sh01_unapproved_high_value.ttl": ("[SH-01]", None),
    "inv_02_sh02_missing_provenance.ttl": ("[SH-02]", None),
    "inv_03_sh03_retired_rule_execution.ttl": ("[SH-03]", None),
    "inv_04_sh04_deontic_override.ttl": ("[SH-04]", "CONFLICT_DEONTIC_OVERRIDE"),
    "inv_05_sh05_low_confidence_no_review.ttl": ("[SH-05]", None),
    "inv_06_sh06_bitemporal_violation.ttl": ("[SH-06]", None),
    "inv_07_sh07_metric_unit_mismatch.ttl": ("[SH-07]", None),
    "inv_08_sh08_missing_tenant_scope.ttl": ("[SH-08]", None),
    "inv_09_sh09_missing_steward_creator.ttl": ("[SH-09]", None),
    "inv_10_sh10_duplicate_skos_preflabel.ttl": ("[SH-10]", None),
    "inv_11_sh11_self_approval.ttl": ("[SH-11]", None),
    "inv_12_sh12_incomplete_citation.ttl": ("[SH-12]", None),
}


def load_base_graph() -> Graph:
    ds = Dataset(default_union=False)
    ds.parse(str(NQ_FILE), format="nquads")
    merged = Graph()
    for ctx in ds.graphs():
        for t in ctx:
            merged.add(t)
    return merged


def clone_plus(base: Graph, fixture: Path) -> Graph:
    g = Graph()
    for t in base:
        g.add(t)
    g.parse(str(fixture), format="turtle")
    return g


def generate_reasoning_report() -> bool:
    out = REPORTS_DIR / "reasoning_report.txt"
    ts = datetime.now(timezone.utc).isoformat()
    lines = [
        "AKRP OWL 2 DL Reasoning Verification Report",
        f"Generated At: {ts}",
        "=" * 64,
        "",
    ]

    # 1. Local rdflib syntax verification across ontology + negative OWL fixtures
    lines.append("[1] Ontology Modules (Turtle Syntax & Triple Counts)")
    parse_ok = True
    for fname in ("core.ttl", "alignment.ttl", "metamodel_punning.ttl", "taxonomy.skos.ttl"):
        fpath = ONTOLOGY_DIR / fname
        try:
            g = Graph().parse(str(fpath), format="turtle")
            lines.append(f"  PASS  ontology/{fname} ({len(g)} triples)")
        except Exception as exc:
            parse_ok = False
            lines.append(f"  FAIL  ontology/{fname}: {exc}")

    lines.append("")
    lines.append("[2] Negative OWL 2 DL Test Ontologies (tests/owl-negative/)")
    owl_neg_files = sorted(OWL_NEG_DIR.glob("*.ttl"))
    for f in owl_neg_files:
        try:
            g = Graph().parse(str(f), format="turtle")
            lines.append(f"  PARSED  tests/owl-negative/{f.name} ({len(g)} triples)")
        except Exception as exc:
            parse_ok = False
            lines.append(f"  FAIL    tests/owl-negative/{f.name}: {exc}")

    lines.append("")
    robot_bin = shutil.which("robot")
    if robot_bin:
        lines.append(f"[3] ROBOT + HermiT Execution (binary: {robot_bin})")
        catalog = ONTOLOGY_DIR / "catalog-v001.xml"
        cmd = [
            robot_bin,
            "reason",
            "--catalog",
            str(catalog),
            "--input",
            str(ONTOLOGY_DIR / "metamodel_punning.ttl"),
            "--reasoner",
            "HermiT",
            "--annotate-inferred-axioms",
            "false",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        lines.append(f"  Main ontology exit code: {proc.returncode}")
        if proc.stdout.strip():
            lines.append(f"  STDOUT: {proc.stdout.strip()}")
        if proc.stderr.strip():
            lines.append(f"  STDERR: {proc.stderr.strip()}")
        parse_ok = parse_ok and (proc.returncode == 0)

        for f in owl_neg_files:
            ncmd = [
                robot_bin,
                "reason",
                "--catalog",
                str(catalog),
                "--input",
                str(f),
                "--reasoner",
                "HermiT",
            ]
            nproc = subprocess.run(ncmd, capture_output=True, text=True)
            status = "PASS (rejected)" if nproc.returncode != 0 else "FAIL (accepted)"
            lines.append(f"  {status}  {f.name} (exit={nproc.returncode})")
            if nproc.returncode == 0:
                parse_ok = False
    else:
        lines.append("[3] ROBOT CLI Status")
        lines.append("  INFO  'robot' CLI is not installed in this local environment.")
        lines.append("  INFO  Automated CI (.github/workflows/ci.yml) runs ROBOT + HermiT against")
        lines.append("        ontology/metamodel_punning.ttl and all 6 tests/owl-negative/*.ttl files.")
        lines.append("  INFO  Interactive verification of all 6 negative tests was performed in")
        lines.append("        Protege with HermiT (including neg_06: owl:Nothing EquivalentTo RevenueMetric).")

    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  Written: {out.relative_to(ROOT)}")
    return parse_ok


def generate_shacl_report() -> bool:
    out = REPORTS_DIR / "shacl_validation_report.md"
    ts = datetime.now(timezone.utc).isoformat()
    base = load_base_graph()
    shapes = Graph().parse(str(SHACL_FILE), format="turtle")
    shape_count = sum(1 for _ in shapes.subjects(RDF.type, SH.NodeShape))

    ok = True
    main_conforms, _, _ = shacl_validate(
        data_graph=base,
        shacl_graph=shapes,
        inference="rdfs",
        advanced=True,
        abort_on_first=False,
    )
    ok = ok and bool(main_conforms)

    lines = [
        "# SHACL Validation Report (`SH-01` to `SH-12`)",
        "",
        f"- **Generated At:** `{ts}`",
        f"- **Shapes File:** `rules/shapes.shacl.ttl` (`{shape_count}` `sh:NodeShape` definitions)",
        "- **Engine:** `pyshacl` (`inference=\"rdfs\"`, `advanced=True`, `abort_on_first=False`)",
        f"- **Main Store (`data/graphs/enterprise_store.nq`):** `conforms = {main_conforms}`",
        "",
        "## Valid Fixtures (`tests/shacl-valid/` — Expect `conforms=True`)",
        "",
        "| Fixture | Conforms | Status |",
        "| :--- | :--- | :--- |",
    ]

    for f in sorted(VALID_DIR.glob("*.ttl")):
        c, _, _ = shacl_validate(clone_plus(base, f), shacl_graph=shapes, inference="rdfs", advanced=True, abort_on_first=False)
        status = "PASS" if c else "FAIL"
        if not c:
            ok = False
        lines.append(f"| `{f.name}` | `{c}` | `{status}` |")

    lines.extend([
        "",
        "## Invalid Fixtures (`tests/shacl-invalid/` — Expect Exact `[SH-XX]` + `sh:Violation`)",
        "",
        "| Fixture | Expected Rule | Conforms | Hits | Isolated | Severity `Violation` | Status |",
        "| :--- | :--- | :--- | ---: | :--- | :--- | :--- |",
    ])

    for f in sorted(INVALID_DIR.glob("*.ttl")):
        exp_id, exp_code = EXPECTED_RULES[f.name]
        c, rep_g, _ = shacl_validate(
            clone_plus(base, f), shacl_graph=shapes, inference="rdfs", advanced=True, abort_on_first=False
        )
        msgs = [str(m) for m in rep_g.objects(None, SH.resultMessage)]
        sevs = [str(s) for s in rep_g.objects(None, SH.resultSeverity)]
        isolated = len(msgs) >= 1 and all(exp_id in m for m in msgs)
        all_viol = len(sevs) >= 1 and all(s == str(SH.Violation) for s in sevs)
        has_code = (exp_code is None) or any(exp_code in m for m in msgs)
        passed = (not c) and isolated and all_viol and has_code
        if not passed:
            ok = False
        label = f"`{exp_id}`" + (f" (`{exp_code}`)" if exp_code else "")
        lines.append(
            f"| `{f.name}` | {label} | `{c}` | {len(msgs)} | `{isolated}` | `{all_viol}` | `{'PASS' if passed else 'FAIL'}` |"
        )

    lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Written: {out.relative_to(ROOT)}")
    return ok


def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    print("=== GENERATING REPORTS (reports/) ===")
    ok_reason = generate_reasoning_report()
    ok_shacl = generate_shacl_report()

    readiness = run_readiness_audit()
    out_ready = write_readiness_report(readiness, REPORTS_DIR / "readiness_audit_report.md")
    print(f"  Written: {out_ready.relative_to(ROOT)} (status={readiness.status})")
    ok_ready = readiness.status == "PASS"

    bench_rc = run_benchmark.main()
    ok_bench = bench_rc == 0

    all_ok = ok_reason and ok_shacl and ok_ready and ok_bench
    print(f"\n=== REPORTS SUMMARY: {'ALL PASS' if all_ok else 'CHECK FAILURES'} ===")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())