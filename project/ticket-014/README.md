# Ticket 014: Register evaluate_lead_time_cohort in Opportunity Lifecycle DockURI manifest

- **ID**: ticket-014
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Authorization**: `SESSION_EXECUTION_AUTHORIZATION` (user requested continuing Atlas r6.57 deliverables with `cotutorial` for decisions and operations)

## Goal and scope

Register `standard/lead_time_cohort.py:evaluate_lead_time_cohort` (merged in PR #13) in
`operations/dockuri.json` as the 7th pure catalog operation
(`proc://wellmanifest-opportunity-lifecycle/evaluate-lead-time-cohort/v1`) and verify its closed
input/output schemas, HOLD invariants, and synthetic invocation in
`operations/test_dockuri_manifest.py`.

## Acceptance criteria

- [x] AC-01: `operations/dockuri.json` exposes `evaluate_lead_time_cohort` with exact closed schemas and HOLD constants (`authority: "advisory_only"`, `executionAuthorized: false`, `grants_execution_authority: false`, `auto_import: false`, `acceptance_granted: false`, `production_gate: "HOLD"`), and all 7 operations pass schema validation in `operations/test_dockuri_manifest.py`.
- [x] AC-02: Existing `tests/` suite, `ruff`, `wellman check`, and `./project/governance-check.sh` pass with 0 errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
