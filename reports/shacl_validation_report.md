# SHACL Validation Report (`SH-01` to `SH-12`)

- **Generated At:** `2026-12-26T00:31:16.054286+00:00`
- **Shapes File:** `rules/shapes.shacl.ttl` (`12` `sh:NodeShape` definitions)
- **Engine:** `pyshacl` (`inference="rdfs"`, `advanced=True`, `abort_on_first=False`)
- **Main Store (`data/graphs/enterprise_store.nq`):** `conforms = True`

## Valid Fixtures (`tests/shacl-valid/` — Expect `conforms=True`)

| Fixture | Conforms | Status |
| :--- | :--- | :--- |
| `val_01_authorized_high_value_action.ttl` | `True` | `PASS` |
| `val_02_grounded_high_confidence_claim.ttl` | `True` | `PASS` |
| `val_03_escalated_low_confidence_claim.ttl` | `True` | `PASS` |
| `val_04_advisory_override_by_tenant.ttl` | `True` | `PASS` |
| `val_05_valid_retired_metric_and_obs.ttl` | `True` | `PASS` |

## Invalid Fixtures (`tests/shacl-invalid/` — Expect Exact `[SH-XX]` + `sh:Violation`)

| Fixture | Expected Rule | Conforms | Hits | Isolated | Severity `Violation` | Status |
| :--- | :--- | :--- | ---: | :--- | :--- | :--- |
| `inv_01_sh01_unapproved_high_value.ttl` | `[SH-01]` | `False` | 1 | `True` | `True` | `PASS` |
| `inv_02_sh02_missing_provenance.ttl` | `[SH-02]` | `False` | 3 | `True` | `True` | `PASS` |
| `inv_03_sh03_retired_rule_execution.ttl` | `[SH-03]` | `False` | 1 | `True` | `True` | `PASS` |
| `inv_04_sh04_deontic_override.ttl` | `[SH-04]` (`CONFLICT_DEONTIC_OVERRIDE`) | `False` | 1 | `True` | `True` | `PASS` |
| `inv_05_sh05_low_confidence_no_review.ttl` | `[SH-05]` | `False` | 1 | `True` | `True` | `PASS` |
| `inv_06_sh06_bitemporal_violation.ttl` | `[SH-06]` | `False` | 1 | `True` | `True` | `PASS` |
| `inv_07_sh07_metric_unit_mismatch.ttl` | `[SH-07]` | `False` | 1 | `True` | `True` | `PASS` |
| `inv_08_sh08_missing_tenant_scope.ttl` | `[SH-08]` | `False` | 1 | `True` | `True` | `PASS` |
| `inv_09_sh09_missing_steward_creator.ttl` | `[SH-09]` | `False` | 1 | `True` | `True` | `PASS` |
| `inv_10_sh10_duplicate_skos_preflabel.ttl` | `[SH-10]` | `False` | 2 | `True` | `True` | `PASS` |
| `inv_11_sh11_self_approval.ttl` | `[SH-11]` | `False` | 1 | `True` | `True` | `PASS` |
| `inv_12_sh12_incomplete_citation.ttl` | `[SH-12]` | `False` | 2 | `True` | `True` | `PASS` |
