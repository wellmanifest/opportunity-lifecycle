# Ticket 016: Include executionAuthorized false in compare_matched_cohorts envelope

- **ID**: ticket-016
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Authorization**: SESSION_EXECUTION_AUTHORIZATION

## Goal and scope

Add `"executionAuthorized": False` to the returned envelope of `standard/cohort_comparison.py:compare_matched_cohorts` for parity with `standard/lead_time_cohort.py` and the `operations/dockuri.json` conformance contract in `operations/test_dockuri_manifest.py`.

## Acceptance criteria

- [x] AC-01: `compare_matched_cohorts` returns `"executionAuthorized": False` alongside `"grants_execution_authority": False`.
- [x] AC-02: `tests/test_cohort_comparison.py` asserts `res["executionAuthorized"] is False`.
- [x] AC-03: `ruff`, `tests`, `operations` tests, `wellman check`, and `./project/governance-check.sh` report `GOV-PASS`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
