from __future__ import annotations

import sys
from pathlib import Path

from rdflib import Dataset

ROOT = Path(__file__).resolve().parent.parent
NQ_FILE = ROOT / "data" / "graphs" / "enterprise_store.nq"
QUERIES_DIR = ROOT / "queries"

EXPECTED_FOLDERS = {
    "01_tenant_isolation": 5,
    "02_applicability_precedence": 5,
    "03_conflict_detection": 5,
    "04_provenance_explainability": 5,
    "05_lifecycle_metrics": 5,
}

EXPECT_ZERO_ROWS = {
    "cq_02_alpha_zero_beta_canary_leak.rq",
    "cq_03_cross_tenant_reference_audit.rq",
    "cq_20_claims_missing_provenance.rq",
    "cq_23_retired_graph_references_audit.rq",
}

AKRP_PREFIX = "https://neurozeljko.github.io/agentic-knowledge-reasoning-platform/ontology#"


def short(val: object) -> str:
    if val is None:
        return "-"
    s = str(val)
    if s.startswith(AKRP_PREFIX):
        return "akrp:" + s[len(AKRP_PREFIX):]
    if s.startswith("urn:akrp:graph:"):
        return s.replace("urn:akrp:graph:", "")
    return s


def main() -> int:
    if not NQ_FILE.exists():
        print(f"[ERROR] Missing {NQ_FILE}. Run scripts/build_enterprise_store.py first.")
        return 1

    ds = Dataset(default_union=False)
    ds.parse(str(NQ_FILE), format="nquads")
    print(f"Loaded dataset: {NQ_FILE.relative_to(ROOT)} ({len(ds)} quads)")

    failures = 0

    print("\n=== 1. FOLDER & FILE COUNT CHECK (EXPECT: 25 .rq files across 5 folders) ===")
    total_files = 0
    for folder, expected_count in EXPECTED_FOLDERS.items():
        fpath = QUERIES_DIR / folder
        rq_files = sorted(fpath.glob("*.rq")) if fpath.exists() else []
        total_files += len(rq_files)
        ok = len(rq_files) == expected_count
        if not ok:
            failures += 1
        print(f"  [{'PASS' if ok else 'FAIL'}] queries/{folder}: {len(rq_files)}/{expected_count} .rq file(s)")

    if total_files != 25:
        print(f"  [FAIL] Total .rq files: {total_files} (expected 25 — check hidden .txt extensions)")
        failures += 1

    print("\n=== 2. SPARQL 1.1 EXECUTION (CQ-01 to CQ-25) ===")
    for folder in EXPECTED_FOLDERS:
        fpath = QUERIES_DIR / folder
        if not fpath.exists():
            continue
        for rq in sorted(fpath.glob("*.rq")):
            query_text = rq.read_text(encoding="utf-8")
            try:
                res = ds.query(query_text)
                rows = list(res)
            except Exception as exc:
                failures += 1
                print(f"  [FAIL] {folder}/{rq.name}: SPARQL error: {exc}")
                continue

            count = len(rows)
            if rq.name in EXPECT_ZERO_ROWS:
                ok = count == 0
                expect_note = "expect 0"
            else:
                ok = count > 0
                expect_note = "expect >0"

            if not ok:
                failures += 1
            print(f"  [{'PASS' if ok else 'FAIL'}] {folder}/{rq.name}: {count} row(s) ({expect_note})")
            if count > 0:
                cols = [str(v) for v in res.vars]
                print(f"         cols   : {' | '.join(cols)}")
                preview_limit = 3 if count > 5 else count
                for r in rows[:preview_limit]:
                    print(f"         row    : {' | '.join(short(cell) for cell in r)}")
                if count > preview_limit:
                    print(f"         ... (+{count - preview_limit} more row(s))")

    print(f"\n=== SUMMARY: {failures} failure(s) ===")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())