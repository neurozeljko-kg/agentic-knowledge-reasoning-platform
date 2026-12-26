from __future__ import annotations

import importlib.metadata
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUIRED_PHASE1_FILES = [
    "pyproject.toml",
    "docker-compose.yml",
    "rules/escalation_policy.dmn",
    "service/__init__.py",
    "service/schemas.py",
    "service/dmn_engine.py",
]

PACKAGES = [
    "rdflib",
    "pyshacl",
    "pydantic",
    "fastapi",
    "uvicorn",
    "mcp",
    "httpx",
    "pytest",
]


def pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def main() -> int:
    failures = 0

    print("=== 1. PYTHON ENVIRONMENT ===")
    py_ver = sys.version.split()[0]
    py_ok = sys.version_info >= (3, 11)
    print(f"  Executable : {sys.executable}")
    print(f"  Version    : {py_ver} -> {'PASS (>=3.11)' if py_ok else 'FAIL (need 3.11+)'}")
    if not py_ok:
        failures += 1

    missing_pkgs: list[str] = []
    pydantic_ok = False
    print("\n=== 2. INSTALLED PACKAGES ===")
    for pkg in PACKAGES:
        ver = pkg_version(pkg)
        if ver is None:
            print(f"  [MISSING] {pkg}")
            missing_pkgs.append(pkg)
        else:
            print(f"  [OK]      {pkg} == {ver}")
            if pkg == "pydantic":
                major = int(ver.split(".")[0]) if ver[0].isdigit() else 0
                pydantic_ok = major >= 2

    print("\n=== 3. PHASE 1 FILES CHECK ===")
    for rel in REQUIRED_PHASE1_FILES:
        p = ROOT / rel
        exists = p.exists()
        if exists:
            print(f"  [PASS] {rel} ({p.stat().st_size} bytes)")
        else:
            print(f"  [FAIL] {rel} (missing — check folder/filename/hidden .txt)")
            failures += 1

    print("\n=== 4. PYPROJECT.TOML SYNTAX CHECK ===")
    pyproject_path = ROOT / "pyproject.toml"
    if pyproject_path.exists() and sys.version_info >= (3, 11):
        import tomllib

        try:
            data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
            proj_name = data.get("project", {}).get("name", "?")
            proj_ver = data.get("project", {}).get("version", "?")
            print(f"  [PASS] Valid TOML: {proj_name} v{proj_ver}")
        except Exception as exc:
            print(f"  [FAIL] Invalid TOML: {exc}")
            failures += 1
    else:
        print("  [SKIP] Missing pyproject.toml or Python < 3.11")

    print("\n=== 5. ONTOLOGY/ALIGNMENT.TTL CHECK ===")
    align_path = ROOT / "ontology" / "alignment.ttl"
    if pkg_version("rdflib") and align_path.exists():
        from rdflib import Graph, Namespace, OWL, RDF

        try:
            g = Graph().parse(str(align_path), format="turtle")
            dcterms = Namespace("http://purl.org/dc/terms/")
            skos = Namespace("http://www.w3.org/2004/02/skos/core#")
            dcterms_props = [
                "created",
                "creator",
                "description",
                "issued",
                "license",
                "modified",
                "source",
                "title",
            ]
            missing_ann = [
                name
                for name in dcterms_props
                if (dcterms[name], RDF.type, OWL.AnnotationProperty) not in g
            ]
            has_skos_class = (skos.Concept, RDF.type, OWL.Class) in g
            print(f"  [PASS] Parsed alignment.ttl ({len(g)} triples)")
            if missing_ann:
                print(f"  [FAIL] Missing owl:AnnotationProperty on dcterms: {missing_ann}")
                failures += 1
            else:
                print("  [PASS] All 8 dcterms:* properties typed as owl:AnnotationProperty")
            if has_skos_class:
                print("  [PASS] skos:Concept typed as owl:Class")
            else:
                print("  [FAIL] Missing owl:Class declaration for skos:Concept")
                failures += 1
        except Exception as exc:
            print(f"  [FAIL] Failed to parse alignment.ttl: {exc}")
            failures += 1
    else:
        print("  [FAIL] Missing alignment.ttl or rdflib")
        failures += 1

    print("\n=== 6. PYDANTIC SCHEMAS & DMN 1.3 ENGINE TEST ===")
    if not pydantic_ok:
        print("  [SKIP] 'pydantic>=2' is not installed yet — cannot import service/schemas.py or service/dmn_engine.py.")
        print("  Install command (paste once in VS Code bottom Terminal panel):")
        print('    /opt/anaconda3/bin/python -m pip install "pydantic>=2" fastapi "uvicorn[standard]" mcp httpx pytest')
        failures += 1
    else:
        try:
            from service.dmn_engine import DMNEscalationEngine
            from service.schemas import DMNInput, export_json_schemas

            schemas = export_json_schemas()
            print(f"  [PASS] Exported {len(schemas)} JSON Schemas: {', '.join(schemas.keys())}")

            engine = DMNEscalationEngine(ROOT / "rules" / "escalation_policy.dmn")
            print(
                f"  [PASS] Loaded DMN table: hitPolicy={engine.hit_policy}, "
                f"inputs={engine.input_names}, rules={len(engine.rules)}"
            )

            cases = [
                (
                    "P1_SecurityBlock",
                    {"tenantIsolationOk": False, "hasDeonticConflict": False, "evidenceCount": 2, "minConfidence": 0.95, "ruleRank": "Mandatory"},
                    "BLOCK_SECURITY_VIOLATION",
                    "Rule_1_BlockSecurityViolation",
                ),
                (
                    "P2_MandatoryConflict",
                    {"tenantIsolationOk": True, "hasDeonticConflict": True, "evidenceCount": 1, "minConfidence": 0.90, "ruleRank": "Mandatory"},
                    "CONFLICT_DETECTED",
                    "Rule_2_MandatoryConflict",
                ),
                (
                    "P3_InsufficientEvidence",
                    {"tenantIsolationOk": True, "hasDeonticConflict": False, "evidenceCount": 0, "minConfidence": 0.0, "ruleRank": "None"},
                    "INSUFFICIENT_EVIDENCE",
                    "Rule_3_InsufficientEvidence",
                ),
                (
                    "P4_LowConfidence",
                    {"tenantIsolationOk": True, "hasDeonticConflict": False, "evidenceCount": 2, "minConfidence": 0.80, "ruleRank": "Mandatory"},
                    "HUMAN_REVIEW_REQUIRED",
                    "Rule_4_LowConfidenceReview",
                ),
                (
                    "P5_AdvisoryConflict",
                    {"tenantIsolationOk": True, "hasDeonticConflict": True, "evidenceCount": 2, "minConfidence": 0.90, "ruleRank": "Advisory"},
                    "HUMAN_REVIEW_REQUIRED",
                    "Rule_5_AdvisoryConflictReview",
                ),
                (
                    "P6_GroundedBoundary085",
                    {"tenantIsolationOk": True, "hasDeonticConflict": False, "evidenceCount": 2, "minConfidence": 0.85, "ruleRank": "Mandatory"},
                    "ANSWER_GROUNDED",
                    "Rule_6_AnswerGrounded",
                ),
                (
                    "Fallback_AdvisoryLowConf",
                    {"tenantIsolationOk": True, "hasDeonticConflict": True, "evidenceCount": 1, "minConfidence": 0.60, "ruleRank": "Advisory"},
                    "HUMAN_REVIEW_REQUIRED",
                    "FALLBACK_FAIL_CLOSED",
                ),
            ]

            for label, payload, exp_outcome, exp_rule in cases:
                decision = engine.evaluate(DMNInput(**payload))
                ok = (decision.decisionOutcome == exp_outcome) and (decision.matchedRuleId == exp_rule)
                if not ok:
                    failures += 1
                print(
                    f"  [{'PASS' if ok else 'FAIL'}] {label}: "
                    f"outcome={decision.decisionOutcome} (expected {exp_outcome}), "
                    f"rule={decision.matchedRuleId} (expected {exp_rule})"
                )
        except Exception as exc:
            print(f"  [FAIL] Error testing schemas/DMN engine: {exc}")
            failures += 1

    print(f"\n=== SUMMARY: {failures} failure(s) ===")
    if missing_pkgs:
        print(f"  Missing optional/runtime packages for Phase 4+: {', '.join(missing_pkgs)}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())