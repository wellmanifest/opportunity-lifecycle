# Market evidence

A market record says what was read, when and how much of it, how far an opportunity really got, and whether AI was measured to
help. The check reads no page and contacts nobody.

- Contract: [`opportunity-market.schema.json`](../schemas/opportunity-market.schema.json)
- Example with invented data: [`bicycle-market.json`](../examples/bicycle-market.json)

## Sources

Each source has the date of reading, the date of publication or `null`, and the sample: how many entries were seen, how many exist (`null` when
unknown) and how deeply they were read.

`use` says whether the terms of the source allow this use. A source whose use is `prohibited` or `unknown` cannot support a
signal or a competitor. Do not copy requests or contact details of other people into a record.

## Demand

| Result | Rule, first match |
|---|---|
| `paid` | A real payment is recorded. |
| `accepted` | A real acceptance is recorded. |
| `requested` | A request or a message of a buyer is dated and not older than `--max-age` days. |
| `old_or_undated_request` | There is a request, but it is older or has no date. |
| `described` | There are only descriptions, statistics or prices. |
| `unknown` | Nothing was read. |

What a seller writes about its own market is a description, so it never shows demand. The number of offers under a request is
not the chance of winning it.

## Stages

`qualified` → `quoted` → `accepted` → `paid` and `delivered` in any order → `settled`. Each stage needs evidence and a date and cannot be skipped. A stage with
`"real": false` is a demonstration. It is listed separately, and nothing real can follow from it.

## Does AI help?

A trial compares three ways on the same cases: by hand, with fixed rules, and with AI and human review. Minutes include review and
corrections. A case that was left out is added at the manual price, because somebody still has to do it.

| Result | Meaning |
|---|---|
| `not_measured` | One of the three ways is missing. |
| `worse_quality` | AI made more errors, or more severe errors, than one of the other ways. |
| `not_cheaper` | The quality is not worse, but AI does not cost less than both other ways. |
| `better_in_this_trial` | AI costs less than both and makes no more errors. It is a result for these cases, not a forecast. |

## Decisions

`keep`, `defer` or `reject`, always with a reason. A rejection needs evidence. When information is missing, use `defer`.
`competitorsSeen` is `null` when none was seen, because that does not prove that there are none.

## Use

```bash
python3 standard/market_check.py examples/bicycle-market.json --as-of 2026-12-27 --max-age 14
```

| Code | Refused because |
|---|---|
| OPL-301 | The file does not match the schema. |
| OPL-302 | An id is used twice or a source is unknown. |
| OPL-303 | A date does not exist or is in the wrong order, or the sample is larger than the whole. |
| OPL-304 | A source is used without permission, or the terms are not named. |
| OPL-305 | A stage is skipped, repeated, out of order, or real after a demonstration. |
| OPL-306 | A rejection has no evidence. |
| OPL-307 | A way of working has more errors than cases. |
| OPL-007 | The content changed without the next revision. |

## Not covered

- The check does not open the evidence or the terms.
- It cannot see that two sources show the same request.
- Costs of finding a customer and of free samples belong to ol-06.
