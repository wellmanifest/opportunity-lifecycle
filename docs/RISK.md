# Uncertainty and risk

A risk record says what may happen, how well that is known and what stops a decision. It does not choose an option and it
is not a permission.

- Contract: [`opportunity-risk.schema.json`](../schemas/opportunity-risk.schema.json)
- Example with invented data: [`bicycle-risk.json`](../examples/bicycle-risk.json)

## Events

An event is a `success` or a `harm`. It names what happens, in which population and by when. A loss belongs to a harm.

| Method | Use | Result |
|---|---|---|
| `unknown` | There are no comparable outcomes. | No probability. It is not zero. |
| `wilson_95` | There are comparable outcomes, each with its own evidence. | The 95% Wilson interval |
| `documented_range` | A source gives a range. | That range, with its basis and evidence |

An outcome that nobody knows, for example an offer without an answer, is not a failure. The low end counts it as "no" and
the high end counts it as "yes". Results are rounded outwards to six places.

The Wilson interval assumes that the outcomes are comparable and independent of each other. The record must say why they are
comparable. The check cannot test it.

## Several events

`atLeastOneSuccess` is the probability that at least one success event happens.

| `independence` | Range |
|---|---|
| `null` | From the largest low end to the sum of the high ends, at most 1. It holds for every kind of dependence. |
| A reason with evidence | `1 - (1 - p1)(1 - p2)...` for the low ends and for the high ends |

An event with an unknown probability counts as the range from 0 to 1. Events with a common cause cannot be called
independent. For each common cause the summary names the events that are lost and those that remain. It gives no
probability for them, because the ranges above do not describe the situation after that cause.

## Loss

The expected loss is the range from `low probability × low loss` to `high probability × high loss`. It is `null` when either part is
unknown; the largest recorded loss is still shown. Losses of different events are not added, because they can overlap.

## Options

| State | Rule, first match |
|---|---|
| `prohibited` | A constraint prohibits it. No number changes this, and a fine is not a cost of doing it. |
| `blocked` | A constraint is unknown, no constraint was checked, or a gap is not `resolved`. |
| `ready_for_review` | Everything above is settled. A person still has to decide. |

A gap is a record of [`wellmanifest/urg`](https://github.com/wellmanifest/urg). This record names the gap, its state and, when
it is resolved, the digest of the assessment. It also gives the cost of resolving it, or `null` when that is unknown. The number of gaps is not a
measure of risk.

## Reading for `priority`

`wellmanifest/priority` takes one number or `null`. `priorityReading` is the cautious end: the low end for a success and the high end for a
harm. Without a probability it is `null`. The range stays here.

## Use

```bash
python3 standard/risk_check.py examples/bicycle-risk.json
python3 standard/risk_check.py new.json --previous old.json
```

| Code | Refused because |
|---|---|
| OPL-101 | The file does not match the schema. |
| OPL-102 | An id is used twice or points to nothing suitable. |
| OPL-103 | The low end is above the high end, or a probability is above 1. |
| OPL-104 | A success event has a loss. |
| OPL-105 | One piece of evidence is counted as two outcomes. |
| OPL-106 | Events with a common cause are called independent. |
| OPL-107 | A resolved gap has no assessment. |
| OPL-007 | The content changed without the next revision. |

## Not covered

- The check does not open the evidence, the policy or the URG assessment. It tests that the reference is there.
- Amounts are not converted between units.
- Plans with several steps are described in [PLAN.md](PLAN.md).
