# Ticket 015: Add read-only matched-ID cohort comparison qualifier for Atlas r6.58

- **ID**: ticket-015
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Authorization**: SESSION_EXECUTION_AUTHORIZATION

## Goal and scope

Add standalone pure-stdlib module `standard/cohort_comparison.py` and unit tests `tests/test_cohort_comparison.py` addressing Atlas r6.58 item 5: strict matched-ID cohort comparisons across non-overlapping UTC windows without imputing missing durations (`n == 0` yields `p50_seconds = None`), rejecting overlapping windows and disjoint cohorts with zero common keys.

## Acceptance criteria

- [x] AC-01: `standard/cohort_comparison.py` implements `compare_matched_cohorts(...)` with fail-closed findings, exact/partial/not-comparable classification, and HOLD invariants.
- [x] AC-02: `tests/test_cohort_comparison.py` covers exact match (Reactor #74-like metrics), partial match, overlapping/disjoint windows, duplicate keys, invalid records, and secret/host-path/Luhn-PAN scanning.
- [x] AC-03: `ruff`, `tests`, `operations` tests, `wellman check`, and `./project/governance-check.sh` report `GOV-PASS`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
