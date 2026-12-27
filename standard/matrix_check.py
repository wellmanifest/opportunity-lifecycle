#!/usr/bin/env python3
"""Check an opportunity matrix and list its combinations. It starts nothing and approves nothing."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas/opportunity-matrix.schema.json"
LIMIT = 1_000_000
RESULTS = ("compatible", "inconsistent", "unreviewed")
Pair = frozenset[tuple[str, str]]


def digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def load(path: Path) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON key")
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def validate(matrix: Any) -> list[dict[str, str]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(matrix), key=lambda e: e.json_path)
    if errors:
        return [{"code": "OPL-001", "detail": f"{e.json_path}: {e.message}"} for e in errors]

    found: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        found.append({"code": code, "detail": detail})

    values = {d["id"]: set(d["values"]) for d in matrix["dimensions"]}
    if len(values) != len(matrix["dimensions"]):
        add("OPL-002", "two dimensions have the same id")
    if math.prod(len(d["values"]) for d in matrix["dimensions"]) > LIMIT:
        add("OPL-006", f"more than {LIMIT} combinations")

    def known(selection: dict[str, str], where: str) -> None:
        for dimension, value in selection.items():
            if value not in values.get(dimension, ()):
                add("OPL-002", f"{where}: unknown value {dimension}={value}")

    seen: set[Pair] = set()
    for item in matrix["assessments"]:
        name = " + ".join(f"{k}={v}" for k, v in sorted(item["pair"].items()))
        known(item["pair"], name)
        pair = frozenset(item["pair"].items())
        if pair in seen:
            add("OPL-003", f"{name}: assessed twice")
        seen.add(pair)
        kind = item["reason"]["kind"]
        if (item["result"] == "unreviewed") != (kind == "missing_information"):
            add("OPL-004", f"{name}: missing information means unreviewed, and nothing else does")
        if kind in ("empirical", "normative") and not item["reason"]["evidence"]:
            add("OPL-005", f"{name}: a {kind} reason needs evidence")

    if len({h["id"] for h in matrix["hypotheses"]}) != len(matrix["hypotheses"]):
        add("OPL-002", "two hypotheses have the same id")
    for item in matrix["hypotheses"]:
        known(item["select"], item["id"])
    return found


def combinations(matrix: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Every combination once, in the order in which the matrix declares its dimensions and values."""
    names = [d["id"] for d in matrix["dimensions"]]
    results = {frozenset(a["pair"].items()): a["result"] for a in matrix["assessments"]}
    chosen = [(h["id"], h["select"].items()) for h in matrix["hypotheses"]]
    for values in itertools.product(*(d["values"] for d in matrix["dimensions"])):
        items = dict(zip(names, values, strict=True))
        pairs = [(p, results.get(frozenset(p), "unreviewed")) for p in itertools.combinations(items.items(), 2)]
        states = {result for _, result in pairs}
        if "inconsistent" in states:
            state = "inconsistent"
        elif "unreviewed" in states:
            state = "unreviewed"
        else:
            state = "compatible"
        yield {
            "values": items,
            "state": state,
            "inconsistentPairs": [dict(p) for p, result in pairs if result == "inconsistent"],
            "unreviewedPairs": [dict(p) for p, result in pairs if result == "unreviewed"],
            "hypotheses": [name for name, select in chosen if select <= items.items()],
        }


def summarize(matrix: dict[str, Any]) -> dict[str, Any]:
    """Count the combinations. A hypothesis selects what to examine; it never changes a state."""
    found = validate(matrix)
    if found:
        raise ValueError(f"{found[0]['code']}: {found[0]['detail']}")
    states: Counter[str] = Counter()
    selected: Counter[str] = Counter()
    listing = hashlib.sha256()
    for row in combinations(matrix):
        states[row["state"]] += 1
        if row["hypotheses"]:
            selected[row["state"]] += 1
        listing.update((digest(row) + "\n").encode())
    return {
        "schema": "wellmanifest.opportunity-lifecycle/matrix-summary/v1",
        "matrixId": matrix["matrixId"],
        "revision": matrix["revision"],
        "matrixDigest": digest(matrix),
        "listingDigest": "sha256:" + listing.hexdigest(),
        "combinations": states.total(),
        "states": {name: states[name] for name in RESULTS},
        "selectedByHypotheses": {name: selected[name] for name in RESULTS},
        "executionAuthorized": False,
    }


def check_successor(old: Any, new: Any, key: str = "matrixId", check: Callable[[Any], list[dict[str, str]]] = validate) -> None:
    """Changed content needs the next revision, so one revision always means one content."""
    for record in (old, new):
        if found := check(record):
            raise ValueError(f"{found[0]['code']}: {found[0]['detail']}")
    if old[key] != new[key]:
        raise ValueError(f"OPL-007: different {key}")
    if digest(old) != digest(new) and new["revision"] != old["revision"] + 1:
        raise ValueError("OPL-007: changed content needs the next revision")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("--previous", type=Path, help="the matrix that this one replaces")
    parser.add_argument("--list", action="store_true", help="print each combination as one JSON line")
    args = parser.parse_args()
    try:
        matrix = load(args.matrix)
        summary = summarize(matrix)
        if args.previous:
            check_successor(load(args.previous), matrix)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    if args.list:
        for row in combinations(matrix):
            print(json.dumps(row))
    else:
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
