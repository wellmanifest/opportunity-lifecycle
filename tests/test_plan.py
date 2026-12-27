"""Tests of the staged plan (ol-04)."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "standard"))

from matrix_check import check_successor, digest, load
from plan_check import summarize, validate

PLAN, RISK = ROOT / "examples/bicycle-plan.json", ROOT / "examples/bicycle-risk.json"
TODAY = "2026-12-27"


class PlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan, self.risk = load(PLAN), load(RISK)

    def codes(self) -> set[str]:
        return {item["code"] for item in validate(self.plan)}

    def summary(self, as_of: str = TODAY) -> dict:
        return summarize(self.plan, self.risk, as_of)

    def path(self, name: str = "small_steps", as_of: str = TODAY) -> dict:
        return next(p for p in self.summary(as_of)["paths"] if p["id"] == name)

    def settle_risk(self) -> None:
        self.risk["options"][0]["gaps"] = []
        self.plan["riskDigest"] = digest(self.risk)

    def fact(self, stage: str = "one_visit", succeeded: bool = True, at: str = "2026-12-20", received: str = "150") -> None:
        self.plan["facts"].append({"stage": stage, "at": at, "succeeded": succeeded, "spent": "60", "received": received, "evidence": f"urn:example:receipt:{stage}"})

    def test_example_is_valid_and_compared(self) -> None:
        self.assertEqual(self.codes(), set())
        path = self.path()
        self.assertEqual((path["worstChange"], path["largestRegret"]), ("-60", "60"))
        self.assertEqual([o["change"] for o in path["outcomes"]], ["1190", "-60"])
        self.assertEqual(self.summary()["doingNothing"], {"largestRegret": "1190"})

    def test_a_prohibited_option_closes_the_path(self) -> None:
        path = self.path("from_portal")
        self.assertEqual((path["state"], path["next"], path["outcomes"]), ("closed", None, []))
        self.assertEqual(path["closedBy"], [{"stage": "portal_leads", "reason": "option_prohibited"}])

    def test_a_prohibited_later_stage_also_closes_the_path(self) -> None:
        self.settle_risk()
        self.plan["paths"][2]["stages"].reverse()
        self.assertEqual(self.path("from_portal")["state"], "closed")

    def test_a_blocked_option_and_each_gate_stop_the_next_stage(self) -> None:
        self.assertEqual(self.path()["waitingFor"], ["option_blocked"])
        self.settle_risk()
        self.assertEqual(self.path()["state"], "ready_for_review")
        self.plan["stages"][0]["gates"][0].update(state="unknown")
        self.assertEqual((self.path()["state"], self.path()["waitingFor"]), ("blocked", ["payer_unknown"]))

    def test_an_old_confirmation_does_not_count(self) -> None:
        self.settle_risk()
        self.assertEqual(self.path(as_of="2027-01-31")["state"], "ready_for_review")
        self.assertEqual(self.path(as_of="2027-02-01")["waitingFor"], ["payer_out_of_date", "scope_and_price_out_of_date"])

    def test_a_refusal_closes_the_path_unless_there_is_an_alternative(self) -> None:
        self.settle_risk()
        gate = self.plan["stages"][0]["gates"][0]
        gate["state"] = "refused"
        self.assertEqual(self.path()["closedBy"], [{"stage": "one_visit", "reason": "payer_refused"}])
        gate["alternatives"] = ["https://other-customer.example"]
        self.assertEqual((self.path()["state"], self.path()["waitingFor"]), ("blocked", ["payer_refused"]))

    def test_the_reserve_stops_a_path(self) -> None:
        self.settle_risk()
        self.plan["cash"]["reserve"] = "1700"
        self.assertEqual(self.path()["waitingFor"], ["reserve_at_risk"])

    def test_an_unknown_way_out_gives_no_number(self) -> None:
        path = self.path("buy_first")
        self.assertEqual(path["withoutExit"], ["own_van"])
        self.assertEqual((path["worstChange"], path["largestRegret"], path["outcomes"][1]["change"]), (None, None, None))
        self.assertIn("reserve_at_risk", path["waitingFor"])

    def test_the_only_partner_is_named(self) -> None:
        self.plan["stages"][1]["gates"][1]["alternatives"] = []
        self.assertEqual(self.path()["singlePartner"], ["ten_visits"])

    def test_a_new_fact_changes_the_result(self) -> None:
        self.settle_risk()
        self.fact()
        path = self.path()
        self.assertEqual((path["next"], path["waitingFor"]), ("ten_visits", ["payer_unknown", "partner_unknown"]))
        self.assertEqual([o["change"] for o in path["outcomes"]], ["1100", "-500"])
        self.assertEqual(self.summary()["cash"]["now"], "2090")
        self.assertEqual(self.summary()["violations"], [])
        before = self.path(as_of="2026-12-19")
        self.assertEqual(before["next"], "one_visit")

    def test_a_failed_stage_closes_only_the_paths_that_need_it(self) -> None:
        self.settle_risk()
        self.fact(succeeded=False, received="0")
        self.assertEqual(self.path()["closedBy"], [{"stage": "one_visit", "reason": "failed"}])
        self.assertEqual(self.path("buy_first")["state"], "blocked")

    def test_a_finished_path_has_no_next_stage(self) -> None:
        self.settle_risk()
        self.fact()
        self.fact("ten_visits")
        self.assertEqual((self.path()["state"], self.path()["next"]), ("finished", None))

    def test_a_stage_done_past_a_gate_is_reported(self) -> None:
        self.fact("ten_visits")
        reasons = [v["reason"] for v in self.summary()["violations"]]
        self.assertEqual(reasons, ["earlier_stage_not_finished", "option_blocked", "payer_unknown", "partner_unknown"])

    def test_the_plan_is_tied_to_one_risk_record(self) -> None:
        self.risk["options"][0]["gaps"] = []
        with self.assertRaisesRegex(ValueError, "OPL-206"):
            self.summary()

    def test_wrong_plans_are_refused(self) -> None:
        cases = {
            "OPL-201": lambda p: p.update(executionAuthorized=True),
            "OPL-202": lambda p: p["scenarios"][0]["stages"].pop("own_van"),
            "OPL-203": lambda p: p["stages"][0]["gates"][0].update(validUntil="2027-02-30"),
            "OPL-204": lambda p: p["stages"][0]["gates"][0].update(validUntil=None),
            "OPL-205": lambda p: p["scenarios"][0]["stages"]["portal_leads"].update(receives="10"),
        }
        original = self.plan
        for code, change in cases.items():
            self.plan = copy.deepcopy(original)
            change(self.plan)
            self.assertEqual(self.codes(), {code})
        self.plan = copy.deepcopy(original)
        self.plan["scenarios"][1]["stages"]["one_visit"]["receives"] = "1"
        self.assertEqual(self.codes(), {"OPL-205"})
        self.plan = copy.deepcopy(original)
        self.plan["paths"][0]["id"] = "do_nothing"
        self.assertEqual(self.codes(), {"OPL-201"})

    def test_a_change_needs_the_next_revision(self) -> None:
        old = copy.deepcopy(self.plan)
        self.fact()
        with self.assertRaisesRegex(ValueError, "OPL-007"):
            check_successor(old, self.plan, "planId", validate)
        self.plan["revision"] = 2
        check_successor(old, self.plan, "planId", validate)

    def test_the_command_gives_the_same_answer(self) -> None:
        command = [sys.executable, str(ROOT / "standard/plan_check.py"), str(PLAN), str(RISK), "--as-of", TODAY]
        run = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout), self.summary())


if __name__ == "__main__":
    unittest.main()
