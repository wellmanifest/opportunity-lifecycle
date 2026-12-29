# Ticket 017: Register compare_matched_cohorts in Opportunity Lifecycle DockURI manifest

- **ID**: ticket-017
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Authorization**: SESSION_EXECUTION_AUTHORIZATION

## Goal and scope

Register `standard/cohort_comparison.py:compare_matched_cohorts` (PR #15 / #16) in `operations/dockuri.json` as the 8th pure read-only catalog operation (`proc://wellmanifest-opportunity-lifecycle/compare-matched-cohorts/v1`) with closed Draft202012 schemas and HOLD invariants, verified by `operations/test_dockuri_manifest.py`.

## Acceptance criteria

- [x] AC-01: `operations/dockuri.json` registers `proc://wellmanifest-opportunity-lifecycle/compare-matched-cohorts/v1` with closed input/output schemas and HOLD constants.
- [x] AC-02: `operations/test_dockuri_manifest.py` validates all 8 operations against Draft202012 schemas on synthetic inputs.
- [x] AC-03: `ruff`, `operations`, `tests`, `wellman check`, and `./project/governance-check.sh` report `GOV-PASS`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
