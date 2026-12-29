# Ticket 013: Add read-only same-cohort lead-time and waiting-owner evaluator

- **ID**: ticket-013
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-29
- **Authorization**: `SESSION_EXECUTION_AUTHORIZATION` (user requested continuing Atlas r6.57 deliverables with `cotutorial` for decisions and operations)

## Goal and scope

Implement Atlas r6.57 item 3 (`THROUGHPUT.md`): a read-only, pure Python 3.11+ stdlib
same-cohort before/after lead-time and waiting-owner evaluator in `standard/lead_time_cohort.py`
with zero timestamp imputation, strict `n == 0 -> UNKNOWN`, independent acceptance enforcement,
and HOLD invariants, covered by unit tests in `tests/test_lead_time_cohort.py`.

## Acceptance criteria

- [x] AC-01: `standard/lead_time_cohort.py` evaluates same-cohort before/after windows with exact median/p90 lead times, waiting-owner bottleneck ranking, zero timestamp imputation, strict `UNKNOWN` on `n == 0`, fail-closed cohort mismatch/overlap/secret/host-path checks, and HOLD invariants; unit tests in `tests/test_lead_time_cohort.py` and existing suite pass.
- [x] AC-02: `wellman check` and `./project/governance-check.sh` pass with 0 governance errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
