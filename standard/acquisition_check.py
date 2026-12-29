"""Check free-value acquisition cohorts and settlement economics. It contacts nobody, spends nothing and approves nothing."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from matrix_check import check_successor, digest, load

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas/opportunity-acquisition.schema.json"
MONEY_QUANT = Decimal("0.01")
RATE_QUANT = Decimal("0.0001")
COST_FIELDS = (
    "fulfillment",
    "logistics",
    "humanMinutes",
    "humanRatePerHour",
    "aiCost",
    "commissionAndPaymentFee",
    "reworkReserve",
)
CALIBRATION_AXES = (
    "problemAndGapAwareness",
    "evidenceCalibration",
    "verificationReadiness",
)
HARD_BLOCK_REASONS = frozenset(
    {
        "client_evidence_refused",
        "cac_exceeds_limit",
        "below_break_even",
        "margin_below_target",
    }
)


def _format_fraction(value: Fraction, quant: Decimal) -> str:
    with localcontext() as ctx:
        ctx.prec = max(40, len(str(abs(value.numerator))) + len(str(value.denominator)) + 16)
        dec = Decimal(value.numerator) / Decimal(value.denominator)
        return str(dec.quantize(quant, rounding=ROUND_HALF_UP))


def _fmt_money(value: Fraction) -> str:
    return _format_fraction(value, MONEY_QUANT)


def _fmt_rate(value: Fraction) -> str:
    return _format_fraction(value, RATE_QUANT)


def _total_spend(attempts: dict[str, Any]) -> Fraction:
    return (
        Fraction(attempts["campaignCost"])
        + Fraction(attempts["freeAttemptCost"])
        + Fraction(attempts["qualificationCost"])
    )


def validate(record: Any) -> list[dict[str, str]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(record), key=lambda e: e.json_path)
    if errors:
        return [{"code": "OPL-401", "detail": f"{e.json_path}: {e.message}"} for e in errors]

    found: list[dict[str, str]] = []

    def add(code: str, detail: str) -> None:
        found.append({"code": code, "detail": detail})

    if len({c["id"] for c in record["cohorts"]}) != len(record["cohorts"]):
        add("OPL-402", "cohorts: an id is used twice")

    for cohort in record["cohorts"]:
        name = cohort["id"]
        conversions = cohort["conversions"]
        makers = cohort["supplyReadiness"]["qualifiedMakers"]

        if len({c["id"] for c in conversions}) != len(conversions):
            add("OPL-402", f"{name}: duplicate conversion id")
        if len({m["id"] for m in makers}) != len(makers):
            add("OPL-402", f"{name}: duplicate maker id")

        auth = cohort["channel"]["authorization"]
        if auth["state"] != "unknown" and not auth["terms"]:
            add("OPL-403", f"{name}: say which terms allow or prohibit the channel")

        rc = cohort["freeDeliverable"]["rightsAndConsent"]
        if (rc["dataRights"] == "verified" or rc["contactConsent"] == "explicit_opt_in") and not rc["evidence"]:
            add("OPL-403", f"{name}: verified data rights or explicit opt-in consent requires evidence")

        deliverable = cohort["freeDeliverable"]
        if not deliverable["truthfulFraming"]:
            add("OPL-404", f"{name}: free deliverable framing must be truthful")

        attempts = cohort["attempts"]
        total_spend = _total_spend(attempts)
        if total_spend > Fraction(deliverable["budgetCap"]):
            add("OPL-404", f"{name}: total acquisition spend exceeds budgetCap")

        free_cost = Fraction(attempts["freeAttemptCost"])
        if attempts["count"] == 0 and free_cost > 0:
            add("OPL-404", f"{name}: freeAttemptCost cannot be positive when attempts.count is 0")
        elif attempts["count"] > 0 and free_cost / attempts["count"] > Fraction(deliverable["maxCostPerAttempt"]):
            add("OPL-404", f"{name}: cost per free attempt exceeds maxCostPerAttempt")

        seen_paid_revisions: set[tuple[str, int, str]] = set()
        for conv in conversions:
            if conv["status"] == "paid":
                if conv["receipt"] is None or conv["revenueNet"] is None or conv["daysToCash"] is None:
                    add("OPL-405", f"{name}: paid conversion {conv['id']} requires receipt, revenueNet and daysToCash")
                key = (conv["offerRef"], conv["offerRevision"], conv["customerId"])
                if key in seen_paid_revisions:
                    add("OPL-405", f"{name}: duplicate paid conversion for ({key[0]}, rev {key[1]}, {key[2]})")
                seen_paid_revisions.add(key)

        qc = cohort["supplyReadiness"]["qualityCheck"]
        if qc["measured"] and not qc["evidence"]:
            add("OPL-406", f"{name}: measured quality check requires evidence")

    return found


def evaluate_cohort(cohort: dict[str, Any], unit: str) -> dict[str, Any]:
    attempts = cohort["attempts"]
    attempt_count = attempts["count"]
    total_spend = _total_spend(attempts)
    settlement = cohort["settlementModel"]
    target_contribution = Fraction(settlement["targetContribution"])
    max_cac = Fraction(settlement["maxCac"]) if settlement["maxCac"] is not None else None

    conversions = cohort["conversions"]
    verified_paid = [c for c in conversions if c["status"] == "paid" and c["attribution"] == "verified"]
    ambiguous_paid = [c for c in conversions if c["status"] == "paid" and c["attribution"] != "verified"]
    refunded_count = sum(1 for c in conversions if c["status"] == "refunded")
    cancelled_count = sum(1 for c in conversions if c["status"] == "cancelled")
    demo_count = sum(1 for c in conversions if c["status"] == "demo")
    pending_count = sum(1 for c in conversions if c["status"] == "pending")

    unique_paid_customers = len({c["customerId"] for c in verified_paid})
    cost_per_attempt: Fraction | None = total_spend / attempt_count if attempt_count > 0 else None

    if unique_paid_customers == 0:
        cac: Fraction | None = None
        sunk_spend = total_spend
        conversion_rate: Fraction | None = Fraction(0) if attempt_count > 0 else None
        avg_days_to_cash: str | None = None
    else:
        cac = total_spend / unique_paid_customers
        sunk_spend = Fraction(0)
        conversion_rate = Fraction(unique_paid_customers, attempt_count) if attempt_count > 0 else None
        avg_days_to_cash = _fmt_money(Fraction(sum(c["daysToCash"] for c in verified_paid), len(verified_paid)))

    has_unknown_cost = False
    unit_costs: list[Fraction] = []
    unit_margins: list[Fraction] = []
    for conv in verified_paid:
        costs = conv["costs"]
        if any(costs[field] is None for field in COST_FIELDS):
            has_unknown_cost = True
            break
        human_cost = (Fraction(costs["humanMinutes"]) / Fraction(60)) * Fraction(costs["humanRatePerHour"])
        unit_cost = (
            Fraction(costs["fulfillment"])
            + Fraction(costs["logistics"])
            + human_cost
            + Fraction(costs["aiCost"])
            + Fraction(costs["commissionAndPaymentFee"])
            + Fraction(costs["reworkReserve"])
        )
        unit_costs.append(unit_cost)
        unit_margins.append(Fraction(conv["revenueNet"]) - unit_cost)

    if unique_paid_customers == 0 or has_unknown_cost:
        avg_unit_margin: Fraction | None = None
        realized_margin_per_customer: Fraction | None = None
        net_contribution_per_customer: Fraction | None = None
        minimum_floor_price: Fraction | None = None
    else:
        avg_unit_cost = sum(unit_costs, Fraction(0)) / len(unit_costs)
        avg_unit_margin = sum(unit_margins, Fraction(0)) / len(unit_margins)
        realized_margin_per_customer = sum(unit_margins, Fraction(0)) / unique_paid_customers
        assert cac is not None
        net_contribution_per_customer = realized_margin_per_customer - cac
        minimum_floor_price = avg_unit_cost + cac + target_contribution

    if attempt_count == 0 or unique_paid_customers == 0 or realized_margin_per_customer is None:
        break_even = "unknown"
    else:
        assert conversion_rate is not None and cost_per_attempt is not None
        break_even = "above_break_even" if conversion_rate * realized_margin_per_customer > cost_per_attempt else "below_break_even"

    reasons: set[str] = set()
    auth_state = cohort["channel"]["authorization"]["state"]
    rc = cohort["freeDeliverable"]["rightsAndConsent"]
    calibration = cohort["clientCalibration"]
    supply = cohort["supplyReadiness"]
    confirmed_makers = sum(1 for m in supply["qualifiedMakers"] if m["availability"] == "confirmed")

    if auth_state != "allowed":
        reasons.add("channel_not_allowed")
    if rc["dataRights"] != "verified":
        reasons.add("data_rights_unverified")
    if rc["contactConsent"] != "explicit_opt_in":
        reasons.add("contact_consent_missing")
    if calibration["budgetAndUrgencyConfirmed"] != "confirmed":
        reasons.add("budget_not_confirmed")
    if any(calibration[axis] == "refused" for axis in CALIBRATION_AXES):
        reasons.add("client_evidence_refused")
    if unique_paid_customers == 0:
        reasons.add("no_verified_paid_customer")
    elif realized_margin_per_customer is None:
        reasons.add("critical_cost_unknown")
    if max_cac is not None and cac is not None and cac > max_cac:
        reasons.add("cac_exceeds_limit")
    if break_even == "below_break_even":
        reasons.add("below_break_even")
    if net_contribution_per_customer is not None and net_contribution_per_customer < target_contribution:
        reasons.add("margin_below_target")
    if confirmed_makers < 1:
        reasons.add("no_confirmed_maker")
    if supply["requiresAlternativeMaker"] and confirmed_makers < 2:
        reasons.add("missing_alternative_maker")
    qc = supply["qualityCheck"]
    if not (qc["measured"] and qc["matchesRevision"]):
        reasons.add("quality_unverified")
    if cohort["openGaps"]:
        reasons.add("open_gaps")

    is_blocked = (
        auth_state == "prohibited"
        or rc["dataRights"] == "missing"
        or rc["contactConsent"] == "missing"
        or bool(reasons & HARD_BLOCK_REASONS)
    )
    if is_blocked:
        status = "blocked"
    elif reasons:
        status = "hold"
    else:
        status = "economically_admissible"

    return {
        "id": cohort["id"],
        "unit": unit,
        "status": status,
        "blockingReasons": sorted(reasons),
        "attempts": attempt_count,
        "totalSpend": _fmt_money(total_spend),
        "costPerAttempt": _fmt_money(cost_per_attempt) if cost_per_attempt is not None else None,
        "sunkSpend": _fmt_money(sunk_spend),
        "verifiedPaidConversions": len(verified_paid),
        "uniquePaidCustomers": unique_paid_customers,
        "excludedConversions": {
            "ambiguousOrUnattributed": len(ambiguous_paid),
            "refunded": refunded_count,
            "cancelled": cancelled_count,
            "demo": demo_count,
            "pending": pending_count,
        },
        "conversionRate": _fmt_rate(conversion_rate) if conversion_rate is not None else None,
        "cac": _fmt_money(cac) if cac is not None else None,
        "averageDaysToCash": avg_days_to_cash,
        "averageUnitMarginBeforeCac": _fmt_money(avg_unit_margin) if avg_unit_margin is not None else None,
        "realizedMarginPerCustomer": _fmt_money(realized_margin_per_customer) if realized_margin_per_customer is not None else None,
        "netContributionPerCustomer": _fmt_money(net_contribution_per_customer) if net_contribution_per_customer is not None else None,
        "minimumFloorPrice": _fmt_money(minimum_floor_price) if minimum_floor_price is not None else None,
        "breakEven": break_even,
        "confirmedMakers": confirmed_makers,
    }


def summarize(record: dict[str, Any]) -> dict[str, Any]:
    if found := validate(record):
        raise ValueError(f"{found[0]['code']}: {found[0]['detail']}")
    return {
        "schema": "wellmanifest.opportunity-lifecycle/acquisition-summary/v1",
        "acquisitionId": record["acquisitionId"],
        "revision": record["revision"],
        "acquisitionDigest": digest(record),
        "unit": record["unit"],
        "taxBasis": record["taxBasis"],
        "cohorts": [evaluate_cohort(cohort, record["unit"]) for cohort in record["cohorts"]],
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
            check_successor(load(args.previous), record, "acquisitionId", validate)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
