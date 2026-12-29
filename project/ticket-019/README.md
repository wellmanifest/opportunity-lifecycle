# Ticket 019: Register evaluate_scope_comparison_guard in Opportunity Lifecycle DockURI manifest

- **ID**: ticket-019
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Authorization**: `SESSION_EXECUTION_AUTHORIZATION` (user `kontynuuj`, Scope Ecosystem Atlas r6.60 DockURI registration, read-only advisory mode, `production_gate: HOLD`)

## Goal and scope

Register `standard/scope_comparison_guard.py:evaluate_scope_comparison_guard` as
the 9th operation (`proc://wellmanifest-opportunity-lifecycle/evaluate-scope-comparison-guard/v1`)
in `operations/dockuri.json`, and extend `operations/test_dockuri_manifest.py` to
verify count `9`, closed schemas, HOLD invariants (including `executionAuthorized: false`),
and synthetic invocation.

## Non-goals

- Modifying `standard/*`, `schemas/*`, or `tests/*`.
- Granting execution, approval, auto-import, or publication authority.

## Acceptance criteria

- [x] AC-01: `operations/dockuri.json` registers `evaluate_scope_comparison_guard` with closed `inputSchema`/`outputSchema` and all 17 required HOLD/non-authority output keys.
- [x] AC-02: `operations/test_dockuri_manifest.py` verifies count `9`, callable resolution, schema validation, and synthetic invocation.
- [x] AC-03: `ruff`, `operations` + `tests` suites, `wellman check`, and `./project/governance-check.sh` (`GOV-PASS`) pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
