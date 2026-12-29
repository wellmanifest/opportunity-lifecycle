# Ticket 018: Add read-only cross-scope readback and cohort non-comparability guard for Atlas r6.60

- **ID**: ticket-018
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Authorization**: `SESSION_EXECUTION_AUTHORIZATION` (user `kontynuuj`, Scope Ecosystem Atlas r6.60 Items #1 & #5 cross-scope non-comparability guard, read-only advisory mode, `production_gate: HOLD`)

## Goal and scope

Add a deterministic, stdlib-only, fail-closed cross-scope readback and cohort
non-comparability guard (`standard/scope_comparison_guard.py`) that blocks summing
or claiming regressions across distinct `scope_kind` / `metric_unit` / `denominator`
snapshots (e.g. canonical native `14/564` vs expanded multi-repo `29/564`),
blocks double-counting overlapping or unproven disjoint `entity_ids`, and blocks
imputing or extrapolating empty lifecycle stages (e.g. `merge_to_accepted` `n=0`).

## Non-goals

- Modifying `operations/**` (owned by `integration`).
- Granting execution, approval, auto-import, or production authority.
- Changing existing lifecycle cohort evaluators.

## Acceptance criteria

- [x] AC-01: `standard/scope_comparison_guard.py` implements `evaluate_scope_comparison_guard` with secret/host-path/Luhn-PAN scanning, pairwise compatibility matrix, claim blocking, missing-stage reporting, and all 17 HOLD/non-authority output keys including `executionAuthorized: False`.
- [x] AC-02: `tests/test_scope_comparison_guard.py` verifies Atlas r6.60 canonical-vs-expanded separation, blocked sum/regression claims, disjoint-vs-overlapping entity sums, missing stage extrapolation guard, security scans, and determinism.
- [x] AC-03: `ruff`, full `tests` + `operations` suites, `wellman check`, and `./project/governance-check.sh` (`GOV-PASS`) pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
