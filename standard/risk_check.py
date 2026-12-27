#!/usr/bin/env python3
"""Check a risk record and calculate its ranges. It starts nothing and approves nothing."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from matrix_check import check_successor, digest, load

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas/opportunity-risk.schema.json"
Z95 = Decimal("1.959963984540054")
ZERO, ONE, STEP = Decimal(0), Decimal(1), Decimal("0.000001")
Range = tuple[Decimal, Decimal]


def show(values: Range | None) -> dict[str, str] | None:
    """Round outwards, so that rounding never makes a range look more certain."""
    if values is None:
        return None
    low = values[0].quantize(STEP, ROUND_FLOOR)
    high = values[1].quantize(STEP, ROUND_CEILING)
    return {"low": f"{low:f}", "high": f"{high:f}"}


def wilson(successes: int, total: int) -> Range:
    p, n, z2 = Decimal(successes) / total, Decimal(total), Z95 * Z95
    centre = p + z2 / (2 * n)
    margin = Z95 * (p * (1 - p) / n + z2 / (4 * n * n)).sqrt()
    scale = 1 + z2 / n
    low = ZERO if successes == 0 else (centre - margin) / scale
    high = ONE if successes == total else (centre + margin) / scale
    return low, high


def probability(estimate: dict[str, Any]) -> Range | None:
    """None means unknown. An outcome that nobody knows widens the range in both directions."""
    if estimate["method"] == "unknown":
        return None
    if estimate["method"] == "documented_range":
        return Decimal(estimate["low"]), Decimal(estimate["high"])
    count = Counter(o["occurred"] for o in estimate["outcomes"])
    return wilson(count["yes"], count.total())[0], wilson(count["yes"] + count["unknown"], count.total())[1]


def at_least_one(ranges: list[Range | None], independent: bool) -> Range | None:
    if not ranges:
        return None
    known = [r or (ZERO, ONE) for r in ranges]
    if not independent:
        return max(low for low, _ in known), min(ONE, sum((high for _, high in known), ZERO))
    none_low = none_high = ONE
    for low, high in known:
        none_low, none_high = none_low * (1 - high), none_high * (1 - low)
    return 1 - none_high, 1 - none_low


def validate(record: Any) -> list[dict[str, str]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(record), key=lambda e: e.json_path)
    if errors:
        return [{"code": "OPL-101", "detail": f"{e.json_path}: {e.message}"} for e in errors]

    found: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        found.append({"code": code, "detail": detail})

    def ordered(item: dict[str, Any] | None, where: str) -> None:
        if item and Decimal(item["low"]) > Decimal(item["high"]):
            add("OPL-103", f"{where}: low is above high")

    for name in ("events", "commonCauses", "options"):
        if len({i["id"] for i in record[name]}) != len(record[name]):
            add("OPL-102", f"{name}: an id is used twice")
    kinds = {e["id"]: e["kind"] for e in record["events"]}

    for event in record["events"]:
        name, estimate = event["id"], event["estimate"]
        if event["kind"] == "success" and event["loss"]:
            add("OPL-104", f"{name}: record a loss as a separate harm")
        ordered(event["loss"], name)
        if estimate["method"] == "documented_range":
            ordered(estimate, name)
            if Decimal(estimate["high"]) > 1:
                add("OPL-103", f"{name}: a probability is above 1")
        if estimate["method"] == "wilson_95":
            sources = [o["evidence"] for o in estimate["outcomes"]]
            if len(set(sources)) != len(sources):
                add("OPL-105", f"{name}: one outcome is counted twice")

    for cause in record["commonCauses"]:
        for name in cause["prevents"]:
            if kinds.get(name) != "success":
                add("OPL-102", f"{cause['id']}: {name} is not a success event")
        if record["independence"] and len(cause["prevents"]) > 1:
            add("OPL-106", f"{cause['id']}: events with a common cause are not independent")

    for option in record["options"]:
        for name in option["events"]:
            if name not in kinds:
                add("OPL-102", f"{option['id']}: unknown event {name}")
        if len({g["gap"] for g in option["gaps"]}) != len(option["gaps"]):
            add("OPL-102", f"{option['id']}: a gap is listed twice")
        for gap in option["gaps"]:
            ordered(gap["costToResolve"], gap["gap"])
            if gap["state"] == "resolved" and not gap["assessment"]:
                add("OPL-107", f"{gap['gap']}: a resolved gap needs the digest of its assessment")
    return found


def summarize(record: dict[str, Any]) -> dict[str, Any]:
    if found := validate(record):
        raise ValueError(f"{found[0]['code']}: {found[0]['detail']}")
    with localcontext() as context:
        context.prec = 50
        return _summarize(record)


def _summarize(record: dict[str, Any]) -> dict[str, Any]:
    ranges = {e["id"]: probability(e["estimate"]) for e in record["events"]}
    successes = [e["id"] for e in record["events"] if e["kind"] == "success"]
    independent = record["independence"] is not None

    events = []
    for event in record["events"]:
        chance, loss, harm = ranges[event["id"]], event["loss"], event["kind"] == "harm"
        shown = show(chance)
        expected = None
        if harm and chance and loss:
            expected = {"unit": loss["unit"], **show((chance[0] * Decimal(loss["low"]), chance[1] * Decimal(loss["high"])))}
        events.append({
            "id": event["id"],
            "kind": event["kind"],
            "probability": shown,
            "expectedLoss": expected,
            "largestLoss": {"unit": loss["unit"], "amount": loss["high"]} if loss else None,
            "priorityReading": shown and shown["high" if harm else "low"],
        })

    options = []
    for option in record["options"]:
        states = {c["state"] for c in option["constraints"]}
        open_gaps = [g for g in option["gaps"] if g["state"] != "resolved"]
        if "prohibited" in states:
            state = "prohibited"
        elif not states or "unknown" in states or open_gaps:
            state = "blocked"
        else:
            state = "ready_for_review"
        options.append({
            "id": option["id"],
            "state": state,
            "prohibitedBy": [c["reference"] for c in option["constraints"] if c["state"] == "prohibited"],
            "unknownConstraints": [c["reference"] for c in option["constraints"] if c["state"] == "unknown"],
            "blockingGaps": [{k: g[k] for k in ("gap", "state", "costToResolve")} for g in open_gaps],
            "events": option["events"],
        })

    return {
        "schema": "wellmanifest.opportunity-lifecycle/risk-summary/v1",
        "riskId": record["riskId"],
        "revision": record["revision"],
        "riskDigest": digest(record),
        "events": events,
        "atLeastOneSuccess": {
            "assumption": "independent" if independent else "none",
            "probability": show(at_least_one([ranges[name] for name in successes], independent)),
        },
        "commonCauses": [
            {"id": c["id"], "lost": c["prevents"], "remaining": [n for n in successes if n not in c["prevents"]]}
            for c in record["commonCauses"]
        ],
        "options": options,
        "executionAuthorized": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--previous", type=Path, help="the record that this one replaces")
    args = parser.parse_args()
    try:
        record = load(args.record)
        summary = summarize(record)
        if args.previous:
            check_successor(load(args.previous), record, "riskId", validate)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
