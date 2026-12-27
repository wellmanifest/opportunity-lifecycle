#!/usr/bin/env python3
"""Check market evidence and say what it proves. It reads no page, contacts nobody and approves nothing."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from matrix_check import check_successor, digest, load

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas/opportunity-market.schema.json"
REQUESTS = ("request_listing", "buyer_message")
# What must come first. A customer can pay before the delivery or after it.
BEFORE = {
    "qualified": set(),
    "quoted": {"qualified"},
    "accepted": {"quoted"},
    "paid": {"accepted"},
    "delivered": {"accepted"},
    "settled": {"paid", "delivered"},
}


def validate(record: Any) -> list[dict[str, str]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(record), key=lambda e: e.json_path)
    if errors:
        return [{"code": "OPL-301", "detail": f"{e.json_path}: {e.message}"} for e in errors]

    found: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        found.append({"code": code, "detail": detail})

    def day(text: str, where: str) -> date | None:
        try:
            return date.fromisoformat(text)
        except ValueError:
            add("OPL-303", f"{where}: {text} is not a date")
            return None

    for name in ("sources", "opportunities"):
        if len({i["id"] for i in record[name]}) != len(record[name]):
            add("OPL-302", f"{name}: an id is used twice")
    sources = {s["id"]: s for s in record["sources"]}

    for source in record["sources"]:
        name, sample = source["id"], source["sample"]
        read = day(source["readAt"], name)
        published = source["publishedAt"] and day(source["publishedAt"], name)
        if read and published and published > read:
            add("OPL-303", f"{name}: published after it was read")
        if sample["total"] is not None and sample["seen"] > sample["total"]:
            add("OPL-303", f"{name}: more seen than exist")
        if source["use"]["state"] != "unknown" and not source["use"]["terms"]:
            add("OPL-304", f"{name}: say which terms allow or prohibit the use")

    for item in record["opportunities"]:
        name = item["id"]
        for entry in item["signals"] + item["competitors"]:
            source = sources.get(entry["source"])
            if source is None:
                add("OPL-302", f"{name}: unknown source {entry['source']}")
            elif source["use"]["state"] != "allowed":
                add("OPL-304", f"{name}: the use of {entry['source']} is {source['use']['state']}")
        reached: dict[str, date | None] = {}
        shown: set[str] = set()
        for step in item["progress"]:
            at = day(step["at"], name)
            if step["stage"] in reached:
                add("OPL-305", f"{name}: {step['stage']} is recorded twice")
            if not BEFORE[step["stage"]] <= reached.keys():
                add("OPL-305", f"{name}: {step['stage']} comes too early")
            elif at and any(earlier and at < earlier for earlier in (reached[s] for s in BEFORE[step["stage"]])):
                add("OPL-305", f"{name}: {step['stage']} has a date before the stage that it needs")
            if step["real"] and BEFORE[step["stage"]] & shown:
                add("OPL-305", f"{name}: a real {step['stage']} cannot follow a demonstration")
            if not step["real"]:
                shown.add(step["stage"])
            reached[step["stage"]] = at
        if item["decision"]["result"] == "reject" and not item["decision"]["evidence"]:
            add("OPL-306", f"{name}: a rejection needs evidence; without it, defer")
        if item["trial"]:
            total = len(item["trial"]["cases"])
            for arm, result in item["trial"]["arms"].items():
                if result and (result["errors"] + result["abstained"] > total or result["severeErrors"] > result["errors"]):
                    add("OPL-307", f"{name}: {arm} has more errors than cases")
    return found


def demand(item: dict[str, Any], sources: dict[str, Any], today: date, max_age: int) -> tuple[str, list[str]]:
    """The strongest thing that the evidence shows, and the recent requests behind it."""
    real = {s["stage"] for s in item["progress"] if s["real"] and date.fromisoformat(s["at"]) <= today}
    read = [s for s in (sources[e["source"]] for e in item["signals"]) if date.fromisoformat(s["readAt"]) <= today]
    requests = [s for s in read if s["kind"] in REQUESTS and s["sample"]["seen"]]
    recent = sorted({s["id"] for s in requests if s["publishedAt"] and (today - date.fromisoformat(s["publishedAt"])).days <= max_age})
    if "paid" in real:
        return "paid", recent
    if "accepted" in real:
        return "accepted", recent
    if recent:
        return "requested", recent
    if requests:
        return "old_or_undated_request", recent
    return ("described" if read else "unknown"), recent


def uplift(trial: dict[str, Any] | None) -> dict[str, Any]:
    """AI helps only when it is cheaper than both other ways and makes no more errors than either of them."""
    total = len(trial["cases"]) if trial else 0
    if trial is None or None in trial["arms"].values() or trial["arms"]["manual"]["abstained"] == total:
        return {"result": "not_measured", "cases": total, "costs": None}
    arms = trial["arms"]
    costs = {k: Fraction(a["minutes"]) * Fraction(trial["costPerMinute"]) + Fraction(a["otherCost"]) for k, a in arms.items()}
    # Somebody still has to do the cases that were left out, so each arm pays for them at the manual price.
    by_hand = costs["manual"] / (total - arms["manual"]["abstained"])
    costs = {k: v + arms[k]["abstained"] * by_hand for k, v in costs.items()}
    ai, others = arms["ai_with_review"], ("manual", "rules")
    if any(ai[f] > arms[o][f] for o in others for f in ("errors", "severeErrors")):
        result = "worse_quality"
    elif all(costs["ai_with_review"] < costs[o] for o in others):
        result = "better_in_this_trial"
    else:
        result = "not_cheaper"
    return {"result": result, "cases": total, "costs": {"unit": trial["unit"], **{k: f"{float(v):.2f}" for k, v in costs.items()}}}


def summarize(record: dict[str, Any], as_of: str, max_age: int) -> dict[str, Any]:
    if found := validate(record):
        raise ValueError(f"{found[0]['code']}: {found[0]['detail']}")
    today = date.fromisoformat(as_of)
    sources = {s["id"]: s for s in record["sources"]}
    rows = []
    for item in record["opportunities"]:
        state, recent = demand(item, sources, today, max_age)
        rows.append({
            "id": item["id"],
            "demand": state,
            "recentRequests": recent,
            "stages": [s["stage"] for s in item["progress"] if s["real"] and date.fromisoformat(s["at"]) <= today],
            "demonstrations": [s["stage"] for s in item["progress"] if not s["real"]],
            "competitorsSeen": len({c["source"] for c in item["competitors"]}) or None,
            "aiUplift": uplift(item["trial"]),
            "decision": item["decision"]["result"],
        })
    return {
        "schema": "wellmanifest.opportunity-lifecycle/market-summary/v1",
        "marketId": record["marketId"],
        "revision": record["revision"],
        "marketDigest": digest(record),
        "asOf": as_of,
        "maxAgeDays": max_age,
        "opportunities": rows,
        "executionAuthorized": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--as-of", required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--max-age", type=int, required=True, metavar="DAYS", help="a request older than this is not recent")
    parser.add_argument("--previous", type=Path, help="the record that this one replaces")
    args = parser.parse_args()
    try:
        record = load(args.record)
        summary = summarize(record, args.as_of, args.max_age)
        if args.previous:
            check_successor(load(args.previous), record, "marketId", validate)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
