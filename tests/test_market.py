"""Tests of the market evidence (ol-05)."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "standard"))

from market_check import summarize, validate
from matrix_check import check_successor, load

EXAMPLE = ROOT / "examples/bicycle-market.json"
TODAY = "2026-12-27"


def step(stage: str, at: str = "2026-12-24", real: bool = True) -> dict:
    return {"stage": stage, "at": at, "evidence": f"urn:example:{stage}:1", "real": real}


class MarketTests(unittest.TestCase):
    def setUp(self) -> None:
        self.record = load(EXAMPLE)
        self.visits, self.courses = self.record["opportunities"]
        self.sources = {s["id"]: s for s in self.record["sources"]}

    def codes(self) -> set[str]:
        return {item["code"] for item in validate(self.record)}

    def row(self, index: int = 0, as_of: str = TODAY, max_age: int = 14) -> dict:
        return summarize(self.record, as_of, max_age)["opportunities"][index]

    def test_example(self) -> None:
        self.assertEqual(self.codes(), set())
        self.assertEqual((self.row()["demand"], self.row()["recentRequests"]), ("requested", ["own_form", "portal"]))
        self.assertEqual(self.row(1)["demand"], "old_or_undated_request")

    def test_a_description_is_not_demand(self) -> None:
        self.courses["signals"] = [{"source": "rival_shop", "says": "Says that everybody wants courses."}]
        self.assertEqual(self.row(1)["demand"], "described")
        self.courses["signals"] = []
        self.assertEqual(self.row(1)["demand"], "unknown")

    def test_a_request_must_be_recent_dated_and_seen(self) -> None:
        self.visits["progress"] = []
        self.assertEqual(self.row(max_age=5)["recentRequests"], ["own_form"])
        self.assertEqual(self.row(max_age=1)["demand"], "old_or_undated_request")
        for name in ("portal", "own_form"):
            self.sources[name]["publishedAt"] = None
        self.assertEqual(self.row()["demand"], "old_or_undated_request")
        for name in ("portal", "own_form"):
            self.sources[name]["sample"]["seen"] = 0
        self.assertEqual(self.row()["demand"], "described")

    def test_a_page_read_later_is_left_out_of_an_earlier_view(self) -> None:
        self.assertEqual(self.row(as_of="2026-12-26")["demand"], "unknown")

    def test_only_real_steps_count(self) -> None:
        self.visits["progress"] += [step("accepted"), step("paid")]
        self.assertEqual(self.row()["demand"], "paid")
        self.visits["progress"][-1]["real"] = False
        self.assertEqual((self.row()["demand"], self.row()["demonstrations"]), ("accepted", ["paid"]))

    def test_a_real_payment_cannot_follow_a_shown_acceptance(self) -> None:
        self.visits["progress"] += [step("accepted", real=False), step("paid")]
        self.assertEqual(self.codes(), {"OPL-305"})

    def test_stages_cannot_be_skipped_repeated_or_reversed(self) -> None:
        start = copy.deepcopy(self.visits["progress"])
        for extra in ([step("paid")], [step("quoted")], [step("accepted", "2026-12-01")], [step("accepted"), step("paid"), step("settled")]):
            self.visits["progress"] = start + extra
            self.assertEqual(self.codes(), {"OPL-305"})
        for order in (("paid", "delivered"), ("delivered", "paid")):
            self.visits["progress"] = [*start, step("accepted"), *map(step, order), step("settled")]
            self.assertEqual(self.codes(), set())

    def test_a_source_that_may_not_be_used_supports_nothing(self) -> None:
        self.sources["portal"]["use"]["state"] = "prohibited"
        self.assertEqual(self.codes(), {"OPL-304"})
        self.visits["signals"].pop(0)
        self.assertEqual(self.codes(), set())
        self.sources["portal"]["use"]["terms"] = None
        self.assertEqual(self.codes(), {"OPL-304"})

    def test_a_rejection_needs_evidence(self) -> None:
        self.courses["decision"]["result"] = "reject"
        self.assertEqual(self.codes(), {"OPL-306"})
        self.courses["decision"]["evidence"] = ["https://town.example/ban"]
        self.assertEqual(self.codes(), set())

    def test_no_competitor_seen_is_not_no_competition(self) -> None:
        self.assertIsNone(self.row(1)["competitorsSeen"])

    def test_ai_is_compared_with_both_other_ways(self) -> None:
        arms = self.visits["trial"]["arms"]
        self.assertEqual(self.row()["aiUplift"], {"result": "better_in_this_trial", "cases": 5, "costs": {"unit": "PLN", "manual": "200.00", "rules": "160.00", "ai_with_review": "136.00"}})
        arms["rules"]["abstained"] = 0
        self.assertEqual(self.row()["aiUplift"]["result"], "not_cheaper")
        arms["ai_with_review"].update(errors=2)
        self.assertEqual(self.row()["aiUplift"]["result"], "worse_quality")
        arms["ai_with_review"].update(errors=1, severeErrors=1)
        self.assertEqual(self.row()["aiUplift"]["result"], "worse_quality")
        arms["rules"] = None
        self.assertEqual(self.row()["aiUplift"]["result"], "not_measured")

    def test_ai_that_leaves_out_every_case_saves_nothing(self) -> None:
        self.visits["trial"]["arms"]["ai_with_review"].update(minutes="0", otherCost="1", errors=0, abstained=5)
        self.assertEqual(self.row()["aiUplift"]["result"], "not_cheaper")
        self.visits["trial"]["arms"]["manual"].update(errors=0, abstained=5)
        self.assertEqual(self.row()["aiUplift"]["result"], "not_measured")

    def test_wrong_records_are_refused(self) -> None:
        original = self.record
        cases = {
            "OPL-301": lambda r: r["opportunities"][0].update(probability=0.4),
            "OPL-302": lambda r: r["opportunities"][0]["signals"][0].update(source="nothing"),
            "OPL-303": lambda r: r["sources"][0].update(publishedAt="2026-12-28"),
            "OPL-307": lambda r: r["opportunities"][0]["trial"]["arms"]["rules"].update(errors=4),
        }
        for code, change in cases.items():
            self.record = copy.deepcopy(original)
            change(self.record)
            self.assertEqual(self.codes(), {code})
        for change in ({"readAt": "2026-02-30"}, {"sample": {"seen": 2, "total": 1, "depth": "All."}}):
            self.record = copy.deepcopy(original)
            self.record["sources"][2].update(change)
            self.assertEqual(self.codes(), {"OPL-303"})

    def test_a_change_needs_the_next_revision(self) -> None:
        old = copy.deepcopy(self.record)
        self.visits["trial"] = None
        with self.assertRaisesRegex(ValueError, "OPL-007"):
            check_successor(old, self.record, "marketId", validate)

    def test_the_command_gives_the_same_answer(self) -> None:
        command = [sys.executable, str(ROOT / "standard/market_check.py"), str(EXAMPLE), "--as-of", TODAY, "--max-age", "14"]
        run = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout), summarize(self.record, TODAY, 14))


if __name__ == "__main__":
    unittest.main()
