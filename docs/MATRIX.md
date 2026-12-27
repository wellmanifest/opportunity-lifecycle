# Opportunity matrix

A matrix lists the dimensions of an opportunity and what is known about each pair of their values. It does not rank
opportunities, and it is not a permission.

- Contract: [`opportunity-matrix.schema.json`](../schemas/opportunity-matrix.schema.json)
- Example with invented data: [`bicycle-service.json`](../examples/bicycle-service.json)

## Results

Two values are compared at a time. The result is one of these:

| Result | Meaning | Reason |
|---|---|---|
| `compatible` | The two values can occur together. This says nothing about demand. | `logical`, `empirical` or `normative` |
| `inconsistent` | The two values cannot occur together. | `logical`, `empirical` or `normative` |
| `unreviewed` | Nobody knows yet. A pair that is not in the file has the same result. | `missing_information` |

An `empirical` reason (something was observed) and a `normative` reason (a law, a policy or the terms of a channel) must refer to evidence. The check
tests that the reference is there. It does not open it.

A combination of all dimensions is:

1. `inconsistent` when at least one of its pairs is inconsistent,
2. otherwise `unreviewed` when at least one of its pairs is unreviewed,
3. otherwise `compatible`.

An unreviewed combination stays in the list with the pairs that somebody still has to review. Weak or unknown demand is
missing information, so it never makes a pair inconsistent.

## Hypotheses

A hypothesis selects combinations that are worth examining first and says why. It never changes their result. A short list
of candidates is therefore not evidence that the candidates are compatible, and the combinations outside it are not excluded.

## Revisions

A changed matrix needs the next `revision`. The summary contains the digest of the matrix and of the whole list, so
another person can repeat the calculation and compare it.

## Use

Python 3.11 or newer and `jsonschema` are needed.

```bash
python3 standard/matrix_check.py examples/bicycle-service.json
python3 standard/matrix_check.py examples/bicycle-service.json --list
python3 standard/matrix_check.py new.json --previous old.json
python3 -m unittest discover -s tests
```

| Code | Refused because |
|---|---|
| OPL-001 | The file does not match the schema. A score, a price or a probability has no field. |
| OPL-002 | A value or a dimension is unknown, or an id is used twice. |
| OPL-003 | A pair is assessed twice. |
| OPL-004 | Missing information was used to confirm or exclude a pair, or `unreviewed` has another reason. |
| OPL-005 | An empirical or normative reason has no evidence. |
| OPL-006 | There are more than 1,000,000 combinations. |
| OPL-007 | The content changed without the next revision. |

## Not covered

- The text of a reason is not checked. A number written there is still only an opinion.
- Three values that only conflict together cannot be recorded, because the comparison is made in pairs.
- Probability and risk belong to ol-03, market evidence to [MARKET.md](MARKET.md), and a paid pilot to ol-07.
