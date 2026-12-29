"""Verify portfolio pilot outcomes, alternatives, receipt independence, and exact net margin. It orders nothing, pays nothing and approves nothing."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from matrix_check import check_successor, digest, load

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas/opportunity-pilot.schema.json"
MONEY_QUANT = Decimal("0.01")
COST_FIELDS = (
    "performer",
    "logistics",
    "humanMinutes",
    "humanRatePerHour",
    "aiCost",
    "reworkCost",
    "cacAllocated",
)
HARD_BLOCK_REASONS = frozenset(
    {
        "duplicate_order_executed",
        "non_positive_true_margin",
    }
)


def _fmt_money(value: Fraction) -> str:
    with localcontext() as ctx:
        ctx.prec = max(40, len(str(abs(value.numerator))) + len(str(value.denominator)) + 16)
        dec = Decimal(value.numerator) / Decimal(value.denominator)
        return str(dec.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))


def validate(record: Any) -> list[dict[str, str]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(record), key=lambda e: e.json_path)
    if errors:
        return [{"code": "OPL-501", "detail": f"{e.json_path}: {e.message}"} for e in errors]

    found: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        found.append({"code": code, "detail": detail})

    def parse_day(text: str | None, where: str) -> date | None:
        if text is None:
            return None
        try:
            return date.fromisoformat(text)
        except ValueError:
            add("OPL-503", f"{where}: {text} is not a valid date")
            return None

    if len({p["id"] for p in record["pilots"]}) != len(record["pilots"]):
        add("OPL-502", "pilots: duplicate pilot id")

    seen_order_keys: set[str] = set()
    for pilot in record["pilots"]:
        name = pilot["id"]
        order_key = pilot["orderIdempotency"]["orderKey"].strip()
        if order_key in seen_order_keys:
            add("OPL-502", f"{name}: duplicate orderKey {order_key!r}")
        seen_order_keys.add(order_key)

        performer_ids = [pilot["performers"]["primary"]["id"]] + [
            alt["id"] for alt in pilot["performers"]["alternatives"]
        ]
        if len(performer_ids) != len(set(performer_ids)):
            add("OPL-502", f"{name}: duplicate performer id")

        spec = pilot["specification"]
        quote_fields = (spec["acceptedQuoteRef"], spec["acceptedQuoteRevision"], spec["acceptedAt"])
        if any(v is not None for v in quote_fields) and any(v is None for v in quote_fields):
            add(
                "OPL-504",
                f"{name}: acceptedQuoteRef, acceptedQuoteRevision and acceptedAt must all be set or all null",
            )
        elif (
            spec["acceptedQuoteRevision"] is not None
            and spec["acceptedQuoteRevision"] != spec["specRevision"]
        ):
            add("OPL-504", f"{name}: acceptedQuoteRevision does not match specRevision")

        accepted_day = parse_day(spec["acceptedAt"], f"{name}.specification.acceptedAt")
        payment = pilot["payment"]
        paid_day = parse_day(payment["paidAt"], f"{name}.payment.paidAt")
        tv = pilot["technicalValidation"]
        validated_day = parse_day(tv["validatedAt"], f"{name}.technicalValidation.validatedAt")

        if accepted_day and paid_day and paid_day < accepted_day:
            add("OPL-503", f"{name}: paidAt precedes acceptedAt")
        if accepted_day and validated_day and validated_day < accepted_day:
            add("OPL-503", f"{name}: validatedAt precedes acceptedAt")

        if payment["paidAt"] is not None and (
            payment["receipt"] is None
            or payment["revenueNet"] is None
            or payment["receiptSource"] == "none"
        ):
            add(
                "OPL-505",
                f"{name}: paidAt requires receipt, revenueNet and non-none receiptSource",
            )
        if payment["receiptSource"] == "independent_bank_or_invoice" and (
            payment["receipt"] is None
            or payment["paidAt"] is None
            or payment["revenueNet"] is None
        ):
            add(
                "OPL-505",
                f"{name}: independent_bank_or_invoice requires receipt, paidAt and revenueNet",
            )
        if (
            payment["receipt"] is not None
            and payment["uiExecutionRef"] is not None
            and payment["receipt"] == payment["uiExecutionRef"]
        ):
            add("OPL-505", f"{name}: payment receipt must be independent of uiExecutionRef")
        if (
            pilot["outcomeKind"] == "real"
            and payment["receiptSource"] == "ui_demo_only"
            and payment["paidAt"] is not None
        ):
            add("OPL-505", f"{name}: ui_demo_only receipt cannot count as real paidAt")

        if tv["validatedAt"] is not None and (tv["evidence"] is None or tv["validatorActor"] is None):
            add("OPL-506", f"{name}: validatedAt requires evidence and validatorActor")
        if (tv["measuredDimensionsPass"] or tv["fitAndFunctionPass"]) and tv["evidence"] is None:
            add("OPL-506", f"{name}: technical validation pass requires evidence")
        if (
            tv["validatorActor"] is not None
            and tv["validatorActor"].strip() == tv["performerActor"].strip()
        ):
            add("OPL-506", f"{name}: validatorActor must differ from performerActor")

        if pilot["repeatDemand"]["observed"] == "confirmed_repeat_order" and not pilot["repeatDemand"]["evidence"]:
            add("OPL-507", f"{name}: confirmed_repeat_order requires evidence")

    return found


def evaluate_pilot(pilot: dict[str, Any], unit: str) -> dict[str, Any]:
    spec = pilot["specification"]
    performers = pilot["performers"]
    payment = pilot["payment"]
    tv = pilot["technicalValidation"]
    costs = pilot["costs"]

    days_to_cash: int | None = None
    if spec["acceptedAt"] is not None and payment["paidAt"] is not None:
        days_to_cash = (date.fromisoformat(payment["paidAt"]) - date.fromisoformat(spec["acceptedAt"])).days

    has_independent_receipt = (
        payment["receiptSource"] == "independent_bank_or_invoice"
        and payment["receipt"] is not None
        and payment["paidAt"] is not None
        and payment["revenueNet"] is not None
    )

    if payment["revenueNet"] is None or any(costs[field] is None for field in COST_FIELDS):
        total_cost: Fraction | None = None
        true_margin: Fraction | None = None
    else:
        human_cost = (Fraction(costs["humanMinutes"]) / Fraction(60)) * Fraction(costs["humanRatePerHour"])
        total_cost = (
            Fraction(costs["performer"])
            + Fraction(costs["logistics"])
            + human_cost
            + Fraction(costs["aiCost"])
            + Fraction(costs["reworkCost"])
            + Fraction(costs["cacAllocated"])
        )
        true_margin = Fraction(payment["revenueNet"]) - total_cost

    primary = performers["primary"]
    qualified_alternatives = sum(
        1 for alt in performers["alternatives"] if alt["qualified"] and alt["available"]
    )

    reasons: set[str] = set()
    if pilot["outcomeKind"] == "synthetic":
        reasons.add("synthetic_outcome_only")
    if not (spec["materialAndToleranceConfirmed"] and spec["dataRightsConfirmed"]):
        reasons.add("spec_or_rights_unconfirmed")
    if spec["acceptedQuoteRef"] is None:
        reasons.add("quote_not_accepted")
    if not (primary["qualified"] and primary["available"]):
        reasons.add("primary_performer_unready")
    if performers["requiresAlternative"] and qualified_alternatives < 1:
        reasons.add("missing_qualified_alternative")
    if pilot["orderIdempotency"]["duplicateOrdersExecuted"] > 0:
        reasons.add("duplicate_order_executed")
    if not has_independent_receipt:
        reasons.add("no_independent_payment_receipt")
    if not payment["payerConfirmed"]:
        reasons.add("payer_not_confirmed")
    if not (
        tv["validatedAt"]
        and tv["measuredDimensionsPass"]
        and tv["fitAndFunctionPass"]
        and tv["matchesSpecRevision"]
        and tv["evidence"]
    ):
        reasons.add("technical_validation_incomplete")
    if true_margin is None:
        reasons.add("critical_cost_unknown")
    elif true_margin <= 0:
        reasons.add("non_positive_true_margin")
    if pilot["openGaps"]:
        reasons.add("open_gaps")

    if reasons & HARD_BLOCK_REASONS:
        status = "blocked"
    elif pilot["outcomeKind"] == "synthetic":
        non_synth = [r for r in reasons if r != "synthetic_outcome_only"]
        status = "synthetic_incomplete" if non_synth else "synthetic_verified"
    else:
        status = "hold" if reasons else "real_pilot_verified"

    return {
        "id": pilot["id"],
        "archetype": pilot["archetype"],
        "outcomeKind": pilot["outcomeKind"],
        "unit": unit,
        "status": status,
        "blockingReasons": sorted(reasons),
        "daysToCash": days_to_cash,
        "hasIndependentReceipt": has_independent_receipt,
        "qualifiedAlternatives": qualified_alternatives,
        "totalCost": _fmt_money(total_cost) if total_cost is not None else None,
        "trueMargin": _fmt_money(true_margin) if true_margin is not None else None,
        "repeatDemand": pilot["repeatDemand"]["observed"],
    }


def summarize(record: dict[str, Any]) -> dict[str, Any]:
    if found := validate(record):
        raise ValueError(f"{found[0]['code']}: {found[0]['detail']}")
    rows = [evaluate_pilot(pilot, record["unit"]) for pilot in record["pilots"]]

    real_rows = [r for r in rows if r["outcomeKind"] == "real"]
    synth_rows = [r for r in rows if r["outcomeKind"] == "synthetic"]
    unique_gaps = sorted({gap for pilot in record["pilots"] for gap in pilot["openGaps"]})
    real_verified = sum(1 for r in real_rows if r["status"] == "real_pilot_verified")
    repeat_real = sum(1 for r in real_rows if r["repeatDemand"] == "confirmed_repeat_order")

    portfolio = {
        "realPilotsTotal": len(real_rows),
        "realPilotsVerified": real_verified,
        "realPilotsHold": sum(1 for r in real_rows if r["status"] == "hold"),
        "realPilotsBlocked": sum(1 for r in real_rows if r["status"] == "blocked"),
        "syntheticPilotsTotal": len(synth_rows),
        "syntheticPilotsVerified": sum(1 for r in synth_rows if r["status"] == "synthetic_verified"),
        "syntheticPilotsIncomplete": sum(
            1 for r in synth_rows if r["status"] == "synthetic_incomplete"
        ),
        "syntheticPilotsBlocked": sum(1 for r in synth_rows if r["status"] == "blocked"),
        "confirmedRepeatDemandReal": repeat_real,
        "openGapsCount": len(unique_gaps),
        "hasVerifiedRealPilotWithRepeatDemand": (
            real_verified >= 1 and repeat_real >= 1 and len(unique_gaps) == 0
        ),
    }
    return {
        "schema": "wellmanifest.opportunity-lifecycle/pilot-summary/v1",
        "pilotId": record["pilotId"],
        "revision": record["revision"],
        "pilotDigest": digest(record),
        "unit": record["unit"],
        "taxBasis": record["taxBasis"],
        "portfolio": portfolio,
        "pilots": rows,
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
            check_successor(load(args.previous), record, "pilotId", validate)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
