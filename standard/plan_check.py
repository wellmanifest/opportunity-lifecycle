#!/usr/bin/env python3
"""Check a staged plan and compare its paths. It starts nothing and approves nothing."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

import risk_check
from matrix_check import check_successor, digest, load

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas/opportunity-plan.schema.json"
ZERO = Decimal(0)


def validate(plan: Any) -> list[dict[str, str]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(plan), key=lambda e: e.json_path)
    if errors:
        return [{"code": "OPL-201", "detail": f"{e.json_path}: {e.message}"} for e in errors]

    found: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        found.append({"code": code, "detail": detail})

    def real_date(text: str | None, where: str) -> None:
        try:
            date.fromisoformat(text or "2000-01-01")
        except ValueError:
            add("OPL-203", f"{where}: {text} is not a date")

    for name in ("stages", "paths", "scenarios"):
        if len({i["id"] for i in plan[name]}) != len(plan[name]):
            add("OPL-202", f"{name}: an id is used twice")
    stages = {s["id"]: s for s in plan["stages"]}

    for stage in plan["stages"]:
        kinds = [g["kind"] for g in stage["gates"]]
        if len(set(kinds)) != len(kinds):
            add("OPL-202", f"{stage['id']}: a kind of gate is used twice")
        for gate in stage["gates"]:
            real_date(gate["validUntil"], stage["id"])
            if gate["state"] == "confirmed" and not (gate["evidence"] and gate["validUntil"]):
                add("OPL-204", f"{stage['id']}: a confirmed {gate['kind']} needs evidence and an end date")
    for path in plan["paths"]:
        for name in path["stages"]:
            if name not in stages:
                add("OPL-202", f"{path['id']}: unknown stage {name}")
    for scenario in plan["scenarios"]:
        if scenario["stages"].keys() != stages.keys():
            add("OPL-202", f"{scenario['id']}: must describe each stage exactly once")
        for name, result in scenario["stages"].items():
            paid = Decimal(result["receives"]) > 0
            if paid and not result["succeeds"]:
                add("OPL-205", f"{scenario['id']}: {name} fails but receives money")
            if paid and "payer" not in [g["kind"] for g in stages.get(name, {"gates": []})["gates"]]:
                add("OPL-205", f"{scenario['id']}: {name} receives money but has no payer gate")
    if len({f["stage"] for f in plan["facts"]}) != len(plan["facts"]):
        add("OPL-202", "a stage has two facts")
    for fact in plan["facts"]:
        real_date(fact["at"], "facts")
        if fact["stage"] not in stages:
            add("OPL-202", f"facts: unknown stage {fact['stage']}")
    return found


def walk(names: list[str], stages: dict[str, Any], scenario: dict[str, Any], cash: Decimal, reserve: Decimal) -> dict[str, Any]:
    """Follow the remaining stages of one path in one scenario. The change is None when it is not known."""
    start = lowest = cash
    failed = None
    for name in names:
        result = scenario["stages"][name]
        cash -= Decimal(result["spends"])
        lowest = min(lowest, cash)
        if not result["succeeds"]:
            failed = name
            way_out = stages[name]["exit"]
            if way_out is None:
                return {"scenario": scenario["id"], "failsAt": name, "change": None, "lowestCash": None, "keepsReserve": False}
            cash -= Decimal(way_out["cost"])
            lowest = min(lowest, cash)
            break
        cash += Decimal(result["receives"])
    return {"scenario": scenario["id"], "failsAt": failed, "change": cash - start, "lowestCash": lowest, "keepsReserve": lowest >= reserve}


def summarize(plan: dict[str, Any], risk: dict[str, Any], as_of: str) -> dict[str, Any]:
    if found := validate(plan):
        raise ValueError(f"{found[0]['code']}: {found[0]['detail']}")
    today = date.fromisoformat(as_of)
    options = {o["id"]: o["state"] for o in risk_check.summarize(risk)["options"]}
    if plan["riskDigest"] != digest(risk):
        raise ValueError("OPL-206: the plan was made for another risk record")
    stages = {s["id"]: s for s in plan["stages"]}
    if missing := sorted({s["option"] for s in stages.values()} - options.keys()):
        raise ValueError(f"OPL-202: the risk record has no option {missing[0]}")

    facts = {f["stage"]: f for f in plan["facts"] if date.fromisoformat(f["at"]) <= today}
    done = {name for name, fact in facts.items() if fact["succeeded"]}
    reserve = Decimal(plan["cash"]["reserve"])
    cash = Decimal(plan["cash"]["available"])
    cash += sum((Decimal(f["received"]) - Decimal(f["spent"]) for f in facts.values()), ZERO)

    def obstacles(name: str) -> tuple[list[str], list[str]]:
        """What closes a stage for good, and what it still waits for."""
        closed, waiting = [], []
        state = options[stages[name]["option"]]
        if state == "prohibited":
            closed.append("option_prohibited")
        elif state == "blocked":
            waiting.append("option_blocked")
        for gate in stages[name]["gates"]:
            if gate["state"] == "refused":
                (waiting if gate["alternatives"] else closed).append(f"{gate['kind']}_refused")
            elif gate["state"] == "unknown":
                waiting.append(f"{gate['kind']}_unknown")
            elif date.fromisoformat(gate["validUntil"]) < today:
                waiting.append(f"{gate['kind']}_out_of_date")
        return closed, waiting

    paths = []
    for path in plan["paths"]:
        left = [n for n in path["stages"] if n not in done]
        closed = [{"stage": n, "reason": r} for n in left for r in obstacles(n)[0]]
        closed += [{"stage": n, "reason": "failed"} for n in left if n in facts]
        waiting = obstacles(left[0])[1] if left else []
        outcomes = [] if closed else [walk(left, stages, s, cash, reserve) for s in plan["scenarios"]]
        if left and not closed and not all(o["keepsReserve"] for o in outcomes):
            waiting.append("reserve_at_risk")
        state = "closed" if closed else "finished" if not left else "blocked" if waiting else "ready_for_review"
        paths.append({
            "id": path["id"],
            "state": state,
            "next": left[0] if left and not closed else None,
            "closedBy": closed,
            "waitingFor": waiting if not closed else [],
            "withoutExit": [n for n in left if stages[n]["exit"] is None],
            "singlePartner": [n for n in left for g in stages[n]["gates"] if g["kind"] == "partner" and not g["alternatives"]],
            "outcomes": outcomes,
        })

    # Doing nothing changes no cash, so it is always one of the compared choices.
    best = {
        s["id"]: max([ZERO, *(o["change"] for p in paths for o in p["outcomes"] if o["scenario"] == s["id"] and o["change"] is not None)])
        for s in plan["scenarios"]
    }
    for path in paths:
        changes = [o["change"] for o in path["outcomes"]]
        known = bool(changes) and None not in changes
        path["worstChange"] = f"{min(changes):f}" if known else None
        path["largestRegret"] = f"{max(best[o['scenario']] - o['change'] for o in path['outcomes']):f}" if known else None
        for outcome in path["outcomes"]:
            for key in ("change", "lowestCash"):
                outcome[key] = None if outcome[key] is None else f"{outcome[key]:f}"

    violations = []
    for name in facts:
        before = [p["stages"][: p["stages"].index(name)] for p in plan["paths"] if name in p["stages"]]
        if before and not any(set(b) <= done for b in before):
            violations.append({"stage": name, "reason": "earlier_stage_not_finished"})
        if options[stages[name]["option"]] != "ready_for_review":
            violations.append({"stage": name, "reason": f"option_{options[stages[name]['option']]}"})
        for gate in stages[name]["gates"]:
            if gate["state"] != "confirmed":
                violations.append({"stage": name, "reason": f"{gate['kind']}_{gate['state']}"})

    return {
        "schema": "wellmanifest.opportunity-lifecycle/plan-summary/v1",
        "planId": plan["planId"],
        "revision": plan["revision"],
        "planDigest": digest(plan),
        "riskDigest": plan["riskDigest"],
        "asOf": as_of,
        "cash": {"unit": plan["cash"]["unit"], "now": f"{cash:f}", "reserve": f"{reserve:f}"},
        "doingNothing": {"largestRegret": f"{max(best.values()):f}"},
        "paths": paths,
        "violations": violations,
        "executionAuthorized": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("risk", type=Path)
    parser.add_argument("--as-of", required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--previous", type=Path, help="the plan that this one replaces")
    args = parser.parse_args()
    try:
        plan = load(args.plan)
        summary = summarize(plan, load(args.risk), args.as_of)
        if args.previous:
            check_successor(load(args.previous), plan, "planId", validate)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
