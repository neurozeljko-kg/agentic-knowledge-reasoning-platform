from __future__ import annotations

import sys
from pathlib import Path

from pyshacl import validate as shacl_validate
from rdflib import Dataset, Graph, SH

ROOT = Path(__file__).resolve().parent.parent
NQ_FILE = ROOT / "data" / "graphs" / "enterprise_store.nq"
SHACL_FILE = ROOT / "rules" / "shapes.shacl.ttl"
VALID_DIR = ROOT / "tests" / "shacl-valid"
INVALID_DIR = ROOT / "tests" / "shacl-invalid"

EXPECTED_RULES: dict[str, tuple[str, str | None]] = {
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

EXPECTED_VALID_COUNT = 5


def load_base_graph() -> Graph:
    ds = Dataset(default_union=False)
    ds.parse(str(NQ_FILE), format="nquads")
    merged = Graph()
    for ctx in ds.graphs():
        for triple in ctx:
            merged.add(triple)
    return merged


def clone_plus_fixture(base: Graph, fixture: Path) -> Graph:
    g = Graph()
    for triple in base:
        g.add(triple)
    g.parse(str(fixture), format="turtle")
    return g


def main() -> int:
    if not NQ_FILE.exists():
        print(f"[ERROR] Missing {NQ_FILE}. Run scripts/build_enterprise_store.py first.")
        return 1
    if not SHACL_FILE.exists():
        print(f"[ERROR] Missing {SHACL_FILE}.")
        return 1

    base = load_base_graph()
    shapes = Graph().parse(str(SHACL_FILE), format="turtle")
    failures = 0

    print("=== 1. SHACL-VALID FIXTURES (EXPECT: 5 files, conforms=True) ===")
    valid_files = sorted(VALID_DIR.glob("*.ttl")) if VALID_DIR.exists() else []
    if len(valid_files) != EXPECTED_VALID_COUNT:
        print(f"  [FAIL] Found {len(valid_files)} valid .ttl file(s), expected {EXPECTED_VALID_COUNT} (check hidden .txt)")
        failures += 1

    for f in valid_files:
        conforms, _, report = shacl_validate(
            clone_plus_fixture(base, f),
            shacl_graph=shapes,
            inference="rdfs",
            advanced=True,
            abort_on_first=False,
        )
        ok = bool(conforms)
        if not ok:
            failures += 1
        print(f"  [{'PASS' if ok else 'FAIL'}] {f.name}: conforms={conforms}")
        if not ok:
            print(report)

    print("\n=== 2. SHACL-INVALID FIXTURES (EXPECT: 12 files, exact [SH-XX] + sh:Violation, no collateral hits) ===")
    invalid_files = sorted(INVALID_DIR.glob("*.ttl")) if INVALID_DIR.exists() else []
    found_names = {f.name for f in invalid_files}
    missing = sorted(set(EXPECTED_RULES.keys()) - found_names)
    if missing:
        print(f"  [FAIL] Missing invalid .ttl file(s) (check folder/hidden .txt): {missing}")
        failures += len(missing)

    for f in invalid_files:
        if f.name not in EXPECTED_RULES:
            print(f"  [WARN] Unexpected extra file in shacl-invalid/: {f.name}")
            continue
        expected_id, expected_code = EXPECTED_RULES[f.name]
        conforms, rep_g, _ = shacl_validate(
            clone_plus_fixture(base, f),
            shacl_graph=shapes,
            inference="rdfs",
            advanced=True,
            abort_on_first=False,
        )
        msgs = [str(m) for m in rep_g.objects(None, SH.resultMessage)]
        sevs = [str(s) for s in rep_g.objects(None, SH.resultSeverity)]

        has_expected = len(msgs) >= 1 and any(expected_id in m for m in msgs)
        no_collateral = len(msgs) >= 1 and all(expected_id in m for m in msgs)
        all_violation = len(sevs) >= 1 and all(s == str(SH.Violation) for s in sevs)
        has_code = (expected_code is None) or any(expected_code in m for m in msgs)

        ok = (not conforms) and has_expected and no_collateral and all_violation and has_code
        if not ok:
            failures += 1

        code_note = f", code={expected_code}" if expected_code else ""
        print(
            f"  [{'PASS' if ok else 'FAIL'}] {f.name}: expected={expected_id}{code_note}, "
            f"conforms={conforms}, hits={len(msgs)}, isolated={no_collateral}, violation_sev={all_violation}"
        )
        if not ok:
            print(f"     Messages : {msgs}")
            print(f"     Severities: {sevs}")

    print(f"\n=== SUMMARY: {failures} failure(s) ===")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())