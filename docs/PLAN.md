# Staged plan

A plan compares several paths. A path is a list of stages, and small stages early keep other choices open. The plan does
not choose a path and it is not a permission.

- Contract: [`opportunity-plan.schema.json`](../schemas/opportunity-plan.schema.json)
- Example with invented data: [`bicycle-plan.json`](../examples/bicycle-plan.json), made for [`bicycle-risk.json`](../examples/bicycle-risk.json)

## Stages and gates

Each stage belongs to one option of a [risk record](RISK.md). The plan contains the digest of that record, so a changed record needs
a new revision of the plan.

A gate is a `payer`, a `partner`, a `professional_review`, `scope_and_price` or an `approval`. A confirmed gate has evidence and an end date.
After that date it no longer counts. A gate can name alternatives, for example a second partner.

The `exit` says what it costs to stop after the stage fails and what is kept. `null` means that nobody knows a way out.

## State of a path

| State | Rule, first match |
|---|---|
| `closed` | A remaining stage has a prohibited option, a refused gate without an alternative, or has already failed. |
| `finished` | Every stage succeeded. |
| `blocked` | The option or a gate of the next stage is not settled, or a scenario takes the cash below the reserve. |
| `ready_for_review` | Nothing above applies to the next stage. A person still has to decide. |

`violations` lists stages that were done although an earlier stage was not finished, the option is not ready in the risk record, or a gate
is not confirmed. A plan cannot prevent this, but it does not hide it.

## Comparison

A scenario is an assumption with a result for every stage. It has no probability. For each scenario the check follows the remaining stages,
pays first and receives later, stops at the first failure and adds the cost of the way out.

- `worstChange` is the smallest change of cash over all scenarios.
- `largestRegret` is the largest distance to the best choice in the same scenario. The choices are all paths that are not closed, also
  blocked ones, and doing nothing.
- Both are `null` when a path can fail at a stage without a known way out.

The method follows Robust Decision Making: look for a path that is acceptable in many scenarios, not for the best path in one of them.

## New facts

A fact says what a stage really cost and brought, with evidence. `cash.available` is the cash before all facts. Facts after the `--as-of` date are left out, so an earlier
view can be repeated. Money that was already spent is not part of the comparison.

## Use

```bash
python3 standard/plan_check.py examples/bicycle-plan.json examples/bicycle-risk.json --as-of 2026-12-27
```

| Code | Refused because |
|---|---|
| OPL-201 | The file does not match the schema. |
| OPL-202 | An id is used twice or is unknown, or a scenario does not describe every stage. |
| OPL-203 | A date does not exist. |
| OPL-204 | A confirmed gate has no evidence or no end date. |
| OPL-205 | A scenario receives money for a failed stage or for a stage without a payer gate. |
| OPL-206 | The plan was made for another risk record. |
| OPL-007 | The content changed without the next revision. |

## Not covered

- The check does not open the evidence. It cannot confirm a payer, a partner, a legal opinion or a payment.
- Time is not calculated. Two paths with the same cash can take a different number of weeks.
- Free samples, the cost of finding a customer and prices belong to ol-06.
