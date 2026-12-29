# Portfolio pilot verification

A pilot record verifies whether a bounded order or service trial produced an independently paid, technically validated, positive-margin outcome with qualified alternatives and no duplicate execution. It places no orders, moves no money, and grants no execution authority.

- Contract: [`opportunity-pilot.schema.json`](../schemas/opportunity-pilot.schema.json)
- Example with synthetic data: [`bicycle-pilot.json`](../examples/bicycle-pilot.json)

## Real vs synthetic separation

Every pilot case declares `outcomeKind` (`real` or `synthetic`). Synthetic trials can reach at most `synthetic_verified` and are counted separately from real pilots in the `portfolio` rollup. `hasVerifiedRealPilotWithRepeatDemand` is `true` only when at least one `real` pilot reaches `real_pilot_verified`, at least one `real` pilot has evidenced `confirmed_repeat_order`, and `openGapsCount` is `0`.

Automated ordering (`autoOrder`), automated payment (`autoPayment`), and building a standalone marketplace (`standaloneMarketplace`) are disabled by schema (`const: false`).

## Verification rules

- **Specification and quote revision binding (`OPL-504`):** `acceptedQuoteRef`, `acceptedQuoteRevision`, and `acceptedAt` must be all set or all `null`; when set, `acceptedQuoteRevision` must equal `specRevision`.
- **Order idempotency (`OPL-502`):** `orderKey` must be unique across pilots; any `duplicateOrdersExecuted > 0` blocks the pilot.
- **Independent payment receipt (`OPL-505`):** a paid receipt must come from `independent_bank_or_invoice`, differ from `uiExecutionRef`, and never rely on `ui_demo_only` for a `real` pilot.
- **Independent technical validation (`OPL-506`):** `validatorActor` must differ from `performerActor`, and passing measured dimensions or fit/function requires `evidence` matching `specRevision`.
- **Exact net margin:** calculated with exact `Fraction` arithmetic and rounded only for display (`Decimal` `ROUND_HALF_UP`, `0.01`). If `revenueNet` or any of the 7 cost fields (`performer`, `logistics`, `humanMinutes`, `humanRatePerHour`, `aiCost`, `reworkCost`, `cacAllocated`) is `null`, `totalCost` and `trueMargin` stay `null` (`critical_cost_unknown`). Non-positive `trueMargin` blocks the pilot.
- **Partner alternatives:** when `requiresAlternative` is `true`, at least one alternative performer must be both `qualified` and `available`.
- **Repeat demand (`OPL-507`):** `confirmed_repeat_order` requires non-null `evidence`.

## Status

| Status | Rule |
|---|---|
| `blocked` | `duplicate_order_executed` or `non_positive_true_margin`. |
| `synthetic_verified` | `outcomeKind == "synthetic"` and no blocking reason other than `synthetic_outcome_only`. |
| `synthetic_incomplete` | `outcomeKind == "synthetic"` with remaining gaps or missing checks. |
| `hold` | `outcomeKind == "real"` with at least one blocking reason. |
| `real_pilot_verified` | `outcomeKind == "real"` and zero blocking reasons. Still grants no execution authority. |

## Use

```bash
python3 standard/pilot_check.py examples/bicycle-pilot.json
```

Pass `--previous old.json` to enforce revision increment on changed content (`OPL-007`).

| Code | Refused because |
|---|---|
| OPL-501 | The file does not match the schema (including `executionAuthorized: true`, automation flags `true`, or extra keys). |
| OPL-502 | Duplicate pilot id, duplicate `orderKey`, or duplicate performer id. |
| OPL-503 | Invalid ISO date or chronological inversion (`paidAt < acceptedAt` or `validatedAt < acceptedAt`). |
| OPL-504 | Incomplete quote fields or `acceptedQuoteRevision != specRevision`. |
| OPL-505 | Missing receipt/amount/date, `receipt == uiExecutionRef`, or `ui_demo_only` used as real payment. |
| OPL-506 | Missing validation evidence/actor, or self-validation (`validatorActor == performerActor`). |
| OPL-507 | `confirmed_repeat_order` without `evidence`. |
| OPL-007 | The content changed without the next revision. |

## Not covered

- The check does not verify bank statements, inspect physical parts, or contact suppliers.
- It grants no legal, ordering, payment, or deployment authority (`executionAuthorized: false`).
