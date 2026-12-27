"""Tests of the opportunity matrix (ol-02)."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "standard"))

from matrix_check import check_successor, combinations, load, summarize, validate

EXAMPLE = ROOT / "examples/bicycle-service.json"


def codes(matrix: dict) -> set[str]:
    return {item["code"] for item in validate(matrix)}


def blank(sizes: list[int]) -> dict:
    return {
        "schema": "wellmanifest.opportunity-lifecycle/matrix/v1",
        "matrixId": "blank",
        "revision": 1,
        "dimensions": [{"id": f"d{i}", "values": [f"v{j}" for j in range(n)]} for i, n in enumerate(sizes)],
        "assessments": [],
        "hypotheses": [],
        "executionAuthorized": False,
    }


class MatrixTests(unittest.TestCase):
    def setUp(self) -> None:
        self.matrix = load(EXAMPLE)

    def test_example_states(self) -> None:
        summary = summarize(self.matrix)
        self.assertEqual(summary["combinations"], 12)
        self.assertEqual(summary["states"], {"compatible": 1, "inconsistent": 4, "unreviewed": 7})
        self.assertEqual(summary["selectedByHypotheses"], {"compatible": 0, "inconsistent": 0, "unreviewed": 2})
        compatible = [r["values"] for r in combinations(self.matrix) if r["state"] == "compatible"]
        self.assertEqual(compatible, [{"place": "workshop", "work": "brake_adjustment", "channel": "own_form"}])

    def test_a_pair_that_nobody_assessed_is_unreviewed_and_stays_listed(self) -> None:
        matrix = blank([6, 6, 6, 5, 3])
        summary = summarize(matrix)
        self.assertEqual(summary["combinations"], 3240)
        self.assertEqual(summary["states"]["unreviewed"], 3240)

    def test_a_hypothesis_selects_but_changes_no_state(self) -> None:
        matrix = blank([6, 6, 6, 5, 3])
        for i in range(9):
            select = {"d0": f"v{i % 6}", "d1": f"v{i // 6}", "d2": "v0", "d3": "v0"}
            matrix["hypotheses"].append({"id": f"h{i}", "select": select, "reason": "to examine"})
        summary = summarize(matrix)
        self.assertEqual(summary["selectedByHypotheses"], {"compatible": 0, "inconsistent": 0, "unreviewed": 27})
        self.assertEqual(summary["states"]["unreviewed"], 3240)

    def test_one_inconsistent_pair_is_enough_and_is_named(self) -> None:
        row = next(r for r in combinations(self.matrix) if r["values"]["work"] == "frame_welding" and r["values"]["place"] == "at_customer")
        self.assertEqual(row["state"], "inconsistent")
        self.assertEqual(row["inconsistentPairs"], [{"place": "at_customer", "work": "frame_welding"}])
        self.assertTrue(row["unreviewedPairs"])

    def test_missing_information_cannot_exclude_or_confirm(self) -> None:
        for result in ("inconsistent", "compatible"):
            matrix = copy.deepcopy(self.matrix)
            matrix["assessments"][-1]["result"] = result
            self.assertEqual(codes(matrix), {"OPL-004"})
        self.matrix["assessments"][0]["result"] = "unreviewed"
        self.assertEqual(codes(self.matrix), {"OPL-004"})

    def test_empirical_and_normative_reasons_need_evidence(self) -> None:
        for kind in ("empirical", "normative"):
            self.matrix["assessments"][0]["reason"]["kind"] = kind
            self.assertEqual(codes(self.matrix), {"OPL-005"})

    def test_every_assessment_needs_a_reason(self) -> None:
        del self.matrix["assessments"][0]["reason"]
        self.assertEqual(codes(self.matrix), {"OPL-001"})

    def test_there_is_no_place_for_a_score_or_a_permission(self) -> None:
        for field in ("score", "probability", "price"):
            matrix = copy.deepcopy(self.matrix)
            matrix["assessments"][0][field] = 0.8
            self.assertEqual(codes(matrix), {"OPL-001"})
        self.matrix["executionAuthorized"] = True
        self.assertEqual(codes(self.matrix), {"OPL-001"})

    def test_unknown_values_and_repeats_are_refused(self) -> None:
        wrong = copy.deepcopy(self.matrix)
        wrong["hypotheses"][0]["select"]["place"] = "elsewhere"
        self.assertEqual(codes(wrong), {"OPL-002"})
        twice = copy.deepcopy(self.matrix)
        again = copy.deepcopy(twice["assessments"][0])
        again["pair"] = dict(reversed(again["pair"].items()))
        twice["assessments"].append(again)
        self.assertEqual(codes(twice), {"OPL-003"})
        self.matrix["dimensions"].append(copy.deepcopy(self.matrix["dimensions"][0]))
        self.assertEqual(codes(self.matrix), {"OPL-002"})

    def test_too_many_combinations_are_refused(self) -> None:
        self.assertEqual(codes(blank([101, 100, 100])), {"OPL-006"})

    def test_a_change_needs_the_next_revision(self) -> None:
        new = copy.deepcopy(self.matrix)
        check_successor(self.matrix, new)
        new["hypotheses"] = []
        for revision in (1, 3):
            new["revision"] = revision
            with self.assertRaisesRegex(ValueError, "OPL-007"):
                check_successor(self.matrix, new)
        new["revision"] = 2
        check_successor(self.matrix, new)

    def test_the_command_gives_the_same_answer_each_time(self) -> None:
        command = [sys.executable, str(ROOT / "standard/matrix_check.py"), str(EXAMPLE)]
        first, second = (subprocess.run(command, capture_output=True, text=True, check=True).stdout for _ in range(2))
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first), summarize(self.matrix))
        rows = subprocess.run([*command, "--list"], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual([json.loads(r) for r in rows], list(combinations(self.matrix)))

    def test_the_command_refuses_a_repeated_key(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "matrix.json")
            path.write_text('{"schema": 1, "schema": 2}', encoding="utf-8")
            run = subprocess.run([sys.executable, str(ROOT / "standard/matrix_check.py"), str(path)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("duplicate JSON key", run.stderr)


if __name__ == "__main__":
    unittest.main()
